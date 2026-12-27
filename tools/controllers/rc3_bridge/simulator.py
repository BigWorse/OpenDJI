"""Deterministic virtual gamepad simulator with neutral-on-timeout watchdog.

No real clock, no /dev nodes, no uinput/FunctionFS calls. Timestamps are passed
in explicitly by callers/tests and must be monotonic non-decreasing.

All stick input paths re-validate with strict RC3 classification:
* protocol mode 3 (rc171) only;
* flags bit 0 clear;
* channels inside valid_range (default locally documented 364..1684).
Unknown/other0/bad-checksum/malformed records never update HID state and never
refresh the watchdog. A malformed frame does not immediately neutralise; the
last good state is held only until the watchdog timeout expires.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Optional

from .hid_map import HidMapper, Rc3HidReport
from .rc3_protocol import (
    DEFAULT_PROTOCOL_MODES,
    DEFAULT_VALID_RANGE,
    PROTOCOL_MODE_RC171,
    FrameError,
    Rc3StickPayload,
    classify_stick_payload,
    decode_rm_frame,
    decode_stick_payload,
)


@dataclass
class SimulatorStats:
    stick_frames: int = 0
    non_stick_frames: int = 0
    watchdog_trips: int = 0
    reports_emitted: int = 0
    malformed_frames: int = 0


@dataclass
class VirtualGamepad:
    """Stateful RC3->HID simulator with watchdog neutral on stale input."""

    mapper: HidMapper = field(default_factory=HidMapper)
    watchdog_timeout_s: float = 0.250
    protocol_modes: tuple[int, ...] = DEFAULT_PROTOCOL_MODES
    valid_range: tuple[int, int] = DEFAULT_VALID_RANGE
    stats: SimulatorStats = field(default_factory=SimulatorStats)

    def __post_init__(self) -> None:
        try:
            timeout = float(self.watchdog_timeout_s)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                "watchdog_timeout_s must be a finite positive number"
            ) from exc
        if (
            isinstance(self.watchdog_timeout_s, bool)
            or not math.isfinite(timeout)
            or timeout <= 0
        ):
            raise ValueError(
                "watchdog_timeout_s must be a finite positive number"
            )
        if tuple(self.protocol_modes) != (PROTOCOL_MODE_RC171,):
            raise ValueError(
                "VirtualGamepad RC3 bridge accepts only protocol mode 3 (rc171); "
                "Motion 3 mode 6 requires a separate mapper"
            )
        if len(self.valid_range) != 2:
            raise ValueError("valid_range must be a (low, high) pair")
        low, high = self.valid_range
        if (
            isinstance(low, bool)
            or isinstance(high, bool)
            or not isinstance(low, int)
            or not isinstance(high, int)
            or not (0 <= low < high <= 0x7FF)
        ):
            raise ValueError("invalid valid_range")
        self._last_stick_time: Optional[float] = None
        self._last_time: Optional[float] = None
        self._neutral_latched = False
        self._last_report: Optional[Rc3HidReport] = None

    @property
    def last_report(self) -> Optional[Rc3HidReport]:
        return self._last_report

    @property
    def neutral_latched(self) -> bool:
        return self._neutral_latched

    def _note_time(self, now: float) -> None:
        if isinstance(now, bool) or not isinstance(now, (int, float)):
            raise ValueError("timestamp must be a number")
        now_f = float(now)
        if not math.isfinite(now_f):
            raise ValueError("timestamp must be finite")
        if self._last_time is not None and now_f < self._last_time:
            raise ValueError("timestamps must be monotonic non-decreasing")
        self._last_time = now_f

    def start(self, now: float) -> Rc3HidReport:
        """Reset state/stats and emit the initial fail-safe neutral report."""
        if isinstance(now, bool) or not isinstance(now, (int, float)):
            raise ValueError("timestamp must be a number")
        now_f = float(now)
        if not math.isfinite(now_f):
            raise ValueError("timestamp must be finite")
        self._last_time = now_f
        self._last_stick_time = float(now)
        self._neutral_latched = False
        self.stats = replace(SimulatorStats())
        self.mapper.reset_freshness()
        report = self.mapper.neutral_report()
        self._last_report = report
        self.stats.reports_emitted += 1
        return report

    def _accept_stick_payload(
        self, stick: Rc3StickPayload, now: float
    ) -> Optional[Rc3HidReport]:
        try:
            classified = classify_stick_payload(
                stick.raw,
                protocol_modes=self.protocol_modes,
                valid_range=self.valid_range,
            )
        except FrameError:
            self.stats.non_stick_frames += 1
            return None
        if not classified.is_stick or classified.stick is None:
            self.stats.non_stick_frames += 1
            return None
        self.stats.stick_frames += 1
        self._last_stick_time = float(now)
        self._neutral_latched = False
        report = self.mapper.map_stick(classified.stick, fresh=True)
        self._last_report = report
        self.stats.reports_emitted += 1
        return report

    def feed_stick_bytes(self, payload13: bytes, now: float) -> Optional[Rc3HidReport]:
        """Validate/classify a bare 13-byte payload before updating state.

        Returns None when the payload is not an RC3 stick record. Raises
        FrameError for malformed length (state unchanged). Use
        feed_stick_bytes_safe() to turn malformed frames into a counter.
        """
        self._note_time(now)
        try:
            classified = classify_stick_payload(
                payload13,
                protocol_modes=self.protocol_modes,
                valid_range=self.valid_range,
            )
        except FrameError:
            raise
        if not classified.is_stick or classified.stick is None:
            self.stats.non_stick_frames += 1
            return None
        return self._accept_stick_payload(classified.stick, now)

    def feed_stick_bytes_safe(
        self, payload13: bytes, now: float
    ) -> Optional[Rc3HidReport]:
        self._note_time(now)
        try:
            classified = classify_stick_payload(
                payload13,
                protocol_modes=self.protocol_modes,
                valid_range=self.valid_range,
            )
        except FrameError:
            self.stats.malformed_frames += 1
            return None
        if not classified.is_stick or classified.stick is None:
            self.stats.non_stick_frames += 1
            return None
        return self._accept_stick_payload(classified.stick, now)

    def feed_stick_payload(
        self, stick: Rc3StickPayload, now: float
    ) -> Optional[Rc3HidReport]:
        """Re-validate a decoded payload; never trusts mode/flags/range blindly."""
        self._note_time(now)
        return self._accept_stick_payload(stick, now)

    def feed_rm_frame(self, data: bytes, now: float) -> Optional[Rc3HidReport]:
        """Decode/classify an RM frame; malformed frames raise FrameError."""
        self._note_time(now)
        frame = decode_rm_frame(
            data,
            protocol_modes=self.protocol_modes,
            valid_range=self.valid_range,
        )
        return self.feed_parsed_rm(frame, now)

    def feed_rm_frame_safe(
        self, data: bytes, now: float
    ) -> Optional[Rc3HidReport]:
        """Like feed_rm_frame but counts malformed frames without touching state."""
        self._note_time(now)
        try:
            frame = decode_rm_frame(
                data,
                protocol_modes=self.protocol_modes,
                valid_range=self.valid_range,
            )
        except FrameError:
            self.stats.malformed_frames += 1
            return None
        return self.feed_parsed_rm(frame, now)

    def feed_parsed_rm(self, frame, now: float) -> Optional[Rc3HidReport]:
        """Accept only strict stick-classified frames; others hold last state."""
        self._note_time(now)
        if frame.record_type == "stick" and frame.stick is not None:
            return self._accept_stick_payload(frame.stick, now)
        self.stats.non_stick_frames += 1
        # Deliberately do not refresh _last_stick_time and do not zero channels:
        # a 1 Hz other0 record inside a live stream must not become neutral.
        return None

    def tick(self, now: float) -> Optional[Rc3HidReport]:
        """Return a neutral report once when the watchdog timeout expires."""
        self._note_time(now)
        if self._last_stick_time is None:
            return None
        if self._neutral_latched:
            return None
        if now - self._last_stick_time < self.watchdog_timeout_s:
            return None
        self._neutral_latched = True
        self.stats.watchdog_trips += 1
        self.mapper.reset_freshness()
        report = self.mapper.neutral_report()
        self._last_report = report
        self.stats.reports_emitted += 1
        return report
