"""Offline adversarial tests for goggles UI/state spoof logic.

Run with: python3 -m unittest -v test_rc_spoof_sim.py
No NDK, no hardware, no device paths.
"""

import unittest

from rc_spoof_sim import (
    EVENT_LEN_OFFSET,
    EVENT_PAYLOAD_OFFSET,
    GfskAgentSim,
    GfskManagerSim,
    PRODUCT_CATEGORY_STANDARD,
    RC_TYPE_INVALID,
    RC_TYPE_MATCH_TABLE,
    RC_TYPE_RC171,
    RC_TYPE_RC221,
    RCConnectionHandlerSim,
    RcProductTypeManagerSim,
    RcState,
    RadioAirRelaySim,
    SPOOF_GFSK_STATE,
    SPOOF_IS_STANDARD,
    SPOOF_RC_LINK_STATUS,
    SPOOF_RC_TYPE,
    SPOOF_RC_TYPE_VALID,
    SpecialManagerSim,
    SpoofLayerSim,
    STICK_MODE_1695,
    STICK_MODE_RC171,
    STICK_MODE_RC221,
    axis_to_11bit_centered,
    axis_to_11bit_throttle,
    build_neutral_payload,
    build_stick_payload,
    decode_channels_11bit,
    extract_stick_mode,
    manual_ui_gate,
    rc_type_from_device_info,
)

GOLDEN_NEUTRAL = bytes([
    0x00, 0x00, 0x04, 0x20, 0x00, 0x01, 0x08, 0x40,
    0x00, 0x0c, 0x00, 0x00, 0x00,
])


def make_stack():
    pm = RcProductTypeManagerSim()
    link = RCConnectionHandlerSim()
    gfsk = GfskManagerSim()
    special = SpecialManagerSim(pm.get_rc_type, pm.is_rc_type_valid)
    spoof = SpoofLayerSim(pm, link, gfsk, special)
    # SpecialManager::specialRemoteControl calls interposed getters through PLT.
    special.get_rc_type = spoof.hook_get_rc_type
    special.is_rc_type_valid = spoof.hook_is_rc_type_valid
    return pm, link, gfsk, special, spoof


class TestIdentityStrstr(unittest.TestCase):
    def test_table_order_and_matches(self):
        for needle, rc_type in RC_TYPE_MATCH_TABLE:
            self.assertEqual(rc_type_from_device_info("PREFIX " + needle + " SUFFIX"),
                             rc_type)
        self.assertEqual(rc_type_from_device_info("NAVI rc221 20240812|110759"), 5)
        self.assertEqual(rc_type_from_device_info("NAVI rc171 20250101|000000"), 6)

    def test_substring_case_and_ambiguity(self):
        # strstr is substring search, case-sensitive, first table entry wins.
        self.assertEqual(rc_type_from_device_info("xrc171y"), RC_TYPE_RC171)
        self.assertEqual(rc_type_from_device_info("RC171"), RC_TYPE_INVALID)
        self.assertEqual(rc_type_from_device_info("rc171 rc221"), RC_TYPE_RC221)

    def test_get_fpv_rc_info_sync_gates(self):
        pm = RcProductTypeManagerSim()
        # link false -> identity not updated even if string matches rc171.
        self.assertEqual(pm.get_fpv_rc_info_sync("rc171", link_status=False), 6)
        self.assertEqual(pm.get_rc_type(), 0)
        self.assertFalse(pm.is_rc_type_valid())
        # standard RC owns flight auth -> update suppressed.
        self.assertEqual(pm.get_fpv_rc_info_sync("rc171", link_status=True,
                                                 standard_rc_own_flight_auth=True), 6)
        self.assertEqual(pm.get_rc_type(), 0)
        # link true and no auth block -> type 6 + valid.
        pm.get_fpv_rc_info_sync("rc171", link_status=True)
        self.assertEqual(pm.get_rc_type(), 6)
        self.assertTrue(pm.is_rc_type_valid())
        self.assertEqual(pm.last_type, 6)
        self.assertEqual(pm.last_connected_type, 6)

    def test_get_fpv_rc_info_sync_skips_when_type_and_valid(self):
        pm = RcProductTypeManagerSim(rc_type=5, valid=True)
        pm.get_fpv_rc_info_sync("rc171", link_status=False)
        self.assertEqual(pm.get_rc_type(), 5)
        self.assertTrue(pm.is_rc_type_valid())
        # link loss callback clears valid/type/product.
        pm.on_rc_link_status_changed(False)
        self.assertFalse(pm.is_rc_type_valid())
        self.assertIsNone(pm.product_category)


class TestUpdateRCInfoAndGetters(unittest.TestCase):
    def test_update_rc_info_sets_fields_callbacks_and_product(self):
        seen = []

        def cb():
            seen.append((pm.get_rc_type(), pm.is_rc_type_valid()))

        pm = RcProductTypeManagerSim(callbacks=[cb])
        self.assertTrue(pm.update_rc_info(6))
        self.assertEqual(pm.get_rc_type(), 6)
        self.assertEqual(pm.is_rc_type_valid(), 1)
        self.assertEqual(seen, [(6, True)])
        self.assertEqual(pm.product_updates, [6])

    def test_push_failure_inconsistency(self):
        pm = RcProductTypeManagerSim(push_ok=False)
        self.assertFalse(pm.update_rc_info(6))
        # type written before pushRCInfo; valid cleared by failed pushRCInfo;
        # product type/callbacks were not updated.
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

    def test_link_status_state_machine(self):
        link = RCConnectionHandlerSim()
        pm = RcProductTypeManagerSim()
        link.link_callbacks.append(pm.on_rc_link_status_changed)
        self.assertFalse(link.get_rc_link_status())
        link.set_rc_link_status(True)
        self.assertTrue(link.get_rc_link_status())
        self.assertEqual(link.state, 1)
        link.set_rc_link_status(False)
        self.assertFalse(link.get_rc_link_status())
        self.assertNotEqual(link.state, 1)

    def test_gfsk_state_is_raw_byte(self):
        gfsk = GfskManagerSim(state=7)
        self.assertEqual(gfsk.get_gfsk_state(), 7)
        gfsk.state = 4
        self.assertEqual(gfsk.get_gfsk_state(), 4)


class TestSpoofRulesAndFallback(unittest.TestCase):
    def test_hooks_forward_when_inactive(self):
        pm, link, gfsk, special, spoof = make_stack()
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
        pm, link, gfsk, special, spoof = make_stack()
        spoof.flag_exists = True
        self.assertEqual(spoof.hook_get_rc_type(), SPOOF_RC_TYPE)
        self.assertEqual(spoof.hook_is_rc_type_valid(), bool(SPOOF_RC_TYPE_VALID))
        self.assertEqual(spoof.hook_is_standard_controller(), bool(SPOOF_IS_STANDARD))
        self.assertEqual(spoof.hook_get_rc_link_status(), bool(SPOOF_RC_LINK_STATUS))
        self.assertEqual(spoof.hook_get_gfsk_state(), SPOOF_GFSK_STATE)
        # kill file overrides flag and all getters fall back to real state.
        spoof.kill_exists = True
        self.assertEqual(spoof.hook_get_rc_type(), 0)
        self.assertFalse(spoof.hook_is_rc_type_valid())
        self.assertFalse(spoof.hook_is_standard_controller())
        self.assertFalse(spoof.hook_get_rc_link_status())
        self.assertEqual(spoof.hook_get_gfsk_state(), 0)

    def test_disable_sends_one_control_neutral_then_stops(self):
        pm, link, gfsk, special, spoof = make_stack()
        spoof.flag_exists = True
        state = RcState(throttle=0.5)  # all five channels centered
        spoof.tick(100, state, link_ok=True)
        self.assertEqual(len(spoof.injected_frames), 1)
        self.assertEqual(spoof.injected_frames[0], GOLDEN_NEUTRAL)
        # rc-kill disables spoof: one frame built from zeroed state (throttle
        # low -> 364, other axes centered) then no further injection.
        state = RcState(roll=1.0, throttle=0.0, yaw=-1.0)
        spoof.kill_exists = True
        spoof.tick(200, state, link_ok=True)
        self.assertEqual(spoof.neutral_after_disable, 1)
        self.assertEqual(len(spoof.injected_frames), 2)
        disable_frame = spoof.injected_frames[1]
        ch = decode_channels_11bit(disable_frame)
        self.assertEqual(ch[0:2], [1024, 1024])
        self.assertEqual(ch[2], 364)  # throttle low, not 1024 all-neutral
        self.assertEqual(ch[3], 1024)
        self.assertEqual(ch[4], 1024)
        self.assertEqual(extract_stick_mode(disable_frame), STICK_MODE_RC171)
        spoof.tick(300, state, link_ok=True)
        self.assertEqual(len(spoof.injected_frames), 2)

    def test_failsafe_link_loss_keeps_injecting_neutral_when_flag_active(self):
        pm, link, gfsk, special, spoof = make_stack()
        spoof.flag_exists = True
        spoof.tick(100, RcState(roll=1.0, pitch=1.0), link_ok=True)
        self.assertTrue(spoof.g_injected)
        spoof.tick(200, RcState(), link_ok=False)
        self.assertTrue(spoof.g_injected)
        last = spoof.injected_frames[-1]
        self.assertEqual(decode_channels_11bit(last)[0:4], [1024, 1024, 364, 1024])

    def test_forced_identity_persists_after_spoof_disabled(self):
        # Static analysis: force_identity calls real updateRCInfo(6). With a
        # successful push, the internal RC type becomes 6; removing the flag
        # disables only the getter hooks, so the internal type stays 6 until
        # link loss/reconnect or process restart.
        pm, link, gfsk, special, spoof = make_stack()
        pm.get_fpv_rc_info_sync("rc221", link_status=True)  # real Motion 3 -> 5
        self.assertEqual(pm.get_rc_type(), 5)
        spoof.flag_exists = True
        spoof.force_identity(1000)
        self.assertEqual(pm.get_rc_type(), 6)
        self.assertTrue(pm.is_rc_type_valid())
        spoof.flag_exists = False
        self.assertEqual(spoof.hook_get_rc_type(), 6)  # hooks off, internal stays 6
        # A later re-query is skipped because type != 0 and valid != 0.
        pm.get_fpv_rc_info_sync("rc221", link_status=True)
        self.assertEqual(pm.get_rc_type(), 6)

    def test_force_identity_push_failure_masks_invalid_internal_state(self):
        pm, link, gfsk, special, spoof = make_stack()
        pm.push_ok = False
        spoof.flag_exists = True
        spoof.force_identity(1000)
        # Internal state: type 6 written, valid cleared by failed push, no
        # product object/callbacks; hooks still claim valid=1/type=6.
        self.assertEqual(pm.get_rc_type(), 6)
        self.assertFalse(pm.is_rc_type_valid())
        self.assertIsNone(pm.product_category)
        self.assertEqual(spoof.hook_get_rc_type(), 6)
        self.assertTrue(spoof.hook_is_rc_type_valid())


class TestSpecialManagerAndPayload(unittest.TestCase):
    def test_golden_neutral_payload_and_mode_bits(self):
        self.assertEqual(build_neutral_payload(), GOLDEN_NEUTRAL)
        self.assertEqual(build_stick_payload(RcState(throttle=0.5)), GOLDEN_NEUTRAL)
        self.assertEqual(extract_stick_mode(GOLDEN_NEUTRAL), STICK_MODE_RC171)
        self.assertEqual(GOLDEN_NEUTRAL[9], 0x0c)
        self.assertEqual(decode_channels_11bit(GOLDEN_NEUTRAL), [1024] * 5)
        self.assertEqual(axis_to_11bit_centered(1.0), 1684)
        self.assertEqual(axis_to_11bit_centered(-1.0), 364)
        self.assertEqual(axis_to_11bit_throttle(0.0), 364)
        self.assertEqual(axis_to_11bit_throttle(1.0), 1684)

    def test_sb_mode_and_arm_are_not_encoded_in_payload(self):
        # Known limitation: rc_build_stick_payload only writes stick mode 3;
        # it never maps RC_MODE_MANUAL or arm/buttons into bytes 10..12.
        normal = build_stick_payload(RcState(throttle=0.5, mode=0, armed=0))
        manual = build_stick_payload(RcState(throttle=0.5, mode=2, arm_switch=1,
                                             armed=1, buttons=0xffffffff))
        self.assertEqual(normal, manual)
        self.assertEqual(manual[10:13], b"\x00\x00\x00")

    def test_special_remote_control_gates(self):
        pm, link, gfsk, special, spoof = make_stack()
        pm.update_rc_info(6)
        # length must be exactly 13; audience returns -1001.
        self.assertEqual(special.special_remote_control(GOLDEN_NEUTRAL, length=12), -1001)
        self.assertEqual(special.special_remote_control(GOLDEN_NEUTRAL, length=14), -1001)
        special.audience = True
        self.assertEqual(special.special_remote_control(GOLDEN_NEUTRAL), -1001)
        special.audience = False
        self.assertEqual(special.pushed, 0)
        # Type 6 + valid pushes channels and packs flight record.
        self.assertEqual(special.special_remote_control(GOLDEN_NEUTRAL), 0)
        self.assertEqual(special.pushed, 1)
        self.assertEqual(special.packed_flight_record, 1)
        self.assertEqual(special.seen_mode, 3)

    def test_special_remote_control_uses_interposed_getters(self):
        # Real internal state is invalid/type0, but active hooks make the PLT
        # calls inside specialRemoteControl see type6+valid1.
        pm, link, gfsk, special, spoof = make_stack()
        special.get_rc_type = spoof.hook_get_rc_type
        special.is_rc_type_valid = spoof.hook_is_rc_type_valid
        spoof.flag_exists = True
        self.assertEqual(pm.get_rc_type(), 0)
        self.assertFalse(pm.is_rc_type_valid())
        self.assertEqual(spoof.inject_stick(GOLDEN_NEUTRAL), 0)
        self.assertEqual(special.pushed, 1)
        spoof.flag_exists = False
        self.assertEqual(spoof.inject_stick(GOLDEN_NEUTRAL), 0)
        self.assertEqual(special.pushed, 1)  # no valid/type -> blocked

    def test_type5_vs_type6_branch_and_invalid_mode6(self):
        pm, link, gfsk, special, spoof = make_stack()
        pm.update_rc_info(5)
        special.special_remote_control(GOLDEN_NEUTRAL)
        self.assertEqual(special.pushed, 1)
        self.assertEqual(special.packed_flight_record, 0)
        # Invalid type 0 does nothing.
        pm2 = RcProductTypeManagerSim()
        sp2 = SpecialManagerSim(pm2.get_rc_type, pm2.is_rc_type_valid)
        self.assertEqual(sp2.special_remote_control(GOLDEN_NEUTRAL), 0)
        self.assertEqual(sp2.pushed, 0)
        # Mode 3 and mode 6 both accepted by length gate; mode bits differ.
        mode6 = bytearray(GOLDEN_NEUTRAL)
        mode6[9] = (STICK_MODE_RC221 & 7) << 2
        sp2.get_rc_type = lambda: 6
        sp2.is_rc_type_valid = lambda: True
        sp2.special_remote_control(bytes(mode6))
        self.assertEqual(sp2.seen_mode, STICK_MODE_RC221)
        sp2.special_remote_control(GOLDEN_NEUTRAL)
        self.assertEqual(sp2.seen_mode, STICK_MODE_RC171)

    def test_event_header_offset_contract(self):
        # Document the direct-call event layout assumed by inject_stick.
        self.assertEqual(EVENT_LEN_OFFSET, 0x10)
        self.assertEqual(EVENT_PAYLOAD_OFFSET, 0x14)
        self.assertEqual(EVENT_PAYLOAD_OFFSET, 20)


class TestGfskForwardModel(unittest.TestCase):
    def test_mode_selection_rate_limit_and_drop(self):
        agent = GfskAgentSim()
        msg3 = GOLDEN_NEUTRAL
        msg6 = bytearray(GOLDEN_NEUTRAL)
        msg6[9] = (STICK_MODE_RC221 & 7) << 2
        msg4 = bytearray(GOLDEN_NEUTRAL)
        msg4[9] = (STICK_MODE_1695 & 7) << 2
        # mode 6 forwards immediately on every call, to 0x1c06 and 0x1c00.
        self.assertEqual(agent.stick_fwd(msg3, 0), "mode3")
        n_after_3 = len(agent.events)
        self.assertEqual(agent.stick_fwd(msg3, 10), "rate_limited")
        self.assertEqual(len(agent.events), n_after_3)
        self.assertEqual(agent.stick_fwd(bytes(msg6), 20), "mode6")
        self.assertEqual(agent.stick_fwd(bytes(msg6), 21), "mode6")
        self.assertGreaterEqual(len(agent.events), n_after_3 + 4)
        # mode 4 has its own 50 ms gate (shared gate in agent is for 3/4).
        self.assertEqual(agent.stick_fwd(bytes(msg4), 100), "mode4")
        self.assertEqual(agent.stick_fwd(bytes(msg4), 120), "rate_limited")
        # Modes 3/4 share the 50 ms gate; a different mode is still limited.
        self.assertEqual(agent.stick_fwd(GOLDEN_NEUTRAL, 140), "rate_limited")
        self.assertEqual(agent.stick_fwd(GOLDEN_NEUTRAL, 150), "mode3")
        # mode 7 with drop condition: bit0 flag set and msg[12] bit1 clear.
        msg7 = bytearray(GOLDEN_NEUTRAL)
        msg7[0] = 1
        msg7[9] = (7 & 7) << 2
        msg7[12] = 0
        self.assertEqual(agent.stick_fwd(bytes(msg7), 160), "drop")
        self.assertEqual(agent.stick_fwd(bytes(msg7), 170), "drop")

    def test_agent_has_no_neutral_on_timeout_or_peer_check(self):
        agent = GfskAgentSim()
        msg = GOLDEN_NEUTRAL
        # No peer/link argument exists in gfsk_stick_fwd; forwarding is
        # stateless per received frame.
        self.assertEqual(agent.stick_fwd(msg, 1000), "mode3")
        self.assertEqual(len(agent.events), 1)
        # Merely advancing time/absence of frames emits nothing.
        self.assertEqual(len(agent.events), 1)


class TestUIManualGateAndRadioIsolation(unittest.TestCase):
    def test_ui_manual_gate_truth_table(self):
        pm, link, gfsk, special, spoof = make_stack()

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

    def test_ui_gate_can_be_true_with_missing_internal_state(self):
        pm, link, gfsk, special, spoof = make_stack()
        spoof.flag_exists = True
        pm.push_ok = False
        spoof.force_identity(1000)
        self.assertFalse(pm.is_rc_type_valid())
        self.assertIsNone(pm.product_category)
        # Getter-based UI predicate is true even though internal state is
        # invalid/incomplete; a direct field reader would disagree.
        self.assertTrue(manual_ui_gate(spoof.hook_get_rc_type,
                                       spoof.hook_is_rc_type_valid,
                                       spoof.hook_is_standard_controller,
                                       spoof.hook_get_rc_link_status,
                                       spoof.hook_get_gfsk_state))
        self.assertFalse(pm.is_rc_type_valid())

    def test_ui_spoof_does_not_affect_radio_or_air_relay(self):
        pm, link, gfsk, special, spoof = make_stack()
        radio = RadioAirRelaySim()
        before = radio.snapshot()
        # Run the entire UI/state spoof workflow including injection.
        spoof.flag_exists = True
        for t in (100, 200, 300, 1200):
            spoof.tick(t, RcState(roll=0.5, pitch=-0.5, yaw=0.25), link_ok=True)
        # Even if a synthetic goggle frame reaches SpecialManager, the radio
        # world has no peer/link and receives nothing.
        self.assertGreater(len(spoof.injected_frames), 0)
        self.assertEqual(radio.snapshot(), before)
        self.assertFalse(radio.real_air_command(1, 2, GOLDEN_NEUTRAL))
        self.assertEqual(radio.snapshot(), before)
        # Disable spoof / neutral path also touches only goggles state.
        spoof.kill_exists = True
        spoof.tick(1300, RcState(roll=1.0), link_ok=True)
        self.assertEqual(radio.snapshot(), before)
        self.assertFalse(radio.rf_link_up)
        self.assertIsNone(radio.paired_peer_sn)
        self.assertEqual(radio.tx_frames_sent, 0)

    def test_gfsk_agent_output_is_separate_from_ui_spoof(self):
        # A synthetic 13-byte frame fed to the agent model would be forwarded
        # without peer/auth checks, but the UI spoof has no path into the agent
        # or radio; this test documents the boundary rather than claiming a
        # working air relay.
        agent = GfskAgentSim()
        radio = RadioAirRelaySim()
        before = radio.snapshot()
        agent.stick_fwd(GOLDEN_NEUTRAL, 100)
        self.assertEqual(len(agent.events), 1)
        self.assertTrue(all(e.host == "0x1c00" for e in agent.events))
        self.assertEqual(radio.snapshot(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
