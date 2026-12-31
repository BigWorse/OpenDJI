"""Offline gap model for RC-N3 as FPV RC3 / Motion 3 over radio.

This package contains only static data, pure-Python protocol helpers, offline
log fixtures/parsers, and unittests. It performs no hardware, USB, serial,
ADB, RF, or network access. Frame builders produce synthetic offline bytes for
analysis only; hardware use requires explicit owner/safety/regulatory gates.
"""

from .model import (  # noqa: F401
    AUTH_MODEL,
    CURRENT_EVIDENCE_STATE,
    DUSS_IDENTITY_TABLE,
    EVIDENCE_LABELS,
    FCC_MOTION3,
    FREQUENCY_MODES,
    MISSING_EVIDENCE,
    PAIR_OPCODES,
    PAIR_WL_HEADER_VARIANT_PAYLOAD_PLUS_4,
    PAIR_WL_HEADER_VARIANT_SOURCE_0X44,
    PUBLIC_NEGATIVE_SEARCHES,
    PUBLIC_PRODUCT_CODES,
    SAFETY_GATES,
    STICK_LAYOUT_EVIDENCE,
    TRACK_BOUNDARIES,
    AgentPeerRecord,
    AgentPeerType,
    RadioEvidenceState,
    RcProductType,
    analyze_probe_log,
    build_pairing_wl_frame,
    build_pairing_wl_frame_candidates,
    evaluate_gap,
    track_boundary,
    track_explicit_non_coverage,
    track_radio_condition_coverage,
)
