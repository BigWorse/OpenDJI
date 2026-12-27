"""Deterministic virtual gamepad simulator with neutral-on-timeout watchdog.

No real clock, no /dev nodes, no uinput/FunctionFS calls. Timestamps are passed
in explicitly by callers/tests so behavior is fully reproducible offline.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .hid_map import HidMapper, Rc3HidReport
from .rc3_protocol import RmFrame, decode_rm_frame, decode_stick_payload


@dataclass
class SimulatorStats:
    stick_frames: int = 0
    non_stick_frames: int = 0
    watchdog_trips: int = 0
    reports_emitted: int = 0


@dataclass
class VirtualGamepad:
    """Stateful RC3->HID simulator with watchdog neutral on stale input."""

    mapper: HidMapper = field(default_factory=HidMapper)
    watchdog_timeout_s: float = 0.250
    stats: SimulatorStats = field(default_factory=SimulatorStats)

    def __post_init__(self) -> None:
        if self.watchdog_timeout_s <= 0:
            raise ValueError("watchdog_timeout_s must be positive")
        self._last_stick_time: Optional[float] = None
        self._neutral_latched = False
        self._last_report: Optional[Rc3HidReport] = None

    @property
    def last_report(self) -> Optional[Rc3HidReport]:
        return self._last_report

    @property
    def neutral_latched(self) -> bool:
        return self._neutral_latched

    def start(self, now: float) -> Rc3HidReport:
        """Emit the initial fail-safe neutral report."""
        self._last_stick_time = now
        self._neutral_latched = False
        self.mapper.reset_freshness()
        report = self.mapper.neutral_report()
        self._last_report = report
        self.stats.reports_emitted += 1
        return report

    def feed_stick_bytes(self, payload13: bytes, now: float) -> Rc3HidReport:
        return self.feed_stick_payload(decode_stick_payload(payload13), now)

    def feed_stick_payload(self, stick, now: float) -> Rc3HidReport:
        self.stats.stick_frames += 1
        self._last_stick_time = now
        self._neutral_latched = False
        report = self.mapper.map_stick(stick, fresh=True)
        self._last_report = report
        self.stats.reports_emitted += 1
        return report

    def feed_rm_frame(self, data: bytes, now: float) -> Optional[Rc3HidReport]:
        return self.feed_parsed_rm(decode_rm_frame(data), now)

    def feed_parsed_rm(self, frame: RmFrame, now: float) -> Optional[Rc3HidReport]:
        """Accept only stick-classified frames; other/unknown hold last state."""
        if frame.record_type == "stick" and frame.stick is not None:
            return self.feed_stick_payload(frame.stick, now)
        self.stats.non_stick_frames += 1
        # Deliberately do not refresh _last_stick_time and do not zero channels:
        # a 1 Hz other0 record inside a live stream must not become neutral.
        return None

    def tick(self, now: float) -> Optional[Rc3HidReport]:
        """Return a neutral report once when the watchdog timeout expires."""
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
