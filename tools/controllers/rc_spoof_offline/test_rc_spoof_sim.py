"""Offline adversarial tests for goggles UI/state spoof logic.

Run with: python3 -m unittest -v test_rc_spoof_sim.py
No NDK, no hardware, no device paths. The simulator is a logic model, not
proof of stock UI behaviour or on-device/air-relay results.
"""

import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from rc_spoof_sim import (
    EVENT_LEN_OFFSET,
    EVENT_PAYLOAD_OFFSET,
    EVENT_SIZE,
    FAIL_CLOSED,
    GfskAgentSim,
    GfskManagerSim,
    PRODUCT_CATEGORY_STANDARD,
    RC_TYPE_INVALID,
    RC_TYPE_MATCH_TABLE,
    RC_TYPE_RC171,
    RC_TYPE_RC221,
    RCConnectionHandlerSim,
    RadioAirRelaySim,
    RcProductTypeManagerSim,
    RcState,
    SPOOF_GFSK_STATE,
    SPOOF_IS_STANDARD,
    SPOOF_RC_LINK_STATUS,
    SPOOF_RC_TYPE,
    SPOOF_RC_TYPE_VALID,
    STICK_MODE_1695,
    STICK_MODE_RC171,
    STICK_MODE_RC221,
    SpecialManagerSim,
    SpoofLayerSim,
    axis_to_11bit_centered,
    axis_to_11bit_throttle,
    build_control_neutral_payload,
    build_injection_event,
    build_neutral_payload,
    build_stick_payload,
    decode_channels_11bit,
    extract_stick_mode,
    manual_ui_gate,
    rc_comm_is_ui,
    rc_type_from_device_info,
)

GOLDEN_NEUTRAL = bytes([
    0x00, 0x00, 0x04, 0x20, 0x00, 0x01, 0x08, 0x40,
    0x00, 0x0c, 0x00, 0x00, 0x00,
])
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def make_stack(with_radio=False, link_setter=True, **special_kwargs):
    pm = RcProductTypeManagerSim()
    link = RCConnectionHandlerSim()
    gfsk = GfskManagerSim()
    if link_setter:
        link.link_callbacks.append(pm.on_rc_link_status_changed)
    special = SpecialManagerSim(pm.get_rc_type, pm.is_rc_type_valid,
                                link_setter=lambda up: link.set_rc_link_status(up),
                                **special_kwargs)
    radio = RadioAirRelaySim() if with_radio else None
    spoof = SpoofLayerSim(pm, link, gfsk, special, radio=radio)
    # specialRemoteControl calls interposed getters through PLT.
    special.get_rc_type = spoof.hook_get_rc_type
    special.is_rc_type_valid = spoof.hook_is_rc_type_valid
    return pm, link, gfsk, special, spoof, radio


class TestIdentityStrstr(unittest.TestCase):
    def test_table_order_and_matches(self):
        for needle, rc_type in RC_TYPE_MATCH_TABLE:
            self.assertEqual(
                rc_type_from_device_info("PREFIX " + needle + " SUFFIX"),
                rc_type)
        self.assertEqual(rc_type_from_device_info("NAVI rc221 20240812|110759"), 5)
        self.assertEqual(rc_type_from_device_info("NAVI rc171 20250101|000000"), 6)

    def test_substring_case_and_ambiguity(self):
        self.assertEqual(rc_type_from_device_info("xrc171y"), RC_TYPE_RC171)
        self.assertEqual(rc_type_from_device_info("RC171"), RC_TYPE_INVALID)
        self.assertEqual(rc_type_from_device_info("rc171 rc221"), RC_TYPE_RC221)

    def test_get_fpv_rc_info_sync_gates(self):
        pm = RcProductTypeManagerSim()
        self.assertEqual(pm.get_fpv_rc_info_sync("rc171", link_status=False), 6)
        self.assertEqual(pm.get_rc_type(), 0)
        self.assertFalse(pm.is_rc_type_valid())
        self.assertEqual(pm.get_fpv_rc_info_sync("rc171", link_status=True,
                                                 standard_rc_own_flight_auth=True), 6)
        self.assertEqual(pm.get_rc_type(), 0)
        pm.get_fpv_rc_info_sync("rc171", link_status=True)
        self.assertEqual(pm.get_rc_type(), 6)
        self.assertTrue(pm.is_rc_type_valid())
        self.assertEqual(pm.last_type, 6)
        self.assertEqual(pm.last_connected_type, 6)

    def test_get_fpv_rc_info_sync_skips_and_link_loss_clears(self):
        pm = RcProductTypeManagerSim(rc_type=5, valid=True,
                                     last_connected_type=5)
        pm.get_fpv_rc_info_sync("rc171", link_status=False)
        self.assertEqual(pm.get_rc_type(), 5)
        self.assertTrue(pm.is_rc_type_valid())
        pm.on_rc_link_status_changed(False)
        self.assertFalse(pm.is_rc_type_valid())
        self.assertEqual(pm.last_type, 0)
        self.assertEqual(pm.last_connected_type, 5)  # [0x130] not cleared
        self.assertIsNone(pm.product_category)


class TestUpdateRCInfoAndGetters(unittest.TestCase):
    def test_update_rc_info_sets_fields_callbacks_and_product(self):
        seen = []
        pm = RcProductTypeManagerSim(category_by_type={6: 1})

        def cb():
            seen.append((pm.get_rc_type(), pm.is_rc_type_valid()))

        pm.callbacks.append(cb)
        self.assertTrue(pm.update_rc_info(6))
        self.assertEqual(pm.get_rc_type(), 6)
        self.assertTrue(pm.is_rc_type_valid())
        self.assertEqual(seen, [(6, True)])
        self.assertEqual(pm.product_updates, [6])
        self.assertEqual(pm.product_category, 1)

    def test_push_failure_inconsistency(self):
        pm = RcProductTypeManagerSim(push_ok=False)
        self.assertFalse(pm.update_rc_info(6))
        self.assertEqual(pm.get_rc_type(), 6)
        self.assertFalse(pm.is_rc_type_valid())
        self.assertEqual(pm.product_updates, [])
        self.assertIsNone(pm.product_category)

    def test_is_standard_controller_category(self):
        pm = RcProductTypeManagerSim()
        self.assertFalse(pm.is_standard_controller())
        pm.product_category = PRODUCT_CATEGORY_STANDARD
        self.assertTrue(pm.is_standard_controller())
        pm.product_category = 1
        self.assertFalse(pm.is_standard_controller())

    def test_link_status_state_machine_callback(self):
        link = RCConnectionHandlerSim()
        pm = RcProductTypeManagerSim(rc_type=5, valid=True)
        link.link_callbacks.append(pm.on_rc_link_status_changed)
        self.assertFalse(link.get_rc_link_status())
        link.set_rc_link_status(True)
        self.assertTrue(link.get_rc_link_status())
        self.assertEqual(link.state, 1)
        link.set_rc_link_status(False)
        self.assertFalse(link.get_rc_link_status())
        self.assertEqual(link.state, 2)
        self.assertEqual(link.set_calls, [True, False])
        self.assertFalse(pm.is_rc_type_valid())
        self.assertEqual(pm.get_rc_type(), 5)  # type field not cleared by callback

    def test_gfsk_state_raw_byte_and_spoof_does_not_mutate_real(self):
        self.assertEqual(GfskManagerSim(state=0x1ff).get_gfsk_state(), 0xff)
        pm, link, gfsk, special, spoof, _ = make_stack()
        gfsk.state = 7
        spoof.flag_exists = True
        self.assertEqual(spoof.hook_get_gfsk_state(), SPOOF_GFSK_STATE)
        self.assertEqual(gfsk.get_gfsk_state(), 7)  # real state untouched
        spoof.flag_exists = False
        self.assertEqual(spoof.hook_get_gfsk_state(), 7)


class TestSpoofRulesAndFallback(unittest.TestCase):
    def test_hooks_forward_when_inactive(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        pm.rc_type = RC_TYPE_RC221
        pm.valid = True
        pm.product_category = PRODUCT_CATEGORY_STANDARD
        link.state = 0
        gfsk.state = 7
        self.assertEqual(spoof.hook_get_rc_type(), 5)
        self.assertTrue(spoof.hook_is_rc_type_valid())
        self.assertTrue(spoof.hook_is_standard_controller())
        self.assertFalse(spoof.hook_get_rc_link_status())
        self.assertEqual(spoof.hook_get_gfsk_state(), 7)

    def test_hooks_spoof_only_when_flag_and_not_kill(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        spoof.flag_exists = True
        self.assertEqual(spoof.hook_get_rc_type(), SPOOF_RC_TYPE)
        self.assertEqual(spoof.hook_is_rc_type_valid(), bool(SPOOF_RC_TYPE_VALID))
        self.assertEqual(spoof.hook_is_standard_controller(), bool(SPOOF_IS_STANDARD))
        self.assertEqual(spoof.hook_get_rc_link_status(), bool(SPOOF_RC_LINK_STATUS))
        self.assertEqual(spoof.hook_get_gfsk_state(), SPOOF_GFSK_STATE)
        spoof.kill_exists = True
        self.assertEqual(spoof.hook_get_rc_type(), 0)
        self.assertFalse(spoof.hook_is_rc_type_valid())
        self.assertFalse(spoof.hook_is_standard_controller())
        self.assertFalse(spoof.hook_get_rc_link_status())
        self.assertEqual(spoof.hook_get_gfsk_state(), 0)

    def test_process_gate_blocks_non_ui_processes(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        pm.rc_type = 5
        pm.valid = True
        link.state = 1
        gfsk.state = 7
        spoof.flag_exists = True
        spoof.comm = "dji_sys"
        self.assertFalse(spoof.spoof_active())
        self.assertEqual(spoof.hook_get_rc_type(), 5)
        self.assertTrue(spoof.hook_is_rc_type_valid())
        self.assertTrue(spoof.hook_get_rc_link_status())
        self.assertEqual(spoof.hook_get_gfsk_state(), 7)
        spoof.tick(100, RcState(roll=1.0), link_ok=True)
        self.assertEqual(spoof.injected_frames, [])
        self.assertEqual(spoof.force_calls, 0)
        self.assertTrue(rc_comm_is_ui("dji_glasses"))
        self.assertFalse(rc_comm_is_ui("dji_sys"))
        self.assertFalse(rc_comm_is_ui(""))

    def test_missing_real_symbols_fail_closed_and_logged_once(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        for key in ("get_type", "type_valid", "is_standard",
                    "link_status", "gfsk_state"):
            spoof.symbols_available[key] = False
        self.assertEqual(spoof.hook_get_rc_type(), FAIL_CLOSED["get_type"])
        self.assertEqual(spoof.hook_get_rc_type(), FAIL_CLOSED["get_type"])
        self.assertEqual(spoof.hook_is_rc_type_valid(), FAIL_CLOSED["type_valid"])
        self.assertEqual(spoof.hook_is_standard_controller(), FAIL_CLOSED["is_standard"])
        self.assertTrue(spoof.hook_is_standard_controller())
        self.assertEqual(spoof.hook_get_rc_link_status(), FAIL_CLOSED["link_status"])
        self.assertEqual(spoof.hook_get_gfsk_state(), FAIL_CLOSED["gfsk_state"])
        missing_logs = [m for m in spoof.logs if m.startswith("symbol missing:")]
        self.assertEqual(len(missing_logs), 5)
        # Active spoof still returns forced values even if real symbols missing.
        spoof.flag_exists = True
        self.assertEqual(spoof.hook_get_rc_type(), 6)
        self.assertTrue(spoof.hook_is_rc_type_valid())

    def test_symbol_resolution_log_documents_all_symbols_and_comm(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        spoof.log_symbols()
        spoof.log_symbols()
        logs = [m for m in spoof.logs if m.startswith("symbols ")]
        self.assertEqual(len(logs), 1)
        for key in ("get_type", "type_valid", "is_standard", "link_status",
                    "gfsk_state", "update_rc_info", "special_remote"):
            self.assertIn(key, logs[0])
        self.assertIn("comm_ui=1", logs[0])

    def test_flag_created_after_start_and_kill_without_prior_injection(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        spoof.tick(100, RcState(armed=1, throttle=0.5), link_ok=True)
        self.assertEqual(len(spoof.injected_frames), 0)
        self.assertFalse(spoof.g_injected)
        spoof.flag_exists = True
        spoof.tick(200, RcState(armed=1, throttle=0.5), link_ok=True)
        self.assertEqual(len(spoof.injected_frames), 1)
        self.assertTrue(spoof.g_injected)
        # Kill before any injection must not emit a neutral frame.
        pm2, link2, gfsk2, special2, spoof2, _ = make_stack()
        spoof2.kill_exists = True
        spoof2.tick(100, RcState(armed=1, throttle=0.5), link_ok=True)
        self.assertEqual(spoof2.injected_frames, [])
        self.assertEqual(spoof2.neutral_after_disable, 0)

    def test_disable_sends_one_control_neutral_then_stops(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        spoof.flag_exists = True
        state = RcState(throttle=0.5, armed=1)
        spoof.tick(100, state, link_ok=True)
        self.assertEqual(len(spoof.injected_frames), 1)
        self.assertEqual(spoof.injected_frames[0], GOLDEN_NEUTRAL)
        state = RcState(roll=1.0, throttle=0.0, yaw=-1.0, armed=1)
        spoof.kill_exists = True
        spoof.tick(200, state, link_ok=True)
        self.assertEqual(spoof.neutral_after_disable, 1)
        self.assertEqual(len(spoof.injected_frames), 2)
        disable_frame = spoof.injected_frames[1]
        ch = decode_channels_11bit(disable_frame)
        self.assertEqual(ch[0:2], [1024, 1024])
        self.assertEqual(ch[2], 364)
        self.assertEqual(ch[3], 1024)
        self.assertEqual(ch[4], 1024)
        self.assertEqual(extract_stick_mode(disable_frame), STICK_MODE_RC171)
        spoof.tick(300, state, link_ok=True)
        self.assertEqual(len(spoof.injected_frames), 2)

    def test_arm_gate_prevents_unarmed_motion_injection(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        spoof.flag_exists = True
        hot_unarmed = RcState(roll=1.0, pitch=-1.0, throttle=1.0, yaw=1.0,
                              armed=0)
        spoof.tick(100, hot_unarmed, link_ok=True)
        self.assertEqual(len(spoof.injected_frames), 1)
        frame = spoof.injected_frames[0]
        self.assertEqual(decode_channels_11bit(frame), [1024, 1024, 364, 1024, 1024])
        self.assertTrue(spoof.last_inject_safe)
        # Armed live values pass through.
        hot_armed = RcState(roll=1.0, pitch=-1.0, throttle=1.0, yaw=1.0,
                            armed=1)
        spoof.tick(200, hot_armed, link_ok=True)
        frame2 = spoof.injected_frames[-1]
        self.assertEqual(decode_channels_11bit(frame2)[0], 1684)
        self.assertEqual(decode_channels_11bit(frame2)[2], 1684)
        self.assertFalse(spoof.last_inject_safe)
        # Failsafe overrides armed.
        fs = RcState(roll=1.0, throttle=1.0, armed=1, failsafe=1)
        spoof.tick(300, fs, link_ok=True)
        self.assertEqual(decode_channels_11bit(spoof.injected_frames[-1]),
                         [1024, 1024, 364, 1024, 1024])
        self.assertTrue(spoof.last_inject_safe)

    def test_failsafe_link_loss_before_and_after_injection(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        spoof.flag_exists = True
        spoof.tick(100, RcState(armed=1, throttle=0.5), link_ok=False)
        self.assertEqual(spoof.injected_frames, [])  # no HID, not started
        self.assertFalse(spoof.g_injected)
        spoof.tick(200, RcState(armed=1, throttle=0.5), link_ok=True)
        self.assertTrue(spoof.g_injected)
        spoof.tick(300, RcState(), link_ok=False)
        self.assertTrue(spoof.g_injected)
        self.assertEqual(decode_channels_11bit(spoof.injected_frames[-1])[0:4],
                         [1024, 1024, 364, 1024])

    def test_bench_neutral_flag_injects_golden_without_hid(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        spoof.flag_exists = True
        spoof.bench_neutral = True
        spoof.tick(100, RcState(), link_ok=False)
        self.assertEqual(len(spoof.injected_frames), 1)
        self.assertEqual(spoof.injected_frames[0], GOLDEN_NEUTRAL)
        self.assertTrue(any("bench-neutral-all1024" in m for m in spoof.logs))
        spoof.kill_exists = True
        spoof.tick(200, RcState(), link_ok=False)
        self.assertEqual(decode_channels_11bit(spoof.injected_frames[-1])[2], 364)
        self.assertEqual(spoof.neutral_after_disable, 1)

    def test_force_identity_persists_after_spoof_disabled(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        pm.get_fpv_rc_info_sync("rc221", link_status=True)
        self.assertEqual(pm.get_rc_type(), 5)
        spoof.flag_exists = True
        spoof.force_identity(1000)
        self.assertEqual(pm.get_rc_type(), 6)
        self.assertTrue(pm.is_rc_type_valid())
        spoof.flag_exists = False
        self.assertEqual(spoof.hook_get_rc_type(), 6)
        pm.get_fpv_rc_info_sync("rc221", link_status=True)
        self.assertEqual(pm.get_rc_type(), 6)

    def test_force_identity_push_failure_masks_invalid_internal_state(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        pm.push_ok = False
        spoof.flag_exists = True
        spoof.force_identity(1000)
        self.assertEqual(pm.get_rc_type(), 6)
        self.assertFalse(pm.is_rc_type_valid())
        self.assertIsNone(pm.product_category)
        self.assertEqual(spoof.hook_get_rc_type(), 6)
        self.assertTrue(spoof.hook_is_rc_type_valid())

    def test_missing_update_or_special_symbols_logged(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        spoof.flag_exists = True
        spoof.symbols_available["update_rc_info"] = False
        spoof.symbols_available["special_remote"] = False
        spoof.force_identity(100)
        self.assertIsNone(spoof.last_force_result)
        self.assertEqual(spoof.force_calls, 0)
        self.assertEqual(spoof.inject_stick(GOLDEN_NEUTRAL), -1)
        self.assertEqual(spoof.inject_fail, 1)
        self.assertTrue(any("force_identity_symbols" in m for m in spoof.logs))
        self.assertTrue(any("special_remote_symbols" in m for m in spoof.logs))


class TestSpecialManagerAndPayload(unittest.TestCase):
    def test_golden_neutral_payload_and_mode_bits(self):
        self.assertEqual(build_neutral_payload(), GOLDEN_NEUTRAL)
        self.assertEqual(build_stick_payload(RcState(throttle=0.5, armed=1)),
                         GOLDEN_NEUTRAL)
        self.assertEqual(extract_stick_mode(GOLDEN_NEUTRAL), STICK_MODE_RC171)
        self.assertEqual(GOLDEN_NEUTRAL[9], 0x0c)
        self.assertEqual(decode_channels_11bit(GOLDEN_NEUTRAL), [1024] * 5)
        self.assertEqual(axis_to_11bit_centered(1.0), 1684)
        self.assertEqual(axis_to_11bit_centered(-1.0), 364)
        self.assertEqual(axis_to_11bit_throttle(0.0), 364)
        self.assertEqual(axis_to_11bit_throttle(1.0), 1684)

    def test_unarmed_payload_gate_and_control_neutral(self):
        hot = RcState(roll=1.0, pitch=-1.0, throttle=1.0, yaw=1.0, armed=0)
        self.assertEqual(build_stick_payload(hot),
                         build_control_neutral_payload())
        self.assertEqual(decode_channels_11bit(build_stick_payload(hot)),
                         [1024, 1024, 364, 1024, 1024])
        hot.armed = 1
        self.assertEqual(decode_channels_11bit(build_stick_payload(hot))[2], 1684)
        hot.armed = 1
        hot.failsafe = 1
        self.assertEqual(decode_channels_11bit(build_stick_payload(hot))[2], 364)

    def test_sb_mode_and_buttons_are_not_encoded_in_payload(self):
        normal = build_stick_payload(RcState(throttle=0.5, armed=1, mode=0))
        manual = build_stick_payload(RcState(throttle=0.5, armed=1, mode=2,
                                             arm_switch=1, buttons=0xffffffff))
        self.assertEqual(normal, manual)
        self.assertEqual(manual[10:13], b"\x00\x00\x00")

    def test_special_remote_control_gates(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        pm.update_rc_info(6)
        self.assertEqual(special.special_remote_control(GOLDEN_NEUTRAL, length=12), -1001)
        self.assertEqual(special.special_remote_control(GOLDEN_NEUTRAL, length=14), -1001)
        special.audience = True
        self.assertEqual(special.special_remote_control(GOLDEN_NEUTRAL), -1001)
        special.audience = False
        self.assertEqual(special.pushed, 0)
        self.assertEqual(special.special_remote_control(GOLDEN_NEUTRAL), 0)
        self.assertEqual(special.pushed, 1)
        self.assertEqual(special.packed_flight_record, 1)
        self.assertEqual(special.seen_mode, 3)

    def test_special_remote_control_uses_interposed_getters(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        special.get_rc_type = spoof.hook_get_rc_type
        special.is_rc_type_valid = spoof.hook_is_rc_type_valid
        spoof.flag_exists = True
        self.assertEqual(pm.get_rc_type(), 0)
        self.assertFalse(pm.is_rc_type_valid())
        self.assertEqual(spoof.inject_stick(GOLDEN_NEUTRAL), 0)
        self.assertEqual(special.pushed, 1)
        spoof.flag_exists = False
        self.assertEqual(spoof.inject_stick(GOLDEN_NEUTRAL), 0)
        self.assertEqual(special.pushed, 1)

    def _special_for_type(self, rc_type, valid=True, **kwargs):
        sp = SpecialManagerSim(lambda: rc_type, lambda: valid, **kwargs)
        return sp

    def test_type_branches_1_2_3_4_5_6(self):
        # type 1: valid -> push + pack; invalid -> neither (gimbal check only)
        sp1 = self._special_for_type(1, valid=True)
        sp1.special_remote_control(GOLDEN_NEUTRAL)
        self.assertEqual((sp1.pushed, sp1.packed_flight_record), (1, 1))
        sp1b = self._special_for_type(1, valid=False)
        sp1b.special_remote_control(GOLDEN_NEUTRAL)
        self.assertEqual((sp1b.pushed, sp1b.packed_flight_record), (0, 0))

        # type 2: no push/valid requirement; gimbal only if condition and locked
        sp2 = self._special_for_type(2, valid=True, gimbal_locked=False)
        sp2.special_remote_control(GOLDEN_NEUTRAL)
        self.assertEqual(sp2.pushed, 0)
        self.assertEqual(sp2.gimbal_visible, 0)
        sp2_locked = self._special_for_type(2, valid=True, gimbal_locked=True)
        sp2_locked.special_remote_control(GOLDEN_NEUTRAL)
        # initial stored channel4 is 0 -> condition true on first frame.
        self.assertEqual(sp2_locked.pushed, 0)
        self.assertEqual(sp2_locked.gimbal_visible, 1)
        sp2_locked.special_remote_control(GOLDEN_NEUTRAL)
        self.assertEqual(sp2_locked.gimbal_visible, 1)  # no change -> no call

        # type 3: invalid-type log path, no push
        sp3 = self._special_for_type(3, valid=True)
        sp3.special_remote_control(GOLDEN_NEUTRAL)
        self.assertEqual(sp3.pushed, 0)
        self.assertEqual(sp3.invalid_type_logs, 1)

        # type 4: valid -> push only (no pack)
        sp4 = self._special_for_type(4, valid=True)
        sp4.special_remote_control(GOLDEN_NEUTRAL)
        self.assertEqual((sp4.pushed, sp4.packed_flight_record), (1, 0))

        # type 5: counter-limited push with valid + handleRadioPacketERP always
        sp5 = self._special_for_type(5, valid=True)
        for _ in range(5):
            sp5.special_remote_control(GOLDEN_NEUTRAL)
        self.assertEqual(sp5.type5_calls, 5)
        self.assertEqual(sp5.handle_radio_packet_erp, 5)
        self.assertLess(sp5.pushed, 5)
        self.assertGreaterEqual(sp5.pushed, 1)
        self.assertEqual(sp5.packed_flight_record, 0)

        # type 6: gimbal check + valid -> push + pack
        sp6 = self._special_for_type(6, valid=True)
        sp6.special_remote_control(GOLDEN_NEUTRAL)
        sp6.special_remote_control(GOLDEN_NEUTRAL)  # same ch4: no gimbal again
        self.assertEqual(sp6.gimbal_visible, 1)
        self.assertEqual((sp6.pushed, sp6.packed_flight_record), (2, 2))
        sp6_invalid = self._special_for_type(6, valid=False)
        sp6_invalid.special_remote_control(GOLDEN_NEUTRAL)
        self.assertEqual((sp6_invalid.pushed, sp6_invalid.packed_flight_record), (0, 0))

    def test_gimbal_callback_and_mode_change_side_effects(self):
        pm, link, gfsk, special, spoof, _ = make_stack(
            has_callbacks_70=True, has_callbacks_88=True,
            has_callbacks_a0=True)
        pm.update_rc_info(6)
        link.set_rc_link_status(True)
        # First injection from constructor 0xff -> mode 3: no link clear.
        special.special_remote_control(GOLDEN_NEUTRAL)
        self.assertEqual(special.link_status_clears, 0)
        self.assertEqual(link.get_rc_link_status(), True)
        self.assertEqual(special.callback_calls,
                         {"70": 1, "88": 1, "a0": 1})
        # Same mode again: no link clear.
        special.special_remote_control(GOLDEN_NEUTRAL)
        self.assertEqual(special.link_status_clears, 0)
        # Change mode 3 -> 6: calls setRCLinkStatus(false), clearing internal
        # type valid/product via callback while hooks are inactive here.
        mode6 = bytearray(GOLDEN_NEUTRAL)
        mode6[9] = (STICK_MODE_RC221 & 7) << 2
        special.special_remote_control(bytes(mode6))
        self.assertEqual(special.link_status_clears, 1)
        self.assertEqual(link.set_calls[-1], False)
        self.assertFalse(pm.is_rc_type_valid())
        self.assertEqual(pm.product_updates[-1], 0)
        self.assertEqual(special.callback_calls["70"], 3)

    def test_mode_change_from_real_mode_and_hook_mask(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        link.set_rc_link_status(True)
        pm.update_rc_info(5)
        # Simulate a real Motion 3 mode-6 frame having set SpecialManager mode.
        mode6 = bytearray(GOLDEN_NEUTRAL)
        mode6[9] = (STICK_MODE_RC221 & 7) << 2
        special.special_remote_control(bytes(mode6))
        self.assertEqual(special.previous_mode, 6)
        # Now spoof active injects mode 3: triggers one link-status clear.
        spoof.flag_exists = True
        spoof.inject_stick(GOLDEN_NEUTRAL)
        self.assertEqual(special.link_status_clears, 1)
        # Internal state cleared, but active getters still claim type6/valid1.
        self.assertFalse(pm.is_rc_type_valid())
        self.assertEqual(spoof.hook_get_rc_type(), 6)
        self.assertTrue(spoof.hook_is_rc_type_valid())
        # Next mode-3 frame does not clear again.
        spoof.inject_stick(GOLDEN_NEUTRAL)
        self.assertEqual(special.link_status_clears, 1)

    def test_invalid_event_length_or_audience_does_not_update_mode(self):
        sp = self._special_for_type(6, valid=True)
        self.assertEqual(sp.special_remote_control(GOLDEN_NEUTRAL, length=12), -1001)
        self.assertEqual(sp.previous_mode, 0xff)
        self.assertEqual(sp.callback_calls, {"70": 0, "88": 0, "a0": 0})
        sp.audience = True
        self.assertEqual(sp.special_remote_control(GOLDEN_NEUTRAL), -1001)
        self.assertEqual(sp.previous_mode, 0xff)

    def test_event_layout_matches_c_header_and_parses(self):
        self.assertEqual(EVENT_LEN_OFFSET, 0x10)
        self.assertEqual(EVENT_PAYLOAD_OFFSET, 0x14)
        self.assertEqual(EVENT_SIZE, 33)
        ev = build_injection_event(GOLDEN_NEUTRAL)
        self.assertEqual(len(ev), EVENT_SIZE)
        self.assertEqual(int.from_bytes(ev[0x10:0x14], "little"), 13)
        self.assertEqual(ev[0x14:0x14 + 13], GOLDEN_NEUTRAL)
        sp = self._special_for_type(6, valid=True)
        self.assertEqual(sp.special_remote_control_event(ev), 0)
        self.assertEqual(sp.pushed, 1)
        # Read C header to prevent Python/C layout drift.
        header = os.path.join(REPO_ROOT, "mods", "mods", "neo2-rc-spoof",
                              "mod_event.h")
        with open(header, encoding="utf-8") as fh:
            text = fh.read()
        self.assertRegex(text, r"#define\s+N2_EVENT_LEN_OFFSET\s+0x10")
        self.assertRegex(text, r"#define\s+N2_EVENT_PAYLOAD_OFFSET\s+0x14")
        self.assertRegex(text, r"#define\s+N2_EVENT_PAYLOAD_LEN\s+13")


class TestGfskForwardModel(unittest.TestCase):
    def test_mode_selection_rate_limit_drop_and_invalid(self):
        agent = GfskAgentSim()
        msg3 = GOLDEN_NEUTRAL
        msg6 = bytearray(GOLDEN_NEUTRAL)
        msg6[9] = (STICK_MODE_RC221 & 7) << 2
        msg4 = bytearray(GOLDEN_NEUTRAL)
        msg4[9] = (STICK_MODE_1695 & 7) << 2
        self.assertEqual(agent.stick_fwd(b"short", 0), "invalid_len")
        self.assertEqual(agent.stick_fwd(msg3, 0), "mode3")
        n_after_3 = len(agent.events)
        self.assertEqual(agent.stick_fwd(msg3, 10), "rate_limited")
        self.assertEqual(len(agent.events), n_after_3)
        self.assertEqual(agent.stick_fwd(bytes(msg6), 20), "mode6")
        self.assertEqual(agent.stick_fwd(bytes(msg6), 21), "mode6")
        self.assertGreaterEqual(len(agent.events), n_after_3 + 4)
        self.assertEqual(agent.stick_fwd(bytes(msg4), 100), "mode4")
        self.assertEqual(agent.stick_fwd(bytes(msg4), 120), "rate_limited")
        self.assertEqual(agent.stick_fwd(GOLDEN_NEUTRAL, 140), "rate_limited")
        self.assertEqual(agent.stick_fwd(GOLDEN_NEUTRAL, 150), "mode3")
        # Mode 7 with flag bit0 set and msg[12] bit1 clear is dropped.
        msg7 = bytearray(GOLDEN_NEUTRAL)
        msg7[0] = 1
        msg7[9] = (7 & 7) << 2
        msg7[12] = 0
        self.assertEqual(agent.stick_fwd(bytes(msg7), 160), "drop")
        msg7b = bytearray(msg7)
        msg7b[12] = 2  # bit1 set -> no drop, falls through as ignored mode
        self.assertEqual(agent.stick_fwd(bytes(msg7b), 170), "ignored")
        for mode in (0, 1, 2, 5):
            m = bytearray(GOLDEN_NEUTRAL)
            m[9] = (mode << 2) & 0xff
            self.assertEqual(agent.stick_fwd(bytes(m), 300 + mode), "ignored")

    def test_agent_has_no_neutral_on_timeout_or_peer_check(self):
        agent = GfskAgentSim()
        self.assertEqual(agent.stick_fwd(GOLDEN_NEUTRAL, 1000), "mode3")
        self.assertEqual(len(agent.events), 1)


class TestUIManualGateAndRadioIsolation(unittest.TestCase):
    def test_model_manual_ui_gate_truth_table(self):
        # Exercises the simulator's model only, not stock UI proof.
        pm, link, gfsk, special, spoof, _ = make_stack()

        def gate():
            return manual_ui_gate(spoof.hook_get_rc_type,
                                  spoof.hook_is_rc_type_valid,
                                  spoof.hook_is_standard_controller,
                                  spoof.hook_get_rc_link_status,
                                  spoof.hook_get_gfsk_state)

        self.assertFalse(gate())
        spoof.flag_exists = True
        self.assertTrue(gate())
        spoof.kill_exists = True
        self.assertFalse(gate())

    def test_model_gate_can_be_true_with_missing_internal_state(self):
        pm, link, gfsk, special, spoof, _ = make_stack()
        spoof.flag_exists = True
        pm.push_ok = False
        spoof.force_identity(1000)
        self.assertFalse(pm.is_rc_type_valid())
        self.assertIsNone(pm.product_category)
        self.assertTrue(manual_ui_gate(spoof.hook_get_rc_type,
                                       spoof.hook_is_rc_type_valid,
                                       spoof.hook_is_standard_controller,
                                       spoof.hook_get_rc_link_status,
                                       spoof.hook_get_gfsk_state))

    def test_ui_spoof_does_not_affect_radio_or_air_relay(self):
        pm, link, gfsk, special, spoof, radio = make_stack(with_radio=True)
        before = radio.snapshot()

        def boom(*args, **kwargs):
            raise AssertionError("radio/air relay touched by UI spoof")

        radio.real_air_command = boom  # tripwire if spoof ever calls it
        spoof.flag_exists = True
        for t in (100, 200, 300, 1200):
            spoof.tick(t, RcState(roll=0.5, pitch=-0.5, yaw=0.25, armed=1),
                       link_ok=True)
        self.assertGreater(len(spoof.injected_frames), 0)
        spoof.kill_exists = True
        spoof.tick(1300, RcState(roll=1.0, armed=1), link_ok=True)
        self.assertEqual(radio.snapshot(), before)
        self.assertEqual(radio.api_calls, 0)
        self.assertFalse(radio.rf_link_up)
        self.assertIsNone(radio.paired_peer_sn)
        self.assertEqual(radio.tx_frames_sent, 0)

    def test_gfsk_agent_output_is_separate_from_ui_spoof(self):
        agent = GfskAgentSim()
        radio = RadioAirRelaySim()
        before = radio.snapshot()
        agent.stick_fwd(GOLDEN_NEUTRAL, 100)
        self.assertEqual(len(agent.events), 1)
        self.assertTrue(all(e.host == "0x1c00" for e in agent.events))
        self.assertEqual(radio.snapshot(), before)


class TestSourceAndMetadataConsistency(unittest.TestCase):
    def test_mod_source_has_no_radio_air_and_has_required_guards(self):
        with open(os.path.join(REPO_ROOT, "mods", "mods", "neo2-rc-spoof",
                               "neo2_rc_spoof.c"), encoding="utf-8") as fh:
            src = fh.read()
        for forbidden in ("gfsk_stick_fwd", "gfsk_do_pair", "dji_gfsk_agent",
                          "/dev/master_nrf52810", "/dev/slave_nrf52810",
                          "06/2f", "specialPushChannels"):
            self.assertNotIn(forbidden, src)
        for required in ("rc_comm_is_ui", "pthread_join", "N2_BENCH_NEUTRAL",
                         "rc_build_stick_payload", "dlsym(RTLD_NEXT"):
            self.assertIn(required, src)

    def test_version_manifest_makefile_sync(self):
        mod_dir = os.path.join(REPO_ROOT, "mods", "mods", "neo2-rc-spoof")
        with open(os.path.join(mod_dir, "mod.json"), encoding="utf-8") as fh:
            meta = json.load(fh)
        with open(os.path.join(mod_dir, "neo2_rc_spoof.c"), encoding="utf-8") as fh:
            src = fh.read()
        m = re.search(r'#define\s+N2_VERSION\s+"([^"]+)"', src)
        self.assertIsNotNone(m)
        self.assertEqual(meta["version"], m.group(1))
        self.assertTrue(meta["preload"])
        with open(os.path.join(REPO_ROOT, "mods", "manifest.toml"),
                  encoding="utf-8") as fh:
            manifest = fh.read()
        self.assertIn("[mods.neo2-rc-spoof]", manifest)
        with open(os.path.join(REPO_ROOT, "mods", "Makefile"), encoding="utf-8") as fh:
            mk = fh.read()
        self.assertIn("mod_neo2_rc_spoof.so", mk)
        self.assertIn("test-neo2-rc-spoof", mk)


if __name__ == "__main__":
    unittest.main(verbosity=2)
