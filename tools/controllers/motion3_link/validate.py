#!/usr/bin/env python3
"""Offline validator CLI for Motion 3 (RC221) link logs and frame captures.

Read-only: it only reads the files you pass it. No device, no RF, no writes.

Usage:
    python3 tools/controllers/motion3_link/validate.py [--format auto|log|hex]
                                                       [--no-crc] [--strict] FILE...

- log format: one log line per line; "#" comments and blanks are skipped.
- hex format: hex bytes, whitespace separated; optional "offset:" prefixes
  and "#" comments are ignored (e.g. `0000: 96 14 00 ...`).

Exit code is 0 unless --strict is given and any INVALID_*, TRUNCATED or
OUT_OF_ORDER verdict was produced.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from motion3_link.frames import FrameKind, StreamValidator  # noqa: E402
from motion3_link.fsm import SessionFSM  # noqa: E402
from motion3_link.logparse import LogKind, parse_log_text  # noqa: E402


def parse_hex_text(text: str) -> bytes:
    out = bytearray()
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        if ":" in line:  # drop "offset:" prefix
            line = line.split(":", 1)[1]
        out.extend(int(tok, 16) for tok in line.split())
    return bytes(out)


def validate_log(path, strict):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    events, unparsed = parse_log_text(text)
    fsm = SessionFSM()
    bad = 0
    for ev in events:
        if ev.kind == LogKind.UNPARSED:
            if not ev.fields.get("blank"):
                unparsed += 0  # already counted
                print(f"{path}:{ev.line_no}: UNPARSED  {ev.raw.strip()[:100]}")
            continue
        print(f"{path}:{ev.line_no}: {ev.kind.value:<18} {ev.fields}")
        fsm.handle_log(ev)
    print(f"--- {path}: link={fsm.link.value} stick={fsm.stick.value} pair={fsm.pair.value} "
          f"rc_code={fsm.rc_code!r} rc_type={fsm.rc_type} out_of_order={fsm.out_of_order} "
          f"errors={fsm.errors} unparsed={unparsed}")
    for t in fsm.transitions:
        print(f"    transition [{t.fsm}] {t.from_state} -> {t.to_state}  ({t.reason})")
    bad = fsm.out_of_order + fsm.errors
    return bad, unparsed


def validate_hex(path, crc, strict):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        data = parse_hex_text(fh.read())
    sv = StreamValidator(crc=crc)
    events = sv.feed(data) + sv.flush()
    bad = 0
    for ev in events:
        mark = ""
        if ev.kind in (FrameKind.INVALID_LENGTH, FrameKind.INVALID_CHECKSUM,
                       FrameKind.TRUNCATED, FrameKind.OUT_OF_ORDER):
            bad += 1
            mark = "  <<<"
        elif ev.kind == FrameKind.UNSUPPORTED_TYPE:
            bad += 1
            mark = "  (dropped by agent)"
        fields = {k: fv.value for k, fv in ev.fields.items()}
        print(f"{path} @{ev.offset:#06x}: {ev.kind.value:<20} {fields} {ev.detail}{mark}")
    print(f"--- {path}: {len(events)} events, {bad} invalid/truncated/out-of-order/unsupported")
    return bad, 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--format", choices=["auto", "log", "hex"], default="auto")
    ap.add_argument("--no-crc", action="store_true",
                    help="skip CRC verification (v1 CRC polynomials are undocumented)")
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 if any invalid/truncated/out-of-order verdict occurred")
    args = ap.parse_args(argv)

    bad_total = 0
    for path in args.files:
        fmt = args.format
        if fmt == "auto":
            fmt = "hex" if path.endswith((".hex", ".bin")) else "log"
        if fmt == "log":
            bad, _ = validate_log(path, args.strict)
        else:
            bad, _ = validate_hex(path, crc=not args.no_crc, strict=args.strict)
        bad_total += bad
    if args.strict and bad_total:
        print(f"STRICT: {bad_total} problem verdicts")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
