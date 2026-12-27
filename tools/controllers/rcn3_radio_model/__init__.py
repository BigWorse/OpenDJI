"""Offline gap model for RC-N3 as FPV RC3 / Motion 3 over radio.

This package contains only static data, pure-Python protocol helpers, and
unittests. It performs no hardware, USB, serial, ADB, RF, or network access.
"""

from .model import (  # noqa: F401
    AUTH_MODEL,
    DUSS_IDENTITY_TABLE,
    FCC_MOTION3,
    FREQUENCY_MODES,
    MISSING_EVIDENCE,
    PAIR_OPCODES,
    PUBLIC_PRODUCT_CODES,
    TRACK_BOUNDARIES,
    RadioEvidenceState,
    evaluate_gap,
    track_boundary,
)
