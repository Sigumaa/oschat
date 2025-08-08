#!/usr/bin/env python3
"""
osc-emote-setup: Interactive wizard to map your avatar's real parameters to emotion keys.

Flow:
  1) For each emotion (smile, sad, angry, surprised, panic), you will switch the
     corresponding expression in VRChat, then press Enter to capture.
  2) The tool listens on UDP 9001 for VRChat OSC updates, observes changed
     /avatar/parameters/*, and proposes the best candidate. You confirm or edit.
  3) Writes config/emote_map.json which scripts/osc_emote_from_text.py can use.

Tips:
  - Ensure VRChat OSC is enabled and you are in a world.
  - Prefer expressions wired to a single, obvious parameter (bool or float).
  - For float params, hold the target expression during capture (~2s).
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import re
import sys
import threading
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

try:
    from pythonosc.dispatcher import Dispatcher
    from pythonosc.osc_server import ThreadingOSCUDPServer
except Exception:
    sys.stderr.write("python-osc is required. Install with: pip install python-osc\n")
    raise


EMOTIONS = ["smile", "sad", "angry", "surprised", "panic"]


def parse_args(argv: Iterable[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Wizard to map VRChat parameters to emotion keys.")
    p.add_argument("--listen", type=int, default=9001, help="Local UDP port to listen for VRChat OSC (default: 9001)")
    p.add_argument("--out", default="config/emote_map.json", help="Output JSON path (default: config/emote_map.json)")
    p.add_argument("--timeout", type=float, default=10.0, help="Max seconds to wait per step (default: 10)")
    p.add_argument("--hold", type=float, default=2.0, help="Recommended hold duration while capturing (default: 2)")
    return p.parse_args(list(argv))


def ensure_parent(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)


class ParamTracker:
    def __init__(self) -> None:
        self.events: "queue.Queue[Tuple[float, str, float|int|bool]]" = queue.Queue()

    def handler(self, addr: str, *args):
        if not addr.startswith("/avatar/parameters/"):
            return
        if not args:
            return
        val = args[0]
        # Normalize bool-like ints
        if isinstance(val, (int, float)) and val in (0, 1):
            # keep numeric for scoring; bool is fine too
            pass
        now = time.time()
        name = addr.rsplit("/", 1)[-1]
        self.events.put((now, name, val))

    def drain_since(self, since: float) -> List[Tuple[float, str, float|int|bool]]:
        out: List[Tuple[float, str, float|int|bool]] = []
        # Non-blocking drain
        try:
            while True:
                t, n, v = self.events.get_nowait()
                if t >= since:
                    out.append((t, n, v))
        except queue.Empty:
            pass
        return out


def score_candidates(evts: List[Tuple[float, str, float|int|bool]]):
    # Aggregate by name: count, last, min, max, toggles
    agg: Dict[str, Dict] = {}
    for _, name, val in evts:
        a = agg.setdefault(name, {"count": 0, "min": None, "max": None, "last": None, "toggles": 0})
        a["count"] += 1
        if isinstance(val, bool):
            if a["last"] is not None and a["last"] != val:
                a["toggles"] += 1
        else:
            try:
                v = float(val)
                a["min"] = v if a["min"] is None else min(a["min"], v)
                a["max"] = v if a["max"] is None else max(a["max"], v)
                if a["last"] is not None and float(a["last"]) != v:
                    a["toggles"] += 1
            except Exception:
                pass
        a["last"] = val

    # Build scores: prefer bool that ended True, or float with large range
    scored: List[Tuple[str, float, Dict]] = []
    for name, a in agg.items():
        end = a.get("last")
        rng = 0.0
        if a.get("min") is not None and a.get("max") is not None:
            rng = float(a["max"]) - float(a["min"])
        score = 0.0
        if isinstance(end, bool):
            score = (1.0 if end else 0.0) * 10 + a["toggles"] * 1.0 + a["count"] * 0.1
        else:
            score = rng * 10 + a["toggles"] * 0.5 + a["count"] * 0.05
        scored.append((name, score, {"end": end, "range": rng, **a}))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored


def choose_with_prompt(label: str, scored):
    print(f"\n[{label}] Capture complete. Top candidates:")
    for i, (name, score, meta) in enumerate(scored[:5], 1):
        rng = meta.get("range")
        end = meta.get("end")
        print(f"  {i}. {name}  score={score:.2f}  end={end}  range={rng:.2f}")
    resp = input("Select 1-5, type a name to override, or leave blank to skip [1]: ").strip()
    if not resp:
        return scored[0][0] if scored else None
    if re.fullmatch(r"[1-5]", resp):
        idx = int(resp) - 1
        return scored[idx][0] if idx < len(scored) else None
    return resp


def wizard(listen_port: int, hold: float, timeout: float) -> Dict[str, Dict]:
    tracker = ParamTracker()
    disp = Dispatcher()
    disp.map("/avatar/parameters/*", tracker.handler)
    server = ThreadingOSCUDPServer(("0.0.0.0", listen_port), disp)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()

    mapping: Dict[str, Dict] = {}
    print("OSC listening on 0.0.0.0:%d" % listen_port)
    print("Ensure VRChat is running, OSC enabled, and you are in a world.")

    for label in EMOTIONS:
        print("\n=== Configure %s ===" % label)
        print("1) Return avatar to NEUTRAL, then press Enter.")
        input()
        neutral_since = time.time()
        # drain existing
        tracker.drain_since(neutral_since)

        print(f"2) Switch to desired '{label}' expression and HOLD for ~{hold:.1f}s, then press Enter.")
        start = time.time()
        # wait for user to press enter or timeout
        ended = [False]

        def wait_enter():
            input()
            ended[0] = True

        w = threading.Thread(target=wait_enter, daemon=True)
        w.start()
        while not ended[0] and (time.time() - start) < timeout:
            time.sleep(0.05)

        evts = tracker.drain_since(start)
        if not evts:
            print("No parameter changes observed. Skipping.")
            continue
        scored = score_candidates(evts)
        choice = choose_with_prompt(label, scored)
        if not choice:
            print("Skipped.")
            continue

        # Infer type from last value of chosen param and use it as on_value
        last_val = None
        for _, n, v in reversed(evts):
            if n == choice:
                last_val = v
                break
        ptype = "bool" if isinstance(last_val, bool) else ("int" if isinstance(last_val, int) else "float")
        # Use observed value as default ON value; OFF defaults to False/0
        default_on = True if ptype == "bool" else (int(last_val) if ptype == "int" else float(last_val or 1.0))
        default_off = False if ptype == "bool" else 0

        print(f"Proposed mapping: {label} -> {choice} ({ptype}), on={default_on}, off={default_off}")
        # Allow manual override of on/off values
        on_in = input("Enter ON value to use (blank to accept): ").strip()
        off_in = input("Enter OFF value to use (blank to accept): ").strip()

        def parse_val(s: str, typ: str):
            if not s:
                return None
            if typ == "bool":
                return s.lower() in ("1", "true", "on", "yes", "y")
            if typ == "int":
                return int(float(s))
            return float(s)

        on_value = parse_val(on_in, ptype)
        off_value = parse_val(off_in, ptype)
        if on_value is None:
            on_value = default_on
        if off_value is None:
            off_value = default_off

        mapping[label] = {"name": choice, "type": ptype, "on_value": on_value, "off_value": off_value}
        print(f"Mapped {label} -> {choice} ({ptype}) on={on_value} off={off_value}")

    server.shutdown()
    return mapping


def main(argv: Iterable[str] = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    mapping = wizard(args.listen, args.hold, args.timeout)
    if not mapping:
        print("No mappings collected. Nothing written.")
        return 1
    out_path = Path(args.out)
    ensure_parent(out_path)
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(mapping, f, ensure_ascii=False, indent=2)
    print(f"Saved mapping to {out_path}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
