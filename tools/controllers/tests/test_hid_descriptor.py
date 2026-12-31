#!/usr/bin/env python3
"""Host tests for hid_descriptor: synthetic descriptors, reports and event streams.

All descriptors and event streams here are synthetic and written for this
test file, except BUMBLEBEE_REFERENCE_HEX, which is the unverified 68-byte
transcription from the untracked Alioth note (see the module docstring of
 hid_descriptor.py). No hardware capture is claimed anywhere in this file.
"""
from __future__ import annotations

import contextlib
import io
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import hid_descriptor as hd  # noqa: E402

# ---------------------------------------------------------------------------
# Independent synthetic descriptors (hand-assembled for this test file)
# ---------------------------------------------------------------------------

# SYN_A: game pad, 8 buttons (usage range 1..8), 4 x 16-bit axes X/Y/Z/Rz
# with logical range 0..1023 (center 512). Input report = 1 + 8 = 9 bytes.
SYN_A_HEX = (
    "05 01 09 05 a1 01 "
    "05 09 19 01 29 08 15 00 25 01 75 01 95 08 81 02 "
    "05 01 09 30 09 31 09 32 09 35 15 00 26 ff 03 75 10 95 04 81 02 "
    "c0"
)

# SYN_B: game pad with report IDs. Report 1: 2 buttons + X (8-bit, 0..255;
# logical max encoded as a two-byte item 26 ff 00 because a one-byte 25 ff
# would be the signed value -1). Report 2: Y (16-bit, 0..1023). Both bodies
# are 2 bytes, 3 bytes on the wire.
SYN_B_HEX = (
    "05 01 09 05 a1 01 "
    "85 01 "
    "05 09 19 01 29 02 15 00 25 01 75 01 95 02 81 02 "
    "05 01 09 30 15 00 26 ff 00 75 08 95 01 81 02 "
    "85 02 "
    "05 01 09 31 15 00 26 ff 03 75 10 95 01 81 02 "
    "c0"
)

# SYN_D: game pad with a signed X axis, logical -127..127 (15 81 = -127
# sign-extended, 25 7f = +127), 8-bit two's complement. Input report = 1 byte.
SYN_D_HEX = (
    "05 01 09 05 a1 01 "
    "05 01 09 30 15 81 25 7f 75 08 95 01 81 02 "
    "c0"
)


def build_report(desc: hd.HidReportDescriptor, report_id: int,
                 values: dict[str, int]) -> bytes:
    """Pack field values into a raw report using the parsed bit offsets.

    Negative values for signed fields are encoded as two's complement.
    """
    body_len = desc.input_report_size(report_id) - (1 if desc.uses_report_ids else 0)
    body = bytearray(body_len)
    for f in desc.fields:
        if f.report_id != report_id:
            continue
        v = values[f.name]
        assert f.logical_min <= v <= f.logical_max, (f.name, v)
        v &= (1 << f.bit_size) - 1  # two's complement for signed fields
        for bit in range(f.bit_size):
            if (v >> bit) & 1:
                pos = f.bit_offset + bit
                body[pos // 8] |= 1 << (pos % 8)
    if desc.uses_report_ids:
        return bytes([report_id]) + bytes(body)
    return bytes(body)


def ev(t_ms: float, code: str, value: int, kind: str = "ABS") -> hd.EvdevEvent:
    return hd.EvdevEvent(t_ms, kind, code, value)


class TestSyntheticDescriptors(unittest.TestCase):
    def test_syn_a_parse(self):
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(SYN_A_HEX))
        self.assertEqual(desc.warnings, [])
        self.assertFalse(desc.uses_report_ids)
        self.assertEqual(desc.application_usage, (0x01, 0x05))
        self.assertEqual(desc.report_sizes, {0: 9})
        self.assertEqual([f.name for f in desc.buttons()],
                         [f"button_{i}" for i in range(1, 9)])
        axes = desc.axes()
        self.assertEqual([f.name for f in axes], ["X", "Y", "Z", "Rz"])
        for f in axes:
            self.assertEqual((f.logical_min, f.logical_max, f.bit_size), (0, 1023, 16))
        self.assertEqual([f.bit_offset for f in axes], [8, 24, 40, 56])

    def test_syn_a_report_round_trip(self):
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(SYN_A_HEX))
        values = {"button_1": 1, "button_8": 1, "X": 1023, "Y": 0, "Z": 512, "Rz": 100}
        values.update({f"button_{i}": 0 for i in range(2, 8)})
        report = build_report(desc, 0, values)
        self.assertEqual(len(report), 9)
        out = hd.decode_input_report(desc, report)
        self.assertEqual(out["fields"], values)

    def test_syn_b_report_ids(self):
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(SYN_B_HEX))
        self.assertTrue(desc.uses_report_ids)
        self.assertEqual(desc.report_sizes, {1: 2, 2: 2})
        self.assertEqual(desc.input_report_size(1), 3)
        self.assertEqual(desc.input_report_size(2), 3)
        r1 = build_report(desc, 1, {"button_1": 1, "button_2": 0, "X": 200})
        out = hd.decode_input_report(desc, r1, report_id=1)
        self.assertEqual(out["report_id"], 1)
        self.assertEqual(out["fields"], {"button_1": 1, "button_2": 0, "X": 200})
        r2 = build_report(desc, 2, {"Y": 1023})
        out = hd.decode_input_report(desc, r2, report_id=2)
        self.assertEqual(out["fields"], {"Y": 1023})

    def test_syn_b_rejects_wrong_and_unknown_report_id(self):
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(SYN_B_HEX))
        r1 = build_report(desc, 1, {"button_1": 0, "button_2": 0, "X": 1})
        with self.assertRaises(hd.ReportError):
            hd.decode_input_report(desc, r1, report_id=2)  # ID byte mismatch
        with self.assertRaises(hd.ReportError):
            hd.decode_input_report(desc, bytes([0x03, 0x00, 0x00]))  # unknown ID
        with self.assertRaises(hd.ReportError):
            hd.decode_input_report(desc, r1[:-1])  # short
        with self.assertRaises(hd.ReportError):
            hd.decode_input_report(desc, r1 + b"\x00")  # long

    def test_malformed_descriptors_raise(self):
        with self.assertRaises(hd.DescriptorError):
            hd.parse_report_descriptor(b"")  # empty
        with self.assertRaises(hd.DescriptorError):
            hd.parse_report_descriptor(bytes([0x05, 0x01, 0x09]))  # truncated payload
        with self.assertRaises(hd.DescriptorError):
            hd.parse_report_descriptor(bytes([0xFE, 0x01, 0x00, 0x00]))  # long item
        with self.assertRaises(hd.DescriptorError):
            hd.parse_report_descriptor(hd.hex_to_bytes("05 01 09 05 a1 01"))  # unclosed
        with self.assertRaises(hd.DescriptorError):
            hd.parse_report_descriptor(hd.hex_to_bytes("a1 01 c0"))  # no input fields
        with self.assertRaises(hd.DescriptorError):
            hd.parse_report_descriptor(hd.hex_to_bytes("c0"))  # end w/o collection

    def test_logical_max_below_min_warns_and_strict_raises(self):
        # X axis with logical min 10, max 5 (inverted range).
        bad = hd.hex_to_bytes(
            "05 01 09 05 a1 01 05 01 09 30 15 0a 25 05 75 08 95 01 81 02 c0")
        desc = hd.parse_report_descriptor(bad)
        self.assertTrue(any("logical max" in w for w in desc.warnings))
        with self.assertRaises(hd.DescriptorError):
            hd.parse_report_descriptor(bad, strict=True)


class TestSignedFields(unittest.TestCase):
    """HID signed item/field semantics (logical min/max sign-extended)."""

    def test_signed_axis_parse(self):
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(SYN_D_HEX))
        self.assertEqual(desc.warnings, [])
        x = desc.axes()[0]
        self.assertEqual((x.logical_min, x.logical_max), (-127, 127))
        self.assertTrue(x.signed)
        self.assertEqual(desc.report_sizes, {0: 1})

    def test_signed_decode_twos_complement(self):
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(SYN_D_HEX))
        for byte, expect in ((0x81, -127), (0xFF, -1), (0x00, 0), (0x7F, 127)):
            out = hd.decode_input_report(desc, bytes([byte]))
            self.assertEqual(out["fields"]["X"], expect)
        # Round trip through build_report for negative values.
        report = build_report(desc, 0, {"X": -100})
        self.assertEqual(hd.decode_input_report(desc, report)["fields"]["X"], -100)

    def test_signed_out_of_range_rejected(self):
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(SYN_D_HEX))
        with self.assertRaises(hd.ReportError):
            hd.decode_input_report(desc, bytes([0x80]))  # -128 < -127

    def test_one_byte_ff_is_signed_minus_one(self):
        # 25 ff (one-byte logical max) is -1 under signed item semantics,
        # not 255; the descriptor is then anomalous (max < min) and warned.
        hex_ = "05 01 09 05 a1 01 05 01 09 30 15 00 25 ff 75 08 95 01 81 02 c0"
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(hex_))
        x = desc.axes()[0]
        self.assertEqual((x.logical_min, x.logical_max), (0, -1))
        self.assertTrue(any("logical max -1 < min 0" in w for w in desc.warnings))
        # The correctly encoded unsigned 0..255 uses a two-byte item.
        hex2 = "05 01 09 05 a1 01 05 01 09 30 15 00 26 ff 00 75 08 95 01 81 02 c0"
        desc2 = hd.parse_report_descriptor(hd.hex_to_bytes(hex2))
        x2 = desc2.axes()[0]
        self.assertEqual((x2.logical_min, x2.logical_max), (0, 255))
        self.assertFalse(x2.signed)
        self.assertEqual(desc2.warnings, [])

    def test_signed_axis_in_stream_validator(self):
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(SYN_D_HEX))
        v = hd.HidStreamValidator(desc, roles={"roll": "ABS_X"}, aux_codes=())
        st = v.feed(ev(0, "ABS_X", -127))
        self.assertAlmostEqual(st.roll, -1.0)
        st = v.feed(ev(1, "ABS_X", 127))
        self.assertAlmostEqual(st.roll, 1.0)
        st = v.feed(ev(2, "ABS_X", 0))
        self.assertAlmostEqual(st.roll, 0.0)
        st = v.feed(ev(3, "ABS_X", -128))  # below logical min: rejected
        self.assertEqual(st.rejected_events, 1)
        self.assertAlmostEqual(st.roll, 0.0)


class TestPushPopAndInputFlags(unittest.TestCase):
    """Global Push/Pop stack and Input item flag handling."""

    def test_push_pop_restores_global_state(self):
        # Push, switch to Button page for 2 buttons, Pop, then usage X with
        # NO explicit page reset: X must land back on Generic Desktop (0x01).
        hex_ = (
            "05 01 09 05 a1 01 "
            "a4 "
            "05 09 19 01 29 02 15 00 25 01 75 01 95 02 81 02 "
            "b4 "
            "09 30 15 00 25 7f 75 08 95 01 81 02 "
            "c0"
        )
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(hex_))
        self.assertEqual(desc.warnings, [])
        names = {(f.name, f.usage_page, f.kind) for f in desc.fields}
        self.assertIn(("X", 0x01, "axis"), names)
        self.assertIn(("button_1", 0x09, "button"), names)

    def test_pop_without_push_warns(self):
        hex_ = "05 01 09 05 a1 01 b4 05 01 09 30 15 00 25 7f 75 08 95 01 81 02 c0"
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(hex_))
        self.assertTrue(any("pop without matching push" in w for w in desc.warnings))
        with self.assertRaises(hd.DescriptorError):
            hd.parse_report_descriptor(hd.hex_to_bytes(hex_), strict=True)

    def test_unclosed_push_warns(self):
        hex_ = ("05 01 09 05 a1 01 a4 05 01 09 30 15 00 25 7f 75 08 95 01 81 02 c0")
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(hex_))
        self.assertTrue(any("unclosed push" in w for w in desc.warnings))

    def test_constant_padding_consumes_bits_without_fields(self):
        # 4 buttons (4 bits) + 4 bits Constant padding + X (8 bits) = 2 bytes.
        hex_ = (
            "05 01 09 05 a1 01 "
            "05 09 19 01 29 04 15 00 25 01 75 01 95 04 81 02 "
            "75 04 95 01 81 03 "
            "05 01 09 30 15 00 25 7f 75 08 95 01 81 02 "
            "c0"
        )
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(hex_))
        self.assertEqual(desc.warnings, [])
        self.assertEqual(desc.report_sizes, {0: 2})
        self.assertEqual(len(desc.buttons()), 4)
        x = desc.axes()[0]
        self.assertEqual(x.bit_offset, 8)  # after 4 button bits + 4 padding bits
        out = hd.decode_input_report(desc, bytes([0b00000101, 0x7F]))
        self.assertEqual(out["fields"]["button_1"], 1)
        self.assertEqual(out["fields"]["button_3"], 1)
        self.assertEqual(out["fields"]["X"], 127)

    def test_array_and_relative_inputs_warn_and_skip(self):
        # A valid button field keeps the descriptor non-empty; the array and
        # relative inputs are warned about and consume bits without fields.
        array_hex = (
            "05 01 09 05 a1 01 "
            "05 09 19 01 29 02 15 00 25 01 75 01 95 02 81 02 "
            "05 01 09 30 15 00 25 7f 75 08 95 01 81 00 "
            "c0"
        )
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(array_hex))
        self.assertTrue(any("array input not supported" in w for w in desc.warnings))
        self.assertEqual(len(desc.buttons()), 2)
        self.assertEqual(desc.axes(), [])
        rel_hex = (
            "05 01 09 05 a1 01 "
            "05 09 19 01 29 02 15 00 25 01 75 01 95 02 81 02 "
            "05 01 09 30 15 00 25 7f 75 08 95 01 81 06 "
            "c0"
        )
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(rel_hex))
        self.assertTrue(any("relative input not supported" in w for w in desc.warnings))
        self.assertEqual(desc.axes(), [])


class TestBumblebeeReferenceTranscription(unittest.TestCase):
    """The untracked Alioth transcription: parseable only in tolerant mode."""

    def setUp(self):
        self.data = hd.hex_to_bytes(hd.BUMBLEBEE_REFERENCE_HEX)
        self.desc = hd.parse_report_descriptor(self.data)

    def test_tolerant_parse_shape(self):
        self.assertEqual(len(self.data), 68)
        self.assertEqual(len(self.desc.warnings), 3)
        self.assertTrue(all("size-0 logical_minimum" in w for w in self.desc.warnings))
        self.assertEqual(self.desc.application_usage, (0x01, 0x05))
        self.assertEqual(self.desc.report_sizes, {0: 20})
        self.assertEqual(sum(f.bit_size for f in self.desc.buttons()), 24)
        axes = self.desc.axes()
        self.assertEqual([f.name for f in axes],
                         ["X", "Y", "Z", "Rx", "Ry", "Rz", "Slider", "Dial"])
        for f in axes:
            self.assertEqual((f.logical_min, f.logical_max, f.bit_size), (0, 2048, 16))
        battery = self.desc.field_for_usage(0x06, 0x20)
        self.assertIsNotNone(battery)
        self.assertEqual((battery.logical_min, battery.logical_max, battery.bit_size),
                         (0, 100, 8))

    def test_strict_parse_flags_size_zero_logical_minimum(self):
        with self.assertRaises(hd.DescriptorError) as ctx:
            hd.parse_report_descriptor(self.data, strict=True)
        self.assertIn("size-0 logical_minimum", str(ctx.exception))

    def test_profile_check_passes_tolerant_parse(self):
        self.assertEqual(hd.bumblebee_profile_discrepancies(self.desc), [])

    def test_profile_check_discriminates_syn_a(self):
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(SYN_A_HEX))
        problems = hd.bumblebee_profile_discrepancies(desc)
        self.assertTrue(any("button bits 8" in p for p in problems))
        self.assertTrue(any("axis usages" in p for p in problems))
        self.assertTrue(any("battery" in p for p in problems))
        self.assertTrue(any("input report size 9" in p for p in problems))

    def test_report_round_trip_and_malformed_reports(self):
        values = {"X": 2048, "Y": 0, "Z": 1024, "Rx": 1024, "Ry": 2048,
                  "Rz": 0, "Slider": 100, "Dial": 2000, "page06_usage20": 87}
        values.update({f"button_{i}": (1 if i in (1, 3) else 0) for i in range(1, 25)})
        report = build_report(self.desc, 0, values)
        self.assertEqual(len(report), 20)
        out = hd.decode_input_report(self.desc, report)
        self.assertEqual(out["fields"], values)
        with self.assertRaises(hd.ReportError):
            hd.decode_input_report(self.desc, report[:-1])  # short
        with self.assertRaises(hd.ReportError):
            hd.decode_input_report(self.desc, report + b"\x00")  # long
        bad = dict(values)
        bad["X"] = 3000  # above logical max 2048
        with self.assertRaises(hd.ReportError):
            hd.decode_input_report(self.desc, build_report_unchecked(self.desc, bad))
        bad = dict(values)
        bad["page06_usage20"] = 200  # above battery logical max 100
        with self.assertRaises(hd.ReportError):
            hd.decode_input_report(self.desc, build_report_unchecked(self.desc, bad))


def build_report_unchecked(desc: hd.HidReportDescriptor, values: dict[str, int]) -> bytes:
    """Like build_report but without the range assert (for negative tests)."""
    body = bytearray(desc.input_report_size(0))
    for f in desc.fields:
        v = values[f.name]
        for bit in range(f.bit_size):
            if (v >> bit) & 1:
                pos = f.bit_offset + bit
                body[pos // 8] |= 1 << (pos % 8)
    return bytes(body)


class TestStreamValidatorAxes(unittest.TestCase):
    def setUp(self):
        self.ref = hd.parse_report_descriptor(hd.hex_to_bytes(hd.BUMBLEBEE_REFERENCE_HEX))
        self.syn_a = hd.parse_report_descriptor(hd.hex_to_bytes(SYN_A_HEX))

    def test_reference_range_0_2048_center_1024(self):
        v = hd.HidStreamValidator(self.ref)
        st = v.feed(ev(0, "ABS_X", 0))
        self.assertAlmostEqual(st.roll, -1.0)
        st = v.feed(ev(1, "ABS_X", 2048))
        self.assertAlmostEqual(st.roll, 1.0)
        st = v.feed(ev(2, "ABS_X", 1024))
        self.assertAlmostEqual(st.roll, 0.0)
        st = v.feed(ev(3, "ABS_Z", 0))
        self.assertAlmostEqual(st.throttle, 0.0)
        st = v.feed(ev(4, "ABS_Z", 2048))
        self.assertAlmostEqual(st.throttle, 1.0)
        st = v.feed(ev(5, "ABS_Z", 1024))
        self.assertAlmostEqual(st.throttle, 0.5)

    def test_ranges_are_descriptor_driven_not_hardcoded(self):
        # SYN_A axes are 0..1023 with center 512: same code, different range.
        roles = {"roll": "ABS_X", "pitch": "ABS_Y", "throttle": "ABS_Z", "yaw": "ABS_RZ"}
        v = hd.HidStreamValidator(self.syn_a, roles=roles, aux_codes=())
        st = v.feed(ev(0, "ABS_X", 0))
        self.assertAlmostEqual(st.roll, -1.0)
        st = v.feed(ev(1, "ABS_X", 1023))
        self.assertAlmostEqual(st.roll, 1.0)
        st = v.feed(ev(2, "ABS_X", 512))
        # 0..1023 has no exact integer center (511.5); 512 is ~0.001 off.
        self.assertLess(abs(st.roll), 0.01)  # center ~512, not 1024
        st = v.feed(ev(3, "ABS_Z", 1023))
        self.assertAlmostEqual(st.throttle, 1.0)
        # 1024 would be out of range for SYN_A and must be rejected.
        st = v.feed(ev(4, "ABS_X", 1024))
        self.assertEqual(st.rejected_events, 1)
        self.assertLess(abs(st.roll), 0.01)  # unchanged (still ~center)

    def test_unseen_axes_are_neutral_and_throttle_low(self):
        v = hd.HidStreamValidator(self.ref)
        st = v.state(0.0)
        self.assertEqual((st.roll, st.pitch, st.yaw, st.throttle), (0.0, 0.0, 0.0, 0.0))
        self.assertFalse(st.arm_switch)
        self.assertEqual(st.mode, "LOW")


class TestStreamValidatorModeSwitch(unittest.TestCase):
    def setUp(self):
        self.ref = hd.parse_report_descriptor(hd.hex_to_bytes(hd.BUMBLEBEE_REFERENCE_HEX))
        self.syn_a = hd.parse_report_descriptor(hd.hex_to_bytes(SYN_A_HEX))

    def test_sb_three_position_sequence(self):
        v = hd.HidStreamValidator(self.ref, mode_debounce_ms=0)
        seen = []
        for i, raw in enumerate((0, 1024, 2048, 1024, 0)):
            st = v.feed(ev(float(i), "ABS_RZ", raw))
            seen.append(st.mode)
        self.assertEqual(seen, ["LOW", "MID", "HIGH", "MID", "LOW"])

    def test_mode_thresholds_scale_with_descriptor_range(self):
        # SYN_A Rz axis is 0..1023: quarter thresholds at 256 and 768.
        roles = {"roll": "ABS_X", "pitch": "ABS_Y", "throttle": "ABS_Z",
                 "yaw": "ABS_RZ", "mode": "ABS_RZ"}
        # yaw and mode would alias ABS_RZ — constructor must reject that.
        with self.assertRaises(ValueError):
            hd.HidStreamValidator(self.syn_a, roles=roles, aux_codes=())
        roles = {"roll": "ABS_X", "pitch": "ABS_Y", "throttle": "ABS_Z",
                 "mode": "ABS_RZ"}
        v = hd.HidStreamValidator(self.syn_a, roles=roles, aux_codes=(),
                                  mode_debounce_ms=0)
        self.assertEqual(v.feed(ev(0, "ABS_RZ", 255)).mode, "LOW")
        self.assertEqual(v.feed(ev(1, "ABS_RZ", 256)).mode, "MID")
        self.assertEqual(v.feed(ev(2, "ABS_RZ", 767)).mode, "MID")
        self.assertEqual(v.feed(ev(3, "ABS_RZ", 768)).mode, "HIGH")

    def test_mode_debounce_rejects_chatter(self):
        v = hd.HidStreamValidator(self.ref, mode_debounce_ms=80)
        self.assertEqual(v.feed(ev(0, "ABS_RZ", 0)).mode, "LOW")
        self.assertEqual(v.feed(ev(10, "ABS_RZ", 2048)).mode, "LOW")   # candidate
        self.assertEqual(v.feed(ev(50, "ABS_RZ", 0)).mode, "LOW")       # bounced back
        self.assertEqual(v.feed(ev(60, "ABS_RZ", 2048)).mode, "LOW")   # new candidate
        self.assertEqual(v.feed(ev(100, "ABS_RZ", 2048)).mode, "LOW")  # 40 ms < 80
        self.assertEqual(v.feed(ev(141, "ABS_RZ", 2048)).mode, "HIGH")  # 81 ms elapsed


class TestStreamValidatorArmSwitch(unittest.TestCase):
    def setUp(self):
        self.ref = hd.parse_report_descriptor(hd.hex_to_bytes(hd.BUMBLEBEE_REFERENCE_HEX))

    def test_arm_switch_state_only(self):
        v = hd.HidStreamValidator(self.ref)
        self.assertFalse(v.state(0.0).arm_switch)  # axis never seen
        st = v.feed(ev(0, "ABS_RY", 2048))
        self.assertTrue(st.arm_switch)
        st = v.feed(ev(1, "ABS_RY", 2048))  # held: stays True, no edge/latch semantics
        self.assertTrue(st.arm_switch)
        st = v.feed(ev(2, "ABS_RY", 1024))
        self.assertTrue(st.arm_switch)  # at center threshold (>= mid)
        st = v.feed(ev(3, "ABS_RY", 1023))
        self.assertFalse(st.arm_switch)
        st = v.feed(ev(4, "ABS_RY", 0))
        self.assertFalse(st.arm_switch)


class TestStreamValidatorDecoupling(unittest.TestCase):
    def setUp(self):
        self.ref = hd.parse_report_descriptor(hd.hex_to_bytes(hd.BUMBLEBEE_REFERENCE_HEX))

    def test_aux_and_dial_never_influence_canonical_outputs(self):
        v = hd.HidStreamValidator(self.ref, mode_debounce_ms=0)
        v.feed(ev(0, "ABS_X", 2048))
        v.feed(ev(1, "ABS_Z", 1024))
        v.feed(ev(2, "ABS_RZ", 2048))
        v.feed(ev(3, "ABS_RY", 2048))
        baseline = v.state(10.0)
        # Sweep both aux/dial axes across their full range.
        for i, raw in enumerate((0, 512, 1024, 1536, 2048, 0)):
            st = v.feed(ev(20 + i, "ABS_THROTTLE", raw))
            st = v.feed(ev(30 + i, "ABS_RUDDER", raw))
        self.assertEqual((st.roll, st.throttle, st.mode, st.arm_switch),
                         (baseline.roll, baseline.throttle, baseline.mode, baseline.arm_switch))
        self.assertEqual(st.aux, {"ABS_THROTTLE": 0, "ABS_RUDDER": 0})
        # ...and moving the mode axis leaves the aux tracking untouched.
        st = v.feed(ev(100, "ABS_RZ", 0))
        self.assertEqual(st.aux, {"ABS_THROTTLE": 0, "ABS_RUDDER": 0})
        self.assertEqual(st.mode, "LOW")

    def test_constructor_rejects_aliased_and_overlapping_roles(self):
        roles = dict(hd.DEFAULT_ROLES)
        roles["yaw"] = "ABS_X"  # aliases roll
        with self.assertRaises(ValueError):
            hd.HidStreamValidator(self.ref, roles=roles)
        roles = dict(hd.DEFAULT_ROLES)
        roles["arm"] = "ABS_THROTTLE"  # collides with aux codes
        with self.assertRaises(ValueError):
            hd.HidStreamValidator(self.ref, roles=roles)


class TestStreamValidatorMalformedEvents(unittest.TestCase):
    def setUp(self):
        self.ref = hd.parse_report_descriptor(hd.hex_to_bytes(hd.BUMBLEBEE_REFERENCE_HEX))
        self.v = hd.HidStreamValidator(self.ref)

    def test_out_of_range_axis_value_rejected_and_counted(self):
        self.v.feed(ev(0, "ABS_X", 1024))
        st = self.v.feed(ev(1, "ABS_X", 3000))
        self.assertEqual(st.rejected_events, 1)
        self.assertAlmostEqual(st.roll, 0.0)  # state untouched
        st = self.v.feed(ev(2, "ABS_X", -5))
        self.assertEqual(st.rejected_events, 2)
        self.assertAlmostEqual(st.roll, 0.0)

    def test_out_of_range_aux_value_rejected(self):
        st = self.v.feed(ev(0, "ABS_THROTTLE", 9999))
        self.assertEqual(st.rejected_events, 1)
        self.assertEqual(st.aux, {})

    def test_unknown_codes_and_kinds_counted(self):
        st = self.v.feed(ev(0, "ABS_WHEEL", 100))
        self.assertEqual(st.unknown_events, 1)
        self.assertIsNone(self.v.feed(ev(1, "ABS_MISC", 1, kind="EV_MSC")))
        st = self.v.state(2.0)
        self.assertEqual(st.unknown_events, 2)

    def test_key_repeat_ignored(self):
        self.v.feed(ev(0, "BTN_NORTH", 1, kind="KEY"))
        st = self.v.feed(ev(1, "BTN_NORTH", 2, kind="KEY"))  # autorepeat
        self.assertEqual(st.buttons, {"BTN_NORTH"})
        st = self.v.feed(ev(2, "BTN_NORTH", 0, kind="KEY"))
        self.assertEqual(st.buttons, set())


class TestStreamValidatorDisconnectReconnectStale(unittest.TestCase):
    def setUp(self):
        self.ref = hd.parse_report_descriptor(hd.hex_to_bytes(hd.BUMBLEBEE_REFERENCE_HEX))

    def test_disconnect_failsafe_and_no_auto_arm_on_reconnect(self):
        v = hd.HidStreamValidator(self.ref)
        v.feed(ev(0, "ABS_X", 2048))
        v.feed(ev(1, "ABS_RY", 2048))
        v.feed(ev(2, "ABS_THROTTLE", 2048))
        v.feed(ev(3, "BTN_NORTH", 1, kind="KEY"))
        st = v.disconnect(10.0)
        self.assertEqual(st.failsafe, "disconnect")
        self.assertEqual((st.roll, st.throttle, st.arm_switch), (0.0, 0.0, False))
        self.assertEqual(st.aux, {})
        self.assertEqual(st.buttons, set())
        # Events arriving after a disconnect keep the failsafe.
        st = v.feed(ev(11, "ABS_X", 0))
        self.assertEqual(st.failsafe, "disconnect")
        self.assertEqual(st.unknown_events, 1)
        # Reconnect: fresh session, neutral, arm off until the arm axis is seen.
        st = v.reconnect(20.0)
        self.assertIsNone(st.failsafe)
        self.assertEqual(st.session, 2)
        self.assertEqual((st.roll, st.throttle, st.arm_switch), (0.0, 0.0, False))
        st = v.feed(ev(21, "ABS_X", 2048))
        self.assertAlmostEqual(st.roll, 1.0)
        self.assertFalse(st.arm_switch)  # no auto-arm from the pre-disconnect high
        st = v.feed(ev(22, "ABS_RY", 2048))
        self.assertTrue(st.arm_switch)

    def test_inactivity_is_diagnostic_only_held_state_preserved(self):
        """Regression: evdev silence must never fail safe or clear state.

        evdev emits only on value change, so a held stick/switch is
        indistinguishable from link loss; inactivity is reported via
        stale/last_event_age_ms while the last known state is preserved.
        """
        v = hd.HidStreamValidator(self.ref, stale_timeout_ms=200)
        v.feed(ev(1000, "ABS_X", 2048))
        v.feed(ev(1000, "ABS_RY", 2048))
        st = v.state(1150.0)
        self.assertIsNone(st.failsafe)
        self.assertFalse(st.stale)
        self.assertEqual(st.last_event_age_ms, 150.0)
        self.assertAlmostEqual(st.roll, 1.0)
        self.assertTrue(st.arm_switch)
        # Beyond the diagnostic threshold: still no failsafe, state kept.
        st = v.state(1201.0)
        self.assertIsNone(st.failsafe)
        self.assertTrue(st.stale)
        self.assertEqual(st.last_event_age_ms, 201.0)
        self.assertAlmostEqual(st.roll, 1.0)   # held roll preserved
        self.assertTrue(st.arm_switch)          # held arm switch preserved
        self.assertEqual(st.mode, "LOW")
        # Far beyond: still preserved, never a failsafe.
        st = v.state(60_000.0)
        self.assertIsNone(st.failsafe)
        self.assertTrue(st.stale)
        self.assertAlmostEqual(st.roll, 1.0)
        self.assertTrue(st.arm_switch)

    def test_single_quiet_axis_keeps_last_known_value(self):
        # evdev only emits on value change, so an axis at rest is silent.
        # The last known value is retained; only the session-level stale
        # diagnostic flag reflects stream age. Link loss cannot be inferred
        # from evdev silence — only an explicit disconnect() fails safe.
        v = hd.HidStreamValidator(self.ref, stale_timeout_ms=200)
        v.feed(ev(0, "ABS_X", 2048))
        for t in (50, 100, 150):
            v.feed(ev(float(t), "ABS_Y", 1024))
        st = v.state(160.0)
        self.assertIsNone(st.failsafe)
        self.assertFalse(st.stale)  # stream alive (last event 10 ms ago)
        self.assertAlmostEqual(st.roll, 1.0)  # ABS_X quiet 160 ms, value kept
        st = v.state(400.0)
        self.assertIsNone(st.failsafe)
        self.assertTrue(st.stale)
        self.assertAlmostEqual(st.roll, 1.0)


class TestCli(unittest.TestCase):
    def run_cli(self, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = hd.main(argv)
        return code, buf.getvalue()

    def test_profile_exit_codes(self):
        code, out = self.run_cli(["profile", hd.BUMBLEBEE_REFERENCE_HEX])
        self.assertEqual(code, 0)
        self.assertIn('"discrepancies": []', out)
        code, out = self.run_cli(["profile", SYN_A_HEX])
        self.assertEqual(code, 1)
        self.assertIn("button bits 8", out)

    def test_parse_strict_error_exit(self):
        code, _ = self.run_cli(["parse", hd.BUMBLEBEE_REFERENCE_HEX, "--strict"])
        self.assertEqual(code, 2)

    def test_decode_round_trip_via_cli(self):
        desc = hd.parse_report_descriptor(hd.hex_to_bytes(SYN_A_HEX))
        values = {"button_1": 1, "X": 1023, "Y": 0, "Z": 512, "Rz": 7}
        values.update({f"button_{i}": 0 for i in range(2, 9)})
        report = build_report(desc, 0, values)
        code, out = self.run_cli(["decode", SYN_A_HEX, report.hex()])
        self.assertEqual(code, 0)
        self.assertIn('"X": 1023', out)


if __name__ == "__main__":
    unittest.main()
