#!/usr/bin/env python3
"""
osc-chat: Minimal VRChat OSC chat sender.

Usage examples:
  python scripts/osc_chat.py "Hello from OSC!"
  python scripts/osc_chat.py -i                      # interactive mode
  python scripts/osc_chat.py --host 127.0.0.1 --port 9000 "Hi"

Notes:
  - VRChat must have OSC enabled (Settings → OSC → Enabled).
  - Default target is localhost:9000.
"""

from __future__ import annotations

import argparse
import sys
import time
from typing import Iterable, List

try:
    from pythonosc.udp_client import SimpleUDPClient
except Exception as _:
    sys.stderr.write("python-osc is required. Install with: pip install python-osc\n")
    raise


def chunk_text(text: str, size: int) -> List[str]:
    return [text[i : i + size] for i in range(0, len(text), size)] if text else [""]


def send_message(
    client: SimpleUDPClient,
    text: str,
    enter: bool = True,
    include_override: bool = True,
):
    # VRChat supports /chatbox/input with (string, bool [enter], bool [override])
    if include_override:
        client.send_message("/chatbox/input", [text, enter, False])
    else:
        client.send_message("/chatbox/input", [text, enter])


def run_once(
    client: SimpleUDPClient,
    text: str,
    split_size: int,
    delay: float,
    dry_run: bool,
    include_override: bool,
):
    parts = chunk_text(text, split_size) if split_size > 0 else [text]
    for i, part in enumerate(parts, 1):
        if dry_run:
            print(f"[dry-run] {i}/{len(parts)}: {part}")
            continue
        send_message(client, part, enter=True, include_override=include_override)
        time.sleep(delay)


def interactive_loop(
    client: SimpleUDPClient, split_size: int, delay: float, include_override: bool
):
    print("Interactive mode. Type a message and press Enter. Ctrl+C to exit.")
    try:
        while True:
            try:
                line = input("osc-chat> ").rstrip("\n")
            except EOFError:
                break
            if not line:
                continue
            run_once(
                client,
                line,
                split_size,
                delay,
                dry_run=False,
                include_override=include_override,
            )
    except KeyboardInterrupt:
        print()  # newline


def parse_args(argv: Iterable[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Send VRChat chat messages over OSC.")
    p.add_argument(
        "message", nargs="?", help="Message to send. Omit with -i for interactive mode."
    )
    p.add_argument(
        "--host", default="127.0.0.1", help="VRChat OSC host (default: 127.0.0.1)"
    )
    p.add_argument(
        "--port", type=int, default=9000, help="VRChat OSC port (default: 9000)"
    )
    p.add_argument(
        "-i", "--interactive", action="store_true", help="Interactive mode (REPL-like)"
    )
    p.add_argument(
        "--split-size",
        type=int,
        default=120,
        help="Split long messages into chunks of this size (0 to disable). Default: 120",
    )
    p.add_argument(
        "--delay",
        type=float,
        default=0.35,
        help="Delay between chunks (seconds). Default: 0.35",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Do not send, only print what would be sent",
    )
    p.add_argument(
        "--no-override",
        action="store_true",
        help="Send only (string, enter) without the override flag (compatibility)",
    )
    return p.parse_args(list(argv))


def main(argv: Iterable[str] = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    # Simple direct host usage (no WSL redirection)
    host = args.host

    include_override = not args.no_override
    client = SimpleUDPClient(host, args.port)

    if args.interactive:
        interactive_loop(
            client, args.split_size, args.delay, include_override=include_override
        )
        return 0

    if not args.message:
        sys.stderr.write("Provide a message or use -i for interactive mode.\n")
        return 2

    run_once(
        client,
        args.message,
        split_size=args.split_size,
        delay=args.delay,
        dry_run=args.dry_run,
        include_override=include_override,
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
