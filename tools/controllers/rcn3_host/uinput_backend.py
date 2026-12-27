"""Linux uinput backend for the portable VirtualJoystick (DRY-RUN by default).

This module never opens device nodes at import time.  ``dry_run=True`` is the
default and guarantees that ``open()`` / ``emit()`` / ``close()`` perform no
file-descriptor syscalls.  Tests and the offline CLI therefore cannot touch
``/dev/uinput`` by accident.

The non-dry-run path is a small, conventional evdev/uinput writer; it has not
been exercised by the offline test suite (and must not be run in unit tests).
"""

from __future__ import annotations

import os
import struct
from typing import Callable

from .hid import (
    AXIS_NAMES,
    BUTTON_NAMES,
    HIDReport,
)

# Minimal Linux input/uinput constants (x86_64/arm64 ABI, no external deps).
EV_SYN = 0x00
EV_KEY = 0x01
EV_ABS = 0x03
SYN_REPORT = 0

ABS_X = 0x00
ABS_Y = 0x01
ABS_RX = 0x03
ABS_RY = 0x04
ABS_Z = 0x02
ABS_RZ = 0x05
BTN_GAMEPAD = 0x130  # BTN_SOUTH; following BTN_* are contiguous

UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
UI_SET_ABSBIT = 0x40045567
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502

# struct input_event on 64-bit Linux: two longs (timeval), u16 type/code, s32 value
INPUT_EVENT_STRUCT = struct.Struct("llHHi")
# struct uinput_abs_setup: u16 code, pad, input_absinfo (6 x s32)
ABS_SETUP_STRUCT = struct.Struct("<HHiiiiii")
UI_ABS_SETUP = 0x401C04  # _IOW('U', 4, struct uinput_abs_setup) on 64-bit


class LinuxUinputBackend:
    """Optional Linux uinput writer; dry-run unless explicitly disabled."""

    def __init__(
        self,
        path: str = "/dev/uinput",
        *,
        dry_run: bool = True,
        name: str = "OpenDJI RC-N3 Virtual Joystick",
        opener: Callable[..., int] | None = None,
    ) -> None:
        self.path = path
        self.dry_run = dry_run
        self.name = name
        self._opener = opener or os.open
        self._fd: int | None = None
        self.last_report: HIDReport | None = None
        self.history: list[HIDReport] = []

    @property
    def is_open(self) -> bool:
        return self._fd is not None

    def open(self) -> bool:
        """Open/setup uinput unless dry-run.  Returns True if fd is open."""
        if self.dry_run:
            return False
        if self._fd is not None:
            return True
        import fcntl

        fd = self._opener(self.path, os.O_WRONLY | os.O_NONBLOCK)
        try:
            fcntl.ioctl(fd, UI_SET_EVBIT, EV_KEY)
            fcntl.ioctl(fd, UI_SET_EVBIT, EV_ABS)
            for idx in range(len(BUTTON_NAMES)):
                fcntl.ioctl(fd, UI_SET_KEYBIT, BTN_GAMEPAD + idx)
            for abs_code in (ABS_X, ABS_Y, ABS_RX, ABS_RY, ABS_Z, ABS_RZ):
                fcntl.ioctl(fd, UI_SET_ABSBIT, abs_code)
                # input_absinfo: value, min, max, fuzz, flat, resolution
                info = ABS_SETUP_STRUCT.pack(
                    abs_code, 0, -32767, 32767, 0, 0, 0
                )
                fcntl.ioctl(fd, UI_ABS_SETUP, info)
            # uinput_user_dev: name[80] + input_id(4xu16) + ff_effects_max(u32)
            # + 4*64 absinfo (4*u32 + 6*s32 each) = 1116 bytes on 64-bit.
            uidev = bytearray(1116)
            encoded = self.name.encode("utf-8")[:79]
            uidev[:len(encoded)] = encoded
            struct.pack_into(
                "<HHHH", uidev, 80,
                0x03, 0x2CA3, 0x1020, 0x0404,
            )
            os.write(fd, bytes(uidev))
            fcntl.ioctl(fd, UI_DEV_CREATE)
        except Exception:
            try:
                os.close(fd)
            finally:
                self._fd = None
            raise
        self._fd = fd
        return True

    def _emit_event(self, ev_type: int, code: int, value: int) -> None:
        assert self._fd is not None
        os.write(self._fd, INPUT_EVENT_STRUCT.pack(0, 0, ev_type, code, value))

    def emit(self, report: HIDReport) -> bool:
        """Record/report state; writes only if non-dry-run and opened."""
        self.last_report = report
        self.history.append(report)
        if self.dry_run or self._fd is None:
            return False
        abs_codes = (ABS_X, ABS_Y, ABS_RX, ABS_RY, ABS_Z, ABS_RZ)
        for code, value in zip(abs_codes, report.axes):
            self._emit_event(EV_ABS, code, int(value))
        for idx in range(len(BUTTON_NAMES)):
            pressed = 1 if (report.buttons >> idx) & 1 else 0
            self._emit_event(EV_KEY, BTN_GAMEPAD + idx, pressed)
        self._emit_event(EV_SYN, SYN_REPORT, 0)
        return True

    def close(self) -> None:
        if self._fd is None:
            return
        if not self.dry_run:
            import fcntl

            try:
                fcntl.ioctl(self._fd, UI_DEV_DESTROY)
            finally:
                os.close(self._fd)
        self._fd = None
