#!/usr/bin/env python3
"""Offline mobile-bridge demo: fixture DUML frames -> HID reports.

No hardware, no USB/serial/BLE access.  Prints one JSON object per step.
PUBLIC_CLAIM mapping is explicitly opt-in (``allow_public_claim=True``) and
still raises the UNVERIFIED report flags; the default mapper fails safe to
neutral if a public-claim frame appears.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))

from hid_mapper import (  # noqa: E402
    HidMapper,
    MobileBridgeSimulator,
    WATCHDOG_DEFAULT_S,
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

    def show(label: str, report) -> None:
        print(json.dumps({"step": label, **report.to_dict()}))

    # 1) Default runtime mapper: LIVE frames are unmapped -> neutral, and a
    #    PUBLIC_CLAIM frame is rejected fail-safe unless explicitly opted in.
    safe = MobileBridgeSimulator(HidMapper())
    t = 0.0
    report = safe.feed(bytes.fromhex(frames["live_06_01_25"]["wire_hex"]), t)
    show("live 06/01 25B (unmapped -> neutral)", report)
    report = safe.feed(bytes.fromhex(frames["live_06_27_45_a"]["wire_hex"]), t)
    show("live 06/27 45B (unmapped -> neutral)", report)
    report = safe.feed(bytes.fromhex(frames["live_06_1e_6_push"]["wire_hex"]), t)
    show("live 06/1e 6B push (status only)", report)
    report = safe.feed(bytes.fromhex(frames["public_06_01_38_moved"]["wire_hex"]), t)
    show("public 06/01 38B default (public claim rejected -> neutral)", report)

    # 2) Offline demo opts in to PUBLIC_CLAIM; reports still carry
    #    AXES_UNVERIFIED / BUTTONS_UNVERIFIED flags.
    demo = MobileBridgeSimulator(HidMapper(allow_public_claim=True))
    t = 1.0
    report = demo.feed(bytes.fromhex(frames["public_06_01_38_moved"]["wire_hex"]), t)
    show("public 06/01 38B moved (opt-in, unverified)", report)
    report = demo.feed(bytes.fromhex(frames["public_06_27_58_mode_n"]["wire_hex"]), t)
    show("public 06/27 58B mode N + fn/photo (opt-in, unverified)", report)

    # 3) Watchdog: after the timeout everything returns to neutral.
    report = demo.tick(t + WATCHDOG_DEFAULT_S + 0.001)
    show("watchdog timeout -> neutral", report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
