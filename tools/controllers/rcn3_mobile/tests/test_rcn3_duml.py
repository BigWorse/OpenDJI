"""Offline tests for the RC-N3 DUML stream parser (no hardware)."""
from __future__ import annotations

import ast
import json
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parents[3] / "duml"))

import rcn3_duml  # noqa: E402
from duml.frame import encode  # noqa: E402
from rcn3_duml import (  # noqa: E402
    ButtonsFrame,
    ChannelFrame,
    DumlStreamParser,
    Frame,
    HYPOTHESIS,
    LIVE,
    MAX_FRAME,
    PUBLIC_CLAIM,
    RcN3Decoder,
    StatusFrame,
    crc16,
    crc8,
    decode,
    parse_frame,
)

FIXTURE_PATH = HERE.parents[1] / "fixtures" / "frames.json"
PRODUCTION_FILES = (
    HERE.parents[1] / "rcn3_duml.py",
    HERE.parents[1] / "hid_mapper.py",
    HERE.parents[1] / "__init__.py",
    HERE.parents[1] / "simulate.py",
)

# Exact LIVE payload hex transcribed from
# /home/lenny/.opendji-safe/rc-n3-live-20261225/logs/*.txt.
KNOWN_LIVE_PAYLOADS = {
    "live_06_01_25": "00000004000004000004000004000004000004000004000004",
    "live_06_27_45_a": (
        "002000000038084708e707c7074707000010001700000000000000000000"
        "000000000000000000000000000000"
    ),
    "live_06_27_45_b": (
        "002000000038084708e707c8074707000010001800000000000000000000"
        "000000000000000000000000000000"
    ),
    "live_06_1e_6_push": "280a00006401",
}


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


def encode_rc(sender: int, receiver: int, cmd_type: int, cmd_id: int,
              payload: bytes, cmd_set: int = 0x06) -> bytes:
    return encode(Frame(sender, receiver, 1, cmd_type, cmd_set, cmd_id, payload))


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
                self.assertEqual(crc16(wire[:-2]), wire[-2] | (wire[-1] << 8))
                self.assertEqual(encode(frame), wire)

    def test_live_payloads_match_log_transcription(self):
        frames = load_fixtures()
        for name, expected_hex in KNOWN_LIVE_PAYLOADS.items():
            with self.subTest(name=name):
                self.assertEqual(frames[name]["payload_hex"], expected_hex)
                self.assertEqual(frames[name]["source"], LIVE)
                self.assertTrue(frames[name]["log_ref"])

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

    def test_false_sync_with_valid_crc8_and_long_length_does_not_block(self):
        # 0x55 + length 0x07ff (1023), version V1 in byte2, valid CRC8.
        header = bytes([0x55, 0xFF, 0x07])
        false_header = header + bytes([crc8(header)])
        wire = fixture_wire("live_06_1e_6_push")

        # Complete following frame already buffered: must be returned now.
        parser = DumlStreamParser()
        frames = parser.feed(false_header + wire)
        self.assertEqual([encode(f) for f in frames], [wire])
        self.assertGreaterEqual(parser.bytes_skipped, len(false_header))

        # Following frame arrives later: false header waits, then resyncs.
        parser2 = DumlStreamParser()
        self.assertEqual(parser2.feed(false_header), [])
        frames2 = parser2.feed(wire)
        self.assertEqual([encode(f) for f in frames2], [wire])
        self.assertEqual(parser2.pending_bytes, 0)
        self.assertGreaterEqual(parser2.bytes_skipped, len(false_header))

    def test_max_buffer_cannot_be_below_max_frame(self):
        with self.assertRaises(ValueError):
            DumlStreamParser(max_buffer=MAX_FRAME - 1)
        with self.assertRaises(ValueError):
            DumlStreamParser(max_buffer=16)
        parser = DumlStreamParser(max_buffer=MAX_FRAME)
        # Maximum-size valid DUML v1 frame (1023 bytes total).
        payload = bytes((i & 0xFF) for i in range(MAX_FRAME - 13))
        wire = encode_rc(0x06, 0x2A, 0x80, 0x1E, payload)
        self.assertEqual(len(wire), MAX_FRAME)
        got = []
        for off in range(0, len(wire), 97):
            got.extend(parser.feed(wire[off : off + 97]))
        self.assertEqual(len(got), 1)
        self.assertEqual(encode(got[0]), wire)
        self.assertEqual(parser.bytes_skipped, 0)

    def test_reset_clears_buffer_and_counters(self):
        parser = DumlStreamParser()
        parser.feed(b"\x00\x01\x02" + fixture_wire("live_06_1e_6_push"))
        self.assertEqual(parser.frames_parsed, 1)
        self.assertGreater(parser.bytes_skipped, 0)
        parser.feed(b"\x55\x01")
        self.assertGreater(parser.pending_bytes, 0)
        parser.reset()
        self.assertEqual(parser.pending_bytes, 0)
        self.assertEqual(parser.frames_parsed, 0)
        self.assertEqual(parser.bytes_skipped, 0)

    def test_corrupted_crc_is_dropped_and_next_frame_survives(self):
        parser = DumlStreamParser()
        bad = bytearray(fixture_wire("live_06_1e_6_push"))
        bad[-1] ^= 0xFF
        good = fixture_wire("live_06_1e_6_push")
        frames = parser.feed(bytes(bad) + good)
        self.assertEqual(len(frames), 1)
        self.assertEqual(encode(frames[0]), good)

    def test_decoder_feeds_mixed_events_order_independent(self):
        decoder = RcN3Decoder()
        expected = [
            ("live_06_01_25", ChannelFrame),
            ("live_06_27_45_a", ButtonsFrame),
            ("live_06_1e_6_push", StatusFrame),
            ("public_06_01_38_center", ChannelFrame),
            ("public_06_27_58_mode_n", ButtonsFrame),
            ("public_06_1e_19", StatusFrame),
        ]
        data = b"".join(fixture_wire(name) for name, _ in expected)
        events = decoder.feed(data)
        self.assertEqual(len(events), len(expected))
        for event, (_, kind) in zip(events, expected):
            self.assertIsInstance(event, kind)

    def test_non_rc_frame_ignored(self):
        other = encode(Frame(0x0E, 0x2A, 1, 0x80, 0x00, 0x01, b"\x00rc151"))
        frame, _ = decode(other)
        self.assertIsNone(parse_frame(frame))
        self.assertEqual(RcN3Decoder().feed(other), [])

    def test_request_and_wrong_direction_frames_are_ignored(self):
        payload = bytes.fromhex(load_fixtures()["public_06_01_38_moved"]["payload_hex"])
        # Same 38 B payload as a host request (cmd_type 0x40/0x42), not a reply.
        for cmd_type in (0x40, 0x42):
            wire = encode_rc(0x2A, 0x06, cmd_type, 0x01, payload)
            frame, _ = decode(wire)
            self.assertIsNone(parse_frame(frame))
        # Device sender but request cmd_type: still rejected.
        frame, _ = decode(encode_rc(0x06, 0x2A, 0x40, 0x01, payload))
        self.assertIsNone(parse_frame(frame))
        # Known controller sender/type but unexpected receiver.
        frame, _ = decode(encode_rc(0x06, 0x06, 0x80, 0x01, payload))
        self.assertIsNone(parse_frame(frame))
        # Unexpected sender.
        frame, _ = decode(encode_rc(0x2A, 0x2A, 0x80, 0x01, payload))
        self.assertIsNone(parse_frame(frame))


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
                self.assertEqual(ev.payload.hex(), KNOWN_LIVE_PAYLOADS[name])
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

    def test_public_58_unknown_mode_stays_mapped_buttons(self):
        payload = bytearray(58)
        payload[28] = 0x30  # not in public S/N/C map
        payload[29] = 0x04  # photo
        ev = parse_frame(
            decode(encode_rc(0x06, 0x2A, 0x80, 0x27, bytes(payload)))[0]
        )
        self.assertIsInstance(ev, ButtonsFrame)
        self.assertEqual(ev.mode, "UNKNOWN")
        self.assertEqual(ev.mode_raw, 0x30)
        self.assertTrue(ev.buttons["photo_video"])
        self.assertTrue(any("not in the public S/N/C map" in w for w in ev.warnings))

    def test_public_19_byte_status_battery(self):
        ev = event_for("public_06_1e_19")
        self.assertEqual(ev.fmt, "public_19")
        self.assertEqual(ev.battery_percent, 87)
        self.assertEqual(ev.field_flags["battery_percent"], PUBLIC_CLAIM)
        self.assertEqual(ev.hypotheses, {})

    def test_public_19_invalid_battery_is_none_and_unmapped(self):
        for value in (101, 255):
            with self.subTest(value=value):
                payload = bytearray(19)
                payload[15] = value
                frame, _ = decode(encode_rc(0x06, 0x2A, 0x80, 0x1E, bytes(payload)))
                ev = parse_frame(frame)
                self.assertIsInstance(ev, StatusFrame)
                self.assertIsNone(ev.battery_percent)
                self.assertEqual(ev.field_flags["battery_percent"], "UNMAPPED")
                self.assertTrue(any("outside 0..100" in w for w in ev.warnings))

    def test_unknown_and_boundary_lengths_preserve_raw(self):
        cases = (
            (0x01, ChannelFrame, (24, 26, 37, 39)),
            (0x27, ButtonsFrame, (44, 46, 57, 59)),
            (0x1E, StatusFrame, (5, 7, 18, 20)),
        )
        for cmd_id, kind, lengths in cases:
            for length in lengths:
                with self.subTest(cmd_id=cmd_id, length=length):
                    payload = b"\x00" * length
                    frame, _ = decode(encode_rc(0x06, 0x2A, 0x80, cmd_id, payload))
                    ev = parse_frame(frame)
                    self.assertIsInstance(ev, kind)
                    self.assertTrue(ev.fmt.startswith("unknown_"))
                    self.assertEqual(ev.payload, payload)
                    self.assertTrue(ev.warnings)
                    if kind is ChannelFrame:
                        self.assertIsNone(ev.axes)
                        self.assertIsNone(ev.candidate_12bit)
                    elif kind is ButtonsFrame:
                        self.assertIsNone(ev.mode)
                        self.assertIsNone(ev.mode_raw)
                        self.assertIsNone(ev.buttons_raw)
                        self.assertIsNone(ev.buttons)
                    else:
                        self.assertIsNone(ev.battery_percent)
                        self.assertEqual(ev.hypotheses, {})


class SafetyBoundaryTests(unittest.TestCase):
    def test_owner_gated_command_is_documented_not_implemented(self):
        self.assertIn((0x06, 0x24), rcn3_duml.OWNER_GATED_COMMANDS)
        self.assertNotIn("encode", rcn3_duml.__all__)
        self.assertFalse(hasattr(rcn3_duml, "encode"))

    def test_production_modules_have_no_transport_or_tx_path(self):
        banned_imports = {
            "serial", "usb", "pyusb", "adb", "socket", "bluetooth",
            "ble", "subprocess", "termios", "fcntl",
        }
        banned_attrs = {"write", "writelines", "send", "sendall", "transmit", "xfer"}
        banned_calls = {"open", "send_frame", "send_raw", "transmit"}
        for path in PRODUCTION_FILES:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root = alias.name.split(".")[0]
                        self.assertNotIn(root, banned_imports, f"{path}:{alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    root = (node.module or "").split(".")[0]
                    self.assertNotIn(root, banned_imports, f"{path}:{node.module}")
                elif isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Name):
                        self.assertNotIn(func.id, banned_calls, f"{path}:{func.id}")
                    elif isinstance(func, ast.Attribute):
                        self.assertNotIn(func.attr, banned_attrs, f"{path}:{func.attr}")
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.assertFalse(
                        node.name.startswith(("send", "transmit", "write")),
                        f"{path}:{node.name}",
                    )

            # 0x24 (36) may appear only inside the OWNER_GATED_COMMANDS
            # documentation mapping in rcn3_duml.py.
            int_36_nodes = [
                n for n in ast.walk(tree)
                if isinstance(n, ast.Constant) and isinstance(n.value, int)
                and not isinstance(n.value, bool) and n.value == 0x24
            ]
            if path.name == "rcn3_duml.py":
                self.assertEqual(len(int_36_nodes), 1)
            else:
                self.assertEqual(int_36_nodes, [], str(path))
        # Confirm the single 0x24 constant is the documented mapping key.
        tree = ast.parse((HERE.parents[1] / "rcn3_duml.py").read_text(encoding="utf-8"))
        found = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "OWNER_GATED_COMMANDS":
                        found = True
                        self.assertIn("36", ast.dump(node))
        self.assertTrue(found)


if __name__ == "__main__":
    unittest.main()
