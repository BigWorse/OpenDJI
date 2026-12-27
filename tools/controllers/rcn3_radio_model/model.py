"""Pure offline knowledge/gap model for RC-N3 -> FPV RC3 / Motion 3 radio.

No hardware or RF I/O. Every fact is labelled with one of the project evidence
labels: LIVE, STATIC, PUBLIC, EXTERNAL, HYPOTHESIS. The model is intentionally
conservative: it models what would have to be true for an authentic over-the-air
spoof, records the currently missing evidence, and refuses to treat UI identity
matching, local DUSS injection, or a rooted-goggles HID bridge as radio proof.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, Iterable, Optional, Sequence, Tuple

LIVE = "LIVE"
STATIC = "STATIC"
PUBLIC = "PUBLIC"
EXTERNAL = "EXTERNAL"
HYPOTHESIS = "HYPOTHESIS"


# ---------------------------------------------------------------------------
# Identities and public product codes
# ---------------------------------------------------------------------------

# Public DJI Fly product-code table (PUBLIC: YLabs-FPV/YStreamer devices.rs,
# summarised in findings/protocol/controller-gfsk-public-refs.md §3.7).
PUBLIC_PRODUCT_CODES: Dict[str, str] = {
    "RC151B": "RC-N3",
    "RC151B-WA150": "RC-N3",
    "RC151": "RC-N2",
    "RC221": "RC Motion 3",
    "RC331": "DJI RC 2",
    "RM220": "RC Motion 2",
    "WM169": "DJI Avata (aircraft)",
    "WM170": "DJI FPV (aircraft)",
    "WM1695": "O3 Air Unit (aircraft-side unit)",
    "WA521": "DJI Neo (aircraft)",
    "WA150": "Mini 5 Pro (aircraft)",
}


@dataclass(frozen=True)
class IdentityRecord:
    key: str
    display_name: str
    product_code: Optional[str]
    product_code_label: Optional[str]
    module_strings: Tuple[str, ...]
    module_string_label: str
    usb_observations: Tuple[str, ...]
    confirmed_public_product_code: bool
    notes: Tuple[str, ...]


IDENTITIES: Dict[str, IdentityRecord] = {
    "rcn3": IdentityRecord(
        key="rcn3",
        display_name="RC-N3",
        product_code="RC151B",
        product_code_label=PUBLIC,
        module_strings=("rc151b rc ver.a", "rc151"),
        module_string_label=LIVE,
        usb_observations=(
            "2ca3:1020 C5 bcdDevice 0404 bottom CDC-ACM DUML (ttyACM0)",
            "2ca3:1020 C5 top iAP/LogicLink ff/f0/00 + ff/f0/01",
        ),
        confirmed_public_product_code=True,
        notes=(
            "Live get-version 00/01: target 0x0e -> 'rc151b rc ver.a'; "
            "target 0x06 -> 'rc151'.",
            "Live 06/01/06/27 replies are 25 B / 45 B, not the public "
            "38 B / 58 B layouts; 06/24 01 fast/simulator mode was not sent.",
            "No root/ADB/firmware access established on RC-N3.",
        ),
    ),
    "rc_motion_3": IdentityRecord(
        key="rc_motion_3",
        display_name="RC Motion 3",
        product_code="RC221",
        product_code_label=PUBLIC,
        module_strings=("rc3221", "rc221"),
        module_string_label=PUBLIC,
        usb_observations=("2ca3:1021 ff/43/01 bulk 0x01/0x81 (shared PID with RC 2)",),
        confirmed_public_product_code=True,
        notes=(
            "Public product code RC221; module string rc3221.",
            "Live N3 goggle device_info match 'NAVI rc221 ...' -> type 5.",
        ),
    ),
    "fpv_rc3": IdentityRecord(
        key="fpv_rc3",
        display_name='FPV Remote Controller 3 ("FPV RC3" / public "RC 3")',
        product_code=None,
        product_code_label=None,
        module_strings=("rc171",),
        module_string_label=STATIC,
        usb_observations=(),
        confirmed_public_product_code=False,
        notes=(
            "STATIC: 'rc171' appears in the goggles getFpvRCInfoSync strstr "
            "table and maps to goggle enum type 6.",
            "NOT a confirmed public product code: YStreamer table has no "
            "RC171 entry; no DJI product named 'DJI RC 3' was found.",
            "Call it the 'rc171 identity (STATIC)' until a primary public "
            "source exists.",
        ),
    ),
    "rc2": IdentityRecord(
        key="rc2",
        display_name="DJI RC 2",
        product_code="RC331",
        product_code_label=PUBLIC,
        module_strings=("rc331",),
        module_string_label=PUBLIC,
        usb_observations=("2ca3:1021 IF0 vendor bulk + MTP + offline ADB",),
        confirmed_public_product_code=True,
        notes=("Not a Neo 2 goggles-controller combo in the public specs.",),
    ),
}


def public_product_code_lookup(token: str) -> Optional[str]:
    """Return the public product-code table entry for an exact token."""
    return PUBLIC_PRODUCT_CODES.get(token)


def rc171_is_confirmed_public_product_code() -> bool:
    """Negative assertion helper: rc171 is STATIC identity, not public code."""
    return "RC171" in PUBLIC_PRODUCT_CODES or "rc171" in PUBLIC_PRODUCT_CODES


def rc171_identity_record() -> IdentityRecord:
    return IDENTITIES["fpv_rc3"]


# ---------------------------------------------------------------------------
# DUSS 00/FF device_info identity matching (goggles RCProductTypeManager)
# ---------------------------------------------------------------------------

# Ordered strstr table from getFpvRCInfoSync (STATIC, neo2-rc3-spoof.md §3).
DUSS_IDENTITY_TABLE: Tuple[Tuple[str, int, str], ...] = (
    ("rcjs170", 1, "RC_TYPE_RCJS170"),
    ("rcss170", 2, "RC_TYPE_RCSS170"),
    ("rcs231", 3, "RC_TYPE_RCS231"),
    ("rm220", 4, "RC_TYPE_RM220"),
    ("rc221", 5, "RC_TYPE_RC221 (Motion 3)"),
    ("rc171", 6, "RC_TYPE_RC171 (FPV RC3 identity)"),
)

IDENTITY_MATCH_IS_SIGNATURE = False


def match_rc_identity(device_info: str) -> Optional[Tuple[str, int]]:
    """Emulate the goggles' unanchored, case-sensitive strstr table match.

    Returns (matched_substring, type_int) or None. This is a plain substring
    match; there is no signature or attestation in this lookup.
    """
    for token, type_int, _name in DUSS_IDENTITY_TABLE:
        if token in device_info:
            return token, type_int
    return None


def rc_type_name(type_int: int) -> Optional[str]:
    for _token, value, name in DUSS_IDENTITY_TABLE:
        if value == type_int:
            return name
    return None


# ---------------------------------------------------------------------------
# Stick mode, 13-byte DUSS 0x01/0x02 and 25-byte DUSS 0x06/0x05
# ---------------------------------------------------------------------------

DUSS_STICK_CMD_SET = 0x01
DUSS_STICK_CMD_ID = 0x02
DUSS_STICK_EVENT_ID = (DUSS_STICK_CMD_SET << 16) | DUSS_STICK_CMD_ID  # 0x00010002

DUSS_RC_PARAM_CMD_SET = 0x06
DUSS_RC_PARAM_CMD_ID = 0x05
DUSS_RC_PARAM_EVENT_ID = (DUSS_RC_PARAM_CMD_SET << 16) | DUSS_RC_PARAM_CMD_ID  # 0x00060005

STICK_FRAME_LEN = 13
RC_PARAM_FRAME_LEN = 25

CHANNEL_COUNT = 5
CHANNEL_BIT_OFFSETS = (0, 11, 22, 33, 44)
CHANNEL_NEUTRAL = 1024
CHANNEL_MIN = 364
CHANNEL_MAX = 1684
CHANNEL_MASK = 0x7FF

# STATIC: mode is (u32 at msg+9 >> 2) & 7 -> bits 2..4 of byte 9.
STICK_MODE_SHIFT = 2
STICK_MODE_MASK = 0x7
MODE_171_RC3 = 3
MODE_1695_UNKNOWN = 4
MODE_221_MOTION3 = 6

STICK_MODE_HELPERS: Dict[int, str] = {
    MODE_171_RC3: "gfsk_special_stick_fwd_171 (rc171 / FPV RC3 identity)",
    MODE_1695_UNKNOWN: "gfsk_special_stick_fwd_1695 (controller unknown)",
    MODE_221_MOTION3: "gfsk_special_stick_fwd_221 (rc221 / Motion 3)",
}

FRAME_LAYOUT_IS_STATIC_INFERENCE = True


def pack_channels(channels: Sequence[int]) -> bytes:
    """Pack five 11-bit channels into the 8-byte field (bytes 1..8)."""
    if len(channels) != CHANNEL_COUNT:
        raise ValueError(f"expected {CHANNEL_COUNT} channels, got {len(channels)}")
    word = 0
    for value, offset in zip(channels, CHANNEL_BIT_OFFSETS):
        if not isinstance(value, int) or not 0 <= value <= CHANNEL_MASK:
            raise ValueError(f"channel value out of 11-bit range: {value!r}")
        word |= value << offset
    return word.to_bytes(8, "little")


def unpack_channels(field: bytes) -> Tuple[int, ...]:
    """Unpack bytes 1..8 into five 11-bit channel values."""
    if len(field) != 8:
        raise ValueError("channel field must be exactly 8 bytes")
    word = int.from_bytes(field, "little")
    return tuple((word >> offset) & CHANNEL_MASK for offset in CHANNEL_BIT_OFFSETS)


def build_stick_frame(
    channels: Sequence[int],
    mode: int,
    *,
    flags: int = 0,
    tail: bytes = b"\x00\x00\x00",
) -> bytes:
    """Build a synthetic 13-byte 0x01/0x02 frame (offline model only).

    Layout (STATIC/HYPOTHESIS, partly inferred): [0] flags; [1..8] five packed
    11-bit channels; [9] bits 2..4 stick mode; [10..12] state/record bits.
    """
    if not 0 <= mode <= 7:
        raise ValueError("stick mode must fit 3 bits")
    if len(tail) != 3:
        raise ValueError("tail must be 3 bytes (bytes 10..12)")
    if not 0 <= flags <= 0xFF:
        raise ValueError("flags must be one byte")
    mode_byte = (mode & STICK_MODE_MASK) << STICK_MODE_SHIFT
    frame = bytes([flags]) + pack_channels(channels) + bytes([mode_byte]) + tail
    assert len(frame) == STICK_FRAME_LEN
    return frame


def stick_mode(frame: bytes) -> int:
    """Compute stick mode exactly as gfsk_stick_fwd does from bytes 9..12."""
    if len(frame) < STICK_FRAME_LEN:
        raise ValueError("stick frame too short")
    word = int.from_bytes(frame[9:13], "little")
    return (word >> STICK_MODE_SHIFT) & STICK_MODE_MASK


def stick_frame_is_dropped(frame: bytes) -> bool:
    """Model the gfsk_stick_fwd drop condition at 0x22634..0x22688.

    Drop if mode bits are all ones (mode 7), frame[0] bit 0 is set, and
    frame[12] bit 1 is clear.
    """
    if len(frame) < STICK_FRAME_LEN:
        raise ValueError("stick frame too short")
    mode_bits = (frame[9] >> STICK_MODE_SHIFT) & STICK_MODE_MASK
    return (
        mode_bits == 0x7
        and (frame[0] & 0x01) != 0
        and (frame[12] & 0x02) == 0
    )


def stick_mode_helper(mode: int) -> Optional[str]:
    """Return the agent helper for modes 3/4/6, or None for unhandled modes."""
    return STICK_MODE_HELPERS.get(mode)


def build_rc_parameter_frame(
    *,
    flags_byte: int = 0x00,
    channels: Optional[Sequence[int]] = None,
) -> bytes:
    """Build the 25-byte 0x06/0x05 RC parameter frame.

    STATIC: bytes 0..9 are five little-endian u16 channels centered at 0x0400;
    byte 12 carries record/C1/C2 transition bits; bytes 13..24 are zero in the
    agent's constructed frame. The agent uses flags_byte 0x00/0x40/0x80.
    """
    if channels is None:
        channels = (CHANNEL_NEUTRAL,) * CHANNEL_COUNT
    if len(channels) != CHANNEL_COUNT:
        raise ValueError("expected five u16 channels")
    channel_bytes = b"".join(int(v).to_bytes(2, "little") for v in channels)
    if not 0 <= flags_byte <= 0xFF:
        raise ValueError("flags_byte must be one byte")
    frame = channel_bytes + b"\x00\x00" + bytes([flags_byte]) + b"\x00" * 12
    assert len(frame) == RC_PARAM_FRAME_LEN
    return frame


def decode_rc_parameter_frame(frame: bytes) -> Tuple[Tuple[int, ...], int]:
    if len(frame) != RC_PARAM_FRAME_LEN:
        raise ValueError("0x06/0x05 frame must be 25 bytes")
    channels = tuple(
        int.from_bytes(frame[i : i + 2], "little") for i in range(0, 10, 2)
    )
    return channels, frame[12]


def duss_event_id(cmd_set: int, cmd_id: int) -> int:
    return ((cmd_set & 0xFFFF) << 16) | (cmd_id & 0xFFFF)


# ---------------------------------------------------------------------------
# Local AP<->modem WL 0x69 and RM 0x96 framing (additive checksum only)
# ---------------------------------------------------------------------------

WL_SOF = 0x69
RM_SOF = 0x96
WL_DEFAULT_BYTE2 = 0x56
WL_MAX_LEN_FIELD = 0x3F
RM_MAX_TOTAL_LEN = 0x407

WL_DATA_TYPE_PAIR_ACK = 4
RM_DATA_TYPE_EVENT = 1
RM_DATA_TYPE_STICK = 2

PAIR_WL_BYTE2 = 0x56  # documented in n3-gfsk-motion3-re.md §5.1
PAIR_WL_START_PAYLOAD = bytes([0x04, 0x00, 0x00, 0x01])
PAIR_WL_CANCEL_PAYLOAD = bytes([0x04, 0x00, 0x00, 0x02])

# The source finding has an internal header-byte discrepancy for the 4-byte
# pairing payload: §5.1 says byte1 0x44 while §3.1 defines the length field as
# payload_len + 4. Keep the payload and checksum facts explicit and treat the
# raw header byte as an open verification item.
KNOWN_DOC_DISCREPANCIES: Tuple[str, ...] = (
    "n3-gfsk-motion3-re.md §5.1 says pairing WL header byte1=0x44 for a "
    "4-byte payload, while §3.1 defines the length field as payload_len+4 "
    "and its checksum covers len-4 payload bytes; raw pair-header byte not "
    "live-verified.",
    "dji_gfsk_agent peer record type=6 is hardcoded for all new GFSK RC "
    "peers and is NOT the goggles rc171 enum type 6; model byte mirrors sta.",
    "WM1695/wm1695 helper name is not an identified controller; wm1695 is "
    "also used for the O3 Air Unit.",
    "0x0102/0x0605 are DUSS cmd_set/cmd_id pairs here, not DUSS TLV tags, "
    "old NAZA ids, or USB VID 0x0605.",
)


def wl_checksum(payload: bytes) -> int:
    return sum(payload) & 0xFF


def build_wl_frame(
    payload: bytes,
    *,
    flags: int = 0x40,
    byte2: int = WL_DEFAULT_BYTE2,
) -> bytes:
    """Build a local WL 0x69 frame following the §3.1 parser definition.

    byte1 bits[5:0] = total_len = len(payload) + 4; byte3 = sum(payload) & 0xff.
    """
    length_field = flags | (len(payload) + 4)
    if len(payload) + 4 > WL_MAX_LEN_FIELD:
        raise ValueError("WL payload too long")
    return bytes(
        [WL_SOF, length_field & 0xFF, byte2 & 0xFF, wl_checksum(payload)]
    ) + payload


@dataclass(frozen=True)
class WlFrame:
    total_len: int
    flags: int
    byte2: int
    checksum: int
    payload: bytes
    data_type: int


def parse_wl_frame(frame: bytes) -> WlFrame:
    if len(frame) < 4 or frame[0] != WL_SOF:
        raise ValueError("not a WL 0x69 frame")
    raw_len = frame[1]
    total_len = raw_len & WL_MAX_LEN_FIELD
    if total_len < 4:
        raise ValueError("WL total_len < 4")
    payload_len = total_len - 4
    if len(frame) < 4 + payload_len:
        raise ValueError("truncated WL payload")
    payload = frame[4 : 4 + payload_len]
    checksum = frame[3]
    if checksum != wl_checksum(payload):
        raise ValueError("bad WL additive checksum")
    return WlFrame(
        total_len=total_len,
        flags=raw_len & 0xC0,
        byte2=frame[2],
        checksum=checksum,
        payload=payload,
        data_type=payload[0] & 0x1F if payload else 0,
    )


def build_rm_frame(data_type: int, body: bytes, *, extra: int = 0) -> bytes:
    """Build a remote RM 0x96 frame (offline model only)."""
    content = bytes([data_type & 0xFF, extra & 0xFF]) + body
    total_len = 5 + len(content)
    if total_len > RM_MAX_TOTAL_LEN:
        raise ValueError("RM frame too long")
    checksum = sum(content) & 0xFFFF
    return (
        bytes([RM_SOF])
        + total_len.to_bytes(2, "little")
        + checksum.to_bytes(2, "little")
        + content
    )


@dataclass(frozen=True)
class RmFrame:
    total_len: int
    checksum: int
    data_type: int
    extra: int
    body: bytes


def parse_rm_frame(frame: bytes) -> RmFrame:
    if len(frame) < 7 or frame[0] != RM_SOF:
        raise ValueError("not an RM 0x96 frame")
    total_len = int.from_bytes(frame[1:3], "little")
    if not 7 <= total_len <= RM_MAX_TOTAL_LEN:
        raise ValueError("RM total_len out of range")
    if len(frame) < total_len:
        raise ValueError("truncated RM frame")
    content = frame[5:total_len]
    checksum = int.from_bytes(frame[3:5], "little")
    if checksum != (sum(content) & 0xFFFF):
        raise ValueError("bad RM additive checksum")
    return RmFrame(
        total_len=total_len,
        checksum=checksum,
        data_type=content[0],
        extra=content[1],
        body=content[2:],
    )


# ---------------------------------------------------------------------------
# Pairing: DUSS 06/2f -> WL 0x69 data_type 4 -> 04 00 00 01/02
# ---------------------------------------------------------------------------

PAIR_CMD_SET = 0x06
PAIR_CMD_ID = 0x2F
PAIR_EVENT_ID = duss_event_id(PAIR_CMD_SET, PAIR_CMD_ID)

PAIR_OPCODES: Dict[int, str] = {
    0: "status_query",
    4: "status_variant",
    1: "start",
    5: "start",
    6: "start",
    7: "start",
    2: "cancel",
    3: "get_state",
}

PAIR_START_OPCODES = frozenset({1, 5, 6, 7})
PAIR_RF_STATE_TO_PAIR_STATE: Dict[int, int] = {0: 3, 1: 4, 2: 6, 3: 3, 4: 5}
PAIR_MONITOR_PERIOD_S = 1
PAIR_RF_CLOSED_STATE = 3


def pairing_action(opcode: int) -> Optional[str]:
    return PAIR_OPCODES.get(opcode)


def pairing_state_for_rf_state(rf_state: int) -> int:
    """Map rf_state 0..4 -> 3,4,6,3,5; invalid -> 8."""
    return PAIR_RF_STATE_TO_PAIR_STATE.get(rf_state, 8)


def pairing_wl_payload(action: str) -> bytes:
    if action == "start":
        return PAIR_WL_START_PAYLOAD
    if action == "cancel":
        return PAIR_WL_CANCEL_PAYLOAD
    raise ValueError(f"no WL pair payload for action {action!r}")


def build_pairing_wl_frame(action: str, *, byte2: int = PAIR_WL_BYTE2) -> bytes:
    return build_wl_frame(pairing_wl_payload(action), byte2=byte2)


# ---------------------------------------------------------------------------
# GFSK / PHY / 1403 / config facts
# ---------------------------------------------------------------------------

# EXTERNAL/PUBLIC: FCC SS3-TKMO324 (RC Motion 3) test report CN23BBLJ 002.
FCC_MOTION3: Dict[str, object] = {
    "fcc_id": "SS3-TKMO324",
    "hvin": "TKMO3",
    "frequency_range_mhz": (2402, 2474),
    "channel_count": 37,
    "channel_spacing_mhz": 2,
    "modulation": "GFSK",
    "data_rates_mbps": (1, 2),
    "mimo": "SISO",
    "conducted_power_w": 0.123,
    "occupied_bw_99pct_mhz_at_2402": 2.05,
    "antenna_gains_dbi": (0.99, -0.63),
    "hopping_sequence_public": False,
    "sync_word_public": False,
    "fec_whitening_public": False,
    "modulation_index_public": False,
    "packet_format_public": False,
}

# STATIC: gfsk_agent_cfg.json modes 1..15: center, bw, dw, up, location.
FREQUENCY_MODES: Dict[int, Tuple[Tuple[int, int, int, int, int], ...]] = {
    1: ((2467, 16, 2460, 2474, 1),),
    2: ((2409, 16, 2402, 2416, 0),),
    3: ((2405, 8, 2402, 2408, 0), (2471, 8, 2468, 2474, 1)),
    4: ((2439, 16, 2432, 2446, 1),),
    5: ((2467, 16, 2460, 2474, 1),),
    6: ((2409, 16, 2402, 2416, 0),),
    7: ((2405, 10, 2401, 2409, 0), (2471, 8, 2468, 2474, 1)),
    8: ((2411, 16, 2404, 2418, 0),),
    9: ((2407, 8, 2404, 2410, 0), (2471, 8, 2468, 2474, 1)),
    10: ((2465, 16, 2458, 2472, 1),),
    11: ((2407, 8, 2404, 2410, 0), (2469, 8, 2466, 2472, 1)),
    12: ((2465, 16, 2458, 2472, 1),),
    13: ((2411, 16, 2404, 2418, 0),),
    14: ((2407, 10, 2403, 2411, 0), (2469, 8, 2466, 2472, 1)),
    15: ((2438, 74, 2402, 2474, 0),),
}

# STATIC: area_idx, f_mode_pri[3], gfsk_wifi_gap.
AREA_CONFIG: Dict[str, Tuple[int, Tuple[int, int, int], int]] = {
    "EMPTY": (0, (0, 0, 0), 0),
    "CE": (1, (14, 12, 13), 5),
    "KCC": (2, (11, 10, 8), 5),
    "FCC": (3, (10, 8, 11), 5),
    "MIC": (4, (10, 8, 11), 5),
    "OTHER": (5, (11, 10, 8), 5),
}

LIVE_MOTION3_FREQ_MODE = 14
LIVE_MOTION3_CARRIERS = ((2407, 10), (2469, 8))

# Negative evidence assertions (static/public knowledge state).
GOGGLES_NRF52810_ESTABLISHED = True  # PUBLIC/STATIC on Goggles 3 side
CONTROLLER_NRF52810_PROVEN = False  # not proven for Motion 3 / RC-N3
RCN3_RADIO_SOC_IDENTIFIED = False
RCN3_ASSUMED_MOTION3_PHY = False
RCN3_PAIRABLE_TO_GOGGLES_PROVEN = False
RC171_CONFIRMED_PUBLIC_PRODUCT_CODE = False

AUTH_MODEL: Dict[str, object] = {
    "local_wl_rm_layer": "additive checksum only; no AEAD/MAC verified",
    "v1_layer": "CRC8/CRC16 framing only",
    "gfsk_agent_checks_peer_type_or_status_for_stick": False,
    "modem_1403_has_aes_ccm_ecb_code": True,  # PUBLIC/STATIC code presence
    "air_frame_uses_aes_ccm": None,  # UNVERIFIED
    "pairing_provisions_air_keys": None,  # UNVERIFIED
    "pairing_key_provisioning_known": False,
    "cloned_rc3_sn_accepted": None,  # UNVERIFIED
    "peer_hash_is_cryptographic": False,
    "identity_strstr_is_signature": False,
    "air_relay_direct_or_via_goggles_known": False,
}

LIVE_RCN3_SESSION: Dict[str, object] = {
    "usb_bottom": "2ca3:1020 C5 bcdDevice 0404 ff/43/01 + 2 CDC-ACM",
    "usb_top": "2ca3:1020 C5 iAP ff/f0/00 + LogicLink ff/f0/01",
    "identity_0x0e": "rc151b rc ver.a",
    "identity_0x06": "rc151",
    "target_0x0e_tm": "Sparrow",
    "response_06_01_len": 25,
    "response_06_27_len": 45,
    "push_06_1e_len": 6,
    "public_expected_06_01_len": 38,
    "public_expected_06_27_len": 58,
    "fast_mode_06_24_sent": False,
    "pairing_commands_sent": False,
    "top_port_passive_bytes": 0,
}


# ---------------------------------------------------------------------------
# Gap / blocker model for an authentic over-the-air spoof
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RadioEvidenceState:
    """What would currently be established. Defaults are the repo's evidence."""

    # PHY layer
    rcn3_radio_soc_identified: bool = False
    rcn3_motion3_phy_equivalence_proven: bool = False
    hopping_sequence_known: bool = False
    sync_word_framing_known: bool = False
    # Pairing / keys
    rcn3_pairable_to_goggles_proven: bool = False
    pairing_key_provisioning_known: bool = False
    # Attestation / air auth / identity path
    air_frame_auth_model_known: bool = False
    cloned_rc3_sn_accepted_proven: bool = False
    rcn3_identity_spoof_path_proven: bool = False
    # Air relay / acceptance
    air_relay_direct_or_via_goggles_proven: bool = False
    manual_mode_from_spoofed_rc3_proven: bool = False


CURRENT_EVIDENCE_STATE = RadioEvidenceState()


@dataclass(frozen=True)
class Condition:
    key: str
    layer: str
    description: str
    evidence_label_for_current_absence: str = HYPOTHESIS


CONDITIONS: Tuple[Condition, ...] = (
    Condition(
        "rcn3_radio_soc_identified",
        "PHY_RADIO",
        "Identify RC-N3's RF SoC/radio path (teardown/FCC/firmware); "
        "goggles nRF52810 is established, RC-N3's is not.",
    ),
    Condition(
        "rcn3_motion3_phy_equivalence_proven",
        "PHY_RADIO",
        "Prove RC-N3 can emit a PHY/channel plan accepted by the goggles "
        "nRF52810/1403 GFSK modem (not assumed from Motion 3 FCC).",
    ),
    Condition(
        "hopping_sequence_known",
        "PHY_RADIO",
        "Know GFSK hopping sequence/dwell/mode schedule.",
    ),
    Condition(
        "sync_word_framing_known",
        "PHY_RADIO",
        "Know sync word, whitening/FEC, modulation index and packet format.",
    ),
    Condition(
        "rcn3_pairable_to_goggles_proven",
        "PAIRING_KEYS",
        "Demonstrate RC-N3 can pair/link with goggles (DUSS 06/2f -> WL "
        "0x69; peer cache); not proven and not in DJI goggles combos.",
    ),
    Condition(
        "pairing_key_provisioning_known",
        "PAIRING_KEYS",
        "Know whether pairing provisions air keys / KCC state and whether "
        "keys or a valid peer record can be obtained legitimately.",
    ),
    Condition(
        "air_frame_auth_model_known",
        "ATTESTATION_AUTH",
        "Determine whether air frames use AES-CCM/MAC from 1403 and what "
        "pairing provisions; code presence is not OTA-usage proof.",
    ),
    Condition(
        "cloned_rc3_sn_accepted_proven",
        "ATTESTATION_AUTH",
        "Prove whether a cloned RC3 SN/type (rc171) is accepted or "
        "attested against; hash is an identifier, strstr is no signature.",
    ),
    Condition(
        "rcn3_identity_spoof_path_proven",
        "IDENTITY_AND_DEVICE_ACCESS",
        "Prove a path to present rc171/rc221 DUSS 00/FF identity for RC-N3; "
        "no root/ADB/firmware access and no DUML identity-change command.",
    ),
    Condition(
        "air_relay_direct_or_via_goggles_proven",
        "AIR_RELAY",
        "Resolve whether controller sticks go directly to the aircraft or "
        "through a goggles/WLM/Sparrow2 relay, and prove the path exists.",
    ),
    Condition(
        "manual_mode_from_spoofed_rc3_proven",
        "AIR_RELAY",
        "Prove Neo 2 accepts Manual/Custom mode and sticks from a spoofed "
        "RC3 state (props-off bench gate only).",
    ),
)

LAYER_ORDER: Tuple[str, ...] = (
    "PHY_RADIO",
    "PAIRING_KEYS",
    "ATTESTATION_AUTH",
    "IDENTITY_AND_DEVICE_ACCESS",
    "AIR_RELAY",
)


@dataclass(frozen=True)
class GapReport:
    feasible: bool
    blocked_layers: Tuple[str, ...]
    unmet_conditions: Tuple[str, ...]
    satisfied_conditions: Tuple[str, ...]


def evaluate_gap(state: RadioEvidenceState = CURRENT_EVIDENCE_STATE) -> GapReport:
    """Evaluate what remains blocked given established evidence.

    A condition is satisfied only when the corresponding state flag is True.
    With the repository's current evidence every radio-spoof layer is blocked.
    """
    unmet = []
    satisfied = []
    blocked_layers = []
    for condition in CONDITIONS:
        if getattr(state, condition.key):
            satisfied.append(condition.key)
        else:
            unmet.append(condition.key)
            if condition.layer not in blocked_layers:
                blocked_layers.append(condition.layer)
    blocked_layers.sort(key=LAYER_ORDER.index)
    return GapReport(
        feasible=not unmet,
        blocked_layers=tuple(blocked_layers),
        unmet_conditions=tuple(unmet),
        satisfied_conditions=tuple(satisfied),
    )


def with_hypothetical_all_evidence() -> RadioEvidenceState:
    """Model-consistency helper only: NOT a claim that any of this is true.

    Used to verify the gap model is falsifiable rather than hardcoded false.
    """
    return replace(
        CURRENT_EVIDENCE_STATE,
        rcn3_radio_soc_identified=True,
        rcn3_motion3_phy_equivalence_proven=True,
        hopping_sequence_known=True,
        sync_word_framing_known=True,
        rcn3_pairable_to_goggles_proven=True,
        pairing_key_provisioning_known=True,
        air_frame_auth_model_known=True,
        cloned_rc3_sn_accepted_proven=True,
        rcn3_identity_spoof_path_proven=True,
        air_relay_direct_or_via_goggles_proven=True,
        manual_mode_from_spoofed_rc3_proven=True,
    )


# ---------------------------------------------------------------------------
# Missing evidence / open questions (explicit gap register)
# ---------------------------------------------------------------------------

MISSING_EVIDENCE: Tuple[str, ...] = (
    "RC-N3 RF SoC/radio path identity (no teardown/chip marking; FCC ID "
    "ambiguous: SS3-RC1512303 is listed for RC-N2, aggregators claim RC-N3).",
    "RC-N3 pairing/link to goggles never demonstrated; public goggles "
    "combos list Motion 3 / FPV RC3, not RC-N3.",
    "No root/ADB/firmware access on RC-N3; no DUML command to change "
    "00/FF identity or radio behaviour known.",
    "GFSK air framing unknown: hopping sequence/dwell, sync word, "
    "whitening/FEC, modulation index, packet format, mode schedule.",
    "1403 modem contains AES-CCM/ECB code, but whether the air frame is "
    "protected and whether pairing provisions keys is UNVERIFIED.",
    "Whether a cloned RC3 SN/type is accepted/attested is UNVERIFIED; "
    "peer hash is non-cryptographic and identity match is strstr only.",
    "Air path (direct controller->aircraft vs goggles/WLM/Sparrow2 relay) "
    "unresolved; no goggles userspace sender to aircraft found.",
    "Neo 2 Manual/Custom acceptance from spoofed RC3 state unproven; "
    "needs props-off bench experiment.",
    "wlm_product_type_table[6] / model semantics missing; agent type=6 is "
    "hardcoded and logged model byte mirrors sta, not rc171.",
    "Mode 4 / gfsk_special_stick_fwd_1695 controller product unknown.",
    "No internal RC3 mode-3 13-byte capture correlated with buttons; "
    "public captures exist via rooted goggles but not for RC-N3.",
    "n3-gfsk-motion3-re.md pair WL header byte discrepancy (0x44 vs "
    "payload_len+4) needs passive capture verification.",
    "RC-N3 public 38/58 B stick replies differ from our 25/45 B session; "
    "06/24 01 was never sent (Track 1 concern, not radio proof).",
)


# ---------------------------------------------------------------------------
# Track 1-4 boundary cross-check
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TrackBoundary:
    track_id: str
    name: str
    boundary_layer: str
    what_it_proves: str
    what_it_does_not_prove: str
    requires_root_goggles: bool
    uses_real_rc3_radio: bool
    modifies_rcn3_firmware: bool
    proves_radio_spoof: bool = False


TRACK_BOUNDARIES: Dict[str, TrackBoundary] = {
    "T1_pc_hid": TrackBoundary(
        track_id="T1_pc_hid",
        name="Track 1: RC-N3 as PC joystick / host HID (rcn3-pc-hid)",
        boundary_layer="HOST_HID",
        what_it_proves=(
            "Bottom-port CDC-ACM DUML can be read and mapped to a virtual "
            "PC joystick; RC-N3 remains RC-N3 on USB."
        ),
        what_it_does_not_prove=(
            "No goggles identity, no radio pairing, no air frame, no air "
            "relay, no change to RC-N3 firmware or USB descriptors."
        ),
        requires_root_goggles=False,
        uses_real_rc3_radio=False,
        modifies_rcn3_firmware=False,
    ),
    "T2_mobile_bridge": TrackBoundary(
        track_id="T2_mobile_bridge",
        name="Track 2: Android/OTG + BLE-HID bridge (rcn3-mobile-bridge)",
        boundary_layer="HOST_HID_MOBILE",
        what_it_proves=(
            "A host device can read RC-N3 DUML and expose a separate BLE-HID "
            "or app input device."
        ),
        what_it_does_not_prove=(
            "Does not make RC-N3 speak GFSK, does not bypass pairing/auth, "
            "and does not present an rc171/rc221 radio identity to goggles."
        ),
        requires_root_goggles=False,
        uses_real_rc3_radio=False,
        modifies_rcn3_firmware=False,
    ),
    "T3_goggles_rc3_bridge": TrackBoundary(
        track_id="T3_goggles_rc3_bridge",
        name="Track 3: Real FPV RC3 + rooted goggles HID bridge (goggles-rc3-bridge)",
        boundary_layer="GOGGLES_SERVICE_AND_HID",
        what_it_proves=(
            "A real FPV RC3's already-paired GFSK link can be decoded in "
            "goggles userspace and exposed as host HID (public precedent)."
        ),
        what_it_does_not_prove=(
            "Does not prove RC-N3 can pair or speak the RC3 GFSK PHY, and "
            "does not prove RC-N3 can assume rc171 identity over air."
        ),
        requires_root_goggles=True,
        uses_real_rc3_radio=True,
        modifies_rcn3_firmware=False,
    ),
    "T4_goggles_ui_spoof": TrackBoundary(
        track_id="T4_goggles_ui_spoof",
        name="Track 4: Goggles UI/state spoof via LD_PRELOAD (goggles-ui-spoof)",
        boundary_layer="GOGGLES_UI_STATE",
        what_it_proves=(
            "On rooted goggles, UI/state checks can be hooked and local "
            "13-byte 0x01/0x02 frames injected into SpecialManager; can "
            "open Manual/Custom UI gates."
        ),
        what_it_does_not_prove=(
            "UI/state is not radio: does not pair RC-N3, does not pass air "
            "auth, does not prove the WLM/Sparrow2 air relay, and does not "
            "prove Neo 2 flight-controller acceptance."
        ),
        requires_root_goggles=True,
        uses_real_rc3_radio=False,
        modifies_rcn3_firmware=False,
    ),
}


def track_boundary(track_id: str) -> TrackBoundary:
    return TRACK_BOUNDARIES[track_id]


def track_radio_condition_coverage() -> Dict[str, Tuple[str, ...]]:
    """Which radio-spoof evidence conditions (if any) each track proves."""
    return {track_id: () for track_id in TRACK_BOUNDARIES}


# ---------------------------------------------------------------------------
# Recommendation / gate state
# ---------------------------------------------------------------------------

def radio_spoof_recommendation(state: RadioEvidenceState = CURRENT_EVIDENCE_STATE) -> str:
    report = evaluate_gap(state)
    if report.feasible:
        return (
            "HYPOTHETICAL: all modeled evidence flags are set, which would "
            "clear the model. This is not an authorization to transmit; "
            "owner/regulatory/safety gates still apply."
        )
    return (
        "DO NOT ATTEMPT RC-N3-as-FPV-RC3/Motion3 over radio until the missing "
        "evidence is established by offline/passive or owner-gated shielded "
        "bench work. Pursue host-HID and rooted-goggles UI/real-RC3 tracks "
        "instead."
    )
