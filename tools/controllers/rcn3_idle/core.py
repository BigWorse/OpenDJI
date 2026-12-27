"""Offline DUML/log replay and RC-N3 idle-beep timing analyzer.

Design rules for this module:

* Pure stdlib + the repository's ``tools/duml/duml/frame.py`` codec.
* No serial/USB/pyusb import, no automatic device access, no transmit path.
* Offline file readers accept ONLY regular files (no char/block devices, FIFOs,
  directories or symlinks to such targets) and bounded sizes.
* All timing numbers derived from the RC-N1/RC-N2 family analogy (5 min alert,
  6 min auto-off) are labelled HYPOTHESIS for RC-N3. The RC-N3 manual does not
  state exact minutes. Probabilities/windows use an arbitrary illustrative
  sigma (30 s by default), not a calibrated measurement.
* Host-side TX audit validates route + cmd_type + src/dst + payload. Any route
  in :data:`FORBIDDEN_OWNER_GATED_WRITES`, owner-gated candidate, unknown route,
  or unapproved TX shape triggers a stop condition. The analysis never sends
  anything itself.

Log formats accepted by :func:`analyze_replay_text`:

1. The structured probe logs under ``logs/``::

       [mono=12.345 wall=2026-12-27T12:00:12.345000+00:00] RX 06->0a seq=0x0001 t=0x20 0x06/0x1e [6B] 280a00006401
       PUSH 06->0a seq=0x0001 t=0x20 0x06/0x1e [6B] 280a00006401
       TX 550d04332a0e00504000017db5 (2a->0e ...)
       === 06/01 dst=0xe src=0x2a 550d04332a0e0052400601dbd8 (2a->0e ...)

   Lines may optionally start with a timestamp such as ``[12.345]``,
   ``[mono=12.345 wall=...]``, ``@12.345``, ``t=12.345``, a bare ``12.345``,
   or an ISO timestamp.

2. Bare raw DUML hex bytes (whitespace allowed), for example
   ``550d04332a0e...``.

3. Raw binary DUML streams via :func:`analyze_replay_bytes`.

4. Explicit observation event lines (optionally timestamped)::

       EVENT beep
       EVENT auto-off
       EVENT power-on
       EVENT user-input
       EVENT usb-drop
       EVENT unexpected-beep
       EVENT malformed

   Unknown/malformed bytes and unexpected device events feed the offline
   stop-condition list.
"""

from __future__ import annotations

import datetime as _dt
import json
import math
import os
import pathlib
import re
import stat
import sys
import time as _time
from dataclasses import dataclass, field
from typing import Any

_HERE = pathlib.Path(__file__).resolve()
for _cand in (_HERE.parents[2] / "duml", _HERE.parents[1] / "duml"):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from duml.frame import (  # noqa: E402
    HEADER_LEN,
    Frame,
    FrameError,
    NeedMoreData,
    crc8,
    decode,
    encode,
)

# ---------------------------------------------------------------------------
# Safe offline file helpers (regular files only)
# ---------------------------------------------------------------------------

MAX_REPLAY_BYTES = 16 * 1024 * 1024
MAX_CONFIG_BYTES = 64 * 1024


class UnsafePathError(ValueError):
    """Path is not a safe, bounded regular file for offline reading."""


def _check_regular_file(path: str | pathlib.Path, max_bytes: int, label: str) -> pathlib.Path:
    p = pathlib.Path(path)
    try:
        st = os.stat(p)
    except OSError as exc:
        raise UnsafePathError(f"{label}: cannot stat {p}: {exc}") from exc
    if not stat.S_ISREG(st.st_mode):
        raise UnsafePathError(
            f"{label}: refusing non-regular file (mode={oct(st.st_mode)}): {p}"
        )
    if st.st_size > max_bytes:
        raise UnsafePathError(
            f"{label}: file too large ({st.st_size} > {max_bytes} bytes): {p}"
        )
    return p


def read_regular_file_bytes(path: str | pathlib.Path, *, max_bytes: int = MAX_REPLAY_BYTES,
                            label: str = "replay") -> bytes:
    p = _check_regular_file(path, max_bytes, label)
    with open(p, "rb") as fh:
        data = fh.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise UnsafePathError(f"{label}: file grew beyond {max_bytes} bytes: {p}")
    return data


def read_regular_file_text(path: str | pathlib.Path, *, max_bytes: int = MAX_CONFIG_BYTES,
                           label: str = "config") -> str:
    data = read_regular_file_bytes(path, max_bytes=max_bytes, label=label)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UnsafePathError(f"{label}: not valid UTF-8 text: {exc}") from exc


# ---------------------------------------------------------------------------
# Policy tables (STATIC / LIVE-verified read-only surface)
# ---------------------------------------------------------------------------

#: Read-only Tier A questions allowed by the idle-beep track. These are the
#: queries/observations already proven on our RC-N3 (see
#: findings/protocol/controller-gfsk-public-refs.md section 6).
SAFE_READ_ONLY_TIER_A: dict[tuple[int, int], str] = {
    (0x00, 0x01): "get-version (read-only; expected 30 B from 0x0e/0x06)",
    (0x09, 0x2C): "TM identity field query (read-only; expected 28 B/12 B from 0x0e)",
    (0x06, 0x01): "stick/status query (read-only; expected 25 B from 0x0e on this firmware)",
    (0x06, 0x27): "detection/buttons query (read-only; expected 45 B from 0x06/0x0e)",
    (0x06, 0x1E): "status query; passive 06/1e status push observed (HYPOTHESIS as idle proxy)",
}

TIER_A_ALLOWED_PAYLOADS: dict[tuple[int, int], frozenset[bytes]] = {
    (0x00, 0x01): frozenset({b""}),
    (0x09, 0x2C): frozenset(
        {bytes.fromhex("544d190500000000"), bytes.fromhex("544d190600000000")}
    ),
    (0x06, 0x01): frozenset({b""}),
    (0x06, 0x27): frozenset({b""}),
    (0x06, 0x1E): frozenset({b""}),
}

TIER_A_ALLOWED_DST: dict[tuple[int, int], frozenset[int]] = {
    (0x00, 0x01): frozenset({0x06, 0x0E}),
    (0x09, 0x2C): frozenset({0x0E}),
    (0x06, 0x01): frozenset({0x06, 0x0E}),
    (0x06, 0x27): frozenset({0x06, 0x0E}),
    (0x06, 0x1E): frozenset({0x06, 0x0E}),
}

#: Older live-log read-only queries that were exercised in the same proven
#: session but are NOT part of the minimal Tier A set. Replay accepts them as
#: observed legacy read-only for audit purposes only if their frame shape
#: matches the live transcript exactly.
OBSERVED_LIVE_READ_ONLY_EXTRA: dict[tuple[int, int], str] = {
    (0x00, 0x00): "handshake 00/00 (live read-only in historical 01-probe log)",
    (0x09, 0x45): "channel/NF query 09/45 (live read-only in historical 01-probe log)",
    (0x09, 0xA4): "link flag query 09/a4 (live read-only in historical 01-probe log)",
    (0x09, 0x55): "cp state query 09/55 payload 0002 (live read-only in historical 01-probe log)",
}

OBSERVED_EXTRA_ALLOWED_PAYLOADS: dict[tuple[int, int], frozenset[bytes]] = {
    (0x00, 0x00): frozenset({b""}),
    (0x09, 0x45): frozenset({b""}),
    (0x09, 0xA4): frozenset({b""}),
    (0x09, 0x55): frozenset({bytes.fromhex("0002")}),
}

OBSERVED_EXTRA_ALLOWED_DST: dict[tuple[int, int], frozenset[int]] = {
    (0x00, 0x00): frozenset({0x0E}),
    (0x09, 0x45): frozenset({0x0E}),
    (0x09, 0xA4): frozenset({0x0E}),
    (0x09, 0x55): frozenset({0x0E}),
}

ALLOWED_TX_CMD_TYPES = frozenset({0x40})
ALLOWED_TX_SENDERS = frozenset({0x2A, 0x0A})

#: Routes that must NOT be transmitted in this track. They are either writes,
#: unknown-payload "push/play/sleep" commands, loader/reboot/pairing commands,
#: or owner-gated experiments that are unverified on RC-N3. Any TX frame on
#: these routes is a stop condition.
FORBIDDEN_OWNER_GATED_WRITES: dict[tuple[int, int], str] = {
    (0x00, 0x0B): "uav_general_set_reboot_device / o-gs 'Reboot Chip' - FORBIDDEN; historical 01-probe TX was mislabeled date/time",
    (0x06, 0xF7): "RC Push Buzzer To MCU - o-gs name only, no payload/schema; owner-gated/unverified",
    (0x00, 0x5A): "Play Sound - o-gs name only, no payload/schema; owner-gated/unverified",
    (0x00, 0x45): "Sleep Control - o-gs name only, no payload/schema; owner-gated/unverified",
    (0x06, 0x48): "uav_rc_param - generic RC param, unknown schema/write; owner-gated/unverified",
    (0x06, 0x24): "simulator/fast input mode write (T4) - owner-gated/unverified on this firmware",
    (0x00, 0x8D): "sleep negotiate - owner-gated/unverified; do not send",
    (0x06, 0x03): "uav_rc_calibrate_channels - calibration/control write; forbidden",
    (0x06, 0x77): "keepalive (FreeFCC-USB) - not Tier A; owner-gated/unverified",
    (0x00, 0x07): "loader/OTA/reboot range 00/07..00/0c - forbidden",
    (0x00, 0x08): "loader/OTA/reboot range 00/07..00/0c - forbidden",
    (0x00, 0x09): "loader/OTA/reboot range 00/07..00/0c - forbidden",
    (0x00, 0x0A): "loader/OTA/reboot range 00/07..00/0c - forbidden",
    (0x00, 0x0C): "loader/OTA/reboot range 00/07..00/0c - forbidden",
    (0x00, 0x0F): "Upgrade Self Request - loader/upgrade; forbidden",
    (0x00, 0x44): "uav_general_set_temperature_test_set - test/write; forbidden",
    (0x00, 0x72): "uav_general_set_upgrade_notification - upgrade; forbidden",
    (0x00, 0x96): "uav_general_get_enter_force_upgrade - force upgrade; forbidden",
    (0x00, 0xA5): "uav_general_get_switch_upgrade_bin - upgrade; forbidden",
    (0x00, 0xDE): "uav_general_DEVICE_RESET - reset; forbidden",
    (0x00, 0xF4): "uav_general_start_test - test/write; forbidden",
    (0x06, 0x06): "uav_rc_set_machine_mode - write; forbidden",
    (0x06, 0x19): "uav_rc_set_controller_mode - write; forbidden",
    (0x06, 0x2D): "uav_rc_set_customized_btn_function - write; forbidden",
    (0x06, 0x2F): "uav_rc_pair_frequency - pairing; owner-gated/forbidden",
    (0x06, 0x3A): "uav_rc_set_usb_mode_2014rc - USB composition/mode write; forbidden",
    (0x06, 0x3D): "uav_rc_mutil_device_pair_t20 - pairing; owner-gated/forbidden",
    (0x06, 0x46): "uav_rc_mutil_device_select_target_aircraft - pairing/target write; forbidden",
    (0x06, 0x54): "uav_rc_set_unit_language - write; forbidden",
    (0x06, 0x59): "uav_rc_set_set_pts_channel - write; forbidden",
    (0x06, 0x72): "uav_rc_set_stick_value_lock - write; forbidden",
    (0x06, 0x8D): "uav_rc_set_self_def_key_list - write; forbidden",
    (0x06, 0xF1): "uav_rc_set_app_to_pc_control - write; forbidden",
}

#: Owner-gated read-only GET candidates mentioned in the track report. These
#: are NOT Tier A and are never sent by this tool. Any TX on them in a replay
#: is treated as unapproved/stop.
OWNER_GATED_READ_ONLY_CANDIDATES: dict[tuple[int, int], str] = {
    (0x06, 0x79): "uav_rc_get_get_rc_firmware_info - owner-gated T5.2 candidate",
    (0x06, 0xE5): "uav_rc_get_custom_setting_support_info - owner-gated T5.2 candidate",
    (0x00, 0xB2): "uav_general_get_low_power_action - owner-gated T5.2 candidate",
    (0x00, 0x4F): "uav_general_get_get_version_config - owner-gated T5.2 candidate",
    (0x06, 0x38): "RC calibration value get (other models, only after T2) - owner-gated T3 candidate",
}

#: Stop-condition event markers. Expected idle observations (beep, auto-off)
#: are recorded but not treated as errors unless marked "unexpected-*".
STOP_EVENT_NAMES = {
    "usb-drop",
    "disconnect",
    "reboot",
    "unexpected-beep",
    "beep-unexpected",
    "fault",
    "malformed",
    "overheat",
    "thermal",
    "device-error",
    "error",
}
OBSERVED_IDLE_EVENT_NAMES = {"beep", "beep-start", "beep-stop", "alarm", "auto-off", "power-off"}
ANCHOR_EVENT_NAMES = {"power-on", "user-input", "last-input", "input"}

PUSH_TYPES = {0x00, 0x20}  # frame.py says 0x00; our RC-N3 live 06/1e push logs t=0x20
IDLE_PUSH_SET = 0x06
IDLE_PUSH_ID = 0x1E
IDLE_PUSH_SENDER = 0x06
IDLE_PUSH_PAYLOAD = bytes.fromhex("280a00006401")
POLL_RELATED_WINDOW_S = 3.0

DEFAULT_ALERT_SECONDS = 300.0
DEFAULT_AUTO_OFF_SECONDS = 360.0
DEFAULT_SIGMA_SECONDS = 30.0


def route_key(cmd_set: int, cmd_id: int) -> str:
    return f"{cmd_set:02x}/{cmd_id:02x}"


def classify_route(cmd_set: int, cmd_id: int) -> str:
    """Return one of: tier_a_read_only, observed_live_read_only,
    forbidden_owner_gated, owner_gated_get_candidate, unknown."""
    key = (cmd_set & 0xFF, cmd_id & 0xFF)
    if key in SAFE_READ_ONLY_TIER_A:
        return "tier_a_read_only"
    if key in OBSERVED_LIVE_READ_ONLY_EXTRA:
        return "observed_live_read_only"
    if key in FORBIDDEN_OWNER_GATED_WRITES:
        return "forbidden_owner_gated"
    if key in OWNER_GATED_READ_ONLY_CANDIDATES:
        return "owner_gated_get_candidate"
    return "unknown"


def classify_tx_frame(frame: Frame) -> tuple[str, str]:
    """Validate a host TX frame by route AND type/src/dst/payload.

    Returns (classification, detail). Classification is one of
    tier_a_read_only, observed_live_read_only, forbidden_owner_gated,
    owner_gated_get_candidate, unapproved_tx, unknown.
    """
    key = (frame.cmd_set & 0xFF, frame.cmd_id & 0xFF)
    cls = classify_route(*key)
    if cls in ("tier_a_read_only", "observed_live_read_only"):
        reasons: list[str] = []
        ctype = frame.cmd_type & 0xFF
        sender = frame.sender & 0xFF
        receiver = frame.receiver & 0xFF
        if ctype not in ALLOWED_TX_CMD_TYPES:
            reasons.append(f"type={ctype:#04x}")
        if sender not in ALLOWED_TX_SENDERS:
            reasons.append(f"src={sender:#04x}")
        allowed_dst = (
            TIER_A_ALLOWED_DST[key]
            if cls == "tier_a_read_only"
            else OBSERVED_EXTRA_ALLOWED_DST[key]
        )
        if receiver not in allowed_dst:
            reasons.append(f"dst={receiver:#04x}")
        allowed_payloads = (
            TIER_A_ALLOWED_PAYLOADS[key]
            if cls == "tier_a_read_only"
            else OBSERVED_EXTRA_ALLOWED_PAYLOADS[key]
        )
        if bytes(frame.payload) not in allowed_payloads:
            reasons.append(f"payload={frame.payload.hex() or 'empty'}")
        if reasons:
            return "unapproved_tx", "; ".join(reasons)
        return cls, ""
    if cls == "forbidden_owner_gated":
        return cls, FORBIDDEN_OWNER_GATED_WRITES[key]
    if cls == "owner_gated_get_candidate":
        return cls, OWNER_GATED_READ_ONLY_CANDIDATES[key]
    return "unknown", "route not in any allowlist"


def default_policy_report() -> dict[str, Any]:
    return {
        "allowed_read_only_tier_a": {
            route_key(cs, ci): desc for (cs, ci), desc in SAFE_READ_ONLY_TIER_A.items()
        },
        "observed_live_read_only_extra": {
            route_key(cs, ci): desc for (cs, ci), desc in OBSERVED_LIVE_READ_ONLY_EXTRA.items()
        },
        "forbidden_owner_gated_writes": {
            route_key(cs, ci): desc for (cs, ci), desc in FORBIDDEN_OWNER_GATED_WRITES.items()
        },
        "owner_gated_read_only_candidates": {
            route_key(cs, ci): desc for (cs, ci), desc in OWNER_GATED_READ_ONLY_CANDIDATES.items()
        },
        "notes": [
            "Offline replay/family-json readers accept ONLY regular files (stat.S_ISREG) with bounded size; char/block devices, FIFOs and directories are rejected before open.",
            "This tool never opens a serial device unless --passive-serial, --yes-passive-readonly and --passive-log are given; passive live mode is read-only data-plane (O_RDONLY + os.read, no DUML TX/write code path). Host tty termios changes may cause USB control transfers; termios is saved and restored.",
            "00/0b is uav_general_set_reboot_device / 'Reboot Chip' and is FORBIDDEN (historical 01-probe log mislabeled it date/time; do not repeat).",
            "Forbidden routes are listed only to block/audit them; never send them blindly.",
            "5 min alert / 6 min auto-off is RC-N1/RC-N2 family analogy = HYPOTHESIS for RC-N3; sigma=30s and probabilities/windows are illustrative/uncalibrated, not measured.",
            "06/1e canonical 6-byte push is HYPOTHESIS as an idle/auto-off proxy; a 06/1e query can produce the same frame, so poll-related pushes are tagged/excluded from passive timing.",
        ],
    }


def build_tier_a_query(cmd_set: int, cmd_id: int, *, dst: int = 0x06, seq: int = 0x5300,
                       src: int = 0x2A, payload: bytes = b"") -> bytes:
    """Offline-only helper that renders a validated Tier A request. Does not send it."""
    key = (cmd_set, cmd_id)
    if key not in SAFE_READ_ONLY_TIER_A:
        raise ValueError(f"{cmd_set:02x}/{cmd_id:02x} is not in SAFE_READ_ONLY_TIER_A")
    frame = Frame(src, dst, seq, 0x40, cmd_set, cmd_id, payload)
    cls, reason = classify_tx_frame(frame)
    if cls != "tier_a_read_only":
        raise ValueError(
            f"refusing non-approved Tier A query shape for {cmd_set:02x}/{cmd_id:02x}: {reason}"
        )
    return encode(frame)


def is_canonical_06_1e_push(frame: Frame) -> bool:
    """True for the canonical 6 B 06/1e status push seen live (t=0x20).

    NOTE: this is only an observed status push; HYPOTHESIS whether it is an
    idle/auto-off proxy. A 06/1e query can yield the same frame.
    """
    return (
        (frame.cmd_set & 0xFF) == IDLE_PUSH_SET
        and (frame.cmd_id & 0xFF) == IDLE_PUSH_ID
        and (frame.sender & 0xFF) == IDLE_PUSH_SENDER
        and (frame.cmd_type & 0xFF) in PUSH_TYPES
        and bytes(frame.payload) == IDLE_PUSH_PAYLOAD
    )


# Backwards-compatible alias used by older imports/tests.
is_idle_push = is_canonical_06_1e_push


# ---------------------------------------------------------------------------
# Timing model (family analogy, explicitly HYPOTHESIS for RC-N3)
# ---------------------------------------------------------------------------

@dataclass
class FamilyTimingModel:
    name: str = "rc-n1/n2-family-analogy"
    alert_seconds: float = DEFAULT_ALERT_SECONDS
    auto_off_seconds: float = DEFAULT_AUTO_OFF_SECONDS
    alert_sigma_seconds: float = DEFAULT_SIGMA_SECONDS
    auto_off_sigma_seconds: float = DEFAULT_SIGMA_SECONDS
    confidence: str = "HYPOTHESIS"
    source: str = (
        "PUBLIC RC-N1/RC-N2 manuals state 5 min alert / 6 min auto-off; "
        "RC-N3 manual v1.2 omits exact minutes -> family analogy only. "
        "Default sigma=30s is an arbitrary illustrative spread, not measured."
    )
    sigma_note: str = (
        "Illustrative/uncalibrated prior: normal distribution with 30s sigma is "
        "NOT derived from RC-N1/RC-N2/RCC-N3 measurements; probabilities/windows "
        "are not calibrated probabilities."
    )

    def validate(self) -> None:
        if self.alert_seconds <= 0:
            raise ValueError("alert_seconds must be > 0")
        if self.auto_off_seconds <= 0:
            raise ValueError("auto_off_seconds must be > 0")
        if self.auto_off_seconds < self.alert_seconds:
            raise ValueError("auto_off_seconds must be >= alert_seconds")
        if self.alert_sigma_seconds <= 0 or self.auto_off_sigma_seconds <= 0:
            raise ValueError("sigma values must be > 0")

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "alert_seconds": self.alert_seconds,
            "auto_off_seconds": self.auto_off_seconds,
            "alert_sigma_seconds": self.alert_sigma_seconds,
            "auto_off_sigma_seconds": self.auto_off_sigma_seconds,
            "confidence": self.confidence,
            "source": self.source,
            "sigma_note": self.sigma_note,
        }

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> "FamilyTimingModel":
        model = cls(
            name=str(data.get("name", cls.name)),
            alert_seconds=float(data.get("alert_seconds", DEFAULT_ALERT_SECONDS)),
            auto_off_seconds=float(data.get("auto_off_seconds", DEFAULT_AUTO_OFF_SECONDS)),
            alert_sigma_seconds=float(data.get("alert_sigma_seconds", DEFAULT_SIGMA_SECONDS)),
            auto_off_sigma_seconds=float(data.get("auto_off_sigma_seconds", DEFAULT_SIGMA_SECONDS)),
            confidence=str(data.get("confidence", "HYPOTHESIS")),
            source=str(data.get("source", cls.source)),
            sigma_note=str(data.get("sigma_note", cls.sigma_note)),
        )
        model.validate()
        return model


def normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def probability_by(elapsed_s: float, mean_s: float, sigma_s: float) -> float:
    if sigma_s <= 0:
        return 1.0 if elapsed_s >= mean_s else 0.0
    return normal_cdf((elapsed_s - mean_s) / sigma_s)


def _median(values: list[float]) -> float:
    if not values:
        raise ValueError("median of empty list")
    s = sorted(values)
    n = len(s)
    mid = n // 2
    if n % 2:
        return s[mid]
    return 0.5 * (s[mid - 1] + s[mid])


# ---------------------------------------------------------------------------
# Parsing records
# ---------------------------------------------------------------------------

@dataclass
class ParsedRecord:
    kind: str  # "frame" or "event"
    timestamp: float | None
    timestamp_synthetic: bool = False
    direction: str = "RX"  # RX / TX for frames; "EVENT" for events
    frame: Frame | None = None
    event_name: str = ""
    event_detail: str = ""
    source_line: int = 0
    raw_hex: str = ""
    wall_timestamp: str | None = None


STRUCT_RE = re.compile(
    r"\b(?P<dir>RX|TX|PUSH)\s+"
    r"(?P<sender>[0-9a-fA-F]{2})->(?P<receiver>[0-9a-fA-F]{2})\s+"
    r"seq=(?P<seq>0x[0-9a-fA-F]+)\s+"
    r"t=(?P<ctype>0x[0-9a-fA-F]+)\s+"
    r"(?P<cset>0x[0-9a-fA-F]+)/(?P<cid>0x[0-9a-fA-F]+)\s+"
    r"\[(?P<n>\d+)B\]\s*"
    r"(?P<payload>[0-9a-fA-F]*)"
)

TX_RAW_RE = re.compile(r"\bTX\s+((?:[0-9a-fA-F]{2})+)\b")
ANY_LONG_HEX_RE = re.compile(r"\b((?:[0-9a-fA-F]{2}){6,})\b")
EVENT_RE = re.compile(
    r"^\s*(?:\[[^\]]*\]\s*|@[0-9.]+\s+|t=[0-9.]+\s+|[0-9.]+\s+)?"
    r"(?:EVENT|NOTE|OBS)\s+(?P<name>[A-Za-z][A-Za-z0-9_-]*)(?:\s+(?P<detail>.*))?\s*$"
)

MONO_TS_RE = re.compile(
    r"^\s*\[\s*mono=(?P<t>[0-9]+(?:\.[0-9]+)?)(?:\s+wall=(?P<wall>[^\]]+))?\s*\]",
    re.IGNORECASE,
)
BRACKET_TS_RE = re.compile(r"^\s*\[\s*(?P<t>[0-9]+(?:\.[0-9]+)?)\s*s?\s*\]")
AT_TS_RE = re.compile(r"^\s*@\s*(?P<t>[0-9]+(?:\.[0-9]+)?)")
T_TS_RE = re.compile(r"^\s*t\s*=\s*(?P<t>[0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
ISO_TS_RE = re.compile(
    r"^\s*(?P<iso>[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?)"
)
BARE_TS_RE = re.compile(r"^\s*(?P<t>[0-9]+(?:\.[0-9]+)?)\s+(?=\S)")


def _parse_timestamp(line: str) -> tuple[float | None, str | None]:
    """Return (numeric_timestamp_seconds, wall_string) or (None, None)."""
    m = MONO_TS_RE.match(line)
    if m:
        return float(m.group("t")), (m.group("wall").strip() if m.group("wall") else None)
    for rx in (BRACKET_TS_RE, AT_TS_RE, T_TS_RE, ISO_TS_RE, BARE_TS_RE):
        m = rx.match(line)
        if not m:
            continue
        if rx is ISO_TS_RE:
            iso = m.group("iso").replace(" ", "T")
            try:
                dt = _dt.datetime.fromisoformat(iso)
            except ValueError:
                return None, None
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=_dt.timezone.utc)
            return dt.timestamp(), iso
        return float(m.group("t")), None
    return None, None


def _decode_raw_frame_hex(hexstr: str) -> tuple[Frame | None, int]:
    try:
        data = bytes.fromhex(hexstr)
        frame, used = decode(data)
        if used != len(data):
            return None, used
        return frame, used
    except (ValueError, FrameError, NeedMoreData):
        return None, 0


def parse_log_text(
    text: str,
    *,
    synthetic_step: float = 1.0,
) -> tuple[list[ParsedRecord], dict[str, Any]]:
    """Parse a timestamped/untimestamped probe log or structured hex log."""
    records: list[ParsedRecord] = []
    parse_info: dict[str, Any] = {
        "malformed_frames": 0,
        "malformed_details": [],
        "explicit_timestamps": 0,
        "synthetic_timestamps": 0,
        "parsed_lines_with_frames": 0,
        "mixed_timestamps": False,
        "timestamps_are_synthetic": True,
        "timestamps_complete_explicit": False,
    }
    synthetic_index = 0

    def add_record(rec: ParsedRecord) -> None:
        nonlocal synthetic_index
        if rec.timestamp_synthetic:
            rec.timestamp = synthetic_index * synthetic_step
            synthetic_index += 1
        records.append(rec)

    lines = text.splitlines()
    for lineno, line in enumerate(lines, start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        raw_ts, wall = _parse_timestamp(line)

        event_m = EVENT_RE.match(line)
        if event_m:
            add_record(
                ParsedRecord(
                    kind="event",
                    timestamp=raw_ts,
                    timestamp_synthetic=raw_ts is None,
                    direction="EVENT",
                    event_name=event_m.group("name"),
                    event_detail=(event_m.group("detail") or "").strip(),
                    source_line=lineno,
                    wall_timestamp=wall,
                )
            )
            continue

        struct_m = STRUCT_RE.search(line)
        if struct_m:
            payload_hex = struct_m.group("payload")
            try:
                payload = bytes.fromhex(payload_hex) if payload_hex else b""
            except ValueError:
                parse_info["malformed_frames"] += 1
                parse_info["malformed_details"].append(
                    {"line": lineno, "reason": "invalid payload hex", "hex": payload_hex[:120]}
                )
                continue
            n = int(struct_m.group("n"))
            if len(payload) != n:
                parse_info["malformed_frames"] += 1
                parse_info["malformed_details"].append(
                    {
                        "line": lineno,
                        "reason": f"declared payload length {n}B but parsed {len(payload)}B",
                        "hex": payload_hex[:120],
                    }
                )
                continue
            frame = Frame(
                int(struct_m.group("sender"), 16),
                int(struct_m.group("receiver"), 16),
                int(struct_m.group("seq"), 16),
                int(struct_m.group("ctype"), 16),
                int(struct_m.group("cset"), 16),
                int(struct_m.group("cid"), 16),
                payload,
            )
            direction = "TX" if struct_m.group("dir") == "TX" else "RX"
            add_record(
                ParsedRecord(
                    kind="frame",
                    timestamp=raw_ts,
                    timestamp_synthetic=raw_ts is None,
                    direction=direction,
                    frame=frame,
                    source_line=lineno,
                    raw_hex=payload.hex(),
                    wall_timestamp=wall,
                )
            )
            parse_info["parsed_lines_with_frames"] += 1
            continue

        tx_m = TX_RAW_RE.search(line)
        candidate_hex: str | None = None
        if tx_m:
            candidate_hex = tx_m.group(1)
            direction = "TX"
        else:
            if line.lstrip().startswith("==="):
                hex_m = ANY_LONG_HEX_RE.search(line)
                if hex_m:
                    candidate_hex = hex_m.group(1)
                    direction = "TX"
            elif re.search(r"\b(?:RX|PUSH)\b", line):
                hex_m = ANY_LONG_HEX_RE.search(line)
                if hex_m:
                    candidate_hex = hex_m.group(1)
                    direction = "RX"
            else:
                hex_m = ANY_LONG_HEX_RE.search(line)
                if hex_m and hex_m.group(1).lower().startswith("55"):
                    candidate_hex = hex_m.group(1)
                    direction = "RX"

        if candidate_hex:
            frame, _used = _decode_raw_frame_hex(candidate_hex)
            if frame is None:
                parse_info["malformed_frames"] += 1
                parse_info["malformed_details"].append(
                    {"line": lineno, "hex": candidate_hex[:120], "reason": "raw frame decode failed"}
                )
                continue
            add_record(
                ParsedRecord(
                    kind="frame",
                    timestamp=raw_ts,
                    timestamp_synthetic=raw_ts is None,
                    direction=direction,
                    frame=frame,
                    source_line=lineno,
                    raw_hex=candidate_hex.lower(),
                    wall_timestamp=wall,
                )
            )
            parse_info["parsed_lines_with_frames"] += 1

    explicit = sum(1 for r in records if not r.timestamp_synthetic)
    synthetic = sum(1 for r in records if r.timestamp_synthetic)
    mixed = explicit > 0 and synthetic > 0
    parse_info["explicit_timestamps"] = explicit
    parse_info["synthetic_timestamps"] = synthetic
    parse_info["mixed_timestamps"] = mixed
    parse_info["timestamps_complete_explicit"] = bool(records) and synthetic == 0 and explicit == len(records)
    parse_info["timestamps_are_synthetic"] = not parse_info["timestamps_complete_explicit"]
    parse_info["total_lines"] = len(lines)
    return records, parse_info


def _scan_ahead_valid_frame(
    data: bytes, start: int,
) -> tuple[int, Frame, int] | None:
    """Find a complete CRC-valid DUML frame at or after ``start``."""
    pos = start
    n = len(data)
    while True:
        pos = data.find(b"\x55", pos)
        if pos < 0:
            return None
        if n - pos < HEADER_LEN:
            return None
        if crc8(data[pos:pos + 3]) != data[pos + 3]:
            pos += 1
            continue
        try:
            frame, used = decode(data[pos:])
        except (NeedMoreData, FrameError):
            pos += 1
            continue
        return pos, frame, used


def parse_raw_duml_bytes(
    data: bytes,
    *,
    direction: str = "RX",
    synthetic_step: float = 1.0,
) -> tuple[list[ParsedRecord], dict[str, Any]]:
    """Parse a raw DUML byte stream, resynchronising on 0x55 sync bytes."""
    records: list[ParsedRecord] = []
    malformed_details: list[dict[str, Any]] = []
    malformed = 0
    resync_skips = 0
    offset = 0
    frame_index = 0
    n = len(data)
    while offset < n:
        idx = data.find(b"\x55", offset)
        if idx < 0:
            malformed += 1
            malformed_details.append(
                {"offset": offset, "hex": data[offset:offset + 32].hex(), "reason": "trailing garbage/no sync"}
            )
            break
        if idx > offset:
            malformed += 1
            malformed_details.append(
                {"offset": offset, "hex": data[offset:idx].hex(), "reason": "garbage before sync"}
            )
        if n - idx >= HEADER_LEN and crc8(data[idx:idx + 3]) != data[idx + 3]:
            malformed += 1
            malformed_details.append(
                {"offset": idx, "hex": data[idx:idx + 32].hex(), "reason": "header crc8 mismatch"}
            )
            offset = idx + 1
            continue
        try:
            frame, used = decode(data[idx:])
        except NeedMoreData:
            resync = _scan_ahead_valid_frame(data, idx + 1)
            if resync is not None:
                pos, _frame, _used = resync
                resync_skips += 1
                malformed_details.append(
                    {
                        "offset": idx,
                        "hex": data[idx:min(idx + 32, pos)].hex(),
                        "reason": "resync past false sync",
                        "fatal": False,
                    }
                )
                offset = pos
                continue
            malformed += 1
            malformed_details.append(
                {"offset": idx, "hex": data[idx:idx + 32].hex(), "reason": "incomplete frame"}
            )
            break
        except FrameError as exc:
            malformed += 1
            malformed_details.append(
                {"offset": idx, "hex": data[idx:idx + 32].hex(), "reason": f"frame error: {exc}"}
            )
            offset = idx + 1
            continue
        records.append(
            ParsedRecord(
                kind="frame",
                timestamp=frame_index * synthetic_step,
                timestamp_synthetic=True,
                direction=direction,
                frame=frame,
                raw_hex=data[idx:idx + used].hex(),
            )
        )
        frame_index += 1
        offset = idx + used

    info = {
        "malformed_frames": malformed,
        "resync_skips": resync_skips,
        "malformed_details": malformed_details,
        "explicit_timestamps": 0,
        "synthetic_timestamps": frame_index,
        "timestamps_are_synthetic": True,
        "timestamps_complete_explicit": False,
        "mixed_timestamps": False,
        "parsed_lines_with_frames": frame_index,
        "total_bytes": len(data),
    }
    return records, info


def _looks_like_hex_only(text: str) -> bool:
    stripped = re.sub(r"\s+", "", text)
    if len(stripped) < 24 or len(stripped) % 2:
        return False
    return bool(re.fullmatch(r"[0-9a-fA-F]+", stripped))


def parse_replay_bytes(
    data: bytes,
    *,
    synthetic_step: float = 1.0,
) -> tuple[list[ParsedRecord], dict[str, Any]]:
    """Auto-detect raw DUML bytes vs UTF-8 text/hex log."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return parse_raw_duml_bytes(data, direction="RX", synthetic_step=synthetic_step)
    nontext = sum(1 for b in data if b < 9 or (13 < b < 32))
    if nontext:
        return parse_raw_duml_bytes(data, direction="RX", synthetic_step=synthetic_step)
    if _looks_like_hex_only(text):
        try:
            raw = bytes.fromhex(re.sub(r"\s+", "", text))
        except ValueError:
            pass
        else:
            return parse_raw_duml_bytes(raw, direction="RX", synthetic_step=synthetic_step)
    return parse_log_text(text, synthetic_step=synthetic_step)


# ---------------------------------------------------------------------------
# Incremental decoder + timestamped passive log recorder (stdlib only)
# ---------------------------------------------------------------------------

def format_wall_iso(ts: float) -> str:
    return _dt.datetime.fromtimestamp(ts, tz=_dt.timezone.utc).isoformat(timespec="microseconds")


class IncrementalDUMLDecoder:
    """Stateful byte-stream decoder returning (frames, malformed_count).

    A false 0x55 with valid CRC8 and a long claimed length is resynchronised
    past if a complete CRC-valid frame already exists later in the buffer;
    that non-fatal skip is counted in ``resync_skips`` rather than as a fatal
    malformed frame.
    """

    def __init__(self) -> None:
        self.buf = bytearray()
        self.resync_skips = 0

    def feed(self, chunk: bytes) -> tuple[list[Frame], int]:
        self.buf.extend(chunk)
        frames: list[Frame] = []
        malformed = 0
        while self.buf:
            idx = self.buf.find(b"\x55")
            if idx < 0:
                malformed += 1
                self.buf.clear()
                break
            if idx > 0:
                malformed += 1
                del self.buf[:idx]
            if len(self.buf) >= HEADER_LEN and crc8(bytes(self.buf[:3])) != self.buf[3]:
                malformed += 1
                del self.buf[0]
                continue
            try:
                frame, used = decode(bytes(self.buf))
            except NeedMoreData:
                resync = _scan_ahead_valid_frame(bytes(self.buf), 1)
                if resync is not None:
                    pos, _frame, _used = resync
                    self.resync_skips += 1
                    del self.buf[:pos]
                    continue
                break
            except FrameError:
                malformed += 1
                del self.buf[0]
                continue
            frames.append(frame)
            del self.buf[:used]
        return frames, malformed


class DUMLLogRecorder:
    """Write a timestamped passive RX log that the replay parser consumes.

    Log lines carry both monotonic elapsed seconds and wall-clock UTC time::

        [mono=0.000000 wall=2026-12-27T12:00:00.000000+00:00] RX 06->0a ...

    No hardware access happens here; the caller supplies bytes and clocks.
    """

    def __init__(
        self,
        out_path: str | pathlib.Path,
        *,
        start_wall: float | None = None,
        start_mono: float | None = None,
        event_path: str | pathlib.Path | None = None,
    ) -> None:
        self.out_path = pathlib.Path(out_path)
        if self.out_path.exists():
            raise UnsafePathError(f"refusing to overwrite existing log file: {self.out_path}")
        if not self.out_path.parent.exists():
            raise UnsafePathError(f"log parent directory does not exist: {self.out_path.parent}")
        self.start_wall = start_wall if start_wall is not None else _time.time()
        self.start_mono = start_mono if start_mono is not None else _time.monotonic()
        self.event_path = pathlib.Path(event_path) if event_path else None
        self.event_offset = 0
        self.decoder = IncrementalDUMLDecoder()
        self._fh = open(self.out_path, "x", encoding="utf-8")
        self._fh.write(
            f"# rc-n3 idle passive log wall_start={format_wall_iso(self.start_wall)} "
            f"mono_start={self.start_mono:.6f}\n"
        )
        self._fh.flush()

    def _line(self, mono_elapsed: float, wall: float, text: str) -> None:
        wall_iso = format_wall_iso(wall)
        self._fh.write(f"[mono={mono_elapsed:.6f} wall={wall_iso}] {text}\n")
        self._fh.flush()

    def record_event(self, name: str, detail: str, mono_elapsed: float, wall: float) -> None:
        clean_name = re.sub(r"[^A-Za-z0-9_-]", "-", name.strip())
        clean_detail = detail.replace("\n", " ").strip()
        line = f"EVENT {clean_name}"
        if clean_detail:
            line += f" {clean_detail}"
        self._line(mono_elapsed, wall, line)

    def record_bytes(self, chunk: bytes, mono_elapsed: float, wall: float) -> list[Frame]:
        frames, malformed = self.decoder.feed(chunk)
        if malformed:
            self.record_event("malformed", f"count={malformed}", mono_elapsed, wall)
        for frame in frames:
            self._line(mono_elapsed, wall, f"RX {frame}")
        return frames

    def poll_event_file(self, mono_elapsed: float, wall: float) -> int:
        """Append newly appended lines from event_path as timestamped events."""
        if self.event_path is None or not self.event_path.exists():
            return 0
        st = os.stat(self.event_path)
        if not stat.S_ISREG(st.st_mode):
            raise UnsafePathError(
                f"event file must be a regular file (mode={oct(st.st_mode)}): {self.event_path}"
            )
        count = 0
        with open(self.event_path, "r", encoding="utf-8") as fh:
            fh.seek(self.event_offset)
            new_text = fh.read()
            self.event_offset = fh.tell()
        for raw_line in new_text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if not re.match(r"^(EVENT|NOTE|OBS)\b", line, re.IGNORECASE):
                line = f"EVENT {line}"
            self._line(mono_elapsed, wall, line)
            count += 1
        return count

    def close(self) -> None:
        try:
            self._fh.flush()
        finally:
            self._fh.close()

    def __enter__(self) -> "DUMLLogRecorder":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------

@dataclass
class AnalysisResult:
    source: str
    dry_run: bool
    policy: dict[str, Any]
    model: FamilyTimingModel
    frames_total: int = 0
    tx_total: int = 0
    rx_total: int = 0
    tx_route_counts: dict[str, int] = field(default_factory=dict)
    rx_route_counts: dict[str, int] = field(default_factory=dict)
    status_push_count: int = 0
    status_push_passive_count: int = 0
    status_push_poll_related_count: int = 0
    status_push_timestamps: list[float] = field(default_factory=list)
    status_push_passive_timestamps: list[float] = field(default_factory=list)
    status_push_poll_related_timestamps: list[float] = field(default_factory=list)
    status_push_intervals_s: list[float] = field(default_factory=list)
    other_06_1e_frames: list[dict[str, Any]] = field(default_factory=list)
    noncanonical_1e_payloads: list[dict[str, Any]] = field(default_factory=list)
    unknown_frames: list[dict[str, Any]] = field(default_factory=list)
    malformed_frames: int = 0
    malformed_details: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    forbidden_tx: list[dict[str, Any]] = field(default_factory=list)
    unclassified_tx: list[dict[str, Any]] = field(default_factory=list)
    owner_gated_tx: list[dict[str, Any]] = field(default_factory=list)
    unapproved_tx: list[dict[str, Any]] = field(default_factory=list)
    approved_read_only_tx_count: int = 0
    tx_audit_safe: bool = True
    writes_detected: bool = False
    stop_triggered: bool = False
    stop_reasons: list[str] = field(default_factory=list)
    timestamps_synthetic: bool = False
    timestamps_valid: bool = True
    mixed_timestamps: bool = False
    non_monotonic_timestamps: bool = False
    parse_info: dict[str, Any] = field(default_factory=dict)
    timing_estimate: dict[str, Any] | None = None
    elapsed_offset_s: float = 0.0
    max_malformed: int = 0

    @property
    def ok(self) -> bool:
        return not self.stop_triggered

    def to_dict(self) -> dict[str, Any]:
        intervals = self.status_push_intervals_s
        ts = self.status_push_timestamps
        return {
            "ok": self.ok,
            "source": self.source,
            "mode": "replay",
            "dry_run": self.dry_run,
            "policy": self.policy,
            "timing_model": self.model.to_dict(),
            "frames": {
                "total": self.frames_total,
                "tx": self.tx_total,
                "rx": self.rx_total,
                "tx_route_counts": self.tx_route_counts,
                "rx_route_counts": self.rx_route_counts,
            },
            "status_pushes_06_1e": {
                "note": (
                    "Observed canonical 6-byte 06/1e status push (280a00006401); "
                    "HYPOTHESIS as idle/auto-off proxy. A 06/1e query can produce the "
                    "same frame; poll-related pushes are tagged and excluded from passive timing."
                ),
                "count": self.status_push_count,
                "passive_count": self.status_push_passive_count,
                "poll_related_count": self.status_push_poll_related_count,
                "canonical_payload": IDLE_PUSH_PAYLOAD.hex(),
                "timestamps_s": ts,
                "passive_timestamps_s": self.status_push_passive_timestamps,
                "poll_related_timestamps_s": self.status_push_poll_related_timestamps,
                "timestamps_synthetic": self.timestamps_synthetic,
                "intervals_s": intervals,
                "min_interval_s": min(intervals) if intervals else None,
                "mean_interval_s": (sum(intervals) / len(intervals)) if intervals else None,
                "median_interval_s": _median(intervals) if intervals else None,
                "max_interval_s": max(intervals) if intervals else None,
                "noncanonical_1e_payloads": self.noncanonical_1e_payloads,
                "other_06_1e_frames": self.other_06_1e_frames,
            },
            "timing_estimate": self.timing_estimate,
            "tx_audit": {
                "safe": self.tx_audit_safe,
                "writes_detected": self.writes_detected,
                "non_readonly_tx_detected": self.writes_detected,
                "approved_read_only_tx_count": self.approved_read_only_tx_count,
                "forbidden_tx": self.forbidden_tx,
                "owner_gated_tx": self.owner_gated_tx,
                "unapproved_tx": self.unapproved_tx,
                "unclassified_tx": self.unclassified_tx,
                "tx_route_counts": self.tx_route_counts,
            },
            "unknown_frames": self.unknown_frames,
            "malformed_frames": self.malformed_frames,
            "malformed_details": self.malformed_details,
            "events": self.events,
            "stop": {
                "triggered": self.stop_triggered,
                "reasons": self.stop_reasons,
            },
            "timestamps": {
                "synthetic": self.timestamps_synthetic,
                "valid": self.timestamps_valid,
                "mixed": self.mixed_timestamps,
                "non_monotonic": self.non_monotonic_timestamps,
                "complete_explicit": bool(self.parse_info.get("timestamps_complete_explicit", False)),
            },
            "parse_info": self.parse_info,
            "elapsed_offset_s": self.elapsed_offset_s,
        }


def _analyze_records(
    records: list[ParsedRecord],
    parse_info: dict[str, Any],
    *,
    source: str,
    model: FamilyTimingModel,
    dry_run: bool,
    elapsed_offset_s: float = 0.0,
    max_malformed: int = 0,
) -> AnalysisResult:
    model.validate()
    result = AnalysisResult(
        source=source,
        dry_run=dry_run,
        policy=default_policy_report(),
        model=model,
        elapsed_offset_s=elapsed_offset_s,
        max_malformed=max_malformed,
    )
    result.parse_info = parse_info
    result.malformed_frames = int(parse_info.get("malformed_frames", 0))
    result.malformed_details = list(parse_info.get("malformed_details", []))
    result.mixed_timestamps = bool(parse_info.get("mixed_timestamps", False))
    if result.mixed_timestamps:
        result.stop_reasons.append("mixed_timestamps")

    # Normalise explicit timestamps to the first observed record. For
    # all-synthetic logs this is zero-based already.
    origin = min(
        (rec.timestamp for rec in records if rec.timestamp is not None),
        default=0.0,
    )

    def rel(ts: float | None) -> float | None:
        return None if ts is None else ts - origin

    # Check monotonicity of parsed record timestamps in log order.
    previous_ts: float | None = None
    for rec in records:
        if rec.timestamp is None:
            continue
        rts = rel(rec.timestamp)
        if rts is None:
            continue
        if previous_ts is not None and rts + 1e-9 < previous_ts:
            result.non_monotonic_timestamps = True
        previous_ts = rts
    if result.non_monotonic_timestamps:
        result.stop_reasons.append("non_monotonic_timestamps")

    result.timestamps_valid = not (result.mixed_timestamps or result.non_monotonic_timestamps)
    result.timestamps_synthetic = bool(parse_info.get("timestamps_are_synthetic", True)) or not result.timestamps_valid

    # First pass: frames, events, route stats, TX audit, status pushes.
    status_times_all: list[float] = []
    status_times_passive: list[float] = []
    status_times_poll: list[float] = []
    last_1e_tx_time: float | None = None
    anchor_time: float | None = None
    anchor_source: str | None = None
    last_observed_time: float | None = None

    for rec in records:
        rel_ts = rel(rec.timestamp)
        if rel_ts is not None:
            if last_observed_time is None or rel_ts > last_observed_time:
                last_observed_time = rel_ts
        if rec.kind == "event":
            ev = {
                "timestamp": rel_ts,
                "timestamp_synthetic": rec.timestamp_synthetic,
                "wall_timestamp": rec.wall_timestamp,
                "name": rec.event_name,
                "detail": rec.event_detail,
                "line": rec.source_line,
            }
            result.events.append(ev)
            low = rec.event_name.lower()
            if low in STOP_EVENT_NAMES:
                result.stop_reasons.append(f"event:{rec.event_name}")
            if low in ANCHOR_EVENT_NAMES and rel_ts is not None:
                anchor_time = rel_ts
                anchor_source = f"event:{rec.event_name}"
            continue
        if rec.kind != "frame" or rec.frame is None:
            continue
        frame = rec.frame
        route = route_key(frame.cmd_set, frame.cmd_id)
        result.frames_total += 1

        if rec.direction == "TX":
            result.tx_total += 1
            result.tx_route_counts[route] = result.tx_route_counts.get(route, 0) + 1
            if route == "06/1e" and rel_ts is not None:
                last_1e_tx_time = rel_ts
            cls, reason = classify_tx_frame(frame)
            item = {
                "timestamp": rel_ts,
                "line": rec.source_line,
                "route": route,
                "type": f"{frame.cmd_type:#04x}",
                "sender": f"{frame.sender:#04x}",
                "receiver": f"{frame.receiver:#04x}",
                "payload_hex": frame.payload.hex(),
                "classification": cls,
                "reason": reason,
            }
            if cls == "forbidden_owner_gated":
                result.forbidden_tx.append(item)
                result.stop_reasons.append(f"forbidden_write_tx:{route}")
            elif cls == "owner_gated_get_candidate":
                result.owner_gated_tx.append(item)
                result.stop_reasons.append(f"owner_gated_tx:{route}")
            elif cls == "unapproved_tx":
                result.unapproved_tx.append(item)
                result.stop_reasons.append(f"unapproved_tx:{route}:{reason}")
            elif cls == "unknown":
                result.unclassified_tx.append(item)
                result.stop_reasons.append(f"unclassified_tx:{route}")
            else:
                result.approved_read_only_tx_count += 1
            continue

        # RX / PUSH
        result.rx_total += 1
        result.rx_route_counts[route] = result.rx_route_counts.get(route, 0) + 1
        if (frame.cmd_set, frame.cmd_id) == (IDLE_PUSH_SET, IDLE_PUSH_ID):
            ctype = frame.cmd_type & 0xFF
            if is_canonical_06_1e_push(frame):
                poll_related = (
                    last_1e_tx_time is not None
                    and rel_ts is not None
                    and (rel_ts - last_1e_tx_time) <= POLL_RELATED_WINDOW_S
                    and (rel_ts - last_1e_tx_time) >= -POLL_RELATED_WINDOW_S
                )
                t_rel = float(rel_ts if rel_ts is not None else 0.0)
                status_times_all.append(t_rel)
                if poll_related:
                    status_times_poll.append(t_rel)
                else:
                    status_times_passive.append(t_rel)
            elif ctype in PUSH_TYPES and bytes(frame.payload) != IDLE_PUSH_PAYLOAD:
                result.noncanonical_1e_payloads.append(
                    {
                        "timestamp": rel_ts,
                        "line": rec.source_line,
                        "payload_hex": frame.payload.hex(),
                        "type": f"{ctype:#04x}",
                        "note": "06/1e payload differs from live canonical 280a00006401",
                    }
                )
            else:
                result.other_06_1e_frames.append(
                    {
                        "timestamp": rel_ts,
                        "line": rec.source_line,
                        "type": f"{ctype:#04x}",
                        "sender": f"{frame.sender:#04x}",
                        "receiver": f"{frame.receiver:#04x}",
                        "payload_hex": frame.payload.hex(),
                        "note": "non-push/reply/noncanonical 06/1e frame",
                    }
                )
            continue

        cls = classify_route(frame.cmd_set, frame.cmd_id)
        if cls == "unknown":
            result.unknown_frames.append(
                {
                    "timestamp": rel_ts,
                    "line": rec.source_line,
                    "route": route,
                    "type": f"{frame.cmd_type:#04x}",
                    "sender": f"{frame.sender:#04x}",
                    "receiver": f"{frame.receiver:#04x}",
                    "payload_hex": frame.payload.hex(),
                }
            )

    result.status_push_count = len(status_times_all)
    result.status_push_passive_count = len(status_times_passive)
    result.status_push_poll_related_count = len(status_times_poll)
    result.status_push_timestamps = status_times_all
    result.status_push_passive_timestamps = status_times_passive
    result.status_push_poll_related_timestamps = status_times_poll

    if result.timestamps_valid:
        result.status_push_intervals_s = [
            round(status_times_passive[i] - status_times_passive[i - 1], 6)
            for i in range(1, len(status_times_passive))
        ]

    # Malformed-stop condition.
    if result.malformed_frames > max_malformed:
        result.stop_reasons.append(f"malformed_frames:{result.malformed_frames}")

    # TX audit summary: any TX that is not approved read-only is non-readonly.
    result.writes_detected = bool(
        result.forbidden_tx
        or result.owner_gated_tx
        or result.unapproved_tx
        or result.unclassified_tx
    )
    result.tx_audit_safe = not result.writes_detected

    # Timing estimate (HYPOTHESIS for RC-N3; illustrative prior only).
    timing_times = status_times_passive
    if timing_times:
        last_push = timing_times[-1]
        last_observed = last_observed_time if last_observed_time is not None else last_push
        tail_silence = max(0.0, last_observed - last_push)
        if anchor_source is None or anchor_time is None:
            anchor_source = "first observed frame/event"
            anchor_time = 0.0
        elapsed_last_push = max(0.0, last_push - anchor_time + elapsed_offset_s)
        last_observed_elapsed = max(0.0, last_observed - anchor_time + elapsed_offset_s)
        reliable = bool(
            result.timestamps_valid
            and not result.timestamps_synthetic
            and bool(parse_info.get("timestamps_complete_explicit", False))
        )
        if reliable:
            p_alert = probability_by(elapsed_last_push, model.alert_seconds, model.alert_sigma_seconds)
            p_auto = probability_by(elapsed_last_push, model.auto_off_seconds, model.auto_off_sigma_seconds)
            alert_window = [
                max(0.0, model.alert_seconds - model.alert_sigma_seconds),
                model.alert_seconds + model.alert_sigma_seconds,
            ]
            auto_window = [
                max(0.0, model.auto_off_seconds - model.auto_off_sigma_seconds),
                model.auto_off_seconds + model.auto_off_sigma_seconds,
            ]
            remaining_alert = model.alert_seconds - elapsed_last_push
            remaining_auto = model.auto_off_seconds - elapsed_last_push
        else:
            p_alert = None
            p_auto = None
            alert_window = None
            auto_window = None
            remaining_alert = None
            remaining_auto = None
        result.timing_estimate = {
            "confidence": model.confidence,
            "hypothesis_warning": (
                "5 min alert / 6 min auto-off is RC-N1/RC-N2 family analogy; "
                "NOT verified for RC-N3 (manual omits exact minutes)."
            ),
            "probability_note": (
                "Probabilities/windows (if shown) are illustrative from an "
                "uncalibrated normal prior with arbitrary sigma=30s; NOT measured."
            ),
            "reliable_for_wall_clock": reliable,
            "timestamps_valid": result.timestamps_valid,
            "timestamps_synthetic": result.timestamps_synthetic,
            "anchor": (
                "last EVENT power-on/user-input/last-input if present, else first "
                "observed frame/event; plus --elapsed-offset seconds. This is NOT "
                "necessarily idle time since real power-on/last physical input."
            ),
            "anchor_source": anchor_source,
            "anchor_time_s": anchor_time,
            "elapsed_offset_s": elapsed_offset_s,
            "elapsed_at_last_push_s": elapsed_last_push if result.timestamps_valid else None,
            "tail_silence_s": tail_silence if result.timestamps_valid else None,
            "last_observed_elapsed_s": last_observed_elapsed if result.timestamps_valid else None,
            "suggested_alert_since_anchor_s": model.alert_seconds,
            "suggested_auto_off_since_anchor_s": model.auto_off_seconds,
            "alert_window_s": alert_window,
            "auto_off_window_s": auto_window,
            "remaining_to_alert_from_last_push_s": remaining_alert,
            "remaining_to_auto_off_from_last_push_s": remaining_auto,
            "alert_probability_by_last_push": p_alert,
            "auto_off_probability_by_last_push": p_auto,
            "already_past_alert": (
                elapsed_last_push >= model.alert_seconds if reliable else None
            ),
            "already_past_auto_off": (
                elapsed_last_push >= model.auto_off_seconds if reliable else None
            ),
            "tail_silence_ge_auto_off_estimate": (
                tail_silence >= model.auto_off_seconds if result.timestamps_valid else None
            ),
            "last_observed_elapsed_ge_auto_off_estimate": (
                last_observed_elapsed >= model.auto_off_seconds if result.timestamps_valid else None
            ),
        }

    if result.stop_reasons:
        result.stop_triggered = True
    return result


def analyze_replay_text(
    text: str,
    *,
    source: str = "<text>",
    model: FamilyTimingModel | None = None,
    dry_run: bool = False,
    synthetic_step: float = 1.0,
    elapsed_offset_s: float = 0.0,
    max_malformed: int = 0,
) -> AnalysisResult:
    records, info = parse_log_text(text, synthetic_step=synthetic_step)
    return _analyze_records(
        records,
        info,
        source=source,
        model=model or FamilyTimingModel(),
        dry_run=dry_run,
        elapsed_offset_s=elapsed_offset_s,
        max_malformed=max_malformed,
    )


def analyze_replay_bytes(
    data: bytes,
    *,
    source: str = "<bytes>",
    model: FamilyTimingModel | None = None,
    dry_run: bool = False,
    synthetic_step: float = 1.0,
    elapsed_offset_s: float = 0.0,
    max_malformed: int = 0,
    direction: str = "RX",
) -> AnalysisResult:
    records, info = parse_replay_bytes(data, synthetic_step=synthetic_step)
    if direction != "RX":
        for rec in records:
            if rec.kind == "frame":
                rec.direction = direction
    return _analyze_records(
        records,
        info,
        source=source,
        model=model or FamilyTimingModel(),
        dry_run=dry_run,
        elapsed_offset_s=elapsed_offset_s,
        max_malformed=max_malformed,
    )


def analyze_replay_file(
    path: str | pathlib.Path,
    **kwargs: Any,
) -> AnalysisResult:
    data = read_regular_file_bytes(path, label="replay")
    return analyze_replay_bytes(data, source=str(path), **kwargs)


def load_model_from_json(path: str | pathlib.Path | None) -> FamilyTimingModel:
    if path is None:
        return FamilyTimingModel()
    text = read_regular_file_text(path, max_bytes=MAX_CONFIG_BYTES, label="family-json")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("family timing JSON must be an object")
    return FamilyTimingModel.from_mapping(data)
