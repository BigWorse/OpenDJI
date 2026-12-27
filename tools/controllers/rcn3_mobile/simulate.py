#!/usr/bin/env python3
"""Offline mobile-bridge demo: fixture DUML frames -> HID reports.

No hardware, no USB/serial/BLE access.  Prints one JSON object per step.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))

from hid_mapper import (  # noqa: E402
    MobileBridgeSimulator,
    WATCHDOG_DEFAULT_S,
    HidMapper,
)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--fixtures",
        default=str(HERE.parent / "fixtures" / "frames.json"),
        help="path to fixtures JSON",
    )
    args = ap.parse_args()
    data = json.loads(pathlib.Path(args.fixtures).read_text(encoding="utf-8"))
    frames = data["frames"]

    sim = MobileBridgeSimulator(HidMapper())

    def show(label: str, report) -> None:
        print(json.dumps({"step": label, **report.to_dict()}))

    # 1) LIVE frames: safely unmapped -> neutral with timeout/unmapped flags.
    t = 0.0
    report = sim.feed(bytes.fromhex(frames["live_06_01_25"]["wire_hex"]), t)
    show("live 06/01 25B (unmapped -> neutral)", report)
    report = sim.feed(bytes.fromhex(frames["live_06_27_45_a"]["wire_hex"]), t)
    show("live 06/27 45B (unmapped -> neutral)", report)
    report = sim.feed(bytes.fromhex(frames["live_06_1e_6_push"]["wire_hex"]), t)
    show("live 06/1e 6B push (status only)", report)

    # 2) PUBLIC_CLAIM frames: demo mapping using public calibration.
    t = 1.0
    report = sim.feed(bytes.fromhex(frames["public_06_01_38_moved"]["wire_hex"]), t)
    show("public 06/01 38B moved", report)
    report = sim.feed(bytes.fromhex(frames["public_06_27_58_mode_n"]["wire_hex"]), t)
    show("public 06/27 58B mode N + fn/photo", report)

    # 3) Watchdog: after the timeout everything returns to neutral.
    report = sim.tick(t + WATCHDOG_DEFAULT_S + 0.001)
    show("watchdog timeout -> neutral", report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
