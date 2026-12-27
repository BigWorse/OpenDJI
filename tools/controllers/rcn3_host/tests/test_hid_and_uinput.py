"""Virtual joystick watchdog and dry-run uinput backend tests."""

import ast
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
from rcn3_host.uinput_backend import (  # noqa: E402
    ABS_SETUP_STRUCT,
    INPUT_EVENT_STRUCT,
    UI_ABS_SETUP,
    UI_DEV_CREATE,
    UI_DEV_DESTROY,
    UI_DEV_SETUP,
    UI_DEV_SETUP_STRUCT,
    LinuxUinputBackend,
)


def mk_message(sender, receiver, seq, cmd_type, cset, cid, payload):
    wire = encode(Frame(sender, receiver, seq, cmd_type, cset, cid, payload))
    return decode_message(decode(wire)[0], wire)


def make_public_38(values=(1024, 1684, 364, 1024, 1200)):
    payload = bytearray(38)
    for off, val in zip((13, 16, 19, 22, 25), values):
        payload[off:off + 2] = struct.pack("<H", val)
    return mk_message(0x06, 0x2A, 2, 0x80, 0x06, 0x01, bytes(payload))


def make_public_58(mode=0x10, buttons=0x04):
    payload = bytearray(58)
    payload[28] = mode
    payload[29] = buttons
    return mk_message(0x06, 0x2A, 3, 0x80, 0x06, 0x27, bytes(payload))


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

    def test_public_38b_all_zero_and_out_of_range_rejected(self):
        js = VirtualJoystick()
        for values in ((0, 0, 0, 0, 0), (1024, 3000, 1024, 1024, 1024),
                       (1024, 0, 1024, 1024, 1024)):
            msg = make_public_38(values)
            self.assertFalse(apply_message_to_joystick(
                js, msg, allow_unverified_public_mapping=True, timestamp=1.0))
            self.assertFalse(js.has_input)
            self.assertTrue(js.tick(1.1).neutral)

    def test_public_58b_opt_in_maps_mode_buttons_preserving_axes(self):
        js = VirtualJoystick()
        self.assertTrue(apply_message_to_joystick(
            js, make_public_38(), allow_unverified_public_mapping=True,
            timestamp=1.0))
        self.assertTrue(apply_message_to_joystick(
            js, make_public_58(mode=0x10, buttons=0x04),
            allow_unverified_public_mapping=True, timestamp=1.1))
        r = js.tick(1.2)
        self.assertFalse(r.neutral)
        self.assertEqual(r.mode, 1)              # 0x10 N -> 1
        self.assertEqual(r.buttons, 1 << 1)      # photo
        self.assertEqual(r.axes[0], 0)           # axes preserved
        self.assertEqual(r.axes[1], 32767)       # 1684 from 38B fixture
        self.assertEqual(r.axes[2], -32767)      # 364 from 38B fixture
        # Other public button bits map too.
        self.assertTrue(apply_message_to_joystick(
            js, make_public_58(mode=0x20, buttons=0x80 | 0x02 | 0x04 | 0x60),
            allow_unverified_public_mapping=True, timestamp=1.3))
        r2 = js.tick(1.4)
        self.assertEqual(r2.mode, 2)  # 0x20 C -> 2
        names = {"fn": 0, "photo": 1, "shutter": 2, "pause": 3}
        for name, idx in names.items():
            self.assertTrue(r2.buttons & (1 << idx), name)
        # Unknown mode byte rejects the update without touching state.
        before = js.tick(1.5)
        self.assertFalse(apply_message_to_joystick(
            js, make_public_58(mode=0x55, buttons=0),
            allow_unverified_public_mapping=True, timestamp=1.6))
        after = js.tick(1.7)
        self.assertEqual(after.mode, before.mode)
        self.assertEqual(after.buttons, before.buttons)
        self.assertEqual(after.axes, before.axes)


class UinputDryRunTests(unittest.TestCase):
    def test_ioctl_constants_and_struct_sizes(self):
        self.assertEqual(UI_ABS_SETUP, 0x401C5504)
        self.assertEqual(UI_DEV_SETUP, 0x405C5503)
        self.assertEqual(ABS_SETUP_STRUCT.size, 28)
        self.assertEqual(UI_DEV_SETUP_STRUCT.size, 92)
        self.assertEqual(INPUT_EVENT_STRUCT.size, 24)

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
        self.assertEqual(backend.emit_tick(VirtualJoystick(), 0.0).neutral, True)
        backend.close()
        self.assertEqual(calls, [])

    def test_non_dry_run_setup_with_fake_syscalls(self):
        opened = []
        ioctls = []
        writes = []
        closed = []

        def opener(path, flags):
            opened.append((path, flags))
            return 77

        def ioctl_fn(fd, request, arg=0):
            ioctls.append((fd, request, arg))
            return 0

        def writer(fd, data):
            writes.append((fd, data))
            return len(data)

        def closer(fd):
            closed.append(fd)

        backend = LinuxUinputBackend(
            dry_run=False,
            opener=opener,
            ioctl_fn=ioctl_fn,
            writer=writer,
            closer=closer,
        )
        self.assertTrue(backend.open())
        self.assertTrue(backend.is_open)
        self.assertEqual(opened, [("/dev/uinput", mock.ANY)])
        self.assertEqual(writes, [])  # modern setup: no legacy uinput_user_dev write
        requests = [req for _, req, _ in ioctls]
        self.assertEqual(requests.count(UI_ABS_SETUP), 6)
        self.assertEqual(requests.count(UI_DEV_SETUP), 1)
        self.assertEqual(requests.count(UI_DEV_CREATE), 1)
        abs_args = [arg for _, req, arg in ioctls if req == UI_ABS_SETUP]
        for arg in abs_args:
            self.assertEqual(len(arg), ABS_SETUP_STRUCT.size)
        dev_setup = [arg for _, req, arg in ioctls if req == UI_DEV_SETUP][0]
        self.assertEqual(len(dev_setup), UI_DEV_SETUP_STRUCT.size)

        js = VirtualJoystick(timeout=0.5)
        js.update({"left_x": 1.0}, ["fn"], mode=1, timestamp=10.0)
        self.assertTrue(backend.emit_tick(js, 10.1))
        # 6 abs + 16 key + 1 syn events, each 24 bytes.
        self.assertEqual(len(writes), 6 + 16 + 1)
        self.assertTrue(all(len(data) == INPUT_EVENT_STRUCT.size
                            for _, data in writes))
        # Timeout tick emits neutral events too.
        writes.clear()
        self.assertTrue(backend.emit_tick(js, 11.0).neutral)
        self.assertEqual(len(writes), 6 + 16 + 1)

        backend.close()
        self.assertIn((77, UI_DEV_DESTROY, 0), ioctls)
        self.assertEqual(closed, [77])
        self.assertFalse(backend.is_open)

    def test_non_dry_run_failure_closes_fd(self):
        ioctls = []
        closed = []

        def ioctl_fn(fd, request, arg=0):
            ioctls.append((fd, request, arg))
            if request == UI_DEV_SETUP:
                raise OSError("boom")
            return 0

        backend = LinuxUinputBackend(
            dry_run=False,
            opener=lambda path, flags: 88,
            ioctl_fn=ioctl_fn,
            writer=lambda fd, data: len(data),
            closer=lambda fd: closed.append(fd),
        )
        with self.assertRaises(OSError):
            backend.open()
        self.assertFalse(backend.is_open)
        self.assertEqual(closed, [88])

    def test_no_serial_or_usb_modules_imported(self):
        self.assertNotIn("serial", sys.modules)
        self.assertNotIn("usb", sys.modules)
        self.assertNotIn("pyusb", sys.modules)

    def test_source_tree_has_no_serial_usb_imports(self):
        pkg_dir = Path(__file__).resolve().parents[1]
        forbidden = {"serial", "usb", "pyusb", "pyserial", "socket",
                     "subprocess"}
        offenders = []
        for path in sorted(pkg_dir.rglob("*.py")):
            if "tests" in path.parts:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root = alias.name.split(".")[0]
                        if root in forbidden:
                            offenders.append((path.name, alias.name))
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        root = node.module.split(".")[0]
                        if root in forbidden:
                            offenders.append((path.name, node.module))
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
