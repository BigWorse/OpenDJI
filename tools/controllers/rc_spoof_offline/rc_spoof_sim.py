"""Offline state simulator for the neo2-rc-spoof goggles UI/state spoof.

This is an offline, host-only model of the logic verified from local artifacts
(N3 01.00.1300 libapp_util.so sha256 25230c0a... and G3 01.00.1600
libapp_util.so sha256 afe182d6...).  It contains no vendor code and does not
open any device, socket, USB, ADB, RF or /dev file.

Two distinct universes are modelled on purpose:

* goggles UI / DUSS state (RCProductTypeManager, RCConnectionHandler,
  GfskManager, SpecialManager, SpoofLayer), and
* a separate radio/air relay stub that the UI spoof never touches.

The tests assert that fooling the first universe does not change the second.
"""

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Verified constants from static RE of N3 1300 libapp_util.so
# ---------------------------------------------------------------------------

# strstr table in RCProductTypeManager::getFpvRCInfoSync (order matters).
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

# RCProductType object category values observed in libapp_util.so:
# isMotionController == (category == 1), isJoyStickController == (category == 2),
# isStandardController == (category == 3).
PRODUCT_CATEGORY_MOTION = 1
PRODUCT_CATEGORY_JOYSTICK = 2
PRODUCT_CATEGORY_STANDARD = 3

# Stick mode bits: (*(u32 *)(payload + 9) >> 2) & 7, from gfsk_stick_fwd and
# SpecialManager::specialRemoteControl.
STICK_MODE_RC171 = 3    # RC3 path (helper gfsk_special_stick_fwd_171)
STICK_MODE_1695 = 4     # third/unknown helper (mode 4)
STICK_MODE_RC221 = 6    # Motion 3 path

# Values forced by the existing mod (mods/mods/neo2-rc-spoof/neo2_rc_spoof.c).
SPOOF_RC_TYPE = 6
SPOOF_RC_TYPE_VALID = 1
SPOOF_IS_STANDARD = 0
SPOOF_RC_LINK_STATUS = 1
SPOOF_GFSK_STATE = 4

# Event layout consumed by SpecialManager::specialRemoteControl:
#   event + 0x10: u32 payload length (must be 13)
#   event + 0x14: 13-byte payload
EVENT_LEN_OFFSET = 0x10
EVENT_PAYLOAD_OFFSET = 0x14


def rc_type_from_device_info(text: str) -> int:
    """Replicate getFpvRCInfoSync's substring matching (no signature check)."""
    for needle, rc_type in RC_TYPE_MATCH_TABLE:
        if needle in text:
            return rc_type
    return RC_TYPE_INVALID


@dataclass
class RcProductTypeManagerSim:
    """Model of RCProductTypeManager fields/behaviour (N3 1300 offsets).

    Offsets in real libapp_util.so:
      +0x12c last_type, +0x130 last_connected_type, +0x134 rc_type,
      +0x138 valid, +0x140 product_type*
    """

    rc_type: int = 0
    valid: bool = False
    last_type: int = 0
    last_connected_type: int = 0
    product_category: Optional[int] = None
    push_ok: bool = True
    callbacks: List[str] = field(default_factory=list)
    push_calls: int = 0
    product_updates: List[int] = field(default_factory=list)

    # -- raw field accessors (what non-interposed internal users could read) --
    def get_rc_type(self) -> int:
        return self.rc_type

    def is_rc_type_valid(self) -> bool:
        return self.valid

    def is_standard_controller(self) -> bool:
        return self.product_category == PRODUCT_CATEGORY_STANDARD

    def push_rc_info(self) -> bool:
        self.push_calls += 1
        if not self.push_ok:
            # pushRCInfo clears the valid flag on failure and returns -1001.
            self.valid = False
            return False
        return True

    def update_rc_product_type(self, rc_type: int) -> None:
        self.product_updates.append(rc_type)
        if rc_type == 0:
            self.product_category = None
        else:
            # The exact type -> product category factory mapping was not
            # needed to verify the gate logic, so leave it caller-controlled.
            self.product_category = getattr(self, "_category_by_type", {}).get(rc_type)

    def update_rc_info(self, rc_type: int) -> bool:
        """Replicate RCProductTypeManager::updateRCInfo(RC_TYPE)."""
        self.rc_type = rc_type
        self.valid = True
        if self.push_rc_info() is False:
            # Disassembly returns early here after pushRCInfo clears valid.
            return False
        self.update_rc_product_type(rc_type)
        for cb in self.callbacks:
            cb()  # type: ignore[operator]
        if rc_type != 0:
            self.last_connected_type = rc_type
        self.last_type = rc_type
        return True

    def on_rc_link_status_changed(self, up: bool) -> None:
        """Replicate RCProductTypeManager::onRCLinkStatusChanged."""
        if up:
            return
        self.valid = False
        self.last_type = 0
        self.update_rc_product_type(0)
        self.push_rc_info()
        for cb in self.callbacks:
            cb()  # type: ignore[operator]

    def get_fpv_rc_info_sync(self, device_info: str, link_status: bool,
                             standard_rc_own_flight_auth: bool = False) -> int:
        """Replicate getFpvRCInfoSync: match strstr, then gated updateRCInfo."""
        matched = rc_type_from_device_info(device_info)
        # 1f544c: skip only if current type != 0 AND valid != 0.
        if not (self.rc_type != 0 and self.valid):
            # 1f545c: requires RCConnectionHandler::getRcLinkStatus() == true.
            if link_status:
                # 1f5468: skip if isStandardRcOwnFlightAuth() is true.
                if not standard_rc_own_flight_auth:
                    self.update_rc_info(matched)
        return matched


class RCConnectionHandlerSim:
    """Model of RCConnectionHandler link-status state machine.

    getRcLinkStatus() returns (state == 1); state 0/2/3 are non-connected or
    transitional states seen in setRCLinkStatus().
    """

    def __init__(self) -> None:
        self.state = 0
        self.link_callbacks: List[Callable[[bool], None]] = []

    def get_rc_link_status(self) -> bool:
        return self.state == 1

    def set_rc_link_status(self, up: bool) -> None:
        old = self.state
        if self.state in (0, 2, 3):
            self.state = 1 if up else 3
        elif self.state == 1 and not up:
            self.state = 2
        if self.state != old:
            for cb in self.link_callbacks:
                cb(bool(up))


class GfskManagerSim:
    """Model of GfskManager::getGfskState() (raw byte at this+0x10).

    The meaning of state 4 is not established from the local artifact; this
    class only models that the getter returns the raw byte.
    """

    def __init__(self, state: int = 0) -> None:
        self.state = state & 0xff

    def get_gfsk_state(self) -> int:
        return self.state


class SpecialManagerSim:
    """Model of SpecialManager::specialRemoteControl (N3 1300 0x20b4e0).

    It checks audience mode, requires len == 13 at event+0x10, reads payload
    at event+0x14, extracts stick mode bits from payload+9, calls the
    interposed RCProductTypeManager getters and branches on RC type.  The
    duss_event header cmd_id/cmd_set fields are not read by this function.
    """

    def __init__(self, get_rc_type: Callable[[], int],
                 is_rc_type_valid: Callable[[], bool],
                 audience: bool = False) -> None:
        self.get_rc_type = get_rc_type
        self.is_rc_type_valid = is_rc_type_valid
        self.audience = audience
        self.pushed = 0
        self.packed_flight_record = 0
        self.gimbal_visible = 0
        self.seen_mode: Optional[int] = None
        self.last_payload: Optional[bytes] = None

    def special_remote_control(self, payload: bytes, length: Optional[int] = None,
                               cmd_id: int = 2, cmd_set: int = 0,
                               client: object = None, third: object = None) -> int:
        del client, third, cmd_id, cmd_set  # verified ignored by the callee
        if self.audience:
            return -1001
        if length is None:
            length = len(payload)
        if length != 13:
            return -1001
        if len(payload) < 13:
            return -1001
        payload = bytes(payload[:13])
        w8 = int.from_bytes(payload[9:13], "little")
        mode = (w8 >> 2) & 7
        self.seen_mode = mode
        self.last_payload = payload
        rc_type = self.get_rc_type()
        if rc_type == 6:
            # Type 6 / rc171 branch (0x20b78c): requires valid before pushing.
            if self.is_rc_type_valid():
                self.pushed += 1
                self.packed_flight_record += 1
            return 0
        if rc_type == 5:
            # Type 5 / rc221 branch (0x20b72c).
            if self.is_rc_type_valid():
                self.pushed += 1
            return 0
        if rc_type in (1, 2, 4):
            if rc_type == 2:
                self.gimbal_visible += 1
            if self.is_rc_type_valid():
                self.pushed += 1
                if rc_type == 1:
                    self.packed_flight_record += 1
            return 0
        return 0


# ---------------------------------------------------------------------------
# Pure stick payload helpers (mirror mods/neo2-rc-spoof/rc_core.c)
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
    mode: int = 0          # RC_MODE_NORMAL=0, SPORT=1, MANUAL=2
    arm_switch: int = 0
    armed: int = 0
    failsafe: int = 0
    valid: int = 0
    buttons: int = 0


def build_stick_payload(state: RcState) -> bytes:
    ch0 = axis_to_11bit_centered(state.roll) & 0x7ff
    ch1 = axis_to_11bit_centered(state.pitch) & 0x7ff
    ch2 = axis_to_11bit_throttle(state.throttle) & 0x7ff
    ch3 = axis_to_11bit_centered(state.yaw) & 0x7ff
    ch4 = 1024 & 0x7ff
    v = ch0 | (ch1 << 11) | (ch2 << 22) | (ch3 << 33) | (ch4 << 44)
    out = bytearray(13)
    for i in range(8):
        out[1 + i] = (v >> (8 * i)) & 0xff
    out[0] = 0
    out[9] = (STICK_MODE_RC171 & 7) << 2  # 0x0c
    out[10] = 0
    out[11] = 0
    out[12] = 0
    return bytes(out)


def build_neutral_payload() -> bytes:
    return build_stick_payload(RcState(throttle=0.5))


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

    It deliberately has no peer/auth check, mirroring the static finding, and
    it is a separate component from the UI spoof layer.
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
            # Every call: 0x0102 to 0x1c06, then 0x0102 to 0x1c00.
            self.events.append(ForwardedEvent("0x1c06", 1, 2, msg))
            self.events.append(ForwardedEvent("0x1c00", 1, 2, msg))
            # 0x0605 on change/record edge (simplified edge detection).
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
# Radio / air relay stub: explicitly separate from the UI spoof
# ---------------------------------------------------------------------------

class RadioAirRelaySim:
    """Deliberately inert model of the aircraft/radio world.

    UI/state spoof operations never receive a reference to this object, so the
    simulator can assert that none of them alter radio state or deliver air
    commands.  This encodes the adversarial claim: UI spoof does not prove or
    implement the RF link/air relay.
    """

    def __init__(self) -> None:
        self.radio_powered = False
        self.paired_peer_sn: Optional[str] = None
        self.rf_link_up = False
        self.tx_frames_sent = 0
        self.air_commands: List[Tuple[int, int, bytes]] = []

    def snapshot(self) -> Tuple[bool, Optional[str], bool, int, int]:
        return (self.radio_powered, self.paired_peer_sn, self.rf_link_up,
                self.tx_frames_sent, len(self.air_commands))

    def real_air_command(self, cmd_set: int, cmd_id: int, payload: bytes) -> bool:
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
                 special: SpecialManagerSim) -> None:
        self.pm = pm
        self.link = link
        self.gfsk = gfsk
        self.special = special
        self.flag_exists = False       # /data/local/tmp/odji/neo2-rc-spoof-spoof
        self.kill_exists = False       # /data/local/tmp/odji/rc-kill
        self._last_force_ms = 0
        self.g_injected = False
        self.last_inject_ms = 0
        self.injected_frames: List[bytes] = []
        self.neutral_after_disable = 0
        self.last_force_result: Optional[bool] = None
        self.force_attempts = 0

    def spoof_active(self) -> bool:
        return self.flag_exists and not self.kill_exists

    # Interposed getters. When inactive they forward to the real getter.
    def hook_get_rc_type(self) -> int:
        return SPOOF_RC_TYPE if self.spoof_active() else self.pm.get_rc_type()

    def hook_is_rc_type_valid(self) -> bool:
        return bool(SPOOF_RC_TYPE_VALID) if self.spoof_active() \
            else self.pm.is_rc_type_valid()

    def hook_is_standard_controller(self) -> bool:
        return bool(SPOOF_IS_STANDARD) if self.spoof_active() \
            else self.pm.is_standard_controller()

    def hook_get_rc_link_status(self) -> bool:
        return bool(SPOOF_RC_LINK_STATUS) if self.spoof_active() \
            else self.link.get_rc_link_status()

    def hook_get_gfsk_state(self) -> int:
        return SPOOF_GFSK_STATE if self.spoof_active() \
            else self.gfsk.get_gfsk_state()

    def force_identity(self, now_ms: int) -> None:
        if now_ms - self._last_force_ms < 1000 and self._last_force_ms != 0:
            return
        self._last_force_ms = now_ms
        self.force_attempts += 1
        self.last_force_result = self.pm.update_rc_info(SPOOF_RC_TYPE)

    def inject_stick(self, payload: bytes) -> int:
        # Event header is zeroed except cmd_id low byte = 2; no cmd_set is set.
        # specialRemoteControl ignores the header cmd_id/cmd_set anyway.
        return self.special.special_remote_control(payload, length=13,
                                                   cmd_id=2, cmd_set=0)

    def tick(self, now_ms: int, state: RcState, link_ok: bool) -> None:
        if self.spoof_active():
            self.force_identity(now_ms)
            if (link_ok or self.g_injected) and now_ms - self.last_inject_ms >= 50:
                payload = build_stick_payload(state)
                if self.inject_stick(payload) == 0:
                    self.injected_frames.append(payload)
                self.g_injected = True
                self.last_inject_ms = now_ms
        elif self.g_injected:
            # Worker builds payload from zeroed state with throttle low and
            # sends one neutral frame, then stops injecting.
            zero = RcState(mode=state.mode)
            payload = build_stick_payload(zero)
            if self.inject_stick(payload) == 0:
                self.injected_frames.append(payload)
            self.neutral_after_disable += 1
            self.g_injected = False


def manual_ui_gate(get_rc_type: Callable[[], int],
                   is_rc_type_valid: Callable[[], bool],
                   is_standard: Callable[[], bool],
                   get_link: Callable[[], bool],
                   get_gfsk: Callable[[], int]) -> bool:
    """Conservative model of the Manual/Custom UI gate from static findings.

    This mirrors the documented gate ingredients (DeviceRCInfo.Valid, RC3
    type 6, non-standard category, link status, gfsk state == 4).  The exact
    UI predicate is not fully proven, so tests use it as an observable-model
    gate, not as proof of what the stock UI does.
    """
    return (is_rc_type_valid()
            and get_rc_type() == RC_TYPE_RC171
            and not is_standard()
            and get_link()
            and get_gfsk() == SPOOF_GFSK_STATE)
