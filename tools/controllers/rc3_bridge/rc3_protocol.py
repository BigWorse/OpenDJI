"""Decoders/encoders for RC3 13-byte stick frames and related envelopes.

Evidence labels used in comments:

* STATIC  - local static RE (findings/protocol/n3-gfsk-motion3-re.md,
            findings/protocol/neo2-rc3-spoof.md)
* PUBLIC  - public hardware capture/project referenced by the roadmap
            (hambats/dji-fpv-remote3-gamepad, Riebart/dji-fpv-rc-3)
* HYPOTHESIS - inferred or conflicting field meaning that still needs a bench
               correlation run

Layout summary (13-byte payload, identical to DUSS 0x01/0x02 body):

    byte 0      flags / validity (STATIC: bit 0 is checked in agent paths;
                PUBLIC capture: 0x00 for stick records, 0x01 in other0)
    bytes 1..7  five 11-bit LE channels at bit offsets 0,11,22,33,44
                ch0=right X/roll, ch1=right Y/pitch,
                ch2=left Y/throttle, ch3=left X/yaw, ch4=wheel
                (STATIC bit offsets; PUBLIC role capture)
    byte 8      tail / constant 0x00 in observed stick records
    byte 9      bits 2..4 = protocol mode: 3=rc171/RC3, 6=rc221/Motion3,
                4=unresolved third product (STATIC). This is NOT the
                transmitter stick mode (mode 1..4) used by HID mapping.
    bytes 10..12 state/switch/button tail. Their exact indexing differs
                between public sources; raw bytes are preserved and both
                public interpretations are exposed.

The 20-byte RM 0x96 frame (STATIC disassembly + PUBLIC capture):
    +0 0x96 SOF, +1..2 u16 LE total_len (0x0014),
    +3..4 u16 LE additive checksum of bytes +5..+19,
    +5 data_type (2=stick), +6 seq/extra, +7..19 13-byte payload.

Default RC3 classification is intentionally strict:
* flags bit 0 must be clear;
* protocol mode must be 3 (`rc171`);
* all channels must be inside the locally documented 364..1684 range.
Other protocol modes (notably mode 6 = Motion 3) and PUBLIC hambats
endpoints 192..1792 are explicit opt-in diagnostic paths, never the RC3 HID
default.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

# --- Protocol constants (STATIC + PUBLIC) ---------------------------------

RM_SOF = 0x96
RM_TOTAL_LEN = 0x14  # 20 bytes
RM_HEADER_LEN = 7
STICK_PAYLOAD_LEN = 13
DUSS_PARAMETER_LEN = 25

DUSS_STICK_CMD_SET = 0x01
DUSS_STICK_CMD_ID = 0x02
DUSS_PARAMETER_CMD_SET = 0x06
DUSS_PARAMETER_CMD_ID = 0x05

CHANNEL_COUNT = 5
CHANNEL_BITS = 11
CHANNEL_MASK = (1 << CHANNEL_BITS) - 1
CHANNEL_BIT_OFFSETS = (0, 11, 22, 33, 44)
CHANNEL_ROLES = ("right_x_roll", "right_y_pitch", "left_y_throttle", "left_x_yaw", "wheel")

# Protocol-mode bits: payload byte 9 bits 2..4 (STATIC).
PROTOCOL_MODE_RC171 = 3
PROTOCOL_MODE_RC221 = 6
PROTOCOL_MODE_UNRESOLVED = 4
DEFAULT_PROTOCOL_MODES = (PROTOCOL_MODE_RC171,)

# Locally documented channel range/center (STATIC consumer / local findings):
# 364 (0x16c) .. 1024 (0x400) .. 1684 (0x694).
NOMINAL_MIN = 364
NOMINAL_CENTER = 1024
NOMINAL_MAX = 1684
NOMINAL_RANGE = (NOMINAL_MIN, NOMINAL_MAX)
DEFAULT_VALID_RANGE = NOMINAL_RANGE

# PUBLIC hambats capture scale/center (conflicts with 364/1024/1684). Only an
# explicit diagnostic/HID calibration opt-in; not the default classifier range.
PUBLIC_HAMBATS_MIN = 192
PUBLIC_HAMBATS_MAX = 1792
PUBLIC_HAMBATS_CENTER = 992
PUBLIC_HAMBATS_RANGE = (PUBLIC_HAMBATS_MIN, PUBLIC_HAMBATS_MAX)

# PUBLIC other0 record matched ONLY on actual payload data bytes, never on the
# checksum high byte (frame[4]) or other header framing bytes:
# payload[0]=0x01, payload[9]=0x1c, payload[10]=0xee.
OTHER0_PAYLOAD_SIGNATURE = {0: 0x01, 9: 0x1C, 10: 0xEE}

# HYPOTHESIS/public tail interpretations. Raw bytes are always preserved.
TAIL_LAYOUT_HAMBATS = "hambats"  # byte10 = switches, byte11 = 0, byte12 = buttons
TAIL_LAYOUT_RIEBART = "riebart"  # byte11 = switch/record tail, byte12 = buttons


class FrameError(ValueError):
    """Malformed frame or unsupported length."""


def _require_bytes(value: object, name: str) -> bytes:
    if not isinstance(value, (bytes, bytearray, memoryview)):
        raise FrameError(f"{name} must be bytes-like")
    return bytes(value)


def _require_int_byte(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise FrameError(f"{name} must be an integer")
    if not 0 <= value <= 0xFF:
        raise FrameError(f"{name} must be a byte")
    return value


def _validate_range(valid_range: tuple[int, int]) -> tuple[int, int]:
    try:
        low, high = valid_range
    except (TypeError, ValueError) as exc:
        raise FrameError("valid_range must be a (low, high) pair") from exc
    if (
        isinstance(low, bool)
        or isinstance(high, bool)
        or not isinstance(low, int)
        or not isinstance(high, int)
        or not (0 <= low < high <= CHANNEL_MASK)
    ):
        raise FrameError("invalid valid_range")
    return low, high


@dataclass(frozen=True)
class Rc3StickPayload:
    """Decoded 13-byte stick payload with the untouched raw bytes."""

    raw: bytes
    flags: int
    channels: tuple[int, ...]
    protocol_mode_bits: int
    protocol_mode_byte: int
    tail_bytes: tuple[int, int, int]  # raw[10], raw[11], raw[12]
    warnings: tuple[str, ...] = ()

    @property
    def roll(self) -> int:
        return self.channels[0]

    @property
    def pitch(self) -> int:
        return self.channels[1]

    @property
    def throttle(self) -> int:
        return self.channels[2]

    @property
    def yaw(self) -> int:
        return self.channels[3]

    @property
    def wheel(self) -> int:
        return self.channels[4]

    @property
    def protocol_mode_product(self) -> str:
        return {
            PROTOCOL_MODE_RC171: "rc171",
            PROTOCOL_MODE_RC221: "rc221",
            PROTOCOL_MODE_UNRESOLVED: "unresolved_mode4",
        }.get(self.protocol_mode_bits, f"unknown_mode{self.protocol_mode_bits}")

    @property
    def switches_hambats(self) -> int:
        return self.tail_bytes[0]

    @property
    def state_byte_raw(self) -> int:
        return self.tail_bytes[1]

    @property
    def buttons_byte(self) -> int:
        return self.tail_bytes[2]

    def to_dict(self) -> dict:
        return {
            "raw": self.raw.hex(),
            "flags": self.flags,
            "channels": list(self.channels),
            "roll": self.roll,
            "pitch": self.pitch,
            "throttle": self.throttle,
            "yaw": self.yaw,
            "wheel": self.wheel,
            "protocol_mode_bits": self.protocol_mode_bits,
            "protocol_mode_byte": self.protocol_mode_byte,
            "protocol_mode_product": self.protocol_mode_product,
            "tail_bytes": list(self.tail_bytes),
            "switches_hambats": self.switches_hambats,
            "state_byte_raw": self.state_byte_raw,
            "buttons_byte": self.buttons_byte,
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class PayloadClassification:
    """Classification of a bare 13-byte payload (for payload-only taps)."""

    raw: bytes
    record_type: str  # "stick" | "other0" | "unknown"
    reasons: tuple[str, ...]
    stick: Rc3StickPayload | None = None

    @property
    def is_stick(self) -> bool:
        return self.record_type == "stick"

    def to_dict(self) -> dict:
        return {
            "raw": self.raw.hex(),
            "record_type": self.record_type,
            "reasons": list(self.reasons),
            "stick": None if self.stick is None else self.stick.to_dict(),
        }


@dataclass(frozen=True)
class RmFrame:
    """20-byte RM 0x96 frame with raw bytes and classification."""

    raw: bytes
    total_len: int
    checksum_stored: int
    checksum_calc: int
    checksum_ok: bool
    data_type: int
    seq: int
    payload: bytes
    record_type: str  # "stick" | "other0" | "unknown" | "bad_checksum"
    stick: Rc3StickPayload | None = None
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "raw": self.raw.hex(),
            "total_len": self.total_len,
            "checksum_stored": self.checksum_stored,
            "checksum_calc": self.checksum_calc,
            "checksum_ok": self.checksum_ok,
            "data_type": self.data_type,
            "seq": self.seq,
            "payload": self.payload.hex(),
            "record_type": self.record_type,
            "stick": None if self.stick is None else self.stick.to_dict(),
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class DussParameterPayload:
    """25-byte DUSS 0x06/0x05 RC_PUSH_RC_PARAMETER payload (raw preserved)."""

    raw: bytes
    channels: tuple[int, ...]
    flags_byte: int
    record_code: int  # HYPOTHESIS: byte12 bits 7..6
    c1: int  # HYPOTHESIS: byte12 bits 5..4
    c2: int  # HYPOTHESIS: byte12 bits 3..2
    mode_3way_bit: int  # HYPOTHESIS: byte12 bit 1
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {
            "raw": self.raw.hex(),
            "channels": list(self.channels),
            "flags_byte": self.flags_byte,
            "record_code": self.record_code,
            "c1": self.c1,
            "c2": self.c2,
            "mode_3way_bit": self.mode_3way_bit,
            "warnings": list(self.warnings),
        }


def channels_from_packed(payload: bytes) -> tuple[int, ...]:
    """Extract five 11-bit LE channels from payload bytes 1..7."""
    raw = _require_bytes(payload, "payload")
    if len(raw) < 8:
        raise FrameError("need at least 8 payload bytes for packed channels")
    packed = int.from_bytes(raw[1:8], "little")
    return tuple((packed >> offset) & CHANNEL_MASK for offset in CHANNEL_BIT_OFFSETS)


def pack_channels(channels: Sequence[int]) -> bytes:
    """Pack five 11-bit channels into bytes 1..7 (payload offset 1)."""
    if len(channels) != CHANNEL_COUNT:
        raise FrameError(f"expected {CHANNEL_COUNT} channels, got {len(channels)}")
    packed = 0
    for index, value in enumerate(channels):
        if isinstance(value, bool) or not isinstance(value, int):
            raise FrameError(f"channel {index} is not an integer")
        if not 0 <= value <= CHANNEL_MASK:
            raise FrameError(f"channel {index} out of 11-bit range: {value}")
        packed |= value << CHANNEL_BIT_OFFSETS[index]
    if packed >> 56:
        raise FrameError("packed channels exceed 7 bytes")
    return packed.to_bytes(7, "little")


def decode_stick_payload(payload: bytes) -> Rc3StickPayload:
    """Raw decode of a 13-byte RC3 stick payload (also DUSS 0x01/0x02 body).

    This function is diagnostic/raw and does not enforce RC3 gating. Use
    classify_stick_payload() before feeding HID/watchdog state.
    """
    raw = _require_bytes(payload, "payload")
    if len(raw) != STICK_PAYLOAD_LEN:
        raise FrameError(
            f"stick payload must be {STICK_PAYLOAD_LEN} bytes, got {len(raw)}"
        )
    flags = raw[0]
    channels = channels_from_packed(raw)
    mode_byte = raw[9]
    mode_bits = (mode_byte >> 2) & 0x07
    warnings: list[str] = []
    if flags & 0x01:
        warnings.append("flags_bit0_set")
    if flags & ~0x01:
        warnings.append(f"flags_extra_bits_0x{flags:02x}")
    if mode_bits not in (3, 4, 6):
        warnings.append(f"unknown_protocol_mode_{mode_bits}")
    elif mode_bits == 3:
        warnings.append("protocol_mode_3_rc171_expected")
    elif mode_bits == 6:
        warnings.append("protocol_mode_6_rc221_motion3")
    elif mode_bits == 4:
        warnings.append("protocol_mode_4_unresolved_product")
    if mode_byte & ~0x1C:
        warnings.append(f"mode_byte_extra_bits_0x{mode_byte:02x}")
    if any(c < NOMINAL_MIN or c > NOMINAL_MAX for c in channels):
        warnings.append("channel_outside_nominal_range_364_1684")
    # Tail layout warning: public sources disagree on bytes 10 vs 11.
    if raw[10] != 0 and raw[11] != 0:
        warnings.append("both_b10_and_b11_nonzero_tail_layout_needs_correlation")
    return Rc3StickPayload(
        raw=raw,
        flags=flags,
        channels=channels,
        protocol_mode_bits=mode_bits,
        protocol_mode_byte=mode_byte,
        tail_bytes=(raw[10], raw[11], raw[12]),
        warnings=tuple(warnings),
    )


def classify_stick_payload(
    payload: bytes,
    *,
    protocol_modes: tuple[int, ...] = DEFAULT_PROTOCOL_MODES,
    valid_range: tuple[int, int] = DEFAULT_VALID_RANGE,
) -> PayloadClassification:
    """Classify a bare 13-byte payload for HID use.

    Rejects (record_type != "stick"):
    * public other0 signature (matched on payload data bytes only);
    * flags bit 0 set;
    * protocol mode bits not in protocol_modes (default: only mode 3);
    * any channel outside valid_range (default: 364..1684).
    """
    raw = _require_bytes(payload, "payload")
    if len(raw) != STICK_PAYLOAD_LEN:
        raise FrameError(
            f"stick payload must be {STICK_PAYLOAD_LEN} bytes, got {len(raw)}"
        )
    low, high = _validate_range(valid_range)
    if not protocol_modes:
        raise FrameError("protocol_modes must not be empty")
    for mode in protocol_modes:
        if isinstance(mode, bool) or not isinstance(mode, int) or not 0 <= mode <= 7:
            raise FrameError("protocol_modes must contain 3-bit integers")

    stick = decode_stick_payload(raw)
    if all(raw[index] == value for index, value in OTHER0_PAYLOAD_SIGNATURE.items()):
        return PayloadClassification(
            raw=raw,
            record_type="other0",
            reasons=("other0_payload_signature_public",),
            stick=None,
        )
    reasons: list[str] = []
    if stick.flags & 0x01:
        reasons.append("flags_bit0_set")
    if stick.protocol_mode_bits not in protocol_modes:
        allowed = ",".join(str(mode) for mode in sorted(protocol_modes))
        reasons.append(
            f"protocol_mode_{stick.protocol_mode_bits}_not_allowed_{allowed}"
        )
    if any(channel < low or channel > high for channel in stick.channels):
        reasons.append(f"channel_outside_valid_range_{low}_{high}")
    if reasons:
        return PayloadClassification(
            raw=raw,
            record_type="unknown",
            reasons=tuple(reasons),
            stick=stick,
        )
    return PayloadClassification(
        raw=raw,
        record_type="stick",
        reasons=(),
        stick=stick,
    )


def encode_stick_payload(
    channels: Sequence[int],
    *,
    mode: int = PROTOCOL_MODE_RC171,
    flags: int = 0,
    switches_b10: int = 0,
    state_b11: int = 0,
    buttons_b12: int = 0,
) -> bytes:
    """Build a synthetic 13-byte stick payload for offline tests."""
    if isinstance(mode, bool) or not isinstance(mode, int) or not 0 <= mode <= 7:
        raise FrameError("protocol mode must be an integer in 0..7")
    flags = _require_int_byte(flags, "flags")
    switches_b10 = _require_int_byte(switches_b10, "switches_b10")
    state_b11 = _require_int_byte(state_b11, "state_b11")
    buttons_b12 = _require_int_byte(buttons_b12, "buttons_b12")
    payload = bytearray(STICK_PAYLOAD_LEN)
    payload[0] = flags
    payload[1:8] = pack_channels(channels)
    payload[8] = 0x00
    payload[9] = (mode & 0x07) << 2
    payload[10] = switches_b10
    payload[11] = state_b11
    payload[12] = buttons_b12
    return bytes(payload)


def encode_rm_frame(payload: bytes, *, data_type: int = 0x02, seq: int = 0) -> bytes:
    """Wrap a 13-byte payload in a synthetic 20-byte RM 0x96 frame."""
    payload = _require_bytes(payload, "payload")
    if len(payload) != STICK_PAYLOAD_LEN:
        raise FrameError(
            f"RM stick payload must be {STICK_PAYLOAD_LEN} bytes, got {len(payload)}"
        )
    data_type = _require_int_byte(data_type, "data_type")
    seq = _require_int_byte(seq, "seq")
    frame = bytearray(RM_TOTAL_LEN)
    frame[0] = RM_SOF
    frame[1:3] = RM_TOTAL_LEN.to_bytes(2, "little")
    frame[5] = data_type
    frame[6] = seq
    frame[7:20] = payload
    checksum = sum(frame[5:20]) & 0xFFFF
    frame[3:5] = checksum.to_bytes(2, "little")
    return bytes(frame)


def decode_rm_frame(
    data: bytes,
    *,
    protocol_modes: tuple[int, ...] = DEFAULT_PROTOCOL_MODES,
    valid_range: tuple[int, int] = DEFAULT_VALID_RANGE,
) -> RmFrame:
    """Parse and classify a 20-byte RM 0x96 frame, preserving raw bytes.

    Strict defaults: protocol mode 3 only, channels 364..1684, flags bit 0
    clear, RM data_type 2. Other modes/ranges are explicit diagnostic opt-ins.
    """
    raw = _require_bytes(data, "frame")
    if len(raw) != RM_TOTAL_LEN:
        raise FrameError(f"RM frame must be {RM_TOTAL_LEN} bytes, got {len(raw)}")
    if raw[0] != RM_SOF:
        raise FrameError(f"bad RM SOF: 0x{raw[0]:02x}")
    total_len = int.from_bytes(raw[1:3], "little")
    if total_len != RM_TOTAL_LEN:
        raise FrameError(f"unexpected RM total_len: {total_len}")
    stored = int.from_bytes(raw[3:5], "little")
    calculated = sum(raw[5:20]) & 0xFFFF
    payload = raw[7:20]
    data_type = raw[5]
    seq = raw[6]
    if stored != calculated:
        return RmFrame(
            raw=raw,
            total_len=total_len,
            checksum_stored=stored,
            checksum_calc=calculated,
            checksum_ok=False,
            data_type=data_type,
            seq=seq,
            payload=payload,
            record_type="bad_checksum",
            stick=None,
            warnings=("bad_checksum",),
        )
    classified = classify_stick_payload(
        payload, protocol_modes=protocol_modes, valid_range=valid_range
    )
    if classified.record_type == "other0":
        return RmFrame(
            raw=raw,
            total_len=total_len,
            checksum_stored=stored,
            checksum_calc=calculated,
            checksum_ok=True,
            data_type=data_type,
            seq=seq,
            payload=payload,
            record_type="other0",
            stick=None,
            warnings=classified.reasons,
        )
    if classified.record_type != "stick":
        warnings = list(classified.reasons)
        if data_type != 0x02:
            warnings.append(f"rm_data_type_not_stick_2_but_0x{data_type:02x}")
        return RmFrame(
            raw=raw,
            total_len=total_len,
            checksum_stored=stored,
            checksum_calc=calculated,
            checksum_ok=True,
            data_type=data_type,
            seq=seq,
            payload=payload,
            record_type="unknown",
            stick=classified.stick,
            warnings=tuple(warnings),
        )
    if data_type != 0x02:
        return RmFrame(
            raw=raw,
            total_len=total_len,
            checksum_stored=stored,
            checksum_calc=calculated,
            checksum_ok=True,
            data_type=data_type,
            seq=seq,
            payload=payload,
            record_type="unknown",
            stick=classified.stick,
            warnings=(f"rm_data_type_not_stick_2_but_0x{data_type:02x}",),
        )
    return RmFrame(
        raw=raw,
        total_len=total_len,
        checksum_stored=stored,
        checksum_calc=calculated,
        checksum_ok=True,
        data_type=data_type,
        seq=seq,
        payload=payload,
        record_type="stick",
        stick=classified.stick,
        warnings=(),
    )


def _frame_at(buffer: bytes, offset: int) -> bytes | None:
    if offset < 0 or len(buffer) < offset + RM_TOTAL_LEN:
        return None
    candidate = buffer[offset : offset + RM_TOTAL_LEN]
    if candidate[0] != RM_SOF or candidate[1:3] != RM_TOTAL_LEN.to_bytes(2, "little"):
        return None
    stored = int.from_bytes(candidate[3:5], "little")
    if stored != (sum(candidate[5:20]) & 0xFFFF):
        return None
    return bytes(candidate)


def extract_rm_frame(buffer: bytes) -> tuple[int, bytes] | None:
    """Find a valid 20-byte RM frame at 0, 0x20, or the next SOF candidate.

    PUBLIC Riebart notes both offset 0 and offset 0x20 depending on capture path;
    this helper is pure and never touches a device node. It only checks framing
    and checksum; classification is separate.
    """
    raw = _require_bytes(buffer, "buffer")
    for offset in (0, 0x20):
        frame = _frame_at(raw, offset)
        if frame is not None:
            return offset, frame
    start = 0
    while True:
        index = raw.find(bytes((RM_SOF, RM_TOTAL_LEN, 0x00)), start)
        if index < 0:
            return None
        frame = _frame_at(raw, index)
        if frame is not None:
            return index, frame
        start = index + 1


def decode_duss_parameter_payload(payload: bytes) -> DussParameterPayload:
    """Decode the 25-byte DUSS 0x06/0x05 payload, preserving raw bytes."""
    raw = _require_bytes(payload, "payload")
    if len(raw) != DUSS_PARAMETER_LEN:
        raise FrameError(
            f"DUSS parameter payload must be {DUSS_PARAMETER_LEN} bytes, got {len(raw)}"
        )
    channels = tuple(
        int.from_bytes(raw[offset : offset + 2], "little") for offset in range(0, 10, 2)
    )
    flags_byte = raw[12]
    warnings: list[str] = []
    if flags_byte & 0x01:
        warnings.append("flags_bit0_unused_nonzero")
    if raw[10] or raw[11]:
        warnings.append("bytes_10_11_nonzero")
    if any(raw[13:]):
        warnings.append("tail_bytes_13_24_nonzero")
    if any(c != 0x0400 for c in channels):
        warnings.append("channel_not_0x0400_public_static_builder_is_neutral")
    return DussParameterPayload(
        raw=raw,
        channels=channels,
        flags_byte=flags_byte,
        record_code=(flags_byte >> 6) & 0x03,
        c1=(flags_byte >> 4) & 0x03,
        c2=(flags_byte >> 2) & 0x03,
        mode_3way_bit=(flags_byte >> 1) & 0x01,
        warnings=tuple(warnings),
    )


def encode_duss_parameter_payload(
    channels: Sequence[int] = (0x0400, 0x0400, 0x0400, 0x0400, 0x0400),
    *,
    flags_byte: int = 0,
    tail: bytes = b"",
) -> bytes:
    """Build a synthetic 25-byte DUSS 0x06/0x05 payload for tests."""
    if len(channels) != 5:
        raise FrameError("expected five u16 channels")
    flags_byte = _require_int_byte(flags_byte, "flags_byte")
    tail = _require_bytes(tail, "tail")
    if len(tail) > 12:
        raise FrameError("tail longer than 12 bytes")
    out = bytearray(DUSS_PARAMETER_LEN)
    for index, value in enumerate(channels):
        if isinstance(value, bool) or not isinstance(value, int):
            raise FrameError(f"channel {index} is not an integer")
        if not 0 <= value <= 0xFFFF:
            raise FrameError(f"channel {index} out of u16 range")
        out[2 * index : 2 * index + 2] = value.to_bytes(2, "little")
    out[12] = flags_byte
    if tail:
        out[13 : 13 + len(tail)] = tail
    return bytes(out)
