"""Offline reference implementation for the FPV Remote Controller 3 (rc171) bridge.

This package decodes the documented 13-byte RC3 stick payload, the surrounding
20-byte RM 0x96 frame, and the 25-byte DUSS 0x06/0x05 parameter payload. It
contains NO hardware, USB, ADB, SPI, RF, or filesystem-device access.
"""

from .rc3_protocol import (
    DussParameterPayload,
    FrameError,
    PayloadClassification,
    RmFrame,
    Rc3StickPayload,
    classify_stick_payload,
    decode_duss_parameter_payload,
    decode_rm_frame,
    decode_stick_payload,
    encode_duss_parameter_payload,
    encode_rm_frame,
    encode_stick_payload,
    extract_rm_frame,
)
from .hid_map import HidCalibration, HidMapper, Rc3HidReport
from .simulator import VirtualGamepad

__all__ = [
    "DussParameterPayload",
    "FrameError",
    "HidCalibration",
    "HidMapper",
    "PayloadClassification",
    "Rc3HidReport",
    "Rc3StickPayload",
    "RmFrame",
    "VirtualGamepad",
    "classify_stick_payload",
    "decode_duss_parameter_payload",
    "decode_rm_frame",
    "decode_stick_payload",
    "encode_duss_parameter_payload",
    "encode_rm_frame",
    "encode_stick_payload",
    "extract_rm_frame",
]
