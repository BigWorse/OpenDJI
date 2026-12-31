#!/usr/bin/env python3
"""Build deterministic offline RC-N3 fixtures (synthetic wire frames).

No hardware, no USB/serial access.  LIVE payload hex strings are transcribed
from /home/lenny/.opendji-safe/rc-n3-live-20261225/logs/*.txt; the enclosing
DUML frames are synthesised offline with the repository codec.  PUBLIC_*
payloads are synthetic constructions of the public-claim layouts.
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parents[3] / "duml"))

from rcn3_duml import Frame  # noqa: E402
from duml.frame import encode  # noqa: E402


def _frame(sender: int, receiver: int, seq: int, cmd_type: int,
           cmd_set: int, cmd_id: int, payload_hex: str) -> dict:
    payload = bytes.fromhex(payload_hex)
    wire = encode(Frame(sender, receiver, seq, cmd_type, cmd_set, cmd_id, payload))
    return {
        "payload_hex": payload.hex(),
        "payload_len": len(payload),
        "wire_hex": wire.hex(),
        "wire_len": len(wire),
    }


def main() -> int:
    out: dict = {
        "description": (
            "Offline RC-N3 fixtures. Wire frames are synthetic DUML v1 frames "
            "built with tools/duml codec; LIVE payloads are transcribed from "
            "the 2026-12-25 read-only logs; PUBLIC payloads encode public-claim "
            "layouts and must not be assumed valid on our firmware."
        ),
        "frames": {},
    }

    # --- LIVE variants (payloads transcribed from live logs) ---
    live25 = "00000004000004000004000004000004000004000004000004"
    assert len(bytes.fromhex(live25)) == 25
    live45_a = (
        "002000000038084708e707c70747070000100017"
        "00000000000000000000000000000000000000000000000000"
    )
    live45_b = (
        "002000000038084708e707c80747070000100018"
        "00000000000000000000000000000000000000000000000000"
    )
    assert len(bytes.fromhex(live45_a)) == 45
    assert len(bytes.fromhex(live45_b)) == 45
    live6 = "280a00006401"
    assert len(bytes.fromhex(live6)) == 6

    out["frames"]["live_06_01_25"] = {
        "source": "LIVE",
        "log_ref": "logs/01-probe.txt; logs/02-sticks.txt",
        "note": "06/01 reply 25 B (0x0e -> 0x2a in logs/01-probe.txt)",
        **_frame(0x0E, 0x2A, 0x5009, 0x80, 0x06, 0x01, live25),
    }
    out["frames"]["live_06_27_45_a"] = {
        "source": "LIVE",
        "log_ref": "logs/01-probe.txt",
        "note": "06/27 reply 45 B with byte 19 = 0x17 (logs/01-probe.txt)",
        **_frame(0x06, 0x2A, 0x500A, 0x80, 0x06, 0x27, live45_a),
    }
    out["frames"]["live_06_27_45_b"] = {
        "source": "LIVE",
        "log_ref": "logs/02-sticks.txt",
        "note": "06/27 reply 45 B with byte 19 = 0x18 (logs/02-sticks.txt)",
        **_frame(0x06, 0x2A, 0x5203, 0x80, 0x06, 0x27, live45_b),
    }
    out["frames"]["live_06_1e_6_push"] = {
        "source": "LIVE",
        "log_ref": "logs/01-probe.txt; logs/02-sticks.txt",
        "note": "06/1e push 6 B (0x06 -> 0x0a, seq 1, type 0x20)",
        **_frame(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, live6),
    }

    # --- PUBLIC_CLAIM layouts (synthetic payloads) ---
    p38_center = bytearray(38)
    p38_center[0] = 0x00
    for off in (13, 16, 19, 22, 25):
        p38_center[off : off + 2] = (1024).to_bytes(2, "little")

    p38_moved = bytearray(p38_center)
    for off, val in zip((13, 16, 19, 22, 25), (1684, 364, 1024, 512, 1536)):
        p38_moved[off : off + 2] = val.to_bytes(2, "little")

    p58_n = bytearray(58)
    p58_n[28] = 0x10  # N mode
    p58_n[29] = 0x06  # Fn + photo/video

    p58_c = bytearray(58)
    p58_c[28] = 0x20  # C mode
    p58_c[29] = 0xE0  # shutter (0x60) + pause (0x80)

    p19 = bytearray(19)
    p19[15] = 87

    out["frames"]["public_06_01_38_center"] = {
        "source": "PUBLIC_CLAIM",
        "note": "38 B layout, axes at 13/16/19/22/25 all 1024",
        **_frame(0x06, 0x2A, 0x6000, 0x80, 0x06, 0x01, bytes(p38_center).hex()),
    }
    out["frames"]["public_06_01_38_moved"] = {
        "source": "PUBLIC_CLAIM",
        "note": "38 B layout, axes = 1684,364,1024,512,1536",
        **_frame(0x06, 0x2A, 0x6001, 0x80, 0x06, 0x01, bytes(p38_moved).hex()),
    }
    out["frames"]["public_06_27_58_mode_n"] = {
        "source": "PUBLIC_CLAIM",
        "note": "58 B layout, mode N (byte 28=0x10), buttons fn+photo (0x06)",
        **_frame(0x06, 0x2A, 0x6002, 0x80, 0x06, 0x27, bytes(p58_n).hex()),
    }
    out["frames"]["public_06_27_58_mode_c"] = {
        "source": "PUBLIC_CLAIM",
        "note": "58 B layout, mode C (byte 28=0x20), buttons 0xE0",
        **_frame(0x06, 0x2A, 0x6003, 0x80, 0x06, 0x27, bytes(p58_c).hex()),
    }
    out["frames"]["public_06_1e_19"] = {
        "source": "PUBLIC_CLAIM",
        "note": "19 B status layout, battery byte 15 = 87",
        **_frame(0x06, 0x2A, 0x6004, 0x80, 0x06, 0x1E, bytes(p19).hex()),
    }

    path = HERE.parent / "frames.json"
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {path} ({len(out['frames'])} frames)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
