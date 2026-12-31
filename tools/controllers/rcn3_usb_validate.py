#!/usr/bin/env python3
"""Offline parser/validator for RC-N3 / RC151 USB DUML captures.

Pure stdlib, no hardware: it parses bytes only and never opens a serial
port or USB device. Framing rules and command names come exclusively from
the documented 2026-12-25/26 read-only probes
(findings/controllers/rc-n3-and-rc151.md, analysis/subagents/rc-n3-probe/).

Supported inputs
- raw DUML v1 frames as seen on the lower-port CDC pipe (/dev/ttyACM0);
- LogicLink-wrapped DUML as seen on the upper port (AOA IF1 alt1):
  ``55 cc 49 57`` magic, u32 LE inner length, one raw DUML v1 frame each.

Validated per frame: sync byte, DUML v1 version nibble, header crc8,
frame crc16, sender/receiver, and the documented route table below.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "duml"))

from duml.frame import Frame, NeedMoreData, decode  # noqa: E402

LOGICLINK_MAGIC = b"\x55\xcc\x49\x57"


class ValidationIssue(NamedTuple):
    offset: int
    kind: str
    detail: str

# Module identities verified live on the RC-N3 (finding 2026-12-25/26).
SENDER_NAMES = {
    0x02: "host/mobile-app side",
    0x0E: "rc151b (RC radio module)",
    0x06: "rc151 module",
    0x2D: "rclog (RC internal log stream)",
}

# Documented command routes (cmd_set, cmd_id) from the read-only probes.
KNOWN_ROUTES = {
    (0x00, 0x00): "ping",
    (0x00, 0x01): "get-version",
    (0x00, 0x0E): "status push",
    (0x06, 0x05): "rc channels push",
    (0x06, 0x07): "machine mode",
    (0x06, 0x1E): "rc battery push",
    (0x09, 0x2C): "module identity (Sparrow TM)",
    (0x09, 0x45): "ofdm channel/nf",
    (0x09, 0x55): "cp state",
    (0x09, 0xA4): "link flag",
}


def classify(frame: Frame) -> str:
    """Best-effort documented name for a decoded frame's route."""
    return KNOWN_ROUTES.get((frame.cmd_set, frame.cmd_id), "undocumented")


def sender_name(sender: int) -> str:
    return SENDER_NAMES.get(sender, f"unknown sender {sender:#04x}")


def split_logic_link(buf: bytes) -> tuple[list[tuple[int, bytes]], list[ValidationIssue]]:
    """Walk concatenated LogicLink wrappers in *buf*.

    Returns (inners, issues): the (offset, inner-bytes) list plus framing
    issues for bad magic, truncated wrappers or trailing bytes.
    """
    inners: list[tuple[int, bytes]] = []
    issues: list[ValidationIssue] = []
    off = 0
    while off < len(buf):
        if len(buf) - off < 8:
            issues.append(ValidationIssue(off, "truncated-wrapper",
                                          f"{len(buf) - off} bytes left, need 8"))
            break
        if buf[off:off + 4] != LOGICLINK_MAGIC:
            issues.append(ValidationIssue(off, "bad-magic",
                                          f"expected 55cc4957, got {buf[off:off + 4].hex()}"))
            break
        inner_len = int.from_bytes(buf[off + 4:off + 8], "little")
        inner = buf[off + 8:off + 8 + inner_len]
        if len(inner) != inner_len:
            issues.append(ValidationIssue(
                off, "truncated",
                f"wrapper claims {inner_len} inner bytes, only {len(inner)} present"))
            break
        inners.append((off, inner))
        off += 8 + inner_len
    return inners, issues


def validate_frame(raw: bytes) -> tuple[Frame | None, str | None]:
    """Decode one raw DUML v1 frame; the frame must consume ALL of *raw*."""
    try:
        frame, used = decode(raw)
    except NeedMoreData as exc:
        return None, f"incomplete frame ({exc})"
    except Exception as exc:  # FrameError: bad sync/version/length/crc
        return None, str(exc)
    if used != len(raw):
        return None, (f"trailing bytes after frame: "
                      f"{len(raw) - used} of {len(raw)} unconsumed")
    return frame, None


def validate_wrapped(buf: bytes) -> dict:
    """Validate a LogicLink-wrapped buffer (upper port / AOA captures)."""
    if not buf:
        return {"mode": "logiclink", "wrappers": 0,
                "frames_ok": 0, "frames_failed": 1,
                "wrapper_issues": [ValidationIssue(
                    0, "empty-capture", "no bytes in capture")._asdict()],
                "frames": [{"error": "empty capture"}]}
    frames: list[dict] = []
    inners, wrapper_issues = split_logic_link(buf)
    for _offset, inner in inners:
        frame, error = validate_frame(inner)
        if frame is None:
            frames.append({"error": error})
            continue
        frames.append({
            "sender": f"{frame.sender:#04x} ({sender_name(frame.sender)})",
            "receiver": f"{frame.receiver:#04x}",
            "seq": frame.seq,
            "route": f"{frame.cmd_set:#04x}/{frame.cmd_id:#04x}",
            "command": classify(frame),
            "payload_len": len(frame.payload),
            "payload": frame.payload.hex(),
        })
    return {
        "mode": "logiclink",
        "wrappers": len(inners),
        "frames_ok": sum(1 for f in frames if "error" not in f),
        "frames_failed": (sum(1 for f in frames if "error" in f)
                          + (1 if wrapper_issues else 0)),
        "wrapper_issues": [i._asdict() for i in wrapper_issues],
        "frames": frames,
    }


def validate_stream(buf: bytes) -> dict:
    """Dispatch on capture type: LogicLink-wrapped or raw DUML v1 stream."""
    if not buf:
        return {"mode": "raw-duml", "wrappers": 0,
                "frames_ok": 0, "frames_failed": 1, "wrapper_issues": [],
                "frames": [{"error": "empty capture"}]}
    if buf[:4] == LOGICLINK_MAGIC:
        return validate_wrapped(buf)
    frames: list[dict] = []
    off = 0
    while off < len(buf):
        if buf[off] != 0x55:
            frames.append({"error": f"bad sync byte {buf[off]:#04x} "
                                    f"at offset {off}"})
            break
        try:
            frame, used = decode(buf[off:])
        except NeedMoreData as exc:
            frames.append({"error": f"incomplete frame at offset {off} ({exc})"})
            break
        except Exception as exc:
            frames.append({"error": f"frame at offset {off}: {exc}"})
            break
        frames.append({
            "sender": f"{frame.sender:#04x} ({sender_name(frame.sender)})",
            "receiver": f"{frame.receiver:#04x}",
            "seq": frame.seq,
            "route": f"{frame.cmd_set:#04x}/{frame.cmd_id:#04x}",
            "command": classify(frame),
            "payload_len": len(frame.payload),
            "payload": frame.payload.hex(),
        })
        off += used
    return {
        "mode": "raw-duml",
        "wrappers": 0,
        "frames_ok": sum(1 for f in frames if "error" not in f),
        "frames_failed": sum(1 for f in frames if "error" in f),
        "wrapper_issues": [],
        "frames": frames,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline validator for RC-N3 / RC151 DUML captures.")
    parser.add_argument("capture", type=Path,
                        help="capture file: hex bytes per line (LogicLink-wrapped)")
    parser.add_argument("--json", action="store_true", help="emit JSON report")
    args = parser.parse_args(argv)

    text = args.capture.read_text(encoding="utf-8", errors="replace")
    blob = bytes.fromhex("".join(text.split()))
    report = validate_stream(blob)
    ok = report["frames_ok"]
    bad = report["frames_failed"]
    if args.json:
        json.dump(report, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print(f"{args.capture}: wrappers={report['wrappers']} "
              f"frames_ok={ok} frames_failed={bad}")
        if report["wrapper_issues"]:
            for issue in report["wrapper_issues"]:
                print(f"  wrapper issue: {issue}")
    return 0 if bad == 0 and not report["wrapper_issues"] else 1


if __name__ == "__main__":
    sys.exit(main())
