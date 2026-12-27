"""Offline unittests for the RC-N3 radio-spoof feasibility/gap model.

All tests are pure CPU/offline; no hardware, USB, serial, ADB, or RF I/O.
They verify the knowledge model and negative assertions, not working radio.
"""

from __future__ import annotations

import unittest

try:  # package import when run via unittest discover from the package parent
    from . import model
except ImportError:  # direct execution from inside the package directory
    import model  # type: ignore[no-redef]


class IdentityKnowledgeTests(unittest.TestCase):
    def test_rcn3_and_motion3_public_codes_and_live_strings(self):
        rcn3 = model.IDENTITIES["rcn3"]
        self.assertEqual(rcn3.product_code, "RC151B")
        self.assertTrue(rcn3.confirmed_public_product_code)
        self.assertIn("rc151b rc ver.a", rcn3.module_strings)
        self.assertIn("rc151", rcn3.module_strings)
        self.assertEqual(rcn3.module_string_label, model.LIVE)
        self.assertEqual(model.public_product_code_lookup("RC151B"), "RC-N3")

        motion3 = model.IDENTITIES["rc_motion_3"]
        self.assertEqual(motion3.product_code, "RC221")
        self.assertIn("rc3221", motion3.module_strings)
        self.assertEqual(model.public_product_code_lookup("RC221"), "RC Motion 3")

    def test_rc171_is_static_identity_not_confirmed_public_product_code(self):
        fpv = model.IDENTITIES["fpv_rc3"]
        self.assertIsNone(fpv.product_code)
        self.assertFalse(fpv.confirmed_public_product_code)
        self.assertEqual(fpv.module_strings, ("rc171",))
        self.assertEqual(fpv.module_string_label, model.STATIC)
        self.assertIsNone(model.public_product_code_lookup("RC171"))
        self.assertIsNone(model.public_product_code_lookup("rc171"))
        self.assertFalse(model.rc171_is_confirmed_public_product_code())
        self.assertFalse(model.RC171_CONFIRMED_PUBLIC_PRODUCT_CODE)

    def test_aircraft_codes_are_not_controllers(self):
        for code in ("WM169", "WM170", "WM1695"):
            entry = model.public_product_code_lookup(code)
            self.assertIsNotNone(entry)
            self.assertIn("aircraft" if code != "WM1695" else "Air Unit", entry)
        self.assertEqual(model.public_product_code_lookup("RC331"), "DJI RC 2")
        self.assertEqual(model.public_product_code_lookup("RM220"), "RC Motion 2")

    def test_no_dji_rc3_product_in_public_code_table(self):
        self.assertNotIn("RC 3", model.PUBLIC_PRODUCT_CODES.values())
        self.assertNotIn("DJI RC 3", model.PUBLIC_PRODUCT_CODES.values())

    def test_rc2_shared_usb_pid_not_unique(self):
        self.assertIn("2ca3:1021", model.IDENTITIES["rc_motion_3"].usb_observations[0])
        self.assertIn("2ca3:1021", model.IDENTITIES["rc2"].usb_observations[0])


class DussIdentityMatchTests(unittest.TestCase):
    def test_motion3_observed_reply_matches_type5(self):
        match = model.match_rc_identity("NAVI rc221 20240812|110759")
        self.assertEqual(match, ("rc221", 5))
        self.assertEqual(model.rc_type_name(5), "RC_TYPE_RC221 (Motion 3)")

    def test_rc171_string_matches_type6(self):
        self.assertEqual(model.match_rc_identity("rc171"), ("rc171", 6))
        self.assertEqual(model.match_rc_identity("prefix rc171 suffix"), ("rc171", 6))

    def test_strstr_is_unanchored_substring_and_case_sensitive(self):
        self.assertEqual(model.match_rc_identity("xxrc221yy"), ("rc221", 5))
        self.assertIsNone(model.match_rc_identity("RC171"))
        self.assertIsNone(model.match_rc_identity("RC221"))

    def test_rcn3_strings_do_not_match_goggle_rc_table(self):
        self.assertIsNone(model.match_rc_identity("rc151b rc ver.a"))
        self.assertIsNone(model.match_rc_identity("rc151"))
        self.assertIsNone(model.match_rc_identity("rc3221"))

    def test_identity_match_is_not_a_signature(self):
        self.assertFalse(model.IDENTITY_MATCH_IS_SIGNATURE)
        self.assertFalse(model.AUTH_MODEL["identity_strstr_is_signature"])

    def test_agent_peer_type6_is_not_rc171_identity(self):
        # Agent's hardcoded type=6 is not parsed from a payload / not a match.
        self.assertIsNone(model.match_rc_identity("peer type=6 model=1"))
        self.assertTrue(
            any("type=6 is hardcoded" in d for d in model.KNOWN_DOC_DISCREPANCIES)
        )


class StickFrameTests(unittest.TestCase):
    def test_pack_unpack_neutral_and_arbitrary_channels(self):
        neutral = model.pack_channels([1024] * 5)
        self.assertEqual(model.unpack_channels(neutral), (1024,) * 5)
        values = (364, 1024, 1684, 0, 2047)
        blob = model.pack_channels(values)
        self.assertEqual(len(blob), 8)
        self.assertEqual(model.unpack_channels(blob), values)

    def test_pack_channels_rejects_bad_arity_and_range(self):
        with self.assertRaises(ValueError):
            model.pack_channels([1024] * 4)
        with self.assertRaises(ValueError):
            model.pack_channels([1024, 1024, 1024, 1024, 2048])
        with self.assertRaises(ValueError):
            model.pack_channels([1024, 1024, 1024, 1024, -1])

    def test_build_13_byte_stick_frame_mode3_and_mode6(self):
        f3 = model.build_stick_frame([1024] * 5, mode=3)
        f6 = model.build_stick_frame([1024] * 5, mode=6)
        self.assertEqual(len(f3), model.STICK_FRAME_LEN)
        self.assertEqual(f3[9], 0x0C)
        self.assertEqual(f6[9], 0x18)
        self.assertEqual(model.stick_mode(f3), 3)
        self.assertEqual(model.stick_mode(f6), 6)

    def test_stick_mode_reads_u32_at_offset9_bits2_to4(self):
        frame = bytearray(model.build_stick_frame([1024] * 5, mode=3))
        frame[12] = 0xFF  # high bytes must not leak into bits 2..4 of mode
        self.assertEqual(model.stick_mode(bytes(frame)), 3)
        self.assertEqual(model.stick_mode_helper(3), model.STICK_MODE_HELPERS[3])
        self.assertIn("171", model.stick_mode_helper(3))
        self.assertIn("221", model.stick_mode_helper(6))

    def test_mode4_is_unknown_controller_and_unhandled_modes_none(self):
        self.assertIn("1695", model.stick_mode_helper(4))
        self.assertIn("unknown", model.stick_mode_helper(4).lower())
        for mode in (0, 1, 2, 5, 7):
            self.assertIsNone(model.stick_mode_helper(mode))

    def test_drop_condition(self):
        f = bytearray(model.build_stick_frame([1024] * 5, mode=7, flags=1))
        self.assertTrue(model.stick_frame_is_dropped(bytes(f)))
        f[12] = 0x02
        self.assertFalse(model.stick_frame_is_dropped(bytes(f)))
        g = bytearray(model.build_stick_frame([1024] * 5, mode=7, flags=0))
        self.assertFalse(model.stick_frame_is_dropped(bytes(g)))

    def test_13byte_layout_is_marked_static_inference(self):
        self.assertTrue(model.FRAME_LAYOUT_IS_STATIC_INFERENCE)


class DussFramesTests(unittest.TestCase):
    def test_event_ids_and_lengths(self):
        self.assertEqual(model.DUSS_STICK_EVENT_ID, 0x00010002)
        self.assertEqual(model.DUSS_RC_PARAM_EVENT_ID, 0x00060005)
        self.assertEqual(model.duss_event_id(1, 2), 0x00010002)
        self.assertEqual(model.duss_event_id(6, 5), 0x00060005)
        self.assertEqual(len(model.build_stick_frame([1024] * 5, 6)), 13)
        self.assertEqual(len(model.build_rc_parameter_frame()), 25)

    def test_rc_parameter_frame_agent_neutral_layout(self):
        for flag in (0x00, 0x40, 0x80):
            frame = model.build_rc_parameter_frame(flags_byte=flag)
            self.assertEqual(len(frame), 25)
            self.assertEqual(frame[0:10], bytes([0x00, 0x04]) * 5)
            self.assertEqual(frame[10:12], b"\x00\x00")
            self.assertEqual(frame[12], flag)
            self.assertEqual(frame[13:], b"\x00" * 12)
            channels, byte12 = model.decode_rc_parameter_frame(frame)
            self.assertEqual(channels, (1024,) * 5)
            self.assertEqual(byte12, flag)

    def test_rc_parameter_frame_non_neutral_channels(self):
        channels = (364, 1024, 1684, 1000, 1100)
        frame = model.build_rc_parameter_frame(flags_byte=0x40, channels=channels)
        decoded, flag = model.decode_rc_parameter_frame(frame)
        self.assertEqual(decoded, channels)
        self.assertEqual(flag, 0x40)


class LocalFramingTests(unittest.TestCase):
    def test_wl_frame_roundtrip_and_additive_checksum(self):
        payload = bytes([0x04, 0x00, 0x00, 0x00])
        frame = model.build_wl_frame(payload)
        self.assertEqual(frame[0], 0x69)
        self.assertEqual(frame[1] & 0x3F, len(payload) + 4)
        self.assertEqual(frame[2], 0x56)
        self.assertEqual(frame[3], sum(payload) & 0xFF)
        parsed = model.parse_wl_frame(frame)
        self.assertEqual(parsed.payload, payload)
        self.assertEqual(parsed.data_type, 4)
        self.assertEqual(parsed.byte2, 0x56)

    def test_wl_bad_checksum_rejected(self):
        frame = bytearray(model.build_wl_frame(bytes([0x04, 0x00, 0x00, 0x00])))
        frame[3] ^= 0xFF
        with self.assertRaises(ValueError):
            model.parse_wl_frame(bytes(frame))

    def test_rm_stick_frame_roundtrip(self):
        for mode in (3, 6):
            stick = model.build_stick_frame([1024] * 5, mode=mode)
            rm = model.build_rm_frame(model.RM_DATA_TYPE_STICK, stick, extra=7)
            self.assertEqual(rm[0], 0x96)
            parsed = model.parse_rm_frame(rm)
            self.assertEqual(parsed.data_type, model.RM_DATA_TYPE_STICK)
            self.assertEqual(parsed.extra, 7)
            self.assertEqual(parsed.body, stick)
            self.assertEqual(len(parsed.body), 13)
            self.assertEqual(model.stick_mode(parsed.body), mode)

    def test_rm_bad_checksum_rejected(self):
        rm = bytearray(
            model.build_rm_frame(
                model.RM_DATA_TYPE_STICK, model.build_stick_frame([1024] * 5, 6)
            )
        )
        rm[-1] ^= 0x01
        with self.assertRaises(ValueError):
            model.parse_rm_frame(bytes(rm))

    def test_local_checksum_only_no_aead_at_ap_layer(self):
        self.assertIn("additive checksum only", model.AUTH_MODEL["local_wl_rm_layer"])
        self.assertIn("CRC8/CRC16", model.AUTH_MODEL["v1_layer"])
        self.assertFalse(
            model.AUTH_MODEL["gfsk_agent_checks_peer_type_or_status_for_stick"]
        )


class PairingTests(unittest.TestCase):
    def test_pair_cmd_and_opcode_table(self):
        self.assertEqual(model.PAIR_CMD_SET, 6)
        self.assertEqual(model.PAIR_CMD_ID, 0x2F)
        self.assertEqual(model.PAIR_EVENT_ID, 0x0006002F)
        self.assertEqual(model.PAIR_OPCODES[0], "status_query")
        self.assertEqual(model.PAIR_OPCODES[2], "cancel")
        self.assertEqual(model.PAIR_OPCODES[3], "get_state")
        for op in (1, 5, 6, 7):
            self.assertEqual(model.pairing_action(op), "start")
        self.assertEqual(model.pairing_action(4), "status_variant")
        self.assertIsNone(model.pairing_action(9))

    def test_pairing_wl_payloads(self):
        self.assertEqual(model.pairing_wl_payload("start"), b"\x04\x00\x00\x01")
        self.assertEqual(model.pairing_wl_payload("cancel"), b"\x04\x00\x00\x02")
        self.assertEqual(model.wl_checksum(b"\x04\x00\x00\x01"), 0x05)
        self.assertEqual(model.wl_checksum(b"\x04\x00\x00\x02"), 0x06)
        frame = model.build_pairing_wl_frame("start")
        parsed = model.parse_wl_frame(frame)
        self.assertEqual(parsed.payload, model.PAIR_WL_START_PAYLOAD)
        self.assertEqual(parsed.data_type, model.WL_DATA_TYPE_PAIR_ACK)
        self.assertEqual(parsed.byte2, model.PAIR_WL_BYTE2)

    def test_pair_state_mapping_and_rf_closed(self):
        self.assertEqual(
            [model.pairing_state_for_rf_state(s) for s in range(5)],
            [3, 4, 6, 3, 5],
        )
        self.assertEqual(model.pairing_state_for_rf_state(7), 8)
        self.assertEqual(model.PAIR_RF_CLOSED_STATE, 3)
        self.assertEqual(model.PAIR_MONITOR_PERIOD_S, 1)

    def test_pair_header_discrepancy_is_explicit(self):
        self.assertTrue(
            any("0x44" in d and "payload_len+4" in d for d in model.KNOWN_DOC_DISCREPANCIES)
        )


class GfskPhyFactsTests(unittest.TestCase):
    def test_fcc_motion3_primary_facts(self):
        fcc = model.FCC_MOTION3
        self.assertEqual(fcc["fcc_id"], "SS3-TKMO324")
        self.assertEqual(fcc["frequency_range_mhz"], (2402, 2474))
        self.assertEqual(fcc["channel_count"], 37)
        self.assertEqual(fcc["channel_spacing_mhz"], 2)
        self.assertEqual(fcc["modulation"], "GFSK")
        self.assertEqual(fcc["data_rates_mbps"], (1, 2))
        self.assertEqual(fcc["mimo"], "SISO")
        self.assertEqual(fcc["occupied_bw_99pct_mhz_at_2402"], 2.05)
        for key in (
            "hopping_sequence_public",
            "sync_word_public",
            "fec_whitening_public",
            "modulation_index_public",
            "packet_format_public",
        ):
            self.assertFalse(fcc[key], f"{key} must remain explicitly unknown")

    def test_frequency_modes_and_live_mode14(self):
        self.assertEqual(len(model.FREQUENCY_MODES), 15)
        self.assertEqual(model.LIVE_MOTION3_FREQ_MODE, 14)
        mode14 = model.FREQUENCY_MODES[14]
        self.assertEqual(len(mode14), 2)
        self.assertEqual(
            tuple((c, bw) for c, bw, _dw, _up, _loc in mode14),
            model.LIVE_MOTION3_CARRIERS,
        )
        self.assertEqual(model.FREQUENCY_MODES[15][0][1], 74)

    def test_area_priorities(self):
        self.assertEqual(model.AREA_CONFIG["CE"][1][0], 14)
        self.assertEqual(model.AREA_CONFIG["FCC"][1][0], 10)
        self.assertEqual(model.AREA_CONFIG["KCC"][1][0], 11)
        self.assertEqual(model.AREA_CONFIG["EMPTY"], (0, (0, 0, 0), 0))

    def test_nrf52810_established_on_goggles_not_controllers(self):
        self.assertTrue(model.GOGGLES_NRF52810_ESTABLISHED)
        self.assertFalse(model.CONTROLLER_NRF52810_PROVEN)
        self.assertFalse(model.RCN3_RADIO_SOC_IDENTIFIED)
        self.assertFalse(model.RCN3_ASSUMED_MOTION3_PHY)
        self.assertFalse(model.RCN3_PAIRABLE_TO_GOGGLES_PROVEN)

    def test_auth_evidence_is_unverified_not_proof(self):
        self.assertTrue(model.AUTH_MODEL["modem_1403_has_aes_ccm_ecb_code"])
        self.assertIsNone(model.AUTH_MODEL["air_frame_uses_aes_ccm"])
        self.assertIsNone(model.AUTH_MODEL["pairing_provisions_air_keys"])
        self.assertFalse(model.AUTH_MODEL["pairing_key_provisioning_known"])
        self.assertIsNone(model.AUTH_MODEL["cloned_rc3_sn_accepted"])
        self.assertFalse(model.AUTH_MODEL["peer_hash_is_cryptographic"])
        self.assertFalse(model.AUTH_MODEL["air_relay_direct_or_via_goggles_known"])


class LiveRcn3NegativeAssertionsTests(unittest.TestCase):
    def test_live_rcn3_session_negatives(self):
        live = model.LIVE_RCN3_SESSION
        self.assertEqual(live["identity_0x0e"], "rc151b rc ver.a")
        self.assertEqual(live["identity_0x06"], "rc151")
        self.assertEqual(live["response_06_01_len"], 25)
        self.assertEqual(live["response_06_27_len"], 45)
        self.assertNotEqual(live["response_06_01_len"], live["public_expected_06_01_len"])
        self.assertNotEqual(live["response_06_27_len"], live["public_expected_06_27_len"])
        self.assertFalse(live["fast_mode_06_24_sent"])
        self.assertFalse(live["pairing_commands_sent"])
        self.assertEqual(live["top_port_passive_bytes"], 0)

    def test_rcn3_not_proven_pairable_to_goggles(self):
        state = model.CURRENT_EVIDENCE_STATE
        self.assertFalse(state.rcn3_pairable_to_goggles_proven)
        self.assertFalse(state.rcn3_motion3_phy_equivalence_proven)
        self.assertIn(
            "rcn3_pairable_to_goggles_proven",
            model.evaluate_gap(state).unmet_conditions,
        )


class GapModelTests(unittest.TestCase):
    def test_current_evidence_blocks_all_layers_and_is_not_feasible(self):
        report = model.evaluate_gap()
        self.assertFalse(report.feasible)
        self.assertEqual(report.blocked_layers, model.LAYER_ORDER)
        self.assertEqual(report.unmet_conditions, tuple(c.key for c in model.CONDITIONS))
        self.assertEqual(report.satisfied_conditions, ())
        for layer in ("PHY_RADIO", "PAIRING_KEYS", "ATTESTATION_AUTH", "AIR_RELAY"):
            self.assertIn(layer, report.blocked_layers)

    def test_recommendation_is_do_not_attempt(self):
        rec = model.radio_spoof_recommendation()
        self.assertIn("DO NOT ATTEMPT", rec)
        self.assertIn("owner-gated shielded", rec)

    def test_gap_model_is_falsifiable_with_hypothetical_evidence(self):
        # Consistency check only: proves flags are wired, not that evidence exists.
        hypothetical = model.with_hypothetical_all_evidence()
        self.assertNotEqual(hypothetical, model.CURRENT_EVIDENCE_STATE)
        report = model.evaluate_gap(hypothetical)
        self.assertTrue(report.feasible)
        self.assertEqual(report.blocked_layers, ())
        self.assertEqual(report.unmet_conditions, ())
        self.assertIn("HYPOTHETICAL", model.radio_spoof_recommendation(hypothetical))
        self.assertIn("not an authorization to transmit", model.radio_spoof_recommendation(hypothetical))

    def test_missing_evidence_register_covers_key_gaps(self):
        blob = "\n".join(model.MISSING_EVIDENCE)
        for needle in (
            "RF SoC",
            "pairing/link to goggles",
            "root/ADB/firmware",
            "hopping sequence",
            "AES-CCM/ECB",
            "cloned RC3 SN",
            "relay",
            "Neo 2 Manual/Custom",
            "wlm_product_type_table",
            "Mode 4",
            "06/24 01",
        ):
            self.assertIn(needle, blob)

    def test_doc_discrepancies_are_recorded(self):
        blob = "\n".join(model.KNOWN_DOC_DISCREPANCIES)
        self.assertIn("WM1695", blob)
        self.assertIn("0x0102/0x0605", blob)
        self.assertIn("type=6", blob)


class TrackBoundaryCrossCheckTests(unittest.TestCase):
    def test_all_four_tracks_present_and_do_not_prove_radio_spoof(self):
        self.assertEqual(len(model.TRACK_BOUNDARIES), 4)
        for track in model.TRACK_BOUNDARIES.values():
            self.assertFalse(track.proves_radio_spoof, track.track_id)
            self.assertFalse(track.modifies_rcn3_firmware, track.track_id)

    def test_only_real_rc3_bridge_uses_real_radio(self):
        radio_tracks = [
            t.track_id for t in model.TRACK_BOUNDARIES.values() if t.uses_real_rc3_radio
        ]
        self.assertEqual(radio_tracks, ["T3_goggles_rc3_bridge"])
        t3 = model.track_boundary("T3_goggles_rc3_bridge")
        self.assertTrue(t3.requires_root_goggles)
        self.assertIn("does not prove RC-N3", t3.what_it_does_not_prove)

    def test_ui_spoof_is_only_ui_state_boundary(self):
        t4 = model.track_boundary("T4_goggles_ui_spoof")
        self.assertEqual(t4.boundary_layer, "GOGGLES_UI_STATE")
        self.assertTrue(t4.requires_root_goggles)
        self.assertFalse(t4.uses_real_rc3_radio)
        self.assertIn("UI/state is not radio", t4.what_it_does_not_prove)

    def test_host_hid_tracks_are_host_only(self):
        for tid in ("T1_pc_hid", "T2_mobile_bridge"):
            track = model.track_boundary(tid)
            self.assertTrue(track.boundary_layer.startswith("HOST_HID"))
            self.assertFalse(track.requires_root_goggles)
            self.assertFalse(track.uses_real_rc3_radio)

    def test_tracks_cover_no_radio_spoof_conditions(self):
        coverage = model.track_radio_condition_coverage()
        self.assertEqual(set(coverage), set(model.TRACK_BOUNDARIES))
        for tid, conditions in coverage.items():
            self.assertEqual(conditions, (), tid)


if __name__ == "__main__":
    unittest.main()
