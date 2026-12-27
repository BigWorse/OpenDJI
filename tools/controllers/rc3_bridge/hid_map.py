"""Map decoded RC3 13-byte stick data to an 11-byte HID gamepad report.

The report layout follows the public hambats/dji-fpv-remote3-gamepad reference:

    0..1  X   (u16 LE)  left stick X
    2..3  Y   (u16 LE)  left stick Y, HID up = low
    4..5  Z   (u16 LE)  right stick X
    6..7  Rz  (u16 LE)  right stick Y, HID up = low
    8     buttons 1..8
    9     buttons 9..16 (switch byte; public tail-index conflict is configurable)
    10    Dial heartbeat (flips 0 <-> 255 every N fresh packets)

No device is opened here. This module only transforms bytes in memory.
"""

from __future__ import annotations

from dataclasses import dataclass
import struct
from typing import Sequence

from .rc3_protocol import (
    PUBLIC_HAMBATS_CENTER,
    PUBLIC_HAMBATS_MAX,
    PUBLIC_HAMBATS_MIN,
    Rc3StickPayload,
    TAIL_LAYOUT_HAMBATS,
    TAIL_LAYOUT_RIEBART,
)

REPORT_SIZE = 11
AXIS_RANGE = 1600  # 0..1600 as in the public HID mapping

# Transmitter stick-mode -> (left X, left Y, right X, right Y) raw channel
# indices. The decoded payload roles are fixed from the public capture:
# ch0 right X, ch1 right Y, ch2 left Y, ch3 left X.
# Mode 2 is public-verified (hambats). Modes 3 and 4 follow the standard
# 4-mode assignment grid and remain HYPOTHESIS until a bench correlation.
STICK_MODE_CHANNELS = {
    1: (3, 1, 0, 2),  # left yaw/pitch, right roll/throttle
    2: (3, 2, 0, 1),  # left yaw/throttle, right roll/pitch (PUBLIC verified)
    3: (0, 2, 3, 1),  # left roll/throttle, right yaw/pitch
    4: (0, 1, 3, 2),  # left roll/pitch, right yaw/throttle
}


@dataclass(frozen=True)
class HidCalibration:
    min: int = PUBLIC_HAMBATS_MIN
    center: int = PUBLIC_HAMBATS_CENTER
    max: int = PUBLIC_HAMBATS_MAX

    def __post_init__(self) -> None:
        if not (0 <= self.min < self.center < self.max <= 0x7FF):
            raise ValueError("calibration must satisfy 0 <= min < center < max <= 2047")

    def scale(self, raw: int) -> int:
        """Linear map [min,max] -> [0,1600], clamped."""
        if raw <= self.min:
            return 0
        if raw >= self.max:
            return AXIS_RANGE
        span = self.max - self.min
        value = round((raw - self.min) * AXIS_RANGE / span)
        return max(0, min(AXIS_RANGE, value))


# Both common calibrations are exposed. PUBLIC hambats: 192..1792 center 992.
# STATIC/local findings: 364..1684 center 1024 (capture observed endpoints).
CAL_HAMBATS = HidCalibration(192, 992, 1792)
CAL_CAPTURE = HidCalibration(364, 1024, 1684)


@dataclass(frozen=True)
class Rc3HidReport:
    x: int
    y: int
    z: int
    rz: int
    buttons_low: int
    buttons_high: int
    dial: int
    raw_payload: bytes = b""

    def to_bytes(self) -> bytes:
        for name, value in (
            ("x", self.x),
            ("y", self.y),
            ("z", self.z),
            ("rz", self.rz),
        ):
            if not 0 <= value <= 0xFFFF:
                raise ValueError(f"{name} out of u16 range")
        return struct.pack(
            "<HHHHBBB",
            self.x,
            self.y,
            self.z,
            self.rz,
            self.buttons_low & 0xFF,
            self.buttons_high & 0xFF,
            self.dial & 0xFF,
        )

    def to_dict(self) -> dict:
        return {
            "x": self.x,
            "y": self.y,
            "z": self.z,
            "rz": self.rz,
            "buttons_low": self.buttons_low,
            "buttons_high": self.buttons_high,
            "dial": self.dial,
            "raw_payload": self.raw_payload.hex(),
            "report_hex": self.to_bytes().hex(),
        }


class HidMapper:
    """Stateful mapper: calibration, stick mode, tail layout and heartbeat."""

    def __init__(
        self,
        *,
        stick_mode: int = 2,
        calibration: HidCalibration = CAL_HAMBATS,
        tail_layout: str = TAIL_LAYOUT_HAMBATS,
        heartbeat_every: int = 8,
    ) -> None:
        if stick_mode not in STICK_MODE_CHANNELS:
            raise ValueError("stick_mode must be 1, 2, 3 or 4")
        if tail_layout not in (TAIL_LAYOUT_HAMBATS, TAIL_LAYOUT_RIEBART):
            raise ValueError("tail_layout must be 'hambats' or 'riebart'")
        if heartbeat_every <= 0:
            raise ValueError("heartbeat_every must be positive")
        self.stick_mode = stick_mode
        self.calibration = calibration
        self.tail_layout = tail_layout
        self.heartbeat_every = heartbeat_every
        self._dial = 0
        self._fresh_since_flip = 0

    def reset_freshness(self) -> None:
        self._dial = 0
        self._fresh_since_flip = 0

    def neutral_channels(self) -> tuple[int, ...]:
        """Raw channels for centered sticks with throttle (ch2) at minimum."""
        center = self.calibration.center
        return (center, center, self.calibration.min, center, center)

    def map_channels(
        self,
        channels: Sequence[int],
        *,
        buttons_low: int = 0,
        buttons_high: int = 0,
        dial: int = 0,
        raw_payload: bytes = b"",
    ) -> Rc3HidReport:
        if len(channels) != 5:
            raise ValueError("expected five channels")
        lx, ly, rx, ry = STICK_MODE_CHANNELS[self.stick_mode]
        x = self.calibration.scale(channels[lx])
        y = AXIS_RANGE - self.calibration.scale(channels[ly])
        z = self.calibration.scale(channels[rx])
        rz = AXIS_RANGE - self.calibration.scale(channels[ry])
        return Rc3HidReport(
            x=x,
            y=y,
            z=z,
            rz=rz,
            buttons_low=buttons_low & 0xFF,
            buttons_high=buttons_high & 0xFF,
            dial=dial & 0xFF,
            raw_payload=bytes(raw_payload),
        )

    def neutral_report(self) -> Rc3HidReport:
        return self.map_channels(self.neutral_channels(), dial=0)

    def _buttons_high(self, stick: Rc3StickPayload) -> int:
        if self.tail_layout == TAIL_LAYOUT_HAMBATS:
            return stick.tail_bytes[0]  # payload[10] per public hambats doc
        return stick.tail_bytes[1]  # payload[11] per public Riebart capture

    def map_stick(self, stick: Rc3StickPayload, *, fresh: bool = True) -> Rc3HidReport:
        """Map one decoded stick payload. Only call with stick-classified data."""
        if fresh:
            self._fresh_since_flip += 1
            if self._fresh_since_flip >= self.heartbeat_every:
                self._fresh_since_flip = 0
                self._dial = 255 if self._dial == 0 else 0
        return self.map_channels(
            stick.channels,
            buttons_low=stick.buttons_byte,
            buttons_high=self._buttons_high(stick),
            dial=self._dial,
            raw_payload=stick.raw,
        )
