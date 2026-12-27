"""Cross-track offline tests for the six RC-N3 / RC3 / goggles tracks.

These tests only import pure-Python modules and inspect static files/fixtures.
No serial port, USB device, ADB device, socket, uinput node or hardware path is
opened.  They verify that the independently built tracks agree on shared DUML
bytes, safety gates, watchdogs, 13-byte RC3 frames and UI-vs-radio boundaries.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve()
CONTROLLERS = HERE.parents[1]
ROOT = HERE.parents[3]

for _p in (
    CONTROLLERS,
    CONTROLLERS / "rc_spoof_offline",
    ROOT / "tools" / "duml",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import rc_spoof_sim as ui_sim  # noqa: E402
import rc3_bridge  # noqa: E402
from duml.frame import Frame, crc8, decode, encode  # noqa: E402
from rcn3_host import (  # noqa: E402
    StreamDecoder,
    UnsafeReplayPathError,
    VirtualJoystick,
    apply_message_to_joystick,
    build_poll,
    build_rc_channels_poll,
    build_rc_detection_poll,
    build_rc_status_poll,
    build_simulator_mode_frame,
    decode_bytes as host_decode_bytes,
    replay_file,
)
from rcn3_host import cli as host_cli  # noqa: E402
from rcn3_host import polls as host_polls  # noqa: E402
from rcn3_idle import core as idle_core  # noqa: E402
from rcn3_mobile import (  # noqa: E402
    HidMapper,
    MobileBridgeSimulator,
    RcN3Decoder,
)
from rcn3_radio_model import model as radio_model  # noqa: E402


LIVE_WIRE_FIXTURE = CONTROLLERS / "rcn3_host" / "fixtures" / "live_wire_20261225.txt"
MOBILE_FIXTURES = CONTROLLERS / "rcn3_mobile" / "fixtures" / "frames.json"
IDLE_FIXTURES = CONTROLLERS / "rcn3_idle" / "tests" / "fixtures"
RADIO_FIXTURES = CONTROLLERS / "rcn3_radio_model" / "fixtures"


def _live_wire() -> bytes:
    lines = []
    for raw in LIVE_WIRE_FIXTURE.read_text(encoding="utf-8").splitlines():
        body = raw.split("#", 1)[0].strip()
        if body:
            lines.append(bytes.fromhex(body))
    return b"".join(lines)


def _load_script_module(path: pathlib.Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _false_header(total: int, *, valid_crc8: bool) -> bytes:
    hdr = bytearray([
        0x55,
        total & 0xFF,
        ((total >> 8) & 0x03) | (1 << 2),
        0x00,
    ])
    hdr[3] = crc8(bytes(hdr[:3])) if valid_crc8 else (crc8(bytes(hdr[:3])) ^ 0x01)
    return bytes(hdr)


class LiveWireParityTests(unittest.TestCase):
    def test_host_mobile_idle_agree_on_shared_live_wire(self):
        wire = _live_wire()
        host_messages, stats, trailing = host_decode_bytes(wire)
        self.assertEqual(trailing, b"")
        self.assertEqual(stats.frames, 6)
        self.assertEqual(
            [m.kind for m in host_messages],
            [
                "rc_channels",
                "rc_detection",
                "rc_detection",
                "rc_channels",
                "rc_status",
                "identity_version",
            ],
        )
        # Live replies use t=0x80 and the push uses t=0x20.
        self.assertEqual(host_messages[0].classification, "reply")
        self.assertEqual(host_messages[4].classification, "push")
        self.assertEqual(
            [m.variant for m in host_messages],
            [
                "live_25B_sparrow2",
                "live_45B_unknown_layout",
                "live_45B_unknown_layout",
                "live_25B_sparrow2",
                "live_6B_status_push",
                "version_reply_30B",
            ],
        )

        mobile = RcN3Decoder()
        events = mobile.feed(wire)
        self.assertEqual(mobile.parser.frames_parsed, 6)
        self.assertEqual(
            [type(e).__name__ for e in events],
            [
                "ChannelFrame",
                "ButtonsFrame",
                "ButtonsFrame",
                "ChannelFrame",
                "StatusFrame",
            ],
        )
        # LIVE 25/45/6 B payloads have no guessed axis/button mapping.
        for event in events:
            if type(event).__name__ == "ChannelFrame":
                self.assertIsNone(event.axes)
            elif type(event).__name__ == "ButtonsFrame":
                self.assertIsNone(event.mode)
                self.assertIsNone(event.buttons)
            else:
                self.assertIsNone(event.battery_percent)

        idle = idle_core.analyze_replay_bytes(wire, source="live_wire")
        self.assertTrue(idle.ok)
        self.assertEqual(idle.frames_total, 6)
        self.assertEqual(idle.status_push_count, 1)
        self.assertEqual(idle.forbidden_tx, [])

        # Host decoder must not auto-map any LIVE frame to joystick motion.
        joystick = VirtualJoystick(timeout=0.25)
        for message in host_messages:
            self.assertFalse(apply_message_to_joystick(joystick, message))
        report = joystick.tick(0.0)
        self.assertTrue(report.neutral)

    def test_mobile_fixture_live_payloads_match_shared_fixture(self):
        fixtures = json.loads(MOBILE_FIXTURES.read_text(encoding="utf-8"))["frames"]
        live_names = [
            name for name, value in fixtures.items() if value["source"] == "LIVE"
        ]
        # LIVE fixtures are a subset of the shared wire (or re-encoded same
        # payload from the same live logs): decode each with BOTH parsers and
        # require identical payload bytes.
        for name in live_names:
            raw = bytes.fromhex(fixtures[name]["wire_hex"])
            host_msgs, _, trailing = host_decode_bytes(raw)
            self.assertEqual(trailing, b"", name)
            self.assertEqual(len(host_msgs), 1, name)
            mobile_events = RcN3Decoder().feed(raw)
            self.assertEqual(len(mobile_events), 1, name)
            event_payload = bytes(mobile_events[0].payload)
            self.assertEqual(host_msgs[0].payload, event_payload, name)

    def test_shared_probe_logs_are_identical_across_tracks(self):
        for name in ("01-probe.txt", "02-sticks.txt", "03-top-passive.txt"):
            idle_copy = (IDLE_FIXTURES / name).read_bytes()
            radio_copy = (RADIO_FIXTURES / name).read_bytes()
            self.assertEqual(idle_copy, radio_copy, name)

    def test_probe_logs_forbidden_00_0b_and_no_06_24(self):
        summary = radio_model.analyze_probe_log(
            (RADIO_FIXTURES / "01-probe.txt").read_text(encoding="utf-8")
        )
        self.assertIn("00/0b", summary.tx_commands)
        self.assertFalse(summary.tx_has_06_24)
        self.assertFalse(summary.tx_has_06_2f)
        self.assertEqual(summary.response_lens_06_01, (25,))
        self.assertEqual(summary.response_lens_06_27, (45,))
        self.assertEqual(summary.push_lens_06_1e, (6,) * 11)

        # Idle-beep track must reject historical 00/0B as forbidden reboot TX.
        result = idle_core.analyze_replay_file(IDLE_FIXTURES / "01-probe.txt")
        self.assertFalse(result.ok)
        self.assertTrue(result.writes_detected)
        self.assertEqual(len(result.forbidden_tx), 1)
        self.assertEqual(result.forbidden_tx[0]["route"], "00/0b")
        self.assertIn("forbidden_write_tx:00/0b", result.stop_reasons)

        sticks = idle_core.analyze_replay_file(IDLE_FIXTURES / "02-sticks.txt")
        self.assertTrue(sticks.ok)
        self.assertEqual(sticks.status_push_count, 7)
        self.assertFalse(sticks.writes_detected)


class PollAndSafetyGateTests(unittest.TestCase):
    def test_host_and_idle_tier_a_poll_frames_are_byte_identical(self):
        for cmd_set, cmd_id in ((0x06, 0x01), (0x06, 0x27), (0x06, 0x1E)):
            if (cmd_set, cmd_id) == (0x06, 0x01):
                host_frame = build_rc_channels_poll(seq=0x5300)
            elif (cmd_set, cmd_id) == (0x06, 0x27):
                host_frame = build_rc_detection_poll(seq=0x5300)
            else:
                host_frame = build_rc_status_poll(seq=0x5300)
            idle_wire = idle_core.build_tier_a_query(
                cmd_set, cmd_id, dst=0x06, seq=0x5300, src=0x2A
            )
            self.assertEqual(host_frame.wire, idle_wire, f"{cmd_set:02x}/{cmd_id:02x}")
            parsed, used = decode(idle_wire)
            self.assertEqual(used, len(idle_wire))
            cls, reason = idle_core.classify_tx_frame(parsed)
            self.assertEqual(cls, "tier_a_read_only", reason)

    def test_forbidden_routes_blocked_consistently(self):
        forbidden = idle_core.FORBIDDEN_OWNER_GATED_WRITES
        for route in (
            (0x00, 0x0B),
            (0x06, 0x24),
            (0x06, 0xF7),
            (0x00, 0x5A),
            (0x00, 0x45),
            (0x06, 0x48),
            (0x06, 0x2F),
            (0x00, 0x0F),
            (0x06, 0x03),
        ):
            self.assertIn(route, forbidden)
            self.assertNotIn(route, idle_core.SAFE_READ_ONLY_TIER_A)
            frame = Frame(0x2A, 0x06, 1, 0x40, route[0], route[1], b"")
            cls, _ = idle_core.classify_tx_frame(frame)
            self.assertEqual(cls, "forbidden_owner_gated", route)

        # Host poll builder refuses 06/24 and any unknown route.
        with self.assertRaises(PermissionError):
            build_poll(0x06, 0x24, 1)
        for route in ((0x00, 0x0B), (0x00, 0x5A), (0x06, 0x2F), (0x06, 0xF7)):
            with self.assertRaises(PermissionError):
                build_poll(route[0], route[1], 1)

        # Idle-beep Tier A query builder refuses 00/0B and 06/24.
        with self.assertRaises(ValueError):
            idle_core.build_tier_a_query(0x00, 0x0B)
        with self.assertRaises(ValueError):
            idle_core.build_tier_a_query(0x06, 0x24)

        # 06/38 is optional T3 and refused unless explicitly allowed.
        with self.assertRaises(PermissionError):
            host_polls.build_calibration_get_t3()

    def test_simulator_mode_is_owner_gated_and_rejected_by_idle_audit(self):
        with self.assertRaises(PermissionError):
            build_simulator_mode_frame(True, 1)
        with self.assertRaises(PermissionError):
            build_simulator_mode_frame(True, 1, target=0x0E, owner_gate=True)
        frame = build_simulator_mode_frame(
            True, 1, target=0x06, owner_gate=True
        )
        self.assertEqual(frame.route, (0x06, 0x24))
        self.assertEqual(frame.target, 0x06)
        parsed, used = decode(frame.wire)
        self.assertEqual(used, len(frame.wire))
        self.assertEqual(parsed.payload, b"\x01")
        cls, _ = idle_core.classify_tx_frame(parsed)
        self.assertEqual(cls, "forbidden_owner_gated")

    def test_rc_usb_probe_never_sends_forbidden_00_0b(self):
        probe = _load_script_module(
            CONTROLLERS / "rc_usb_probe.py", "_cross_rc_usb_probe"
        )
        self.assertIn((0x00, 0x0B), probe.FORBIDDEN_ROUTES)
        self.assertNotIn(
            (0x00, 0x0B),
            [(cs, ci) for _label, cs, ci, _payload in probe.DEFAULT_PROBES],
        )
        with self.assertRaises(PermissionError):
            probe.send_frame(object(), 0, 0x0D, 0x00, 0x0B, b"")

    def test_radio_model_does_not_claim_any_track_proves_radio(self):
        self.assertIn("DO NOT ATTEMPT", radio_model.radio_spoof_recommendation())
        coverage = radio_model.track_radio_condition_coverage()
        self.assertEqual(set(coverage), {
            "T1_pc_hid",
            "T2_mobile_bridge",
            "T3_goggles_rc3_bridge",
            "T4_goggles_ui_spoof",
        })
        for track_id, conditions in coverage.items():
            self.assertEqual(conditions, (), track_id)
        self.assertIn("controller_goggles_only", radio_model.SAFETY_GATES)
        self.assertIn("props_off_bench_with_aircraft_on", radio_model.SAFETY_GATES)
        self.assertFalse(radio_model.rc171_is_confirmed_public_product_code())
        for cand in radio_model.build_pairing_wl_frame_candidates("start"):
            self.assertFalse(cand.live_verified)
        # Parser-consistent variant is 0x48; raw §5.1 variant is 0x44.
        self.assertEqual(
            {c.byte1 for c in radio_model.build_pairing_wl_frame_candidates("start")},
            {0x48, 0x44},
        )


class ResyncAndDecoderTests(unittest.TestCase):
    def test_false_sync_then_valid_frame_recovers_on_all_decoders(self):
        valid = encode(Frame(0x06, 0x2A, 7, 0x80, 0x06, 0x01, b"\x00" * 25))
        # False 0x55 header with valid-looking version/header but bogus CRC8,
        # followed by a long claimed length, then the valid frame.
        false_sync = bytes([0x55, 0x0D, 0x04, 0x33]) + b"\x00" * 40
        stream = false_sync + valid

        host_decoder = StreamDecoder()
        host_messages = host_decoder.feed(stream)
        self.assertEqual(len(host_messages), 1)
        self.assertEqual(host_messages[0].route, (0x06, 0x01))
        self.assertEqual(host_messages[0].source, 0x06)

        mobile = RcN3Decoder()
        events = mobile.feed(stream)
        self.assertEqual(len(events), 1)
        self.assertEqual(bytes(events[0].payload), b"\x00" * 25)

        idle = idle_core.analyze_replay_bytes(stream, source="resync")
        self.assertEqual(idle.frames_total, 1)
        # The malformed prefix is recorded as unknown/malformed rather than TX.
        self.assertEqual(idle.tx_total, 0)

    def test_false_sync_valid_crc8_long_length_recovers_on_all_decoders(self):
        valid = encode(
            Frame(0x06, 0x0A, 1, 0x20, 0x06, 0x1E, b"\x28\x0a\x00\x00\x64\x01")
        )
        for total in (38, 100, 1023):
            stream = _false_header(total, valid_crc8=True) + valid

            host_decoder = StreamDecoder()
            msgs = host_decoder.feed(stream)
            self.assertEqual([m.route for m in msgs], [(6, 0x1E)], total)
            self.assertEqual(host_decoder.finish(), b"", total)

            # Byte-by-byte feed exercises buffering/scan-ahead while growing.
            host_byte = StreamDecoder()
            msgs_byte = []
            for b in stream:
                msgs_byte.extend(host_byte.feed(bytes([b])))
            self.assertEqual([m.route for m in msgs_byte], [(6, 0x1E)], total)
            self.assertEqual(host_byte.finish(), b"", total)

            mobile = RcN3Decoder()
            events = mobile.feed(stream)
            self.assertEqual(len(events), 1, total)
            self.assertEqual(bytes(events[0].payload), b"\x28\x0a\x00\x00\x64\x01")
            mobile_byte = RcN3Decoder()
            mobile_byte_events = []
            for b in stream:
                mobile_byte_events.extend(mobile_byte.feed(bytes([b])))
            self.assertEqual(len(mobile_byte_events), 1, total)

            idle = idle_core.analyze_replay_bytes(stream, source="false-sync")
            self.assertTrue(idle.ok, total)
            self.assertEqual(idle.frames_total, 1, total)
            self.assertEqual(idle.status_push_count, 1, total)
            self.assertEqual(idle.malformed_frames, 0, total)
            self.assertGreaterEqual(idle.parse_info.get("resync_skips", 0), 1)

            inc = idle_core.IncrementalDUMLDecoder()
            frames, malformed = inc.feed(stream)
            self.assertEqual(len(frames), 1, total)
            self.assertEqual(malformed, 0, total)
            self.assertGreaterEqual(inc.resync_skips, 1)
            inc_byte = idle_core.IncrementalDUMLDecoder()
            frames_byte = []
            malformed_byte = 0
            for b in stream:
                f, m = inc_byte.feed(bytes([b]))
                frames_byte.extend(f)
                malformed_byte += m
            self.assertEqual(len(frames_byte), 1, total)
            self.assertEqual(malformed_byte, 0, total)
            self.assertGreaterEqual(inc_byte.resync_skips, 1)

    def test_false_sync_bogus_crc8_recovers_on_all_decoders(self):
        valid = encode(Frame(0x06, 0x0A, 1, 0x20, 0x06, 0x1E, b"\x28\x0a\x00\x00\x64\x01"))
        stream = _false_header(100, valid_crc8=False) + valid
        host_msgs, _, trailing = host_decode_bytes(stream)
        self.assertEqual([m.route for m in host_msgs], [(6, 0x1E)])
        self.assertEqual(trailing, b"")
        self.assertEqual(len(RcN3Decoder().feed(stream)), 1)
        idle = idle_core.analyze_replay_bytes(stream, source="bad-crc")
        self.assertEqual(idle.frames_total, 1)
        self.assertEqual(idle.status_push_count, 1)

    def test_live_reply_and_push_classification(self):
        decoder = StreamDecoder()
        reply = encode(Frame(0x0E, 0x2A, 1, 0x80, 0x06, 0x01, b"\x00" * 25))
        push = encode(Frame(0x06, 0x0A, 1, 0x20, 0x06, 0x1E, b"\x28\x0a\x00\x00\x64\x01"))
        request = encode(Frame(0x2A, 0x06, 2, 0x40, 0x06, 0x01, b""))
        messages = decoder.feed(reply + push + request)
        self.assertEqual(
            [m.classification for m in messages],
            ["reply", "push", "request"],
        )


class WatchdogParityTests(unittest.TestCase):
    def test_host_joystick_forces_neutral_on_timeout(self):
        now = [0.0]
        joystick = VirtualJoystick(timeout=0.25, clock=lambda: now[0])
        active = joystick.update({"left_y": 1.0}, timestamp=0.0)
        self.assertFalse(active.neutral)
        self.assertFalse(joystick.tick(0.10).neutral)
        timed_out = joystick.tick(0.25)
        self.assertTrue(timed_out.neutral)
        self.assertTrue(timed_out.timed_out)
        # Latched neutral until fresh update.
        self.assertTrue(joystick.tick(0.30).neutral)

    def test_host_and_rc3_watchdog_reject_nonfinite_and_backwards_time(self):
        for bad in (float("inf"), float("nan"), True):
            with self.assertRaises(ValueError):
                VirtualJoystick(timeout=bad)
        joystick = VirtualJoystick(timeout=0.25)
        joystick.update({"left_y": 1.0}, timestamp=1.0)
        with self.assertRaises(ValueError):
            joystick.tick(float("nan"))
        with self.assertRaises(ValueError):
            joystick.update({"left_y": 1.0}, timestamp=0.5)  # backwards
        stale = joystick.tick(0.5)
        self.assertTrue(stale.neutral)
        self.assertFalse(joystick.has_input)

        for bad in (float("inf"), float("nan"), True):
            with self.assertRaises(ValueError):
                rc3_bridge.VirtualGamepad(watchdog_timeout_s=bad)
        gamepad = rc3_bridge.VirtualGamepad(watchdog_timeout_s=0.25)
        with self.assertRaises(ValueError):
            gamepad.start(float("nan"))
        with self.assertRaises(ValueError):
            gamepad.start(float("inf"))
        gamepad.start(0.0)
        with self.assertRaises(ValueError):
            gamepad.tick(float("nan"))
        with self.assertRaises(ValueError):
            gamepad.tick(-0.5)  # backwards

    def test_exact_timeout_boundary_documented_difference(self):
        # Host/RC3 use >= (neutral at exact timeout); mobile uses <= (still
        # valid at exact timeout; neutral strictly after).  Documented in
        # cross_tests/README.md; each track stays internally consistent.
        joystick = VirtualJoystick(timeout=0.25)
        joystick.update({"left_y": 1.0}, timestamp=0.0)
        self.assertTrue(joystick.tick(0.25).neutral)

        fixtures = json.loads(MOBILE_FIXTURES.read_text(encoding="utf-8"))["frames"]
        moved = bytes.fromhex(fixtures["public_06_01_38_moved"]["wire_hex"])
        sim = MobileBridgeSimulator(HidMapper(allow_public_claim=True, watchdog_s=0.25))
        sim.feed(moved, 0.0)
        self.assertFalse(sim.tick(0.25).neutral)
        self.assertTrue(sim.tick(0.250001).neutral)

        gamepad = rc3_bridge.VirtualGamepad(watchdog_timeout_s=0.25)
        gamepad.start(0.0)
        moved_rc3 = rc3_bridge.encode_stick_payload([1684, 364, 1024, 1024, 1024], mode=3)
        # Exact binary-boundary arithmetic: 0.25 - 0.0 == 0.25 -> neutral.
        gamepad.feed_stick_bytes(moved_rc3, 0.0)
        self.assertIsNotNone(gamepad.tick(0.25))
        self.assertTrue(gamepad.neutral_latched)

    def test_mobile_mapper_forces_neutral_and_handles_backwards_clock(self):
        fixtures = json.loads(MOBILE_FIXTURES.read_text(encoding="utf-8"))["frames"]
        sim = MobileBridgeSimulator(
            HidMapper(allow_public_claim=True, watchdog_s=0.25)
        )
        moved = bytes.fromhex(fixtures["public_06_01_38_moved"]["wire_hex"])
        report = sim.feed(moved, 0.0)
        self.assertEqual(report.axes[0], 32767)
        self.assertFalse(report.neutral)
        # Backwards time must not keep stale axes fresh/valid.
        backwards = sim.tick(-1.0)
        self.assertTrue(backwards.neutral)
        self.assertNotEqual(backwards.flags & 0x01, 0x01)
        # Fresh sample then timeout: both streams neutral.
        sim.feed(moved, 1.0)
        timed_out = sim.tick(1.30)
        self.assertTrue(timed_out.neutral)
        self.assertTrue(timed_out.flags & 0x02)
        self.assertTrue(timed_out.flags & 0x08)

    def test_mobile_default_rejects_public_claim_and_infinite_timeout(self):
        fixtures = json.loads(MOBILE_FIXTURES.read_text(encoding="utf-8"))["frames"]
        moved = bytes.fromhex(fixtures["public_06_01_38_moved"]["wire_hex"])
        sim = MobileBridgeSimulator(HidMapper())  # allow_public_claim=False
        report = sim.feed(moved, 0.0)
        self.assertTrue(report.neutral)
        self.assertTrue(report.flags & 0x40)  # AXES_UNVERIFIED
        with self.assertRaises(ValueError):
            HidMapper(watchdog_s=float("inf"))
        with self.assertRaises(ValueError):
            HidMapper(watchdog_s=float("nan"))

    def test_rc3_bridge_watchdog_neutral_and_strict_mode_gate(self):
        gamepad = rc3_bridge.VirtualGamepad(watchdog_timeout_s=0.25)
        start = gamepad.start(0.0)
        neutral_expected = gamepad.mapper.neutral_report().to_dict()
        self.assertEqual(start.to_dict(), neutral_expected)
        moved = rc3_bridge.encode_stick_payload(
            [1684, 364, 1024, 1024, 1024], mode=3
        )
        report = gamepad.feed_stick_bytes(moved, 0.10)
        self.assertIsNotNone(report)
        self.assertNotEqual(report.to_dict(), neutral_expected)
        # Mode 6 (Motion 3) must never update the RC3 gamepad.
        mode6 = rc3_bridge.encode_stick_payload([1024] * 5, mode=6)
        self.assertIsNone(gamepad.feed_stick_bytes(mode6, 0.15))
        neutral = gamepad.tick(0.36)
        self.assertIsNotNone(neutral)
        self.assertEqual(neutral.to_dict(), neutral_expected)
        self.assertTrue(gamepad.neutral_latched)
        # Latched: no duplicate neutral storm.
        self.assertIsNone(gamepad.tick(0.50))


class CrossProtocolParityTests(unittest.TestCase):
    def test_13byte_stick_layout_matches_between_track3_and_radio_model(self):
        channels = (1684, 364, 1024, 512, 1536)
        model_frame = radio_model.build_stick_frame(channels, 3)
        bridge_frame = rc3_bridge.encode_stick_payload(channels, mode=3)
        self.assertEqual(model_frame, bridge_frame)
        self.assertEqual(radio_model.stick_mode(model_frame), 3)
        self.assertEqual(rc3_bridge.decode_stick_payload(bridge_frame).protocol_mode_bits, 3)

        parsed = rc3_bridge.decode_stick_payload(model_frame)
        self.assertEqual(parsed.channels, channels)
        classified = rc3_bridge.classify_stick_payload(model_frame)
        self.assertTrue(classified.is_stick)
        # Mode 6 is Motion 3 in the radio model and rejected in the RC3 path.
        self.assertIn("221", radio_model.stick_mode_helper(6) or "")
        mode6 = radio_model.build_stick_frame((1024,) * 5, 6)
        self.assertEqual(radio_model.stick_mode(mode6), 6)
        self.assertFalse(rc3_bridge.classify_stick_payload(mode6).is_stick)

        # RM 0x96 wrapper round-trip agrees on length/checksum.
        rm = rc3_bridge.encode_rm_frame(model_frame)
        self.assertEqual(len(rm), 20)
        self.assertEqual(rc3_bridge.extract_rm_frame(rm)[1][:4], rm[:4])
        self.assertEqual(rc3_bridge.decode_rm_frame(rm).checksum_ok, True)

        # 25-byte DUSS 0x06/0x05 parameter frame agrees across model/bridge.
        duss = radio_model.build_rc_parameter_frame(channels=[1024] * 5)
        duss_decoded = rc3_bridge.decode_duss_parameter_payload(duss)
        self.assertEqual(duss_decoded.channels, (1024,) * 5)

    def test_ui_spoof_unarmed_control_neutral_and_tripwire_no_radio(self):
        unarmed = ui_sim.build_stick_payload(
            ui_sim.RcState(roll=1.0, pitch=1.0, throttle=1.0, yaw=1.0, armed=0)
        )
        self.assertEqual(
            ui_sim.decode_channels_11bit(unarmed),
            [1024, 1024, 364, 1024, 1024],
        )
        self.assertEqual(ui_sim.extract_stick_mode(unarmed), 3)
        # The UI-spoof payload is a valid RC3 wire payload for the bridge.
        payload = rc3_bridge.decode_stick_payload(unarmed)
        self.assertEqual(payload.channels, (1024, 1024, 364, 1024, 1024))
        self.assertTrue(rc3_bridge.classify_stick_payload(unarmed).is_stick)
        # Bench-only golden neutral differs from control-neutral throttle.
        self.assertEqual(
            ui_sim.decode_channels_11bit(ui_sim.build_neutral_payload()),
            [1024, 1024, 1024, 1024, 1024],
        )
        # Armed payload moves controls (tested offline only).
        armed = ui_sim.build_stick_payload(
            ui_sim.RcState(roll=1.0, throttle=1.0, armed=1)
        )
        self.assertEqual(
            ui_sim.decode_channels_11bit(armed),
            [1684, 1024, 1684, 1024, 1024],
        )

        # UI spoof must never touch the radio/air relay model.
        pm = ui_sim.RcProductTypeManagerSim()
        link = ui_sim.RCConnectionHandlerSim()
        gfsk = ui_sim.GfskManagerSim()
        special = ui_sim.SpecialManagerSim(pm.get_rc_type, pm.is_rc_type_valid)
        radio = ui_sim.RadioAirRelaySim()
        before = radio.snapshot()

        def _boom(*_args, **_kwargs):
            raise AssertionError("UI spoof must never call radio/air relay")

        radio.real_air_command = _boom  # type: ignore[method-assign]
        layer = ui_sim.SpoofLayerSim(pm, link, gfsk, special, radio=radio)
        layer.flag_exists = True
        layer.tick(0, ui_sim.RcState(armed=1), link_ok=True)
        layer.tick(60, ui_sim.RcState(armed=1), link_ok=True)
        self.assertEqual(radio.snapshot(), before)
        self.assertEqual(radio.api_calls, 0)
        self.assertEqual(radio.tx_frames_sent, 0)
        # Radio model boundary also says Track 4 proves no radio condition.
        self.assertEqual(
            radio_model.track_radio_condition_coverage()["T4_goggles_ui_spoof"], ()
        )


class StaticSafetyScanTests(unittest.TestCase):
    FORBIDDEN_IMPORTS = {
        "serial",
        "usb",
        "pyusb",
        "bleak",
        "evdev",
        "hid",
        "uinput",
        "socket",
        "subprocess",
    }

    def _production_python_files(self, package_dir: pathlib.Path):
        for path in sorted(package_dir.rglob("*.py")):
            parts = set(path.parts)
            if "tests" in parts or "fixtures" in parts:
                continue
            yield path

    def test_production_modules_do_not_import_hardware_modules(self):
        packages = [
            CONTROLLERS / "rcn3_host",
            CONTROLLERS / "rcn3_mobile",
            CONTROLLERS / "rc3_bridge",
            CONTROLLERS / "rcn3_idle",
            CONTROLLERS / "rcn3_radio_model",
            CONTROLLERS / "rc_spoof_offline",
        ]
        for package in packages:
            for path in self._production_python_files(package):
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        names = [alias.name.split(".")[0] for alias in node.names]
                    elif (
                        isinstance(node, ast.ImportFrom)
                        and node.module
                        and node.level == 0
                    ):
                        names = [node.module.split(".")[0]]
                    else:
                        continue
                    for name in names:
                        self.assertNotIn(
                            name,
                            self.FORBIDDEN_IMPORTS,
                            f"{path}: imports {name}",
                        )

    def test_replay_and_fixture_readers_reject_devices_and_fifos(self):
        with mock.patch("builtins.open", side_effect=AssertionError("must not open")):
            for bad in ("/dev/null", "/dev/zero", "/dev/tty", "/"):
                with self.assertRaises(UnsafeReplayPathError, msg=str(bad)):
                    replay_file(bad)
            code, _out, err = self._run_cli_capture(
                ["--replay", "/dev/null", "--dry-run", "--json"]
            )
            self.assertEqual(code, 2)
            self.assertIn("non-regular file", err)

        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            fifo = tmp / "fifo"
            os.mkfifo(fifo)
            link = tmp / "link"
            link.symlink_to("/dev/null")
            for bad in (fifo, link, tmp):
                with self.assertRaises(UnsafeReplayPathError, msg=str(bad)):
                    replay_file(bad)
            with mock.patch("builtins.open", side_effect=AssertionError("must not open")):
                with self.assertRaises(UnsafeReplayPathError):
                    replay_file(fifo)

        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                str(CONTROLLERS / "rcn3_mobile" / "simulate.py"),
                "--fixtures",
                "/dev/null",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("non-regular file", proc.stderr)

    @staticmethod
    def _run_cli_capture(argv):
        import contextlib
        import io

        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = host_cli.run(argv)
        return code, out.getvalue(), err.getvalue()

    def test_docs_and_test_outputs_exist(self):
        expected = [
            CONTROLLERS / "rcn3_host" / "README.md",
            CONTROLLERS / "rcn3_mobile" / "DESIGN_AND_RISK_REPORT.md",
            CONTROLLERS / "rc3_bridge" / "REPORT.md",
            CONTROLLERS / "rc_spoof_offline" / "README.md",
            CONTROLLERS / "rcn3_idle" / "README.md",
            ROOT / "findings" / "protocol" / "rcn3-radio-spoof-feasibility.md",
            ROOT / "findings" / "protocol" / "rcn3-idle-beep.md",
            ROOT / "findings" / "controllers" / "goggles-ui-spoof-assessment.md",
        ]
        for path in expected:
            self.assertTrue(path.is_file(), path)
            self.assertGreater(path.stat().st_size, 200, path)
        outputs = {
            CONTROLLERS / "rcn3_host" / "test-output.txt": 60,
            CONTROLLERS / "rcn3_mobile" / "TEST_RESULTS.txt": 49,
            CONTROLLERS / "rc3_bridge" / "tests" / "test-output.txt": 32,
            CONTROLLERS / "rcn3_radio_model" / "test-output.txt": 70,
            CONTROLLERS / "rcn3_idle" / "test-results.txt": 51,
            CONTROLLERS / "rc_spoof_offline" / "test-output.txt": 40,
            CONTROLLERS / "cross_tests" / "test-output.txt": 25,
        }
        for path, expected_count in outputs.items():
            self.assertTrue(path.is_file(), path)
            text = path.read_text(encoding="utf-8")
            if path.parent.name == "cross_tests":
                # This suite may itself be redirected into this file; only
                # require non-empty output here to avoid a read/write race.
                self.assertGreater(len(text), 0, str(path))
                continue
            self.assertIn(f"Ran {expected_count} tests", text, str(path))
            self.assertRegex(text, r"\bOK\b", str(path))

    def test_ci_workflow_runs_new_controller_suites(self):
        workflow = (ROOT / ".github" / "workflows" / "test.yml").read_text(
            encoding="utf-8"
        )
        for needle in (
            "tools/controllers/rcn3_host/tests",
            "tools/controllers/rcn3_mobile/tests",
            "tools/controllers/rc3_bridge/tests",
            "tools/controllers/rcn3_radio_model",
            "tools/controllers/rcn3_idle/tests",
            "tools/controllers/cross_tests",
            "tools/controllers/rc_spoof_offline/run_tests.sh",
            "mods/mods/neo2-rc-spoof/test_host.sh",
            "make -C mods check-host",
        ):
            self.assertIn(needle, workflow)


if __name__ == "__main__":
    unittest.main()
