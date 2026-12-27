"""Offline synthetic tests for the RC3 13-byte -> HID reference bridge.

No hardware, /dev, USB, ADB, SPI or RF access. All frames are synthesized here.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from rc3_bridge.__main__ import main as cli_main  # noqa: E402
from rc3_bridge.compat_matrix import (  # noqa: E402
    PROFILES,
    candidates_for_length,
    length_is_ambiguous,
    render_markdown,
)
from rc3_bridge.hid_map import (  # noqa: E402
    AXIS_RANGE,
    CAL_CAPTURE,
    CAL_HAMBATS,
    HidCalibration,
    HidMapper,
    STICK_MODE_CHANNELS,
)
from rc3_bridge.rc3_protocol import (  # noqa: E402
    FrameError,
    decode_duss_parameter_payload,
    decode_rm_frame,
    decode_stick_payload,
    encode_duss_parameter_payload,
    encode_rm_frame,
    encode_stick_payload,
    extract_rm_frame,
)
from rc3_bridge.simulator import VirtualGamepad  # noqa: E402


def raw_rm_from_payload(payload: bytes, data_type: int = 2, seq: int = 0) -> bytes:
    """Build a 20-byte RM frame from arbitrary (e.g. other0/unknown) payload."""
    frame = bytearray(20)
    frame[0] = 0x96
    frame[1:3] = (20).to_bytes(2, "little")
    frame[5] = data_type
    frame[6] = seq
    frame[7:20] = payload
    checksum = sum(frame[5:20]) & 0xFFFF
    frame[3:5] = checksum.to_bytes(2, "little")
    return bytes(frame)


class ProtocolTests(unittest.TestCase):
    def test_pack_unpack_endpoints_center_and_offsets(self):
        for channels in (
            (192, 1792, 364, 1684, 1024),
            (992, 992, 192, 992, 992),
            (1024, 1024, 364, 1024, 1024),
            (0, 2047, 0, 2047, 0),
            (2047, 0, 2047, 0, 2047),
        ):
            payload = encode_stick_payload(channels, mode=3, state_b11=0x0C, buttons_b12=0x08)
            stick = decode_stick_payload(payload)
            self.assertEqual(stick.channels, channels)
            self.assertEqual(stick.raw, payload)
            self.assertEqual(stick.mode_bits, 3)
            self.assertEqual(stick.mode_byte, 0x0C)
            self.assertEqual(stick.mode_product, "rc171")
            self.assertEqual(stick.state_byte_raw, 0x0C)
            self.assertEqual(stick.buttons_byte, 0x08)

    def test_channel_bit_bleed_is_isolated(self):
        payload = encode_stick_payload((0, 2047, 0, 2047, 0), mode=3)
        self.assertEqual(decode_stick_payload(payload).channels, (0, 2047, 0, 2047, 0))
        payload = encode_stick_payload((2047, 0, 2047, 0, 2047), mode=3)
        self.assertEqual(decode_stick_payload(payload).channels, (2047, 0, 2047, 0, 2047))

    def test_mode_bits_3_4_6_and_unknown(self):
        cases = {3: 0x0C, 4: 0x10, 6: 0x18}
        for mode, expected_byte in cases.items():
            payload = encode_stick_payload((1024,) * 5, mode=mode)
            stick = decode_stick_payload(payload)
            self.assertEqual(stick.mode_byte, expected_byte)
            self.assertEqual(stick.mode_bits, mode)
        self.assertEqual(decode_stick_payload(encode_stick_payload((1024,) * 5, mode=3)).mode_product, "rc171")
        self.assertEqual(decode_stick_payload(encode_stick_payload((1024,) * 5, mode=6)).mode_product, "rc221")
        self.assertEqual(
            decode_stick_payload(encode_stick_payload((1024,) * 5, mode=4)).mode_product,
            "unresolved_mode4",
        )
        stick5 = decode_stick_payload(encode_stick_payload((1024,) * 5, mode=5))
        self.assertIn("unknown_stick_mode_5", stick5.warnings)
        stick3 = decode_stick_payload(encode_stick_payload((1024,) * 5, mode=3))
        self.assertIn("mode_3_rc171_expected", stick3.warnings)
        stick6 = decode_stick_payload(encode_stick_payload((1024,) * 5, mode=6))
        self.assertIn("mode_6_rc221_motion3", stick6.warnings)

    def test_raw_payload_and_tail_preserved(self):
        payload = encode_stick_payload(
            (1000, 1010, 1020, 1030, 1040),
            mode=3,
            flags=0x00,
            switches_b10=0xAA,
            state_b11=0x55,
            buttons_b12=0x80,
        )
        stick = decode_stick_payload(payload)
        self.assertEqual(stick.raw, payload)
        self.assertEqual(stick.tail_bytes, (0xAA, 0x55, 0x80))
        self.assertEqual(stick.switches_hambats, 0xAA)
        self.assertIn("both_b10_and_b11_nonzero_tail_layout_needs_correlation", stick.warnings)

    def test_wrong_lengths_are_rejected(self):
        good = encode_stick_payload((1024,) * 5, mode=3)
        for bad in (b"", good[:12], good + b"\x00", bytes(25)):
            with self.assertRaises(FrameError):
                decode_stick_payload(bad)
        with self.assertRaises(FrameError):
            decode_duss_parameter_payload(good)
        with self.assertRaises(FrameError):
            encode_stick_payload((1, 2, 3, 4))
        with self.assertRaises(FrameError):
            encode_stick_payload((1, 2, 3, 4, 2048))

    def test_rm_frame_checksum_covers_full_u16(self):
        payload = encode_stick_payload(
            (1684, 1684, 1684, 1684, 1684), mode=3, state_b11=0x0C, buttons_b12=0x08
        )
        frame = encode_rm_frame(payload, data_type=2, seq=7)
        self.assertEqual(frame[0], 0x96)
        self.assertEqual(frame[1:3], b"\x14\x00")
        stored = int.from_bytes(frame[3:5], "little")
        self.assertGreater(stored, 0xFF)  # high byte is non-zero and must be checked
        self.assertEqual(stored, sum(frame[5:20]) & 0xFFFF)
        parsed = decode_rm_frame(frame)
        self.assertTrue(parsed.checksum_ok)
        self.assertEqual(parsed.record_type, "stick")
        self.assertEqual(parsed.raw, frame)
        self.assertEqual(parsed.payload, payload)
        self.assertIsNotNone(parsed.stick)
        self.assertEqual(parsed.stick.channels, (1684, 1684, 1684, 1684, 1684))
        # Flipping either checksum byte or payload must fail.
        for bad in (
            frame[:3] + bytes([frame[3] ^ 0x01]) + frame[4:],
            frame[:4] + bytes([frame[4] ^ 0x01]) + frame[5:],
            frame[:10] + bytes([frame[10] ^ 0x01]) + frame[11:],
        ):
            result = decode_rm_frame(bad)
            self.assertFalse(result.checksum_ok)
            self.assertEqual(result.record_type, "bad_checksum")
            self.assertIsNone(result.stick)

    def test_rm_wrapper_malformed_rejected(self):
        frame = encode_rm_frame(encode_stick_payload((1024,) * 5, mode=3))
        with self.assertRaises(FrameError):
            decode_rm_frame(frame[:19])
        with self.assertRaises(FrameError):
            decode_rm_frame(b"\x69" + frame[1:])
        with self.assertRaises(FrameError):
            decode_rm_frame(frame[:1] + b"\x13\x00" + frame[3:])

    def test_other0_and_unknown_classification(self):
        # Synthetic other0-like record matching the documented signature bytes.
        payload = bytearray(13)
        payload[0] = 0x01
        payload[8] = 0x80
        payload[9] = 0x1C
        payload[10] = 0xEE
        payload[11] = 0xAA
        frame = raw_rm_from_payload(bytes(payload))
        self.assertEqual(frame[4], 0x02)
        parsed = decode_rm_frame(frame)
        self.assertTrue(parsed.checksum_ok)
        self.assertEqual(parsed.record_type, "other0")
        self.assertIsNone(parsed.stick)
        self.assertIn("other0_signature_public", parsed.warnings)

        # Out-of-range channel values are unknown, not stick data.
        bad_payload = encode_stick_payload((0, 0, 0, 0, 0), mode=3)
        unknown = decode_rm_frame(raw_rm_from_payload(bad_payload))
        self.assertTrue(unknown.checksum_ok)
        self.assertEqual(unknown.record_type, "unknown")
        self.assertIsNotNone(unknown.stick)  # raw diagnostic decode preserved
        self.assertIn("channel_outside_valid_range_192_1792", unknown.warnings)

        # Riebart's stricter 344..1704 rule can be selected explicitly.
        strict_unknown = decode_rm_frame(
            raw_rm_from_payload(encode_stick_payload((200, 1024, 1024, 1024, 1024), mode=3)),
            valid_range=(344, 1704),
        )
        self.assertEqual(strict_unknown.record_type, "unknown")
        self.assertIn("channel_outside_capture_range_344_1704", strict_unknown.warnings)
        # Both public endpoint scales are accepted by the default union range.
        for endpoints in ((192, 1792, 192, 1792, 992), (364, 1684, 364, 1684, 1024)):
            parsed_endpoints = decode_rm_frame(
                raw_rm_from_payload(encode_stick_payload(endpoints, mode=3))
            )
            self.assertEqual(parsed_endpoints.record_type, "stick")

        # Wrong RM data_type is unknown even when payload shape is stick-like.
        non_stick_type = encode_rm_frame(encode_stick_payload((1024,) * 5, mode=3), data_type=1)
        parsed_type = decode_rm_frame(non_stick_type)
        self.assertEqual(parsed_type.record_type, "unknown")

    def test_extract_rm_frame_offsets_and_scan(self):
        frame = encode_rm_frame(encode_stick_payload((1024,) * 5, mode=3))
        self.assertEqual(extract_rm_frame(frame), (0, frame))
        slot = bytes(0x20) + frame + bytes(0x20)
        self.assertEqual(extract_rm_frame(slot), (0x20, frame))
        scanned = b"\x00\x11" * 7 + frame
        offset, found = extract_rm_frame(scanned)
        self.assertEqual(offset, 14)
        self.assertEqual(found, frame)
        self.assertIsNone(extract_rm_frame(b"\x00" * 64))
        bad = frame[:3] + bytes([frame[3] ^ 1]) + frame[4:]
        self.assertIsNone(extract_rm_frame(bad))

    def test_duss_25_byte_parameter_layout(self):
        neutral = encode_duss_parameter_payload()
        parsed = decode_duss_parameter_payload(neutral)
        self.assertEqual(parsed.channels, (0x0400,) * 5)
        self.assertEqual(parsed.flags_byte, 0)
        self.assertEqual(parsed.raw, neutral)
        self.assertEqual(parsed.warnings, ())

        flags = 0x80 | 0x10 | 0x08 | 0x02  # record=2, c1=1, c2=2, mode3way=1
        payload = encode_duss_parameter_payload(
            (1024, 1025, 1026, 1027, 1028), flags_byte=flags, tail=b"\x01\x02"
        )
        parsed = decode_duss_parameter_payload(payload)
        self.assertEqual(parsed.channels, (1024, 1025, 1026, 1027, 1028))
        self.assertEqual(parsed.record_code, 2)
        self.assertEqual(parsed.c1, 1)
        self.assertEqual(parsed.c2, 2)
        self.assertEqual(parsed.mode_3way_bit, 1)
        self.assertIn("tail_bytes_13_24_nonzero", parsed.warnings)
        self.assertIn("channel_not_0x0400_public_static_builder_is_neutral", parsed.warnings)


class HidMapperTests(unittest.TestCase):
    def test_neutral_report_and_byte_layout(self):
        mapper = HidMapper(stick_mode=2, calibration=CAL_HAMBATS)
        neutral = mapper.neutral_report()
        self.assertEqual((neutral.x, neutral.y, neutral.z, neutral.rz), (800, 1600, 800, 800))
        self.assertEqual((neutral.buttons_low, neutral.buttons_high, neutral.dial), (0, 0, 0))
        raw = neutral.to_bytes()
        self.assertEqual(len(raw), 11)
        self.assertEqual(raw, (800).to_bytes(2, "little") * 1 + (1600).to_bytes(2, "little")
                         + (800).to_bytes(2, "little") * 2 + b"\x00\x00\x00")

    def test_mode2_endpoints_directions_and_inversion(self):
        mapper = HidMapper(stick_mode=2, calibration=CAL_HAMBATS)
        # channels: ch0 rightX, ch1 rightY, ch2 leftY(throttle), ch3 leftX, ch4 wheel
        high = decode_stick_payload(
            encode_stick_payload((1792, 1792, 192, 1792, 992), mode=3)
        )
        report = mapper.map_stick(high)
        self.assertEqual((report.x, report.y, report.z, report.rz), (1600, 1600, 1600, 0))
        low = decode_stick_payload(
            encode_stick_payload((192, 192, 1792, 192, 992), mode=3)
        )
        report = mapper.map_stick(low)
        self.assertEqual((report.x, report.y, report.z, report.rz), (0, 0, 0, 1600))
        center = decode_stick_payload(encode_stick_payload((992, 992, 992, 992, 992), mode=3))
        report = mapper.map_stick(center)
        self.assertEqual((report.x, report.y, report.z, report.rz), (800, 800, 800, 800))

    def test_calibration_profiles_map_center_and_endpoints(self):
        mapper = HidMapper(stick_mode=2, calibration=CAL_CAPTURE)
        center = decode_stick_payload(
            encode_stick_payload((1024, 1024, 1024, 1024, 1024), mode=3)
        )
        report = mapper.map_stick(center)
        self.assertEqual((report.x, report.y, report.z, report.rz), (800, 800, 800, 800))
        ends = decode_stick_payload(
            encode_stick_payload((1684, 1684, 364, 1684, 1024), mode=3)
        )
        report = mapper.map_stick(ends)
        self.assertEqual((report.x, report.y, report.z, report.rz), (1600, 1600, 1600, 0))
        with self.assertRaises(ValueError):
            HidCalibration(100, 100, 200)
        with self.assertRaises(ValueError):
            HidCalibration(0, 2048, 2048)

    def test_stick_modes_1_to_4_axis_assignments(self):
        channels = (100, 300, 500, 700, 900)
        stick = decode_stick_payload(encode_stick_payload(channels, mode=3))
        for mode, indices in STICK_MODE_CHANNELS.items():
            self.assertEqual(sorted(indices), [0, 1, 2, 3])
            mapper = HidMapper(stick_mode=mode, calibration=CAL_HAMBATS)
            report = mapper.map_stick(stick, fresh=False)
            lx, ly, rx, ry = indices
            self.assertEqual(report.x, CAL_HAMBATS.scale(channels[lx]))
            self.assertEqual(report.y, AXIS_RANGE - CAL_HAMBATS.scale(channels[ly]))
            self.assertEqual(report.z, CAL_HAMBATS.scale(channels[rx]))
            self.assertEqual(report.rz, AXIS_RANGE - CAL_HAMBATS.scale(channels[ry]))
        with self.assertRaises(ValueError):
            HidMapper(stick_mode=5)

    def test_tail_layouts_buttons_and_heartbeat(self):
        payload = encode_stick_payload(
            (1024, 1024, 1024, 1024, 1024),
            mode=3,
            switches_b10=0x42,
            state_b11=0x24,
            buttons_b12=0x81,
        )
        stick = decode_stick_payload(payload)
        mapper = HidMapper(tail_layout="hambats", heartbeat_every=8)
        report = mapper.map_stick(stick)
        self.assertEqual(report.buttons_low, 0x81)
        self.assertEqual(report.buttons_high, 0x42)
        self.assertEqual(report.dial, 0)
        mapper2 = HidMapper(tail_layout="riebart", heartbeat_every=8)
        report2 = mapper2.map_stick(stick)
        self.assertEqual(report2.buttons_low, 0x81)
        self.assertEqual(report2.buttons_high, 0x24)
        with self.assertRaises(ValueError):
            HidMapper(tail_layout="unknown")

        # Heartbeat flips after every 8 fresh packets and is carried in byte 10.
        mapper3 = HidMapper(heartbeat_every=8)
        dials = [mapper3.map_stick(stick).dial for _ in range(17)]
        self.assertEqual(
            dials,
            [0, 0, 0, 0, 0, 0, 0, 255, 255, 255, 255, 255, 255, 255, 255, 0, 0],
        )
        self.assertEqual(mapper3.map_stick(stick, fresh=False).dial, 0)

    def test_raw_payload_is_attached_to_report(self):
        payload = encode_stick_payload((1024,) * 5, mode=3, buttons_b12=0x80)
        stick = decode_stick_payload(payload)
        report = HidMapper().map_stick(stick)
        self.assertEqual(report.raw_payload, payload)
        self.assertEqual(report.to_bytes()[8], 0x80)


class SimulatorTests(unittest.TestCase):
    def test_watchdog_neutral_after_timeout_and_recovery(self):
        sim = VirtualGamepad(watchdog_timeout_s=0.25)
        initial = sim.start(0.0)
        self.assertEqual(initial.to_bytes()[0:8], HidMapper().neutral_report().to_bytes()[0:8])

        moved_payload = encode_stick_payload(
            (1792, 1792, 192, 1792, 992), mode=3, state_b11=0x0C, buttons_b12=0x08
        )
        moved_frame = encode_rm_frame(moved_payload)
        report = sim.feed_rm_frame(moved_frame, 0.010)
        self.assertIsNotNone(report)
        self.assertEqual((report.x, report.y, report.z, report.rz), (1600, 1600, 1600, 0))
        self.assertEqual(report.buttons_low, 0x08)
        self.assertIsNone(sim.tick(0.200))
        self.assertEqual(sim.stats.watchdog_trips, 0)

        neutral = sim.tick(0.260)
        self.assertIsNotNone(neutral)
        self.assertEqual(sim.stats.watchdog_trips, 1)
        self.assertTrue(sim.neutral_latched)
        self.assertEqual((neutral.x, neutral.y, neutral.z, neutral.rz), (800, 1600, 800, 800))
        self.assertEqual((neutral.buttons_low, neutral.buttons_high, neutral.dial), (0, 0, 0))
        self.assertIsNone(sim.tick(0.500))  # neutral only once until fresh input

        recovered = sim.feed_rm_frame(moved_frame, 0.600)
        self.assertFalse(sim.neutral_latched)
        self.assertEqual((recovered.x, recovered.y), (1600, 1600))
        self.assertEqual(sim.stats.stick_frames, 2)

    def test_other0_unknown_and_bad_checksum_hold_last_good(self):
        sim = VirtualGamepad(watchdog_timeout_s=0.10)
        sim.start(0.0)
        good_payload = encode_stick_payload((1500, 1500, 500, 1500, 1024), mode=3)
        good_frame = encode_rm_frame(good_payload)
        report = sim.feed_rm_frame(good_frame, 0.01)
        self.assertIsNotNone(report)
        last_good = report.to_bytes()

        other0_payload = bytearray(13)
        other0_payload[0] = 0x01
        other0_payload[8] = 0x80
        other0_payload[9] = 0x1C
        other0_payload[10] = 0xEE
        other0_payload[11] = 0xAA
        other0_frame = raw_rm_from_payload(bytes(other0_payload))
        self.assertEqual(decode_rm_frame(other0_frame).record_type, "other0")
        self.assertIsNone(sim.feed_rm_frame(other0_frame, 0.02))

        unknown_frame = raw_rm_from_payload(encode_stick_payload((0,) * 5, mode=3))
        self.assertIsNone(sim.feed_rm_frame(unknown_frame, 0.03))

        bad_checksum = good_frame[:3] + bytes([good_frame[3] ^ 1]) + good_frame[4:]
        self.assertIsNone(sim.feed_rm_frame(bad_checksum, 0.04))

        self.assertEqual(sim.last_report.to_bytes(), last_good)
        self.assertEqual(sim.stats.non_stick_frames, 3)
        self.assertEqual(sim.stats.stick_frames, 1)
        self.assertIsNone(sim.tick(0.10))
        neutral = sim.tick(0.11)  # measured from last STICK at 0.01, not non-stick
        self.assertIsNotNone(neutral)
        self.assertEqual(sim.stats.watchdog_trips, 1)

    def test_nonstick_at_1hz_does_not_reset_watchdog_or_channels(self):
        sim = VirtualGamepad(watchdog_timeout_s=0.25)
        sim.start(0.0)
        payload = encode_stick_payload((1200, 1200, 600, 1200, 1024), mode=3)
        frame = encode_rm_frame(payload)
        for index in range(4):
            sim.feed_rm_frame(frame, index * 0.05)
        other0_payload = bytearray(13)
        other0_payload[0] = 0x01
        other0_payload[8] = 0x80
        other0_payload[9] = 0x1C
        other0_payload[10] = 0xEE
        other0_payload[11] = 0xAA
        other0_frame = raw_rm_from_payload(bytes(other0_payload))
        self.assertIsNone(sim.feed_rm_frame(other0_frame, 0.20))
        self.assertIsNone(sim.tick(0.39))
        self.assertIsNotNone(sim.tick(0.41))
        self.assertTrue(sim.neutral_latched)

    def test_simulator_rejects_bad_timeout(self):
        with self.assertRaises(ValueError):
            VirtualGamepad(watchdog_timeout_s=0)


class CompatibilityAndCliTests(unittest.TestCase):
    def test_compat_matrix_core_facts_and_length_ambiguity(self):
        self.assertEqual(set(PROFILES), {"rc_n3", "fpv_rc3", "motion3"})
        self.assertIn("Mode 3", PROFILES["fpv_rc3"].stick_mode_bits)
        self.assertIn("Mode 6", PROFILES["motion3"].stick_mode_bits)
        self.assertIn("DUML", PROFILES["rc_n3"].transport)
        self.assertIn("GFSK", PROFILES["fpv_rc3"].transport)
        self.assertEqual(candidates_for_length(13), ("rc3_01_02_stick_payload", "duss_01_02_stick_payload"))
        self.assertEqual(candidates_for_length(20), ("rc3_rm_0x96_0x14_wrapper_frame",))
        self.assertEqual(
            candidates_for_length(25),
            (
                "rc_n3_06_01_live_payload_00_plus_8x_000004",
                "duss_06_05_rc_push_rc_parameter_25B",
            ),
        )
        self.assertTrue(length_is_ambiguous(25))
        self.assertTrue(length_is_ambiguous(13))
        self.assertFalse(length_is_ambiguous(45))
        self.assertEqual(candidates_for_length(45), ("rc_n3_06_27_live_45B",))
        self.assertEqual(candidates_for_length(999), ())
        markdown = render_markdown()
        for key in ("rc_n3", "fpv_rc3", "motion3"):
            self.assertIn(key, markdown)

    def test_rc_n3_25_byte_payload_is_not_an_rc3_stick_payload(self):
        rc_n3_live_06_01 = bytes.fromhex("00" + "000004" * 8)
        self.assertEqual(len(rc_n3_live_06_01), 25)
        with self.assertRaises(FrameError):
            decode_stick_payload(rc_n3_live_06_01)
        # The same 25-byte length is a valid DUSS 25-byte payload only in its own context.
        duss25 = decode_duss_parameter_payload(bytes(25))
        self.assertEqual(len(duss25.raw), 25)
        self.assertTrue(candidates_for_length(len(rc_n3_live_06_01)))

    def test_offline_cli_smoke(self):
        payload = encode_stick_payload((1024,) * 5, mode=3, state_b11=0x0C)
        frame = encode_rm_frame(payload)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli_main(["decode-rm", frame.hex()])
        self.assertEqual(rc, 0)
        parsed = json.loads(out.getvalue())
        self.assertEqual(parsed["record_type"], "stick")
        self.assertEqual(parsed["stick"]["mode_bits"], 3)
        self.assertEqual(parsed["raw"], frame.hex())

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli_main(["matrix", "--json"])
        self.assertEqual(rc, 0)
        matrix = json.loads(out.getvalue())
        self.assertIn("profiles", matrix)
        self.assertIn("25", matrix["length_candidates"])

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli_main(["simulate", frame.hex(), "--timeout", "0.25"])
        self.assertEqual(rc, 0)
        simulated = json.loads(out.getvalue())
        self.assertTrue(simulated["accepted"])
        self.assertIsNotNone(simulated["watchdog_neutral"])


if __name__ == "__main__":
    unittest.main()
