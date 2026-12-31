"""Offline DUML v1 stream decoder for RC-N3 input/status reports.

Design rule: *never invent a field mapping*.  Every frame keeps its exact raw
wire bytes, sender/target, route, sequence, type and raw payload.  Semantic
fields are split into:

* ``fields``      -- evidence-backed (LIVE) mappings only; currently empty for
                     the live 25 B / 45 B / 6 B payloads because no motion
                     correlation has been performed yet.
* ``candidates``  -- clearly labelled unverified candidates (PUBLIC_CLAIM or
                     HYPOTHESIS) with their payload offset and raw bytes.
* ``flags`` / ``notes`` -- machine-readable caveats for raw/unknown regions.

Framing/CRC/resync comes from ``tools/duml/duml/frame.py``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .duml_bridge import (
    BODY_OVERHEAD,
    CMD_TYPE_ACK,
    CMD_TYPE_NOACK,
    CMD_TYPE_REPLY,
    CMD_TYPE_REPLY_NOACK,
    MAX_FRAME,
    SYNC,
    VERSION_V1,
    FrameError,
    NeedMoreData,
    crc8,
    decode,
)

LIVE = "LIVE"
PUBLIC_CLAIM = "PUBLIC_CLAIM_UNVERIFIED"
HYPOTHESIS = "HYPOTHESIS"

# Observed on our RC-N3 firmware (2026-12-25 logs): live replies use 0x80,
# live pushes use 0x20, requests use 0x40.  The goggles codec constants
# (CMD_TYPE_REPLY=0xC0 etc.) are kept as additional recognised values, but
# unknown types are flagged rather than silently called push/async.
RC_N3_CMD_TYPE_REPLY = 0x80
RC_N3_CMD_TYPE_PUSH = 0x20
KNOWN_CMD_TYPES = frozenset({
    CMD_TYPE_ACK,
    CMD_TYPE_NOACK,
    CMD_TYPE_REPLY,
    CMD_TYPE_REPLY_NOACK,
    RC_N3_CMD_TYPE_REPLY,
    RC_N3_CMD_TYPE_PUSH,
})

# Publicly claimed RC-N3 geometry (NOT reproduced on our firmware yet).
PUBLIC_38B_AXIS_OFFSETS = (13, 16, 19, 22, 25)
PUBLIC_AXIS_IDLE = 1024
PUBLIC_AXIS_RANGE = (364, 1684)
PUBLIC_58B_MODE_OFFSET = 28
PUBLIC_58B_BUTTONS_OFFSET = 29
PUBLIC_19B_BATTERY_OFFSET = 15


@dataclass(frozen=True)
class CandidateField:
    """An explicitly unverified field candidate at a payload offset."""

    name: str
    payload_offset: int
    raw: bytes
    value: Any
    confidence: str
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "payload_offset": self.payload_offset,
            "raw_hex": self.raw.hex(),
            "value": self.value,
            "confidence": self.confidence,
            "note": self.note,
        }


@dataclass
class DecodedMessage:
    source: int
    target: int
    seq: int
    cmd_type: int
    cmd_set: int
    cmd_id: int
    payload: bytes
    raw_frame: bytes
    kind: str
    variant: str
    fields: list[CandidateField] = field(default_factory=list)
    candidates: list[CandidateField] = field(default_factory=list)
    hypotheses: dict[str, Any] = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def route(self) -> tuple[int, int]:
        return self.cmd_set, self.cmd_id

    @property
    def direction(self) -> str:
        return f"{self.source:02x}->{self.target:02x}"

    @property
    def classification(self) -> str:
        if self.cmd_type in (RC_N3_CMD_TYPE_REPLY, CMD_TYPE_REPLY,
                             CMD_TYPE_REPLY_NOACK):
            return "reply"
        if self.cmd_type == RC_N3_CMD_TYPE_PUSH:
            return "push"
        if self.cmd_type in (CMD_TYPE_ACK, CMD_TYPE_NOACK):
            return "request"
        return "unknown"

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "target": self.target,
            "direction": self.direction,
            "seq": self.seq,
            "cmd_type": self.cmd_type,
            "cmd_type_hex": f"{self.cmd_type:#04x}",
            "cmd_set": self.cmd_set,
            "cmd_id": self.cmd_id,
            "route": f"{self.cmd_set:02x}/{self.cmd_id:02x}",
            "classification": self.classification,
            "payload_len": len(self.payload),
            "payload_hex": self.payload.hex(),
            "raw_frame_hex": self.raw_frame.hex(),
            "kind": self.kind,
            "variant": self.variant,
            "fields": [f.to_dict() for f in self.fields],
            "candidates": [f.to_dict() for f in self.candidates],
            "hypotheses": self.hypotheses,
            "flags": self.flags,
            "notes": self.notes,
        }

    def summary(self) -> str:
        extra = f" flags={','.join(self.flags)}" if self.flags else ""
        return (
            f"{self.direction} seq={self.seq:#06x} t={self.cmd_type:#04x} "
            f"{self.cmd_set:02x}/{self.cmd_id:02x} [{len(self.payload)}B] "
            f"kind={self.kind}/{self.variant}{extra}"
        )


@dataclass
class StreamStats:
    frames: int = 0
    garbage_bytes: int = 0
    resync_events: int = 0
    framing_errors: int = 0
    crc_errors: int = 0
    partial_bytes: int = 0

    def to_dict(self) -> dict[str, int]:
        return asdict(self)


def _candidate(
    name: str,
    payload: bytes,
    offset: int,
    width: int,
    value: Any,
    confidence: str,
    note: str = "",
) -> CandidateField:
    raw = payload[offset:offset + width]
    return CandidateField(
        name=name,
        payload_offset=offset,
        raw=raw,
        value=value,
        confidence=confidence,
        note=note,
    )


def _u16le(payload: bytes, offset: int) -> int | None:
    if offset < 0 or offset + 2 > len(payload):
        return None
    return payload[offset] | (payload[offset + 1] << 8)


def decode_rc_channels(message: DecodedMessage) -> None:
    """Classify a 06/01 reply without assuming live equals public layout."""
    payload = message.payload
    n = len(payload)
    message.kind = "rc_channels"
    if n == 25:
        message.variant = "live_25B_sparrow2"
        message.flags.extend([
            "unverified_layout",
            "not_public_38B_layout",
            "no_axis_mapping_until_motion_correlation",
        ])
        if message.source != 0x0E:
            message.flags.append("source_not_0x0e_for_sparrow2_variant")
        message.notes.append(
            "LIVE observation on 2026-12-25: 25 B from 0x0e (also when 0x06 "
            "was addressed). Payload starts 00 then eight identical 00 00 04 "
            "groups at rest; semantic roles are NOT established."
        )
    elif n == 38:
        message.variant = "public_38B_claim"
        message.flags.extend([
            "public_claim_layout_unverified",
            "not_observed_live_on_our_unit",
        ])
        names = ("axis0", "axis1", "axis2", "axis3", "axis4")
        for name, off in zip(names, PUBLIC_38B_AXIS_OFFSETS):
            value = _u16le(payload, off)
            if value is not None:
                message.candidates.append(_candidate(
                    name=name,
                    payload=payload,
                    offset=off,
                    width=2,
                    value=value,
                    confidence=PUBLIC_CLAIM,
                    note=(
                        "public RC-N3 claim: 5x uint16 LE, idle 1024, "
                        "range ~364..1684; physical role order not live-verified"
                    ),
                ))
        message.hypotheses["public_axis_offsets"] = list(PUBLIC_38B_AXIS_OFFSETS)
        message.hypotheses["public_axis_idle"] = PUBLIC_AXIS_IDLE
        message.hypotheses["public_axis_range"] = list(PUBLIC_AXIS_RANGE)
    else:
        message.variant = f"unknown_{n}B"
        message.flags.extend(["unknown_length", "unverified_layout"])


def decode_rc_detection(message: DecodedMessage) -> None:
    """Classify a 06/27 reply.

    Live 45 B has no verified mode/button mapping.  Public 58 B byte 28/29 are
    exposed only as PUBLIC_CLAIM candidates.
    """
    payload = message.payload
    n = len(payload)
    message.kind = "rc_detection"
    if n == 45:
        message.variant = "live_45B_unknown_layout"
        message.flags.extend([
            "unverified_layout",
            "no_mode_button_mapping_until_motion_correlation",
        ])
        if len(payload) > 11:
            message.candidates.append(_candidate(
                name="observed_varying_byte_11",
                payload=payload,
                offset=11,
                width=1,
                value=payload[11],
                confidence=LIVE,
                note=(
                    "LIVE: byte 11 varied 0xc7/0xc8 independently of byte 19 "
                    "between log samples; meaning unknown, observation only"
                ),
            ))
        if len(payload) > 19:
            message.candidates.append(_candidate(
                name="observed_varying_byte_19",
                payload=payload,
                offset=19,
                width=1,
                value=payload[19],
                confidence=LIVE,
                note=(
                    "LIVE: byte 19 varied 0x17/0x18 independently of byte 11 "
                    "between log samples; meaning unknown, observation only"
                ),
            ))
        message.notes.append(
            "LIVE observation on 2026-12-25: 45 B from 0x06 or 0x0e. "
            "Payload bytes 11 (0xc7/0xc8) and 19 (0x17/0x18) varied "
            "independently in the logs (c7/17, c8/18, c7/18). Public 58 B "
            "mode/button offsets must NOT be applied here."
        )
    elif n == 58:
        message.variant = "public_58B_claim"
        message.flags.extend([
            "public_claim_layout_unverified",
            "not_observed_live_on_our_unit",
        ])
        if n > PUBLIC_58B_MODE_OFFSET:
            mode = payload[PUBLIC_58B_MODE_OFFSET]
            message.candidates.append(_candidate(
                name="mode_byte",
                payload=payload,
                offset=PUBLIC_58B_MODE_OFFSET,
                width=1,
                value=mode,
                confidence=PUBLIC_CLAIM,
                note="public claim: 0x00 S, 0x10 N, 0x20 C",
            ))
            message.hypotheses["public_mode_names"] = {
                "0x00": "S",
                "0x10": "N",
                "0x20": "C",
            }
        if n > PUBLIC_58B_BUTTONS_OFFSET:
            buttons = payload[PUBLIC_58B_BUTTONS_OFFSET]
            message.candidates.append(_candidate(
                name="buttons_byte",
                payload=payload,
                offset=PUBLIC_58B_BUTTONS_OFFSET,
                width=1,
                value=buttons,
                confidence=PUBLIC_CLAIM,
                note="public claim: 0x02 Fn, 0x04 photo/video, 0x60 shutter, 0x80 pause",
            ))
            message.hypotheses["public_button_bits"] = {
                "0x02": "Fn",
                "0x04": "photo_video",
                "0x60": "shutter",
                "0x80": "pause",
            }
    else:
        message.variant = f"unknown_{n}B"
        message.flags.extend(["unknown_length", "unverified_layout"])


def decode_rc_status(message: DecodedMessage) -> None:
    """Classify 06/1e status push/reply (live 6 B vs public 19 B)."""
    payload = message.payload
    n = len(payload)
    message.kind = "rc_status"
    if n == 6:
        message.variant = "live_6B_status_push"
        message.flags.extend([
            "live_push_format",
            "payload_semantics_hypothesis_only",
        ])
        message.notes.append(
            "LIVE: 6 B push 28 0a 00 00 64 01 from 0x06 to 0x0a at ~1 Hz, "
            "type 0x20, seq 0x0001; query produced the same push, not 19 B."
        )
        value0 = _u16le(payload, 0)
        if value0 is not None:
            message.candidates.append(_candidate(
                name="possible_voltage_mv",
                payload=payload,
                offset=0,
                width=2,
                value=value0,
                confidence=HYPOTHESIS,
                note="0x0a28 = 2600; might be mV but unverified",
            ))
            message.hypotheses["possible_voltage_mv"] = value0
        if n > 4:
            message.candidates.append(_candidate(
                name="possible_percent",
                payload=payload,
                offset=4,
                width=1,
                value=payload[4],
                confidence=HYPOTHESIS,
                note="0x64 = 100; might be battery percent but unverified",
            ))
        if n > 5:
            message.candidates.append(_candidate(
                name="possible_status",
                payload=payload,
                offset=5,
                width=1,
                value=payload[5],
                confidence=HYPOTHESIS,
                note="0x01; might be status but unverified",
            ))
    elif n == 19:
        message.variant = "public_19B_status_claim"
        message.flags.extend([
            "public_claim_layout_unverified",
            "not_observed_live_on_our_unit",
        ])
        if n > PUBLIC_19B_BATTERY_OFFSET:
            message.candidates.append(_candidate(
                name="battery_percent",
                payload=payload,
                offset=PUBLIC_19B_BATTERY_OFFSET,
                width=1,
                value=payload[PUBLIC_19B_BATTERY_OFFSET],
                confidence=PUBLIC_CLAIM,
                note="public RC-N3 claim: byte 15 = battery percent",
            ))
    else:
        message.variant = f"unknown_{n}B"
        message.flags.extend(["unknown_length", "unverified_layout"])


def decode_message(frame: Any, raw_frame: bytes = b"") -> DecodedMessage:
    """Turn a ``duml.frame.Frame`` into a raw-preserving DecodedMessage."""
    message = DecodedMessage(
        source=frame.sender,
        target=frame.receiver,
        seq=frame.seq,
        cmd_type=frame.cmd_type,
        cmd_set=frame.cmd_set,
        cmd_id=frame.cmd_id,
        payload=bytes(frame.payload),
        raw_frame=bytes(raw_frame),
        kind="other",
        variant="unclassified",
    )
    if frame.cmd_type not in KNOWN_CMD_TYPES:
        message.flags.append("unknown_cmd_type")
    route = (frame.cmd_set, frame.cmd_id)
    if frame.cmd_type in (CMD_TYPE_ACK, CMD_TYPE_NOACK):
        message.kind = "request"
        message.variant = "request_frame"
        message.flags.append("request_not_device_report")
        return message
    if route == (0x06, 0x01):
        decode_rc_channels(message)
    elif route == (0x06, 0x27):
        decode_rc_detection(message)
    elif route == (0x06, 0x1E):
        decode_rc_status(message)
    elif route == (0x00, 0x01):
        message.kind = "identity_version"
        message.variant = f"version_reply_{len(frame.payload)}B"
        message.flags.append("raw_payload_preserved")
    else:
        message.flags.append("no_semantic_parser")
    return message


class StreamDecoder:
    """Incremental DUML v1 byte-stream decoder with resynchronisation.

    Uses ``duml.frame.decode`` for CRC validation and frame parsing.  Leading
    or embedded garbage is skipped byte-by-byte until a valid frame starts;
    invalid checksums are counted and resynchronised past.
    """

    def __init__(self) -> None:
        self._buf = bytearray()
        self.stats = StreamStats()

    def _scan_ahead_for_frame(self) -> int | None:
        """Find a complete CRC-valid frame at offset > 0 in the buffer."""
        buf = bytes(self._buf)
        pos = 1
        while True:
            pos = buf.find(SYNC, pos)
            if pos < 0:
                return None
            if len(buf) - pos >= 4:
                total = buf[pos + 1] | ((buf[pos + 2] & 0x03) << 8)
                version = (buf[pos + 2] >> 2) & 0x3F
                if (
                    total < BODY_OVERHEAD
                    or total > MAX_FRAME
                    or version != VERSION_V1
                    or crc8(buf[pos:pos + 3]) != buf[pos + 3]
                ):
                    pos += 1
                    continue
            try:
                decode(buf[pos:])
            except (NeedMoreData, FrameError):
                pos += 1
                continue
            return pos

    def feed(self, data: bytes | bytearray | memoryview) -> list[DecodedMessage]:
        self._buf.extend(bytes(data))
        out: list[DecodedMessage] = []
        while True:
            if not self._buf:
                break
            idx = self._buf.find(SYNC)
            if idx < 0:
                self.stats.garbage_bytes += len(self._buf)
                self.stats.resync_events += 1
                self._buf.clear()
                break
            if idx > 0:
                self.stats.garbage_bytes += idx
                self.stats.resync_events += 1
                del self._buf[:idx]
            if len(self._buf) < 4:
                break
            total = self._buf[1] | ((self._buf[2] & 0x03) << 8)
            version = (self._buf[2] >> 2) & 0x3F
            if total < BODY_OVERHEAD or total > MAX_FRAME or version != VERSION_V1:
                self.stats.framing_errors += 1
                self.stats.garbage_bytes += 1
                self.stats.resync_events += 1
                del self._buf[:1]
                continue
            # Validate CRC8 as soon as the 4-byte header exists, BEFORE
            # waiting for the whole claimed total length.  Otherwise a false
            # 0x55 with plausible length/version can stall resync and swallow
            # a following valid frame.
            if crc8(self._buf[:3]) != self._buf[3]:
                self.stats.framing_errors += 1
                self.stats.garbage_bytes += 1
                self.stats.resync_events += 1
                del self._buf[:1]
                continue
            if len(self._buf) < total:
                # A false 0x55 with valid CRC8 and a long claimed total must
                # not stall/swallow a complete valid frame already buffered.
                ahead = self._scan_ahead_for_frame()
                if ahead is not None:
                    self.stats.garbage_bytes += ahead
                    self.stats.resync_events += 1
                    del self._buf[:ahead]
                    continue
                break
            candidate = bytes(self._buf[:total])
            try:
                frame, used = decode(candidate)
            except FrameError:
                # Header CRC8 already validated above, so a complete frame
                # that still fails the codec is a CRC16/body failure.
                self.stats.crc_errors += 1
                self.stats.garbage_bytes += 1
                self.stats.resync_events += 1
                del self._buf[:1]
                continue
            except NeedMoreData:
                break
            del self._buf[:used]
            self.stats.frames += 1
            out.append(decode_message(frame, candidate))
        self.stats.partial_bytes = len(self._buf)
        return out

    def finish(self) -> bytes:
        """Return any unconsumed trailing bytes (e.g. truncated frame)."""
        rest = bytes(self._buf)
        self.stats.partial_bytes = len(rest)
        return rest

    def reset(self) -> None:
        """Clear buffered bytes and counters, ready for a new stream."""
        self._buf.clear()
        self.stats = StreamStats()


def decode_bytes(data: bytes) -> tuple[list[DecodedMessage], StreamStats, bytes]:
    """Decode a complete byte buffer; returns (messages, stats, trailing)."""
    dec = StreamDecoder()
    messages = dec.feed(data)
    rest = dec.finish()
    return messages, dec.stats, rest
