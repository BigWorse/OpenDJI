"""Offline tests for the HID mapper, watchdog, simulator and C header."""
from __future__ import annotations

import json
import pathlib
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve()
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from hid_mapper import (  # noqa: E402
    AXIS_COUNT,
    AXIS_NAMES,
    AxisCalibration,
    BTN_FN,
    BTN_PAUSE,
    BTN_PHOTO_VIDEO,
    BTN_SHUTTER,
    CalibrationSet,
    FLAG_AXES_TIMEOUT,
    FLAG_AXES_UNMAPPED,
    FLAG_AXES_UNVERIFIED,
    FLAG_AXES_VALID,
    FLAG_BUTTONS_TIMEOUT,
    FLAG_BUTTONS_UNMAPPED,
    FLAG_BUTTONS_UNVERIFIED,
    FLAG_BUTTONS_VALID,
    HidMapper,
    HidReport,
    MODE_C,
    MODE_N,
    MODE_S,
    MODE_UNKNOWN,
    MobileBridgeSimulator,
    NORMALIZED_MAX,
    NORMALIZED_MIN,
    PUBLIC_AXIS_CENTER,
    PUBLIC_AXIS_MAX,
    PUBLIC_AXIS_MIN,
    REPORT_ID,
    REPORT_SIZE,
    WATCHDOG_DEFAULT_S,
)
from rcn3_duml import ButtonsFrame, ChannelFrame  # noqa: E402

FIXTURES = json.loads((ROOT / "fixtures" / "frames.json").read_text(encoding="utf-8"))["frames"]


def wire(name: str) -> bytes:
    return bytes.fromhex(FIXTURES[name]["wire_hex"])


class CalibrationTests(unittest.TestCase):
    def test_default_public_calibration_endpoints_and_center(self):
        cal = CalibrationSet.public_rcn3()
        self.assertEqual(len(cal.axes), 6)
        for axis in cal.axes:
            self.assertEqual(axis.normalize(1024), 0)
            self.assertEqual(axis.normalize(1684), NORMALIZED_MAX)
            self.assertEqual(axis.normalize(364), NORMALIZED_MIN)
            self.assertEqual(axis.normalize(0), NORMALIZED_MIN)
            self.assertEqual(axis.normalize(65535), NORMALIZED_MAX)

    def test_invert_and_deadzone_and_with_center(self):
        cal = AxisCalibration(0, 100, 200, invert=True, deadzone=0.1)
        self.assertEqual(cal.normalize(100), 0)
        self.assertEqual(cal.normalize(200), -NORMALIZED_MAX)
        self.assertEqual(cal.normalize(0), NORMALIZED_MAX)
        # Small movement stays inside the deadzone and snaps to neutral.
        self.assertEqual(cal.normalize(101), 0)
        self.assertEqual(cal.normalize(102), 0)
        self.assertNotEqual(cal.normalize(110), 0)
        recentered = cal.with_center(120)
        self.assertEqual(recentered.center, 120)
        self.assertEqual(recentered.normalize(120), 0)
        self.assertEqual(recentered.minimum, 0)
        self.assertEqual(recentered.maximum, 200)

    def test_invalid_calibration_rejected(self):
        with self.assertRaises(ValueError):
            AxisCalibration(100, 100, 200)
        with self.assertRaises(ValueError):
            AxisCalibration(0, 300, 200)
        with self.assertRaises(ValueError):
            AxisCalibration(-1, 100, 200)
        with self.assertRaises(ValueError):
            AxisCalibration(0, 100, 200, deadzone=1.0)
        with self.assertRaises(ValueError):
            AxisCalibration(0, 100, 200, deadzone=float("nan"))

    def test_from_triples_pads_aux2_and_normalizes_five_axes(self):
        cal = CalibrationSet.from_triples([(364, 1024, 1684)] * 5)
        self.assertEqual(cal.axes[5].center, 1024)
        out = cal.normalize_all((1684, 364, 1024, 1024, 1024))
        self.assertEqual(out, (NORMALIZED_MAX, NORMALIZED_MIN, 0, 0, 0, 0))
        with self.assertRaises(ValueError):
            cal.normalize_all((1, 2, 3))
        with self.assertRaises(KeyError):
            cal.replace("nope", cal.axes[0])

    def test_invert_y_option(self):
        cal = CalibrationSet.public_rcn3(invert_y=True)
        mapping = dict(zip(AXIS_NAMES, cal.axes))
        self.assertFalse(mapping["lx"].invert)
        self.assertTrue(mapping["ly"].invert)
        self.assertTrue(mapping["ry"].invert)
        self.assertFalse(mapping["rx"].invert)
        self.assertEqual(mapping["ly"].normalize(1684), NORMALIZED_MIN)


class ReportTests(unittest.TestCase):
    def test_report_layout_and_roundtrip(self):
        report = HidReport(
            axes=(NORMALIZED_MAX, NORMALIZED_MIN, 0, 123, -123, 1),
            buttons=BTN_FN | BTN_PAUSE,
            mode=MODE_N,
            flags=FLAG_AXES_VALID | FLAG_BUTTONS_VALID
            | FLAG_AXES_UNVERIFIED | FLAG_BUTTONS_UNVERIFIED,
        )
        packed = report.pack()
        self.assertEqual(len(packed), REPORT_SIZE)
        self.assertEqual(REPORT_SIZE, 17)
        self.assertEqual(packed[0], REPORT_ID)
        # axes[0] int16 LE at offsets 1..2
        self.assertEqual(packed[1], 0xFF)
        self.assertEqual(packed[2], 0x7F)
        # axes[1] -32767 int16 LE at offsets 3..4
        self.assertEqual(packed[3], 0x01)
        self.assertEqual(packed[4], 0x80)
        # buttons uint16 LE at offsets 13..14
        self.assertEqual(packed[13], (BTN_FN | BTN_PAUSE) & 0xFF)
        self.assertEqual(packed[14], 0)
        self.assertEqual(packed[15], MODE_N)
        self.assertEqual(
            packed[16],
            FLAG_AXES_VALID | FLAG_BUTTONS_VALID
            | FLAG_AXES_UNVERIFIED | FLAG_BUTTONS_UNVERIFIED,
        )
        back = HidReport.unpack(packed)
        self.assertEqual(back, report)
        self.assertFalse(report.neutral)

    def test_neutral_requires_zero_axes_zero_buttons_unknown_mode(self):
        self.assertTrue(HidReport().neutral)
        self.assertTrue(HidReport(axes=(0,) * AXIS_COUNT, buttons=0, mode=MODE_UNKNOWN).neutral)
        self.assertFalse(HidReport(axes=(0,) * AXIS_COUNT, buttons=BTN_FN).neutral)
        self.assertFalse(HidReport(axes=(0,) * AXIS_COUNT, buttons=0, mode=MODE_N).neutral)
        self.assertFalse(HidReport(axes=(1,) + (0,) * 5, buttons=0).neutral)

    def test_report_rejects_bad_values(self):
        with self.assertRaises(ValueError):
            HidReport(axes=(0,) * 5)
        with self.assertRaises(ValueError):
            HidReport(axes=(40000,) + (0,) * 5)
        with self.assertRaises(ValueError):
            HidReport(mode=4)
        with self.assertRaises(ValueError):
            HidReport.unpack(b"\x01" * 16)
        with self.assertRaises(ValueError):
            HidReport.unpack(bytes([0x02]) + bytes(16))
        with self.assertRaises(ValueError):
            HidReport.unpack(bytes([0x01]) + bytes(14) + bytes([0x04]) + bytes(1))
        bad_axis = struct.pack("<B6hHBB", 0x01, -32768, 0, 0, 0, 0, 0, 0, 0, 0)
        with self.assertRaises(ValueError):
            HidReport.unpack(bad_axis)


class MapperTests(unittest.TestCase):
    def _channel_event(self, axes, field_flags=None):
        # Minimal stand-in with the same public shape as ChannelFrame.
        return ChannelFrame(
            frame=None,  # type: ignore[arg-type]
            fmt="synth",
            payload=b"",
            status=0,
            axes=axes,
            field_flags=field_flags or {},
        )

    def test_public_frames_map_axes_buttons_mode_with_unverified_flags(self):
        sim = MobileBridgeSimulator(HidMapper(allow_public_claim=True))
        r = sim.feed(wire("public_06_01_38_moved"), now=1.0)
        self.assertTrue(r.flags & FLAG_AXES_VALID)
        self.assertTrue(r.flags & FLAG_AXES_UNVERIFIED)
        self.assertFalse(r.flags & FLAG_AXES_TIMEOUT)
        self.assertEqual(r.axes[0], NORMALIZED_MAX)
        self.assertEqual(r.axes[1], NORMALIZED_MIN)
        self.assertEqual(r.axes[2], 0)
        self.assertEqual(r.axes[3], -25419)
        self.assertEqual(r.axes[4], 25419)
        self.assertEqual(r.axes[5], 0)

        r = sim.feed(wire("public_06_27_58_mode_n"), now=1.0)
        self.assertTrue(r.flags & FLAG_BUTTONS_VALID)
        self.assertTrue(r.flags & FLAG_BUTTONS_UNVERIFIED)
        self.assertEqual(r.buttons, BTN_FN | BTN_PHOTO_VIDEO)
        self.assertEqual(r.mode, MODE_N)
        self.assertTrue(r.flags & FLAG_AXES_VALID)
        self.assertTrue(r.flags & FLAG_AXES_UNVERIFIED)

        r = sim.feed(wire("public_06_27_58_mode_c"), now=1.0)
        self.assertEqual(r.buttons, BTN_SHUTTER | BTN_PAUSE)
        self.assertEqual(r.mode, MODE_C)
        self.assertTrue(r.flags & FLAG_BUTTONS_UNVERIFIED)

    def test_default_rejects_public_claim_fail_safe(self):
        sim = MobileBridgeSimulator(HidMapper())  # allow_public_claim=False
        r = sim.feed(wire("public_06_01_38_moved"), now=1.0)
        self.assertEqual(r.axes, (0,) * 6)
        self.assertFalse(r.flags & FLAG_AXES_VALID)
        self.assertTrue(r.flags & FLAG_AXES_TIMEOUT)
        self.assertTrue(r.flags & FLAG_AXES_UNVERIFIED)
        self.assertFalse(r.flags & FLAG_AXES_UNMAPPED)

        r = sim.feed(wire("public_06_27_58_mode_n"), now=1.0)
        self.assertEqual(r.buttons, 0)
        self.assertEqual(r.mode, MODE_UNKNOWN)
        self.assertFalse(r.flags & FLAG_BUTTONS_VALID)
        self.assertTrue(r.flags & FLAG_BUTTONS_TIMEOUT)
        self.assertTrue(r.flags & FLAG_BUTTONS_UNVERIFIED)
        self.assertFalse(r.flags & FLAG_BUTTONS_UNMAPPED)

    def test_live_unmapped_frames_stay_neutral_and_clear_state(self):
        mapper = HidMapper()
        mapper.apply_channels(self._channel_event((1684, 1684, 1684, 1684, 1684)), now=0.0)
        moving = mapper.build_report(0.0)
        self.assertNotEqual(moving.axes, (0,) * 6)
        self.assertFalse(moving.flags & FLAG_AXES_UNVERIFIED)

        sim = MobileBridgeSimulator(mapper)
        r = sim.feed(wire("live_06_01_25"), now=0.05)
        self.assertEqual(r.axes, (0,) * 6)
        self.assertTrue(r.flags & FLAG_AXES_TIMEOUT)
        self.assertTrue(r.flags & FLAG_AXES_UNMAPPED)
        self.assertFalse(r.flags & FLAG_AXES_VALID)
        self.assertFalse(r.flags & FLAG_AXES_UNVERIFIED)

        r = sim.feed(wire("live_06_27_45_a"), now=0.05)
        self.assertEqual(r.buttons, 0)
        self.assertEqual(r.mode, MODE_UNKNOWN)
        self.assertTrue(r.flags & FLAG_BUTTONS_TIMEOUT)
        self.assertTrue(r.flags & FLAG_BUTTONS_UNMAPPED)
        self.assertFalse(r.flags & FLAG_BUTTONS_VALID)

    def test_watchdog_neutral_and_recovery(self):
        mapper = HidMapper(watchdog_s=0.25, allow_public_claim=True)
        sim = MobileBridgeSimulator(mapper)
        sim.feed(wire("public_06_01_38_moved"), now=1.0)
        r = sim.feed(wire("public_06_27_58_mode_n"), now=1.0)
        self.assertTrue(r.flags & FLAG_AXES_VALID)
        self.assertTrue(r.flags & FLAG_BUTTONS_VALID)
        moving_axes = r.axes

        fresh = sim.tick(1.25)  # exactly at timeout boundary: still fresh
        self.assertEqual(fresh.axes, moving_axes)
        self.assertTrue(fresh.flags & FLAG_AXES_VALID)

        stale = sim.tick(1.2501)
        self.assertEqual(stale.axes, (0,) * 6)
        self.assertEqual(stale.buttons, 0)
        self.assertEqual(stale.mode, MODE_UNKNOWN)
        self.assertTrue(stale.flags & FLAG_AXES_TIMEOUT)
        self.assertTrue(stale.flags & FLAG_BUTTONS_TIMEOUT)
        self.assertFalse(stale.flags & FLAG_AXES_VALID)
        self.assertFalse(stale.flags & FLAG_BUTTONS_VALID)

        recovered = sim.feed(wire("public_06_01_38_center"), now=2.0)
        self.assertTrue(recovered.flags & FLAG_AXES_VALID)
        self.assertEqual(recovered.axes, (0,) * 6)  # centered, but valid
        self.assertEqual(recovered.buttons, 0)  # buttons still stale

    def test_independent_axes_and_buttons_watchdogs(self):
        mapper = HidMapper(watchdog_s=0.25, allow_public_claim=True)
        sim = MobileBridgeSimulator(mapper)
        sim.feed(wire("public_06_01_38_moved"), now=1.0)
        sim.feed(wire("public_06_27_58_mode_n"), now=1.0)
        sim.feed(wire("public_06_27_58_mode_n"), now=1.20)
        r = sim.tick(1.30)  # axes stale (0.30), buttons fresh (0.10)
        self.assertTrue(r.flags & FLAG_AXES_TIMEOUT)
        self.assertTrue(r.flags & FLAG_BUTTONS_VALID)
        self.assertEqual(r.axes, (0,) * 6)
        self.assertEqual(r.buttons, BTN_FN | BTN_PHOTO_VIDEO)
        r2 = sim.tick(1.46)  # both stale now
        self.assertTrue(r2.flags & FLAG_BUTTONS_TIMEOUT)
        self.assertEqual(r2.buttons, 0)

    def test_never_valid_is_neutral_timeout(self):
        mapper = HidMapper()
        r = mapper.build_report(0.0)
        self.assertEqual(r.axes, (0,) * 6)
        self.assertEqual(r.buttons, 0)
        self.assertTrue(r.flags & FLAG_AXES_TIMEOUT)
        self.assertTrue(r.flags & FLAG_BUTTONS_TIMEOUT)

    def test_watchdog_config_requires_finite_positive(self):
        for bad in (0, -1, 0.0, float("inf"), float("-inf"), float("nan"), "abc", None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    HidMapper(watchdog_s=bad)  # type: ignore[arg-type]
        mapper = HidMapper(watchdog_s=0.1)
        self.assertAlmostEqual(mapper.watchdog_s, 0.1)

    def test_backwards_clock_fails_safe_and_requires_new_sample(self):
        sim = MobileBridgeSimulator(HidMapper(allow_public_claim=True))
        sim.feed(wire("public_06_01_38_moved"), now=10.0)
        sim.feed(wire("public_06_27_58_mode_n"), now=10.0)
        self.assertTrue(sim.tick(10.1).flags & FLAG_AXES_VALID)

        backwards = sim.tick(9.9)
        self.assertEqual(backwards.axes, (0,) * 6)
        self.assertEqual(backwards.buttons, 0)
        self.assertEqual(backwards.mode, MODE_UNKNOWN)
        self.assertFalse(backwards.flags & FLAG_AXES_VALID)
        self.assertFalse(backwards.flags & FLAG_BUTTONS_VALID)
        self.assertTrue(backwards.flags & FLAG_AXES_TIMEOUT)
        self.assertTrue(backwards.flags & FLAG_BUTTONS_TIMEOUT)

        # Old timestamps were invalidated: returning forward alone must not
        # resurrect stale stick/button values.
        still_stale = sim.tick(10.1)
        self.assertEqual(still_stale.axes, (0,) * 6)
        self.assertFalse(still_stale.flags & FLAG_AXES_VALID)

        fresh = sim.feed(wire("public_06_01_38_moved"), now=10.2)
        self.assertTrue(fresh.flags & FLAG_AXES_VALID)
        self.assertNotEqual(fresh.axes, (0,) * 6)

    def test_nonfinite_time_fails_safe(self):
        sim = MobileBridgeSimulator(HidMapper(allow_public_claim=True))
        sim.feed(wire("public_06_01_38_moved"), now=1.0)
        sim.feed(wire("public_06_27_58_mode_n"), now=1.0)
        for bad_now in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(now=bad_now):
                r = sim.tick(bad_now)
                self.assertEqual(r.axes, (0,) * 6)
                self.assertEqual(r.buttons, 0)
                self.assertTrue(r.flags & FLAG_AXES_TIMEOUT)
                self.assertTrue(r.flags & FLAG_BUTTONS_TIMEOUT)
                self.assertFalse(r.flags & FLAG_AXES_VALID)
                self.assertFalse(r.flags & FLAG_BUTTONS_VALID)
        # Non-finite time cleared freshness; new valid sample can recover.
        self.assertFalse(sim.tick(1.01).flags & FLAG_AXES_VALID)
        rec = sim.feed(wire("public_06_01_38_moved"), now=1.02)
        self.assertTrue(rec.flags & FLAG_AXES_VALID)

    def test_apply_with_nonfinite_or_backwards_time_rejected(self):
        mapper = HidMapper(allow_public_claim=True)
        event = self._channel_event((1684, 1684, 1684, 1684, 1684),
                                    {"axes": "PUBLIC_CLAIM"})
        mapper.apply_channels(event, 1.0)
        self.assertTrue(mapper.build_report(1.0).flags & FLAG_AXES_VALID)
        mapper.apply_channels(event, float("nan"))
        self.assertTrue(mapper.build_report(1.0).flags & FLAG_AXES_TIMEOUT)
        mapper.apply_channels(event, 2.0)
        mapper.apply_channels(event, 1.9)  # backwards
        r = mapper.build_report(2.0)
        self.assertTrue(r.flags & FLAG_AXES_TIMEOUT)
        self.assertFalse(r.flags & FLAG_AXES_VALID)

    def test_status_does_not_refresh_watchdog(self):
        sim = MobileBridgeSimulator(HidMapper(allow_public_claim=True))
        sim.feed(wire("public_06_01_38_moved"), now=0.0)
        sim.feed(wire("public_06_27_58_mode_n"), now=0.0)
        sim.feed(wire("live_06_1e_6_push"), now=0.2)
        self.assertIsNotNone(sim.mapper.last_status)
        self.assertEqual(sim.counts["status"], 1)
        r = sim.tick(0.26)
        self.assertEqual(r.axes, (0,) * 6)
        self.assertEqual(r.buttons, 0)
        self.assertTrue(r.flags & FLAG_AXES_TIMEOUT)
        self.assertTrue(r.flags & FLAG_BUTTONS_TIMEOUT)

    def test_force_neutral_clears_status_and_all_flags(self):
        sim = MobileBridgeSimulator(HidMapper(allow_public_claim=True))
        sim.feed(wire("public_06_01_38_moved"), now=0.0)
        sim.feed(wire("public_06_27_58_mode_n"), now=0.0)
        sim.feed(wire("live_06_1e_6_push"), now=0.0)
        self.assertIsNotNone(sim.mapper.last_status)
        sim.force_neutral()
        r = sim.tick(0.0)
        self.assertEqual(r.axes, (0,) * 6)
        self.assertEqual(r.buttons, 0)
        self.assertTrue(r.flags & FLAG_AXES_TIMEOUT)
        self.assertTrue(r.flags & FLAG_BUTTONS_TIMEOUT)
        self.assertFalse(r.flags & (FLAG_AXES_UNVERIFIED | FLAG_BUTTONS_UNVERIFIED))
        self.assertIsNone(sim.mapper.last_status)

    def test_simulator_chunked_stream_and_status(self):
        sim = MobileBridgeSimulator(HidMapper(allow_public_claim=True))
        data = wire("public_06_01_38_moved")
        r = sim.feed(data[:7], now=3.0)
        self.assertEqual(r.axes, (0,) * 6)  # incomplete frame buffered
        r = sim.feed(data[7:], now=3.0)
        self.assertNotEqual(r.axes, (0,) * 6)
        self.assertTrue(r.flags & FLAG_AXES_VALID)

        sim.feed(wire("live_06_1e_6_push"), now=3.0)
        self.assertEqual(sim.mapper.last_status.fmt, "live_6")
        self.assertEqual(sim.counts["status"], 1)
        self.assertEqual(sim.counts["channels"], 1)

        sim.force_neutral()
        self.assertTrue(sim.tick(3.01).flags & FLAG_AXES_TIMEOUT)

    def test_unknown_mode_keeps_buttons_mapped_with_unverified_flag(self):
        mapper = HidMapper(allow_public_claim=True)
        event = ButtonsFrame(
            frame=None,  # type: ignore[arg-type]
            fmt="public_58",
            payload=b"",
            mode="UNKNOWN",
            mode_raw=0x30,
            buttons_raw=0x04,
            buttons={"fn": False, "photo_video": True, "shutter": False, "pause": False},
            field_flags={"buttons": "PUBLIC_CLAIM", "mode": "PUBLIC_CLAIM"},
        )
        mapper.apply_buttons(event, 1.0)
        r = mapper.build_report(1.0)
        self.assertTrue(r.flags & FLAG_BUTTONS_VALID)
        self.assertTrue(r.flags & FLAG_BUTTONS_UNVERIFIED)
        self.assertEqual(r.buttons, BTN_PHOTO_VIDEO)
        self.assertEqual(r.mode, MODE_UNKNOWN)


class CHeaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.tmp = pathlib.Path(cls._tmp.name)
        cls.cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
        cls.smoke = None
        cls.probe = None
        if cls.cc:
            for name, src, out in (
                ("smoke", HERE.parent / "hid_header_smoke.c", cls.tmp / "smoke"),
                ("probe", HERE.parent / "hid_header_probe.c", cls.tmp / "probe"),
            ):
                cp = subprocess.run(
                    [cls.cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic",
                     str(src), "-o", str(out)],
                    capture_output=True,
                    text=True,
                )
                if cp.returncode != 0:
                    raise AssertionError(f"C compile failed ({name}): {cp.stderr}")
                setattr(cls, name, out)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _run(self, exe, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([str(exe), *args], capture_output=True, text=True)

    def _probe(self, *args: str) -> str:
        if self.probe is None:
            self.skipTest("no C compiler available")
        cp = self._run(self.probe, *args)
        self.assertEqual(cp.returncode, 0, cp.stderr)
        return cp.stdout.strip()

    def test_c_compiled_constants_match_python(self):
        if self.probe is None:
            self.skipTest("no C compiler available")
        out = self._probe("constants")
        c_values = {}
        for line in out.splitlines():
            key, value = line.split("=", 1)
            c_values[key] = int(value, 0)
        expected = {
            "REPORT_ID": REPORT_ID,
            "REPORT_SIZE": REPORT_SIZE,
            "AXIS_COUNT": AXIS_COUNT,
            "WATCHDOG_MS": int(WATCHDOG_DEFAULT_S * 1000),
            "AXIS_MIN": NORMALIZED_MIN,
            "AXIS_MAX": NORMALIZED_MAX,
            "MODE_S": MODE_S,
            "MODE_N": MODE_N,
            "MODE_C": MODE_C,
            "MODE_UNKNOWN": MODE_UNKNOWN,
            "FLAG_AXES_VALID": FLAG_AXES_VALID,
            "FLAG_AXES_TIMEOUT": FLAG_AXES_TIMEOUT,
            "FLAG_BUTTONS_VALID": FLAG_BUTTONS_VALID,
            "FLAG_BUTTONS_TIMEOUT": FLAG_BUTTONS_TIMEOUT,
            "FLAG_AXES_UNMAPPED": FLAG_AXES_UNMAPPED,
            "FLAG_BUTTONS_UNMAPPED": FLAG_BUTTONS_UNMAPPED,
            "FLAG_AXES_UNVERIFIED": FLAG_AXES_UNVERIFIED,
            "FLAG_BUTTONS_UNVERIFIED": FLAG_BUTTONS_UNVERIFIED,
            "BTN_FN": BTN_FN,
            "BTN_PHOTO_VIDEO": BTN_PHOTO_VIDEO,
            "BTN_SHUTTER": BTN_SHUTTER,
            "BTN_PAUSE": BTN_PAUSE,
            "CAL_MIN": PUBLIC_AXIS_MIN,
            "CAL_CENTER": PUBLIC_AXIS_CENTER,
            "CAL_MAX": PUBLIC_AXIS_MAX,
        }
        for idx, name in enumerate(AXIS_NAMES):
            expected[f"AXIS_{name.upper()}"] = idx
        self.assertEqual(set(c_values), set(expected))
        for key, value in expected.items():
            self.assertEqual(c_values[key], value, key)

    def test_c_python_report_pack_unpack_parity_and_rejections(self):
        reports = [
            HidReport(),
            HidReport(
                axes=(NORMALIZED_MAX, NORMALIZED_MIN, 0, 123, -123, 1),
                buttons=BTN_FN | BTN_PAUSE,
                mode=MODE_N,
                flags=FLAG_AXES_VALID | FLAG_BUTTONS_VALID
                | FLAG_AXES_UNVERIFIED | FLAG_BUTTONS_UNVERIFIED,
            ),
            HidReport(
                axes=(NORMALIZED_MIN,) * 6,
                buttons=0xFFFF,
                mode=MODE_C,
                flags=0xFF,
            ),
            HidReport(
                axes=(0,) * 6,
                buttons=0,
                mode=MODE_S,
                flags=FLAG_AXES_UNMAPPED | FLAG_BUTTONS_UNMAPPED,
            ),
        ]
        for report in reports:
            with self.subTest(report=report):
                expected_hex = report.pack().hex()
                packed = self._probe(
                    "pack",
                    *(str(v) for v in report.axes),
                    str(report.buttons),
                    str(report.mode),
                    str(report.flags),
                )
                self.assertEqual(packed, expected_hex)
                unpacked = self._probe("unpack", expected_hex)
                self.assertEqual(unpacked, expected_hex)

        if self.probe is None:
            self.skipTest("no C compiler available")
        good = HidReport().pack()
        bad_id = bytes([0x02]) + good[1:]
        bad_len = good[:-1]
        bad_axis = struct.pack("<B6hHBB", 0x01, -32768, 0, 0, 0, 0, 0, 0, 0, 0)
        bad_mode = bytes(good[:15]) + bytes([0x04]) + bytes(good[16:])
        for label, data in (
            ("bad_id", bad_id),
            ("bad_len", bad_len),
            ("bad_axis_-32768", bad_axis),
            ("bad_mode", bad_mode),
        ):
            with self.subTest(label=label):
                cp = self._run(self.probe, "unpack", data.hex())
                self.assertNotEqual(cp.returncode, 0, label)

    def test_c_python_axis_normalization_parity(self):
        if self.probe is None:
            self.skipTest("no C compiler available")
        cases = [
            ((364, 1024, 1684, False, 0.0), (0, 364, 500, 1023, 1024, 1025, 1684, 2000)),
            ((0, 100, 200, False, 0.1), (-5, 0, 100, 101, 102, 110, 200, 999)),
            ((0, 100, 200, True, 0.0), (0, 50, 100, 150, 200)),
            ((0, 1, 65535, False, 0.0), (0, 1, 2, 32768, 65534, 65535)),
        ]
        rng = random.Random(20261227)
        for _ in range(30):
            mn = rng.randint(0, 1000)
            ctr = rng.randint(mn + 1, mn + 1000)
            mx = rng.randint(ctr + 1, 65535)
            inv = bool(rng.getrandbits(1))
            dz = rng.choice((0.0, 0.05, 0.2))
            raw = rng.randint(-100, 70000)
            cases.append(((mn, ctr, mx, inv, dz), (raw,)))
        for (mn, ctr, mx, inv, dz), points in cases:
            cal = AxisCalibration(mn, ctr, mx, invert=inv, deadzone=dz)
            for raw in points:
                with self.subTest(mn=mn, ctr=ctr, mx=mx, inv=inv, dz=dz, raw=raw):
                    got = int(self._probe(
                        "axis", str(raw), str(mn), str(ctr), str(mx),
                        "1" if inv else "0", repr(dz),
                    ))
                    self.assertEqual(got, cal.normalize(raw))
        # Invalid C parameters fail safe to 0 (Python rejects via validation).
        self.assertEqual(
            int(self._probe("axis", "110", "0", "100", "200", "0", "1.0")), 0
        )
        self.assertEqual(
            int(self._probe("axis", "110", "0", "100", "200", "0", "nan")), 0
        )

    def test_c_header_smoke_compile_and_run(self):
        if self.smoke is None:
            self.skipTest("no C compiler available")
        cp = self._run(self.smoke)
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertIn("C header smoke: OK", cp.stdout)


if __name__ == "__main__":
    unittest.main()
