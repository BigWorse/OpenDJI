"""Portable virtual joystick / HID-report model (pure stdlib, no I/O).

The model is deliberately hardware-free so it can be used by any backend
(Linux uinput, Windows ViGEm, macOS, ESP32 BLE-HID) and tested offline.
Neutral-on-timeout watchdog is built in: if no input update arrives within
``timeout`` seconds the reported state becomes all-zero axes / no buttons
with the neutral and timed-out flags set.
"""

from __future__ import annotations

import math
import struct
import time
from dataclasses import dataclass
from typing import Callable, Iterable, Mapping

AXIS_NAMES = ("left_x", "left_y", "right_x", "right_y", "aux1", "aux2")

BUTTON_NAMES = (
    "fn",
    "photo",
    "shutter",
    "pause",
    "c1",
    "c2",
    "mode",
    "lock",
    "wheel_press",
    "aux1",
    "aux2",
    "aux3",
    "aux4",
    "aux5",
    "aux6",
    "aux7",
)

FLAG_NEUTRAL = 0x01
FLAG_TIMED_OUT = 0x02
FLAG_NO_INPUT = 0x04

# Deterministic portable report wire format (16 bytes):
# 6 x int16 LE axes (-32767..32767), uint16 LE button mask,
# uint8 mode, uint8 flags.
HID_REPORT_STRUCT = struct.Struct("<6hHBB")
HID_REPORT_SIZE = HID_REPORT_STRUCT.size
REPORT_ID = 0x01


@dataclass(frozen=True)
class HIDReport:
    axes: tuple[int, ...]
    buttons: int
    mode: int
    flags: int
    timestamp: float

    @property
    def neutral(self) -> bool:
        return bool(self.flags & FLAG_NEUTRAL)

    @property
    def timed_out(self) -> bool:
        return bool(self.flags & FLAG_TIMED_OUT)

    def to_bytes(self) -> bytes:
        return HID_REPORT_STRUCT.pack(
            *[int(a) for a in self.axes],
            self.buttons & 0xFFFF,
            self.mode & 0xFF,
            self.flags & 0xFF,
        )

    def to_dict(self) -> dict:
        return {
            "axes": dict(zip(AXIS_NAMES, self.axes)),
            "axes_raw": list(self.axes),
            "buttons": self.buttons,
            "mode": self.mode,
            "flags": self.flags,
            "neutral": self.neutral,
            "timed_out": self.timed_out,
            "timestamp": self.timestamp,
            "hex": self.to_bytes().hex(),
        }


def neutral_axes() -> dict[str, float]:
    return {name: 0.0 for name in AXIS_NAMES}


def _button_mask(buttons: int | Iterable[str]) -> int:
    if isinstance(buttons, int):
        return buttons & 0xFFFF
    mask = 0
    for name in buttons:
        if name not in BUTTON_NAMES:
            raise KeyError(f"unknown button name {name!r}")
        mask |= 1 << BUTTON_NAMES.index(name)
    return mask


def _scale_axis(value: float) -> int:
    v = max(-1.0, min(1.0, float(value)))
    return int(round(v * 32767.0))


class VirtualJoystick:
    """Portable joystick state with a neutral-on-timeout watchdog."""

    def __init__(
        self,
        *,
        timeout: float = 0.5,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        try:
            timeout_f = float(timeout)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("timeout must be a finite positive number") from exc
        if isinstance(timeout, bool) or not math.isfinite(timeout_f) or timeout_f <= 0:
            raise ValueError("timeout must be a finite positive number")
        self.timeout = timeout_f
        self._clock = clock
        self._axes: dict[str, float] = neutral_axes()
        self._buttons = 0
        self._mode = 0
        self._last_update: float | None = None
        self._last_report: HIDReport | None = None

    @property
    def has_input(self) -> bool:
        return self._last_update is not None

    @property
    def axes(self) -> dict[str, float]:
        """Current normalized axis values (copy)."""
        return dict(self._axes)

    def update(
        self,
        axes: Mapping[str, float] | None = None,
        buttons: int | Iterable[str] = 0,
        *,
        mode: int = 0,
        timestamp: float | None = None,
    ) -> HIDReport:
        try:
            now = float(self._clock() if timestamp is None else timestamp)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("timestamp must be a finite number") from exc
        if not math.isfinite(now):
            raise ValueError("timestamp must be a finite number")
        if self._last_update is not None and now < self._last_update:
            raise ValueError("timestamps must be monotonic non-decreasing")
        new_axes = neutral_axes()
        if axes:
            for name, value in axes.items():
                if name not in new_axes:
                    raise KeyError(f"unknown axis name {name!r}")
                new_axes[name] = max(-1.0, min(1.0, float(value)))
        self._axes = new_axes
        self._buttons = _button_mask(buttons)
        self._mode = mode & 0xFF
        self._last_update = now
        report = self._active_report(now)
        self._last_report = report
        return report

    def _neutral_report(self, now: float, *, no_input: bool = False) -> HIDReport:
        flags = FLAG_NEUTRAL | FLAG_TIMED_OUT
        if no_input:
            flags |= FLAG_NO_INPUT
        return HIDReport(
            axes=(0,) * len(AXIS_NAMES),
            buttons=0,
            mode=0,
            flags=flags,
            timestamp=now,
        )

    def _active_report(self, now: float) -> HIDReport:
        return HIDReport(
            axes=tuple(_scale_axis(self._axes[name]) for name in AXIS_NAMES),
            buttons=self._buttons,
            mode=self._mode,
            flags=0,
            timestamp=now,
        )

    def tick(self, now: float | None = None) -> HIDReport:
        """Return current report, forcing neutral after the watchdog timeout."""
        try:
            t = float(self._clock() if now is None else now)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("timestamp must be a finite number") from exc
        if not math.isfinite(t):
            raise ValueError("timestamp must be a finite number")
        if self._last_update is None:
            report = self._neutral_report(t, no_input=True)
            self._last_report = report
            return report
        if t < self._last_update:
            # Backwards clock step: never treat old state as fresh.  Clear the
            # timestamp so a new monotonic update is required to recover.
            self._axes = neutral_axes()
            self._buttons = 0
            self._mode = 0
            self._last_update = None
            report = self._neutral_report(t)
            self._last_report = report
            return report
        if (t - self._last_update) >= self.timeout:
            # Latch neutral state; stays neutral until a fresh update arrives.
            self._axes = neutral_axes()
            self._buttons = 0
            self._mode = 0
            report = self._neutral_report(t)
            self._last_report = report
            return report
        report = self._active_report(t)
        self._last_report = report
        return report

    # Alias used by some callers.
    get_report = tick


def apply_message_to_joystick(
    joystick: VirtualJoystick,
    message,
    *,
    allow_unverified_public_mapping: bool = False,
    timestamp: float | None = None,
) -> bool:
    """Optionally map a decoded message to joystick input.

    Default is False for every message: our LIVE 25 B/45 B/6 B formats have no
    evidence-backed axis/button mapping yet, so they must leave the joystick
    neutral rather than invent movement.  Only when the caller explicitly opts
    in with ``allow_unverified_public_mapping=True`` are PUBLIC_CLAIM
    candidates forwarded as clearly unverified simulation input:

    * 38 B ``06/01``: all five axes must be present and within the public
      claim range ~364..1684; an all-zero/out-of-range payload is rejected
      (returns False, joystick untouched) instead of clamping to full
      deflection.
    * 58 B ``06/27``: public mode byte (0x00 S / 0x10 N / 0x20 C -> 0/1/2)
      and public button bits (0x02 Fn, 0x04 photo/video, 0x60 shutter,
      0x80 pause) are mapped, preserving the current axes. Unknown mode byte
      rejects the update.
    """
    if not allow_unverified_public_mapping:
        return False

    by_name = {c.name: c for c in message.candidates}

    if message.kind == "rc_channels" and message.variant == "public_38B_claim":
        axes: dict[str, float] = {}
        for idx in range(5):
            cand = by_name.get(f"axis{idx}")
            if cand is None or not isinstance(cand.value, int):
                return False
            # Public claim: idle 1024, range ~364..1684 (half-span 660).
            lo, hi = 364, 1684
            if not (lo <= cand.value <= hi):
                return False
            axes[AXIS_NAMES[idx]] = max(
                -1.0, min(1.0, (cand.value - 1024) / 660.0)
            )
        if len(axes) != 5:
            return False
        joystick.update(axes, timestamp=timestamp)
        return True

    if message.kind == "rc_detection" and message.variant == "public_58B_claim":
        mode_cand = by_name.get("mode_byte")
        buttons_cand = by_name.get("buttons_byte")
        if mode_cand is None and buttons_cand is None:
            return False
        mode = 0
        if mode_cand is not None:
            mode_map = {0x00: 0, 0x10: 1, 0x20: 2}
            if mode_cand.value not in mode_map:
                return False
            mode = mode_map[mode_cand.value]
        buttons: list[str] = []
        if buttons_cand is not None and isinstance(buttons_cand.value, int):
            value = buttons_cand.value
            if value & 0x02:
                buttons.append("fn")
            if value & 0x04:
                buttons.append("photo")
            if value & 0x60:
                buttons.append("shutter")
            if value & 0x80:
                buttons.append("pause")
        joystick.update(
            joystick.axes, buttons, mode=mode, timestamp=timestamp
        )
        return True

    return False
