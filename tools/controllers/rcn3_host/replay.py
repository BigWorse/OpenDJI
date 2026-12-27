"""Offline replay of local log/fixture files (no serial/USB access).

Note: log-style ``RX``/``PUSH`` lines contain payloads and metadata, not raw
captured wire bytes/CRCs.  They are re-encoded with the shared DUML codec and
then run through StreamDecoder; therefore replaying a log-style file verifies
decoder plumbing, not the CRC of the original serial capture.  Raw ``WIRE``/
hex fixtures do carry wire bytes.
"""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path

from .decoder import DecodedMessage, StreamDecoder, StreamStats
from .duml_bridge import Frame, encode

MAX_REPLAY_BYTES = 16 * 1024 * 1024


class UnsafeReplayPathError(ValueError):
    """Replay path is not a safe, bounded regular file (device/FIFO/dir)."""


def read_replay_text(path: str | Path) -> str:
    """Read a replay file only if it is a bounded regular file.

    ``os.stat`` follows symlinks, so a symlink to a char/block device, FIFO
    or directory is rejected before ``open``.  No serial/USB device node is
    ever opened by replay, even with --dry-run.
    """
    p = Path(path)
    try:
        st = os.stat(p)
    except OSError as exc:
        raise UnsafeReplayPathError(f"replay: cannot stat {p}: {exc}") from exc
    if not stat.S_ISREG(st.st_mode):
        raise UnsafeReplayPathError(
            f"replay: refusing non-regular file (mode={oct(st.st_mode)}): {p}"
        )
    if st.st_size > MAX_REPLAY_BYTES:
        raise UnsafeReplayPathError(
            f"replay: file too large ({st.st_size} > {MAX_REPLAY_BYTES} bytes): {p}"
        )
    with open(p, "rb") as fh:
        data = fh.read(MAX_REPLAY_BYTES + 1)
    if len(data) > MAX_REPLAY_BYTES:
        raise UnsafeReplayPathError(
            f"replay: file grew beyond {MAX_REPLAY_BYTES} bytes: {p}"
        )
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UnsafeReplayPathError(f"replay: not valid UTF-8 text: {exc}") from exc

_LOG_LINE_RE = re.compile(
    r"^\s*(?:(?:RX|TX|PUSH)\s+)?"
    r"([0-9a-fA-F]{2})->([0-9a-fA-F]{2})\s+"
    r"seq=0x([0-9a-fA-F]+)\s+t=0x([0-9a-fA-F]+)\s+"
    r"0x([0-9a-fA-F]+)/0x([0-9a-fA-F]+)\s+\[(\d+)B\]\s*"
    r"([0-9a-fA-F]*)(?:.*?\bpayload=([0-9a-fA-F]*))?"
)
_TX_LINE_RE = re.compile(r"\bTX\s+([0-9a-fA-F]+)")
_WIRE_LINE_RE = re.compile(r"^\s*WIRE\s+(.+?)\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class ReplayEvent:
    line_no: int
    kind: str  # "wire" | "log_rx" | "log_tx"
    wire: bytes
    description: str = ""


@dataclass
class ReplayResult:
    events: list[ReplayEvent]
    messages: list[DecodedMessage]
    stats: StreamStats
    trailing: bytes
    ignored_lines: int = 0
    path: str = ""

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "events": len(self.events),
            "ignored_lines": self.ignored_lines,
            "messages": [m.to_dict() for m in self.messages],
            "stats": self.stats.to_dict(),
            "trailing_hex": self.trailing.hex(),
        }


def _clean_hex(text: str) -> bytes:
    compact = re.sub(r"[\s:_-]", "", text)
    if not compact or len(compact) % 2 or not re.fullmatch(r"[0-9a-fA-F]+", compact):
        raise ValueError(f"not a valid even-length hex string: {text!r}")
    return bytes.fromhex(compact)


def parse_fixture_text(text: str) -> tuple[list[ReplayEvent], int]:
    """Parse raw wire lines, WIRE lines, TX hex, or log RX/PUSH lines."""
    events: list[ReplayEvent] = []
    ignored = 0
    for line_no, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        # Strip trailing # comments on WIRE/hex lines only.
        wire_match = _WIRE_LINE_RE.match(line)
        if wire_match:
            body = wire_match.group(1).split("#", 1)[0].strip()
            events.append(ReplayEvent(line_no, "wire", _clean_hex(body), line))
            continue
        log_match = _LOG_LINE_RE.match(line)
        if log_match:
            (
                src_s, dst_s, seq_s, type_s, set_s, id_s, len_s, main_hex, payload_hex
            ) = log_match.groups()
            payload_s = payload_hex if payload_hex is not None else main_hex
            payload = bytes.fromhex(payload_s) if payload_s else b""
            declared = int(len_s)
            if len(payload) != declared:
                raise ValueError(
                    f"line {line_no}: payload length {len(payload)} != "
                    f"declared [{declared}B]"
                )
            frame = Frame(
                sender=int(src_s, 16),
                receiver=int(dst_s, 16),
                seq=int(seq_s, 16),
                cmd_type=int(type_s, 16),
                cmd_set=int(set_s, 16),
                cmd_id=int(id_s, 16),
                payload=payload,
            )
            events.append(
                ReplayEvent(line_no, "log_rx", encode(frame), line)
            )
            continue
        tx_match = _TX_LINE_RE.search(line)
        if tx_match:
            events.append(
                ReplayEvent(
                    line_no, "log_tx", _clean_hex(tx_match.group(1)), line
                )
            )
            continue
        # Plain hex line (possibly space-separated bytes).
        candidate = line.split("#", 1)[0].strip()
        if candidate and re.fullmatch(r"[0-9a-fA-F\s:_-]+", candidate):
            try:
                wire = _clean_hex(candidate)
            except ValueError:
                ignored += 1
                continue
            events.append(ReplayEvent(line_no, "wire", wire, line))
            continue
        ignored += 1
    return events, ignored


def replay_text(text: str, *, path: str = "") -> ReplayResult:
    events, ignored = parse_fixture_text(text)
    decoder = StreamDecoder()
    messages: list[DecodedMessage] = []
    for event in events:
        messages.extend(decoder.feed(event.wire))
    trailing = decoder.finish()
    return ReplayResult(
        events=events,
        messages=messages,
        stats=decoder.stats,
        trailing=trailing,
        ignored_lines=ignored,
        path=path,
    )


def replay_file(path: str | Path) -> ReplayResult:
    p = Path(path)
    return replay_text(read_replay_text(p), path=str(p))
