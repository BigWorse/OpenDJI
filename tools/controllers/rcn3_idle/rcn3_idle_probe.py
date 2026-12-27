#!/usr/bin/env python3
"""RC-N3 (RC151B) inactivity-beep offline meter / read-only passive sketcher.

Default usage is completely offline and side-effect free:

    python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --replay <log> [--dry-run] [--json]
    python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --dry-run
    python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --list-policy [--json]
    python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --print-tier-a

A live passive listener sketch exists but is ONLY reachable with BOTH explicit
flags ``--passive-serial <dev>`` and ``--yes-passive-readonly``. It opens the
device ``O_RDONLY`` and only calls ``os.read``; there is no TX, mute, or write
code path anywhere in this tool. Never send 06/F7, 00/5A, 00/45, 06/48,
06/24, loader/OTA, calibration, or any unverified write from this track.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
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
    FamilyTimingModel,
    analyze_replay_bytes,
    analyze_replay_file,
    build_tier_a_query,
    default_policy_report,
    load_model_from_json,
    route_key,
)


def _print_policy() -> None:
    pol = default_policy_report()
    print("Allowed read-only Tier A questions (no writes):")
    for route, desc in pol["allowed_read_only_tier_a"].items():
        print(f"  {route}  {desc}")
    print("\nObserved live read-only extras (legacy logs only, not for new TX):")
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
    print("Offline-rendered Tier A request examples (NOT sent):")
    # (set, id, dst, seq, payload, note)
    examples = [
        (0x00, 0x01, 0x0E, 0x5300, b"", "00/01 get-version -> 0x0e"),
        (0x00, 0x01, 0x06, 0x5301, b"", "00/01 get-version -> 0x06"),
        (0x09, 0x2C, 0x0E, 0x5302, bytes.fromhex("544d190500000000"), "09/2c TM identity field f05 -> 0x0e"),
        (0x06, 0x01, 0x06, 0x5303, b"", "06/01 stick/status -> 0x06"),
        (0x06, 0x27, 0x06, 0x5304, b"", "06/27 detection/buttons -> 0x06"),
        (0x06, 0x1E, 0x06, 0x5305, b"", "06/1e status query -> 0x06"),
    ]
    for cs, ci, dst, seq, payload, note in examples:
        raw = build_tier_a_query(cs, ci, dst=dst, seq=seq, payload=payload)
        print(f"  {note}: {raw.hex()}")


def _format_text(result) -> str:
    d = result.to_dict()
    lines: list[str] = []
    lines.append(f"RC-N3 idle-beep replay: {d['source']}")
    lines.append(f"ok={d['ok']} dry_run={d['dry_run']} timestamps_synthetic={d['parse_info'].get('timestamps_are_synthetic')}")
    fr = d["frames"]
    lines.append(
        f"frames total={fr['total']} RX={fr['rx']} TX={fr['tx']} "
        f"routes={fr['route_counts']}"
    )
    ip = d["idle_pushes"]
    lines.append(
        f"06/1e idle pushes={ip['count']}  timestamps_s={ip['timestamps_s']} "
        f"(synthetic={ip['timestamps_synthetic']})"
    )
    if ip["intervals_s"]:
        lines.append(
            "push intervals_s="
            f"{ip['intervals_s']} min={ip['min_interval_s']} "
            f"mean={ip['mean_interval_s']} median={ip['median_interval_s']} max={ip['max_interval_s']}"
        )
    if ip["noncanonical_1e_payloads"]:
        lines.append(f"non-canonical 06/1e payloads={ip['noncanonical_1e_payloads']}")
    te = d["timing_estimate"]
    lines.append("timing estimate (HYPOTHESIS for RC-N3; RC-N1/N2 family analogy 5/6 min):")
    if te is None:
        lines.append("  no 06/1e pushes found; no timing estimate")
    else:
        lines.append(f"  confidence={te['confidence']} reliable_for_wall_clock={te['reliable_for_wall_clock']}")
        lines.append(f"  elapsed_at_last_push_s={te['elapsed_at_last_push_s']}")
        lines.append(
            f"  suggested alert={te['suggested_alert_since_anchor_s']}s "
            f"window={te['alert_window_s']}  p_alert_by_last_push={te['alert_probability_by_last_push']:.3f}"
        )
        lines.append(
            f"  suggested auto-off={te['suggested_auto_off_since_anchor_s']}s "
            f"window={te['auto_off_window_s']}  p_auto_off_by_last_push={te['auto_off_probability_by_last_push']:.3f}"
        )
        lines.append(
            f"  remaining_to_alert={te['remaining_to_alert_from_last_push_s']}s "
            f"remaining_to_auto_off={te['remaining_to_auto_off_from_last_push_s']}s"
        )
        lines.append(f"  warning: {te['hypothesis_warning']}")
    ta = d["tx_audit"]
    lines.append(
        f"TX audit: safe={ta['safe']} writes_detected={ta['writes_detected']} "
        f"forbidden={len(ta['forbidden_tx'])} unclassified={len(ta['unclassified_tx'])} "
        f"owner_gated_tx={len(ta['owner_gated_tx'])} tx_routes={ta['tx_route_counts']}"
    )
    lines.append(f"unknown frames={len(d['unknown_frames'])} malformed_frames={d['malformed_frames']}")
    if d["events"]:
        lines.append(f"events={d['events']}")
    lines.append(f"stop triggered={d['stop']['triggered']} reasons={d['stop']['reasons']}")
    return "\n".join(lines)


def run_passive_readonly(port: str, duration: float, model: FamilyTimingModel,
                         synthetic_step: float, max_malformed: int, dry_run: bool) -> int:
    """Sketch of the ONLY live mode: passive RX-only serial observation.

    There is deliberately no TX/write call in this function or module. Local
    termios raw mode (if available) only configures the host tty line
    discipline; no bytes are sent to the controller.
    """
    if dry_run:
        print(
            f"DRY RUN: would passively read {port} for {duration}s (O_RDONLY, no TX, no writes). "
            "No serial device was opened."
        )
        return 0
    import select

    fd = os.open(port, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
    data = bytearray()
    try:
        try:
            import tty  # local tty line discipline only; never writes to device
            tty.setraw(fd)
        except Exception:
            pass
        deadline = time.monotonic() + max(0.0, duration)
        while time.monotonic() < deadline:
            ready, _, _ = select.select([fd], [], [], 0.1)
            if not ready:
                continue
            try:
                chunk = os.read(fd, 4096)
            except BlockingIOError:
                continue
            if chunk:
                data.extend(chunk)
    finally:
        os.close(fd)

    result = analyze_replay_bytes(
        bytes(data),
        source=f"passive:{port}",
        model=model,
        synthetic_step=synthetic_step,
        max_malformed=max_malformed,
        direction="RX",
    )
    print(_format_text(result))
    return 0 if result.ok else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline RC-N3 idle-beep replay meter and guarded passive read-only sketch.",
        epilog=(
            "Default is offline. A serial port is only opened with BOTH "
            "--passive-serial and --yes-passive-readonly, and even then only "
            "O_RDONLY/os.read is used. Never sends mute/write commands."
        ),
    )
    parser.add_argument("--replay", metavar="LOG", help="Replay an offline DUML log/bytes file.")
    parser.add_argument("--dry-run", action="store_true", help="Plan/validate only; never open hardware.")
    parser.add_argument("--json", action="store_true", help="Machine-readable JSON output.")
    parser.add_argument("--family-json", metavar="PATH", help="Configurable family timing model JSON.")
    parser.add_argument("--synthetic-step", type=float, default=1.0,
                        help="Seconds per frame for untimestamped logs (default 1.0, synthetic only).")
    parser.add_argument("--elapsed-offset", type=float, default=0.0,
                        help="Seconds assumed elapsed before first log timestamp (default 0).")
    parser.add_argument("--max-malformed", type=int, default=0,
                        help="Allowed malformed frame count before stop (default 0).")
    parser.add_argument("--list-policy", action="store_true", help="Print allowed/forbidden routes and exit.")
    parser.add_argument("--print-tier-a", action="store_true",
                        help="Render Tier A query examples offline (nothing is sent).")
    parser.add_argument("--passive-serial", metavar="DEV",
                        help="Guarded passive RX-only serial read; requires --yes-passive-readonly.")
    parser.add_argument("--yes-passive-readonly", action="store_true",
                        help="Explicit acknowledgement required to open --passive-serial read-only.")
    parser.add_argument("--duration", type=float, default=10.0,
                        help="Passive read duration seconds (default 10).")
    args = parser.parse_args(argv)

    if args.passive_serial and args.replay:
        parser.error("--passive-serial and --replay are mutually exclusive")
    if args.dry_run is False and args.passive_serial is None and args.replay is None:
        # Offline policy/help view is side-effect free; make that explicit.
        if args.list_policy or args.print_tier_a:
            pass
        else:
            parser.error("nothing to do: pass --replay LOG, --dry-run, --list-policy, or guarded --passive-serial")

    model = load_model_from_json(args.family_json)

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
        result = analyze_replay_file(
            args.replay,
            model=model,
            dry_run=args.dry_run,
            synthetic_step=args.synthetic_step,
            elapsed_offset_s=args.elapsed_offset,
            max_malformed=args.max_malformed,
        )
        if args.json:
            print(json.dumps(result.to_dict(), indent=2, sort_keys=False))
        else:
            print(_format_text(result))
        return 0 if result.ok else 2

    if args.passive_serial:
        if not args.yes_passive_readonly:
            parser.error(
                "--passive-serial requires --yes-passive-readonly (strictly passive RX-only; no TX/writes)."
            )
        return run_passive_readonly(
            args.passive_serial,
            args.duration,
            model,
            args.synthetic_step,
            args.max_malformed,
            args.dry_run,
        )

    if args.dry_run:
        payload = {
            "dry_run": True,
            "hardware_opened": False,
            "would_send_tx": False,
            "policy": default_policy_report(),
            "timing_model": model.to_dict(),
        }
        if args.json or args.list_policy:
            print(json.dumps(payload, indent=2, sort_keys=False))
        else:
            print("DRY RUN: offline only; no serial device opened; no TX/mute/write commands exist in this tool.")
            print(f"Tier A read-only routes: {', '.join(route_key(cs, ci) for cs, ci in SAFE_READ_ONLY_TIER_A)}")
            print(f"Forbidden owner-gated writes: {', '.join(route_key(cs, ci) for cs, ci in FORBIDDEN_OWNER_GATED_WRITES)}")
            print(f"Observed read-only extras: {', '.join(route_key(cs, ci) for cs, ci in OBSERVED_LIVE_READ_ONLY_EXTRA)}")
            print(f"Owner-gated GET candidates: {', '.join(route_key(cs, ci) for cs, ci in OWNER_GATED_READ_ONLY_CANDIDATES)}")
            print("Timing model:", json.dumps(model.to_dict()))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
