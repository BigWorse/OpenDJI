"""Locate and import the repo's pure-stdlib DUML codec.

The RC-N3 host tools deliberately reuse ``tools/duml/duml/frame.py`` instead
of carrying a second CRC/framing implementation.  Importing this module has
no hardware side effects (``tools/duml`` only imports ``pyusb`` lazily in its
transport module, which is not imported here).
"""

from __future__ import annotations

import sys
from pathlib import Path

_DUML_DIR = Path(__file__).resolve().parents[2] / "duml"
if str(_DUML_DIR) not in sys.path:
    sys.path.insert(0, str(_DUML_DIR))

from duml.frame import (  # noqa: E402
    BODY_OVERHEAD,
    CMD_TYPE_ACK,
    CMD_TYPE_NOACK,
    CMD_TYPE_PUSH,
    CMD_TYPE_REPLY,
    CMD_TYPE_REPLY_NOACK,
    HEADER_LEN,
    MAX_FRAME,
    PAYLOAD_OFFSET,
    SYNC,
    TRAILER_LEN,
    VERSION_V1,
    Frame,
    FrameError,
    NeedMoreData,
    crc16,
    crc8,
    decode,
    decode_stream,
    encode,
)

__all__ = [
    "BODY_OVERHEAD",
    "CMD_TYPE_ACK",
    "CMD_TYPE_NOACK",
    "CMD_TYPE_PUSH",
    "CMD_TYPE_REPLY",
    "CMD_TYPE_REPLY_NOACK",
    "HEADER_LEN",
    "MAX_FRAME",
    "PAYLOAD_OFFSET",
    "SYNC",
    "TRAILER_LEN",
    "VERSION_V1",
    "Frame",
    "FrameError",
    "NeedMoreData",
    "crc16",
    "crc8",
    "decode",
    "decode_stream",
    "encode",
]
