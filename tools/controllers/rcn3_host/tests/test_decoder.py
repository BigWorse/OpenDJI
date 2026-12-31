"""Offline decoder tests (no hardware, no serial/USB/pyusb imports).

Fixtures are reconstructed/synthetic as noted in the fixture headers; these
tests exercise decoder plumbing and known external vectors, not independent
hardware-proof of public offset tables.
"""

import json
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
    CandidateField,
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

TOOLYA_VECTOR = bytes.fromhex("550e04662a1b112740076401349d")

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
    def test_toolya_external_vector(self):
        # External known vector from tools/duml/duml/frame.py docstring/selftest.
        self.assertEqual(crc8(TOOLYA_VECTOR[:3]), 0x66)
        self.assertEqual(crc16(TOOLYA_VECTOR[:-2]), 0x9D34)
        frame, used = decode(TOOLYA_VECTOR)
        self.assertEqual(used, len(TOOLYA_VECTOR))
        self.assertEqual((frame.sender, frame.receiver), (0x2A, 0x1B))
        self.assertEqual(frame.seq, 0x2711)
        self.assertEqual((frame.cmd_type, frame.route), (0x40, (0x07, 0x64)))
        self.assertEqual(frame.payload, b"\x01")
        self.assertEqual(encode(frame), TOOLYA_VECTOR)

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

    def test_false_sync_plausible_header_does_not_swallow_valid_frame(self):
        good = mk(0x06, 0x0A, 1, 0x20, 0x06, 0x1E, LIVE_061E_6B)
        for total in (38, 100):
            fake = bytes([
                0x55,
                total & 0xFF,
                ((total >> 8) & 0x03) | (1 << 2),
                0x00,  # deliberately wrong CRC8
            ])
            self.assertNotEqual(crc8(fake[:3]), fake[3])
            blob = fake + good
            # Whole buffer.
            dec = StreamDecoder()
            msgs = dec.feed(blob)
            self.assertEqual([m.route for m in msgs], [(6, 0x1E)],
                             f"total={total} whole")
            self.assertEqual(dec.finish(), b"")
            self.assertGreaterEqual(dec.stats.framing_errors, 1)
            # Byte-by-byte feed.
            dec2 = StreamDecoder()
            msgs2 = []
            for b in blob:
                msgs2.extend(dec2.feed(bytes([b])))
            self.assertEqual([m.route for m in msgs2], [(6, 0x1E)],
                             f"total={total} bytewise")
            self.assertEqual(dec2.finish(), b"")
            self.assertGreaterEqual(dec2.stats.framing_errors, 1)

    def test_header_crc8_error_counted_and_resync(self):
        good = mk(0x06, 0x0A, 1, 0x20, 0x06, 0x1E, LIVE_061E_6B)
        bad = bytearray(good)
        bad[3] ^= 0x01
        dec = StreamDecoder()
        msgs = dec.feed(bytes(bad) + good)
        self.assertEqual([m.route for m in msgs], [(6, 0x1E)])
        self.assertGreaterEqual(dec.stats.framing_errors, 1)
        self.assertEqual(dec.stats.crc_errors, 0)
        self.assertEqual(dec.finish(), b"")

    def test_bad_version_and_short_length_rejected(self):
        good = mk(0x06, 0x0A, 1, 0x20, 0x06, 0x1E, LIVE_061E_6B)
        # Unsupported version nibble (2<<2 = 0x08) with otherwise plausible header.
        bad_version = bytes([0x55, 0x0D, 0x08, 0x00])
        dec = StreamDecoder()
        msgs = dec.feed(bad_version + good)
        self.assertEqual([m.route for m in msgs], [(6, 0x1E)])
        self.assertGreaterEqual(dec.stats.framing_errors, 1)
        # Too-short total (< BODY_OVERHEAD=6).
        short = bytes([0x55, 0x05, 0x04, crc8(bytes([0x55, 0x05, 0x04]))])
        dec2 = StreamDecoder()
        msgs2 = dec2.feed(short + good)
        self.assertEqual([m.route for m in msgs2], [(6, 0x1E)])
        self.assertGreaterEqual(dec2.stats.framing_errors, 1)

    def test_truncated_frame_completed_later_and_reset(self):
        good = mk(0x0E, 0x2A, 0x5009, 0x80, 0x06, 0x01, LIVE_0601_25B)
        dec = StreamDecoder()
        self.assertEqual(dec.feed(good[:5]), [])
        self.assertEqual(dec.stats.partial_bytes, 5)
        msgs = dec.feed(good[5:])
        self.assertEqual([m.route for m in msgs], [(6, 1)])
        self.assertEqual(dec.finish(), b"")
        self.assertEqual(dec.stats.frames, 1)

        # reset() clears buffered partial bytes and stats.
        dec2 = StreamDecoder()
        dec2.feed(good[:7])
        dec2.reset()
        self.assertEqual(dec2.finish(), b"")
        self.assertEqual(dec2.stats.frames, 0)
        self.assertEqual(dec2.stats.partial_bytes, 0)
        msgs2 = dec2.feed(good)
        self.assertEqual([m.route for m in msgs2], [(6, 1)])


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
        self.assertEqual(msg.classification, "reply")  # live t=0x80
        self.assertIn("no_axis_mapping_until_motion_correlation", msg.flags)
        self.assertIn("not_public_38B_layout", msg.flags)

    def test_0601_25b_from_0a_route_preserved(self):
        wire = mk(0x0E, 0x0A, 0x5206, 0x80, 0x06, 0x01, LIVE_0601_25B)
        msg = decode_message(decode(wire)[0], wire)
        self.assertEqual((msg.source, msg.target, msg.seq), (0x0E, 0x0A, 0x5206))
        self.assertEqual(msg.variant, "live_25B_sparrow2")
        self.assertEqual(msg.classification, "reply")

    def test_0601_25b_odd_source_flagged(self):
        wire = mk(0x06, 0x2A, 0x5206, 0x80, 0x06, 0x01, LIVE_0601_25B)
        msg = decode_message(decode(wire)[0], wire)
        self.assertEqual(msg.variant, "live_25B_sparrow2")
        self.assertIn("source_not_0x0e_for_sparrow2_variant", msg.flags)

    def test_0627_45b_live_unknown_layout_and_both_varying_bytes(self):
        # Actual payloads observed in logs/01-probe.txt:34 and 02-sticks lines 3/17:
        #   c7/17, c8/18, c7/18  (byte 11 and byte 19 vary independently).
        p_c7_17 = bytes.fromhex(
            "002000000038084708e707c7074707000010001700000000000000000000000000000000000000000000000000"
        )
        p_c8_18 = bytes.fromhex(
            "002000000038084708e707c8074707000010001800000000000000000000000000000000000000000000000000"
        )
        p_c7_18 = bytes.fromhex(
            "002000000038084708e707c7074707000010001800000000000000000000000000000000000000000000000000"
        )
        for payload in (p_c7_17, p_c8_18, p_c7_18):
            self.assertEqual(len(payload), 45)
        self.assertEqual(LIVE_0627_45B, p_c7_17)

        wire = mk(0x06, 0x2A, 0x500A, 0x80, 0x06, 0x27, p_c7_17)
        msg = decode_message(decode(wire)[0], wire)
        self.assertEqual(msg.kind, "rc_detection")
        self.assertEqual(msg.variant, "live_45B_unknown_layout")
        self.assertEqual(msg.payload, p_c7_17)
        self.assertEqual(msg.fields, [])
        self.assertEqual(msg.classification, "reply")
        self.assertIn("no_mode_button_mapping_until_motion_correlation", msg.flags)
        names = {c.name: c for c in msg.candidates}
        self.assertEqual(names["observed_varying_byte_11"].value, 0xC7)
        self.assertEqual(names["observed_varying_byte_11"].payload_offset, 11)
        self.assertEqual(names["observed_varying_byte_11"].confidence, "LIVE")
        self.assertEqual(names["observed_varying_byte_19"].value, 0x17)
        self.assertEqual(names["observed_varying_byte_19"].payload_offset, 19)
        self.assertEqual(names["observed_varying_byte_19"].confidence, "LIVE")

        cases = [
            (p_c7_17, 0xC7, 0x17, 0x06, 0x2A, 0x500A),
            (p_c8_18, 0xC8, 0x18, 0x0E, 0x2A, 0x5201),
            (p_c7_18, 0xC7, 0x18, 0x06, 0x0A, 0x5207),
        ]
        for payload, b11, b19, src, dst, seq in cases:
            w = mk(src, dst, seq, 0x80, 0x06, 0x27, payload)
            m = decode_message(decode(w)[0], w)
            cands = {c.name: c.value for c in m.candidates}
            self.assertEqual(cands["observed_varying_byte_11"], b11)
            self.assertEqual(cands["observed_varying_byte_19"], b19)
            self.assertEqual((m.source, m.target), (src, dst))

    def test_061e_6b_live_push_hypotheses(self):
        wire = mk(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, LIVE_061E_6B)
        msg = decode_message(decode(wire)[0], wire)
        self.assertEqual(msg.kind, "rc_status")
        self.assertEqual(msg.variant, "live_6B_status_push")
        self.assertEqual(msg.classification, "push")
        self.assertEqual(msg.payload, LIVE_061E_6B)
        self.assertEqual(msg.fields, [])
        cands = {c.name: c for c in msg.candidates}
        self.assertEqual(cands["possible_voltage_mv"].value, 2600)
        self.assertEqual(cands["possible_percent"].value, 100)
        self.assertEqual(cands["possible_status"].value, 1)
        for c in cands.values():
            self.assertEqual(c.confidence, HYPOTHESIS)
        self.assertIn("payload_semantics_hypothesis_only", msg.flags)

    def test_reply_push_unknown_classification(self):
        for cmd_type, expected in ((0x80, "reply"), (0x20, "push"),
                                   (0x40, "request"), (0xC0, "reply")):
            wire = mk(0x06, 0x0A, 1, cmd_type, 0x06, 0x1E, LIVE_061E_6B)
            msg = decode_message(decode(wire)[0], wire)
            self.assertEqual(msg.classification, expected)
        unknown = mk(0x06, 0x0A, 1, 0x33, 0x06, 0x1E, LIVE_061E_6B)
        msg_u = decode_message(decode(unknown)[0], unknown)
        self.assertEqual(msg_u.classification, "unknown")
        self.assertIn("unknown_cmd_type", msg_u.flags)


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

    def test_to_dict_json_serializable_with_populated_fields(self):
        wire = mk(0x06, 0x2A, 1, 0x80, 0x06, 0x01, LIVE_0601_25B)
        msg = decode_message(decode(wire)[0], wire)
        msg.fields.append(CandidateField(
            name="synthetic_verified_field",
            payload_offset=0,
            raw=b"\x00",
            value=0,
            confidence="LIVE",
            note="test",
        ))
        data = msg.to_dict()
        encoded = json.dumps(data)
        decoded = json.loads(encoded)
        self.assertEqual(decoded["fields"][0]["raw_hex"], "00")
        self.assertNotIn("raw", decoded["fields"][0])
        self.assertEqual(decoded["classification"], "reply")


if __name__ == "__main__":
    unittest.main()
