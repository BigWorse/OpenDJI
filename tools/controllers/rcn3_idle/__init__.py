"""Offline/read-only RC-N3 (RC151B) inactivity-beep measurement helpers.

Everything in this package is safe to import and run offline: no serial port is
opened and no hardware I/O is performed unless the CLI is explicitly invoked
with the guarded ``--passive-serial`` + ``--yes-passive-readonly`` flags, and
even then it only calls ``os.read``.
"""

from .core import (  # noqa: F401
    FORBIDDEN_OWNER_GATED_WRITES,
    OBSERVED_LIVE_READ_ONLY_EXTRA,
    SAFE_READ_ONLY_TIER_A,
    FamilyTimingModel,
    analyze_replay_bytes,
    analyze_replay_file,
    analyze_replay_text,
    build_tier_a_query,
    classify_route,
    default_policy_report,
    is_idle_push,
)

__all__ = [
    "FORBIDDEN_OWNER_GATED_WRITES",
    "OBSERVED_LIVE_READ_ONLY_EXTRA",
    "SAFE_READ_ONLY_TIER_A",
    "FamilyTimingModel",
    "analyze_replay_bytes",
    "analyze_replay_file",
    "analyze_replay_text",
    "build_tier_a_query",
    "classify_route",
    "default_policy_report",
    "is_idle_push",
]
