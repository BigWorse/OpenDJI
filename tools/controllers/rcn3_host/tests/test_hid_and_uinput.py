"""Virtual joystick watchdog and dry-run uinput backend tests."""

import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

CONTROLLERS = Path(__file__).resolve().parents[2]
if str(CONTROLLERS) not in sys.path:
    sys.path.insert(0, str(CONTROLLERS))

from rcn3_host.decoder import decode_message  # noqa: E402
from rcn3_host.duml_bridge import Frame, decode, encode  # noqa: E402
from rcn3_host.hid import (  # noqa: E402
    AXIS_NAMES,
    FLAG_NEUTRAL,
    FLAG_NO_INPUT,
    FLAG_TIMED_OUT,
    HID_REPORT_SIZE,
    HID_REPORT_STRUCT,
    VirtualJoystick,
    apply_message_to_joystick,
)
from rcn3_host.uinput_backend import LinuxUinputBackend  # noqa: E402


def mk_message(sender, receiver, seq, cmd_type, cset, cid, payload):
    wire = encode(Frame(sender, receiver, seq, cmd_type, cset, cid, payload))
    return decode_message(decode(wire)[0], wire)


class VirtualJoystickTests(unittest.TestCase):
    def test_timeout_zero_rejected(self):
        with self.assertRaises(ValueError):
            VirtualJoystick(timeout=0)

    def test_initial_report_is_neutral_no_input(self):
        js = VirtualJoystick(timeout=0.5)
        r = js.tick(1.0)
        self.assertTrue(r.neutral)
        self.assertTrue(r.timed_out)
        self.assertTrue(r.flags & FLAG_NO_INPUT)
        self.assertEqual(r.axes, (0,) * 6)
        self.assertEqual(r.buttons, 0)

    def test_update_scale_buttons_and_neutral_on_timeout(self):
        js = VirtualJoystick(timeout=0.5)
        r = js.update(
            {"left_x": 1.0, "left_y": -1.0, "right_x": 2.0, "right_y": -2.0},
            ["fn", "photo"],
            mode=2,
            timestamp=10.0,
        )
        self.assertFalse(r.neutral)
        self.assertFalse(r.timed_out)
        self.assertEqual(r.flags, 0)
        self.assertEqual(r.axes, (32767, -32767, 32767, -32767, 0, 0))
        self.assertEqual(r.buttons, 0b11)
        self.assertEqual(r.mode, 2)
        raw = r.to_bytes()
        self.assertEqual(len(raw), HID_REPORT_SIZE)
        self.assertEqual(raw, HID_REPORT_STRUCT.pack(
            32767, -32767, 32767, -32767, 0, 0, 0b11, 2, 0
        ))

        # Just before timeout stays active.
        r2 = js.tick(10.499)
        self.assertFalse(r2.neutral)
        self.assertEqual(r2.axes[0], 32767)
        # At and after timeout latches neutral with flags.
        for t in (10.5, 10.6, 999.0):
            timed = js.tick(t)
            self.assertTrue(timed.neutral)
            self.assertTrue(timed.timed_out)
            self.assertEqual(timed.flags, FLAG_NEUTRAL | FLAG_TIMED_OUT)
            self.assertEqual(timed.axes, (0,) * 6)
            self.assertEqual(timed.buttons, 0)
            self.assertEqual(timed.mode, 0)

        # Fresh input recovers immediately.
        recovered = js.update({"aux1": 0.5}, [], mode=1, timestamp=1000.0)
        self.assertFalse(recovered.neutral)
        self.assertEqual(recovered.axes[4], 16384)
        self.assertEqual(recovered.mode, 1)

    def test_button_mask_and_validation(self):
        js = VirtualJoystick()
        r = js.update(buttons=0xABCD, timestamp=0.0)
        self.assertEqual(r.buttons, 0xABCD)
        with self.assertRaises(KeyError):
            js.update({"nope": 1.0})
        with self.assertRaises(KeyError):
            js.update(buttons=["nope"])
        self.assertEqual(len(r.to_dict()["axes"]), len(AXIS_NAMES))


class MappingSafetyTests(unittest.TestCase):
    def setUp(self):
        self.live25 = mk_message(
            0x0E, 0x2A, 1, 0x80, 0x06, 0x01,
            bytes.fromhex("00000004000004000004000004000004000004000004000004"),
        )
        p38 = bytearray(38)
        vals = [1684, 364, 1024, 1684, 364]
        for off, val in zip((13, 16, 19, 22, 25), vals):
            p38[off:off + 2] = struct.pack("<H", val)
        self.pub38 = mk_message(0x06, 0x2A, 2, 0x80, 0x06, 0x01, bytes(p38))
        self.live45 = mk_message(0x06, 0x2A, 3, 0x80, 0x06, 0x27, bytes(45))

    def test_default_never_maps_anything(self):
        js = VirtualJoystick()
        self.assertFalse(apply_message_to_joystick(js, self.live25, timestamp=1.0))
        self.assertFalse(apply_message_to_joystick(js, self.live45, timestamp=2.0))
        self.assertFalse(apply_message_to_joystick(js, self.pub38, timestamp=3.0))
        self.assertFalse(js.has_input)
        self.assertTrue(js.tick(4.0).neutral)

    def test_live_formats_stay_unmapped_even_when_public_opt_in(self):
        js = VirtualJoystick()
        self.assertFalse(apply_message_to_joystick(
            js, self.live25, allow_unverified_public_mapping=True, timestamp=1.0))
        self.assertFalse(apply_message_to_joystick(
            js, self.live45, allow_unverified_public_mapping=True, timestamp=2.0))
        self.assertFalse(js.has_input)

    def test_public_38b_opt_in_maps_axes(self):
        js = VirtualJoystick()
        self.assertTrue(apply_message_to_joystick(
            js, self.pub38, allow_unverified_public_mapping=True, timestamp=1.0))
        r = js.tick(1.1)
        self.assertFalse(r.neutral)
        self.assertEqual(r.axes[0], 32767)   # 1684 -> +1.0
        self.assertEqual(r.axes[1], -32767)  # 364 -> -1.0
        self.assertEqual(r.axes[2], 0)       # 1024 -> 0
        self.assertEqual(r.axes[4], -32767)


class UinputDryRunTests(unittest.TestCase):
    def test_dry_run_never_opens_device(self):
        with mock.patch("os.open", side_effect=AssertionError("os.open called!")) as op:
            backend = LinuxUinputBackend()
            self.assertTrue(backend.dry_run)
            self.assertFalse(backend.open())
            self.assertFalse(backend.is_open)
            report = VirtualJoystick().tick(0.0)
            self.assertFalse(backend.emit(report))
            self.assertIs(backend.last_report, report)
            self.assertEqual(len(backend.history), 1)
            backend.close()
            op.assert_not_called()

    def test_injected_opener_not_called_in_dry_run(self):
        calls = []

        def opener(*args, **kwargs):
            calls.append((args, kwargs))
            return 999

        backend = LinuxUinputBackend(opener=opener, dry_run=True)
        self.assertFalse(backend.open())
        self.assertFalse(backend.emit(VirtualJoystick().tick(0.0)))
        backend.close()
        self.assertEqual(calls, [])

    def test_no_serial_or_usb_modules_imported(self):
        self.assertNotIn("serial", sys.modules)
        self.assertNotIn("usb", sys.modules)
        self.assertNotIn("pyusb", sys.modules)


if __name__ == "__main__":
    unittest.main()
