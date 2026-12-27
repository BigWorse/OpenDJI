"""Offline unittests for the RC-N3 radio-spoof feasibility/gap model.

All tests are pure CPU/offline; no hardware, USB, serial, ADB, or RF I/O.
They verify the knowledge model, synthetic protocol helpers, saved-log fixtures,
and negative assertions -- not working radio. Some tests are explicitly marked
regression tripwires: they lock the documented model state, not physical proof
(e.g. they cannot prove that an air AEAD does not exist).
"""

from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

try:  # package import when run via unittest discover from the package parent
    from . import model
except ImportError:  # direct execution from inside the package directory
    import model  # type: ignore[no-redef]

FIXTURES = Path(__file__).with_name("fixtures")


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
        # Model invariant + cited external negative search (not test proof).
        fpv = model.IDENTITIES["fpv_rc3"]
        self.assertIsNone(fpv.product_code)
        self.assertFalse(fpv.confirmed_public_product_code)
        self.assertEqual(fpv.module_strings, ("rc171",))
        self.assertEqual(fpv.module_string_label, model.STATIC)
        self.assertIsNone(model.public_product_code_lookup("RC171"))
        self.assertIsNone(model.public_product_code_lookup("rc171"))
        self.assertFalse(model.rc171_is_confirmed_public_product_code())
        self.assertFalse(model.RC171_CONFIRMED_PUBLIC_PRODUCT_CODE)
        searches = "\n".join(
            f"{s.claim} {s.sources} {s.label} {s.caveat}"
            for s in model.PUBLIC_NEGATIVE_SEARCHES
        )
        self.assertIn("RC171/rc171", searches)
        self.assertIn("YLabs-FPV/YStreamer", searches)
        self.assertIn("not reproduced by unit tests", searches)

    def test_display_name_labels_rc3_as_third_party(self):
        name = model.IDENTITIES["fpv_rc3"].display_name
        self.assertIn('third-party "RC 3"', name)
        self.assertNotIn('public "RC 3"', name)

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

    def test_rc2_neo2_combo_vs_goggles_combo_not_conflated(self):
        self.assertIn("RC 2", model.NEO2_COMPATIBLE_CONTROLLERS)
        self.assertIn("RC-N3", model.NEO2_COMPATIBLE_CONTROLLERS)
        self.assertIn("RC Motion 3", model.NEO2_COMPATIBLE_CONTROLLERS)
        self.assertIn("FPV Remote Controller 3", model.NEO2_COMPATIBLE_CONTROLLERS)
        self.assertNotIn("RC 2", model.GOGGLES_COMBO_CONTROLLERS)
        self.assertNotIn("RC-N3", model.GOGGLES_COMBO_CONTROLLERS)
        self.assertIn("RC Motion 3", model.GOGGLES_COMBO_CONTROLLERS)
        self.assertIn("FPV Remote Controller 3", model.GOGGLES_COMBO_CONTROLLERS)
        note = " ".join(model.IDENTITIES["rc2"].notes)
        self.assertIn("Neo 2-compatible", note)
        self.assertIn("not a Goggles 3/N3 GFSK controller", note)

    def test_rc2_shared_usb_pid_not_unique(self):
        self.assertIn("2ca3:1021", model.IDENTITIES["rc_motion_3"].usb_observations[0])
        self.assertIn("2ca3:1021", model.IDENTITIES["rc2"].usb_observations[0])

    def test_public_negative_searches_are_traceable_and_labeled(self):
        self.assertGreaterEqual(len(model.PUBLIC_NEGATIVE_SEARCHES), 4)
        for search in model.PUBLIC_NEGATIVE_SEARCHES:
            self.assertTrue(search.claim)
            self.assertTrue(search.sources)
            self.assertTrue(search.label)
            self.assertTrue(search.caveat)
            self.assertTrue(
                any(label in search.label for label in ("PUBLIC", "EXTERNAL"))
            )
        joined = "\n".join(s.claim + " " + s.caveat for s in model.PUBLIC_NEGATIVE_SEARCHES)
        self.assertIn("No public DJI documentation", joined)
        self.assertIn("EXTERNAL public RC3 captures", joined)


class DussIdentityMatchTests(unittest.TestCase):
    def test_motion3_observed_reply_matches_type5(self):
        match = model.match_rc_identity("NAVI rc221 20240812|110759")
        self.assertEqual(match, ("rc221", model.RcProductType.RC221))
        self.assertEqual(int(match[1]), 5)
        self.assertEqual(model.rc_type_name(5), "RC_TYPE_RC221 (Motion 3)")

    def test_rc171_string_matches_type6(self):
        self.assertEqual(
            model.match_rc_identity("rc171"),
            ("rc171", model.RcProductType.RC171),
        )
        self.assertEqual(
            model.match_rc_identity("prefix rc171 suffix"),
            ("rc171", model.RcProductType.RC171),
        )

    def test_strstr_is_unanchored_substring_and_case_sensitive(self):
        self.assertEqual(model.match_rc_identity("xxrc221yy")[1], 5)
        self.assertIsNone(model.match_rc_identity("RC171"))
        self.assertIsNone(model.match_rc_identity("RC221"))

    def test_rcn3_strings_do_not_match_goggle_rc_table(self):
        self.assertIsNone(model.match_rc_identity("rc151b rc ver.a"))
        self.assertIsNone(model.match_rc_identity("rc151"))
        self.assertIsNone(model.match_rc_identity("rc3221"))

    def test_identity_match_is_not_a_signature_tripwire(self):
        # Regression tripwire for documented model state.
        self.assertFalse(model.IDENTITY_MATCH_IS_SIGNATURE)
        self.assertFalse(model.AUTH_MODEL["identity_strstr_is_signature"])

    def test_agent_peer_namespace_is_separate_from_goggles_enum(self):
        record = model.new_agent_peer_record("7E7XM2J0031K3B", hash_id=0xAAF79AFE)
        self.assertEqual(int(record.type), 6)
        self.assertEqual(record.sta, 3)
        self.assertEqual(record.model, 4)
        self.assertEqual(record.flags, 7)
        self.assertIsInstance(record.type, model.AgentPeerType)
        self.assertNotIsInstance(record.type, model.RcProductType)
        # Even though both numeric values are 6, the agent record never yields
        # a goggle UI identity / rc171 enum.
        self.assertEqual(int(model.RcProductType.RC171), 6)
        self.assertIsNone(model.agent_peer_to_goggles_rc_type(record))
        self.assertEqual(
            model.match_rc_identity("rc171"),
            ("rc171", model.RcProductType.RC171),
        )

    def test_agent_peer_link_state_mirrors_model_byte(self):
        record = model.new_agent_peer_record("SN")
        linked1 = model.update_agent_peer_link_state(record, 1)
        self.assertEqual((linked1.sta, linked1.model), (1, 1))
        self.assertEqual(linked1.type, model.AgentPeerType.HARDCODED_DEFAULT)
        linked2 = model.update_agent_peer_link_state(linked1, 2)
        self.assertEqual((linked2.sta, linked2.model), (2, 2))
        cleared = model.update_agent_peer_link_state(linked2, 0)
        self.assertEqual(cleared.sta, 0)
        self.assertEqual(cleared.model, 2)  # only 1/2 mirror per update_dev

    def test_stick_helper_selection_ignores_identity_peer_type(self):
        for mode, needle in ((3, "171"), (6, "221"), (4, "1695")):
            self.assertIn(needle, model.stick_mode_helper(mode))
        record = model.new_agent_peer_record("SN")
        self.assertIsNone(model.agent_peer_to_goggles_rc_type(record))
        # Selection is purely from stick mode bits, not from peer record type.
        f3 = model.build_stick_frame([1024] * 5, mode=3)
        self.assertIn("171", model.stick_mode_helper(model.stick_mode(f3)))


class StickFrameTests(unittest.TestCase):
    def test_pack_unpack_neutral_and_arbitrary_channels(self):
        neutral = model.pack_channels([1024] * 5)
        self.assertEqual(model.unpack_channels(neutral), (1024,) * 5)
        values = (0, 364, 1024, 1684, 2047)
        blob = model.pack_channels(values)
        self.assertEqual(len(blob), 8)
        self.assertEqual(model.unpack_channels(blob), values)

    def test_pack_channels_rejects_bad_arity_type_and_range(self):
        with self.assertRaises(ValueError):
            model.pack_channels([1024] * 4)
        for bad in (-1, 2048, True, False, 1.5, "1024", None):
            with self.assertRaises(ValueError):
                model.pack_channels([bad, 1024, 1024, 1024, 1024])

    def test_semantic_channel_range_validator(self):
        model.validate_channel_range([364, 1024, 1684, 1024, 1024])
        for bad_channels in (
            [363, 1024, 1024, 1024, 1024],
            [1685, 1024, 1024, 1024, 1024],
            [True, 1024, 1024, 1024, 1024],
        ):
            with self.assertRaises(ValueError):
                model.validate_channel_range(bad_channels)
        model.validate_channel_range(
            [192, 992, 1792, 992, 992], min_value=192, max_value=1792
        )
        with self.assertRaises(ValueError):
            model.validate_channel_range([1024] * 4)

    def test_build_13_byte_stick_frame_mode3_and_mode6(self):
        # Builder/decoder behavior + external observed byte9=0x0c for mode3.
        f3 = model.build_stick_frame([1024] * 5, mode=3)
        f6 = model.build_stick_frame([1024] * 5, mode=6)
        self.assertEqual(len(f3), model.STICK_FRAME_LEN)
        self.assertEqual(f3[9], 0x0C)
        self.assertEqual(f6[9], 0x18)
        self.assertEqual(
            f3[9], model.STICK_LAYOUT_EVIDENCE["external_observed_mode3_byte9"]
        )
        self.assertEqual(model.stick_mode(f3), 3)
        self.assertEqual(model.stick_mode(f6), 6)

    def test_build_stick_frame_rejects_invalid_inputs(self):
        for bad_mode in (-1, 8, True, "3", None):
            with self.assertRaises(ValueError):
                model.build_stick_frame([1024] * 5, bad_mode)
        for bad_tail in (b"", b"\x00\x00", b"\x00\x00\x00\x00", "000", None):
            with self.assertRaises(ValueError):
                model.build_stick_frame([1024] * 5, 3, tail=bad_tail)
        for bad_flags in (-1, 256, True, "0"):
            with self.assertRaises(ValueError):
                model.build_stick_frame([1024] * 5, 3, flags=bad_flags)

    def test_stick_mode_reads_u32_at_offset9_bits2_to4(self):
        frame = bytearray(model.build_stick_frame([1024] * 5, mode=3))
        frame[12] = 0xFF  # high bytes must not leak into bits 2..4 of mode
        self.assertEqual(model.stick_mode(bytes(frame)), 3)
        with self.assertRaises(ValueError):
            model.stick_mode(b"\x00" * 12)

    def test_mode4_is_unknown_controller_and_unhandled_modes_none(self):
        self.assertIn("1695", model.stick_mode_helper(4))
        self.assertIn("unknown", model.stick_mode_helper(4).lower())
        for mode in (0, 1, 2, 5, 7):
            self.assertIsNone(model.stick_mode_helper(mode))

    def test_drop_condition_all_edge_cases(self):
        base = bytearray(model.build_stick_frame([1024] * 5, mode=7, flags=1))
        self.assertTrue(model.stick_frame_is_dropped(bytes(base)))
        # frame[12] bit 1 set suppresses drop
        f = bytearray(base)
        f[12] = 0x02
        self.assertFalse(model.stick_frame_is_dropped(bytes(f)))
        # other bits in frame[12] do not suppress drop by themselves
        f = bytearray(base)
        f[12] = 0xFD
        self.assertTrue(model.stick_frame_is_dropped(bytes(f)))
        # frame[0] other bits without bit0 do not trigger drop
        f = bytearray(base)
        f[0] = 0xFE
        self.assertFalse(model.stick_frame_is_dropped(bytes(f)))
        f[0] = 0x03  # bit0 still set
        self.assertTrue(model.stick_frame_is_dropped(bytes(f)))
        # modes 3/4/6 never satisfy the mode-7 drop condition
        for mode in (3, 4, 6):
            for flags in (0, 1, 0xFF):
                for tail in (b"\x00\x00\x00", b"\x00\x00\x02", b"\x00\x01\x00"):
                    frame = model.build_stick_frame(
                        [1024] * 5, mode=mode, flags=flags, tail=tail
                    )
                    self.assertFalse(model.stick_frame_is_dropped(frame))
        with self.assertRaises(ValueError):
            model.stick_frame_is_dropped(b"\x00" * 12)

    def test_13byte_layout_evidence_labeling(self):
        self.assertTrue(model.FRAME_LAYOUT_IS_STATIC_INFERENCE)
        self.assertFalse(model.FRAME_LAYOUT_PUBLIC_DJI_DOCS)
        self.assertTrue(model.FRAME_LAYOUT_HAS_EXTERNAL_CAPTURES)
        self.assertFalse(model.FRAME_LAYOUT_HAS_INTERNAL_LIVE_CAPTURE)
        self.assertFalse(model.FRAME_LAYOUT_HAS_RCN3_RADIO_CAPTURE)
        evidence = model.STICK_LAYOUT_EVIDENCE
        self.assertIn("STATIC", evidence["label"])
        self.assertIn("EXTERNAL", evidence["label"])
        self.assertFalse(evidence["public_dji_documentation"])
        self.assertTrue(evidence["external_public_rc3_captures"])
        self.assertIn("Riebart/dji-fpv-rc-3", evidence["external_sources"])
        self.assertIn("hambats/dji-fpv-remote3-gamepad", evidence["external_sources"])
        conflicts = "\n".join(evidence["conflicts"])
        self.assertIn("10 vs 11", conflicts)
        self.assertIn("192..1792", conflicts)
        self.assertIn("364..1684", conflicts)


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

    def test_rc_parameter_frame_validation_edges(self):
        for bad_channels in (
            (1024, 1024, 1024, 1024),  # wrong arity
            (-1, 1024, 1024, 1024, 1024),
            (65536, 1024, 1024, 1024, 1024),
            (True, 1024, 1024, 1024, 1024),
            (1.5, 1024, 1024, 1024, 1024),
        ):
            with self.assertRaises(ValueError):
                model.build_rc_parameter_frame(channels=bad_channels)
        for bad_flag in (-1, 256, True):
            with self.assertRaises(ValueError):
                model.build_rc_parameter_frame(flags_byte=bad_flag)
        with self.assertRaises(ValueError):
            model.decode_rc_parameter_frame(b"\x00" * 24)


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

    def test_wl_flags_0x80_roundtrip(self):
        payload = bytes([0x01, 0x02, 0x03])
        frame = model.build_wl_frame(payload, flags=0x80)
        self.assertEqual(frame[1], 0x80 | (len(payload) + 4))
        parsed = model.parse_wl_frame(frame)
        self.assertEqual(parsed.flags, 0x80)
        self.assertEqual(parsed.payload, payload)

    def test_wl_bad_checksum_rejected(self):
        frame = bytearray(model.build_wl_frame(bytes([0x04, 0x00, 0x00, 0x00])))
        frame[3] ^= 0xFF
        with self.assertRaises(ValueError):
            model.parse_wl_frame(bytes(frame))

    def test_wl_malformed_frames_rejected(self):
        with self.assertRaises(ValueError):
            model.parse_wl_frame(b"\x00\x04\x56\x00")
        with self.assertRaises(ValueError):
            model.parse_wl_frame(bytes([0x69, 0x03, 0x56, 0x00]))  # total_len < 4
        good = model.build_wl_frame(bytes([0x04, 0x00, 0x00, 0x00]))
        with self.assertRaises(ValueError):
            model.parse_wl_frame(good[:-1])  # truncated
        with self.assertRaises(ValueError):
            model.parse_wl_frame(good + b"\xAA")  # trailing rejected by default
        parsed = model.parse_wl_frame(good + b"\xAA", allow_trailing=True)
        self.assertEqual(parsed.payload, bytes([0x04, 0x00, 0x00, 0x00]))
        with self.assertRaises(ValueError):
            model.build_wl_frame(b"\x00" * 60)  # payload too long
        with self.assertRaises(ValueError):
            model.build_wl_frame("not-bytes")  # type: ignore[arg-type]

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

    def test_rm_malformed_and_trailing_frames(self):
        stick = model.build_stick_frame([1024] * 5, mode=3)
        good = model.build_rm_frame(model.RM_DATA_TYPE_STICK, stick)
        with self.assertRaises(ValueError):
            model.parse_rm_frame(b"\x00" * 7)
        with self.assertRaises(ValueError):
            model.parse_rm_frame(bytes([0x96, 0x06, 0x00, 0x00, 0x00, 0x02, 0x00]))
        with self.assertRaises(ValueError):
            model.parse_rm_frame(bytes([0x96, 0x08, 0x04, 0x00, 0x00, 0x02, 0x00]))
        with self.assertRaises(ValueError):
            model.parse_rm_frame(good[:-1])  # truncated
        with self.assertRaises(ValueError):
            model.parse_rm_frame(good + b"\xAA")  # trailing default rejected
        parsed = model.parse_rm_frame(good + b"\xAA", allow_trailing=True)
        self.assertEqual(parsed.body, stick)
        with self.assertRaises(ValueError):
            model.build_rm_frame(256, b"")
        with self.assertRaises(ValueError):
            model.build_rm_frame(2, "not-bytes")  # type: ignore[arg-type]

    def test_local_frame_layer_accepts_recomputed_checksum(self):
        # Behavior proof that the local model has only an additive checksum,
        # no AEAD/MAC field at this layer. It does NOT prove anything about the
        # over-the-air GFSK security layer.
        payload = bytearray([0x04, 0x00, 0x00, 0x00])
        wl = bytearray(model.build_wl_frame(bytes(payload)))
        wl[4 + 1] = 0x77
        wl[3] = sum(wl[4:]) & 0xFF  # recompute additive checksum
        parsed = model.parse_wl_frame(bytes(wl))
        self.assertEqual(parsed.payload[1], 0x77)

        stick = bytearray(model.build_stick_frame([1024] * 5, mode=3))
        rm = bytearray(model.build_rm_frame(model.RM_DATA_TYPE_STICK, bytes(stick)))
        rm[7 + 0] = 0x01  # body byte 0 (flags)
        rm[3:5] = (sum(rm[5:]) & 0xFFFF).to_bytes(2, "little")
        parsed_rm = model.parse_rm_frame(bytes(rm))
        self.assertEqual(parsed_rm.body[0], 0x01)

    def test_local_checksum_only_documented_tripwire(self):
        # Regression tripwire, not proof of absence of air AEAD.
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
        for op in model.PAIR_START_OPCODES:
            self.assertEqual(model.pairing_action(op), "start")
        self.assertEqual(model.pairing_action(4), "status_variant")
        self.assertIsNone(model.pairing_action(9))

    def test_pairing_wl_payloads_and_checksums(self):
        self.assertEqual(model.pairing_wl_payload("start"), b"\x04\x00\x00\x01")
        self.assertEqual(model.pairing_wl_payload("cancel"), b"\x04\x00\x00\x02")
        self.assertEqual(model.wl_checksum(b"\x04\x00\x00\x01"), 0x05)
        self.assertEqual(model.wl_checksum(b"\x04\x00\x00\x02"), 0x06)
        with self.assertRaises(ValueError):
            model.pairing_wl_payload("status_query")

    def test_pairing_wl_header_requires_explicit_variant(self):
        with self.assertRaises(TypeError):
            model.build_pairing_wl_frame("start")  # type: ignore[call-arg]
        with self.assertRaises(ValueError):
            model.build_pairing_wl_frame("start", header_variant="bogus")

    def test_pairing_wl_header_candidates_explicit_and_unverified(self):
        for action, payload in (
            ("start", b"\x04\x00\x00\x01"),
            ("cancel", b"\x04\x00\x00\x02"),
        ):
            candidates = {
                c.variant: c for c in model.build_pairing_wl_frame_candidates(action)
            }
            self.assertEqual(
                set(candidates),
                {
                    model.PAIR_WL_HEADER_VARIANT_PAYLOAD_PLUS_4,
                    model.PAIR_WL_HEADER_VARIANT_SOURCE_0X44,
                },
            )
            plus4 = candidates[model.PAIR_WL_HEADER_VARIANT_PAYLOAD_PLUS_4]
            src44 = candidates[model.PAIR_WL_HEADER_VARIANT_SOURCE_0X44]
            self.assertEqual(plus4.byte1, 0x48)
            self.assertEqual(plus4.frame[1], 0x48)
            self.assertEqual(src44.byte1, 0x44)
            self.assertEqual(src44.frame[1], 0x44)
            self.assertEqual(plus4.payload, payload)
            self.assertEqual(src44.payload, payload)
            self.assertEqual(plus4.checksum, model.wl_checksum(payload))
            self.assertEqual(src44.checksum, model.wl_checksum(payload))
            self.assertTrue(plus4.parser_consistent)
            self.assertFalse(src44.parser_consistent)
            self.assertFalse(plus4.live_verified)
            self.assertFalse(src44.live_verified)
            self.assertIn("not live-verified", plus4.note)
            self.assertIn("not live-verified", src44.note)
            self.assertEqual(plus4.frame[2:], src44.frame[2:])
            # Parser behavior matches the §3.1 length/checksum definition.
            parsed = model.parse_wl_frame(plus4.frame)
            self.assertEqual(parsed.payload, payload)
            self.assertEqual(parsed.data_type, model.WL_DATA_TYPE_PAIR_ACK)
            with self.assertRaises(ValueError):
                model.parse_wl_frame(src44.frame)

    def test_pair_state_mapping_and_rf_closed(self):
        self.assertEqual(
            [model.pairing_state_for_rf_state(s) for s in range(5)],
            [3, 4, 6, 3, 5],
        )
        self.assertEqual(model.pairing_state_for_rf_state(7), 8)
        self.assertEqual(model.PAIR_RF_CLOSED_STATE, 3)
        self.assertEqual(model.PAIR_MONITOR_PERIOD_S, 1)

    def test_pair_header_discrepancy_is_explicit_tripwire(self):
        self.assertTrue(
            any(
                "0x44" in d and "0x48" in d and "payload_len+4" in d
                for d in model.KNOWN_DOC_DISCREPANCIES
            )
        )


class GfskPhyFactsTests(unittest.TestCase):
    def test_fcc_motion3_primary_facts_and_label(self):
        fcc = model.FCC_MOTION3
        self.assertEqual(fcc["evidence_label"], model.EVIDENCE_LABELS["fcc_motion3"])
        self.assertIn("PUBLIC", fcc["evidence_label"])
        self.assertIn("primary regulatory", fcc["evidence_label"])
        self.assertNotIn("EXTERNAL", fcc["evidence_label"])
        self.assertEqual(model.AUTH_MODEL["fcc_evidence_label"], fcc["evidence_label"])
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

    def test_1403_aes_label_is_public_external_not_static(self):
        label = model.AUTH_MODEL["modem_1403_aes_evidence_label"]
        self.assertEqual(label, model.EVIDENCE_LABELS["modem_1403_aes"])
        self.assertIn("PUBLIC/EXTERNAL", label)
        self.assertIn("not reproduced", label)
        self.assertNotIn("STATIC", label)
        self.assertTrue(model.AUTH_MODEL["modem_1403_has_aes_ccm_ecb_code"])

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
        self.assertIn("PUBLIC/EXTERNAL", model.EVIDENCE_LABELS["goggles_nrf52810"])

    def test_auth_evidence_unverified_tripwire(self):
        # Regression tripwire for documented unknowns. It cannot prove whether
        # air AEAD/attestation exists; it only locks the model's unknown state.
        self.assertIsNone(model.AUTH_MODEL["air_frame_uses_aes_ccm"])
        self.assertIsNone(model.AUTH_MODEL["pairing_provisions_air_keys"])
        self.assertFalse(model.AUTH_MODEL["pairing_key_provisioning_known"])
        self.assertIsNone(model.AUTH_MODEL["cloned_rc3_sn_accepted"])
        self.assertFalse(model.AUTH_MODEL["peer_hash_is_cryptographic"])
        self.assertFalse(model.AUTH_MODEL["air_relay_direct_or_via_goggles_known"])


class LiveLogFixtureTests(unittest.TestCase):
    def test_probe_log_fixture_parses_live_identity_and_lengths(self):
        text = (FIXTURES / "01-probe.txt").read_text(encoding="utf-8")
        summary = model.analyze_probe_log(text)
        self.assertIn("rc151b rc ver.a", summary.identities)
        self.assertIn("rc151", summary.identities)
        self.assertIn("Sparrow", summary.tm_strings)
        self.assertTrue(summary.response_lens_06_01)
        self.assertEqual(set(summary.response_lens_06_01), {25})
        self.assertTrue(summary.response_lens_06_27)
        self.assertEqual(set(summary.response_lens_06_27), {45})
        self.assertTrue(summary.push_lens_06_1e)
        self.assertEqual(set(summary.push_lens_06_1e), {6})
        self.assertFalse(summary.tx_has_06_24)
        self.assertFalse(summary.tx_has_06_2f)
        self.assertNotIn("06/24", summary.tx_commands)
        self.assertNotIn("06/2f", summary.tx_commands)
        self.assertTrue(any("ttyACM1" in s for s in summary.passive_sections))

    def test_sticks_log_fixture_and_live_constants_agree(self):
        text = (FIXTURES / "02-sticks.txt").read_text(encoding="utf-8")
        summary = model.analyze_probe_log(text)
        self.assertEqual(set(summary.response_lens_06_01), {25})
        self.assertEqual(set(summary.response_lens_06_27), {45})
        self.assertEqual(set(summary.push_lens_06_1e), {6})
        self.assertFalse(summary.tx_has_06_24)
        self.assertFalse(summary.tx_has_06_2f)
        # Saved fixture agrees with the high-level live summary constants.
        self.assertEqual(
            set(summary.response_lens_06_01),
            {model.LIVE_RCN3_SESSION["response_06_01_len"]},
        )
        self.assertEqual(
            set(summary.response_lens_06_27),
            {model.LIVE_RCN3_SESSION["response_06_27_len"]},
        )
        self.assertEqual(
            set(summary.push_lens_06_1e),
            {model.LIVE_RCN3_SESSION["push_06_1e_len"]},
        )
        self.assertFalse(model.LIVE_RCN3_SESSION["fast_mode_06_24_sent"])
        self.assertFalse(model.LIVE_RCN3_SESSION["pairing_commands_sent"])

    def test_top_port_fixture_is_passive_zero(self):
        text = (FIXTURES / "03-top-passive.txt").read_text(encoding="utf-8")
        self.assertIn("passive_bytes 0", text)
        self.assertIn("0xff 0xf0 0x0", text)
        self.assertEqual(model.LIVE_RCN3_SESSION["top_port_passive_bytes"], 0)

    def test_log_parser_detects_forbidden_tx_commands_in_synthetic_line(self):
        base = (FIXTURES / "01-probe.txt").read_text(encoding="utf-8")
        fake_tx_06_24 = (
            "=== fake TX 550e04662a060353400624010d68 "
            "(2a->06 seq=0x5303 t=0x40 0x06/0x24 [1B] 01)\n"
        )
        summary = model.analyze_probe_log(base + fake_tx_06_24)
        self.assertTrue(summary.tx_has_06_24)
        self.assertFalse(summary.tx_has_06_2f)
        fake_tx_06_2f = (
            "=== fake TX 550e04662a06035340062f010d68 "
            "(2a->06 seq=0x5304 t=0x40 0x06/0x2f [1B] 01)\n"
        )
        summary2 = model.analyze_probe_log(base + fake_tx_06_2f)
        self.assertTrue(summary2.tx_has_06_2f)

    def test_live_rcn3_session_negatives_are_model_state(self):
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
    def test_condition_metadata_and_state_fields_are_consistent(self):
        keys = [c.key for c in model.CONDITIONS]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(tuple(keys), model.CONDITION_KEYS)
        self.assertEqual(set(model.CONDITION_MAP), set(keys))
        state_fields = {f.name for f in model.RadioEvidenceState.__dataclass_fields__.values()}
        self.assertEqual(state_fields, set(keys))
        for condition in model.CONDITIONS:
            self.assertIn(condition.layer, model.LAYER_ORDER)
            self.assertTrue(condition.description)
            self.assertIs(model.condition_by_key(condition.key), condition)
        self.assertEqual(len(model.LAYER_ORDER), 5)
        self.assertEqual(
            {c.layer for c in model.CONDITIONS},
            set(model.LAYER_ORDER),
        )
        with self.assertRaises(KeyError):
            model.condition_by_key("does_not_exist")

    def test_current_evidence_blocks_all_five_layers_and_is_not_feasible(self):
        report = model.evaluate_gap()
        self.assertFalse(report.feasible)
        self.assertEqual(report.blocked_layers, model.LAYER_ORDER)
        self.assertEqual(len(report.blocked_layers), 5)
        self.assertEqual(report.unmet_conditions, model.CONDITION_KEYS)
        self.assertEqual(report.satisfied_conditions, ())

    def test_recommendation_is_do_not_attempt(self):
        rec = model.radio_spoof_recommendation()
        self.assertIn("DO NOT ATTEMPT", rec)
        self.assertIn("owner-gated shielded", rec)
        gates = model.SAFETY_GATES
        self.assertIn("controller_goggles_only", gates)
        self.assertIn("props_off_bench_with_aircraft_on", gates)
        self.assertIn("Aircraft powered off and disconnected", gates["controller_goggles_only"])
        self.assertIn("aircraft powered on", gates["props_off_bench_with_aircraft_on"])
        self.assertIn("Explicit owner gate only", gates["props_off_bench_with_aircraft_on"])
        self.assertIn("physical kill switch", gates["props_off_bench_with_aircraft_on"])
        self.assertNotEqual(
            gates["controller_goggles_only"], gates["props_off_bench_with_aircraft_on"]
        )

    def test_each_single_condition_isolated_blocks_only_its_layer(self):
        full = model.with_hypothetical_all_evidence()
        self.assertTrue(model.evaluate_gap(full).feasible)
        for condition in model.CONDITIONS:
            with self.subTest(condition=condition.key):
                state = replace(full, **{condition.key: False})
                report = model.evaluate_gap(state)
                self.assertFalse(report.feasible)
                self.assertEqual(report.unmet_conditions, (condition.key,))
                self.assertEqual(report.blocked_layers, (condition.layer,))
                self.assertEqual(
                    set(report.satisfied_conditions),
                    set(model.CONDITION_KEYS) - {condition.key},
                )

    def test_each_layer_isolated_blocks_that_layer(self):
        full = model.with_hypothetical_all_evidence()
        for layer in model.LAYER_ORDER:
            layer_keys = tuple(c.key for c in model.CONDITIONS if c.layer == layer)
            self.assertTrue(layer_keys)
            state = replace(full, **{key: False for key in layer_keys})
            report = model.evaluate_gap(state)
            self.assertFalse(report.feasible)
            self.assertEqual(report.blocked_layers, (layer,))
            self.assertEqual(report.unmet_conditions, layer_keys)

    def test_feasible_only_when_all_eleven_conditions_set(self):
        full = model.with_hypothetical_all_evidence()
        self.assertEqual(len(model.CONDITIONS), 11)
        for field_name in model.CONDITION_KEYS:
            self.assertTrue(getattr(full, field_name))
        report = model.evaluate_gap(full)
        self.assertTrue(report.feasible)
        self.assertEqual(report.blocked_layers, ())
        self.assertEqual(report.unmet_conditions, ())
        self.assertEqual(report.satisfied_conditions, model.CONDITION_KEYS)

    def test_gap_model_is_falsifiable_with_hypothetical_evidence(self):
        # Consistency check only: proves flags are wired, not that evidence exists.
        hypothetical = model.with_hypothetical_all_evidence()
        self.assertNotEqual(hypothetical, model.CURRENT_EVIDENCE_STATE)
        self.assertIn("HYPOTHETICAL", model.radio_spoof_recommendation(hypothetical))
        self.assertIn(
            "not an authorization to transmit",
            model.radio_spoof_recommendation(hypothetical),
        )

    def test_missing_evidence_register_covers_key_gaps_tripwire(self):
        blob = "\n".join(model.MISSING_EVIDENCE)
        for needle in (
            "RF SoC",
            "pairing/link to goggles",
            "root/ADB/firmware",
            "hopping sequence",
            "PUBLIC/EXTERNAL",
            "cloned RC3 SN",
            "relay",
            "Neo 2 Manual/Custom",
            "wlm_product_type_table",
            "Mode 4",
            "public DJI documentation",
            "EXTERNAL public RC3 captures",
            "192..1792",
            "0x48",
            "06/24 01",
        ):
            self.assertIn(needle, blob)

    def test_doc_discrepancies_are_recorded_tripwire(self):
        blob = "\n".join(model.KNOWN_DOC_DISCREPANCIES)
        self.assertIn("0x44", blob)
        self.assertIn("0x48", blob)
        self.assertIn("AgentPeerType vs RcProductType", blob)
        self.assertIn("public DJI documentation", blob)
        self.assertIn("EXTERNAL public RC3 captures", blob)
        self.assertIn("WM1695", blob)
        self.assertIn("0x0102/0x0605", blob)


class TrackBoundaryCrossCheckTests(unittest.TestCase):
    def _assert_track_condition_consistency(self, track):
        proved = set(track.proves_conditions)
        excluded = set(track.does_not_prove_conditions)
        self.assertTrue(proved <= set(model.CONDITION_KEYS), track.track_id)
        self.assertTrue(excluded <= set(model.CONDITION_KEYS), track.track_id)
        self.assertEqual(proved & excluded, set(), track.track_id)
        self.assertEqual(track.proves_radio_spoof, bool(track.proves_conditions))
        self.assertEqual(track.proves_radio_spoof, bool(proved))
        if not proved:
            # Empty proves list is explicit and all model radio conditions are
            # listed in does_not_prove_conditions (documented non-claim).
            self.assertEqual(excluded, set(model.CONDITION_KEYS), track.track_id)

    def test_all_four_tracks_present_and_do_not_prove_radio_spoof(self):
        self.assertEqual(len(model.TRACK_BOUNDARIES), 4)
        for track in model.TRACK_BOUNDARIES.values():
            self._assert_track_condition_consistency(track)
            self.assertFalse(track.proves_radio_spoof, track.track_id)
            self.assertFalse(track.modifies_rcn3_firmware, track.track_id)
            self.assertTrue(track.evidence_status)
            self.assertTrue(track.static_or_external or track.hypothesis)

    def test_track_coverage_is_derived_and_not_hardcoded(self):
        coverage = model.track_radio_condition_coverage()
        noncoverage = model.track_explicit_non_coverage()
        self.assertEqual(set(coverage), set(model.TRACK_BOUNDARIES))
        for tid, track in model.TRACK_BOUNDARIES.items():
            self.assertEqual(coverage[tid], track.proves_conditions)
            self.assertEqual(noncoverage[tid], track.does_not_prove_conditions)
            self.assertEqual(coverage[tid], ())
        replaced = replace(
            model.track_boundary("T1_pc_hid"),
            proves_conditions=("rcn3_radio_soc_identified",),
            does_not_prove_conditions=tuple(
                k for k in model.CONDITION_KEYS if k != "rcn3_radio_soc_identified"
            ),
        )
        self.assertTrue(replaced.proves_radio_spoof)
        with mock.patch.dict(model.TRACK_BOUNDARIES, {"T1_pc_hid": replaced}):
            patched_coverage = model.track_radio_condition_coverage()
        self.assertEqual(
            patched_coverage["T1_pc_hid"], ("rcn3_radio_soc_identified",)
        )
        # Restored after context manager: not hardcoded to an empty literal.
        self.assertEqual(model.track_radio_condition_coverage()["T1_pc_hid"], ())

    def test_only_real_rc3_bridge_uses_real_radio_with_external_caveat(self):
        radio_tracks = [
            t.track_id for t in model.TRACK_BOUNDARIES.values() if t.uses_real_rc3_radio
        ]
        self.assertEqual(radio_tracks, ["T3_goggles_rc3_bridge"])
        t3 = model.track_boundary("T3_goggles_rc3_bridge")
        self.assertTrue(t3.requires_root_goggles)
        self.assertIn("EXTERNAL public precedent", t3.what_it_proves)
        self.assertIn("not been validated against a real RC3", t3.what_it_proves)
        self.assertIn("OFFLINE/SYNTHETIC", t3.evidence_status)
        self.assertIn("EXTERNAL", t3.evidence_status)
        self.assertIn("does not prove RC-N3", t3.what_it_does_not_prove)

    def test_ui_spoof_is_static_ui_state_only_not_deployed(self):
        t4 = model.track_boundary("T4_goggles_ui_spoof")
        self.assertEqual(t4.boundary_layer, "GOGGLES_UI_STATE")
        self.assertTrue(t4.requires_root_goggles)
        self.assertFalse(t4.uses_real_rc3_radio)
        self.assertIn("NOT deployed/tested", t4.what_it_proves)
        self.assertIn("STATIC design, cross-built not deployed/tested", t4.evidence_status)
        self.assertIn("UI/state is not radio", t4.what_it_does_not_prove)
        self.assertIn("Aircraft off/disconnected", t4.what_it_does_not_prove)

    def test_host_hid_tracks_state_limits_honestly(self):
        t1 = model.track_boundary("T1_pc_hid")
        self.assertTrue(t1.boundary_layer.startswith("HOST_HID"))
        self.assertFalse(t1.requires_root_goggles)
        self.assertFalse(t1.uses_real_rc3_radio)
        self.assertIn("not yet verified", t1.what_it_proves)
        self.assertIn("LIVE", t1.evidence_status)
        self.assertIn("OFFLINE/STATIC", t1.evidence_status)
        self.assertIn("HYPOTHESIS", t1.evidence_status)

        t2 = model.track_boundary("T2_mobile_bridge")
        self.assertTrue(t2.boundary_layer.startswith("HOST_HID"))
        self.assertFalse(t2.requires_root_goggles)
        self.assertFalse(t2.uses_real_rc3_radio)
        self.assertIn("HYPOTHESIS until tested", t2.what_it_proves)
        self.assertIn("no public direct RC-N3->Android system-HID app", t2.what_it_proves)
        self.assertIn("OFFLINE DESIGN + HYPOTHESIS", t2.evidence_status)
        self.assertEqual(t2.live_verified, ())
        self.assertIn("Android USB-OTG host can read RC-N3 DUML", " ".join(t2.hypothesis))


if __name__ == "__main__":
    unittest.main()
