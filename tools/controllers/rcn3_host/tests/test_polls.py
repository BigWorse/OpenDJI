"""Offline read-only poll-frame builder tests."""

import sys
import unittest
from pathlib import Path

CONTROLLERS = Path(__file__).resolve().parents[2]
if str(CONTROLLERS) not in sys.path:
    sys.path.insert(0, str(CONTROLLERS))

from rcn3_host.duml_bridge import decode  # noqa: E402
from rcn3_host.polls import (  # noqa: E402
    T2_EXAMPLE_06_01,
    T2_EXAMPLE_06_27,
    T3_EXAMPLE_06_38,
    T4_EXAMPLE_06_24_DISABLE,
    T4_EXAMPLE_06_24_ENABLE,
    build_calibration_get_t3,
    build_poll,
    build_rc_channels_poll,
    build_rc_detection_poll,
    build_rc_status_poll,
    build_simulator_mode_frame,
)


class PollVectorTests(unittest.TestCase):
    def test_t2_examples_match_roadmap_exact_bytes(self):
        p1 = build_rc_channels_poll(seq=0x5300)
        p2 = build_rc_detection_poll(seq=0x5301)
        self.assertEqual(p1.wire, T2_EXAMPLE_06_01)
        self.assertEqual(p2.wire, T2_EXAMPLE_06_27)
        self.assertEqual(p1.hex, "550d04332a06005340060138e5")
        self.assertEqual(p2.hex, "550d04332a06015340062748aa")
        for p in (p1, p2):
            f, used = decode(p.wire)
            self.assertEqual(used, len(p.wire))
            self.assertEqual(f.cmd_type, 0x40)
            self.assertEqual(f.cmd_set, 0x06)
            self.assertEqual(f.payload, b"")
            self.assertEqual((f.sender, f.receiver), (0x2A, 0x06))

    def test_log_vectors_match(self):
        # From logs/01-probe.txt lines 30/33 and logs/02-sticks.txt lines 1/2.
        self.assertEqual(
            build_rc_channels_poll(seq=0x5009, target=0x06).hex,
            "550d04332a0609504006019191",
        )
        self.assertEqual(
            build_rc_detection_poll(seq=0x500A, target=0x06).hex,
            "550d04332a060a5040062769c8",
        )
        self.assertEqual(
            build_rc_status_poll(seq=0x500B).hex,
            "550d04332a060b5040061e6f6f",
        )
        self.assertEqual(
            build_rc_channels_poll(seq=0x5200, target=0x0E).hex,
            "550d04332a0e0052400601dbd8",
        )
        self.assertEqual(
            build_rc_detection_poll(seq=0x5201, target=0x0E).hex,
            "550d04332a0e0152400627ab97",
        )

    def test_t3_calibration_get_requires_flag(self):
        with self.assertRaises(PermissionError):
            build_calibration_get_t3(seq=0x5302)
        p = build_calibration_get_t3(seq=0x5302, allow_t3_calibration_get=True)
        self.assertEqual(p.wire, T3_EXAMPLE_06_38)
        self.assertEqual(p.hex, "550d04332a060253400638f25f")

    def test_payload_and_non_ack_refused(self):
        with self.assertRaises(ValueError):
            build_poll(0x06, 0x01, 1, payload=b"\x01")
        with self.assertRaises(ValueError):
            build_poll(0x06, 0x01, 1, cmd_type=0x42)

    def test_unknown_and_write_commands_refused(self):
        for route in ((0x06, 0x24), (0x06, 0x38), (0x00, 0x07), (0x00, 0x0C),
                      (0x03, 0xF9), (0x09, 0x2C)):
            with self.assertRaises(PermissionError):
                build_poll(*route, seq=1)

    def test_target_and_sender_allowlist(self):
        with self.assertRaises(PermissionError):
            build_poll(0x06, 0x01, 1, target=0x00)
        with self.assertRaises(PermissionError):
            build_poll(0x06, 0x01, 1, target=0x2A)
        with self.assertRaises(PermissionError):
            build_poll(0x06, 0x01, 1, sender=0x99)
        # Documented observed sender 0x0a stays allowed.
        p = build_poll(0x06, 0x27, 0x5205, target=0x0E, sender=0x0A)
        self.assertEqual(
            p.hex, "550d04330a0e055240062738d9"
        )


class OwnerGatedWriteTests(unittest.TestCase):
    def test_0624_refused_without_owner_gate(self):
        with self.assertRaises(PermissionError):
            build_simulator_mode_frame(True, seq=0x5303)
        with self.assertRaises(PermissionError):
            build_simulator_mode_frame(False, seq=0x5304)
        with self.assertRaises(PermissionError):
            build_poll(0x06, 0x24, seq=0x5303)

    def test_0624_example_vectors_when_explicitly_gated(self):
        en = build_simulator_mode_frame(True, seq=0x5303, owner_gate=True)
        dis = build_simulator_mode_frame(False, seq=0x5304, owner_gate=True)
        self.assertEqual(en.wire, T4_EXAMPLE_06_24_ENABLE)
        self.assertEqual(dis.wire, T4_EXAMPLE_06_24_DISABLE)
        self.assertEqual(en.hex, "550e04662a060353400624010d68")
        self.assertEqual(dis.hex, "550e04662a060453400624005565")
        f, _ = decode(en.wire)
        self.assertEqual((f.cmd_set, f.cmd_id, f.payload), (0x06, 0x24, b"\x01"))

    def test_0624_never_targets_0x0e(self):
        with self.assertRaises(PermissionError):
            build_simulator_mode_frame(True, seq=1, target=0x0E, owner_gate=True)


if __name__ == "__main__":
    unittest.main()
