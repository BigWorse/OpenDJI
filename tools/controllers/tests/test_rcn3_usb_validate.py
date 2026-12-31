"""Offline tests for rcn3_usb_validate (RC-N3 / RC151 USB DUML fixtures).

The byte fixtures under tests/fixtures/rcn3_usb/ are hand-derived from the
documented 2026-12-25/26 read-only probes (no hardware is touched here):
lower-port raw DUML v1, cmd_type=0x80 replies, rc151b / rc151 / Sparrow
identities, LogicLink wrappers on the upper port, and malformed cases.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parents[1]
sys.path.insert(0, str(TOOLS / "controllers"))
sys.path.insert(0, str(TOOLS / "duml"))

import rcn3_usb_validate as rv  # noqa: E402
from duml.frame import FrameError, decode  # noqa: E402

FIXTURES = HERE / "fixtures" / "rcn3_usb"

# Documented reply frames: (fixture, sender, receiver, seq, cmd_set, cmd_id,
# cmd_type, payload).
REPLIES = [
    ("lower-ping-reply.hex", 0x0E, 0x02, 0x0001, 0x80, 0x00, 0x00, b"\x00"),
    ("lower-getversion-reply.hex", 0x0E, 0x02, 0x0002, 0x80, 0x00, 0x01,
     b"\x00\x00rc151b rc ver.a\x00"
     b"\x29\x04\x00\x60\x0a\x11\x00\x5f\xff\x03\x00\xc0"),
    ("lower-0945-reply.hex", 0x0E, 0x02, 0x0003, 0x80, 0x09, 0x45,
     bytes.fromhex("0100022a030000000000")),
    ("lower-061e-push.hex", 0x06, 0x0A, 0x0004, 0x00, 0x06, 0x1E,
     bytes.fromhex("280a00006401")),
    ("lower-092c-sparrow.hex", 0x0E, 0x02, 0x0005, 0x80, 0x09, 0x2C,
     b"\x54\x4d\x1a\x05\x14\x00\x00\x00\x00\x00Sparrow\x00\x00\x00"),
]


def read_fixture(name: str) -> bytes:
    return bytes.fromhex((FIXTURES / name).read_text().strip())


class FixtureTests(unittest.TestCase):
    """Fixture files must decode to exactly the documented fields."""

    def test_fixtures_decode_to_documented_fields(self):
        for name, sender, receiver, seq, ctype, cset, cid, payload in REPLIES:
            with self.subTest(fixture=name):
                raw = read_fixture(name)
                frame, used = decode(raw)
                self.assertEqual(used, len(raw), name)
                self.assertEqual(frame.sender, sender, name)
                self.assertEqual(frame.receiver, receiver, name)
                self.assertEqual(frame.seq, seq, name)
                self.assertEqual(frame.cmd_type, ctype, name)
                self.assertEqual(frame.cmd_set, cset, name)
                self.assertEqual(frame.cmd_id, cid, name)
                self.assertEqual(frame.payload, payload, name)

    def test_identity_payloads_are_documented(self):
        self.assertIn(b"rc151b rc ver.a",
                      read_fixture("lower-getversion-reply.hex"))
        self.assertIn(b"Sparrow", read_fixture("lower-092c-sparrow.hex"))

    def test_known_routes_are_classified(self):
        for name, want in [("lower-ping-reply.hex", "ping"),
                           ("lower-getversion-reply.hex", "get-version"),
                           ("lower-0945-reply.hex", "ofdm channel/nf"),
                           ("lower-061e-push.hex", "rc battery push"),
                           ("lower-092c-sparrow.hex",
                            "module identity (Sparrow TM)")]:
            frame, _err = rv.validate_frame(read_fixture(name))
            self.assertIsNotNone(frame, name)
            self.assertEqual(rv.classify(frame), want, name)


class FailClosedTests(unittest.TestCase):
    """Empty or over-long captures must be rejected, never silently OK."""

    def test_empty_capture_fails_closed(self):
        for empty in (b"", rv.LOGICLINK_MAGIC):
            with self.subTest(buf=empty.hex()):
                report = rv.validate_stream(empty)
                self.assertEqual(report["frames_failed"], 1)
                self.assertEqual(report["frames_ok"], 0)

    def test_frame_with_trailing_bytes_is_rejected(self):
        good = read_fixture("lower-ping-reply.hex")
        frame, err = rv.validate_frame(good + b"XYZ")
        self.assertIsNone(frame)
        self.assertIn("trailing", err.lower())

    def test_wrapped_inner_with_trailing_bytes_is_rejected(self):
        good = read_fixture("lower-ping-reply.hex")
        buf = rv.LOGICLINK_MAGIC + (len(good) + 3).to_bytes(4, "little") \
            + good + b"XYZ"
        report = rv.validate_wrapped(buf)
        self.assertEqual(report["frames_failed"], 1)
        self.assertEqual(report["frames_ok"], 0)

    def test_validate_frame_requires_full_consumption(self):
        good = read_fixture("lower-ping-reply.hex")
        frame, err = rv.validate_frame(good)
        self.assertIsNotNone(frame)
        self.assertIsNone(err)


class LogicLinkWrapperTests(unittest.TestCase):
    """55 cc 49 57 <u32le len> <DUML> walk on concatenated buffers."""

    def test_split_two_concatenated_wrappers(self):
        a = read_fixture("lower-ping-reply.hex")
        b = read_fixture("lower-0945-reply.hex")
        buf = rv.LOGICLINK_MAGIC + len(a).to_bytes(4, "little") + a \
            + rv.LOGICLINK_MAGIC + len(b).to_bytes(4, "little") + b
        inners, issues = rv.split_logic_link(buf)
        self.assertEqual(issues, [])
        self.assertEqual([i for _o, i in inners], [a, b])

    def test_bad_magic_stops_the_walk(self):
        inners, issues = rv.split_logic_link(b"\x55\xab\xcd\xef" + b"\x00" * 8)
        self.assertEqual(inners, [])
        self.assertEqual(issues[0].kind, "bad-magic")

    def test_truncated_wrapper_is_reported(self):
        buf = rv.LOGICLINK_MAGIC + (24).to_bytes(4, "little") + b"\x00" * 4
        inners, issues = rv.split_logic_link(buf)
        self.assertEqual(inners, [])
        self.assertEqual(issues[0].kind, "truncated")


class MalformedFrameTests(unittest.TestCase):
    """Truncation and CRC corruption must be rejected, not silently parsed."""

    GOOD = read_fixture("lower-ping-reply.hex")

    def test_truncated_frame_is_rejected(self):
        from duml.frame import NeedMoreData
        with self.assertRaises(NeedMoreData):
            decode(self.GOOD[:-3])

    def test_corrupted_crc16_is_rejected(self):
        bad = bytearray(self.GOOD)
        bad[-1] ^= 0xFF
        with self.assertRaises(FrameError):
            decode(bytes(bad))

    def test_unreasonable_length_field_is_rejected(self):
        bad = bytearray(self.GOOD)
        bad[1] = 0x00  # total length below BODY_OVERHEAD
        bad[2] = 0x00
        with self.assertRaises(FrameError):
            decode(bytes(bad))


class ValidatorCLITests(unittest.TestCase):
    """End-to-end CLI pass over a LogicLink capture built from fixtures."""

    def test_cli_validates_wrapped_capture(self):
        a = read_fixture("lower-ping-reply.hex")
        b = read_fixture("lower-0945-reply.hex")
        buf = rv.LOGICLINK_MAGIC + len(a).to_bytes(4, "little") + a \
            + rv.LOGICLINK_MAGIC + len(b).to_bytes(4, "little") + b
        report = rv.validate_stream(buf)
        self.assertEqual(report["frames_ok"], 2)
        self.assertEqual(report["frames_failed"], 0)
        self.assertEqual(report["wrapper_issues"], [])
        self.assertEqual(report["frames"][0]["command"], "ping")
        self.assertEqual(report["frames"][1]["command"], "ofdm channel/nf")

    def test_cli_exit_code_zero_on_valid_capture(self):
        cap = Path(tempfile.mkdtemp()) / "cap.hex"
        cap.write_text(read_fixture("lower-ping-reply.hex").hex())
        # env without the AppImage's LD_LIBRARY_PATH: the CLI is plain stdlib
        clean_env = {k: v for k, v in os.environ.items()
                     if not k.startswith("LD_")
                     and k not in ("APPIMAGE", "APPDIR")}
        python3 = shutil.which("python3")
        if python3 is None:
            self.skipTest("system python3 not on PATH")
        proc = subprocess.run(
            [python3, str(TOOLS / "controllers" / "rcn3_usb_validate.py"),
             str(cap), "--json"],
            capture_output=True, text=True, timeout=30, env=clean_env)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        report = json.loads(proc.stdout)
        self.assertEqual(report["frames_ok"], 1)
        self.assertEqual(report["frames_failed"], 0)

    def test_cli_rejects_empty_capture(self):
        with tempfile.TemporaryDirectory() as tmp:
            cap = Path(tmp) / "empty.hex"
            cap.write_text("")
            clean_env = {k: v for k, v in os.environ.items()
                         if not k.startswith("LD_")
                         and k not in ("APPIMAGE", "APPDIR")}
            proc = subprocess.run(
                [python3_bin(), str(TOOLS / "controllers" /
                                    "rcn3_usb_validate.py"), str(cap),
                 "--json"],
                capture_output=True, text=True, timeout=30, env=clean_env)
        self.assertNotEqual(proc.returncode, 0)


def python3_bin() -> str:
    return shutil.which("python3") or sys.executable


if __name__ == "__main__":
    unittest.main()
