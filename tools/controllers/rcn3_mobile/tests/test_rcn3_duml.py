"""Offline tests for the RC-N3 DUML stream parser (no hardware)."""
from __future__ import annotations

import json
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))

import rcn3_duml  # noqa: E402
from rcn3_duml import (  # noqa: E402
    ButtonsFrame,
    ChannelFrame,
    DumlStreamParser,
    Frame,
    HYPOTHESIS,
    LIVE,
    PUBLIC_CLAIM,
    RcN3Decoder,
    StatusFrame,
    crc16,
    crc8,
    decode,
    encode,
    parse_frame,
)

FIXTURE_PATH = HERE.parents[1] / "fixtures" / "frames.json"


def load_fixtures() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))["frames"]


def fixture_wire(name: str) -> bytes:
    return bytes.fromhex(load_fixtures()[name]["wire_hex"])


def event_for(name: str):
    wire = fixture_wire(name)
    frame, used = decode(wire)
    assert used == len(wire)
    event = parse_frame(frame)
    assert event is not None
    return event


class FixtureAndCodecTests(unittest.TestCase):
    def test_all_fixtures_have_valid_crc_and_roundtrip(self):
        frames = load_fixtures()
        self.assertGreaterEqual(len(frames), 9)
        for name, item in frames.items():
            with self.subTest(name=name):
                wire = bytes.fromhex(item["wire_hex"])
                frame, used = decode(wire)
                self.assertEqual(used, len(wire))
                self.assertEqual(len(frame.payload), item["payload_len"])
                self.assertEqual(crc8(wire[:3]), wire[3])
                self.assertEqual((crc16(wire[:-2])), wire[-2] | (wire[-1] << 8))
                self.assertEqual(encode(frame), wire)

    def test_live_payload_lengths_match_contract(self):
        frames = load_fixtures()
        self.assertEqual(frames["live_06_01_25"]["payload_len"], 25)
        self.assertEqual(frames["live_06_27_45_a"]["payload_len"], 45)
        self.assertEqual(frames["live_06_27_45_b"]["payload_len"], 45)
        self.assertEqual(frames["live_06_1e_6_push"]["payload_len"], 6)
        self.assertEqual(frames["public_06_01_38_center"]["payload_len"], 38)
        self.assertEqual(frames["public_06_27_58_mode_n"]["payload_len"], 58)
        self.assertEqual(frames["public_06_1e_19"]["payload_len"], 19)


class StreamParserTests(unittest.TestCase):
    def test_feed_one_byte_at_a_time(self):
        parser = DumlStreamParser()
        wires = [fixture_wire(name) for name in load_fixtures()]
        got = []
        for wire in wires:
            for b in wire:
                got.extend(parser.feed(bytes([b])))
        self.assertEqual(len(got), len(wires))
        self.assertEqual([encode(f) for f in got], wires)
        self.assertEqual(parser.pending_bytes, 0)
        self.assertEqual(parser.frames_parsed, len(wires))

    def test_leading_garbage_and_false_sync_resync(self):
        parser = DumlStreamParser()
        wire = fixture_wire("live_06_1e_6_push")
        # Leading garbage plus a false 0x55 whose header CRC is wrong.
        stream = b"\x00\x01\xff" + b"\x55\x40\x00\x00" + b"junk" + wire
        frames = parser.feed(stream)
        self.assertEqual(len(frames), 1)
        self.assertEqual(encode(frames[0]), wire)
        self.assertGreater(parser.bytes_skipped, 0)

    def test_corrupted_crc_is_dropped_and_next_frame_survives(self):
        parser = DumlStreamParser()
        bad = bytearray(fixture_wire("live_06_1e_6_push"))
        bad[-1] ^= 0xFF
        good = fixture_wire("live_06_1e_6_push")
        frames = parser.feed(bytes(bad) + good)
        self.assertEqual(len(frames), 1)
        self.assertEqual(encode(frames[0]), good)

    def test_decoder_feeds_mixed_events(self):
        decoder = RcN3Decoder()
        wires = b"".join(fixture_wire(n) for n in load_fixtures())
        events = decoder.feed(wires)
        self.assertEqual(len(events), 9)
        self.assertIsInstance(events[0], ChannelFrame)
        self.assertIsInstance(events[1], ButtonsFrame)
        self.assertIsInstance(events[3], StatusFrame)

    def test_non_rc_frame_ignored(self):
        other = encode(Frame(0x0E, 0x2A, 1, 0x80, 0x00, 0x01, b"\x00rc151"))
        frame, _ = decode(other)
        self.assertIsNone(parse_frame(frame))
        self.assertEqual(RcN3Decoder().feed(other), [])


class LivePayloadTests(unittest.TestCase):
    def test_live_25_byte_channels_are_not_axis_mapped(self):
        ev = event_for("live_06_01_25")
        self.assertIsInstance(ev, ChannelFrame)
        self.assertEqual(ev.fmt, "live_25")
        self.assertEqual(ev.status, 0)
        self.assertIsNone(ev.axes)
        self.assertEqual(len(ev.candidate_12bit), 8)
        self.assertEqual(set(ev.candidate_12bit), {1024})
        self.assertEqual(ev.field_flags["payload"], LIVE)
        self.assertEqual(ev.field_flags["axes"], "UNMAPPED")
        self.assertEqual(ev.field_flags["candidate_12bit"], HYPOTHESIS)
        self.assertTrue(any("NOT applied" in w for w in ev.warnings))

    def test_live_45_byte_buttons_are_raw_only(self):
        for name in ("live_06_27_45_a", "live_06_27_45_b"):
            with self.subTest(name=name):
                ev = event_for(name)
                self.assertIsInstance(ev, ButtonsFrame)
                self.assertEqual(ev.fmt, "live_45")
                self.assertIsNone(ev.mode)
                self.assertIsNone(ev.mode_raw)
                self.assertIsNone(ev.buttons_raw)
                self.assertIsNone(ev.buttons)
                self.assertEqual(ev.payload.hex(), load_fixtures()[name]["payload_hex"])
                self.assertEqual(ev.field_flags["buttons"], "UNMAPPED")
                self.assertTrue(any("NOT applied" in w for w in ev.warnings))

    def test_live_6_byte_status_fields_are_hypothesis(self):
        ev = event_for("live_06_1e_6_push")
        self.assertIsInstance(ev, StatusFrame)
        self.assertEqual(ev.fmt, "live_6")
        self.assertIsNone(ev.battery_percent)
        self.assertEqual(
            ev.hypotheses,
            {"voltage_mv": 2600, "percent": 100, "status": 1},
        )
        for key in ("voltage_mv", "percent", "status"):
            self.assertEqual(ev.field_flags[key], HYPOTHESIS)
        self.assertEqual(ev.field_flags["battery_percent"], "UNMAPPED")
        self.assertTrue(any("NOT applied" in w for w in ev.warnings))


class PublicPayloadTests(unittest.TestCase):
    def test_public_38_byte_center_and_moved(self):
        center = event_for("public_06_01_38_center")
        self.assertIsInstance(center, ChannelFrame)
        self.assertEqual(center.fmt, "public_38")
        self.assertEqual(center.axes, (1024, 1024, 1024, 1024, 1024))
        self.assertIsNone(center.candidate_12bit)
        self.assertEqual(center.field_flags["axes"], PUBLIC_CLAIM)

        moved = event_for("public_06_01_38_moved")
        self.assertEqual(moved.axes, (1684, 364, 1024, 512, 1536))

    def test_public_58_byte_mode_and_buttons(self):
        ev = event_for("public_06_27_58_mode_n")
        self.assertEqual(ev.fmt, "public_58")
        self.assertEqual(ev.mode, "N")
        self.assertEqual(ev.mode_raw, 0x10)
        self.assertEqual(ev.buttons_raw, 0x06)
        self.assertTrue(ev.buttons["fn"])
        self.assertTrue(ev.buttons["photo_video"])
        self.assertFalse(ev.buttons["shutter"])
        self.assertFalse(ev.buttons["pause"])
        self.assertEqual(ev.field_flags["mode"], PUBLIC_CLAIM)

        ev2 = event_for("public_06_27_58_mode_c")
        self.assertEqual(ev2.mode, "C")
        self.assertEqual(ev2.buttons_raw, 0xE0)
        self.assertTrue(ev2.buttons["shutter"])
        self.assertTrue(ev2.buttons["pause"])
        self.assertFalse(ev2.buttons["fn"])

    def test_public_19_byte_status_battery(self):
        ev = event_for("public_06_1e_19")
        self.assertEqual(ev.fmt, "public_19")
        self.assertEqual(ev.battery_percent, 87)
        self.assertEqual(ev.field_flags["battery_percent"], PUBLIC_CLAIM)
        self.assertEqual(ev.hypotheses, {})

    def test_unknown_lengths_preserve_raw_without_mapping(self):
        for cmd_id, kind in ((0x01, ChannelFrame), (0x27, ButtonsFrame), (0x1E, StatusFrame)):
            frame = Frame(0x06, 0x2A, 1, 0x80, 0x06, cmd_id, b"\x00" * 7)
            ev = parse_frame(frame)
            self.assertIsInstance(ev, kind)
            self.assertTrue(ev.fmt.startswith("unknown_"))
            self.assertIsNone(ev.axes if kind is ChannelFrame else None)
            self.assertTrue(ev.warnings)

    def test_owner_gated_command_is_documented_not_implemented(self):
        self.assertIn((0x06, 0x24), rcn3_duml.OWNER_GATED_COMMANDS)
        self.assertFalse(hasattr(rcn3_duml, "send_frame"))


if __name__ == "__main__":
    unittest.main()
