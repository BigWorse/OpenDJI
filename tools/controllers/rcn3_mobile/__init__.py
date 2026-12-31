"""Offline prototype for an Android USB-OTG + BLE-HID/ESP32 RC-N3 bridge.

Pure stdlib; no USB/serial/hardware imports and no DUML transmit path.
See DESIGN_AND_RISK_REPORT.md and README.md in this directory.
"""

from .rcn3_duml import (
    ButtonsFrame,
    ChannelFrame,
    DumlStreamParser,
    RcN3Decoder,
    StatusFrame,
    parse_frame,
)
from .hid_mapper import (
    AxisCalibration,
    CalibrationSet,
    HidMapper,
    HidReport,
    MobileBridgeSimulator,
)

__all__ = [
    "ButtonsFrame",
    "ChannelFrame",
    "StatusFrame",
    "DumlStreamParser",
    "RcN3Decoder",
    "parse_frame",
    "AxisCalibration",
    "CalibrationSet",
    "HidMapper",
    "HidReport",
    "MobileBridgeSimulator",
]
