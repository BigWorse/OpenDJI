"""Offline unit tests for the RC-N3 idle-beep meter (no hardware, stdlib only)."""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

_HERE = pathlib.Path(__file__).resolve()
_TOOL_DIR = _HERE.parents[1]
_CONTROLLERS_DIR = _HERE.parents[2]
_REPO_ROOT = _HERE.parents[4]
for _p in (_CONTROLLERS_DIR, _REPO_ROOT / "tools" / "duml"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from rcn3_idle.core import (  # noqa: E402
    FORBIDDEN_OWNER_GATED_WRITES,
    IDLE_PUSH_PAYLOAD,
    OBSERVED_LIVE_READ_ONLY_EXTRA,
    SAFE_READ_ONLY_TIER_A,
    FamilyTimingModel,
    analyze_replay_bytes,
    analyze_replay_file,
    analyze_replay_text,
    build_tier_a_query,
    classify_route,
    default_policy_report,
)
from duml.frame import Frame, decode, encode  # noqa: E402

CLI = _TOOL_DIR / "rcn3_idle_probe.py"
FIXTURES = _HERE.parent / "fixtures"
LIVE_LOG_DIR = pathlib.Path("/home/lenny/.opendji-safe/rc-n3-live-20261225/logs")


def push_line(ts: float, seq: int = 0x0001) -> str:
    return (
        f"[{ts:.3f}] PUSH 06->0a seq={seq:#06x} t=0x20 "
        f"0x06/0x1e [6B] {IDLE_PUSH_PAYLOAD.hex()}"
    )


class IntervalAndTimestampTests(unittest.TestCase):
    def test_interval_calculation_and_relative_timestamps(self) -> None:
        text = "\n".join(
            [
                push_line(100.0, 1),
                push_line(101.5, 1),
                push_line(103.0, 1),
            ]
        )
        res = analyze_replay_text(text, source="synthetic-timestamped")
        d = res.to_dict()
        self.assertTrue(d["ok"])
        self.assertFalse(d["parse_info"]["timestamps_are_synthetic"])
        self.assertEqual(d["idle_pushes"]["count"], 3)
        self.assertEqual(d["idle_pushes"]["timestamps_s"], [0.0, 1.5, 3.0])
        self.assertEqual(d["idle_pushes"]["intervals_s"], [1.5, 1.5])
        self.assertEqual(d["idle_pushes"]["min_interval_s"], 1.5)
        self.assertEqual(d["idle_pushes"]["max_interval_s"], 1.5)
        self.assertEqual(d["idle_pushes"]["mean_interval_s"], 1.5)
        self.assertEqual(d["idle_pushes"]["median_interval_s"], 1.5)
        te = d["timing_estimate"]
        self.assertIsNotNone(te)
        self.assertTrue(te["reliable_for_wall_clock"])
        self.assertAlmostEqual(te["elapsed_at_last_push_s"], 3.0, places=6)
        self.assertEqual(te["confidence"], "HYPOTHESIS")

    def test_untimestamped_log_is_marked_synthetic(self) -> None:
        text = "\n".join([push_line_raw() for _ in range(3)])
        res = analyze_replay_text(text, source="untimestamped", synthetic_step=2.0)
        d = res.to_dict()
        self.assertTrue(d["parse_info"]["timestamps_are_synthetic"])
        self.assertTrue(d["idle_pushes"]["timestamps_synthetic"])
        self.assertEqual(d["idle_pushes"]["timestamps_s"], [0.0, 2.0, 4.0])
        self.assertEqual(d["idle_pushes"]["intervals_s"], [2.0, 2.0])
        self.assertFalse(d["timing_estimate"]["reliable_for_wall_clock"])

    def test_other_timestamp_prefixes(self) -> None:
        line = (
            "RX 06->0a seq=0x0001 t=0x20 0x06/0x1e [6B] "
            "280a00006401"
        )
        text = f"@0.5 {line}\nt=2.0 {line}\n3.5 {line}"
        res = analyze_replay_text(text)
        d = res.to_dict()
        self.assertEqual(d["idle_pushes"]["timestamps_s"], [0.0, 1.5, 3.0])
        self.assertEqual(d["idle_pushes"]["intervals_s"], [1.5, 1.5])


def push_line_raw() -> str:
    return "PUSH 06->0a seq=0x0001 t=0x20 0x06/0x1e [6B] 280a00006401"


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
        self.assertAlmostEqual(te["elapsed_at_last_push_s"], 300.0, places=6)
        self.assertAlmostEqual(te["alert_probability_by_last_push"], 0.5, places=6)
        self.assertAlmostEqual(te["remaining_to_alert_from_last_push_s"], 0.0, places=6)
        self.assertTrue(te["already_past_alert"])
        self.assertFalse(te["already_past_auto_off"])
        self.assertAlmostEqual(te["tail_silence_s"], 358.0, places=6)
        self.assertTrue(te["tail_silence_exceeds_auto_off_estimate"])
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
            (0x06, 0xF7),
            (0x00, 0x5A),
            (0x00, 0x45),
            (0x06, 0x48),
            (0x06, 0x24),
            (0x06, 0x03),
            (0x00, 0x07),
        ):
            self.assertIn(route, FORBIDDEN_OWNER_GATED_WRITES)
            self.assertEqual(classify_route(*route), "forbidden_owner_gated")
        policy = default_policy_report()
        for key in ("06/f7", "00/5a", "00/45", "06/48", "06/24"):
            self.assertIn(key, policy["forbidden_owner_gated_writes"])
        for key in ("00/01", "09/2c", "06/01", "06/27", "06/1e"):
            self.assertIn(key, policy["allowed_read_only_tier_a"])

    def test_build_tier_a_query_only_allows_tier_a(self) -> None:
        raw = build_tier_a_query(0x06, 0x01, dst=0x06, seq=0x5300)
        frame, used = decode(raw)
        self.assertEqual(used, len(raw))
        self.assertEqual(
            (frame.sender, frame.receiver, frame.seq, frame.cmd_type, frame.cmd_set, frame.cmd_id, frame.payload),
            (0x2A, 0x06, 0x5300, 0x40, 0x06, 0x01, b""),
        )
        with self.assertRaises(ValueError):
            build_tier_a_query(0x06, 0xF7)
        with self.assertRaises(ValueError):
            build_tier_a_query(0x00, 0x5A)
        with self.assertRaises(ValueError):
            build_tier_a_query(0x06, 0x01, payload=b"\x01")

    def test_forbidden_write_tx_triggers_stop(self) -> None:
        text = "\n".join(
            [
                push_line(0.0, 1),
                "[1.000] TX 2a->06 seq=0x5300 t=0x40 0x06/0xf7 [0B] ",
                push_line(2.0, 1),
            ]
        )
        res = analyze_replay_text(text)
        d = res.to_dict()
        self.assertFalse(d["ok"])
        self.assertTrue(d["stop"]["triggered"])
        self.assertFalse(d["tx_audit"]["safe"])
        self.assertTrue(d["tx_audit"]["writes_detected"])
        self.assertEqual(len(d["tx_audit"]["forbidden_tx"]), 1)
        self.assertEqual(d["tx_audit"]["forbidden_tx"][0]["route"], "06/f7")
        self.assertIn("forbidden_write_tx:06/f7", d["stop"]["reasons"])

    def test_owner_gated_candidate_tx_is_unapproved_stop(self) -> None:
        text = "[0.000] TX 2a->06 seq=0x5300 t=0x40 0x06/0x79 [0B] "
        d = analyze_replay_text(text).to_dict()
        self.assertTrue(d["stop"]["triggered"])
        self.assertEqual(len(d["tx_audit"]["owner_gated_tx"]), 1)
        self.assertIn("owner_gated_tx:06/79", d["stop"]["reasons"])

    def test_unknown_tx_route_triggers_stop(self) -> None:
        text = "[0.000] TX 2a->06 seq=0x5300 t=0x40 0x06/0x99 [0B] "
        d = analyze_replay_text(text).to_dict()
        self.assertTrue(d["stop"]["triggered"])
        self.assertEqual(len(d["tx_audit"]["unclassified_tx"]), 1)
        self.assertIn("unclassified_tx:06/99", d["stop"]["reasons"])


class LiveLogReplayTests(unittest.TestCase):
    def test_live_01_probe_replay_safe_and_parses_expected_routes(self) -> None:
        res = analyze_replay_file(FIXTURES / "01-probe.txt")
        d = res.to_dict()
        self.assertTrue(d["ok"])
        self.assertEqual(d["idle_pushes"]["count"], 11)
        self.assertEqual(d["frames"]["tx"], 12)
        self.assertEqual(d["frames"]["rx"], 22)
        self.assertEqual(d["frames"]["route_counts"]["06/01"], 2)
        self.assertEqual(d["frames"]["route_counts"]["06/27"], 2)
        self.assertEqual(d["frames"]["route_counts"]["09/2c"], 4)
        self.assertTrue(d["tx_audit"]["safe"])
        self.assertFalse(d["tx_audit"]["writes_detected"])
        self.assertEqual(d["tx_audit"]["forbidden_tx"], [])
        self.assertEqual(d["tx_audit"]["unclassified_tx"], [])
        self.assertTrue(d["idle_pushes"]["timestamps_synthetic"])
        self.assertFalse(d["timing_estimate"]["reliable_for_wall_clock"])
        self.assertEqual(d["malformed_frames"], 0)
        self.assertEqual(d["unknown_frames"], [])
        self.assertFalse(d["stop"]["triggered"])

    def test_live_02_sticks_replay_safe(self) -> None:
        res = analyze_replay_file(FIXTURES / "02-sticks.txt")
        d = res.to_dict()
        self.assertTrue(d["ok"])
        self.assertEqual(d["idle_pushes"]["count"], 7)
        self.assertEqual(d["frames"]["tx"], 10)
        self.assertEqual(d["frames"]["rx"], 13)
        self.assertTrue(d["tx_audit"]["safe"])
        self.assertFalse(d["tx_audit"]["writes_detected"])
        self.assertEqual(d["tx_audit"]["forbidden_tx"], [])
        self.assertEqual(d["stop"]["reasons"], [])

    def test_live_03_top_passive_replay_empty(self) -> None:
        res = analyze_replay_file(FIXTURES / "03-top-passive.txt")
        d = res.to_dict()
        self.assertTrue(d["ok"])
        self.assertEqual(d["frames"]["total"], 0)
        self.assertEqual(d["idle_pushes"]["count"], 0)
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
            self.assertEqual(external_res["idle_pushes"]["count"], fixture_res["idle_pushes"]["count"])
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
        self.assertEqual(d["idle_pushes"]["count"], 2)
        self.assertEqual(d["idle_pushes"]["intervals_s"], [1.0])

    def test_noncanonical_061e_payload_not_counted_as_push(self) -> None:
        text = "\n".join(
            [
                push_line(0.0, 1),
                "[1.000] PUSH 06->0a seq=0x0001 t=0x20 0x06/0x1e [6B] 280a00006402",
            ]
        )
        d = analyze_replay_text(text).to_dict()
        self.assertTrue(d["ok"])
        self.assertEqual(d["idle_pushes"]["count"], 1)
        self.assertEqual(len(d["idle_pushes"]["noncanonical_1e_payloads"]), 1)

    def test_raw_duml_bytes_parse_and_resync(self) -> None:
        p1 = encode(Frame(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, IDLE_PUSH_PAYLOAD))
        p2 = encode(Frame(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, IDLE_PUSH_PAYLOAD))
        res = analyze_replay_bytes(p1 + b"\x00\xff" + p2, source="raw-bytes")
        d = res.to_dict()
        self.assertTrue(d["parse_info"]["timestamps_are_synthetic"])
        self.assertEqual(d["idle_pushes"]["count"], 2)
        self.assertEqual(d["idle_pushes"]["intervals_s"], [1.0])
        self.assertGreaterEqual(d["malformed_frames"], 1)
        self.assertTrue(d["stop"]["triggered"])  # default max_malformed=0

    def test_raw_hex_text_file(self) -> None:
        raw = encode(Frame(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, IDLE_PUSH_PAYLOAD))
        res = analyze_replay_text(raw.hex() + "\n" + raw.hex().upper())
        d = res.to_dict()
        self.assertEqual(d["idle_pushes"]["count"], 2)
        self.assertTrue(d["parse_info"]["timestamps_are_synthetic"])

    def test_malformed_stop_threshold(self) -> None:
        p = encode(Frame(0x06, 0x0A, 0x0001, 0x20, 0x06, 0x1E, IDLE_PUSH_PAYLOAD))
        raw = b"\x55\x05\x00\x00\xff" + p
        strict = analyze_replay_bytes(raw).to_dict()
        relaxed = analyze_replay_bytes(raw, max_malformed=10).to_dict()
        self.assertTrue(strict["stop"]["triggered"])
        self.assertTrue(any(r.startswith("malformed_frames:") for r in strict["stop"]["reasons"]))
        self.assertFalse(relaxed["stop"]["triggered"])
        self.assertEqual(relaxed["idle_pushes"]["count"], 1)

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


class CliAndSafetyTests(unittest.TestCase):
    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_cli_dry_run_no_hardware(self) -> None:
        cp = self._run_cli("--dry-run", "--json")
        self.assertEqual(cp.returncode, 0, cp.stderr)
        data = json.loads(cp.stdout)
        self.assertTrue(data["dry_run"])
        self.assertFalse(data["hardware_opened"])
        self.assertFalse(data["would_send_tx"])
        self.assertIn("06/f7", data["policy"]["forbidden_owner_gated_writes"])
        self.assertIn("06/1e", data["policy"]["allowed_read_only_tier_a"])

    def test_cli_replay_json_and_dry_run_flag(self) -> None:
        cp = self._run_cli("--replay", str(FIXTURES / "01-probe.txt"), "--json")
        self.assertEqual(cp.returncode, 0, cp.stderr)
        data = json.loads(cp.stdout)
        self.assertEqual(data["idle_pushes"]["count"], 11)
        self.assertTrue(data["tx_audit"]["safe"])
        self.assertFalse(data["dry_run"])
        cp2 = self._run_cli("--replay", str(FIXTURES / "01-probe.txt"), "--dry-run", "--json")
        self.assertEqual(cp2.returncode, 0, cp2.stderr)
        self.assertTrue(json.loads(cp2.stdout)["dry_run"])

    def test_cli_replay_text_output(self) -> None:
        cp = self._run_cli("--replay", str(FIXTURES / "02-sticks.txt"))
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertIn("HYPOTHESIS", cp.stdout)
        self.assertIn("TX audit: safe=True writes_detected=False", cp.stdout)
        self.assertIn("stop triggered=False", cp.stdout)

    def test_cli_stop_exit_code(self) -> None:
        with tempfile.TemporaryDirectory(dir="/tmp/opencode") as td:
            log = pathlib.Path(td) / "bad.txt"
            log.write_text(
                "[0.000] TX 2a->06 seq=0x5300 t=0x40 0x06/0xf7 [0B] \n", encoding="utf-8"
            )
            cp = self._run_cli("--replay", str(log), "--json")
            self.assertEqual(cp.returncode, 2, cp.stderr)
            data = json.loads(cp.stdout)
            self.assertTrue(data["stop"]["triggered"])
            self.assertTrue(data["tx_audit"]["writes_detected"])

    def test_cli_passive_requires_explicit_flag_and_dry_run_never_opens(self) -> None:
        cp = self._run_cli("--passive-serial", "/dev/null")
        self.assertNotEqual(cp.returncode, 0)
        self.assertIn("--yes-passive-readonly", cp.stderr)
        cp2 = self._run_cli(
            "--passive-serial", "/dev/null", "--yes-passive-readonly", "--dry-run"
        )
        self.assertEqual(cp2.returncode, 0, cp2.stderr)
        self.assertIn("DRY RUN", cp2.stdout)
        self.assertIn("No serial device was opened", cp2.stdout)

    def test_cli_list_policy_and_print_tier_a(self) -> None:
        cp = self._run_cli("--list-policy")
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertIn("06/f7", cp.stdout)
        self.assertIn("06/1e", cp.stdout)
        cp2 = self._run_cli("--print-tier-a")
        self.assertEqual(cp2.returncode, 0, cp2.stderr)
        self.assertIn("06/01", cp2.stdout)
        self.assertIn("550d04332a0e", cp2.stdout)

    def test_static_no_write_or_automatic_serial_path(self) -> None:
        core_src = (_TOOL_DIR / "core.py").read_text(encoding="utf-8")
        cli_src = (CLI).read_text(encoding="utf-8")
        for src in (core_src, cli_src):
            self.assertNotIn("os.write", src)
            self.assertNotIn("O_RDWR", src)
            self.assertNotIn("serial.Serial", src)
            self.assertNotIn("/dev/ttyACM", src)
        # Only os.read is allowed in the guarded passive sketcher.
        self.assertIn("os.O_RDONLY", cli_src)
        self.assertIn("os.read", cli_src)
        self.assertNotIn("import serial", cli_src)
        self.assertNotIn("import usb", cli_src)
        self.assertNotIn("import pyusb", cli_src)


if __name__ == "__main__":
    unittest.main()
