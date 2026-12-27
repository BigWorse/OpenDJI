"""Offline CLI entry point; all operations are in-memory on hex strings."""

from __future__ import annotations

import argparse
import json
import sys

from .compat_matrix import as_jsonable, render_markdown
from .hid_map import HidMapper
from .rc3_protocol import (
    FrameError,
    classify_stick_payload,
    decode_duss_parameter_payload,
    decode_rm_frame,
)
from .simulator import VirtualGamepad


def _hex(text: str) -> bytes:
    cleaned = text.strip().replace(" ", "").replace(":", "").replace("_", "")
    if cleaned.lower().startswith("0x"):
        cleaned = cleaned[2:]
    if "0x" in cleaned.lower():
        raise ValueError("only a leading 0x prefix is allowed")
    if not cleaned or len(cleaned) % 2:
        raise ValueError("hex input must contain an even number of digits")
    return bytes.fromhex(cleaned)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_rm = sub.add_parser("decode-rm", help="decode a 20-byte RM 0x96 frame (hex)")
    p_rm.add_argument("hex")

    p_stick = sub.add_parser("decode-stick", help="decode/classify a 13-byte payload (hex)")
    p_stick.add_argument("hex")

    p_duss = sub.add_parser("decode-duss25", help="decode a 25-byte DUSS 06/05 payload (hex)")
    p_duss.add_argument("hex")

    p_matrix = sub.add_parser("matrix", help="print the controller compatibility matrix")
    p_matrix.add_argument("--json", action="store_true")

    p_sim = sub.add_parser("simulate", help="decode one RM frame and print HID report JSON")
    p_sim.add_argument("hex")
    p_sim.add_argument("--tx-mode", type=int, default=2)
    p_sim.add_argument("--timeout", type=float, default=0.25)

    args = parser.parse_args(argv)
    try:
        if args.command == "decode-rm":
            obj = decode_rm_frame(_hex(args.hex)).to_dict()
        elif args.command == "decode-stick":
            obj = classify_stick_payload(_hex(args.hex)).to_dict()
        elif args.command == "decode-duss25":
            obj = decode_duss_parameter_payload(_hex(args.hex)).to_dict()
        elif args.command == "matrix":
            if args.json:
                print(json.dumps(as_jsonable(), indent=2))
            else:
                print(render_markdown())
            return 0
        elif args.command == "simulate":
            sim = VirtualGamepad(
                mapper=HidMapper(tx_mode=args.tx_mode),
                watchdog_timeout_s=args.timeout,
            )
            sim.start(0.0)
            report = sim.feed_rm_frame(_hex(args.hex), 0.0)
            if report is None:
                print(json.dumps({"accepted": False, "last_report": sim.last_report.to_dict()}))
                return 0
            neutral = sim.tick(args.timeout)
            obj = {
                "accepted": True,
                "report": report.to_dict(),
                "watchdog_neutral": None if neutral is None else neutral.to_dict(),
            }
        else:  # pragma: no cover
            parser.error("unknown command")
    except (FrameError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(obj, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
