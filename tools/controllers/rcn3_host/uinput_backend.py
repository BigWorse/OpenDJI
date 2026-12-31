"""Linux uinput backend for the portable VirtualJoystick (DRY-RUN by default).

This module never opens device nodes at import time.  ``dry_run=True`` is the
default and guarantees that ``open()`` / ``emit()`` / ``close()`` perform no
file-descriptor syscalls.  Tests and the offline CLI therefore cannot touch
``/dev/uinput`` by accident.

Watchdog contract: this backend has no timer/event loop of its own.  The
caller must drive ``joystick.tick()`` + ``emit()`` (or ``emit_tick()``)
periodically even when no DUML frames arrive, so a lost controller link
becomes neutral according to ``VirtualJoystick.timeout``.

The non-dry-run path uses the modern ``UI_DEV_SETUP`` + ``UI_ABS_SETUP``
ioctls consistently (no legacy ``uinput_user_dev`` write mixed in) and all
syscalls are injectable so tests can verify the sequence with fakes without
opening ``/dev/uinput``.
"""

from __future__ import annotations

import os
import struct
from typing import Callable

from .hid import (
    BUTTON_NAMES,
    HIDReport,
    VirtualJoystick,
)

# Linux input/uinput constants (64-bit ABI, no external deps).
EV_SYN = 0x00
EV_KEY = 0x01
EV_ABS = 0x03
SYN_REPORT = 0

ABS_X = 0x00
ABS_Y = 0x01
ABS_Z = 0x02
ABS_RX = 0x03
ABS_RY = 0x04
ABS_RZ = 0x05
BTN_GAMEPAD = 0x130  # BTN_SOUTH; following BTN_* are contiguous

# ioctl encodings from <linux/uinput.h>:
#   UI_SET_EVBIT  = _IOW('U', 100, int) = 0x40045564
#   UI_SET_KEYBIT = _IOW('U', 101, int) = 0x40045565
#   UI_SET_ABSBIT = _IOW('U', 103, int) = 0x40045567
#   UI_DEV_SETUP  = _IOW('U', 3, struct uinput_setup) = 0x405C5503
#   UI_ABS_SETUP  = _IOW('U', 4, struct uinput_abs_setup) = 0x401C5504
#   UI_DEV_CREATE = _IO('U', 1) = 0x5501
#   UI_DEV_DESTROY = _IO('U', 2) = 0x5502
UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
UI_SET_ABSBIT = 0x40045567
UI_DEV_SETUP = 0x405C5503
UI_ABS_SETUP = 0x401C5504
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502

# struct input_event on 64-bit Linux: two longs (timeval), u16 type/code, s32 value
INPUT_EVENT_STRUCT = struct.Struct("llHHi")
# struct uinput_abs_setup: u16 code, u16 pad, input_absinfo (6 x s32) = 28 B
ABS_SETUP_STRUCT = struct.Struct("<HHiiiiii")
# struct uinput_setup: input_id (4 x u16) + name[80] + u32 ff_effects_max = 92 B
UI_DEV_SETUP_STRUCT = struct.Struct("<HHHH80sI")


class LinuxUinputBackend:
    """Optional Linux uinput writer; dry-run unless explicitly disabled."""

    def __init__(
        self,
        path: str = "/dev/uinput",
        *,
        dry_run: bool = True,
        name: str = "OpenDJI RC-N3 Virtual Joystick",
        opener: Callable[..., int] | None = None,
        ioctl_fn: Callable[..., int] | None = None,
        writer: Callable[..., int] | None = None,
        closer: Callable[..., None] | None = None,
    ) -> None:
        self.path = path
        self.dry_run = dry_run
        self.name = name
        self._opener = opener or os.open
        self._ioctl = ioctl_fn
        self._writer = writer
        self._closer = closer
        self._fd: int | None = None
        self.last_report: HIDReport | None = None
        self.history: list[HIDReport] = []

    @property
    def is_open(self) -> bool:
        return self._fd is not None

    def _resolve_ioctl(self) -> Callable[..., int]:
        if self._ioctl is not None:
            return self._ioctl
        import fcntl

        return fcntl.ioctl

    def _resolve_writer(self) -> Callable[..., int]:
        return self._writer if self._writer is not None else os.write

    def _resolve_closer(self) -> Callable[..., None]:
        return self._closer if self._closer is not None else os.close

    def open(self) -> bool:
        """Open/setup uinput unless dry-run.  Returns True if fd is open."""
        if self.dry_run:
            return False
        if self._fd is not None:
            return True

        ioctl_fn = self._resolve_ioctl()
        closer = self._resolve_closer()
        fd = self._opener(self.path, os.O_WRONLY | os.O_NONBLOCK)
        try:
            def checked_ioctl(request: int, arg: int | bytes = 0) -> None:
                result = ioctl_fn(fd, request, arg)
                if isinstance(result, int) and result < 0:
                    raise OSError(
                        f"uinput ioctl {request:#x} failed: {result}"
                    )

            checked_ioctl(UI_SET_EVBIT, EV_KEY)
            checked_ioctl(UI_SET_EVBIT, EV_ABS)
            for idx in range(len(BUTTON_NAMES)):
                checked_ioctl(UI_SET_KEYBIT, BTN_GAMEPAD + idx)
            for abs_code in (ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ):
                checked_ioctl(UI_SET_ABSBIT, abs_code)
                # input_absinfo: value, min, max, fuzz, flat, resolution
                info = ABS_SETUP_STRUCT.pack(
                    abs_code, 0, 0, -32767, 32767, 0, 0, 0
                )
                checked_ioctl(UI_ABS_SETUP, info)
            encoded_name = self.name.encode("utf-8")[:79]
            setup = UI_DEV_SETUP_STRUCT.pack(
                0x03, 0x2CA3, 0x1020, 0x0404, encoded_name, 0
            )
            checked_ioctl(UI_DEV_SETUP, setup)
            checked_ioctl(UI_DEV_CREATE)
        except Exception:
            try:
                closer(fd)
            finally:
                self._fd = None
            raise
        self._fd = fd
        return True

    def _write_all(self, data: bytes) -> None:
        assert self._fd is not None
        writer = self._resolve_writer()
        written = writer(self._fd, data)
        if written != len(data):
            raise OSError(
                f"short uinput write: {written} != {len(data)}"
            )

    def _emit_event(self, ev_type: int, code: int, value: int) -> None:
        self._write_all(INPUT_EVENT_STRUCT.pack(0, 0, ev_type, code, value))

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

    def emit_tick(self, joystick: VirtualJoystick,
                  now: float | None = None) -> HIDReport:
        """Advance watchdog and emit resulting report (call periodically)."""
        report = joystick.tick(now)
        self.emit(report)
        return report

    def close(self) -> None:
        if self._fd is None:
            return
        fd = self._fd
        closer = self._resolve_closer()
        try:
            if not self.dry_run:
                ioctl_fn = self._resolve_ioctl()
                result = ioctl_fn(fd, UI_DEV_DESTROY, 0)
                if isinstance(result, int) and result < 0:
                    raise OSError(
                        f"UI_DEV_DESTROY failed: {result}"
                    )
        finally:
            if not self.dry_run:
                closer(fd)
            self._fd = None
