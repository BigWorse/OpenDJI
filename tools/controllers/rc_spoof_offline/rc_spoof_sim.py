"""Offline state simulator for the neo2-rc-spoof goggles UI/state spoof.

Offline host-only model of logic verified from local artifacts (N3 01.00.1300
libapp_util.so sha256 25230c0a... and G3 01.00.1600 libapp_util.so sha256
afe182d6...).  No vendor code; no device, socket, USB, ADB, RF or /dev access.

The goggles UI/state universe and a separate inert radio/air relay model are
kept distinct. Tests assert that fooling the first does not change the second.
This is a logic model, not proof of stock UI behaviour or on-device results.
"""

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Verified constants from static RE of N3 1300 libapp_util.so
# ---------------------------------------------------------------------------

RC_TYPE_MATCH_TABLE: Tuple[Tuple[str, int], ...] = (
    ("rcjs170", 1),
    ("rcss170", 2),
    ("rcs231", 3),
    ("rm220", 4),
    ("rc221", 5),
    ("rc171", 6),
)
RC_TYPE_NAMES = {0: "INVALID", 1: "rcjs170", 2: "rcss170", 3: "rcs231",
                 4: "rm220", 5: "rc221", 6: "rc171"}
RC_TYPE_INVALID = 0
RC_TYPE_RC221 = 5
RC_TYPE_RC171 = 6

# Product category values seen in libapp_util.so:
# isMotionController == (category == 1), isJoyStickController == (category == 2),
# isStandardController == (category == 3).
PRODUCT_CATEGORY_MOTION = 1
PRODUCT_CATEGORY_JOYSTICK = 2
PRODUCT_CATEGORY_STANDARD = 3

# Stick mode bits: (*(u32 *)(payload + 9) >> 2) & 7.
STICK_MODE_RC171 = 3
STICK_MODE_1695 = 4
STICK_MODE_RC221 = 6

SPOOF_RC_TYPE = 6
SPOOF_RC_TYPE_VALID = 1
SPOOF_IS_STANDARD = 0
SPOOF_RC_LINK_STATUS = 1
SPOOF_GFSK_STATE = 4  # findings assumption; raw getter semantics unproven

# Event layout consumed by SpecialManager::specialRemoteControl (N3/G3):
# event + 0x10 = u32 len (must be 13), event + 0x14 = 13-byte payload.
EVENT_LEN_OFFSET = 0x10
EVENT_PAYLOAD_OFFSET = 0x14
EVENT_SIZE = 33

# Fail-closed values when a real symbol cannot be resolved (must match mod C).
FAIL_CLOSED = {
    "get_type": 0,
    "type_valid": False,
    "is_standard": True,
    "link_status": False,
    "gfsk_state": 0,
}


def rc_type_from_device_info(text: str) -> int:
    """Replicate getFpvRCInfoSync's substring matching (no signature check)."""
    for needle, rc_type in RC_TYPE_MATCH_TABLE:
        if needle in text:
            return rc_type
    return RC_TYPE_INVALID


def rc_comm_is_ui(comm: str) -> bool:
    """Process gate: only the dji_glasses UI process may spoof getters."""
    return "dji_glasses" in comm if comm else False


@dataclass
class RcProductTypeManagerSim:
    """Model of RCProductTypeManager fields/behaviour (N3 1300 offsets).

    +0x12c last_type, +0x130 last_connected_type, +0x134 rc_type,
    +0x138 valid, +0x140 product_type* (category at +0xc).
    """

    rc_type: int = 0
    valid: bool = False
    last_type: int = 0
    last_connected_type: int = 0
    product_category: Optional[int] = None
    push_ok: bool = True
    callbacks: List[Callable[[], None]] = field(default_factory=list)
    push_calls: int = 0
    product_updates: List[int] = field(default_factory=list)
    category_by_type: Dict[int, Optional[int]] = field(default_factory=dict)

    def get_rc_type(self) -> int:
        return self.rc_type

    def is_rc_type_valid(self) -> bool:
        return self.valid

    def is_standard_controller(self) -> bool:
        return self.product_category == PRODUCT_CATEGORY_STANDARD

    def push_rc_info(self) -> bool:
        self.push_calls += 1
        if not self.push_ok:
            # pushRCInfo clears [0x138] and returns -1001 on failure.
            self.valid = False
            return False
        return True

    def update_rc_product_type(self, rc_type: int) -> None:
        self.product_updates.append(rc_type)
        if rc_type == 0:
            self.product_category = None
        else:
            self.product_category = self.category_by_type.get(rc_type)

    def update_rc_info(self, rc_type: int) -> bool:
        """Replicate RCProductTypeManager::updateRCInfo(RC_TYPE)."""
        self.rc_type = rc_type
        self.valid = True
        if self.push_rc_info() is False:
            return False
        self.update_rc_product_type(rc_type)
        for cb in self.callbacks:
            cb()
        if rc_type != 0:
            self.last_connected_type = rc_type
        self.last_type = rc_type
        return True

    def on_rc_link_status_changed(self, up: bool) -> None:
        """Replicate onRCLinkStatusChanged(up=false): clear valid/last_type."""
        if up:
            return
        self.valid = False
        self.last_type = 0  # [0x130] is NOT cleared in the binary
        self.update_rc_product_type(0)
        self.push_rc_info()
        for cb in self.callbacks:
            cb()

    def get_fpv_rc_info_sync(self, device_info: str, link_status: bool,
                             standard_rc_own_flight_auth: bool = False) -> int:
        matched = rc_type_from_device_info(device_info)
        if not (self.rc_type != 0 and self.valid):
            if link_status:
                if not standard_rc_own_flight_auth:
                    self.update_rc_info(matched)
        return matched


class RCConnectionHandlerSim:
    """Model of RCConnectionHandler link-status state machine.

    getRcLinkStatus() returns (state == 1); state 0/2/3 are non-connected or
    transitional. setRCLinkStatus(false) from state 1 enters state 2 and fires
    callbacks, including RCProductTypeManager::onRCLinkStatusChanged(false).
    """

    def __init__(self) -> None:
        self.state = 0
        self.link_callbacks: List[Callable[[bool], None]] = []
        self.set_calls: List[bool] = []

    def get_rc_link_status(self) -> bool:
        return self.state == 1

    def set_rc_link_status(self, up: bool) -> None:
        self.set_calls.append(bool(up))
        old = self.state
        if self.state in (0, 2, 3):
            self.state = 1 if up else 3
        elif self.state == 1 and not up:
            self.state = 2
        if self.state != old:
            for cb in self.link_callbacks:
                cb(bool(up))


class GfskManagerSim:
    """Model of GfskManager::getGfskState() (raw byte at this+0x10)."""

    def __init__(self, state: int = 0) -> None:
        self.state = state & 0xff

    def get_gfsk_state(self) -> int:
        return self.state


class SpecialManagerSim:
    """Model of SpecialManager::specialRemoteControl (N3 0x20b4e0).

    Verified branch behaviour (jump table N3 0x12b592):
      type 1 -> valid? push+pack; then gimbal check
      type 2 -> gimbal/FlyCtrlManager::isLocked only; no push/valid check
      type 3 -> invalid-type log; no push
      type 4 -> valid? push only
      type 5 -> counter-limited valid? push + handleRadioPacketERP (always)
      type 6 -> gimbal check; valid? push+pack
    Common tail stores payload/mode; a mode change from a non-0xff previous
    mode invokes RCConnectionHandler::setRCLinkStatus(false), and registered
    callback vectors at this+0x70/+0x88/+0xa0 are invoked.
    """

    def __init__(self, get_rc_type: Callable[[], int],
                 is_rc_type_valid: Callable[[], bool],
                 audience: bool = False,
                 link_setter: Optional[Callable[[bool], None]] = None,
                 gimbal_locked: bool = False,
                 has_callbacks_70: bool = False,
                 has_callbacks_88: bool = False,
                 has_callbacks_a0: bool = False) -> None:
        self.get_rc_type = get_rc_type
        self.is_rc_type_valid = is_rc_type_valid
        self.audience = audience
        self.link_setter = link_setter or (lambda up: None)
        self.gimbal_locked = gimbal_locked
        self.has_callbacks_70 = has_callbacks_70
        self.has_callbacks_88 = has_callbacks_88
        self.has_callbacks_a0 = has_callbacks_a0
        self.current_mode = 0xff      # [this+0x1d], constructor writes 0xffff
        self.previous_mode = 0xff     # [this+0x1e]
        self.stored_payload = bytes(13)
        self.pushed = 0
        self.packed_flight_record = 0
        self.gimbal_visible = 0
        self.handle_radio_packet_erp = 0
        self.link_status_clears = 0
        self.invalid_type_logs = 0
        self.type5_calls = 0
        self.callback_calls = {"70": 0, "88": 0, "a0": 0}
        self.seen_mode: Optional[int] = None
        self.last_payload: Optional[bytes] = None

    def _prev_ch4(self) -> int:
        v = int.from_bytes(self.stored_payload[1:9], "little")
        return (v >> 44) & 0x7ff

    def _gimbal_condition(self, new_payload: bytes) -> bool:
        v = int.from_bytes(new_payload[1:9], "little")
        new_ch4 = (v >> 44) & 0x7ff
        diff = abs(new_ch4 - self._prev_ch4())
        center = abs(1024 - new_ch4)
        return diff > 5 or center >= 21

    def special_remote_control(self, payload: bytes, length: Optional[int] = None,
                               cmd_id: int = 2, cmd_set: int = 0,
                               client: object = None, third: object = None) -> int:
        del client, third, cmd_id, cmd_set  # verified ignored by the callee
        if self.audience:
            return -1001
        if length is None:
            length = len(payload)
        if length != 13 or len(payload) < 13:
            return -1001
        payload = bytes(payload[:13])
        w8 = int.from_bytes(payload[9:13], "little")
        mode = (w8 >> 2) & 7
        self.seen_mode = mode
        self.last_payload = payload
        gimbal = self._gimbal_condition(payload)
        rc_type = self.get_rc_type()
        if rc_type == 1:
            if self.is_rc_type_valid():
                self.pushed += 1
                self.packed_flight_record += 1
            if gimbal:
                self.gimbal_visible += 1
        elif rc_type == 2:
            if gimbal and self.gimbal_locked:
                self.gimbal_visible += 1
        elif rc_type == 3:
            self.invalid_type_logs += 1
        elif rc_type == 4:
            if self.is_rc_type_valid():
                self.pushed += 1
        elif rc_type == 5:
            self.type5_calls += 1
            if self.type5_calls % 5 == 0 and self.is_rc_type_valid():
                self.pushed += 1
            self.handle_radio_packet_erp += 1
        elif rc_type == 6:
            if gimbal:
                self.gimbal_visible += 1
            if self.is_rc_type_valid():
                self.pushed += 1
                self.packed_flight_record += 1
        else:
            self.invalid_type_logs += 1

        # Common tail: store payload, mode-change link clear, callbacks.
        self.stored_payload = payload
        if mode != self.previous_mode:
            old = self.previous_mode
            self.current_mode = mode
            if old != 0xff:
                self.link_status_clears += 1
                self.link_setter(False)
            self.previous_mode = mode
        if self.has_callbacks_70:
            self.callback_calls["70"] += 1
        if self.has_callbacks_88:
            self.callback_calls["88"] += 1
        if self.has_callbacks_a0:
            self.callback_calls["a0"] += 1
        return 0

    def special_remote_control_event(self, event: bytes) -> int:
        if len(event) < EVENT_PAYLOAD_OFFSET + 13:
            return -1001
        length = int.from_bytes(event[EVENT_LEN_OFFSET:EVENT_LEN_OFFSET + 4],
                                "little")
        payload = event[EVENT_PAYLOAD_OFFSET:EVENT_PAYLOAD_OFFSET + 13]
        return self.special_remote_control(payload, length=length)


# ---------------------------------------------------------------------------
# Pure stick payload helpers (mirror mods/mods/neo2-rc-spoof/rc_core.c)
# ---------------------------------------------------------------------------

def clampf(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def clampi(v: int, lo: int, hi: int) -> int:
    return lo if v < lo else (hi if v > hi else v)


def norm_centered(raw: int, deadband: float = 0.0) -> float:
    v = clampf((raw - 1024) / 1024.0, -1.0, 1.0)
    return 0.0 if -deadband < v < deadband else v


def norm_throttle(raw: int) -> float:
    return clampf(raw / 2048.0, 0.0, 1.0)


def axis_to_11bit_centered(v: float) -> int:
    v = clampf(v, -1.0, 1.0)
    out = int(1024.0 + v * 660.0 + (0.5 if v >= 0.0 else -0.5))
    return clampi(out, 364, 1684)


def axis_to_11bit_throttle(v: float) -> int:
    v = clampf(v, 0.0, 1.0)
    return clampi(int(364.0 + v * 1320.0 + 0.5), 364, 1684)


@dataclass
class RcState:
    roll: float = 0.0
    pitch: float = 0.0
    throttle: float = 0.0
    yaw: float = 0.0
    mode: int = 0
    arm_switch: int = 0
    armed: int = 0
    failsafe: int = 0
    valid: int = 0
    buttons: int = 0


def build_stick_payload(state: RcState) -> bytes:
    """Mirror rc_build_stick_payload including H1 ARM/failsafe safety gate.

    Unarmed or failsafe state discards live values and emits control-neutral:
    roll/pitch/yaw centered 1024, throttle low 364.
    """
    safe = bool(state.failsafe) or not bool(state.armed)
    roll = 0.0 if safe else state.roll
    pitch = 0.0 if safe else state.pitch
    throttle = 0.0 if safe else state.throttle
    yaw = 0.0 if safe else state.yaw
    ch0 = axis_to_11bit_centered(roll) & 0x7ff
    ch1 = axis_to_11bit_centered(pitch) & 0x7ff
    ch2 = axis_to_11bit_throttle(throttle) & 0x7ff
    ch3 = axis_to_11bit_centered(yaw) & 0x7ff
    ch4 = 1024 & 0x7ff
    v = ch0 | (ch1 << 11) | (ch2 << 22) | (ch3 << 33) | (ch4 << 44)
    out = bytearray(13)
    for i in range(8):
        out[1 + i] = (v >> (8 * i)) & 0xff
    out[0] = 0
    out[9] = (STICK_MODE_RC171 & 7) << 2
    out[10] = 0
    out[11] = 0
    out[12] = 0
    return bytes(out)


def build_neutral_payload() -> bytes:
    """Bench-only golden all-1024 calibration-neutral frame (bypasses gate)."""
    return build_stick_payload(RcState(throttle=0.5, armed=1))


def build_control_neutral_payload() -> bytes:
    """Failsafe/unarmed control-neutral: centered axes, throttle low 364."""
    return build_stick_payload(RcState(armed=0))


def build_injection_event(payload: bytes) -> bytes:
    ev = bytearray(EVENT_SIZE)
    ev[0] = 2  # cosmetic; specialRemoteControl ignores header ids
    ev[EVENT_LEN_OFFSET:EVENT_LEN_OFFSET + 4] = (13).to_bytes(4, "little")
    ev[EVENT_PAYLOAD_OFFSET:EVENT_PAYLOAD_OFFSET + 13] = payload[:13]
    return bytes(ev)


def extract_stick_mode(payload: bytes) -> int:
    w = int.from_bytes(payload[9:13], "little")
    return (w >> 2) & 7


def decode_channels_11bit(payload: bytes) -> List[int]:
    v = int.from_bytes(payload[1:9], "little")
    return [(v >> (11 * i)) & 0x7ff for i in range(5)]


# ---------------------------------------------------------------------------
# Gfsk agent stick forwarding model (dji_gfsk_agent::gfsk_stick_fwd)
# ---------------------------------------------------------------------------

@dataclass
class ForwardedEvent:
    host: str
    cmd_set: int
    cmd_id: int
    payload: bytes


class GfskAgentSim:
    """Model of gfsk_stick_fwd mode selection/rate-limit/drop logic.

    No peer/auth check (verified static finding); separate from UI spoof.
    """

    def __init__(self) -> None:
        self.last_send_3_4_ms: Optional[int] = None
        self.last_13_mode6: Optional[bytes] = None
        self.last_record_mode6: int = 0
        self.events: List[ForwardedEvent] = []

    def stick_fwd(self, msg: bytes, now_ms: int) -> str:
        if len(msg) != 13:
            return "invalid_len"
        w = int.from_bytes(msg[9:13], "little")
        if (w & 0x1c) == 0x1c and (msg[0] & 1) and not (msg[12] & 2):
            return "drop"
        mode = (w >> 2) & 7
        if mode == 6:
            self.events.append(ForwardedEvent("0x1c06", 1, 2, msg))
            self.events.append(ForwardedEvent("0x1c00", 1, 2, msg))
            rec = msg[11] if len(msg) > 11 else 0
            if msg != self.last_13_mode6 or rec != self.last_record_mode6:
                neutral = bytes([0x00, 0x04, 0x00, 0x04, 0x00, 0x04, 0x00,
                                 0x04, 0x00, 0x04, 0x00, 0x00, 0x00,
                                 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
                                 0x00, 0x00, 0x00, 0x00, 0x00, 0x00])
                self.events.append(ForwardedEvent("0x1c00", 6, 5, neutral))
                self.last_13_mode6 = msg
                self.last_record_mode6 = rec
            return "mode6"
        if mode in (3, 4):
            if self.last_send_3_4_ms is not None and now_ms - self.last_send_3_4_ms < 50:
                return "rate_limited"
            self.last_send_3_4_ms = now_ms
            self.events.append(ForwardedEvent("0x1c00", 1, 2, msg))
            return "mode3" if mode == 3 else "mode4"
        return "ignored"


# ---------------------------------------------------------------------------
# Radio / air relay stub: separate from the UI spoof
# ---------------------------------------------------------------------------

class RadioAirRelaySim:
    """Inert aircraft/radio model with a call tripwire.

    SpoofLayerSim holds an optional reference only so tests can assert no
    method is ever invoked; it contains no RF/air-relay implementation.
    """

    def __init__(self) -> None:
        self.radio_powered = False
        self.paired_peer_sn: Optional[str] = None
        self.rf_link_up = False
        self.tx_frames_sent = 0
        self.air_commands: List[Tuple[int, int, bytes]] = []
        self.api_calls = 0

    def snapshot(self) -> Tuple[bool, Optional[str], bool, int, int, int]:
        return (self.radio_powered, self.paired_peer_sn, self.rf_link_up,
                self.tx_frames_sent, len(self.air_commands), self.api_calls)

    def real_air_command(self, cmd_set: int, cmd_id: int, payload: bytes) -> bool:
        self.api_calls += 1
        if not (self.rf_link_up and self.paired_peer_sn):
            return False
        self.tx_frames_sent += 1
        self.air_commands.append((cmd_set, cmd_id, bytes(payload)))
        return True


# ---------------------------------------------------------------------------
# Spoof layer model (mirrors neo2_rc_spoof.c control flow)
# ---------------------------------------------------------------------------

class SpoofLayerSim:
    def __init__(self, pm: RcProductTypeManagerSim,
                 link: RCConnectionHandlerSim, gfsk: GfskManagerSim,
                 special: SpecialManagerSim,
                 radio: Optional[RadioAirRelaySim] = None) -> None:
        self.pm = pm
        self.link = link
        self.gfsk = gfsk
        self.special = special
        self.radio = radio  # kept only as a test tripwire; never touched
        self.comm = "dji_glasses"
        self.flag_exists = False
        self.kill_exists = False
        self.bench_neutral = False
        self.symbols_available = {
            "get_type": True, "type_valid": True, "is_standard": True,
            "link_status": True, "gfsk_state": True, "rc_get_instance": True,
            "update_rc_info": True, "special_get_instance": True,
            "special_remote": True,
        }
        self.logs: List[str] = []
        self._missing_logged: set = set()
        self._symbols_logged = False
        self._last_force_ms = 0
        self.g_injected = False
        self.last_inject_ms = 0
        self.injected_frames: List[bytes] = []
        self.inject_rets: List[int] = []
        self.inject_ok = 0
        self.inject_fail = 0
        self.neutral_after_disable = 0
        self.force_attempts = 0
        self.force_calls = 0
        self.last_force_result: Optional[bool] = None
        self.last_inject_safe: Optional[bool] = None
        self.injection_started_logged = False

    def log(self, msg: str) -> None:
        self.logs.append(msg)

    def log_symbols(self) -> None:
        if self._symbols_logged:
            return
        self._symbols_logged = True
        self.log(
            "symbols " + " ".join(
                "%s=%d" % (k, int(v))
                for k, v in sorted(self.symbols_available.items())
            ) + " comm_ui=%d comm=%s" % (
                int(rc_comm_is_ui(self.comm)), self.comm))

    def _missing(self, key: str) -> None:
        if key not in self._missing_logged:
            self._missing_logged.add(key)
            self.log("symbol missing: %s (fail-closed fallback)" % key)

    def ui_process_ok(self) -> bool:
        return rc_comm_is_ui(self.comm)

    def spoof_active(self) -> bool:
        if not self.ui_process_ok():
            return False
        return self.flag_exists and not self.kill_exists

    # Interposed getters. When inactive they forward to the real getter or
    # fail closed (logged) if the real symbol is missing.
    def hook_get_rc_type(self) -> int:
        if self.spoof_active():
            return SPOOF_RC_TYPE
        if not self.symbols_available["get_type"]:
            self._missing("get_type")
            return FAIL_CLOSED["get_type"]
        return self.pm.get_rc_type()

    def hook_is_rc_type_valid(self) -> bool:
        if self.spoof_active():
            return bool(SPOOF_RC_TYPE_VALID)
        if not self.symbols_available["type_valid"]:
            self._missing("type_valid")
            return FAIL_CLOSED["type_valid"]
        return self.pm.is_rc_type_valid()

    def hook_is_standard_controller(self) -> bool:
        if self.spoof_active():
            return bool(SPOOF_IS_STANDARD)
        if not self.symbols_available["is_standard"]:
            self._missing("is_standard")
            return FAIL_CLOSED["is_standard"]
        return self.pm.is_standard_controller()

    def hook_get_rc_link_status(self) -> bool:
        if self.spoof_active():
            return bool(SPOOF_RC_LINK_STATUS)
        if not self.symbols_available["link_status"]:
            self._missing("link_status")
            return FAIL_CLOSED["link_status"]
        return self.link.get_rc_link_status()

    def hook_get_gfsk_state(self) -> int:
        if self.spoof_active():
            return SPOOF_GFSK_STATE
        if not self.symbols_available["gfsk_state"]:
            self._missing("gfsk_state")
            return FAIL_CLOSED["gfsk_state"]
        return self.gfsk.get_gfsk_state()

    def force_identity(self, now_ms: int) -> None:
        if now_ms - self._last_force_ms < 1000 and self._last_force_ms != 0:
            return
        self._last_force_ms = now_ms
        self.force_attempts += 1
        if (not self.symbols_available["rc_get_instance"]
                or not self.symbols_available["update_rc_info"]):
            self._missing("force_identity_symbols")
            return
        self.force_calls += 1
        self.last_force_result = self.pm.update_rc_info(SPOOF_RC_TYPE)

    def inject_stick(self, payload: bytes) -> int:
        if (not self.symbols_available["special_get_instance"]
                or not self.symbols_available["special_remote"]):
            self._missing("special_remote_symbols")
            self.inject_fail += 1
            self.inject_rets.append(-1)
            return -1
        ev = build_injection_event(payload)
        ret = self.special.special_remote_control_event(ev)
        self.inject_rets.append(ret)
        if ret == 0:
            self.inject_ok += 1
        else:
            self.inject_fail += 1
        return ret

    def tick(self, now_ms: int, state: RcState, link_ok: bool) -> None:
        self.log_symbols()
        if self.spoof_active():
            self.force_identity(now_ms)
            can_inject = self.bench_neutral or link_ok or self.g_injected
            if can_inject and now_ms - self.last_inject_ms >= 50:
                if self.bench_neutral:
                    payload = build_neutral_payload()
                    safe = True
                else:
                    payload = build_stick_payload(state)
                    safe = bool(state.failsafe) or not bool(state.armed)
                ret = self.inject_stick(payload)
                if ret == 0:
                    self.injected_frames.append(payload)
                self.last_inject_safe = safe
                if not self.injection_started_logged:
                    self.injection_started_logged = True
                    self.log("spoof injection started (%s, special_ret=%d)" % (
                        "bench-neutral-all1024" if self.bench_neutral else
                        "control-neutral-unarmed-or-failsafe" if safe else
                        "armed-live", ret))
                self.g_injected = True
                self.last_inject_ms = now_ms
        elif self.g_injected:
            zero = RcState(mode=state.mode)  # unarmed -> control-neutral 364
            payload = build_stick_payload(zero)
            ret = self.inject_stick(payload)
            if ret == 0:
                self.injected_frames.append(payload)
            self.neutral_after_disable += 1
            self.g_injected = False
            self.log("spoof disabled; sent control-neutral (ok=%d fail=%d "
                     "neutral=%d)" % (self.inject_ok, self.inject_fail,
                                      self.neutral_after_disable))


def manual_ui_gate(get_rc_type: Callable[[], int],
                   is_rc_type_valid: Callable[[], bool],
                   is_standard: Callable[[], bool],
                   get_link: Callable[[], bool],
                   get_gfsk: Callable[[], int]) -> bool:
    """MODEL ONLY of a plausible Manual/Custom gate from static findings.

    The exact stock predicate is not proven; simulator tests exercise this
    model as an observable proxy, not as proof of stock UI behaviour.
    """
    return (is_rc_type_valid()
            and get_rc_type() == RC_TYPE_RC171
            and not is_standard()
            and get_link()
            and get_gfsk() == SPOOF_GFSK_STATE)
