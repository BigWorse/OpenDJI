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
    byte 9      bits 2..4 = stick mode: 3=rc171/RC3, 6=rc221/Motion3,
                4=unresolved third product (STATIC)
    bytes 10..12 state/switch/button tail bytes. Their exact indexing differs
                between public sources; raw bytes are preserved and both
                public interpretations are exposed.

The 20-byte RM 0x96 frame (STATIC disassembly + PUBLIC capture):
    +0 0x96 SOF, +1..2 u16 LE total_len (0x0014),
    +3..4 u16 LE additive checksum of bytes +5..+19,
    +5 data_type (2=stick), +6 seq/extra, +7..19 13-byte payload.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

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

STICK_MODE_RC171 = 3
STICK_MODE_RC221 = 6
STICK_MODE_UNRESOLVED = 4

# PUBLIC range from the RC3 capture (Riebart) and STATIC consumer range.
CAPTURE_VALID_MIN = 344
CAPTURE_VALID_MAX = 1704
NOMINAL_MIN = 364
NOMINAL_CENTER = 1024
NOMINAL_MAX = 1684

# PUBLIC hambats capture scale/center (conflicts with the 364/1024/1684 scale).
PUBLIC_HAMBATS_MIN = 192
PUBLIC_HAMBATS_MAX = 1792
PUBLIC_HAMBATS_CENTER = 992

# Default classifier range is the union of the two public documented ranges so
# both hambats endpoints (192..1792) and Riebart endpoints (364..1684) decode.
# Pass valid_range=(344, 1704) to apply Riebart's stricter second-line rule.
DEFAULT_VALID_RANGE = (PUBLIC_HAMBATS_MIN, PUBLIC_HAMBATS_MAX)

# PUBLIC Riebart 120 s capture: other0 signature (20-byte frame indices).
OTHER0_SIGNATURE = {4: 0x02, 7: 0x01, 16: 0x1C, 17: 0xEE}
# PUBLIC stick signature (descriptive; not an enforced reject rule).
STICK_SIGNATURE = {
    5: 0x02,
    6: 0x00,
    7: 0x00,
    15: 0x00,
    16: 0x0C,
    17: 0x00,
}

# HYPOTHESIS/public tail interpretations. Raw bytes are always preserved.
TAIL_LAYOUT_HAMBATS = "hambats"  # byte10 = switches, byte11 = 0, byte12 = buttons
TAIL_LAYOUT_RIEBART = "riebart"  # byte11 = switch/record tail, byte12 = buttons


class FrameError(ValueError):
    """Malformed frame or unsupported length."""


@dataclass(frozen=True)
class Rc3StickPayload:
    """Decoded 13-byte stick payload with the untouched raw bytes."""

    raw: bytes
    flags: int
    channels: tuple[int, ...]
    mode_bits: int
    mode_byte: int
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
    def mode_product(self) -> str:
        return {
            STICK_MODE_RC171: "rc171",
            STICK_MODE_RC221: "rc221",
            STICK_MODE_UNRESOLVED: "unresolved_mode4",
        }.get(self.mode_bits, f"unknown_mode{self.mode_bits}")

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
            "mode_bits": self.mode_bits,
            "mode_byte": self.mode_byte,
            "mode_product": self.mode_product,
            "tail_bytes": list(self.tail_bytes),
            "switches_hambats": self.switches_hambats,
            "state_byte_raw": self.state_byte_raw,
            "buttons_byte": self.buttons_byte,
            "warnings": list(self.warnings),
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
    if len(payload) < 8:
        raise FrameError("need at least 8 payload bytes for packed channels")
    packed = int.from_bytes(payload[1:8], "little")
    return tuple((packed >> offset) & CHANNEL_MASK for offset in CHANNEL_BIT_OFFSETS)


def pack_channels(channels: Sequence[int]) -> bytes:
    """Pack five 11-bit channels into bytes 1..7 (payload offset 1)."""
    if len(channels) != CHANNEL_COUNT:
        raise FrameError(f"expected {CHANNEL_COUNT} channels, got {len(channels)}")
    packed = 0
    for index, value in enumerate(channels):
        if not isinstance(value, int) or isinstance(value, bool):
            raise FrameError(f"channel {index} is not an integer")
        if not 0 <= value <= CHANNEL_MASK:
            raise FrameError(f"channel {index} out of 11-bit range: {value}")
        packed |= value << CHANNEL_BIT_OFFSETS[index]
    if packed >> 56:
        raise FrameError("packed channels exceed 7 bytes")
    return packed.to_bytes(7, "little")


def decode_stick_payload(payload: bytes) -> Rc3StickPayload:
    """Decode a 13-byte RC3 stick payload (also DUSS 0x01/0x02 body)."""
    if len(payload) != STICK_PAYLOAD_LEN:
        raise FrameError(
            f"stick payload must be {STICK_PAYLOAD_LEN} bytes, got {len(payload)}"
        )
    raw = bytes(payload)
    flags = raw[0]
    channels = channels_from_packed(raw)
    mode_byte = raw[9]
    mode_bits = (mode_byte >> 2) & 0x07
    warnings: list[str] = []
    if flags & 0x01:
        warnings.append("flags_bit0_set")
    if mode_bits not in (3, 4, 6):
        warnings.append(f"unknown_stick_mode_{mode_bits}")
    elif mode_bits == 3:
        warnings.append("mode_3_rc171_expected")
    elif mode_bits == 6:
        warnings.append("mode_6_rc221_motion3")
    elif mode_bits == 4:
        warnings.append("mode_4_unresolved_product")
    if mode_byte & ~0x1C:
        warnings.append(f"mode_byte_extra_bits_0x{mode_byte:02x}")
    if any(c < CAPTURE_VALID_MIN or c > CAPTURE_VALID_MAX for c in channels):
        warnings.append("channel_outside_riebart_capture_range_344_1704")
    # Tail layout warning: public sources disagree on bytes 10 vs 11.
    if raw[10] != 0 and raw[11] != 0:
        warnings.append("both_b10_and_b11_nonzero_tail_layout_needs_correlation")
    return Rc3StickPayload(
        raw=raw,
        flags=flags,
        channels=channels,
        mode_bits=mode_bits,
        mode_byte=mode_byte,
        tail_bytes=(raw[10], raw[11], raw[12]),
        warnings=tuple(warnings),
    )


def encode_stick_payload(
    channels: Sequence[int],
    *,
    mode: int = STICK_MODE_RC171,
    flags: int = 0,
    switches_b10: int = 0,
    state_b11: int = 0,
    buttons_b12: int = 0,
) -> bytes:
    """Build a synthetic 13-byte stick payload for offline tests."""
    if not 0 <= mode <= 7:
        raise FrameError("mode must fit in 3 bits")
    for name, value in (
        ("flags", flags),
        ("switches_b10", switches_b10),
        ("state_b11", state_b11),
        ("buttons_b12", buttons_b12),
    ):
        if not isinstance(value, int) or not 0 <= value <= 0xFF:
            raise FrameError(f"{name} must be a byte")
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
    if len(payload) != STICK_PAYLOAD_LEN:
        raise FrameError(
            f"RM stick payload must be {STICK_PAYLOAD_LEN} bytes, got {len(payload)}"
        )
    if not 0 <= data_type <= 0xFF or not 0 <= seq <= 0xFF:
        raise FrameError("data_type/seq must be bytes")
    frame = bytearray(RM_TOTAL_LEN)
    frame[0] = RM_SOF
    frame[1:3] = RM_TOTAL_LEN.to_bytes(2, "little")
    frame[5] = data_type
    frame[6] = seq
    frame[7:20] = payload
    checksum = sum(frame[5:20]) & 0xFFFF
    frame[3:5] = checksum.to_bytes(2, "little")
    return bytes(frame)


def _classify_rm_payload(
    frame: bytes,
    payload: bytes,
    valid_range: tuple[int, int],
) -> tuple[str, Rc3StickPayload | None, tuple[str, ...]]:
    warnings: list[str] = []
    is_other0 = all(frame[index] == value for index, value in OTHER0_SIGNATURE.items())
    if is_other0:
        return "other0", None, ("other0_signature_public",)
    stick = decode_stick_payload(payload)
    low, high = valid_range
    if any(c < low or c > high for c in stick.channels):
        # PUBLIC range rule is a second line of defence. Keep decoded raw for
        # diagnostic use but do not classify as stick data.
        warning = (
            "channel_outside_capture_range_344_1704"
            if valid_range == (CAPTURE_VALID_MIN, CAPTURE_VALID_MAX)
            else f"channel_outside_valid_range_{low}_{high}"
        )
        return "unknown", stick, (warning,)
    for index, value in STICK_SIGNATURE.items():
        if frame[index] != value:
            warnings.append(
                f"stick_signature_differs_at_{index}:got_0x{frame[index]:02x}_expected_0x{value:02x}"
            )
    if frame[5] != 0x02:
        warnings.append(f"rm_data_type_not_stick_2_but_0x{frame[5]:02x}")
    if frame[5] == 0x02:
        return "stick", stick, tuple(warnings)
    return "unknown", stick, tuple(warnings)


def decode_rm_frame(
    data: bytes,
    *,
    valid_range: tuple[int, int] = DEFAULT_VALID_RANGE,
) -> RmFrame:
    """Parse and classify a 20-byte RM 0x96 frame, preserving raw bytes.

    valid_range defaults to the union of both public channel ranges. Use
    (CAPTURE_VALID_MIN, CAPTURE_VALID_MAX) for Riebart's stricter rule.
    """
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise FrameError("frame must be bytes-like")
    low, high = valid_range
    if not (0 <= low < high <= CHANNEL_MASK):
        raise FrameError("invalid valid_range")
    raw = bytes(data)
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
    record_type, stick, warnings = _classify_rm_payload(raw, payload, valid_range)
    return RmFrame(
        raw=raw,
        total_len=total_len,
        checksum_stored=stored,
        checksum_calc=calculated,
        checksum_ok=True,
        data_type=data_type,
        seq=seq,
        payload=payload,
        record_type=record_type,
        stick=stick,
        warnings=warnings,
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
    this helper is pure and never touches a device node.
    """
    raw = bytes(buffer)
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
    if len(payload) != DUSS_PARAMETER_LEN:
        raise FrameError(
            f"DUSS parameter payload must be {DUSS_PARAMETER_LEN} bytes, got {len(payload)}"
        )
    raw = bytes(payload)
    channels = tuple(
        int.from_bytes(raw[offset : offset + 2], "little") for offset in range(0, 10, 2)
    )
    flags_byte = raw[12]
    warnings: list[str] = []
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
    if not 0 <= flags_byte <= 0xFF:
        raise FrameError("flags_byte must be a byte")
    out = bytearray(DUSS_PARAMETER_LEN)
    for index, value in enumerate(channels):
        if not 0 <= value <= 0xFFFF:
            raise FrameError(f"channel {index} out of u16 range")
        out[2 * index : 2 * index + 2] = value.to_bytes(2, "little")
    out[12] = flags_byte
    if tail:
        if len(tail) > 12:
            raise FrameError("tail longer than 12 bytes")
        out[13 : 13 + len(tail)] = tail
    return bytes(out)
