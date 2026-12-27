"""Offline DUML/log replay and RC-N3 idle-beep timing analyzer.

Design rules for this module:

* Pure stdlib + the repository's ``tools/duml/duml/frame.py`` codec.
* No serial/USB/pyusb import, no automatic device access, no transmit path.
* All timing numbers derived from the RC-N1/RC-N2 family analogy (5 min alert,
  6 min auto-off) are labelled HYPOTHESIS for RC-N3. The RC-N3 manual does not
  state exact minutes.
* Host-side TX audit classifies every request found in a log. Any route in
  :data:`FORBIDDEN_OWNER_GATED_WRITES` (or an unclassified TX route) triggers
  a stop condition; the analysis never sends anything itself.

Log formats accepted by :func:`analyze_replay_text`:

1. The structured probe logs under ``logs/``::

       PUSH 06->0a seq=0x0001 t=0x20 0x06/0x1e [6B] 280a00006401
       RX 0e->2a seq=0x5000 t=0x80 0x00/0x01 [30B] 0000...
       TX 550d04332a0e00504000017db5 (2a->0e ...)
       === 06/01 dst=0xe src=0x2a 550d04332a0e0052400601dbd8 (2a->0e ...)

   Lines may optionally start with a timestamp such as ``[12.345]``,
   ``@12.345``, ``t=12.345``, a bare ``12.345``, or an ISO timestamp.

2. Bare raw DUML hex bytes (whitespace allowed), for example
   ``550d04332a0e...``.

3. Raw binary DUML streams via :func:`analyze_replay_bytes`.

4. Explicit observation event lines (optionally timestamped)::

       EVENT beep
       EVENT auto-off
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
import pathlib
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Iterable

_HERE = pathlib.Path(__file__).resolve()
for _cand in (_HERE.parents[2] / "duml", _HERE.parents[1] / "duml"):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from duml.frame import Frame, FrameError, NeedMoreData, decode, decode_stream, encode  # noqa: E402

# ---------------------------------------------------------------------------
# Policy tables (STATIC / LIVE-verified read-only surface)
# ---------------------------------------------------------------------------

#: Read-only Tier A questions allowed by the idle-beep track. These are the
#: queries/observations already proven on our RC-N3 (see
#: findings/protocol/controller-gfsk-public-refs.md section 6).
SAFE_READ_ONLY_TIER_A: dict[tuple[int, int], str] = {
    (0x00, 0x01): "get-version (read-only; expected 30 B from 0x0e/0x06)",
    (0x09, 0x2c): "TM identity field query (read-only; expected 28 B/12 B from 0x0e)",
    (0x06, 0x01): "stick/status query (read-only; expected 25 B from 0x0e on this firmware)",
    (0x06, 0x27): "detection/buttons query (read-only; expected 45 B from 0x06/0x0e)",
    (0x06, 0x1e): "status query / passive 06/1e push (expected 6 B 280a00006401)",
}

#: Older live-log read-only queries that were exercised in the same proven
#: session but are NOT part of the minimal Tier A set. Replay accepts them as
#: observed read-only for audit purposes, while new live tests should stick to
#: SAFE_READ_ONLY_TIER_A.
OBSERVED_LIVE_READ_ONLY_EXTRA: dict[tuple[int, int], str] = {
    (0x00, 0x00): "handshake 00/00 (live read-only in logs/01-probe.txt)",
    (0x00, 0x0B): "date/time 00/0b (live read-only in logs/01-probe.txt)",
    (0x09, 0x45): "channel/NF query 09/45 (live read-only in logs/01-probe.txt)",
    (0x09, 0xA4): "link flag query 09/a4 (live read-only in logs/01-probe.txt)",
    (0x09, 0x55): "cp state query 09/55 payload 0002 (live read-only in logs/01-probe.txt)",
}

#: Routes that must NOT be transmitted in this track. They are either writes,
#: unknown-payload "push/play/sleep" commands, or owner-gated experiments that
#: are unverified on RC-N3. Any TX frame on these routes is a stop condition.
FORBIDDEN_OWNER_GATED_WRITES: dict[tuple[int, int], str] = {
    (0x06, 0xF7): "RC Push Buzzer To MCU - o-gs name only, no payload/schema; owner-gated/unverified",
    (0x00, 0x5A): "Play Sound - o-gs name only, no payload/schema; owner-gated/unverified",
    (0x00, 0x45): "Sleep Control - o-gs name only, no payload/schema; owner-gated/unverified",
    (0x06, 0x48): "uav_rc_param - generic RC param, unknown schema/write; owner-gated/unverified",
    (0x06, 0x24): "simulator/fast input mode write (T4) - owner-gated/unverified on this firmware",
    (0x00, 0x8D): "sleep negotiate - owner-gated/unverified; do not send",
    (0x06, 0x03): "RC calibration/control - write; forbidden in idle-beep track",
    (0x06, 0x77): "keepalive (FreeFCC-USB) - not Tier A; owner-gated/unverified",
    (0x00, 0x07): "loader/OTA/reboot range 00/07..00/0c - forbidden",
    (0x00, 0x08): "loader/OTA/reboot range 00/07..00/0c - forbidden",
    (0x00, 0x09): "loader/OTA/reboot range 00/07..00/0c - forbidden",
    (0x00, 0x0A): "loader/OTA/reboot range 00/07..00/0c - forbidden",
    (0x00, 0x0C): "loader/OTA/reboot range 00/07..00/0c - forbidden",
}

# Note: 00/0b is in the 00/07..00/0c loader-range warning in the roadmap, but
# our live log shows 00/0b to 0x0e as a date/time read query in the already
# proven read-only session. It is therefore accepted as observed legacy
# read-only for replay audit, is NOT in Tier A, and should not be used for new
# sends without a fresh owner review. Other 00/07..00/0c routes stay forbidden.

#: Owner-gated read-only GET candidates mentioned in the track report. These
#: are NOT Tier A and are never sent by this tool.
OWNER_GATED_READ_ONLY_CANDIDATES: dict[tuple[int, int], str] = {
    (0x06, 0x79): "uav_rc_get_get_rc_firmware_info - owner-gated T5.2 candidate",
    (0x06, 0xE5): "uav_rc_get_custom_setting_support_info - owner-gated T5.2 candidate",
    (0x00, 0xB2): "uav_general_get_low_power_action - owner-gated T5.2 candidate",
    (0x00, 0x4F): "uav_general_get_get_version_config - owner-gated T5.2 candidate",
    (0x06, 0x38): "RC calibration value get (other models) - owner-gated T3 candidate",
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

PUSH_TYPES = {0x00, 0x20}  # frame.py says 0x00; our RC-N3 live 06/1e push logs t=0x20
IDLE_PUSH_SET = 0x06
IDLE_PUSH_ID = 0x1E
IDLE_PUSH_SENDER = 0x06
IDLE_PUSH_PAYLOAD = bytes.fromhex("280a00006401")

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
            "This tool never opens a serial device unless --passive-serial and --yes-passive-readonly are both given.",
            "Passive live mode is RX-only (os.open O_RDONLY + os.read); there is no TX/write code path.",
            "Forbidden routes are listed only to block/audit them; never send them blindly.",
            "5 min alert / 6 min auto-off is RC-N1/RC-N2 family analogy = HYPOTHESIS for RC-N3.",
        ],
    }


def build_tier_a_query(cmd_set: int, cmd_id: int, *, dst: int = 0x06, seq: int = 0x5300,
                       src: int = 0x2A, payload: bytes = b"") -> bytes:
    """Offline-only helper that renders a Tier A request. Does not send it."""
    if (cmd_set, cmd_id) not in SAFE_READ_ONLY_TIER_A:
        raise ValueError(f"{cmd_set:02x}/{cmd_id:02x} is not in SAFE_READ_ONLY_TIER_A")
    if payload:
        # 09/2c is the only Tier A item that uses a field-selector query; it
        # is rendered explicitly by the caller with an allowed selector.
        if (cmd_set, cmd_id) != (0x09, 0x2C):
            raise ValueError("Tier A query payload must be empty except 09/2c field selector")
    frame = Frame(src, dst, seq, 0x40, cmd_set, cmd_id, payload)
    return encode(frame)


def is_idle_push(frame: Frame) -> bool:
    """True for the canonical passive 06/1e push seen live (t=0x20, 6 B)."""
    return (
        (frame.cmd_set & 0xFF) == IDLE_PUSH_SET
        and (frame.cmd_id & 0xFF) == IDLE_PUSH_ID
        and (frame.sender & 0xFF) == IDLE_PUSH_SENDER
        and (frame.cmd_type & 0xFF) in PUSH_TYPES
        and bytes(frame.payload) == IDLE_PUSH_PAYLOAD
    )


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
        "RC-N3 manual v1.2 omits exact minutes -> family analogy only."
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

BRACKET_TS_RE = re.compile(r"^\s*\[\s*(?P<t>[0-9]+(?:\.[0-9]+)?)\s*s?\s*\]")
AT_TS_RE = re.compile(r"^\s*@\s*(?P<t>[0-9]+(?:\.[0-9]+)?)")
T_TS_RE = re.compile(r"^\s*t\s*=\s*(?P<t>[0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
BARE_TS_RE = re.compile(r"^\s*(?P<t>[0-9]+(?:\.[0-9]+)?)\s+(?=\S)")
ISO_TS_RE = re.compile(
    r"^\s*(?P<iso>[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?)"
)


def _parse_timestamp(line: str, iso_origin: float | None) -> tuple[float | None, float | None]:
    """Return (numeric_timestamp_seconds, new_iso_origin). None if absent."""
    for rx in (BRACKET_TS_RE, AT_TS_RE, T_TS_RE, ISO_TS_RE, BARE_TS_RE):
        m = rx.match(line)
        if not m:
            continue
        if rx is ISO_TS_RE:
            iso = m.group("iso").replace(" ", "T")
            try:
                dt = _dt.datetime.fromisoformat(iso)
            except ValueError:
                return None, iso_origin
            ts = dt.timestamp()
            if iso_origin is None:
                iso_origin = ts
            return ts - iso_origin, iso_origin
        return float(m.group("t")), iso_origin
    return None, iso_origin


def _frame_from_struct_match(m: re.Match[str]) -> Frame:
    payload_hex = m.group("payload")
    payload = bytes.fromhex(payload_hex) if payload_hex else b""
    n = int(m.group("n"))
    if len(payload) != n:
        # Keep what was logged but callers may note the mismatch; normal logs
        # match exactly.
        pass
    return Frame(
        int(m.group("sender"), 16),
        int(m.group("receiver"), 16),
        int(m.group("seq"), 16),
        int(m.group("ctype"), 16),
        int(m.group("cset"), 16),
        int(m.group("cid"), 16),
        payload,
    )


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
    }
    iso_origin: float | None = None
    synthetic_index = 0
    any_explicit = False

    lines = text.splitlines()
    for lineno, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        raw_ts, iso_origin = _parse_timestamp(line, iso_origin)
        if raw_ts is not None:
            any_explicit = True

        event_m = EVENT_RE.match(line)
        if event_m:
            ts = raw_ts
            synthetic = ts is None
            if synthetic:
                ts = synthetic_index * synthetic_step
                parse_info["synthetic_timestamps"] += 1
            else:
                parse_info["explicit_timestamps"] += 1
            synthetic_index += 1
            records.append(
                ParsedRecord(
                    kind="event",
                    timestamp=ts,
                    timestamp_synthetic=synthetic,
                    direction="EVENT",
                    event_name=event_m.group("name"),
                    event_detail=(event_m.group("detail") or "").strip(),
                    source_line=lineno,
                )
            )
            continue

        struct_m = STRUCT_RE.search(line)
        if struct_m:
            frame = _frame_from_struct_match(struct_m)
            direction = "TX" if struct_m.group("dir") == "TX" else "RX"
            ts = raw_ts
            synthetic = ts is None
            if synthetic:
                ts = synthetic_index * synthetic_step
                parse_info["synthetic_timestamps"] += 1
            else:
                parse_info["explicit_timestamps"] += 1
            synthetic_index += 1
            records.append(
                ParsedRecord(
                    kind="frame",
                    timestamp=ts,
                    timestamp_synthetic=synthetic,
                    direction=direction,
                    frame=frame,
                    source_line=lineno,
                    raw_hex=frame.payload.hex(),
                )
            )
            parse_info["parsed_lines_with_frames"] += 1
            continue

        # Raw TX line like "=== label TX 550d... (2a->0e ...)".
        tx_m = TX_RAW_RE.search(line)
        candidate_hex: str | None = None
        if tx_m:
            candidate_hex = tx_m.group(1)
            direction = "TX"
        else:
            # Raw hex lines in logs/02-sticks.txt start with "===" and do not
            # spell out TX. Parenthesized metadata follows the hex token.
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
            ts = raw_ts
            synthetic = ts is None
            if synthetic:
                ts = synthetic_index * synthetic_step
                parse_info["synthetic_timestamps"] += 1
            else:
                parse_info["explicit_timestamps"] += 1
            synthetic_index += 1
            records.append(
                ParsedRecord(
                    kind="frame",
                    timestamp=ts,
                    timestamp_synthetic=synthetic,
                    direction=direction,
                    frame=frame,
                    source_line=lineno,
                    raw_hex=candidate_hex.lower(),
                )
            )
            parse_info["parsed_lines_with_frames"] += 1

    parse_info["timestamps_are_synthetic"] = not any_explicit
    parse_info["total_lines"] = len(lines)
    return records, parse_info


def parse_raw_duml_bytes(
    data: bytes,
    *,
    direction: str = "RX",
    synthetic_step: float = 1.0,
) -> tuple[list[ParsedRecord], dict[str, Any]]:
    """Parse a raw DUML byte stream, resynchronising on 0x55 sync bytes.

    Garbage or invalid frame bytes are counted as malformed. Valid frames get
    synthetic timestamps (frame index * synthetic_step) because raw bytes carry
    no timing metadata.
    """
    records: list[ParsedRecord] = []
    malformed_details: list[dict[str, Any]] = []
    malformed = 0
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
        try:
            frame, used = decode(data[idx:])
        except NeedMoreData:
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
        "malformed_details": malformed_details,
        "explicit_timestamps": 0,
        "synthetic_timestamps": frame_index,
        "timestamps_are_synthetic": True,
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
    # Heuristic: binary stream containing NUL/control bytes.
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
    route_counts: dict[str, int] = field(default_factory=dict)
    tx_route_counts: dict[str, int] = field(default_factory=dict)
    idle_push_count: int = 0
    idle_push_timestamps: list[float] = field(default_factory=list)
    idle_push_intervals_s: list[float] = field(default_factory=list)
    noncanonical_1e_payloads: list[dict[str, Any]] = field(default_factory=list)
    unknown_frames: list[dict[str, Any]] = field(default_factory=list)
    malformed_frames: int = 0
    malformed_details: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    forbidden_tx: list[dict[str, Any]] = field(default_factory=list)
    unclassified_tx: list[dict[str, Any]] = field(default_factory=list)
    owner_gated_tx: list[dict[str, Any]] = field(default_factory=list)
    tx_audit_safe: bool = True
    writes_detected: bool = False
    stop_triggered: bool = False
    stop_reasons: list[str] = field(default_factory=list)
    timestamps_synthetic: bool = False
    parse_info: dict[str, Any] = field(default_factory=dict)
    timing_estimate: dict[str, Any] | None = None
    elapsed_offset_s: float = 0.0
    max_malformed: int = 0

    @property
    def ok(self) -> bool:
        return not self.stop_triggered

    def to_dict(self) -> dict[str, Any]:
        intervals = self.idle_push_intervals_s
        ts = self.idle_push_timestamps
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
                "route_counts": self.route_counts,
                "tx_route_counts": self.tx_route_counts,
            },
            "idle_pushes": {
                "count": self.idle_push_count,
                "canonical_payload": IDLE_PUSH_PAYLOAD.hex(),
                "timestamps_s": ts,
                "timestamps_synthetic": self.timestamps_synthetic,
                "intervals_s": intervals,
                "min_interval_s": min(intervals) if intervals else None,
                "mean_interval_s": (sum(intervals) / len(intervals)) if intervals else None,
                "median_interval_s": _median(intervals) if intervals else None,
                "max_interval_s": max(intervals) if intervals else None,
                "noncanonical_1e_payloads": self.noncanonical_1e_payloads,
            },
            "timing_estimate": self.timing_estimate,
            "tx_audit": {
                "safe": self.tx_audit_safe,
                "writes_detected": self.writes_detected,
                "forbidden_tx": self.forbidden_tx,
                "unclassified_tx": self.unclassified_tx,
                "owner_gated_tx": self.owner_gated_tx,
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
    result.timestamps_synthetic = bool(parse_info.get("timestamps_are_synthetic", True))
    result.malformed_frames = int(parse_info.get("malformed_frames", 0))
    result.malformed_details = list(parse_info.get("malformed_details", []))

    # Normalise timestamps to the first observed record so the model anchor
    # ("first observed frame/event plus --elapsed-offset") is consistent even
    # when a log uses absolute timestamps.
    origin = min(
        (rec.timestamp for rec in records if rec.timestamp is not None),
        default=0.0,
    )

    def rel(ts: float | None) -> float | None:
        return None if ts is None else ts - origin

    # First pass: frames, events, route stats.
    idle_times: list[float] = []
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
                "name": rec.event_name,
                "detail": rec.event_detail,
                "line": rec.source_line,
            }
            result.events.append(ev)
            low = rec.event_name.lower()
            if low in STOP_EVENT_NAMES:
                result.stop_reasons.append(f"event:{rec.event_name}")
            continue
        if rec.kind != "frame" or rec.frame is None:
            continue
        frame = rec.frame
        route = route_key(frame.cmd_set, frame.cmd_id)
        result.frames_total += 1
        result.route_counts[route] = result.route_counts.get(route, 0) + 1

        if rec.direction == "TX":
            result.tx_total += 1
            result.tx_route_counts[route] = result.tx_route_counts.get(route, 0) + 1
            cls = classify_route(frame.cmd_set, frame.cmd_id)
            item = {
                "timestamp": rel_ts,
                "line": rec.source_line,
                "route": route,
                "type": f"{frame.cmd_type:#04x}",
                "sender": f"{frame.sender:#04x}",
                "receiver": f"{frame.receiver:#04x}",
                "payload_hex": frame.payload.hex(),
                "classification": cls,
            }
            if cls == "forbidden_owner_gated":
                result.forbidden_tx.append(item)
                result.stop_reasons.append(f"forbidden_write_tx:{route}")
            elif cls == "owner_gated_get_candidate":
                # Not Tier A: owner-gated candidate. Any TX on these routes in
                # this track is still an unapproved TX and stops the replay.
                result.owner_gated_tx.append(item)
                result.unclassified_tx.append(item)
                result.stop_reasons.append(f"owner_gated_tx:{route}")
            elif cls == "unknown":
                result.unclassified_tx.append(item)
                result.stop_reasons.append(f"unclassified_tx:{route}")
            continue

        # RX / PUSH
        result.rx_total += 1
        if (frame.cmd_set, frame.cmd_id) == (IDLE_PUSH_SET, IDLE_PUSH_ID):
            if is_idle_push(frame):
                result.idle_push_count += 1
                t_rel = float(rel_ts if rel_ts is not None else 0.0)
                idle_times.append(t_rel)
                result.idle_push_timestamps.append(t_rel)
                result.route_counts["06/1e#push"] = result.route_counts.get("06/1e#push", 0) + 1
            elif bytes(frame.payload) != IDLE_PUSH_PAYLOAD:
                result.noncanonical_1e_payloads.append(
                    {
                        "timestamp": rel_ts,
                        "line": rec.source_line,
                        "payload_hex": frame.payload.hex(),
                        "type": f"{frame.cmd_type:#04x}",
                        "note": "06/1e payload differs from live canonical 280a00006401",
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

    result.idle_push_intervals_s = [
        round(idle_times[i] - idle_times[i - 1], 6) for i in range(1, len(idle_times))
    ]

    # Malformed-stop condition.
    if result.malformed_frames > max_malformed:
        result.stop_reasons.append(f"malformed_frames:{result.malformed_frames}")

    # TX audit summary.
    result.tx_audit_safe = not result.forbidden_tx and not result.unclassified_tx
    result.writes_detected = bool(result.forbidden_tx) or bool(result.owner_gated_tx)

    # Timing estimate (HYPOTHESIS for RC-N3).
    if idle_times:
        last_push = idle_times[-1]
        elapsed_at_last_push = last_push + elapsed_offset_s
        last_observed = last_observed_time if last_observed_time is not None else last_push
        tail_silence = max(0.0, last_observed - last_push)
        last_observed_elapsed = last_observed + elapsed_offset_s
        p_alert = probability_by(elapsed_at_last_push, model.alert_seconds, model.alert_sigma_seconds)
        p_auto = probability_by(elapsed_at_last_push, model.auto_off_seconds, model.auto_off_sigma_seconds)
        result.timing_estimate = {
            "confidence": model.confidence,
            "hypothesis_warning": (
                "5 min alert / 6 min auto-off is RC-N1/RC-N2 family analogy; "
                "NOT verified for RC-N3 (manual omits exact minutes)."
            ),
            "reliable_for_wall_clock": not result.timestamps_synthetic,
            "anchor": "first observed frame/event in log, plus --elapsed-offset seconds",
            "elapsed_offset_s": elapsed_offset_s,
            "elapsed_at_last_push_s": elapsed_at_last_push,
            "tail_silence_s": tail_silence,
            "last_observed_elapsed_s": last_observed_elapsed,
            "suggested_alert_since_anchor_s": model.alert_seconds,
            "suggested_auto_off_since_anchor_s": model.auto_off_seconds,
            "alert_window_s": [
                max(0.0, model.alert_seconds - model.alert_sigma_seconds),
                model.alert_seconds + model.alert_sigma_seconds,
            ],
            "auto_off_window_s": [
                max(0.0, model.auto_off_seconds - model.auto_off_sigma_seconds),
                model.auto_off_seconds + model.auto_off_sigma_seconds,
            ],
            "remaining_to_alert_from_last_push_s": model.alert_seconds - elapsed_at_last_push,
            "remaining_to_auto_off_from_last_push_s": model.auto_off_seconds - elapsed_at_last_push,
            "alert_probability_by_last_push": p_alert,
            "auto_off_probability_by_last_push": p_auto,
            "already_past_alert": elapsed_at_last_push >= model.alert_seconds,
            "already_past_auto_off": elapsed_at_last_push >= model.auto_off_seconds,
            "tail_silence_exceeds_auto_off_estimate": (
                tail_silence > 0 and last_observed_elapsed >= model.auto_off_seconds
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
        # Allow explicit raw-stream direction override (mostly for tests/audit).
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
    p = pathlib.Path(path)
    data = p.read_bytes()
    return analyze_replay_bytes(data, source=str(p), **kwargs)


def load_model_from_json(path: str | pathlib.Path | None) -> FamilyTimingModel:
    if path is None:
        return FamilyTimingModel()
    data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("family timing JSON must be an object")
    return FamilyTimingModel.from_mapping(data)
