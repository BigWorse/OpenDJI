"""Offline-only CLI for RC-N3 DUML decoding / replay / poll-frame output.

There is intentionally NO live-serial option.  No serial port, USB device or
``/dev/uinput`` node is opened automatically (or at all by this CLI).
"""

from __future__ import annotations

import argparse
import json
import sys

from .hid import (
    HID_REPORT_SIZE,
    VirtualJoystick,
    apply_message_to_joystick,
)
from .polls import (
    build_rc_channels_poll,
    build_rc_detection_poll,
)
from .replay import replay_file

OWNER_GATE_WARNING = (
    "WARNING: OFFLINE/STATIC MODE ONLY. This tool never opens a serial port, "
    "USB device or /dev/uinput. Live T2/T4 against RC-N3 require explicit "
    "OWNER-GATE: aircraft off/disconnected; T4 06/24 01/00 is a WRITE that "
    "needs owner approval, baseline capture and guaranteed 00 restore. "
    "Never send 06/24 to 0x0e."
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rcn3_host",
        description=(
            "Offline RC-N3 DUML decoder / replay / virtual joystick model "
            "(no serial or hardware access)."
        ),
    )
    parser.add_argument(
        "--replay",
        metavar="PATH",
        help="Replay a local log or fixture file (raw wire hex or log text).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Explicit dry-run marker (always on in this offline build; no "
            "backend is ever opened)."
        ),
    )
    parser.add_argument(
        "--emit-polls",
        action="store_true",
        help="Print read-only T2 poll frames 06/01 and 06/27 (offline bytes).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON instead of text.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=0.5,
        help="Virtual joystick watchdog timeout in seconds (default 0.5).",
    )
    parser.add_argument(
        "--allow-unverified-public-mapping",
        action="store_true",
        help=(
            "Opt-in: feed PUBLIC_CLAIM 38 B axis candidates to the joystick "
            "model. Live 25 B/45 B/6 B formats stay unmapped/neutral."
        ),
    )
    return parser


def run(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.replay and not args.emit_polls:
        parser.print_help()
        parser.error("nothing to do: pass --replay PATH and/or --emit-polls")

    print(OWNER_GATE_WARNING, file=sys.stderr)

    polls = []
    if args.emit_polls:
        p1 = build_rc_channels_poll(seq=0x5300)
        p2 = build_rc_detection_poll(seq=0x5301)
        polls = [p1, p2]
        if not args.json:
            print("# Read-only T2 poll frames (offline bytes; send only under owner gate)")
            for p in polls:
                print(f"{p.route[0]:02x}/{p.route[1]:02x} seq={p.seq:#06x} {p.name}: {p.hex}")

    replay_result = None
    joystick_reports = []
    joystick = VirtualJoystick(timeout=args.timeout)
    if args.replay:
        replay_result = replay_file(args.replay)
        t = 0.0
        for idx, message in enumerate(replay_result.messages):
            applied = apply_message_to_joystick(
                joystick,
                message,
                allow_unverified_public_mapping=args.allow_unverified_public_mapping,
                timestamp=t,
            )
            t += 0.1
            joystick_reports.append((message, applied, joystick.tick(t)))
        # Demonstrate neutral-on-timeout: advance past watchdog timeout.
        final_time = (t if replay_result.messages else 0.0) + args.timeout + 0.001
        final_report = joystick.tick(final_time)
        if not args.json:
            print(
                f"# replayed {len(replay_result.events)} events, "
                f"{len(replay_result.messages)} frames, "
                f"garbage={replay_result.stats.garbage_bytes}B, "
                f"resync={replay_result.stats.resync_events}, "
                f"crc_errors={replay_result.stats.crc_errors}, "
                f"trailing={len(replay_result.trailing)}B, "
                f"ignored_lines={replay_result.ignored_lines}"
            )
            for message in replay_result.messages:
                print(message.summary())
                print(f"  raw={message.payload.hex()}")
                for cand in message.candidates:
                    print(
                        f"  cand {cand.name}@{cand.payload_offset}={cand.value!r} "
                        f"({cand.confidence})"
                    )
                for note in message.notes:
                    print(f"  note: {note}")
            print(
                f"# virtual joystick: report_size={HID_REPORT_SIZE}B "
                f"final_neutral={final_report.neutral} "
                f"final_timed_out={final_report.timed_out} "
                f"final_hex={final_report.to_bytes().hex()}"
            )
    else:
        final_report = joystick.tick(args.timeout + 0.001)
        if not args.json:
            print(
                f"# virtual joystick (no input): neutral={final_report.neutral} "
                f"timed_out={final_report.timed_out}"
            )

    if args.json:
        payload = {
            "offline_only": True,
            "warning": OWNER_GATE_WARNING,
            "dry_run": bool(args.dry_run),
            "polls": [
                {
                    "route": f"{p.route[0]:02x}/{p.route[1]:02x}",
                    "seq": p.seq,
                    "name": p.name,
                    "wire_hex": p.hex,
                }
                for p in polls
            ],
            "replay": replay_result.to_dict() if replay_result else None,
            "joystick_final": final_report.to_dict(),
        }
        print(json.dumps(payload, indent=2))
    return 0


def main() -> None:  # console script entry point
    raise SystemExit(run())
