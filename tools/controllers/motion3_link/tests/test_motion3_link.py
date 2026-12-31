"""Offline tests for the Motion 3 (RC221) link validator, log parser and FSM.

No device, no RF, no writes: everything runs on synthetic fixtures derived
from the documented formats (see fixtures/ headers), plus cross-implementation
checks against the repo's validated DUML v1 codec in tools/duml.

Run: python3 -m unittest discover -s tools/controllers/motion3_link/tests -v
"""
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)                 # tools/controllers/motion3_link
TOOLS = os.path.dirname(PKG)                # tools/controllers
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.join(os.path.dirname(TOOLS), "duml"))  # tools/duml

from motion3_link import frames as F          # noqa: E402
from motion3_link.frames import (             # noqa: E402
    Evidence, FrameKind, StreamValidator, parse_stick, parse_wl, parse_rm, parse_v1,
    parse_param_push, stick_drop_condition, unpack_channels,
)
from motion3_link.fsm import (                # noqa: E402
    LinkState, PairState, SessionFSM, StickState,
)
from motion3_link.logparse import (           # noqa: E402
    LogKind, RC_TYPE_BY_SUBSTRING, parse_log_line, parse_log_text, strstr_rc_type,
)
from motion3_link.validate import main as cli_main, parse_hex_text  # noqa: E402

from duml.frame import Frame as DumlFrame, encode as duml_encode, decode as duml_decode, FrameError  # noqa: E402

FIXTURES = os.path.join(PKG, "fixtures")

# Byte-exact vector produced by the repo-validated DUML encoder
# (tools/duml/duml/frame.py) for sender 0x0d -> receiver 0x01, seq 5, 00/ff;
# the Android strict validator independently accepts it.
RC_DUML_VECTOR = bytes.fromhex("550d04330d0105000000ffaac7")


class TestWlFrames(unittest.TestCase):
    def test_valid_pair_start_roundtrip(self):
        raw = F.encode_wl(bytes([0x04, 0x00, 0x00, 0x01]))
        p = parse_wl(raw)
        self.assertTrue(p.ok, p.errors)
        self.assertEqual(p.fields["total_len"].value, 8)          # payload 4 + 4
        self.assertEqual(p.fields["flag_bit6"].value, True)
        self.assertEqual(p.fields["data_type"].value, 4)           # payload[0] & 0x1f
        self.assertEqual(p.fields["data_type"].evidence, Evidence.OBSERVED)

    def test_len_below_4_rejected(self):
        p = parse_wl(bytes([0x69, 0x43, 0x56, 0x00]))
        self.assertFalse(p.ok)
        self.assertIn("total_len 3", p.errors[0])

    def test_bad_checksum_detected(self):
        raw = bytearray(F.encode_wl(bytes([1, 0, 0, 0])))
        raw[3] ^= 0xFF
        p = parse_wl(bytes(raw))
        self.assertFalse(p.ok)
        self.assertIn("checksum", p.errors[0])

    def test_truncated_reported(self):
        p = parse_wl(F.encode_wl(b"\x04\x00\x00\x01")[:5])
        self.assertFalse(p.ok)
        self.assertIn("truncated", p.errors[0])

    def test_short_payloads_do_not_throw(self):
        # regression: 0/1/2-byte payloads used to raise IndexError on payload[1]/[2]
        for payload in (b"", b"\x00", b"\x00\x01"):
            p = parse_wl(F.encode_wl(payload))
            self.assertTrue(p.ok, (payload, p.errors))
            self.assertEqual(p.fields["payload"].value, payload)
            if len(payload) < 2:
                self.assertEqual(p.fields["payload_b1"].evidence, Evidence.UNKNOWN)
        # through the streaming validator as well
        sv = StreamValidator()
        events = sv.feed(F.encode_wl(b"\x00") + F.encode_wl(b"")) + sv.flush()
        self.assertEqual([e.kind for e in events], [FrameKind.VALID_WL, FrameKind.VALID_WL])

    def test_doc_len_discrepancy(self):
        # Source doc quotes "byte1 0x44 for a 4-byte payload" for the pair
        # request while its own parse rule is total_len = payload + 4 (= 8).
        # Under the rule, 0x44 means total_len 4 = empty payload.
        p = parse_wl(bytes([0x69, 0x44, 0x56, 0x00]))
        self.assertTrue(p.ok, p.errors)
        self.assertEqual(p.fields["total_len"].value, 4)
        self.assertEqual(p.fields["payload"].value, b"")  # zero-length payload


class TestRmFrames(unittest.TestCase):
    def test_valid_stick_mode6(self):
        body = F.encode_stick(mode=6)
        p = parse_rm(F.encode_rm(2, body, seq=0x10))
        self.assertTrue(p.ok, p.errors)
        self.assertEqual(p.fields["data_type"].value, 2)
        self.assertEqual(p.fields["body"].value, body)

    def test_total_len_range(self):
        p = parse_rm(bytes([0x96, 0x06, 0x00, 0, 0, 2, 0]))  # total 6 < 7
        self.assertFalse(p.ok)
        p = parse_rm(bytes([0x96, 0x08, 0x04, 0, 0, 2, 0, 0]))  # total 0x408 > 0x407
        self.assertFalse(p.ok)

    def test_bad_checksum(self):
        raw = bytearray(F.encode_rm(2, F.encode_stick(mode=6)))
        raw[3] ^= 0x01
        self.assertFalse(parse_rm(bytes(raw)).ok)


class TestV1Frames(unittest.TestCase):
    def test_roundtrip(self):
        raw = F.encode_v1(0x0D, 0x01, seq=5, cmd_type=0, cmd_set=0, cmd_id=0xFF, payload=b"\x00\x01")
        p = parse_v1(raw)
        self.assertTrue(p.ok, p.errors)
        self.assertEqual(p.fields["seq"].value, 5)
        self.assertEqual((p.fields["cmd_set"].value, p.fields["cmd_id"].value), (0, 0xFF))
        self.assertEqual(p.fields["version_nibble"].value, 1)
        self.assertEqual(p.fields["crc8_poly"].value, (F.V1_CRC8_POLY, True))
        self.assertEqual(p.fields["crc8_poly"].evidence, Evidence.OBSERVED)

    def test_payload_limit(self):
        raw = F.encode_v1(1, 2, 0, 0, 0, 0, payload=b"\x00" * 0x73)  # 115 > 0x72
        p = parse_v1(raw)
        self.assertFalse(p.ok)

    def test_crc_can_be_skipped(self):
        raw = bytearray(F.encode_v1(1, 2, 0, 0, 0, 0))
        raw[3] ^= 0xFF
        self.assertFalse(parse_v1(bytes(raw), crc=True).ok)
        self.assertTrue(parse_v1(bytes(raw), crc=False).ok)

    def test_fuzz_totals_never_throw(self):
        # regression: totals 1..10 used to raise IndexError; 11/12 were misclassified
        # as CRC errors. Minimum documented total is 13.
        for total in range(0, 17):
            lo, hi = total & 0xFF, ((total >> 8) & 0x03) | 0x04  # version nibble V1
            head = bytes([0x55, lo, hi])
            for buf in (head + b"\x00" * max(0, total - 3),   # exact declared length
                        head + b"\x00" * 20,                   # inconsistent (longer) buffer
                        head):                                 # header only
                p = parse_v1(buf)  # must not raise
                if total < 13 and len(buf) >= 3:
                    self.assertFalse(p.ok)
                    self.assertTrue(any("invalid v1 total_len" in e for e in p.errors),
                                    (total, buf, p.errors))
                if len(buf) < 3:
                    self.assertFalse(p.ok)

    def test_short_rm_type1_bodies_classified_cleanly(self):
        sv = StreamValidator()
        for body in (b"", b"\x55", b"\x55\x0a", b"\x55\x0a\x04", b"\x55\x0a\x04\x00\x00\x00\x00\x00\x00"):
            events = sv.feed(F.encode_rm(1, body, seq=0)) + sv.flush()
            kinds = [e.kind for e in events]
            self.assertIn(FrameKind.VALID_RM, kinds)
            self.assertNotIn(FrameKind.VALID_V1, kinds)
            # short v1 declarations are invalid length, never a crash or a CRC verdict
            for e in events:
                if e.kind == FrameKind.INVALID_LENGTH and "total_len" in e.fields:
                    self.assertLess(e.fields["total_len"].value, 13)


class TestCrossDuml(unittest.TestCase):
    """Cross-implementation checks against the repo-validated DUML v1 codec
    (tools/duml/duml/frame.py) — not a self round-trip."""

    def test_encode_matches_repo_codec_byte_exact(self):
        cases = [
            dict(sender=0x0D, receiver=0x01, seq=5, cmd_type=0, cmd_set=0, cmd_id=0xFF, payload=b""),
            dict(sender=0x0D, receiver=0x01, seq=7, cmd_type=0, cmd_set=0, cmd_id=0xFF, payload=b"\x01\x02"),
            dict(sender=0x6E, receiver=0x6E, seq=0, cmd_type=0x40, cmd_set=0, cmd_id=0x07, payload=b"\x00"),
        ]
        for c in cases:
            mine = F.encode_v1(c["sender"], c["receiver"], c["seq"], c["cmd_type"],
                               c["cmd_set"], c["cmd_id"], c["payload"])
            theirs = duml_encode(DumlFrame(c["sender"], c["receiver"], c["seq"], c["cmd_type"],
                                           c["cmd_set"], c["cmd_id"], c["payload"]))
            self.assertEqual(mine, theirs, c)

    def test_rc_vector_accepted_and_reproduced(self):
        fr, used = duml_decode(RC_DUML_VECTOR)
        self.assertEqual((fr.sender, fr.receiver, fr.seq, fr.cmd_set, fr.cmd_id, fr.payload),
                         (0x0D, 0x01, 5, 0, 0xFF, b""))
        self.assertEqual(used, 13)
        self.assertEqual(F.encode_v1(0x0D, 0x01, 5, 0, 0, 0xFF), RC_DUML_VECTOR)
        p = parse_v1(RC_DUML_VECTOR)
        self.assertTrue(p.ok, p.errors)

    def test_my_frames_accepted_by_repo_codec(self):
        raw = F.encode_v1(0x0D, 0x01, seq=9, cmd_type=0x00, cmd_set=0x00, cmd_id=0xFF, payload=b"\xaa\xbb")
        fr, used = duml_decode(raw)
        self.assertEqual(used, len(raw))
        self.assertEqual(fr.payload, b"\xaa\xbb")
        p = parse_v1(duml_encode(DumlFrame(1, 2, 3, 0x40, 0x06, 0x2F, b"\x01")))
        self.assertTrue(p.ok, p.errors)
        self.assertEqual((p.fields["cmd_set"].value, p.fields["cmd_id"].value), (6, 0x2F))

    def test_old_msb_poly_frame_rejected_by_default(self):
        # labeled experiment only: MSB 0x07/0x1021 is NOT the DJI algorithm
        msb = F.encode_v1(1, 2, 0, 0, 0, 0, reflected=False, crc8_poly=0x07, crc16_poly=0x1021)
        self.assertFalse(parse_v1(msb).ok)
        with self.assertRaises(FrameError):
            duml_decode(msb)


class TestStickPayload(unittest.TestCase):
    def test_neutral_channels_and_mode(self):
        body = F.encode_stick(mode=6)
        p = parse_stick(body)
        self.assertTrue(p.ok)
        self.assertEqual(p.fields["channels_11bit"].value, [1024] * 5)
        self.assertEqual(p.fields["stick_mode"].value, 6)
        self.assertFalse(p.fields["drop"].value)

    def test_mode3(self):
        p = parse_stick(F.encode_stick(mode=3))
        self.assertEqual(p.fields["stick_mode"].value, 3)

    def test_len_mismatch(self):
        p = parse_stick(b"\x00" * 10)
        self.assertFalse(p.ok)
        self.assertIn("invalid msg_len: 10, should be: 13", p.errors[0])

    def test_drop_condition(self):
        # (w8 & 0x1c) == 0x1c and msg[0]&1 and not msg[12]&2
        body = bytearray(F.encode_stick(mode=7, flags_b0=1))  # mode 7 -> w8 bits all ones
        body[12] = 0x00
        self.assertTrue(stick_drop_condition(bytes(body)))
        body[12] = 0x02
        self.assertFalse(stick_drop_condition(bytes(body)))

    def test_channel_unpack_offsets(self):
        body = F.encode_stick(channels=(364, 1024, 1684, 0, 2047), mode=6)
        self.assertEqual(unpack_channels(body), [364, 1024, 1684, 0, 2047])

    def test_param_push_25b(self):
        payload = bytes([0x00, 0x04] * 4) + bytes([0x00, 0x04, 0x00, 0x00]) + bytes([0x80]) + b"\x00" * 12
        p = parse_param_push(payload)
        self.assertTrue(p.ok, p.errors)
        self.assertEqual(p.fields["channels_u16x4"].value, [0x400] * 4)
        self.assertEqual(p.fields["u32_at_8"].value, 0x400)
        self.assertEqual(p.fields["flag_b12"].value, 0x80)
        self.assertTrue(p.fields["rest_zero"].value)
        self.assertFalse(parse_param_push(b"\x00" * 13).ok)


class TestStreamValidator(unittest.TestCase):
    def test_fixture_kinds(self):
        with open(os.path.join(FIXTURES, "motion3_frames.hex")) as fh:
            data = parse_hex_text(fh.read())
        sv = StreamValidator()
        events = sv.feed(data) + sv.flush()
        kinds = [e.kind for e in events]
        for expected in (FrameKind.VALID_WL, FrameKind.INVALID_LENGTH, FrameKind.INVALID_CHECKSUM,
                         FrameKind.VALID_RM, FrameKind.VALID_STICK, FrameKind.VALID_V1,
                         FrameKind.OUT_OF_ORDER, FrameKind.UNSUPPORTED_TYPE,
                         FrameKind.STICK_LEN_MISMATCH, FrameKind.RESYNC):
            self.assertIn(expected, kinds, f"missing {expected}")
        # truncated halves recombine into one valid stick frame, so no TRUNCATED at EOF
        self.assertNotIn(FrameKind.TRUNCATED, kinds)
        stick = [e for e in events if e.kind == FrameKind.VALID_STICK]
        self.assertEqual(len(stick), 3)  # mode6, mode3, recombined
        modes = sorted(e.fields["stick_mode"].value for e in stick)
        self.assertEqual(modes, [3, 6, 6])
        # the cross-implementation DUML vector inside RM type 1 must be VALID_V1
        v1 = [e for e in events if e.kind == FrameKind.VALID_V1]
        self.assertEqual(sorted(e.fields["seq"].value for e in v1), [3, 5, 5])

    def test_truncated_at_flush(self):
        sv = StreamValidator()
        events = sv.feed(F.encode_rm(2, F.encode_stick(mode=6))[:10])
        self.assertEqual(events, [])
        events = sv.flush()
        self.assertEqual([e.kind for e in events], [FrameKind.TRUNCATED])

    def test_split_feed(self):
        raw = F.encode_rm(2, F.encode_stick(mode=6))
        sv = StreamValidator()
        events = sv.feed(raw[:5]) + sv.feed(raw[5:]) + sv.flush()
        self.assertEqual([e.kind for e in events], [FrameKind.VALID_RM, FrameKind.VALID_STICK])

    def test_out_of_order_v1_seq(self):
        sv = StreamValidator()
        data = F.encode_rm(1, F.encode_v1(1, 2, seq=5, cmd_type=0, cmd_set=0, cmd_id=0xFF))
        data += F.encode_rm(1, F.encode_v1(1, 2, seq=3, cmd_type=0, cmd_set=0, cmd_id=0xFF))
        data += F.encode_rm(1, F.encode_v1(1, 2, seq=6, cmd_type=0, cmd_set=0, cmd_id=0xFF))
        events = sv.feed(data)
        self.assertEqual([e.kind for e in events].count(FrameKind.OUT_OF_ORDER), 1)

    def test_resync_after_garbage(self):
        sv = StreamValidator()
        events = sv.feed(b"\x00\x11\x22" + F.encode_wl(b"\x04\x00\x00\x02"))
        self.assertEqual(events[0].kind, FrameKind.RESYNC)
        self.assertEqual(events[-1].kind, FrameKind.VALID_WL)


class TestLogParser(unittest.TestCase):
    def test_each_documented_pattern(self):
        samples = {
            "gfsk_agent: stick_proc: gfsk_stick_fwd, freq: 198Hz, curr seq_id: 4021, stick mode: 6": LogKind.STICK_FREQ,
            "link_mgr: period tag=period, sn/hash-id/type/model/sta [7E7XM2J0031K3B, aaf79afe, 6, 1, 1]": LogKind.PEER_DUMP,
            "dev_mgr: rf/rssi1/2[..] rc-sta[1]": LogKind.RC_STA,
            "getFpvRCInfoSync(): peer_host=0xd01, msg_id:0xff -> NAVI rc221 20240812|110759": LogKind.NAVI_ID,
            "device_info RC is rc221": LogKind.DEVICE_INFO_RC,
            "updateRCInfo: rc type change from 0 to 5": LogKind.RC_TYPE_CHANGE,
            "specialRemoteControl ... rc_ctrl->rc_type invalid": LogKind.RC_TYPE_INVALID,
            "RCSignalPercent: rcSignalPercent=90, rc2GlsSignalPercent=90, gls2UavSignalPercent=90, Flag1=1, Flag2=1": LogKind.SIGNAL_PERCENT,
            "RCSignalPercent: ... isGfskSupported 1, StandardRCConnected 0, isStandardRcOwnFlightAuth 0": LogKind.GFSK_FLAGS,
            "SpecialManager:stick mode changed from 255 to 3": LogKind.STICK_MODE_CHANGED,
            "[PAIR][STATUS]:pairing op_code: 1 from host: 0x1c00, seq: 7, pair_state: 1": LogKind.PAIR_STATUS,
            "gfsk_dev_mgr_pair_ack: get succ ack of sub cmdid: 0x4": LogKind.PAIR_ACK,
            "link_mgr: update_peer_dev tag=event, sta curr/new[3 -> 1]": LogKind.PEER_STA_CHANGE,
            "invalid pkt checksum 0x12, calc checksum 0x34": LogKind.CHECKSUM_ERROR,
            "not support data type: 9": LogKind.UNSUPPORTED_TYPE,
            "invalid msg_len: 10, should be: 13": LogKind.STICK_LEN,
            "gfsk_agent: stick_proc: gfsk_stick_fwd, drop": LogKind.STICK_DROP,
            "area[1, CE] def-mode/r_num[14, 2] fm-changed[0->14] fm-info[14, 2403-2411, 2466-2472]": LogKind.AREA_FM,
            "freq report: frequency mode 14": LogKind.FREQ_MODE,
        }
        for line, kind in samples.items():
            ev = parse_log_line(1, line)
            self.assertEqual(ev.kind, kind, f"{line!r} -> {ev.kind}")
        ev = parse_log_line(1, "NAVI rc221 20240812|110759")
        self.assertEqual(ev.fields["rc_type"], 5)  # rc221 -> RC_TYPE_RC221 (type 5)
        self.assertEqual(RC_TYPE_BY_SUBSTRING["rc171"], 6)
        self.assertEqual(parse_log_line(1, "something else entirely").kind, LogKind.UNPARSED)

    def test_navi_strstr_substring_semantics(self):
        # strstr scans the whole reply: the code may appear anywhere, not only
        # as the first token after NAVI
        ev = parse_log_line(1, "device_info resp_buf = NAVI xx rc221 yy 20240812|110759")
        self.assertEqual(ev.fields["rc_code"], "rc221")
        self.assertEqual(ev.fields["rc_type"], 5)
        self.assertEqual(ev.fields["match"], "substring")
        self.assertEqual(strstr_rc_type("NAVI rc171 v01"), ("rc171", 6))
        self.assertEqual(strstr_rc_type("NAVI unknown"), (None, None))
        # ordered table: first listed key wins, like the firmware's strstr chain
        self.assertEqual(strstr_rc_type("rc171 and rc221 both present"), ("rc221", 5))

    def test_fixture_log(self):
        with open(os.path.join(FIXTURES, "motion3_session.log")) as fh:
            events, unparsed = parse_log_text(fh.read())
        self.assertEqual(unparsed, 0)
        self.assertTrue(any(e.kind == LogKind.STICK_FREQ for e in events))


class TestSessionFsm(unittest.TestCase):
    def test_full_motion3_session(self):
        with open(os.path.join(FIXTURES, "motion3_session.log")) as fh:
            events, _ = parse_log_text(fh.read())
        fsm = SessionFSM()
        for ev in events:
            if ev.kind != LogKind.UNPARSED:
                fsm.handle_log(ev)
        s = fsm.summary()
        self.assertEqual(s["link"], LinkState.NO_PEER.value)   # ends link-lost
        self.assertEqual(s["rc_code"], "")                      # identity cleared on link loss
        self.assertEqual(s["rc_type"], 0)
        self.assertEqual(s["stick"], StickState.MODE6.value)
        self.assertEqual(s["signal_percent"]["rc"], 90)
        self.assertEqual(s["out_of_order"], 1)   # seq 4021 repeated after 4023
        self.assertEqual(s["errors"], 3)         # checksum, unsupported type, msg_len
        states = [t[2] for t in s["transitions"] if t[0] == "link"]
        self.assertEqual(states, [LinkState.PEER_RECORDED.value, LinkState.LINKED.value,
                                  LinkState.IDENTIFIED.value, LinkState.LINK_LOST.value,
                                  LinkState.NO_PEER.value])
        self.assertEqual(s["pair"], PairState.PAIR_IDLE.value)

    def test_identity_before_link_is_invalid_transition(self):
        # regression: NAVI rc221 while NO_PEER must not activate identity/link
        fsm = SessionFSM()
        fsm.handle_log(parse_log_line(1, "NAVI rc221 20240812|110759"))
        self.assertEqual(fsm.out_of_order, 1)
        self.assertEqual(fsm.rc_type, 0)
        self.assertEqual(fsm.rc_code, "")
        self.assertEqual(fsm.link, LinkState.NO_PEER)
        self.assertEqual(fsm.transitions, [])
        # same guard for RC_TYPE_CHANGE and DEVICE_INFO_RC
        fsm.handle_log(parse_log_line(2, "updateRCInfo: rc type change from 0 to 5"))
        fsm.handle_log(parse_log_line(3, "device_info RC is rc221"))
        self.assertEqual(fsm.out_of_order, 3)
        self.assertEqual(fsm.link, LinkState.NO_PEER)
        self.assertEqual(fsm.rc_type, 0)
        self.assertEqual(fsm.transitions, [])

    def test_identified_sticky_while_link_up(self):
        # regression: rc-sta[1] while IDENTIFIED must not regress to LINKED
        fsm = SessionFSM()
        for ln in ("link_mgr: period tag=period, sn/hash-id/type/model/sta [7E7XM2J0031K3B, aaf79afe, 6, 1, 1]",
                   "NAVI rc221 20240812|110759",
                   "dev_mgr: rf/rssi1/2[1,~35,127] rc-sta[1] rc[x][1]",
                   "link_mgr: update_peer_dev tag=event, sta curr/new[1 -> 2]",
                   "link_mgr: period tag=period, sn/hash-id/type/model/sta [7E7XM2J0031K3B, aaf79afe, 6, 2, 2]"):
            fsm.handle_log(parse_log_line(1, ln))
        self.assertEqual(fsm.link, LinkState.IDENTIFIED)
        self.assertEqual(fsm.rc_type, 5)
        self.assertEqual([(t.fsm, t.from_state, t.to_state) for t in fsm.transitions
                          if t.fsm == "link"],
                         [("link", "NO_PEER", "LINKED"), ("link", "LINKED", "IDENTIFIED")])
        # identity is cleared when the link drops
        fsm.handle_log(parse_log_line(1, "dev_mgr: rc-sta[0]"))
        self.assertEqual(fsm.link, LinkState.NO_PEER)
        self.assertEqual(fsm.rc_type, 0)
        self.assertEqual(fsm.rc_code, "")

    def test_frame_events_drive_stick_state(self):
        fsm = SessionFSM()
        sv = StreamValidator()
        data = F.encode_rm(2, F.encode_stick(mode=6)) + F.encode_rm(2, F.encode_stick(mode=3))
        for ev in sv.feed(data):
            fsm.handle_frame(ev)
        self.assertEqual(fsm.stick, StickState.MODE3)
        bad = F.encode_rm(9, b"\x00" * 4)
        for ev in sv.feed(bad):
            fsm.handle_frame(ev)
        self.assertEqual(fsm.errors, 1)

    def test_pair_sub_fsm(self):
        fsm = SessionFSM()
        fsm.handle_log(parse_log_line(1, "[PAIR][STATUS]:pairing op_code: 1 from host: 0x1c00, seq: 7, pair_state: 1"))
        self.assertEqual(fsm.pair, PairState.PAIR_STARTING)
        fsm.handle_log(parse_log_line(2, "[PAIR][STATUS]:pairing op_code: 0 from host: 0x1c00, seq: 8, pair_state: 0"))
        self.assertEqual(fsm.pair, PairState.PAIR_IDLE)


class TestCli(unittest.TestCase):
    def test_cli_log_and_hex(self):
        rc = cli_main(["--format", "log", os.path.join(FIXTURES, "motion3_session.log")])
        self.assertEqual(rc, 0)
        rc = cli_main(["--format", "hex", os.path.join(FIXTURES, "motion3_frames.hex")])
        self.assertEqual(rc, 0)

    def test_cli_strict_fails_on_bad_fixture(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".hex", delete=False) as tmp:
            tmp.write("00: 96 06 00 00 00 02 00\n")  # total_len 6 < 7 -> INVALID_LENGTH
            path = tmp.name
        try:
            self.assertEqual(cli_main(["--format", "hex", "--strict", path]), 1)
            self.assertEqual(cli_main(["--format", "hex", path]), 0)
        finally:
            os.unlink(path)

    def test_validate_script_runs(self):
        # strip AppImage/binfmt env so the child interpreter starts cleanly
        # under Vibe Desktop as well as in a plain shell
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("APPIMAGE", "APPDIR", "LD_"))}
        exe = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else sys.executable
        script = os.path.join(PKG, "validate.py")
        out = subprocess.run([exe, script, "--format", "log",
                              os.path.join(FIXTURES, "motion3_session.log")],
                             capture_output=True, text=True, env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("rc_code=''", out.stdout)  # identity cleared after link loss
        out = subprocess.run([exe, script, "--format", "hex",
                              os.path.join(FIXTURES, "motion3_frames.hex")],
                             capture_output=True, text=True, env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("valid_v1", out.stdout)


if __name__ == "__main__":
    unittest.main()
