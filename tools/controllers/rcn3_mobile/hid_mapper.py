"""RC-N3 -> BLE-HID / ESP32 bridge mapper and offline simulator.

Report layout (17 bytes, report ID 0x01, all multi-byte fields little-endian):

    offset  size  field
    0       1     report_id = 0x01
    1       12    axes[6] as int16 LE:
                    lx, ly, rx, ry, aux1, aux2
                    range -32767..32767, 0 = neutral/center
    13      2     buttons bitmask (uint16 LE):
                    bit0 fn, bit1 photo/video, bit2 shutter, bit3 pause
    15      1     mode: 0 = S, 1 = N, 2 = C, 3 = unknown/unmapped
    16      1     flags:
                    bit0 axes valid
                    bit1 axes timeout/neutral (watchdog or never mapped)
                    bit2 buttons valid
                    bit3 buttons timeout/neutral
                    bit4 axes format unmapped (e.g. live 25 B 06/01)
                    bit5 buttons format unmapped (e.g. live 45 B 06/27)
                    bit6 axes mapping is UNVERIFIED/PUBLIC_CLAIM
                    bit7 buttons mapping is UNVERIFIED/PUBLIC_CLAIM

The same layout is mirrored in ``rcn3_hid_protocol.h``.  The default watchdog
is 250 ms: sticks and buttons are forced neutral/cleared when no fresh mapped
sample arrived within that window.  Time must be finite and monotonic: a
non-finite or backwards step fails safe to neutral/stale and clears the stale
timestamps.  A receiver (ESP32/Android) should apply the same timeout
independently as a second safety layer.

PUBLIC_CLAIM layouts (public 38 B / 58 B) are opt-in: ``HidMapper`` defaults
to ``allow_public_claim=False`` and fails safe to neutral if one appears.  When
enabled for offline demos/tests, reports still carry AXES_UNVERIFIED /
BUTTONS_UNVERIFIED flags so a runtime can choose to ignore them.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from typing import Sequence

try:  # package import and direct-script import both work
    from .rcn3_duml import (
        HYPOTHESIS,
        PUBLIC_CLAIM,
        UNVERIFIED,
        ButtonsFrame,
        ChannelFrame,
        RcN3Decoder,
        StatusFrame,
    )
except ImportError:  # pragma: no cover
    from rcn3_duml import (  # type: ignore
        HYPOTHESIS,
        PUBLIC_CLAIM,
        UNVERIFIED,
        ButtonsFrame,
        ChannelFrame,
        RcN3Decoder,
        StatusFrame,
    )

# ---------------------------------------------------------------------------
# Report contract
# ---------------------------------------------------------------------------
REPORT_ID = 0x01
REPORT_SIZE = 17
AXIS_COUNT = 6
AXIS_NAMES = ("lx", "ly", "rx", "ry", "aux1", "aux2")
NORMALIZED_MIN = -32767
NORMALIZED_MAX = 32767
WATCHDOG_DEFAULT_S = 0.25

# Report flags
FLAG_AXES_VALID = 0x01
FLAG_AXES_TIMEOUT = 0x02
FLAG_BUTTONS_VALID = 0x04
FLAG_BUTTONS_TIMEOUT = 0x08
FLAG_AXES_UNMAPPED = 0x10
FLAG_BUTTONS_UNMAPPED = 0x20
FLAG_AXES_UNVERIFIED = 0x40
FLAG_BUTTONS_UNVERIFIED = 0x80

_UNVERIFIED_FIELD_FLAGS = frozenset({PUBLIC_CLAIM, UNVERIFIED, HYPOTHESIS})

# Button bits
BTN_FN = 1 << 0
BTN_PHOTO_VIDEO = 1 << 1
BTN_SHUTTER = 1 << 2
BTN_PAUSE = 1 << 3

# Mode byte
MODE_S = 0
MODE_N = 1
MODE_C = 2
MODE_UNKNOWN = 3
MODE_CODES = {"S": MODE_S, "N": MODE_N, "C": MODE_C, "UNKNOWN": MODE_UNKNOWN}

PUBLIC_BUTTON_TO_HID = {
    "fn": BTN_FN,
    "photo_video": BTN_PHOTO_VIDEO,
    "shutter": BTN_SHUTTER,
    "pause": BTN_PAUSE,
}

# Public-claim RC-N3 idle/range values (axis order roles are HYPOTHESIS).
PUBLIC_AXIS_MIN = 364
PUBLIC_AXIS_CENTER = 1024
PUBLIC_AXIS_MAX = 1684


# ---------------------------------------------------------------------------
# Calibration
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class AxisCalibration:
    """Raw u16 -> normalized int16 calibration for one axis."""

    minimum: int
    center: int
    maximum: int
    invert: bool = False
    deadzone: float = 0.0

    def __post_init__(self) -> None:
        if not (0 <= self.minimum < self.center < self.maximum <= 0xFFFF):
            raise ValueError(
                "calibration requires 0 <= minimum < center < maximum <= 65535"
            )
        if not (0.0 <= self.deadzone < 1.0):
            raise ValueError("deadzone must be in [0, 1)")

    def with_center(self, center: int) -> "AxisCalibration":
        """Return a copy centred at ``center`` (keeps min/max/invert/deadzone)."""
        return AxisCalibration(
            self.minimum,
            center,
            self.maximum,
            self.invert,
            self.deadzone,
        )

    def normalize(self, raw: int) -> int:
        """Clamp to [min, max] and map linearly to [-32767, +32767].

        Integer rounding is half-up on the magnitude and matches the portable
        ``rcn3_hid_axis_from_raw`` helper in ``rcn3_hid_protocol.h``.
        """
        if raw < self.minimum:
            raw = self.minimum
        elif raw > self.maximum:
            raw = self.maximum

        if raw >= self.center:
            denom = self.maximum - self.center
            num = (raw - self.center) * NORMALIZED_MAX
            value = (num + denom // 2) // denom
        else:
            denom = self.center - self.minimum
            num = (self.center - raw) * NORMALIZED_MAX
            value = -((num + denom // 2) // denom)

        if value > NORMALIZED_MAX:
            value = NORMALIZED_MAX
        elif value < NORMALIZED_MIN:
            value = NORMALIZED_MIN
        if self.invert:
            value = -value
        if self.deadzone > 0.0:
            threshold = int(self.deadzone * NORMALIZED_MAX)
            if abs(value) <= threshold:
                return 0
        return int(value)


@dataclass(frozen=True)
class CalibrationSet:
    """Six axis calibrations in AXIS_NAMES order."""

    axes: tuple[AxisCalibration, ...]

    def __post_init__(self) -> None:
        if len(self.axes) != AXIS_COUNT:
            raise ValueError(f"expected {AXIS_COUNT} axis calibrations")

    @classmethod
    def public_rcn3(cls, *, invert_y: bool = False, deadzone: float = 0.0) -> "CalibrationSet":
        """Defaults from the public 364/1024/1684 claim (PUBLIC_CLAIM).

        Axis roles and raw direction are not verified on our live unit, so
        invert_y defaults to False; enable it only after a controlled sweep.
        """
        cals = []
        for name in AXIS_NAMES:
            inv = bool(invert_y and name in ("ly", "ry"))
            cals.append(
                AxisCalibration(
                    PUBLIC_AXIS_MIN,
                    PUBLIC_AXIS_CENTER,
                    PUBLIC_AXIS_MAX,
                    invert=inv,
                    deadzone=deadzone,
                )
            )
        return cls(tuple(cals))

    @classmethod
    def from_triples(
        cls,
        triples: Sequence[tuple[int, int, int]],
        *,
        invert_y: bool = False,
        deadzone: float = 0.0,
    ) -> "CalibrationSet":
        """Build from (min, center, max) triples; 5 triples pad aux2."""
        t = list(triples)
        if len(t) == 5:
            t.append((t[0][0], t[0][1], t[0][2]))
        if len(t) != AXIS_COUNT:
            raise ValueError("expected 5 or 6 (min, center, max) triples")
        cals = []
        for name, (mn, ctr, mx) in zip(AXIS_NAMES, t):
            inv = bool(invert_y and name in ("ly", "ry"))
            cals.append(AxisCalibration(mn, ctr, mx, invert=inv, deadzone=deadzone))
        return cls(tuple(cals))

    def replace(self, axis_name: str, calibration: AxisCalibration) -> "CalibrationSet":
        if axis_name not in AXIS_NAMES:
            raise KeyError(axis_name)
        idx = AXIS_NAMES.index(axis_name)
        axes = list(self.axes)
        axes[idx] = calibration
        return CalibrationSet(tuple(axes))

    def normalize_all(self, raw_axes: Sequence[int]) -> tuple[int, ...]:
        """Normalize 5 (public RC-N3) or 6 raw axes to six signed values."""
        vals = list(raw_axes)
        if len(vals) == 5:
            vals.append(self.axes[5].center)
        if len(vals) != AXIS_COUNT:
            raise ValueError(f"expected 5 or 6 raw axes, got {len(vals)}")
        return tuple(
            cal.normalize(raw) for cal, raw in zip(self.axes, vals)
        )


# ---------------------------------------------------------------------------
# HID report
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class HidReport:
    axes: tuple[int, ...] = (0,) * AXIS_COUNT
    buttons: int = 0
    mode: int = MODE_UNKNOWN
    flags: int = FLAG_AXES_TIMEOUT | FLAG_BUTTONS_TIMEOUT
    report_id: int = REPORT_ID

    def __post_init__(self) -> None:
        if self.report_id != REPORT_ID:
            raise ValueError("report_id must be 0x01")
        if len(self.axes) != AXIS_COUNT:
            raise ValueError(f"expected {AXIS_COUNT} axes")
        for value in self.axes:
            if not (NORMALIZED_MIN <= value <= NORMALIZED_MAX):
                raise ValueError("axis out of normalized range")
        if not (0 <= self.buttons <= 0xFFFF):
            raise ValueError("buttons must fit uint16")
        if not (0 <= self.mode <= MODE_UNKNOWN):
            raise ValueError("mode must be in 0..3")
        if not (0 <= self.flags <= 0xFF):
            raise ValueError("flags must fit uint8")

    @property
    def neutral(self) -> bool:
        """True only when sticks are centered, no buttons and mode unknown."""
        return (
            all(v == 0 for v in self.axes)
            and self.buttons == 0
            and self.mode == MODE_UNKNOWN
        )

    def pack(self) -> bytes:
        return struct.pack(
            "<B6hHBB",
            self.report_id,
            *self.axes,
            self.buttons,
            self.mode,
            self.flags,
        )

    @classmethod
    def unpack(cls, data: bytes | bytearray | memoryview) -> "HidReport":
        data = bytes(data)
        if len(data) != REPORT_SIZE:
            raise ValueError(f"expected {REPORT_SIZE} report bytes, got {len(data)}")
        report_id, *rest = struct.unpack("<B6hHBB", data)
        if report_id != REPORT_ID:
            raise ValueError(f"unexpected report id {report_id:#04x}")
        axes = tuple(rest[:AXIS_COUNT])
        buttons, mode, flags = rest[AXIS_COUNT : AXIS_COUNT + 3]
        return cls(axes=axes, buttons=buttons, mode=mode, flags=flags, report_id=report_id)

    def to_dict(self) -> dict:
        return {
            "report_id": self.report_id,
            "axes": {name: val for name, val in zip(AXIS_NAMES, self.axes)},
            "buttons": self.buttons,
            "mode": self.mode,
            "flags": self.flags,
            "packed_hex": self.pack().hex(),
        }


# ---------------------------------------------------------------------------
# Mapper / watchdog
# ---------------------------------------------------------------------------
class HidMapper:
    """Turn decoded RC-N3 events into safe HID reports."""

    def __init__(
        self,
        calibration: CalibrationSet | None = None,
        watchdog_s: float = WATCHDOG_DEFAULT_S,
        *,
        allow_public_claim: bool = False,
    ) -> None:
        try:
            watchdog = float(watchdog_s)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("watchdog_s must be a finite positive number") from exc
        if not math.isfinite(watchdog) or watchdog <= 0:
            raise ValueError("watchdog_s must be a finite positive number")
        self.calibration = calibration or CalibrationSet.public_rcn3()
        self.watchdog_s = watchdog
        self.allow_public_claim = bool(allow_public_claim)
        self._axes: tuple[int, ...] = (0,) * AXIS_COUNT
        self._buttons = 0
        self._mode = MODE_UNKNOWN
        self._last_axes: float | None = None
        self._last_buttons: float | None = None
        self._axes_valid = False
        self._buttons_valid = False
        self._axes_unmapped = False
        self._buttons_unmapped = False
        self._axes_unverified = False
        self._buttons_unverified = False
        self._last_status: StatusFrame | None = None

    @property
    def last_status(self) -> StatusFrame | None:
        return self._last_status

    @staticmethod
    def _finite_time(value: float) -> float | None:
        """Return a finite float timestamp, or None for nan/inf/bad clock."""
        try:
            t = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return t if math.isfinite(t) else None

    @staticmethod
    def _is_unverified(flag: str | None) -> bool:
        return flag in _UNVERIFIED_FIELD_FLAGS

    def apply_channels(self, event: ChannelFrame, now: float) -> None:
        if event.axes is None:
            # No verified mapping: fail safe to neutral rather than guess.
            self._axes = (0,) * AXIS_COUNT
            self._last_axes = None
            self._axes_valid = False
            self._axes_unmapped = True
            self._axes_unverified = False
            return
        unverified = self._is_unverified(event.field_flags.get("axes"))
        t = self._finite_time(now)
        if t is None or (self._last_axes is not None and t < self._last_axes):
            # Non-finite or backwards clock: never treat old state as fresh.
            self._axes = (0,) * AXIS_COUNT
            self._last_axes = None
            self._axes_valid = False
            self._axes_unmapped = False
            self._axes_unverified = unverified
            return
        if unverified and not self.allow_public_claim:
            self._axes = (0,) * AXIS_COUNT
            self._last_axes = None
            self._axes_valid = False
            self._axes_unmapped = False
            self._axes_unverified = True
            return
        self._axes = self.calibration.normalize_all(event.axes)
        self._last_axes = t
        self._axes_valid = True
        self._axes_unmapped = False
        self._axes_unverified = unverified

    def apply_buttons(self, event: ButtonsFrame, now: float) -> None:
        if event.buttons is None or event.mode is None:
            self._buttons = 0
            self._mode = MODE_UNKNOWN
            self._last_buttons = None
            self._buttons_valid = False
            self._buttons_unmapped = True
            self._buttons_unverified = False
            return
        unverified = self._is_unverified(event.field_flags.get("buttons"))
        t = self._finite_time(now)
        if t is None or (self._last_buttons is not None and t < self._last_buttons):
            self._buttons = 0
            self._mode = MODE_UNKNOWN
            self._last_buttons = None
            self._buttons_valid = False
            self._buttons_unmapped = False
            self._buttons_unverified = unverified
            return
        if unverified and not self.allow_public_claim:
            self._buttons = 0
            self._mode = MODE_UNKNOWN
            self._last_buttons = None
            self._buttons_valid = False
            self._buttons_unmapped = False
            self._buttons_unverified = True
            return
        mask = 0
        for name, bit in PUBLIC_BUTTON_TO_HID.items():
            if event.buttons.get(name, False):
                mask |= bit
        self._buttons = mask & 0xFFFF
        self._mode = MODE_CODES.get(event.mode, MODE_UNKNOWN)
        self._last_buttons = t
        self._buttons_valid = True
        self._buttons_unmapped = False
        self._buttons_unverified = unverified

    def apply_status(self, event: StatusFrame) -> None:
        # Status is not part of the 17-byte HID input report and does NOT
        # refresh the axes/buttons watchdog timestamps.
        self._last_status = event

    def build_report(self, now: float) -> HidReport:
        flags = 0
        axes = (0,) * AXIS_COUNT
        buttons = 0
        mode = MODE_UNKNOWN

        now_t = self._finite_time(now)
        if now_t is None:
            # Non-finite clock is unsafe: clear freshness for both streams.
            self._axes = (0,) * AXIS_COUNT
            self._buttons = 0
            self._mode = MODE_UNKNOWN
            self._last_axes = None
            self._last_buttons = None
            self._axes_valid = False
            self._buttons_valid = False
        else:
            if self._last_axes is not None and now_t < self._last_axes:
                # Backwards clock step: invalidate, do not treat as fresh.
                self._axes = (0,) * AXIS_COUNT
                self._last_axes = None
                self._axes_valid = False
            if self._last_buttons is not None and now_t < self._last_buttons:
                self._buttons = 0
                self._mode = MODE_UNKNOWN
                self._last_buttons = None
                self._buttons_valid = False

            axes_fresh = (
                self._axes_valid
                and self._last_axes is not None
                and (now_t - self._last_axes) <= self.watchdog_s
            )
            if axes_fresh:
                axes = self._axes
                flags |= FLAG_AXES_VALID
            else:
                flags |= FLAG_AXES_TIMEOUT
            if self._axes_unmapped:
                flags |= FLAG_AXES_UNMAPPED
            if self._axes_unverified:
                flags |= FLAG_AXES_UNVERIFIED

            buttons_fresh = (
                self._buttons_valid
                and self._last_buttons is not None
                and (now_t - self._last_buttons) <= self.watchdog_s
            )
            if buttons_fresh:
                buttons = self._buttons
                mode = self._mode
                flags |= FLAG_BUTTONS_VALID
            else:
                flags |= FLAG_BUTTONS_TIMEOUT
            if self._buttons_unmapped:
                flags |= FLAG_BUTTONS_UNMAPPED
            if self._buttons_unverified:
                flags |= FLAG_BUTTONS_UNVERIFIED
            return HidReport(axes=tuple(axes), buttons=buttons, mode=mode, flags=flags)

        # Non-finite timestamp path: everything stale/neutral.
        flags |= FLAG_AXES_TIMEOUT | FLAG_BUTTONS_TIMEOUT
        if self._axes_unmapped:
            flags |= FLAG_AXES_UNMAPPED
        if self._axes_unverified:
            flags |= FLAG_AXES_UNVERIFIED
        if self._buttons_unmapped:
            flags |= FLAG_BUTTONS_UNMAPPED
        if self._buttons_unverified:
            flags |= FLAG_BUTTONS_UNVERIFIED
        return HidReport(axes=tuple(axes), buttons=buttons, mode=mode, flags=flags)

    def force_neutral(self) -> None:
        """Immediately clear all live state and cached status."""
        self._axes = (0,) * AXIS_COUNT
        self._buttons = 0
        self._mode = MODE_UNKNOWN
        self._last_axes = None
        self._last_buttons = None
        self._axes_valid = False
        self._buttons_valid = False
        self._axes_unmapped = False
        self._buttons_unmapped = False
        self._axes_unverified = False
        self._buttons_unverified = False
        self._last_status = None


class MobileBridgeSimulator:
    """Offline end-to-end simulator: raw DUML bytes -> HID reports."""

    def __init__(self, mapper: HidMapper | None = None) -> None:
        self.decoder = RcN3Decoder()
        self.mapper = mapper or HidMapper()
        self.counts = {"channels": 0, "buttons": 0, "status": 0}

    def feed(self, data: bytes | bytearray | memoryview, now: float) -> HidReport:
        for event in self.decoder.feed(data):
            if isinstance(event, ChannelFrame):
                self.mapper.apply_channels(event, now)
                self.counts["channels"] += 1
            elif isinstance(event, ButtonsFrame):
                self.mapper.apply_buttons(event, now)
                self.counts["buttons"] += 1
            elif isinstance(event, StatusFrame):
                self.mapper.apply_status(event)
                self.counts["status"] += 1
        return self.mapper.build_report(now)

    def tick(self, now: float) -> HidReport:
        return self.mapper.build_report(now)

    def force_neutral(self) -> None:
        self.mapper.force_neutral()


__all__ = [
    "REPORT_ID",
    "REPORT_SIZE",
    "AXIS_COUNT",
    "AXIS_NAMES",
    "NORMALIZED_MIN",
    "NORMALIZED_MAX",
    "WATCHDOG_DEFAULT_S",
    "FLAG_AXES_VALID",
    "FLAG_AXES_TIMEOUT",
    "FLAG_BUTTONS_VALID",
    "FLAG_BUTTONS_TIMEOUT",
    "FLAG_AXES_UNMAPPED",
    "FLAG_BUTTONS_UNMAPPED",
    "FLAG_AXES_UNVERIFIED",
    "FLAG_BUTTONS_UNVERIFIED",
    "BTN_FN",
    "BTN_PHOTO_VIDEO",
    "BTN_SHUTTER",
    "BTN_PAUSE",
    "MODE_S",
    "MODE_N",
    "MODE_C",
    "MODE_UNKNOWN",
    "PUBLIC_AXIS_MIN",
    "PUBLIC_AXIS_CENTER",
    "PUBLIC_AXIS_MAX",
    "AxisCalibration",
    "CalibrationSet",
    "HidReport",
    "HidMapper",
    "MobileBridgeSimulator",
]
