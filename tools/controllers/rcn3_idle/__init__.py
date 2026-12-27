"""Offline/read-only RC-N3 (RC151B) inactivity-beep measurement helpers.

Everything in this package is safe to import and run offline: offline file
readers accept bounded regular files only, and no serial port is opened unless
the CLI is explicitly invoked with --passive-serial, --yes-passive-readonly and
--passive-log. Even then it only reads (O_RDONLY/os.read, no DUML TX/write).
"""

from .core import (  # noqa: F401
    FORBIDDEN_OWNER_GATED_WRITES,
    OBSERVED_LIVE_READ_ONLY_EXTRA,
    SAFE_READ_ONLY_TIER_A,
    DUMLLogRecorder,
    FamilyTimingModel,
    UnsafePathError,
    analyze_replay_bytes,
    analyze_replay_file,
    analyze_replay_text,
    build_tier_a_query,
    classify_route,
    classify_tx_frame,
    default_policy_report,
    is_canonical_06_1e_push,
    is_idle_push,
)

__all__ = [
    "FORBIDDEN_OWNER_GATED_WRITES",
    "OBSERVED_LIVE_READ_ONLY_EXTRA",
    "SAFE_READ_ONLY_TIER_A",
    "DUMLLogRecorder",
    "FamilyTimingModel",
    "UnsafePathError",
    "analyze_replay_bytes",
    "analyze_replay_file",
    "analyze_replay_text",
    "build_tier_a_query",
    "classify_route",
    "classify_tx_frame",
    "default_policy_report",
    "is_canonical_06_1e_push",
    "is_idle_push",
]
