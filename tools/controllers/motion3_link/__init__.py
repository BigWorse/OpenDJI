"""Offline Motion 3 (RC221) link log/frame validator and state machine.

Pure-stdlib, host-side, read-only. No device access, no RF, no writes.
Every decoded field carries an evidence label (OBSERVED / INFERRED / UNKNOWN)
taken from the cited repository documents; nothing here invents an undocumented
binary layout. See README.md in this directory and
findings/protocol/motion3-link-fsm.md for the evidence sources.
"""

__version__ = "0.1.0"
