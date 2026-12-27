"""Offline/static RC-N3 DUML input decoder and host virtual-joystick package.

No serial, USB or uinput device is opened on import or by the tests/CLI.
Live tests T2/T4 require an explicit owner gate.
"""

from __future__ import annotations

from .decoder import (
    CandidateField,
    DecodedMessage,
    StreamDecoder,
    StreamStats,
    decode_bytes,
    decode_message,
)
from .hid import (
    AXIS_NAMES,
    BUTTON_NAMES,
    HID_REPORT_SIZE,
    HIDReport,
    VirtualJoystick,
    apply_message_to_joystick,
)
from .polls import (
    PollFrame,
    build_calibration_get_t3,
    build_poll,
    build_rc_channels_poll,
    build_rc_detection_poll,
    build_rc_status_poll,
    build_simulator_mode_frame,
)
from .replay import ReplayResult, UnsafeReplayPathError, replay_file, replay_text

__all__ = [
    "CandidateField",
    "DecodedMessage",
    "StreamDecoder",
    "StreamStats",
    "decode_bytes",
    "decode_message",
    "AXIS_NAMES",
    "BUTTON_NAMES",
    "HID_REPORT_SIZE",
    "HIDReport",
    "VirtualJoystick",
    "apply_message_to_joystick",
    "PollFrame",
    "build_poll",
    "build_rc_channels_poll",
    "build_rc_detection_poll",
    "build_rc_status_poll",
    "build_calibration_get_t3",
    "build_simulator_mode_frame",
    "ReplayResult",
    "UnsafeReplayPathError",
    "replay_file",
    "replay_text",
]
