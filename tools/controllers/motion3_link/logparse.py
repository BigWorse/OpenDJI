"""Parser for the documented N3 gfsk_agent / goggles log lines that describe a
Motion 3 (RC221) link session.

Every pattern below matches a format string quoted in the source documents
(main-branch findings/protocol/n3-gfsk-motion3-re.md, neo2-rc3-spoof.md and the
fix/neo2-rc-failsafe worktree's findings/controllers/neo2-rc-spoof-live.md).
Lines that match nothing are reported as UNPARSED, never guessed.
"""

import re
from dataclasses import dataclass, field
from enum import Enum


class LogKind(Enum):
    STICK_FREQ = "stick_freq"                # stick_proc: %s, freq: %dHz, curr seq_id: %d, stick mode: %d
    PEER_DUMP = "peer_dump"                  # sn/hash-id/type/model/sta [%s, %x, %d, %d, %d]
    RC_STA = "rc_sta"                        # rc-sta[%d] inside the dev_mgr dump line
    NAVI_ID = "navi_id"                      # getFpvRCInfoSync reply, e.g. "NAVI rc221 20240812|110759"
    DEVICE_INFO_RC = "device_info_rc"        # device_info RC is rc221
    RC_TYPE_CHANGE = "rc_type_change"        # updateRCInfo: rc type change from 0 to 5
    RC_TYPE_INVALID = "rc_type_invalid"      # specialRemoteControl ... rc_ctrl->rc_type invalid
    SIGNAL_PERCENT = "signal_percent"        # RCSignalPercent: rcSignalPercent=.., rc2Gls.., gls2Uav.., Flag1, Flag2
    GFSK_FLAGS = "gfsk_flags"                # isGfskSupported .., StandardRCConnected .., isStandardRcOwnFlightAuth ..
    STICK_MODE_CHANGED = "stick_mode_changed"  # SpecialManager:stick mode changed from 255 to 3
    PAIR_STATUS = "pair_status"              # [PAIR][STATUS]:pairing op_code: %d from host: 0x%x, seq: %d, pair_state: %d
    PAIR_ACK = "pair_ack"                    # get succ/err ack of sub cmdid: 0x%x (data_type 4 ack)
    PEER_STA_CHANGE = "peer_sta_change"      # sta curr/new[%d -> %d]
    CHECKSUM_ERROR = "checksum_error"        # invalid pkt checksum 0x%x, calc checksum 0x%x
    UNSUPPORTED_TYPE = "unsupported_type"    # not support data type: %d
    STICK_LEN = "stick_len"                  # invalid msg_len: %d, should be: %d
    STICK_DROP = "stick_drop"                # stick_proc: %s, drop
    AREA_FM = "area_fm"                      # area[%d, %s] def-mode/r_num[%d, %d] fm-changed[%d->%d] fm-info[%d, %d-%d, %d-%d]
    FREQ_MODE = "freq_mode"                  # live "frequency mode 14" + "2407 MHz / 10 MHz" carriers
    UNPARSED = "unparsed"


@dataclass
class LogEvent:
    line_no: int
    raw: str
    kind: LogKind
    fields: dict = field(default_factory=dict)


_PATTERNS = [
    (LogKind.STICK_FREQ, re.compile(
        r"freq:\s*~?(\d+)\s*Hz,\s*curr seq_id:\s*(\d+),\s*stick mode:\s*(\d+)"),
     lambda m: {"freq_hz": int(m[1]), "seq_id": int(m[2]), "stick_mode": int(m[3])}),
    (LogKind.PEER_DUMP, re.compile(
        r"sn/hash-id/type/model/sta\s*\[([^,]+),\s*([0-9a-fA-F]+),\s*(\d+),\s*(\d+),\s*(\d+)\]"),
     lambda m: {"sn": m[1].strip(), "hash_id": m[2], "type": int(m[3]),
                "model": int(m[4]), "sta": int(m[5])}),
    (LogKind.RC_STA, re.compile(r"rc-sta\[(\d+)\]"),
     lambda m: {"rc_sta": int(m[1])}),
    (LogKind.NAVI_ID, re.compile(r"\bNAVI\s+(\S+)"),
     lambda m: {"navi": m[1]}),
    (LogKind.DEVICE_INFO_RC, re.compile(r"device_info RC is (\w+)"),
     lambda m: {"rc": m[1]}),
    (LogKind.RC_TYPE_CHANGE, re.compile(r"updateRCInfo: rc type change from (\d+) to (\d+)"),
     lambda m: {"from": int(m[1]), "to": int(m[2])}),
    (LogKind.RC_TYPE_INVALID, re.compile(r"rc_ctrl->rc_type invalid"),
     lambda m: {}),
    (LogKind.SIGNAL_PERCENT, re.compile(
        r"rcSignalPercent=(\d+),\s*rc2GlsSignalPercent=(\d+),\s*gls2UavSignalPercent=(\d+),"
        r"\s*Flag1=(\d+),\s*Flag2=(\d+)"),
     lambda m: {"rc": int(m[1]), "rc2gls": int(m[2]), "gls2uav": int(m[3]),
                "flag1": int(m[4]), "flag2": int(m[5])}),
    (LogKind.GFSK_FLAGS, re.compile(
        r"isGfskSupported (\d+),\s*StandardRCConnected (\d+),\s*isStandardRcOwnFlightAuth (\d+)"),
     lambda m: {"is_gfsk_supported": int(m[1]), "standard_rc_connected": int(m[2]),
                "standard_rc_own_flight_auth": int(m[3])}),
    (LogKind.STICK_MODE_CHANGED, re.compile(r"stick mode changed from (\d+) to (\d+)"),
     lambda m: {"from": int(m[1]), "to": int(m[2])}),
    (LogKind.PAIR_STATUS, re.compile(
        r"\[PAIR\]\[STATUS\]:pairing op_code: (\d+) from host: 0x([0-9a-fA-F]+), seq: (\d+), pair_state: (\d+)"),
     lambda m: {"op_code": int(m[1]), "host": m[2], "seq": int(m[3]), "pair_state": int(m[4])}),
    (LogKind.PAIR_ACK, re.compile(r"get (?:succ|err) ack of sub cmdid: 0x([0-9a-fA-F]+)"),
     lambda m: {"sub_cmdid": m[1]}),
    (LogKind.PEER_STA_CHANGE, re.compile(r"sta curr/new\[(\d+) -> (\d+)\]"),
     lambda m: {"from": int(m[1]), "to": int(m[2])}),
    (LogKind.CHECKSUM_ERROR, re.compile(
        r"invalid pkt checksum 0x([0-9a-fA-F]+), calc checksum 0x([0-9a-fA-F]+)"),
     lambda m: {"got": m[1], "calc": m[2]}),
    (LogKind.UNSUPPORTED_TYPE, re.compile(r"not support data type: (\d+)"),
     lambda m: {"data_type": int(m[1])}),
    (LogKind.STICK_LEN, re.compile(r"invalid msg_len: (\d+), should be: (\d+)"),
     lambda m: {"got": int(m[1]), "should": int(m[2])}),
    (LogKind.STICK_DROP, re.compile(r"stick_proc:.*\bdrop\b"),
     lambda m: {}),
    (LogKind.AREA_FM, re.compile(
        r"area\[(\d+),\s*(\w+)\] def-mode/r_num\[(\d+),\s*(\d+)\] fm-changed\[(\d+)->(\d+)\] "
        r"fm-info\[(\d+),\s*(\d+)-(\d+),\s*(\d+)-(\d+)\]"),
     lambda m: {"area_idx": int(m[1]), "area": m[2], "def_mode": int(m[3]), "r_num": int(m[4]),
                "fm_changed": (int(m[5]), int(m[6])), "fm_info": (int(m[7]), (int(m[8]), int(m[9])),
                (int(m[10]), int(m[11])))}),
    (LogKind.FREQ_MODE, re.compile(r"frequency mode (\d+)"),
     lambda m: {"freq_mode": int(m[1])}),
]

# strstr identity table for getFpvRCInfoSync device_info replies (OBSERVED
# table, matched in this order — the firmware strstrs the whole response string,
# so the code may appear anywhere in the reply, not only as the first token).
RC_TYPE_BY_SUBSTRING = {
    "rcjs170": 1, "rcss170": 2, "rcs231": 3, "rm220": 4, "rc221": 5, "rc171": 6,
}


def strstr_rc_type(text: str):
    """Ordered strstr over the device_info reply; returns (code, type) or (None, None)."""
    for code, rtype in RC_TYPE_BY_SUBSTRING.items():
        if code in text:
            return code, rtype
    return None, None


def parse_log_line(line_no: int, line: str) -> LogEvent:
    """Classify one log line. Blank/comment lines and unknown lines -> UNPARSED."""
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return LogEvent(line_no, line, LogKind.UNPARSED, {"blank": True})
    for kind, rx, conv in _PATTERNS:
        m = rx.search(stripped)
        if m:
            fields = conv(m)
            if kind == LogKind.NAVI_ID:
                # strstr semantics: scan the whole reply for any table key
                code, rtype = strstr_rc_type(stripped)
                fields["rc_code"] = code
                fields["rc_type"] = rtype
                fields["match"] = "substring" if code else "none"
            return LogEvent(line_no, line, kind, fields)
    return LogEvent(line_no, line, LogKind.UNPARSED)


def parse_log_text(text: str):
    """Parse a whole log; returns (events, unparsed_count)."""
    events = [parse_log_line(i, ln) for i, ln in enumerate(text.splitlines(), 1)]
    return events, sum(1 for e in events if e.kind == LogKind.UNPARSED and not e.fields.get("blank"))
