"""Offline unit tests for the RC-N3 idle-beep meter (no hardware, stdlib only)."""

from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

_HERE = pathlib.Path(__file__).resolve()
_TOOL_DIR = _HERE.parents[1]
_CONTROLLERS_DIR = _HERE.parents[2]
_REPO_ROOT = _HERE.parents[4]
for _p in (_TOOL_DIR, _CONTROLLERS_DIR, _REPO_ROOT / "tools" / "duml"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import rcn3_idle_probe as cli  # noqa: E402
from rcn3_idle import core  # noqa: E402
from rcn3_idle.core import (  # noqa: E402
    FORBIDDEN_OWNER_GATED_WRITES,
    IDLE_PUSH_PAYLOAD,
    OBSERVED_LIVE_READ_ONLY_EXTRA,
    SAFE_READ_ONLY_TIER_A,
    DUMLLogRecorder,
    FamilyTimingModel,
    UnsafePathError,
    analyze_replay_bytes,
    analyze_replay_file,
    analyze_replay_text,
    build_tier_a_query,
    classify_route,
    classify_tx_frame,
    default_policy_report,
    read_regular_file_bytes,
)
from duml.frame import Frame, decode, encode  # noqa: E402

CLI = _TOOL_DIR / "rcn3_idle_probe.py"
FIXTURES = _HERE.parent / "fixtures"
LIVE_LOG_DIR = pathlib.Path("/home/lenny/.opendji-safe/rc-n3-live-20261225/logs")


def push_line_raw() -> str:
    return "PUSH 06->0a seq=0x0001 t=0x20 0x06/0x1e [6B] 280a00006401"


def push_line(ts: float | None, seq: int = 0x0001) -> str:
    prefix = f"[{ts:.3f}] " if ts is not None else ""
    return (
        f"{prefix}PUSH 06->0a seq={seq:#06x} t=0x20 "
        f"0x06/0x1e [6B] {IDLE_PUSH_PAYLOAD.hex()}"
    )


class IntervalAndTimestampTests(unittest.TestCase):
    def test_interval_calculation_and_relative_timestamps(self) -> None:
        text = "\n".join([push_line(100.0, 1), push_line(101.5, 1), push_line(103.0, 1)])
        res = analyze_replay_text(text, source="synthetic-timestamped")
        d = res.to_dict()
        self.assertTrue(d["ok"])
        self.assertTrue(d["parse_info"]["timestamps_complete_explicit"])
        self.assertFalse(d["parse_info"]["timestamps_are_synthetic"])
        sp = d["status_pushes_06_1e"]
        self.assertEqual(sp["count"], 3)
        self.assertEqual(sp["timestamps_s"], [0.0, 1.5, 3.0])
        self.assertEqual(sp["intervals_s"], [1.5, 1.5])
        self.assertEqual(sp["min_interval_s"], 1.5)
        self.assertEqual(sp["max_interval_s"], 1.5)
        self.assertEqual(sp["mean_interval_s"], 1.5)
        self.assertEqual(sp["median_interval_s"], 1.5)
        te = d["timing_estimate"]
        self.assertIsNotNone(te)
        self.assertTrue(te["reliable_for_wall_clock"])
        self.assertAlmostEqual(te["elapsed_at_last_push_s"], 3.0, places=6)
        self.assertEqual(te["confidence"], "HYPOTHESIS")
        self.assertIn("uncalibrated", te["probability_note"])

    def test_untimestamped_log_is_marked_synthetic_and_hides_probabilities(self) -> None:
        text = "\n".join([push_line(None) for _ in range(3)])
        res = analyze_replay_text(text, source="untimestamped", synthetic_step=2.0)
        d = res.to_dict()
        self.assertTrue(d["parse_info"]["timestamps_are_synthetic"])
        sp = d["status_pushes_06_1e"]
        self.assertTrue(sp["timestamps_synthetic"])
        self.assertEqual(sp["timestamps_s"], [0.0, 2.0, 4.0])
        self.assertEqual(sp["intervals_s"], [2.0, 2.0])
        te = d["timing_estimate"]
        self.assertFalse(te["reliable_for_wall_clock"])
        self.assertIsNone(te["alert_probability_by_last_push"])
        self.assertIsNone(te["auto_off_probability_by_last_push"])
        self.assertIsNone(te["alert_window_s"])
        self.assertIsNone(te["remaining_to_alert_from_last_push_s"])

    def test_other_timestamp_prefixes(self) -> None:
        line = "RX 06->0a seq=0x0001 t=0x20 0x06/0x1e [6B] 280a00006401"
        text = f"@0.5 {line}\nt=2.0 {line}\n3.5 {line}"
        d = analyze_replay_text(text).to_dict()
        self.assertEqual(d["status_pushes_06_1e"]["timestamps_s"], [0.0, 1.5, 3.0])
        self.assertEqual(d["status_pushes_06_1e"]["intervals_s"], [1.5, 1.5])

    def test_mono_wall_timestamp_format_parses(self) -> None:
        line = (
            "[mono=12.500000 wall=2026-12-27T12:00:12.500000+00:00] "
            "RX 06->0a seq=0x0001 t=0x20 0x06/0x1e [6B] 280a00006401"
        )
        d = analyze_replay_text(line).to_dict()
        self.assertTrue(d["parse_info"]["timestamps_complete_explicit"])
        self.assertEqual(d["status_pushes_06_1e"]["timestamps_s"], [0.0])
        self.assertFalse(d["status_pushes_06_1e"]["timestamps_synthetic"])


class TimestampRegressionTests(unittest.TestCase):
    def test_mixed_timestamps_are_rejected_not_reliable(self) -> None:
        text = "\n".join(
            [push_line(100.0), push_line(None), push_line(101.0)]
        )
        d = analyze_replay_text(text).to_dict()
        self.assertTrue(d["timestamps"]["mixed"])
        self.assertTrue(d["timestamps"]["synthetic"])
        self.assertFalse(d["timestamps"]["valid"])
        self.assertTrue(d["stop"]["triggered"])
        self.assertIn("mixed_timestamps", d["stop"]["reasons"])
        self.assertFalse(d["timing_estimate"]["reliable_for_wall_clock"])
        self.assertIsNone(d["timing_estimate"]["alert_probability_by_last_push"])
        # No negative or bogus mixed-axis intervals.
        self.assertEqual(d["status_pushes_06_1e"]["intervals_s"], [])
        for iv in d["status_pushes_06_1e"]["intervals_s"]:
            self.assertGreaterEqual(iv, 0.0)

    def test_untimestamped_iso_header_does_not_mark_frames_explicit(self) -> None:
        text = "2026-12-27T12:00:00 header only\n" + "\n".join(
            [push_line(None), push_line(None)]
        )
        d = analyze_replay_text(text).to_dict()
        self.assertTrue(d["parse_info"]["timestamps_are_synthetic"])
        self.assertTrue(d["timestamps"]["synthetic"])
        self.assertFalse(d["timing_estimate"]["reliable_for_wall_clock"])
        self.assertEqual(d["status_pushes_06_1e"]["timestamps_s"], [0.0, 1.0])

    def test_non_monotonic_explicit_timestamps_stop_and_are_unreliable(self) -> None:
        text = "\n".join([push_line(0.0), push_line(5.0), push_line(2.0)])
        d = analyze_replay_text(text).to_dict()
        self.assertTrue(d["timestamps"]["non_monotonic"])
        self.assertFalse(d["timestamps"]["valid"])
        self.assertTrue(d["stop"]["triggered"])
        self.assertIn("non_monotonic_timestamps", d["stop"]["reasons"])
        self.assertFalse(d["timing_estimate"]["reliable_for_wall_clock"])
        self.assertEqual(d["status_pushes_06_1e"]["intervals_s"], [])


class TimingModelTests(unittest.TestCase):
    def test_default_hypothesis_and_probability(self) -> None:
        text = "\n".join(
            [
                push_line(0.0, 1),
                push_line(1.0, 1),
                push_line(2.0, 1),
                "[360.000] EVENT auto-off",
            ]
        )
        res = analyze_replay_text(text, elapsed_offset_s=298.0)
        d = res.to_dict()
        te = d["timing_estimate"]
        self.assertEqual(te["confidence"], "HYPOTHESIS")
        self.assertIn("RC-N1/RC-N2", te["hypothesis_warning"])
        self.assertIn("uncalibrated", te["probability_note"])
        self.assertTrue(te["reliable_for_wall_clock"])
        self.assertAlmostEqual(te["elapsed_at_last_push_s"], 300.0, places=6)
        self.assertAlmostEqual(te["alert_probability_by_last_push"], 0.5, places=6)
        self.assertAlmostEqual(te["remaining_to_alert_from_last_push_s"], 0.0, places=6)
        self.assertTrue(te["already_past_alert"])
        self.assertFalse(te["already_past_auto_off"])
        self.assertAlmostEqual(te["tail_silence_s"], 358.0, places=6)
        self.assertFalse(te["tail_silence_ge_auto_off_estimate"])
        self.assertTrue(te["last_observed_elapsed_ge_auto_off_estimate"])
        self.assertEqual(te["suggested_alert_since_anchor_s"], 300.0)
        self.assertEqual(te["suggested_auto_off_since_anchor_s"], 360.0)
        self.assertEqual(te["alert_window_s"], [270.0, 330.0])
        self.assertEqual(d["events"][0]["name"], "auto-off")
        self.assertFalse(d["stop"]["triggered"])

    def test_configurable_family_model(self) -> None:
        model = FamilyTimingModel.from_mapping(
            {
                "name": "custom-bench-prior",
                "alert_seconds": 240.0,
                "auto_off_seconds": 300.0,
                "alert_sigma_seconds": 10.0,
                "auto_off_sigma_seconds": 20.0,
                "confidence": "HYPOTHESIS",
            }
        )
        model.validate()
        text = "\n".join([push_line(0.0, 1), push_line(2.0, 1)])
        res = analyze_replay_text(text, model=model, elapsed_offset_s=238.0)
        te = res.to_dict()["timing_estimate"]
        self.assertAlmostEqual(te["elapsed_at_last_push_s"], 240.0, places=6)
        self.assertAlmostEqual(te["alert_probability_by_last_push"], 0.5, places=6)
        self.assertEqual(te["suggested_alert_since_anchor_s"], 240.0)
        self.assertEqual(te["auto_off_window_s"], [280.0, 320.0])
        self.assertEqual(te["confidence"], "HYPOTHESIS")

    def test_anchor_events_power_on_and_user_input(self) -> None:
        text = "\n".join(
            [
                "[0.000] EVENT power-on",
                push_line(5.0),
                push_line(6.0),
                "[20.000] EVENT user-input",
                push_line(32.0),
                push_line(33.0),
            ]
        )
        d = analyze_replay_text(text).to_dict()
        te = d["timing_estimate"]
        self.assertEqual(te["anchor_source"], "event:user-input")
        self.assertEqual(te["anchor_time_s"], 20.0)
        # Last push is at 33s relative to first record; 33 - 20 = 13s since input.
        self.assertAlmostEqual(te["elapsed_at_last_push_s"], 13.0, places=6)
        self.assertTrue(te["reliable_for_wall_clock"])

    def test_tail_silence_flag_semantics(self) -> None:
        text = "\n".join([push_line(0.0), push_line(359.0), "[360.000] EVENT beep"])
        te = analyze_replay_text(text).to_dict()["timing_estimate"]
        self.assertAlmostEqual(te["tail_silence_s"], 1.0, places=6)
        self.assertFalse(te["tail_silence_ge_auto_off_estimate"])
        self.assertAlmostEqual(te["last_observed_elapsed_s"], 360.0, places=6)
        self.assertTrue(te["last_observed_elapsed_ge_auto_off_estimate"])

    def test_invalid_family_model_rejected(self) -> None:
        with self.assertRaises(ValueError):
            FamilyTimingModel(alert_seconds=400, auto_off_seconds=300).validate()
        with self.assertRaises(ValueError):
            FamilyTimingModel(alert_sigma_seconds=0).validate()


class PolicyAndWriteAuditTests(unittest.TestCase):
    def test_required_tier_a_and_forbidden_routes_present(self) -> None:
        self.assertEqual(
            set(SAFE_READ_ONLY_TIER_A),
            {(0x00, 0x01), (0x09, 0x2C), (0x06, 0x01), (0x06, 0x27), (0x06, 0x1E)},
        )
        for route in (
            (0x00, 0x0B),
            (0x06, 0xF7),
            (0x00, 0x5A),
            (0x00, 0x45),
            (0x06, 0x48),
            (0x06, 0x24),
            (0x06, 0x03),
            (0x00, 0x07),
            (0x00, 0x0F),
            (0x00, 0xDE),
            (0x00, 0xF4),
            (0x06, 0x2F),
            (0x06, 0x3A),
        ):
            self.assertIn(route, FORBIDDEN_OWNER_GATED_WRITES)
            self.assertEqual(classify_route(*route), "forbidden_owner_gated")
        self.assertNotIn((0x00, 0x0B), OBSERVED_LIVE_READ_ONLY_EXTRA)
        self.assertNotIn((0x00, 0x0B), SAFE_READ_ONLY_TIER_A)
        policy = default_policy_report()
        for key in ("00/0b", "06/f7", "00/5a", "00/45", "06/48", "06/24", "06/2f", "06/3a"):
            self.assertIn(key, policy["forbidden_owner_gated_writes"])
        self.assertNotIn("00/0b", policy["observed_live_read_only_extra"])
        for key in ("00/01", "09/2c", "06/01", "06/27", "06/1e"):
            self.assertIn(key, policy["allowed_read_only_tier_a"])

    def test_00_0b_reboot_tx_never_safe(self) -> None:
        text = "[0.000] TX 2a->0e seq=0x5003 t=0x40 0x00/0x0b [0B] "
        d = analyze_replay_text(text).to_dict()
        self.assertFalse(d["ok"])
        self.assertTrue(d["stop"]["triggered"])
        self.assertIn("forbidden_write_tx:00/0b", d["stop"]["reasons"])
        self.assertFalse(d["tx_audit"]["safe"])
        self.assertTrue(d["tx_audit"]["writes_detected"])
        self.assertTrue(d["tx_audit"]["non_readonly_tx_detected"])
        self.assertEqual(d["tx_audit"]["forbidden_tx"][0]["route"], "00/0b")
        self.assertFalse(d["tx_audit"]["approved_read_only_tx_count"])

    def test_build_tier_a_query_validates_payload_and_dst(self) -> None:
        raw = build_tier_a_query(0x06, 0x01, dst=0x06, seq=0x5300)
        frame, used = decode(raw)
        self.assertEqual(used, len(raw))
        self.assertEqual(
            (frame.sender, frame.receiver, frame.seq, frame.cmd_type, frame.cmd_set, frame.cmd_id, frame.payload),
            (0x2A, 0x06, 0x5300, 0x40, 0x06, 0x01, b""),
        )
        for selector in ("544d190500000000", "544d190600000000"):
            raw2 = build_tier_a_query(0x09, 0x2C, dst=0x0E, payload=bytes.fromhex(selector))
            self.assertTrue(raw2.hex().startswith("5515"))
        with self.assertRaises(ValueError):
            build_tier_a_query(0x06, 0xF7)
        with self.assertRaises(ValueError):
            build_tier_a_query(0x00, 0x5A)
        with self.assertRaises(ValueError):
            build_tier_a_query(0x00, 0x0B)
        with self.assertRaises(ValueError):
            build_tier_a_query(0x06, 0x01, payload=b"\x01")
        with self.assertRaises(ValueError):
            build_tier_a_query(0x09, 0x2C, dst=0x0E, payload=bytes.fromhex("deadbeef"))
        with self.assertRaises(ValueError):
            build_tier_a_query(0x00, 0x01, dst=0x99)

    def test_unapproved_tier_a_payload_or_type_is_stop(self) -> None:
        cases = [
            "[0.000] TX 2a->06 seq=0x5300 t=0x40 0x06/0x01 [4B] deadbeef",
            "[0.000] TX 2a->06 seq=0x5300 t=0x42 0x06/0x01 [0B] ",
            "[0.000] TX 2a->06 seq=0x5300 t=0x40 0x09/0x2c [4B] deadbeef",
            "[0.000] TX 2a->0e seq=0x5300 t=0x40 0x09/0x2c [0B] ",
            "[0.000] TX 2a->99 seq=0x5300 t=0x40 0x06/0x01 [0B] ",
        ]
        for text in cases:
            d = analyze_replay_text(text).to_dict()
            self.assertTrue(d["stop"]["triggered"], text)
            self.assertFalse(d["tx_audit"]["safe"], text)
            self.assertTrue(d["tx_audit"]["writes_detected"], text)
            self.assertEqual(len(d["tx_audit"]["unapproved_tx"]), 1, text)
            self.assertTrue(
                any(r.startswith("unapproved_tx:") for r in d["stop"]["reasons"]), text
            )

    def test_forbidden_write_tx_triggers_stop(self) -> None:
        text = "\n".join(
            [
                push_line(0.0, 1),
                "[1.000] TX 2a->06 seq=0x5300 t=0x40 0x06/0xf7 [0B] ",
                push_line(2.0, 1),
            ]
        )
        d = analyze_replay_text(text).to_dict()
        self.assertFalse(d["ok"])
        self.assertIn("forbidden_write_tx:06/f7", d["stop"]["reasons"])
        self.assertEqual(len(d["tx_audit"]["forbidden_tx"]), 1)

    def test_owner_gated_candidate_tx_is_unapproved_stop_no_double_count(self) -> None:
        text = "[0.000] TX 2a->06 seq=0x5300 t=0x40 0x06/0x79 [0B] "
        d = analyze_replay_text(text).to_dict()
        self.assertTrue(d["stop"]["triggered"])
        self.assertEqual(len(d["tx_audit"]["owner_gated_tx"]), 1)
        self.assertEqual(d["tx_audit"]["unclassified_tx"], [])
        self.assertIn("owner_gated_tx:06/79", d["stop"]["reasons"])
        self.assertTrue(d["tx_audit"]["writes_detected"])

    def test_unknown_tx_route_triggers_stop_and_counts_as_write_detected(self) -> None:
        text = "[0.000] TX 2a->06 seq=0x5300 t=0x40 0x06/0x99 [0B] "
        d = analyze_replay_text(text).to_dict()
        self.assertTrue(d["stop"]["triggered"])
        self.assertEqual(len(d["tx_audit"]["unclassified_tx"]), 1)
        self.assertIn("unclassified_tx:06/99", d["stop"]["reasons"])
        self.assertFalse(d["tx_audit"]["safe"])
        self.assertTrue(d["tx_audit"]["writes_detected"])

    def test_observed_legacy_extra_validated_and_00_0b_not_in_it(self) -> None:
        ok_line = "[0.000] TX 2a->0e seq=0x5002 t=0x40 0x00/0x00 [0B] "
        d_ok = analyze_replay_text(ok_line).to_dict()
        self.assertTrue(d_ok["ok"])
        self.assertEqual(d_ok["tx_audit"]["approved_read_only_tx_count"], 1)
        bad_line = "[0.000] TX 2a->0e seq=0x5002 t=0x40 0x00/0x00 [1B] 01"
        d_bad = analyze_replay_text(bad_line).to_dict()
        self.assertTrue(d_bad["stop"]["triggered"])
        self.assertEqual(len(d_bad["tx_audit"]["unapproved_tx"]), 1)


class LiveLogReplayTests(unittest.TestCase):
    def test_historical_01_probe_flags_mislabeled_00_0b_forbidden_tx(self) -> None:
        res = analyze_replay_file(FIXTURES / "01-probe.txt")
        d = res.to_dict()
        # Historical log contains a TX on forbidden 00/0b (old mislabeled date/time).
        self.assertFalse(d["ok"])
        self.assertTrue(d["stop"]["triggered"])
        self.assertIn("forbidden_write_tx:00/0b", d["stop"]["reasons"])
        self.assertFalse(d["tx_audit"]["safe"])
        self.assertTrue(d["tx_audit"]["writes_detected"])
        self.assertEqual(len(d["tx_audit"]["forbidden_tx"]), 1)
        self.assertEqual(d["tx_audit"]["forbidden_tx"][0]["route"], "00/0b")
        self.assertEqual(d["tx_audit"]["unapproved_tx"], [])
        self.assertEqual(d["tx_audit"]["unclassified_tx"], [])
        sp = d["status_pushes_06_1e"]
        self.assertEqual(sp["count"], 11)
        self.assertEqual(sp["passive_count"], 11)
        self.assertEqual(sp["poll_related_count"], 0)
        self.assertEqual(d["frames"]["tx"], 12)
        self.assertEqual(d["frames"]["rx"], 22)
        self.assertEqual(d["frames"]["rx_route_counts"]["06/01"], 1)
        self.assertEqual(d["frames"]["tx_route_counts"]["06/01"], 1)
        self.assertEqual(d["frames"]["rx_route_counts"]["06/27"], 1)
        self.assertEqual(d["frames"]["rx_route_counts"]["09/2c"], 2)
        self.assertTrue(d["timestamps"]["synthetic"])
        self.assertFalse(d["timing_estimate"]["reliable_for_wall_clock"])
        self.assertIsNone(d["timing_estimate"]["alert_probability_by_last_push"])
        self.assertEqual(d["malformed_frames"], 0)
        self.assertEqual(d["unknown_frames"], [])

    def test_live_02_sticks_replay_safe_and_tags_poll_related_pushes(self) -> None:
        res = analyze_replay_file(FIXTURES / "02-sticks.txt")
        d = res.to_dict()
        self.assertTrue(d["ok"])
        sp = d["status_pushes_06_1e"]
        self.assertEqual(sp["count"], 7)
        self.assertEqual(sp["poll_related_count"], 3)
        self.assertEqual(sp["passive_count"], 4)
        self.assertEqual(d["frames"]["tx"], 10)
        self.assertEqual(d["frames"]["rx"], 13)
        self.assertTrue(d["tx_audit"]["safe"])
        self.assertFalse(d["tx_audit"]["writes_detected"])
        self.assertEqual(d["tx_audit"]["forbidden_tx"], [])
        self.assertEqual(d["tx_audit"]["unapproved_tx"], [])
        self.assertEqual(d["stop"]["reasons"], [])

    def test_live_03_top_passive_replay_empty(self) -> None:
        res = analyze_replay_file(FIXTURES / "03-top-passive.txt")
        d = res.to_dict()
        self.assertTrue(d["ok"])
        self.assertEqual(d["frames"]["total"], 0)
        self.assertEqual(d["status_pushes_06_1e"]["count"], 0)
        self.assertIsNone(d["timing_estimate"])

    def test_external_live_logs_if_present_match_fixtures(self) -> None:
        if not LIVE_LOG_DIR.is_dir():
            self.skipTest("external live log directory not present")
        for name in ("01-probe.txt", "02-sticks.txt", "03-top-passive.txt"):
            external = LIVE_LOG_DIR / name
            if not external.is_file():
                continue
            fixture = FIXTURES / name
            self.assertEqual(external.read_bytes(), fixture.read_bytes())
            external_res = analyze_replay_file(external).to_dict()
            fixture_res = analyze_replay_file(fixture).to_dict()
            self.assertEqual(
                external_res["status_pushes_06_1e"]["count"],
                fixture_res["status_pushes_06_1e"]["count"],
            )
            self.assertEqual(external_res["stop"]["triggered"], fixture_res["stop"]["triggered"])


class RobustnessTests(unittest.TestCase):
    def test_unknown_valid_frame_counted_not_stop(self) -> None:
        text = "\n".join(
            [
                push_line(0.0, 1),
                "[0.500] RX 06->0a seq=0x0002 t=0x80 0x06/0x99 [1B] aa",
                push_line(1.0, 1),
            ]
        )
        d = analyze_replay_text(text).to_dict()
        self.assertTrue(d["ok"])
        self.assertEqual(len(d["unknown_frames"]), 1)
        self.assertEqual(d["unknown_frames"][0]["route"], "06/99")
        self.assertEqual(d["status_pushes_06_1e"]["count"], 2)
        self.assertEqual(d["status_pushes_06_1e"]["intervals_s"], [1.0])

    def test_noncanonical_061e_payload_not_counted_as_push(self) -> None:
        text = "\n".join(
            [
                push_line(0.0, 1),
                "[1.000] PUSH 06->0a seq=0x0001 t=0x20 0x06/0x1e [6B] 280a00006402",
            ]
        )
        d = analyze_replay_text(text).to_dict()
        self.assertTrue(d["ok"])
        sp = d["status_pushes_06_1e"]
        self.assertEqual(sp["count"], 1)
        self.assertEqual(len(sp["noncanonical_1e_payloads"]), 1)

    def test_061e_reply_type_not_counted_as_push(self) -> None:
        text = "[0.000] RX 06->2a seq=0x500b t=0xc0 0x06/0x1e [6B] 280a00006401"
        d = analyze_replay_text(text).to_dict()
        self.assertTrue(d["ok"])
        sp = d["status_pushes_06_1e"]
        self.assertEqual(sp["count"], 0)
        self.assertEqual(len(sp["other_06_1e_frames"]), 1)

    def test_061e_query_correlates_and_tags_push_as_poll_related(self) -> None:
        text = "\n".join(
            [
                "[0.000] TX 2a->06 seq=0x5306 t=0x40 0x06/0x1e [0B] ",
                "[0.100] RX 06->0a seq=0x0001 t=0x20 0x06/0x1e [6B] 280a00006401",
                "[10.000] RX 06->0a seq=0x0001 t=0x20 0x06/0x1e [6B] 280a00006401",
            ]
        )
        d = analyze_replay_text(text).to_dict()
        sp = d["status_pushes_06_1e"]
        self.assertEqual(sp["count"], 2)
        self.assertEqual(sp["poll_related_count"], 1)
        self.assertEqual(sp["passive_count"], 1)
        self.assertIsNotNone(d["timing_estimate"])
        self.assertEqual(sp["intervals_s"], [])
        self.assertEqual(sp["passive_timestamps_s"], [10.0])

    def test_raw_duml_bytes_parse_and_resync(self) -> None:
        p1 = encode(Frame(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, IDLE_PUSH_PAYLOAD))
        p2 = encode(Frame(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, IDLE_PUSH_PAYLOAD))
        res = analyze_replay_bytes(p1 + b"\x00\xff" + p2, source="raw-bytes")
        d = res.to_dict()
        self.assertTrue(d["parse_info"]["timestamps_are_synthetic"])
        self.assertEqual(d["status_pushes_06_1e"]["count"], 2)
        self.assertEqual(d["status_pushes_06_1e"]["intervals_s"], [1.0])
        self.assertGreaterEqual(d["malformed_frames"], 1)
        self.assertTrue(d["stop"]["triggered"])  # default max_malformed=0

    def test_raw_hex_text_file(self) -> None:
        raw = encode(Frame(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, IDLE_PUSH_PAYLOAD))
        res = analyze_replay_text(raw.hex() + "\n" + raw.hex().upper())
        d = res.to_dict()
        self.assertEqual(d["status_pushes_06_1e"]["count"], 2)
        self.assertTrue(d["parse_info"]["timestamps_are_synthetic"])

    def test_malformed_stop_threshold(self) -> None:
        p = encode(Frame(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, IDLE_PUSH_PAYLOAD))
        raw = b"\x55\x05\x00\x00\xff" + p
        strict = analyze_replay_bytes(raw).to_dict()
        relaxed = analyze_replay_bytes(raw, max_malformed=10).to_dict()
        self.assertTrue(strict["stop"]["triggered"])
        self.assertTrue(any(r.startswith("malformed_frames:") for r in strict["stop"]["reasons"]))
        self.assertFalse(relaxed["stop"]["triggered"])
        self.assertEqual(relaxed["status_pushes_06_1e"]["count"], 1)

    def test_stop_events(self) -> None:
        text = "\n".join(
            [
                push_line(0.0, 1),
                "[10.000] EVENT usb-drop",
                "[11.000] EVENT unexpected-beep",
            ]
        )
        d = analyze_replay_text(text).to_dict()
        self.assertTrue(d["stop"]["triggered"])
        self.assertIn("event:usb-drop", d["stop"]["reasons"])
        self.assertIn("event:unexpected-beep", d["stop"]["reasons"])
        self.assertEqual(len(d["events"]), 2)

    def test_malformed_raw_tx_line_triggers_stop(self) -> None:
        text = "=== bad TX 550d04332a0e0050400001ffff (2a->0e seq=0x5000 t=0x40 0x00/0x01 [0B] )"
        d = analyze_replay_text(text).to_dict()
        self.assertTrue(d["stop"]["triggered"])
        self.assertEqual(d["malformed_frames"], 1)

    def test_declared_payload_length_mismatch_is_malformed(self) -> None:
        text = "[0.000] RX 0e->2a seq=0x5000 t=0x80 0x00/0x01 [30B] 00"
        d = analyze_replay_text(text).to_dict()
        self.assertTrue(d["stop"]["triggered"])
        self.assertEqual(d["malformed_frames"], 1)
        self.assertTrue(any(r.startswith("malformed_frames:") for r in d["stop"]["reasons"]))


class SafeFileAccessTests(unittest.TestCase):
    def test_regular_file_reader_rejects_chardev_without_open(self) -> None:
        with mock.patch("builtins.open", side_effect=AssertionError("must not open")):
            with self.assertRaises(UnsafePathError):
                read_regular_file_bytes("/dev/null")
            with self.assertRaises(UnsafePathError):
                read_regular_file_bytes("/dev/zero")

    def test_fifo_and_symlink_to_chardev_rejected_without_open(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fifo = os.path.join(td, "a.fifo")
            os.mkfifo(fifo)
            link = os.path.join(td, "null.link")
            os.symlink("/dev/null", link)
            with mock.patch("builtins.open", side_effect=AssertionError("must not open")):
                with self.assertRaises(UnsafePathError):
                    read_regular_file_bytes(fifo)
                with self.assertRaises(UnsafePathError):
                    read_regular_file_bytes(link)

    def test_cli_offline_modes_do_not_open_files_or_devices(self) -> None:
        with mock.patch("builtins.open", side_effect=AssertionError("must not open")), \
             mock.patch("os.open", side_effect=AssertionError("must not open")), \
             mock.patch("pathlib.Path.read_bytes", side_effect=AssertionError("must not open")):
            for args in (
                ["--dry-run", "--json"],
                ["--list-policy", "--json"],
                ["--print-tier-a"],
            ):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = cli.main(args)
                self.assertEqual(rc, 0, args)

    def test_cli_rejects_device_and_fifo_replay_and_family_json_before_open(self) -> None:
        with mock.patch("builtins.open", side_effect=AssertionError("must not open")), \
             mock.patch("os.open", side_effect=AssertionError("must not open")), \
             mock.patch("pathlib.Path.read_bytes", side_effect=AssertionError("must not open")):
            for args in (
                ["--replay", "/dev/null"],
                ["--dry-run", "--replay", "/dev/null"],
                ["--dry-run", "--family-json", "/dev/null"],
                ["--list-policy", "--family-json", "/dev/null"],
            ):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    rc = cli.main(args)
                self.assertEqual(rc, 2, args)
                self.assertIn("rejected", err.getvalue().lower(), args)

    def test_cli_rejects_fifo_replay_without_open(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fifo = os.path.join(td, "a.fifo")
            os.mkfifo(fifo)
            with mock.patch("builtins.open", side_effect=AssertionError("must not open")), \
                 mock.patch("os.open", side_effect=AssertionError("must not open")):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    rc = cli.main(["--replay", fifo])
                self.assertEqual(rc, 2)
                self.assertIn("rejected", err.getvalue().lower())


class RecorderAndTermiosTests(unittest.TestCase):
    def test_timestamped_recorder_log_replays_as_wall_clock_reliable(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log = pathlib.Path(td) / "passive.log"
            events = pathlib.Path(td) / "events.txt"
            events.write_text("EVENT beep\n", encoding="utf-8")
            p1 = encode(Frame(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, IDLE_PUSH_PAYLOAD))
            p2 = encode(Frame(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, IDLE_PUSH_PAYLOAD))
            with DUMLLogRecorder(
                log, start_wall=2000.0, start_mono=0.0, event_path=events
            ) as rec:
                rec.record_bytes(p1, 0.0, 2000.0)
                rec.poll_event_file(1.0, 2001.0)
                rec.record_bytes(p2, 5.0, 2005.0)
                with open(events, "a", encoding="utf-8") as fh:
                    fh.write("EVENT auto-off\n")
                rec.poll_event_file(6.0, 2006.0)
            text = log.read_text(encoding="utf-8")
            self.assertIn("mono=0.000000", text)
            self.assertIn("wall=1970-01-01T00:33:20", text)  # epoch 2000 = 00:33:20 UTC
            self.assertIn("EVENT beep", text)
            self.assertIn("EVENT auto-off", text)
            d = analyze_replay_file(log).to_dict()
            self.assertTrue(d["timestamps"]["complete_explicit"])
            self.assertFalse(d["timestamps"]["synthetic"])
            self.assertTrue(d["timing_estimate"]["reliable_for_wall_clock"])
            self.assertEqual(d["status_pushes_06_1e"]["count"], 2)
            self.assertEqual(d["status_pushes_06_1e"]["intervals_s"], [5.0])
            self.assertEqual([e["name"] for e in d["events"]], ["beep", "auto-off"])

    def test_recorder_malformed_chunk_logs_malformed_event(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log = pathlib.Path(td) / "passive.log"
            with DUMLLogRecorder(log, start_wall=0.0, start_mono=0.0) as rec:
                rec.record_bytes(b"\x55\x05\x00\x00\xff", 0.0, 0.0)
            d = analyze_replay_file(log).to_dict()
            self.assertIn("event:malformed", d["stop"]["reasons"])

    def test_termios_saved_and_restored(self) -> None:
        saved = ["saved-attrs"]
        with mock.patch("termios.tcgetattr", return_value=saved) as get, \
             mock.patch("tty.setraw") as setraw:
            got = cli._configure_raw_tty(7)
        self.assertEqual(got, saved)
        get.assert_called_once_with(7)
        setraw.assert_called_once_with(7)
        with mock.patch("termios.tcsetattr") as setattr_:
            cli._restore_tty(7, saved)
        setattr_.assert_called_once()
        args = setattr_.call_args[0]
        self.assertEqual(args[0], 7)
        self.assertEqual(args[2], saved)

    def test_passive_serial_uses_ordonly_logs_timestamps_and_restores_tty(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log = pathlib.Path(td) / "passive.log"
            events = pathlib.Path(td) / "events.txt"
            events.write_text("", encoding="utf-8")
            p1 = encode(Frame(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, IDLE_PUSH_PAYLOAD))
            p2 = encode(Frame(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, IDLE_PUSH_PAYLOAD))
            state = {"reads": 0, "t": 0.0, "open_flags": None}

            def fake_monotonic() -> float:
                if state["reads"] >= 2:
                    return 20.0
                return state["t"]

            def fake_open(path: str, flags: int, *args, **kwargs) -> int:
                state["open_flags"] = flags
                return 99

            def fake_read(fd: int, n: int) -> bytes:
                state["reads"] += 1
                if state["reads"] == 1:
                    state["t"] = 5.0
                    return p1
                state["t"] = 10.0
                return p2

            saved_attrs = ["saved"]
            with mock.patch.object(cli.os, "open", side_effect=fake_open) as open_mock, \
                 mock.patch.object(cli.os, "read", side_effect=fake_read) as read_mock, \
                 mock.patch.object(cli.os, "close") as close_mock, \
                 mock.patch.object(cli.select, "select", return_value=([99], [], [])) as sel_mock, \
                 mock.patch.object(cli.time, "monotonic", side_effect=fake_monotonic), \
                 mock.patch.object(cli.time, "time", return_value=2000.0), \
                 mock.patch.object(cli, "_configure_raw_tty", return_value=saved_attrs) as cfg_mock, \
                 mock.patch.object(cli, "_restore_tty") as restore_mock:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = cli.run_passive_readonly(
                        "/dev/fake-no-open",
                        15.0,
                        FamilyTimingModel(),
                        1.0,
                        0,
                        False,
                        log_path=str(log),
                        events_path=str(events),
                    )
            self.assertEqual(rc, 0, buf.getvalue())
            open_mock.assert_called_once()
            flags = state["open_flags"]
            self.assertEqual(flags & os.O_ACCMODE, os.O_RDONLY)
            self.assertEqual(flags & os.O_RDWR, 0)
            self.assertGreaterEqual(read_mock.call_count, 2)
            cfg_mock.assert_called_once_with(99)
            restore_mock.assert_called_once_with(99, saved_attrs)
            close_mock.assert_called_once_with(99)
            d = analyze_replay_file(log).to_dict()
            self.assertTrue(d["timestamps"]["complete_explicit"])
            self.assertFalse(d["timestamps"]["synthetic"])
            self.assertTrue(d["timing_estimate"]["reliable_for_wall_clock"])
            self.assertEqual(d["status_pushes_06_1e"]["count"], 2)
            self.assertEqual(d["status_pushes_06_1e"]["intervals_s"], [5.0])


class CliAndStaticSafetyTests(unittest.TestCase):
    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-B", str(CLI), *args],
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_cli_dry_run_no_hardware(self) -> None:
        cp = self._run_cli("--dry-run", "--json")
        self.assertEqual(cp.returncode, 0, cp.stderr)
        data = json.loads(cp.stdout)
        self.assertTrue(data["dry_run"])
        self.assertFalse(data["would_send_tx"])
        self.assertIn("00/0b", data["policy"]["forbidden_owner_gated_writes"])
        self.assertIn("06/1e", data["policy"]["allowed_read_only_tier_a"])

    def test_cli_replay_json_and_01_historical_stop(self) -> None:
        cp = self._run_cli("--replay", str(FIXTURES / "02-sticks.txt"), "--json")
        self.assertEqual(cp.returncode, 0, cp.stderr)
        data = json.loads(cp.stdout)
        self.assertEqual(data["status_pushes_06_1e"]["count"], 7)
        self.assertTrue(data["tx_audit"]["safe"])
        self.assertFalse(data["dry_run"])
        cp2 = self._run_cli("--replay", str(FIXTURES / "02-sticks.txt"), "--dry-run", "--json")
        self.assertEqual(cp2.returncode, 0, cp2.stderr)
        self.assertTrue(json.loads(cp2.stdout)["dry_run"])
        cp3 = self._run_cli("--replay", str(FIXTURES / "01-probe.txt"), "--json")
        self.assertEqual(cp3.returncode, 2, cp3.stderr)
        d3 = json.loads(cp3.stdout)
        self.assertTrue(d3["stop"]["triggered"])
        self.assertIn("forbidden_write_tx:00/0b", d3["stop"]["reasons"])

    def test_cli_replay_text_output(self) -> None:
        cp = self._run_cli("--replay", str(FIXTURES / "02-sticks.txt"))
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertIn("HYPOTHESIS", cp.stdout)
        self.assertIn("TX audit: safe=True writes_detected=False", cp.stdout)
        self.assertIn("stop triggered=False", cp.stdout)
        self.assertIn("06/1e status pushes", cp.stdout)

    def test_cli_stop_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log = pathlib.Path(td) / "bad.txt"
            log.write_text(
                "[0.000] TX 2a->06 seq=0x5300 t=0x40 0x06/0xf7 [0B] \n", encoding="utf-8"
            )
            cp = self._run_cli("--replay", str(log), "--json")
            self.assertEqual(cp.returncode, 2, cp.stderr)
            data = json.loads(cp.stdout)
            self.assertTrue(data["stop"]["triggered"])
            self.assertTrue(data["tx_audit"]["writes_detected"])

    def test_cli_passive_guards_validated_before_early_branches(self) -> None:
        cp = self._run_cli("--passive-serial", "/dev/null")
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("--yes-passive-readonly", cp.stderr)
        cp2 = self._run_cli("--passive-serial", "/dev/null", "--list-policy")
        self.assertNotEqual(cp2.returncode, 0)
        self.assertIn("--yes-passive-readonly", cp2.stderr)
        cp3 = self._run_cli("--passive-serial", "/dev/null", "--yes-passive-readonly")
        self.assertNotEqual(cp3.returncode, 0)
        self.assertIn("--passive-log", cp3.stderr)
        cp4 = self._run_cli("--yes-passive-readonly", "--dry-run")
        self.assertNotEqual(cp4.returncode, 0)
        self.assertIn("only valid together", cp4.stderr)

    def test_cli_passive_dry_run_never_opens_or_writes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log_path = pathlib.Path(td) / "should-not-exist.log"
            with mock.patch("builtins.open", side_effect=AssertionError("must not open")), \
                 mock.patch("os.open", side_effect=AssertionError("must not open")):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = cli.main(
                        [
                            "--passive-serial",
                            "/dev/fake-no-open",
                            "--yes-passive-readonly",
                            "--passive-log",
                            str(log_path),
                            "--dry-run",
                        ]
                    )
            self.assertEqual(rc, 0)
            self.assertIn("DRY RUN", buf.getvalue())
            self.assertFalse(log_path.exists())

    def test_cli_list_policy_and_print_tier_a(self) -> None:
        cp = self._run_cli("--list-policy")
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertIn("00/0b", cp.stdout)
        self.assertIn("06/f7", cp.stdout)
        self.assertIn("06/1e", cp.stdout)
        cp2 = self._run_cli("--print-tier-a")
        self.assertEqual(cp2.returncode, 0, cp2.stderr)
        self.assertIn("06/01", cp2.stdout)
        self.assertIn("09/2c", cp2.stdout)

    def test_ast_no_write_or_hardware_imports(self) -> None:
        core_src = (_TOOL_DIR / "core.py").read_text(encoding="utf-8")
        cli_src = CLI.read_text(encoding="utf-8")
        for label, src in (("core", core_src), ("cli", cli_src)):
            tree = ast.parse(src)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(
                            alias.name.split(".")[0],
                            {"serial", "usb", "pyusb"},
                            f"{label} must not import hardware modules",
                        )
                if isinstance(node, ast.ImportFrom):
                    self.assertNotIn(
                        (node.module or "").split(".")[0],
                        {"serial", "usb", "pyusb"},
                        f"{label} must not import hardware modules",
                    )
                if isinstance(node, ast.Attribute):
                    self.assertNotEqual(node.attr, "O_RDWR", f"{label} must not use O_RDWR")
                if isinstance(node, ast.Call):
                    func = node.func
                    if isinstance(func, ast.Attribute):
                        if isinstance(func.value, ast.Name) and func.value.id == "os":
                            self.assertNotEqual(func.attr, "write", f"{label} must not call os.write")
        # The single OS open in CLI must be the guarded O_RDONLY passive reader.
        cli_tree = ast.parse(cli_src)
        os_open_calls = [
            n for n in ast.walk(cli_tree)
            if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and isinstance(n.func.value, ast.Name)
            and n.func.value.id == "os"
            and n.func.attr == "open"
        ]
        self.assertEqual(len(os_open_calls), 1)
        call_src = ast.unparse(os_open_calls[0])
        self.assertIn("os.O_RDONLY", call_src)
        self.assertNotIn("O_RDWR", call_src)
        self.assertNotIn("/dev/ttyACM", core_src)
        self.assertNotIn("/dev/ttyACM", cli_src)


if __name__ == "__main__":
    unittest.main()
