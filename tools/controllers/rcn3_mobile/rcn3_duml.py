"""Offline RC-N3 DUML input parser (pure stdlib; no hardware I/O).

This module is deliberately *receive-only*: it parses validated DUML v1
frames from an abstract byte stream (what a CDC-ACM reader would hand it)
and decodes the RC-N3 command set 0x06 that we observed or that is publicly
claimed.  There is no transport and no frame serializer/encoder exported
here; fixtures and tests import ``encode`` directly from the repository
codec when they need to construct synthetic wire bytes:

    06/01  channels / stick values
    06/27  detection info (mode / buttons in the public layout)
    06/1e  status (battery in the public layout; a 6-byte push live)

There are NO serial-port, USB, ADB or hardware imports here and no function
that transmits anything.  In particular ``06/24 01`` (simulator / fast input
mode) is owner-gated in the roadmap and is NEVER sent by this module.

Provenance labels used for parsed fields:

    LIVE          observed on our own RC-N3 bottom port (2026-12-25 logs)
    PUBLIC_CLAIM  documented by public projects, not reproduced on our unit
    HYPOTHESIS    a cautious interpretation that must not drive HID output
    UNVERIFIED    length/byte is exposed raw but semantics are not confirmed

The live 25 B / 45 B / 6 B payloads are kept in separate formats from the
public 38 B / 58 B / 19 B layouts.  Public offsets are never applied to a
live payload: an unmapped live payload yields ``None``/``UNMAPPED`` fields,
not guessed axis values.
"""

from __future__ import annotations

import pathlib
import struct
import sys
from dataclasses import dataclass, field
from typing import Union

# Reuse the repository's single DUML v1 framing implementation instead of
# duplicating CRC code.  The path is relative to this file in the worktree.
_TOOLS_DIR = pathlib.Path(__file__).resolve().parents[2]
_DUML_DIR = _TOOLS_DIR / "duml"
if str(_DUML_DIR) not in sys.path:
    sys.path.insert(0, str(_DUML_DIR))

from duml.frame import (  # noqa: E402
    HEADER_LEN,
    MAX_FRAME,
    SYNC,
    Frame,
    FrameError,
    NeedMoreData,
    crc8,
    crc16,
    decode,
)

# ---------------------------------------------------------------------------
# Provenance labels
# ---------------------------------------------------------------------------
LIVE = "LIVE"
PUBLIC_CLAIM = "PUBLIC_CLAIM"
HYPOTHESIS = "HYPOTHESIS"
UNVERIFIED = "UNVERIFIED"
UNMAPPED = "UNMAPPED"

# ---------------------------------------------------------------------------
# RC-N3 DUML routes
# ---------------------------------------------------------------------------
CMD_SET_RC = 0x06
CMD_ID_CHANNELS = 0x01
CMD_ID_DETECTION = 0x27
CMD_ID_STATUS = 0x1E

# Documented only so a reader of the code sees the safety boundary.  This
# module has no TX path at all; the command is owner-gated in the roadmap.
OWNER_GATED_COMMANDS = {
    (0x06, 0x24): "06/24 simulator/fast input mode: owner-gated, never sent here",
}

# Expected RX direction on the RC-N3 CDC-ACM stream (LIVE logs show
# controller senders 0x06/0x0e and host receivers 0x0a/0x2a).  Request frames
# (0x40/0x42) and frames from other addresses are ignored by parse_frame().
CONTROLLER_SENDERS = frozenset({0x06, 0x0E})
HOST_RECEIVERS = frozenset({0x0A, 0x2A})
RX_PUSH_CMD_TYPES = frozenset({0x00, 0x20})  # codec PUSH=0x00, live push=0x20


def _is_device_rx_cmd_type(cmd_type: int) -> bool:
    """True for device replies (high bit set) and observed push types."""
    return bool(cmd_type & 0x80) or cmd_type in RX_PUSH_CMD_TYPES


# Public-claim RC-N3 38 B layout: five uint16 LE values (DengXiaoping8964 /
# eraycn / gladiusxosmium claims summarised in
# findings/protocol/controller-gfsk-public-refs.md §3.3).
PUBLIC_AXIS_OFFSETS_38 = (13, 16, 19, 22, 25)
PUBLIC_AXIS_ROLES_38 = ("axis_0", "axis_1", "axis_2", "axis_3", "axis_4")

# Public-claim RC-N3 58 B 06/27 layout.
PUBLIC_MODE_OFFSET_58 = 28
PUBLIC_BUTTONS_OFFSET_58 = 29
PUBLIC_MODE_MAP_58 = {0x00: "S", 0x10: "N", 0x20: "C"}
PUBLIC_BUTTON_MASKS_58 = {
    "fn": 0x02,
    "photo_video": 0x04,
    "shutter": 0x60,  # either 0x20 or 0x40 bit means shutter per public table
    "pause": 0x80,
}

# Public-claim RC-N3 19 B status layout: byte 15 = battery percent.
PUBLIC_BATTERY_OFFSET_19 = 15


# ---------------------------------------------------------------------------
# Parsed payload records
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ChannelFrame:
    """Decoded 06/01 (RC channel params) reply."""

    frame: Frame
    fmt: str
    payload: bytes
    status: int | None
    axes: tuple[int, ...] | None
    candidate_12bit: tuple[int, ...] | None = None
    field_flags: dict[str, str] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class ButtonsFrame:
    """Decoded 06/27 (detection info) reply."""

    frame: Frame
    fmt: str
    payload: bytes
    mode: str | None
    mode_raw: int | None
    buttons_raw: int | None
    buttons: dict[str, bool] | None
    field_flags: dict[str, str] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class StatusFrame:
    """Decoded 06/1e status reply/push."""

    frame: Frame
    fmt: str
    payload: bytes
    battery_percent: int | None
    hypotheses: dict[str, int] = field(default_factory=dict)
    field_flags: dict[str, str] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()


RcEvent = Union[ChannelFrame, ButtonsFrame, StatusFrame]


# ---------------------------------------------------------------------------
# Decoders for the individual command payloads
# ---------------------------------------------------------------------------
def _decode_channels(frame: Frame) -> ChannelFrame:
    p = frame.payload
    n = len(p)

    if n == 25:
        # LIVE: 00 followed by eight 3-byte groups (00 00 04 at idle).
        status = p[0]
        groups = tuple(p[1 + 3 * i : 4 + 3 * i] for i in range(8))
        u24_le = tuple(int.from_bytes(g, "little") for g in groups)
        # 0x040000 >> 8 == 0x0400 == 1024 at idle.  This is only a flagged
        # HYPOTHESIS; it is intentionally NOT exposed as ``axes``.
        candidate = tuple((v >> 8) & 0x0FFF for v in u24_le)
        return ChannelFrame(
            frame=frame,
            fmt="live_25",
            payload=p,
            status=status,
            axes=None,
            candidate_12bit=candidate,
            field_flags={
                "payload": LIVE,
                "status": LIVE,
                "candidate_12bit": HYPOTHESIS,
                "axes": UNMAPPED,
            },
            warnings=(
                "LIVE 25 B 06/01 payload is not axis-mapped; public 38 B "
                "offsets were NOT applied",
                "candidate_12bit groups (value>>8 & 0xfff) are HYPOTHESIS only "
                "and must not drive HID output",
            ),
        )

    if n == 38:
        if n < max(PUBLIC_AXIS_OFFSETS_38) + 2:
            axes = None
        else:
            axes = tuple(
                struct.unpack_from("<H", p, off)[0]
                for off in PUBLIC_AXIS_OFFSETS_38
            )
        return ChannelFrame(
            frame=frame,
            fmt="public_38",
            payload=p,
            status=p[0] if p else None,
            axes=axes,
            candidate_12bit=None,
            field_flags={
                "payload": PUBLIC_CLAIM,
                "status": UNVERIFIED,
                "axes": PUBLIC_CLAIM,
            },
            warnings=(
                "PUBLIC_CLAIM 38 B layout: axes at offsets 13/16/19/22/25; "
                "physical roles and directions are not verified on our unit",
            ),
        )

    return ChannelFrame(
        frame=frame,
        fmt="unknown_06_01",
        payload=p,
        status=p[0] if p else None,
        axes=None,
        candidate_12bit=None,
        field_flags={"payload": UNVERIFIED, "axes": UNMAPPED},
        warnings=(f"unrecognised 06/01 payload length {n} B; raw preserved",),
    )


def _decode_buttons(frame: Frame) -> ButtonsFrame:
    p = frame.payload
    n = len(p)

    if n == 45:
        # LIVE: raw only.  Byte 11 varied 0xc7/0xc8 and byte 19 varied
        # 0x17/0x18 independently in our logs (c7/17, c8/18, c7/18), but
        # without a controlled button capture no field is assigned a meaning.
        return ButtonsFrame(
            frame=frame,
            fmt="live_45",
            payload=p,
            mode=None,
            mode_raw=None,
            buttons_raw=None,
            buttons=None,
            field_flags={
                "payload": LIVE,
                "mode": UNMAPPED,
                "buttons": UNMAPPED,
            },
            warnings=(
                "LIVE 45 B 06/27 payload is not mapped; public 58 B mode/button "
                "offsets (28/29) were NOT applied",
            ),
        )

    if n == 58 and n > PUBLIC_BUTTONS_OFFSET_58:
        mode_raw = p[PUBLIC_MODE_OFFSET_58]
        mode = PUBLIC_MODE_MAP_58.get(mode_raw, "UNKNOWN")
        buttons_raw = p[PUBLIC_BUTTONS_OFFSET_58]
        buttons = {
            name: bool(buttons_raw & mask)
            for name, mask in PUBLIC_BUTTON_MASKS_58.items()
        }
        warnings = [
            "PUBLIC_CLAIM 58 B layout: mode byte 28 is 0x00 S / 0x10 N / "
            "0x20 C; button bits at byte 29 are not verified on our unit",
        ]
        if mode == "UNKNOWN":
            warnings.append(
                f"mode byte {mode_raw:#04x} is not in the public S/N/C map; "
                "kept as UNKNOWN (format is still mapped)"
            )
        return ButtonsFrame(
            frame=frame,
            fmt="public_58",
            payload=p,
            mode=mode,
            mode_raw=mode_raw,
            buttons_raw=buttons_raw,
            buttons=buttons,
            field_flags={
                "payload": PUBLIC_CLAIM,
                "mode": PUBLIC_CLAIM,
                "buttons": PUBLIC_CLAIM,
            },
            warnings=tuple(warnings),
        )

    return ButtonsFrame(
        frame=frame,
        fmt="unknown_06_27",
        payload=p,
        mode=None,
        mode_raw=None,
        buttons_raw=None,
        buttons=None,
        field_flags={"payload": UNVERIFIED, "mode": UNMAPPED, "buttons": UNMAPPED},
        warnings=(f"unrecognised 06/27 payload length {n} B; raw preserved",),
    )


def _decode_status(frame: Frame) -> StatusFrame:
    p = frame.payload
    n = len(p)

    if n == 6:
        # LIVE push: 28 0a 00 00 64 01.  Candidate interpretation:
        # u16 LE 2600 (mV?), 100 (%), 1 (status), but all HYPOTHESIS.
        voltage = struct.unpack_from("<H", p, 0)[0]
        hypotheses = {
            "voltage_mv": voltage,
            "percent": p[4],
            "status": p[5],
        }
        return StatusFrame(
            frame=frame,
            fmt="live_6",
            payload=p,
            battery_percent=None,
            hypotheses=hypotheses,
            field_flags={
                "payload": LIVE,
                "voltage_mv": HYPOTHESIS,
                "percent": HYPOTHESIS,
                "status": HYPOTHESIS,
                "battery_percent": UNMAPPED,
            },
            warnings=(
                "LIVE 6 B 06/1e push: candidate fields are HYPOTHESIS only; "
                "public 19 B battery offset 15 was NOT applied",
            ),
        )

    if n == 19:
        raw_pct = p[PUBLIC_BATTERY_OFFSET_19]
        valid_battery = 0 <= raw_pct <= 100
        battery = raw_pct if valid_battery else None
        warnings = [
            "PUBLIC_CLAIM 19 B 06/1e layout: byte 15 = battery percent; "
            "not reproduced on our live firmware",
        ]
        if not valid_battery:
            warnings.append(
                f"battery byte {raw_pct} is outside 0..100; kept as None/unmapped"
            )
        return StatusFrame(
            frame=frame,
            fmt="public_19",
            payload=p,
            battery_percent=battery,
            hypotheses={},
            field_flags={
                "payload": PUBLIC_CLAIM,
                "battery_percent": PUBLIC_CLAIM if valid_battery else UNMAPPED,
            },
            warnings=tuple(warnings),
        )

    return StatusFrame(
        frame=frame,
        fmt="unknown_06_1e",
        payload=p,
        battery_percent=None,
        hypotheses={},
        field_flags={"payload": UNVERIFIED, "battery_percent": UNMAPPED},
        warnings=(f"unrecognised 06/1e payload length {n} B; raw preserved",),
    )


def parse_frame(frame: Frame) -> RcEvent | None:
    """Decode one validated DUML frame into an RC-N3 event, or return None.

    Only device-originated RX frames on RC-N3 command set 0x06 ids
    0x01/0x27/0x1e are interpreted: sender must be a controller target
    (0x06/0x0e), receiver a known host address (0x0a/0x2a), and cmd_type a
    reply (high bit set) or push (0x00/0x20).  Host request frames
    (cmd_type 0x40/0x42) are ignored even if their payload matches.
    """
    if frame.cmd_set != CMD_SET_RC:
        return None
    if frame.sender not in CONTROLLER_SENDERS:
        return None
    if frame.receiver not in HOST_RECEIVERS:
        return None
    if not _is_device_rx_cmd_type(frame.cmd_type):
        return None
    if frame.cmd_id == CMD_ID_CHANNELS:
        return _decode_channels(frame)
    if frame.cmd_id == CMD_ID_DETECTION:
        return _decode_buttons(frame)
    if frame.cmd_id == CMD_ID_STATUS:
        return _decode_status(frame)
    return None


# ---------------------------------------------------------------------------
# Incremental stream parser (abstract CDC-ACM byte stream)
# ---------------------------------------------------------------------------
class DumlStreamParser:
    """Incremental DUML v1 frame splitter with CRC-based resynchronisation.

    Feed arbitrary chunks (including partial frames and leading garbage).
    Complete, CRC-validated frames are returned in order.  No device is
    opened by this class.

    If a false 0x55 header (even with a valid CRC8 and a large claimed
    length) is incomplete at offset 0, the parser scans ahead for a complete
    CRC-valid frame already in the buffer instead of waiting blindly for up
    to MAX_FRAME (1023) bytes.  ``max_buffer`` cannot be configured below
    MAX_FRAME, and buffered candidate frames are never silently truncated.
    """

    def __init__(self, max_buffer: int = 4096) -> None:
        if max_buffer < MAX_FRAME:
            raise ValueError(
                f"max_buffer must be >= MAX_FRAME ({MAX_FRAME}), got {max_buffer}"
            )
        self.max_buffer = max_buffer
        self._buf = bytearray()
        self.frames_parsed = 0
        self.bytes_skipped = 0

    @property
    def pending_bytes(self) -> int:
        return len(self._buf)

    def reset(self) -> None:
        """Clear buffered bytes and all parser counters."""
        self._buf.clear()
        self.frames_parsed = 0
        self.bytes_skipped = 0

    def _scan_ahead_for_frame(self) -> tuple[int, Frame, int] | None:
        """Find a complete valid frame starting after offset 0, if any."""
        buf = bytes(self._buf)
        pos = 1
        while True:
            pos = buf.find(SYNC, pos)
            if pos < 0:
                return None
            remaining = len(buf) - pos
            if remaining >= HEADER_LEN:
                if crc8(buf[pos : pos + 3]) != buf[pos + 3]:
                    pos += 1
                    continue
            try:
                frame, used = decode(buf[pos:])
            except (NeedMoreData, FrameError):
                pos += 1
                continue
            return pos, frame, used

    def feed(self, data: bytes | bytearray | memoryview) -> list[Frame]:
        if not data:
            return []
        self._buf.extend(data)
        out: list[Frame] = []

        while self._buf:
            sync = self._buf.find(SYNC)
            if sync < 0:
                self.bytes_skipped += len(self._buf)
                self._buf.clear()
                break
            if sync > 0:
                del self._buf[:sync]
                self.bytes_skipped += sync

            # Validate the 4-byte header as soon as it is available.  This
            # avoids stalling on a false 0x55 whose header CRC is bad.
            if len(self._buf) >= HEADER_LEN:
                if crc8(bytes(self._buf[:3])) != self._buf[3]:
                    del self._buf[0]
                    self.bytes_skipped += 1
                    continue

            try:
                frame, used = decode(bytes(self._buf))
            except NeedMoreData:
                # A false 0x55 with a valid CRC8 and a long claimed length
                # must not block a complete valid frame already buffered.
                resync = self._scan_ahead_for_frame()
                if resync is None:
                    break
                offset, frame, used = resync
                del self._buf[:offset]
                self.bytes_skipped += offset
            except FrameError:
                del self._buf[0]
                self.bytes_skipped += 1
                continue

            out.append(frame)
            self.frames_parsed += 1
            del self._buf[:used]

        return out


class RcN3Decoder:
    """Stream parser + RC-N3 event decoder."""

    def __init__(self) -> None:
        self.parser = DumlStreamParser()

    def feed(self, data: bytes | bytearray | memoryview) -> list[RcEvent]:
        events: list[RcEvent] = []
        for frame in self.parser.feed(data):
            event = parse_frame(frame)
            if event is not None:
                events.append(event)
        return events

    def handle_frame(self, frame: Frame) -> RcEvent | None:
        return parse_frame(frame)


__all__ = [
    "LIVE",
    "PUBLIC_CLAIM",
    "HYPOTHESIS",
    "UNVERIFIED",
    "UNMAPPED",
    "CMD_SET_RC",
    "CMD_ID_CHANNELS",
    "CMD_ID_DETECTION",
    "CMD_ID_STATUS",
    "OWNER_GATED_COMMANDS",
    "PUBLIC_AXIS_OFFSETS_38",
    "PUBLIC_AXIS_ROLES_38",
    "CONTROLLER_SENDERS",
    "HOST_RECEIVERS",
    "RX_PUSH_CMD_TYPES",
    "ChannelFrame",
    "ButtonsFrame",
    "StatusFrame",
    "RcEvent",
    "parse_frame",
    "DumlStreamParser",
    "RcN3Decoder",
    "Frame",
    "FrameError",
    "NeedMoreData",
    "crc8",
    "crc16",
    "decode",
]
