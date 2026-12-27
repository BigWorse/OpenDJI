"""Offline tests for the HID mapper, watchdog, simulator and C header."""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve()
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from hid_mapper import (  # noqa: E402
    AXIS_NAMES,
    BTN_FN,
    BTN_PAUSE,
    BTN_PHOTO_VIDEO,
    BTN_SHUTTER,
    CalibrationSet,
    AxisCalibration,
    FLAG_AXES_TIMEOUT,
    FLAG_AXES_UNMAPPED,
    FLAG_AXES_VALID,
    FLAG_BUTTONS_TIMEOUT,
    FLAG_BUTTONS_UNMAPPED,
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
            flags=FLAG_AXES_VALID | FLAG_BUTTONS_VALID,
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
        self.assertEqual(packed[16], FLAG_AXES_VALID | FLAG_BUTTONS_VALID)
        back = HidReport.unpack(packed)
        self.assertEqual(back, report)
        self.assertFalse(report.neutral)
        self.assertTrue(HidReport().neutral)

    def test_report_rejects_bad_values(self):
        with self.assertRaises(ValueError):
            HidReport(axes=(0,) * 5)
        with self.assertRaises(ValueError):
            HidReport(axes=(40000,) + (0,) * 5)
        with self.assertRaises(ValueError):
            HidReport.unpack(b"\x01" * 16)
        with self.assertRaises(ValueError):
            HidReport.unpack(bytes([0x02]) + bytes(16))


class MapperTests(unittest.TestCase):
    def _channel_event(self, axes):
        # Minimal stand-in with the same public shape as ChannelFrame.
        return ChannelFrame(
            frame=None,  # type: ignore[arg-type]
            fmt="synth",
            payload=b"",
            status=0,
            axes=axes,
            field_flags={},
        )

    def test_public_frames_map_axes_buttons_mode(self):
        sim = MobileBridgeSimulator(HidMapper())
        r = sim.feed(wire("public_06_01_38_moved"), now=1.0)
        self.assertTrue(r.flags & FLAG_AXES_VALID)
        self.assertFalse(r.flags & FLAG_AXES_TIMEOUT)
        self.assertEqual(r.axes[0], NORMALIZED_MAX)
        self.assertEqual(r.axes[1], NORMALIZED_MIN)
        self.assertEqual(r.axes[2], 0)
        self.assertEqual(r.axes[3], -25419)
        self.assertEqual(r.axes[4], 25419)
        self.assertEqual(r.axes[5], 0)

        r = sim.feed(wire("public_06_27_58_mode_n"), now=1.0)
        self.assertTrue(r.flags & FLAG_BUTTONS_VALID)
        self.assertEqual(r.buttons, BTN_FN | BTN_PHOTO_VIDEO)
        self.assertEqual(r.mode, MODE_N)
        self.assertTrue(r.flags & FLAG_AXES_VALID)  # axes still fresh

        r = sim.feed(wire("public_06_27_58_mode_c"), now=1.0)
        self.assertEqual(r.buttons, BTN_SHUTTER | BTN_PAUSE)
        self.assertEqual(r.mode, MODE_C)

        r = sim.feed(wire("public_06_27_58_mode_c"), now=0.98)
        self.assertEqual(r.mode, MODE_C)

    def test_live_unmapped_frames_stay_neutral_and_clear_state(self):
        mapper = HidMapper()
        mapper.apply_channels(self._channel_event((1684, 1684, 1684, 1684, 1684)), now=0.0)
        moving = mapper.build_report(0.0)
        self.assertNotEqual(moving.axes, (0,) * 6)

        sim = MobileBridgeSimulator(mapper)
        r = sim.feed(wire("live_06_01_25"), now=0.05)
        self.assertEqual(r.axes, (0,) * 6)
        self.assertTrue(r.flags & FLAG_AXES_TIMEOUT)
        self.assertTrue(r.flags & FLAG_AXES_UNMAPPED)
        self.assertFalse(r.flags & FLAG_AXES_VALID)

        r = sim.feed(wire("live_06_27_45_a"), now=0.05)
        self.assertEqual(r.buttons, 0)
        self.assertEqual(r.mode, MODE_UNKNOWN)
        self.assertTrue(r.flags & FLAG_BUTTONS_TIMEOUT)
        self.assertTrue(r.flags & FLAG_BUTTONS_UNMAPPED)
        self.assertFalse(r.flags & FLAG_BUTTONS_VALID)

    def test_watchdog_neutral_and_recovery(self):
        mapper = HidMapper(watchdog_s=0.25)
        sim = MobileBridgeSimulator(mapper)
        r = sim.feed(wire("public_06_01_38_moved"), now=1.0)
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

    def test_independent_axes_and_buttons_watchdogs(self):
        mapper = HidMapper(watchdog_s=0.25)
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

    def test_force_neutral(self):
        mapper = HidMapper()
        mapper.apply_channels(self._channel_event((1684, 1684, 1684, 1684, 1684)), now=0.0)
        self.assertNotEqual(mapper.build_report(0.0).axes, (0,) * 6)
        mapper.force_neutral()
        r = mapper.build_report(0.0)
        self.assertEqual(r.axes, (0,) * 6)
        self.assertTrue(r.flags & FLAG_AXES_TIMEOUT)

    def test_simulator_chunked_stream_and_status(self):
        sim = MobileBridgeSimulator()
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


class CHeaderTests(unittest.TestCase):
    def test_c_header_constants_match_python(self):
        text = (ROOT / "rcn3_hid_protocol.h").read_text(encoding="utf-8")
        self.assertIn("#define RCN3_HID_REPORT_SIZE      17u", text)
        self.assertIn("#define RCN3_HID_REPORT_ID        0x01u", text)
        self.assertIn("#define RCN3_HID_AXIS_COUNT       6u", text)
        self.assertIn("#define RCN3_HID_WATCHDOG_MS      250u", text)
        self.assertEqual(int(WATCHDOG_DEFAULT_S * 1000), 250)

    def test_c_header_smoke_compile_and_run(self):
        cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
        if cc is None:
            self.skipTest("no C compiler available")
        src = HERE.parent / "hid_header_smoke.c"
        with tempfile.TemporaryDirectory() as td:
            exe = pathlib.Path(td) / "smoke"
            cp = subprocess.run(
                [cc, "-std=c11", "-Wall", "-Wextra", "-Werror", str(src), "-o", str(exe)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(cp.returncode, 0, cp.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("C header smoke: OK", run.stdout)


if __name__ == "__main__":
    unittest.main()
