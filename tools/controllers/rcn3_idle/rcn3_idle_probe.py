#!/usr/bin/env python3
"""RC-N3 (RC151B) inactivity-beep offline meter / guarded passive logger.

Default usage is completely offline and side-effect free:

    python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --replay <log> [--dry-run] [--json]
    python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --dry-run
    python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --list-policy [--json]
    python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --print-tier-a

Offline file inputs (--replay, --family-json) accept ONLY bounded regular
files; char/block devices and FIFOs are rejected before open.

A passive live logger exists but is ONLY reachable with ALL explicit flags
``--passive-serial <dev>``, ``--yes-passive-readonly`` and ``--passive-log
<file>``. It opens the device ``O_RDONLY`` and only calls ``os.read`` for
device data, logs every received frame with monotonic+wall-clock timestamps,
supports EVENT annotations via ``--passive-events <file>``, and has no TX,
mute, or DUML write code path anywhere. Host tty termios configuration is
saved/restored and may cause USB control transfers (SET_LINE_CODING etc.).
Never send 06/F7, 00/5A, 00/45, 06/48, 06/24, 00/0B, loader/OTA, calibration,
or any unverified write from this track.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import select
import sys
import time

_HERE = pathlib.Path(__file__).resolve()
for _cand in (_HERE.parents[1], _HERE.parents[2] / "duml"):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from rcn3_idle.core import (  # noqa: E402
    FORBIDDEN_OWNER_GATED_WRITES,
    OBSERVED_LIVE_READ_ONLY_EXTRA,
    OWNER_GATED_READ_ONLY_CANDIDATES,
    SAFE_READ_ONLY_TIER_A,
    DUMLLogRecorder,
    FamilyTimingModel,
    UnsafePathError,
    analyze_replay_file,
    build_tier_a_query,
    default_policy_report,
    load_model_from_json,
    route_key,
)


def _print_policy() -> None:
    pol = default_policy_report()
    print("Allowed read-only Tier A questions (no writes; validated shape):")
    for route, desc in pol["allowed_read_only_tier_a"].items():
        print(f"  {route}  {desc}")
    print("\nObserved live read-only extras (legacy replay only, not for new TX):")
    for route, desc in pol["observed_live_read_only_extra"].items():
        print(f"  {route}  {desc}")
    print("\nFORBIDDEN / owner-gated unverified writes (do NOT send):")
    for route, desc in pol["forbidden_owner_gated_writes"].items():
        print(f"  {route}  {desc}")
    print("\nOwner-gated read-only GET candidates (NOT Tier A, never auto-sent):")
    for route, desc in pol["owner_gated_read_only_candidates"].items():
        print(f"  {route}  {desc}")
    print("\nNotes:")
    for note in pol["notes"]:
        print(f"  - {note}")


def _print_tier_a_queries() -> None:
    print("Offline-rendered Tier A request examples (NOT sent; payload/dst validated):")
    examples = [
        (0x00, 0x01, 0x0E, 0x5300, b"", "00/01 get-version -> 0x0e"),
        (0x00, 0x01, 0x06, 0x5301, b"", "00/01 get-version -> 0x06"),
        (0x09, 0x2C, 0x0E, 0x5302, bytes.fromhex("544d190500000000"), "09/2c TM identity field f05 -> 0x0e"),
        (0x09, 0x2C, 0x0E, 0x5303, bytes.fromhex("544d190600000000"), "09/2c TM identity field f06 -> 0x0e"),
        (0x06, 0x01, 0x06, 0x5304, b"", "06/01 stick/status -> 0x06"),
        (0x06, 0x27, 0x06, 0x5305, b"", "06/27 detection/buttons -> 0x06"),
        (0x06, 0x1E, 0x06, 0x5306, b"", "06/1e status query -> 0x06"),
    ]
    for cs, ci, dst, seq, payload, note in examples:
        raw = build_tier_a_query(cs, ci, dst=dst, seq=seq, payload=payload)
        print(f"  {note}: {raw.hex()}")


def _format_text(result) -> str:
    d = result.to_dict()
    lines: list[str] = []
    lines.append(f"RC-N3 idle-beep replay: {d['source']}")
    ts = d["timestamps"]
    lines.append(
        f"ok={d['ok']} dry_run={d['dry_run']} timestamps_synthetic={ts['synthetic']} "
        f"timestamps_valid={ts['valid']} mixed={ts['mixed']} non_monotonic={ts['non_monotonic']}"
    )
    fr = d["frames"]
    lines.append(
        f"frames total={fr['total']} RX={fr['rx']} TX={fr['tx']} "
        f"rx_routes={fr['rx_route_counts']} tx_routes={fr['tx_route_counts']}"
    )
    sp = d["status_pushes_06_1e"]
    lines.append(
        f"06/1e status pushes total={sp['count']} passive={sp['passive_count']} "
        f"poll_related={sp['poll_related_count']} (synthetic={sp['timestamps_synthetic']})"
    )
    lines.append(f"  note: {sp['note']}")
    if sp["intervals_s"]:
        lines.append(
            "passive push intervals_s="
            f"{sp['intervals_s']} min={sp['min_interval_s']} "
            f"mean={sp['mean_interval_s']} median={sp['median_interval_s']} max={sp['max_interval_s']}"
        )
    if sp["noncanonical_1e_payloads"]:
        lines.append(f"non-canonical 06/1e payloads={sp['noncanonical_1e_payloads']}")
    if sp["other_06_1e_frames"]:
        lines.append(f"other 06/1e frames={sp['other_06_1e_frames']}")
    te = d["timing_estimate"]
    lines.append("timing estimate (HYPOTHESIS for RC-N3; RC-N1/N2 family analogy 5/6 min):")
    if te is None:
        lines.append("  no passive 06/1e status pushes found; no timing estimate")
    else:
        lines.append(
            f"  confidence={te['confidence']} reliable_for_wall_clock={te['reliable_for_wall_clock']} "
            f"anchor={te['anchor_source']} anchor_time_s={te['anchor_time_s']}"
        )
        lines.append(f"  elapsed_at_last_push_s={te['elapsed_at_last_push_s']}")
        lines.append(
            f"  suggested alert={te['suggested_alert_since_anchor_s']}s "
            f"window={te['alert_window_s']}"
        )
        lines.append(
            f"  suggested auto-off={te['suggested_auto_off_since_anchor_s']}s "
            f"window={te['auto_off_window_s']}"
        )
        if te["alert_probability_by_last_push"] is None:
            lines.append("  probabilities/remaining: n/a (unreliable/synthetic timestamps)")
        else:
            lines.append(
                f"  illustrative p_alert_by_last_push={te['alert_probability_by_last_push']:.2f} "
                f"p_auto_off_by_last_push={te['auto_off_probability_by_last_push']:.2f} "
                "(uncalibrated prior, NOT measured)"
            )
            lines.append(
                f"  remaining_to_alert={te['remaining_to_alert_from_last_push_s']}s "
                f"remaining_to_auto_off={te['remaining_to_auto_off_from_last_push_s']}s"
            )
        lines.append(f"  probability_note: {te['probability_note']}")
        lines.append(f"  warning: {te['hypothesis_warning']}")
        lines.append(f"  anchor_note: {te['anchor']}")
    ta = d["tx_audit"]
    lines.append(
        f"TX audit: safe={ta['safe']} writes_detected={ta['writes_detected']} "
        f"non_readonly_tx_detected={ta['non_readonly_tx_detected']} "
        f"approved_read_only={ta['approved_read_only_tx_count']} "
        f"forbidden={len(ta['forbidden_tx'])} owner_gated={len(ta['owner_gated_tx'])} "
        f"unapproved={len(ta['unapproved_tx'])} unclassified={len(ta['unclassified_tx'])} "
        f"tx_routes={ta['tx_route_counts']}"
    )
    lines.append(f"unknown RX frames={len(d['unknown_frames'])} malformed_frames={d['malformed_frames']}")
    if d["events"]:
        lines.append(f"events={d['events']}")
    lines.append(f"stop triggered={d['stop']['triggered']} reasons={d['stop']['reasons']}")
    return "\n".join(lines)


def _configure_raw_tty(fd: int):
    """Save termios, set raw mode; return saved attrs (or None)."""
    try:
        import termios
        import tty
    except Exception as exc:  # pragma: no cover - platform dependent
        print(
            f"warning: termios/tty unavailable ({exc}); host tty defaults left unchanged",
            file=sys.stderr,
        )
        return None
    saved = None
    try:
        saved = termios.tcgetattr(fd)
        tty.setraw(fd)
        return saved
    except Exception as exc:
        print(f"warning: could not set host tty raw mode ({exc})", file=sys.stderr)
        return saved


def _restore_tty(fd: int, saved) -> None:
    if saved is None:
        return
    try:
        import termios
        termios.tcsetattr(fd, termios.TCSANOW, saved)
    except Exception as exc:  # pragma: no cover - platform dependent
        print(f"warning: could not restore host tty termios ({exc})", file=sys.stderr)


def run_passive_readonly(
    port: str,
    duration: float,
    model: FamilyTimingModel,
    synthetic_step: float,
    max_malformed: int,
    dry_run: bool,
    log_path: str | None = None,
    events_path: str | None = None,
) -> int:
    """Guarded passive RX-only data-plane logger (timestamped log to file).

    No DUML TX/write call exists here. Host tty termios changes are saved and
    restored; they may result in USB control transfers depending on driver.
    """
    if dry_run:
        print(
            f"DRY RUN: would passively read {port} for {duration}s (O_RDONLY data-plane, "
            f"no DUML TX/writes) and write timestamped log to {log_path or '<required --passive-log>'}; "
            f"events file: {events_path or '<none>'}. No serial device or log file was opened."
        )
        return 0
    if not log_path:
        print("error: --passive-serial requires --passive-log PATH in live mode", file=sys.stderr)
        return 2

    start_mono = time.monotonic()
    start_wall = time.time()
    try:
        recorder = DUMLLogRecorder(
            log_path,
            start_wall=start_wall,
            start_mono=start_mono,
            event_path=events_path,
        )
    except (OSError, UnsafePathError, ValueError) as exc:
        print(f"error: cannot create passive log: {exc}", file=sys.stderr)
        return 2

    fd: int | None = None
    saved_termios = None
    read_error: str | None = None
    try:
        fd = os.open(port, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
        saved_termios = _configure_raw_tty(fd)
        deadline = start_mono + max(0.0, duration)
        while True:
            now = time.monotonic()
            if now >= deadline:
                break
            timeout = min(0.1, max(0.0, deadline - now))
            ready, _, _ = select.select([fd], [], [], timeout)
            mono_now = time.monotonic() - start_mono
            wall_now = time.time()
            if ready:
                try:
                    chunk = os.read(fd, 4096)
                except BlockingIOError:
                    chunk = b""
                if chunk:
                    recorder.record_bytes(chunk, mono_now, wall_now)
            recorder.poll_event_file(mono_now, wall_now)
    except Exception as exc:
        read_error = str(exc)
        print(f"error during passive read: {exc}", file=sys.stderr)
        try:
            recorder.record_event("error", str(exc), time.monotonic() - start_mono, time.time())
        except Exception:
            pass
    finally:
        if fd is not None:
            try:
                _restore_tty(fd, saved_termios)
            finally:
                try:
                    os.close(fd)
                except OSError:
                    pass
        recorder.close()

    result = analyze_replay_file(
        log_path,
        model=model,
        synthetic_step=synthetic_step,
        max_malformed=max_malformed,
    )
    print(_format_text(result))
    print(f"timestamped passive log saved to: {log_path}")
    if read_error is not None:
        return 2
    return 0 if result.ok else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline RC-N3 idle-beep replay meter and guarded timestamped passive logger.",
        epilog=(
            "Default is offline. Offline readers accept regular files only. "
            "A serial port is only opened with --passive-serial, --yes-passive-readonly "
            "and --passive-log; even then it is O_RDONLY data-plane with no DUML TX/write path."
        ),
    )
    parser.add_argument("--replay", metavar="LOG", help="Replay an offline regular DUML log/bytes file.")
    parser.add_argument("--dry-run", action="store_true", help="Plan/validate only; never open hardware or write logs.")
    parser.add_argument("--json", action="store_true", help="Machine-readable JSON output.")
    parser.add_argument("--family-json", metavar="PATH", help="Configurable family timing model JSON (regular file only).")
    parser.add_argument("--synthetic-step", type=float, default=1.0,
                        help="Seconds per frame for untimestamped logs (default 1.0, synthetic only).")
    parser.add_argument("--elapsed-offset", type=float, default=0.0,
                        help="Seconds assumed elapsed before log anchor (default 0); prefer EVENT power-on/user-input.")
    parser.add_argument("--max-malformed", type=int, default=0,
                        help="Allowed malformed frame count before stop (default 0).")
    parser.add_argument("--list-policy", action="store_true", help="Print allowed/forbidden routes and exit.")
    parser.add_argument("--print-tier-a", action="store_true",
                        help="Render validated Tier A query examples offline (nothing is sent).")
    parser.add_argument("--passive-serial", metavar="DEV",
                        help="Guarded passive RX-only serial read; requires --yes-passive-readonly and --passive-log.")
    parser.add_argument("--yes-passive-readonly", action="store_true",
                        help="Explicit acknowledgement required to open --passive-serial read-only.")
    parser.add_argument("--passive-log", metavar="FILE",
                        help="Timestamped passive log output file (created exclusively; required live).")
    parser.add_argument("--passive-events", metavar="FILE",
                        help="Regular event file tailed during passive read (append lines like 'EVENT beep').")
    parser.add_argument("--duration", type=float, default=10.0,
                        help="Passive read duration seconds (default 10).")
    args = parser.parse_args(argv)

    # Validate all guarded/mutually-exclusive flags BEFORE early offline branches.
    if args.passive_serial and args.replay:
        parser.error("--passive-serial and --replay are mutually exclusive")
    if args.passive_serial and not args.yes_passive_readonly:
        parser.error(
            "--passive-serial requires --yes-passive-readonly (read-only data-plane; no DUML TX/writes)."
        )
    if args.yes_passive_readonly and not args.passive_serial:
        parser.error("--yes-passive-readonly is only valid together with --passive-serial")
    if args.passive_serial and not args.dry_run and not args.passive_log:
        parser.error("--passive-serial live mode requires --passive-log FILE (timestamped log).")
    if (
        args.passive_serial is None
        and args.replay is None
        and not args.dry_run
        and not args.list_policy
        and not args.print_tier_a
    ):
        parser.error("nothing to do: pass --replay LOG, --dry-run, --list-policy, or guarded --passive-serial")

    try:
        model = load_model_from_json(args.family_json)
    except (UnsafePathError, OSError, ValueError) as exc:
        print(f"error: family-json rejected: {exc}", file=sys.stderr)
        return 2

    if args.list_policy:
        if args.json:
            print(json.dumps(
                {"policy": default_policy_report(), "timing_model": model.to_dict()},
                indent=2,
                sort_keys=False,
            ))
        else:
            _print_policy()
        return 0
    if args.print_tier_a:
        _print_tier_a_queries()
        return 0

    if args.replay:
        try:
            result = analyze_replay_file(
                args.replay,
                model=model,
                dry_run=args.dry_run,
                synthetic_step=args.synthetic_step,
                elapsed_offset_s=args.elapsed_offset,
                max_malformed=args.max_malformed,
            )
        except (UnsafePathError, OSError, ValueError) as exc:
            print(f"error: replay rejected: {exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(result.to_dict(), indent=2, sort_keys=False))
        else:
            print(_format_text(result))
        return 0 if result.ok else 2

    if args.passive_serial:
        return run_passive_readonly(
            args.passive_serial,
            args.duration,
            model,
            args.synthetic_step,
            args.max_malformed,
            args.dry_run,
            log_path=args.passive_log,
            events_path=args.passive_events,
        )

    if args.dry_run:
        payload = {
            "dry_run": True,
            "mode": "dry_run_plan",
            "would_open_serial": bool(args.passive_serial),
            "would_send_tx": False,
            "policy": default_policy_report(),
            "timing_model": model.to_dict(),
        }
        if args.json or args.list_policy:
            print(json.dumps(payload, indent=2, sort_keys=False))
        else:
            print("DRY RUN plan only: offline; no serial device/log file opened; no DUML TX/write code path.")
            print(f"Tier A read-only routes: {', '.join(route_key(cs, ci) for cs, ci in SAFE_READ_ONLY_TIER_A)}")
            print(f"Forbidden/owner-gated routes: {', '.join(route_key(cs, ci) for cs, ci in FORBIDDEN_OWNER_GATED_WRITES)}")
            print(f"Observed read-only extras (legacy): {', '.join(route_key(cs, ci) for cs, ci in OBSERVED_LIVE_READ_ONLY_EXTRA)}")
            print(f"Owner-gated GET candidates: {', '.join(route_key(cs, ci) for cs, ci in OWNER_GATED_READ_ONLY_CANDIDATES)}")
            print("Timing model:", json.dumps(model.to_dict()))
            print("Note: 00/0b is FORBIDDEN (uav_general_set_reboot_device / Reboot Chip).")
            print("Note: old probe_rcn3.py is UNSAFE to reuse (opens O_RDWR and sends 00/0b).")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
