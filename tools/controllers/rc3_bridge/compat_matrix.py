"""Structured compatibility matrix: RC-N3 vs FPV RC3 (rc171) vs Motion 3.

All facts come from local findings/public references documented in
tools/controllers/rc3_bridge/REPORT.md. This module performs no I/O.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any


@dataclass(frozen=True)
class ControllerProfile:
    key: str
    product_identity: str
    usb_host: str
    transport: str
    stick_payload: str
    channel_encoding: str
    protocol_mode_bits: str
    observed_payload_lengths: str
    bridge_role: str
    evidence: str


PROFILES: dict[str, ControllerProfile] = {
    "rc_n3": ControllerProfile(
        key="rc_n3",
        product_identity="RC151B; live rc151b rc ver.a (0x0e), rc151 (0x06)",
        usb_host="Bottom 2ca3:1020 C5 bcd0404: ff/43/01 + 2 CDC-ACM; top iAP/LogicLink",
        transport="DUML v1 on CDC-ACM 115200, targets 0x06 and 0x0e (Sparrow2)",
        stick_payload="DUML 06/01 and 06/27 payloads (not GFSK 13-byte stick body)",
        channel_encoding="Published 06/01 38 B has five u16 LE axes @13/16/19/22/25; live 25 B is 00 + 8x 00 00 04 (offset mapping unverified)",
        protocol_mode_bits="No GFSK protocol-mode field in USB DUML; 06/27 mode byte differs by firmware",
        observed_payload_lengths="06/01=25 B (live; public 38 B); 06/27=45 B (live; public 58 B); 06/1e=6 B push (public 19 B)",
        bridge_role="PC/mobile USB-HID simulator via DUML poll; NOT an RC3 GFSK source",
        evidence="LIVE + PUBLIC/STATIC; see findings/protocol/controller-gfsk-public-refs.md §6 and spoof-roadmap.md §4",
    ),
    "fpv_rc3": ControllerProfile(
        key="fpv_rc3",
        product_identity="rc171 identity string in goggles DUSS 00/FF table (STATIC); no public RC171 product code found",
        usb_host="No direct USB-HID/CDC joystick path found; root Goggles 3/N3 becomes USB-HID",
        transport="2.4 GHz GFSK via goggles nRF52810/1403/dji_gfsk_agent; SPI RM 0x96 0x14 frame",
        stick_payload="13-byte 0x01/0x02 stick payload (also 20-byte RM frame body; 25-byte DUSS 06/05 on changes)",
        channel_encoding="Five 11-bit LE packed channels at payload bit offsets 0/11/22/33/44; tail conflict between public sources",
        protocol_mode_bits="Mode 3 expected (payload byte 9 = 0x0c, bits 2..4 = 3); mode 4 routes to unresolved helper",
        observed_payload_lengths="13-byte stick payload; 20-byte RM frame; 25-byte DUSS 0x06/0x05 state push",
        bridge_role="Primary target: decode 13 B stick -> HID report via LD_PRELOAD/FunctionFS on rooted goggles",
        evidence="STATIC + PUBLIC (hambats, Riebart) + local findings; no hardware test in this track",
    ),
    "motion3": ControllerProfile(
        key="motion3",
        product_identity="RC221 / module rc3221",
        usb_host="2ca3:1021 IF0 ff/43/01 bulk EP01/81, IF1 no endpoints (live/public)",
        transport="USB DUML target 0x06; GFSK to goggles uses same dji_gfsk_agent path",
        stick_payload="USB 06/F5 (status + 3x u16 axes), 06/38 calibration, 06/7B buttons/wheel, 06/B1/03/2B IMU; GFSK 13-byte mode 6 to DUSS 01/02",
        channel_encoding="USB u16 min/center/max per axis; GFSK 13-byte 5x11-bit packed same bit positions as RC3",
        protocol_mode_bits="Mode 6 (payload byte 9 bits 2..4 = 6, e.g. byte9=0x18); routes to special_stick_fwd_221",
        observed_payload_lengths="USB 06/F5=7 B, 06/38=19 B (status+9x u16), 06/7B variable, 06/1e=6 B; GFSK 13 B (mode 6)",
        bridge_role="Same GFSK tap can see mode 6 frames but HID role mapping is Motion 3-specific; not RC-N3",
        evidence="LIVE/PUBLIC/STATIC; findings/protocol/neo2-rc3-spoof.md and controller-gfsk-public-refs.md §3.2",
    ),
}


# Length alone is ambiguous because transports differ. Return all candidates.
LENGTH_CANDIDATES: dict[int, tuple[str, ...]] = {
    6: ("rc_n3_06_1e_status_push_live_or_motion3_06_1e",),
    7: ("motion3_06_f5_status_plus_3xu16",),
    13: ("rc3_01_02_stick_payload", "duss_01_02_stick_payload"),
    19: ("rc_n3_06_1e_public_status", "motion3_06_38_calibration_status_plus_9xu16"),
    20: ("rc3_rm_0x96_0x14_wrapper_frame",),
    25: (
        "rc_n3_06_01_live_payload_00_plus_8x_000004",
        "duss_06_05_rc_push_rc_parameter_25B",
    ),
    38: ("rc_n3_06_01_public_38B",),
    45: ("rc_n3_06_27_live_45B",),
    58: ("rc_n3_06_27_public_58B",),
}


def candidates_for_length(length: int) -> tuple[str, ...]:
    """Return all documented interpretations for a payload length."""
    return LENGTH_CANDIDATES.get(length, ())


def length_is_ambiguous(length: int) -> bool:
    return len(candidates_for_length(length)) > 1


def as_jsonable() -> dict[str, Any]:
    return {
        "profiles": {key: asdict(profile) for key, profile in PROFILES.items()},
        "length_candidates": {str(k): list(v) for k, v in sorted(LENGTH_CANDIDATES.items())},
    }


def render_markdown() -> str:
    lines = [
        "| Controller | Identity | Transport | Stick payload | Protocol mode bits | Live/public lengths |",
        "|---|---|---|---|---|---|",
    ]
    for profile in PROFILES.values():
        lines.append(
            "| {key} | {product_identity} | {transport} | {stick_payload} | {protocol_mode_bits} | {observed_payload_lengths} |".format(
                **asdict(profile)
            )
        )
    return "\n".join(lines)
