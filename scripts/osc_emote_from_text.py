#!/usr/bin/env python3
"""
osc-emote-from-text: Toggle avatar expressions based on input text and duration.

Examples (Windows PowerShell):
  python scripts/osc_emote_from_text.py "おはよう"             # sends chat + smile for 2s
  python scripts/osc_emote_from_text.py -i                    # interactive mode
  python scripts/osc_emote_from_text.py --no-chat "助けて"     # only emote
  python scripts/osc_emote_from_text.py --duration 3 "!?"     # surprise 3s
  python scripts/osc_emote_from_text.py --param-smile Joy     # map to your avatar param name

Avatar setup note:
  Define bool parameters on your avatar (e.g., Smile, Sad, Angry, Surprised, Panic)
  and wire them to your facial/expression animations. This tool flips them True
  for --duration seconds, then resets to False.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from typing import Dict, Iterable, Optional
import json
from pathlib import Path

try:
    from pythonosc.udp_client import SimpleUDPClient
except Exception:
    sys.stderr.write("python-osc is required. Install with: pip install python-osc\n")
    raise


def parse_args(argv: Iterable[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Send chat and trigger avatar emotes from text via OSC.")
    p.add_argument("text", nargs="?", help="Input text (omit with -i for interactive mode)")
    p.add_argument("--host", default="127.0.0.1", help="VRChat OSC host (default: 127.0.0.1)")
    p.add_argument("--port", type=int, default=9000, help="VRChat OSC port (default: 9000)")
    p.add_argument("-i", "--interactive", action="store_true", help="Interactive mode (read lines and react)")
    p.add_argument("--no-chat", action="store_true", help="Do not send text to chatbox; emote only")
    p.add_argument("--duration", type=float, default=2.0, help="Emote duration in seconds (default: 2.0)")
    p.add_argument("--split-size", type=int, default=120, help="Chat chunk size (0 to disable). Default: 120")
    p.add_argument("--delay", type=float, default=0.35, help="Delay between chat chunks (seconds). Default: 0.35")
    p.add_argument("--exclusive", action="store_true", default=True, help="Turn off other emote params when activating one (default: on)")
    p.add_argument("--no-exclusive", dest="exclusive", action="store_false")
    p.add_argument("--config", default="config/emote_map.json", help="Path to emote mapping JSON (if present, overrides param flags)")
    # Avatar parameter names (override if your avatar uses different names)
    p.add_argument("--param-smile", default="Smile", help="Smile/joy bool parameter name (default: Smile)")
    p.add_argument("--param-sad", default="Sad", help="Sad/cry bool parameter name (default: Sad)")
    p.add_argument("--param-angry", default="Angry", help="Angry bool parameter name (default: Angry)")
    p.add_argument("--param-surprised", default="Surprised", help="Surprised bool parameter name (default: Surprised)")
    p.add_argument("--param-panic", default="Panic", help="Panic/help bool parameter name (default: Panic)")
    return p.parse_args(list(argv))


def send_chat(client: SimpleUDPClient, text: str, split_size: int, delay: float):
    parts = [text] if split_size <= 0 else [text[i : i + split_size] for i in range(0, len(text), split_size)]
    for part in parts:
        client.send_message("/chatbox/input", [part, True, False])
        time.sleep(delay)


def choose_emote(text: str) -> Optional[str]:
    """Return an emotion key (smile/sad/angry/surprised/panic) for given text."""
    t = text.strip()
    low = t.lower()

    # Japanese cues
    if any(x in t for x in ("笑", "草", "ｗｗ", "www", "おは", "ありがとう", "助かった", "嬉")):
        return "smile"
    if any(x in t for x in ("泣", "悲", "つら", "；；", "😭")):
        return "sad"
    if any(x in t for x in ("怒", "ムカ", "💢")):
        return "angry"
    if any(x in t for x in ("!?", "？！", "!?", "びっくり", "驚")) or re.search(r"\?\?+|!!+", t):
        return "surprised"
    if any(x in t for x in ("助けて", "help", "sos")):
        return "panic"

    # English cues
    if any(x in low for x in ("lol", "lmao", ":)", ":d", "thanks", "thx", "hello", "hi ")):
        return "smile"
    if any(x in low for x in ("sad", ":(", "cry", "tears")):
        return "sad"
    if any(x in low for x in ("angry", "mad", "rage")):
        return "angry"
    if any(x in low for x in ("!", "?")) and ("?!" in low or "!?" in low or low.count("!") >= 3):
        return "surprised"

    return None


def send_param_bool(client: SimpleUDPClient, name: str, value: bool):
    client.send_message(f"/avatar/parameters/{name}", bool(value))


def send_param(client: SimpleUDPClient, name: str, value):
    client.send_message(f"/avatar/parameters/{name}", value)


def emote_for_duration(client: SimpleUDPClient, target: Dict, duration: float, all_targets: Dict[str, Dict], exclusive: bool):
    # target: {name, type, on_value, off_value}
    if exclusive:
        for t in all_targets.values():
            if t.get("name") and t is not target:
                send_param(client, t["name"], t.get("off_value", False))
                time.sleep(0.02)
    send_param(client, target["name"], target.get("on_value", True))
    time.sleep(max(0.05, duration))
    send_param(client, target["name"], target.get("off_value", False))


def interactive_loop(client: SimpleUDPClient, targets: Dict[str, Dict], duration: float, split_size: int, delay: float, send_chat_first: bool, exclusive: bool):
    print("Interactive mode. Type a message. Ctrl+C to exit.")
    try:
        while True:
            try:
                line = input("osc-emote> ").rstrip("\n")
            except EOFError:
                break
            if not line:
                continue
            if send_chat_first:
                send_chat(client, line, split_size, delay)
            key = choose_emote(line)
            if key:
                emote_for_duration(client, targets[key], duration, targets, exclusive)
    except KeyboardInterrupt:
        print()


def main(argv: Iterable[str] = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    client = SimpleUDPClient(args.host, args.port)

    # Load mapping from config if present; otherwise build defaults (bool)
    cfg_path = Path(args.config)
    targets: Dict[str, Dict]
    if cfg_path.is_file():
        with cfg_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        # normalize
        targets = {}
        for k in ("smile", "sad", "angry", "surprised", "panic"):
            entry = data.get(k, {}) if isinstance(data, dict) else {}
            if "name" in entry:
                targets[k] = {
                    "name": entry.get("name"),
                    "type": entry.get("type", "bool"),
                    "on_value": entry.get("on_value", True),
                    "off_value": entry.get("off_value", False),
                }
        # fallback for missing entries
        defaults = {
            "smile": args.param_smile,
            "sad": args.param_sad,
            "angry": args.param_angry,
            "surprised": args.param_surprised,
            "panic": args.param_panic,
        }
        for k, name in defaults.items():
            if k not in targets:
                targets[k] = {"name": name, "type": "bool", "on_value": True, "off_value": False}
    else:
        targets = {
            "smile": {"name": args.param_smile, "type": "bool", "on_value": True, "off_value": False},
            "sad": {"name": args.param_sad, "type": "bool", "on_value": True, "off_value": False},
            "angry": {"name": args.param_angry, "type": "bool", "on_value": True, "off_value": False},
            "surprised": {"name": args.param_surprised, "type": "bool", "on_value": True, "off_value": False},
            "panic": {"name": args.param_panic, "type": "bool", "on_value": True, "off_value": False},
        }

    if args.interactive:
        interactive_loop(
            client,
            targets,
            duration=args.duration,
            split_size=args.split_size,
            delay=args.delay,
            send_chat_first=not args.no_chat,
            exclusive=args.exclusive,
        )
        return 0

    if not args.text:
        sys.stderr.write("Provide text or use -i for interactive mode.\n")
        return 2

    if not args.no_chat:
        send_chat(client, args.text, args.split_size, args.delay)
    key = choose_emote(args.text)
    if key:
        emote_for_duration(client, targets[key], args.duration, targets, args.exclusive)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
