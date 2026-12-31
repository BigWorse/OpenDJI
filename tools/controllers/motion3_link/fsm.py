"""Explicit session state machine for a documented Motion 3 (RC221) <-> N3/G3
GFSK link, driven by frame events (frames.StreamValidator) and log events
(logparse.LogEvent).

States and transitions are taken only from cited documents:

Link / identity states (n3-gfsk-motion3-re.md sections 4-5, neo2-rc3-spoof.md
section 3, neo2-rc-spoof-live.md section 2):

- NO_PEER        link_mgr has no peer record; query_peer_rc_info runs ~1 s.
- PEER_RECORDED  query_peer_rc_ack created the 40-byte record: sta=3, type=6
                 (hardcoded), model=4, flags|=7.
- LINKED         update_peer_dev wrote sta 1/2 into +0x00 AND +0x0a, so the
                 dump tuple reads [sn, hash, 6, 1, 1] (model mirrors sta).
- IDENTIFIED     getFpvRCInfoSync reply matched by strstr (live:
                 "NAVI rc221 20240812|110759" -> rc221 -> RC_TYPE_RC221, type 5;
                 table rcjs170->1, rcss170->2, rcs231->3, rm220->4, rc221->5,
                 rc171->6). Only runs while link status is true.
- LINK_LOST      sta back to 0 / >2; SN+flags cleared when old sta was not 3.

Stick sub-state (gfsk_stick_fwd, mode = (u32@+9 >> 2) & 7):

- IDLE / MODE3 / MODE4 / MODE6 / MODE_OTHER. Mode 6 (Motion 3, helper
  gfsk_special_stick_fwd_221) forwards 0x01/0x02 to BOTH 0x1c06 and 0x1c00 on
  every frame and is not rate-limited; modes 3/4 (RC3 rc171 / 1695) are
  50 ms rate-limited to 0x1c00 only. Other modes: periodic log only.

Pairing sub-state (DUSS 06/2f ops; rf_state 0..4 maps to 3,4,6,3,5):

- PAIR_IDLE -> PAIR_STARTING (op 1/5/6/7, WL "04 00 00 01", 1 s monitor) ->
  PAIR_IDLE on data_type-4 ack; op 2 -> PAIR_CANCELLING ("04 00 00 02").

Transition classes for frames: VALID_*, INVALID_LENGTH, INVALID_CHECKSUM,
UNSUPPORTED_TYPE, STICK_LEN_MISMATCH, OUT_OF_ORDER, TRUNCATED, RESYNC.
Invalid/truncated/out-of-order frames never change the link state; they are
counted and flagged (the agent itself drops them or logs an error). Identity
events (NAVI device_info / updateRCInfo) arriving while the link is not up are
invalid transitions: they are counted as out-of-order and change NOTHING (no
link state, no rc_type). IDENTIFIED is sticky while the link stays up: routine
rc-sta/peer-dump notifications with sta 1/2 do not regress it to LINKED.
Identity is cleared (rc_type=0, rc_code="") on LINK_LOST / NO_PEER and when a
fresh peer record appears (PEER_RECORDED).
"""

from dataclasses import dataclass, field
from enum import Enum

from .frames import FrameKind, FrameEvent
from .logparse import LogEvent, LogKind


class LinkState(Enum):
    NO_PEER = "NO_PEER"
    PEER_RECORDED = "PEER_RECORDED"
    LINKED = "LINKED"
    IDENTIFIED = "IDENTIFIED"
    LINK_LOST = "LINK_LOST"


class StickState(Enum):
    IDLE = "IDLE"
    MODE3 = "MODE3"
    MODE4 = "MODE4"
    MODE6 = "MODE6"
    MODE_OTHER = "MODE_OTHER"


class PairState(Enum):
    PAIR_IDLE = "PAIR_IDLE"
    PAIR_STARTING = "PAIR_STARTING"
    PAIR_CANCELLING = "PAIR_CANCELLING"


@dataclass
class Transition:
    fsm: str            # "link" | "stick" | "pair"
    from_state: str
    to_state: str
    reason: str


@dataclass
class SessionFSM:
    link: LinkState = LinkState.NO_PEER
    stick: StickState = StickState.IDLE
    pair: PairState = PairState.PAIR_IDLE
    rc_type: int = 0                     # goggle RCProductTypeManager enum value
    rc_code: str = ""                    # e.g. "rc221"
    max_stick_seq: int = None            # wrap-aware; seq behind max is OUT_OF_ORDER
    out_of_order: int = 0
    errors: int = 0
    transitions: list = field(default_factory=list)
    signal_percent: dict = field(default_factory=dict)

    def _t(self, fsm, old, new, reason):
        if old != new:
            self.transitions.append(Transition(fsm, old.value if isinstance(old, Enum) else str(old),
                                               new.value if isinstance(new, Enum) else str(new),
                                               reason))
        return new

    # ------------------------------------------------------------- handlers

    def _link_up(self, target_reason: str, sta):
        """sta 1/2 while IDENTIFIED keeps IDENTIFIED (sticky identity)."""
        if self.link == LinkState.IDENTIFIED:
            return  # routine link-up notification must not erase identity
        self.link = self._t("link", self.link, LinkState.LINKED, target_reason)

    def _link_down(self, to_state, reason):
        self.link = self._t("link", self.link, to_state, reason)
        if self.link == to_state and to_state in (LinkState.LINK_LOST, LinkState.NO_PEER):
            self.rc_type = 0
            self.rc_code = ""

    def handle_log(self, ev: LogEvent):
        k, f = ev.kind, ev.fields
        if k == LogKind.PEER_DUMP:
            sta = f["sta"]
            if sta == 3:
                self.rc_type = 0
                self.rc_code = ""
                self.link = self._t("link", self.link, LinkState.PEER_RECORDED,
                                    f"peer record created (type={f['type']} hardcoded, model={f['model']})")
            elif sta in (1, 2):
                self._link_up(f"sta={sta}; dump model byte mirrors sta ({f['model']})", sta)
            else:
                self._link_down(LinkState.LINK_LOST, f"sta={sta} -> peer cleared")
        elif k == LogKind.RC_STA:
            sta = f["rc_sta"]
            if sta in (1, 2):
                self._link_up(f"rc-sta={sta}", sta)
            elif sta == 0:
                self._link_down(LinkState.NO_PEER, "rc-sta=0, link lost")
        elif k in (LogKind.NAVI_ID, LogKind.DEVICE_INFO_RC, LogKind.RC_TYPE_CHANGE):
            # Identity events are only valid while the link is up
            # (getFpvRCInfoSync runs only when link status is true).
            if self.link not in (LinkState.LINKED, LinkState.IDENTIFIED):
                self.out_of_order += 1   # invalid transition: change nothing
                return self.transitions
            if k == LogKind.RC_TYPE_CHANGE:
                code = self.rc_code
                rtype = f["to"]
                reason = f"updateRCInfo {f['from']}->{f['to']}"
            else:
                code = f.get("rc_code") or f.get("rc") or self.rc_code
                rtype = f.get("rc_type")
                if rtype is None and code:
                    from .logparse import RC_TYPE_BY_SUBSTRING
                    rtype = RC_TYPE_BY_SUBSTRING.get(code)
                reason = f"device_info '{code}' -> RC_TYPE {rtype}"
            if rtype:
                old = self.rc_type
                self.rc_type = rtype
                self.rc_code = code or self.rc_code
                self.link = self._t("link", self.link, LinkState.IDENTIFIED,
                                    f"{reason} (was {old})")
        elif k == LogKind.PEER_STA_CHANGE:
            sta = f["to"]
            if sta in (1, 2):
                self._link_up(f"sta {f['from']}->{sta}", sta)
            elif sta == 0:
                self._link_down(LinkState.LINK_LOST, f"sta {f['from']}->0")
        elif k == LogKind.RC_TYPE_INVALID:
            if self.link == LinkState.PEER_RECORDED:
                self.link = self._t("link", self.link, LinkState.LINKED,
                                    "rc_ctrl->rc_type invalid (link up, identity not yet set)")
        elif k == LogKind.STICK_FREQ:
            mode = f["stick_mode"]
            seq = f["seq_id"]
            if self.max_stick_seq is not None and ((seq - self.max_stick_seq) & 0xFFFF) >= 0x8000:
                self.out_of_order += 1
            if self.max_stick_seq is None or ((seq - self.max_stick_seq) & 0xFFFF) < 0x8000:
                self.max_stick_seq = seq
            target = {3: StickState.MODE3, 4: StickState.MODE4, 6: StickState.MODE6}.get(
                mode, StickState.MODE_OTHER)
            self.stick = self._t("stick", self.stick, target,
                                 f"gfsk_stick_fwd mode {mode} @ {f['freq_hz']} Hz seq {seq}")
        elif k == LogKind.STICK_MODE_CHANGED:
            pass  # goggle-side SpecialManager view; recorded via transitions only
        elif k == LogKind.SIGNAL_PERCENT:
            self.signal_percent = f
        elif k == LogKind.PAIR_STATUS:
            op = f["op_code"]
            if op in (1, 5, 6, 7):
                self.pair = self._t("pair", self.pair, PairState.PAIR_STARTING,
                                    f"pair op {op}: WL 04 00 00 01, 1 s monitor")
            elif op == 2:
                self.pair = self._t("pair", self.pair, PairState.PAIR_CANCELLING,
                                    "pair op 2: WL 04 00 00 02")
            elif op in (0, 4, 3):
                self.pair = self._t("pair", self.pair, PairState.PAIR_IDLE,
                                    f"pair op {op}: status/state query")
        elif k == LogKind.PAIR_ACK:
            self.pair = self._t("pair", self.pair, PairState.PAIR_IDLE,
                                f"data_type-4 ack, sub cmdid {f['sub_cmdid']}: pair_action cleared")
        elif k in (LogKind.CHECKSUM_ERROR, LogKind.UNSUPPORTED_TYPE, LogKind.STICK_LEN):
            self.errors += 1
        elif k == LogKind.STICK_DROP:
            pass  # per-frame drop, no state change
        return self.transitions

    def handle_frame(self, ev: FrameEvent):
        if ev.kind in (FrameKind.INVALID_LENGTH, FrameKind.INVALID_CHECKSUM,
                       FrameKind.UNSUPPORTED_TYPE, FrameKind.STICK_LEN_MISMATCH,
                       FrameKind.TRUNCATED):
            self.errors += 1
        elif ev.kind == FrameKind.OUT_OF_ORDER:
            self.out_of_order += 1
        elif ev.kind == FrameKind.VALID_STICK:
            mode = ev.fields["stick_mode"].value
            target = {3: StickState.MODE3, 4: StickState.MODE4, 6: StickState.MODE6}.get(
                mode, StickState.MODE_OTHER)
            self.stick = self._t("stick", self.stick, target,
                                 f"RM type-2 stick frame, mode {mode}"
                                 + (", drop-condition set" if ev.fields["drop"].value else ""))
        elif ev.kind == FrameKind.VALID_V1:
            pass  # event frames carry no link-state change in the documents
        return self.transitions

    def handle(self, ev):
        if isinstance(ev, LogEvent):
            return self.handle_log(ev)
        return self.handle_frame(ev)

    def summary(self):
        return {
            "link": self.link.value,
            "stick": self.stick.value,
            "pair": self.pair.value,
            "rc_code": self.rc_code,
            "rc_type": self.rc_type,
            "signal_percent": self.signal_percent,
            "out_of_order": self.out_of_order,
            "errors": self.errors,
            "transitions": [(t.fsm, t.from_state, t.to_state, t.reason) for t in self.transitions],
        }
