"""Offline decoder tests (no hardware, no serial/USB/pyusb imports)."""

import struct
import sys
import unittest
from pathlib import Path

CONTROLLERS = Path(__file__).resolve().parents[2]
if str(CONTROLLERS) not in sys.path:
    sys.path.insert(0, str(CONTROLLERS))

from rcn3_host.decoder import (  # noqa: E402
    HYPOTHESIS,
    PUBLIC_CLAIM,
    StreamDecoder,
    decode_bytes,
    decode_message,
)
from rcn3_host.duml_bridge import (  # noqa: E402
    CMD_TYPE_ACK,
    Frame,
    FrameError,
    crc8,
    crc16,
    decode,
    encode,
)

LIVE_0601_25B = bytes.fromhex(
    "00000004000004000004000004000004000004000004000004"
)
LIVE_0627_45B = bytes.fromhex(
    "002000000038084708e707c7074707000010001700000000000000000000000000000000000000000000000000"
)
assert len(LIVE_0601_25B) == 25
assert len(LIVE_0627_45B) == 45
LIVE_061E_6B = bytes.fromhex("280a00006401")


def mk(sender, receiver, seq, cmd_type, cset, cid, payload=b""):
    return encode(Frame(sender, receiver, seq, cmd_type, cset, cid, payload))


class CrcAndRoundtripTests(unittest.TestCase):
    def test_crc_known_values_and_frame_crc(self):
        self.assertEqual(crc16(b"123456789"), 0x7109)
        wire = mk(0x2A, 0x06, 0x5300, CMD_TYPE_ACK, 0x06, 0x01)
        self.assertEqual(crc8(wire[:3]), wire[3])
        self.assertEqual(crc16(wire[:-2]), wire[-2] | (wire[-1] << 8))
        # Corrupt CRC is rejected by the shared codec.
        bad = bytearray(wire)
        bad[-1] ^= 0x01
        with self.assertRaises(FrameError):
            decode(bytes(bad))

    def test_live_and_public_lengths_roundtrip(self):
        for payload in (LIVE_0601_25B, LIVE_0627_45B, LIVE_061E_6B,
                        bytes(38), bytes(58), bytes(19)):
            f = Frame(0x06, 0x2A, 0x1234, 0x80, 0x06, 0x27, payload)
            wire = encode(f)
            back, used = decode(wire)
            self.assertEqual(used, len(wire))
            self.assertEqual(back, f)


class StreamResyncTests(unittest.TestCase):
    def test_resync_garbage_corrupt_and_split_feeds(self):
        good1 = mk(0x0E, 0x2A, 0x5009, 0x80, 0x06, 0x01, LIVE_0601_25B)
        good2 = mk(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, LIVE_061E_6B)
        bad = bytearray(mk(0x06, 0x2A, 9, 0x80, 0x06, 0x27, LIVE_0627_45B))
        bad[-1] ^= 0xFF
        blob = b"\x00\x11\x22garbage" + good1 + bytes(bad) + b"\x55\x00" + good2

        dec = StreamDecoder()
        messages = []
        # Feed byte-by-byte to exercise partial-frame buffering too.
        for b in blob:
            messages.extend(dec.feed(bytes([b])))
        self.assertEqual([m.route for m in messages], [(6, 1), (6, 0x1E)])
        self.assertEqual(messages[0].payload, LIVE_0601_25B)
        self.assertEqual(messages[1].payload, LIVE_061E_6B)
        self.assertEqual(messages[0].source, 0x0E)
        self.assertEqual(messages[0].target, 0x2A)
        self.assertEqual(dec.stats.frames, 2)
        self.assertGreater(dec.stats.garbage_bytes, 0)
        self.assertGreaterEqual(dec.stats.resync_events, 2)
        self.assertEqual(dec.stats.crc_errors, 1)
        self.assertEqual(dec.finish(), b"")
        self.assertEqual(dec.stats.partial_bytes, 0)

    def test_trailing_partial_kept(self):
        good = mk(0x06, 0x0A, 1, 0x20, 0x06, 0x1E, LIVE_061E_6B)
        messages, stats, rest = decode_bytes(good + good[:5])
        self.assertEqual(len(messages), 1)
        self.assertEqual(rest, good[:5])
        self.assertEqual(stats.partial_bytes, 5)


class LiveFormatTests(unittest.TestCase):
    def test_0601_25b_live_sparrow2_no_axis_mapping(self):
        wire = mk(0x0E, 0x2A, 0x5009, 0x80, 0x06, 0x01, LIVE_0601_25B)
        msg = decode_message(decode(wire)[0], wire)
        self.assertEqual(msg.kind, "rc_channels")
        self.assertEqual(msg.variant, "live_25B_sparrow2")
        self.assertEqual(msg.source, 0x0E)
        self.assertEqual(msg.target, 0x2A)
        self.assertEqual(msg.payload, LIVE_0601_25B)
        self.assertEqual(msg.raw_frame, wire)
        self.assertEqual(msg.fields, [])
        self.assertEqual(msg.candidates, [])
        self.assertIn("no_axis_mapping_until_motion_correlation", msg.flags)
        self.assertIn("not_public_38B_layout", msg.flags)

    def test_0601_25b_from_0a_route_preserved(self):
        wire = mk(0x0E, 0x0A, 0x5206, 0x80, 0x06, 0x01, LIVE_0601_25B)
        msg = decode_message(decode(wire)[0], wire)
        self.assertEqual((msg.source, msg.target, msg.seq), (0x0E, 0x0A, 0x5206))
        self.assertEqual(msg.variant, "live_25B_sparrow2")

    def test_0627_45b_live_unknown_layout_and_varying_byte(self):
        wire = mk(0x06, 0x2A, 0x500A, 0x80, 0x06, 0x27, LIVE_0627_45B)
        msg = decode_message(decode(wire)[0], wire)
        self.assertEqual(msg.kind, "rc_detection")
        self.assertEqual(msg.variant, "live_45B_unknown_layout")
        self.assertEqual(msg.payload, LIVE_0627_45B)
        self.assertEqual(msg.fields, [])
        self.assertIn("no_mode_button_mapping_until_motion_correlation", msg.flags)
        names = {c.name: c for c in msg.candidates}
        self.assertEqual(names["observed_varying_byte_19"].value, 0x17)
        self.assertEqual(names["observed_varying_byte_19"].confidence, "LIVE")

        wire2 = mk(0x0E, 0x2A, 0x5201, 0x80, 0x06, 0x27,
                   LIVE_0627_45B[:19] + b"\x18" + LIVE_0627_45B[20:])
        msg2 = decode_message(decode(wire2)[0], wire2)
        names2 = {c.name: c for c in msg2.candidates}
        self.assertEqual(names2["observed_varying_byte_19"].value, 0x18)
        self.assertEqual((msg2.source, msg2.target), (0x0E, 0x2A))

    def test_061e_6b_live_push_hypotheses(self):
        wire = mk(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, LIVE_061E_6B)
        msg = decode_message(decode(wire)[0], wire)
        self.assertEqual(msg.kind, "rc_status")
        self.assertEqual(msg.variant, "live_6B_status_push")
        self.assertEqual(msg.classification, "push_or_async")
        self.assertEqual(msg.payload, LIVE_061E_6B)
        self.assertEqual(msg.fields, [])
        cands = {c.name: c for c in msg.candidates}
        self.assertEqual(cands["possible_voltage_mv"].value, 2600)
        self.assertEqual(cands["possible_percent"].value, 100)
        self.assertEqual(cands["possible_status"].value, 1)
        for c in cands.values():
            self.assertEqual(c.confidence, HYPOTHESIS)
        self.assertIn("payload_semantics_hypothesis_only", msg.flags)


class PublicFormatTests(unittest.TestCase):
    def test_0601_38b_public_candidates(self):
        payload = bytearray(38)
        vals = [1024, 1684, 364, 1024, 1200]
        for off, val in zip((13, 16, 19, 22, 25), vals):
            payload[off:off + 2] = struct.pack("<H", val)
        wire = mk(0x06, 0x2A, 0x6000, 0x80, 0x06, 0x01, bytes(payload))
        msg = decode_message(decode(wire)[0], wire)
        self.assertEqual(msg.variant, "public_38B_claim")
        self.assertEqual(msg.fields, [])
        cands = {c.name: c for c in msg.candidates}
        for idx, val in enumerate(vals):
            self.assertEqual(cands[f"axis{idx}"].value, val)
            self.assertEqual(cands[f"axis{idx}"].payload_offset, (13, 16, 19, 22, 25)[idx])
            self.assertEqual(cands[f"axis{idx}"].confidence, PUBLIC_CLAIM)
        self.assertIn("public_claim_layout_unverified", msg.flags)

    def test_0601_38b_all_zero_still_preserves_raw(self):
        payload = bytes(38)
        wire = mk(0x06, 0x2A, 0x6000, 0x80, 0x06, 0x01, payload)
        msg = decode_message(decode(wire)[0], wire)
        self.assertEqual(msg.payload, payload)
        self.assertEqual(msg.raw_frame, wire)
        self.assertEqual(msg.to_dict()["raw_frame_hex"], wire.hex())
        self.assertEqual(msg.to_dict()["payload_hex"], payload.hex())

    def test_0627_58b_public_candidates(self):
        payload = bytearray(58)
        payload[28] = 0x10
        payload[29] = 0x04
        wire = mk(0x06, 0x2A, 0x6001, 0x80, 0x06, 0x27, bytes(payload))
        msg = decode_message(decode(wire)[0], wire)
        self.assertEqual(msg.variant, "public_58B_claim")
        self.assertEqual(msg.fields, [])
        cands = {c.name: c for c in msg.candidates}
        self.assertEqual(cands["mode_byte"].value, 0x10)
        self.assertEqual(cands["mode_byte"].payload_offset, 28)
        self.assertEqual(cands["buttons_byte"].value, 0x04)
        self.assertEqual(cands["buttons_byte"].payload_offset, 29)
        self.assertEqual(cands["mode_byte"].confidence, PUBLIC_CLAIM)

    def test_061e_19b_public_battery_candidate(self):
        payload = bytearray(19)
        payload[15] = 77
        wire = mk(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, bytes(payload))
        msg = decode_message(decode(wire)[0], wire)
        self.assertEqual(msg.variant, "public_19B_status_claim")
        self.assertEqual(msg.fields, [])
        cands = {c.name: c for c in msg.candidates}
        self.assertEqual(cands["battery_percent"].value, 77)
        self.assertEqual(cands["battery_percent"].payload_offset, 15)
        self.assertEqual(cands["battery_percent"].confidence, PUBLIC_CLAIM)

    def test_unknown_length_is_flagged(self):
        wire = mk(0x06, 0x2A, 1, 0x80, 0x06, 0x01, b"\x00" * 10)
        msg = decode_message(decode(wire)[0], wire)
        self.assertEqual(msg.variant, "unknown_10B")
        self.assertIn("unknown_length", msg.flags)
        self.assertEqual(msg.payload, b"\x00" * 10)

    def test_other_route_preserved_raw(self):
        wire = mk(0x0E, 0x2A, 0x5000, 0x80, 0x00, 0x01, b"rc151b rc ver.a")
        msg = decode_message(decode(wire)[0], wire)
        self.assertEqual(msg.kind, "identity_version")
        self.assertEqual(msg.payload, b"rc151b rc ver.a")
        self.assertEqual(msg.raw_frame, wire)


if __name__ == "__main__":
    unittest.main()
