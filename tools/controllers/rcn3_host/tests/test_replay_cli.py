"""Offline fixture replay and CLI tests (no hardware access)."""

import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

CONTROLLERS = Path(__file__).resolve().parents[2]
if str(CONTROLLERS) not in sys.path:
    sys.path.insert(0, str(CONTROLLERS))

from rcn3_host import cli  # noqa: E402
from rcn3_host.replay import (  # noqa: E402
    parse_fixture_text,
    replay_file,
    replay_text,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class FixtureReplayTests(unittest.TestCase):
    def test_live_fixture_from_logs(self):
        result = replay_file(FIXTURES / "live_wire_20261225.txt")
        self.assertEqual(len(result.events), 6)
        self.assertEqual(len(result.messages), 6)
        self.assertEqual(result.stats.frames, 6)
        self.assertEqual(result.stats.crc_errors, 0)
        self.assertEqual(result.stats.framing_errors, 0)
        self.assertEqual(result.trailing, b"")
        routes = [m.route for m in result.messages]
        self.assertEqual(routes, [
            (6, 1), (6, 0x27), (6, 0x27), (6, 1), (6, 0x1E), (0, 1),
        ])
        variants = [m.variant for m in result.messages]
        self.assertEqual(variants, [
            "live_25B_sparrow2",
            "live_45B_unknown_layout",
            "live_45B_unknown_layout",
            "live_25B_sparrow2",
            "live_6B_status_push",
            "version_reply_30B",
        ])
        m0 = result.messages[0]
        self.assertEqual((m0.source, m0.target), (0x0E, 0x2A))
        self.assertEqual(len(m0.payload), 25)
        m2 = result.messages[2]
        self.assertEqual((m2.source, m2.target), (0x0E, 0x2A))
        self.assertEqual(len(m2.payload), 45)

    def test_resync_fixture(self):
        result = replay_file(FIXTURES / "resync_wire.txt")
        self.assertEqual(len(result.messages), 2)
        self.assertEqual([m.route for m in result.messages], [(6, 1), (6, 0x1E)])
        self.assertEqual(result.stats.crc_errors, 1)
        self.assertGreater(result.stats.garbage_bytes, 0)
        self.assertGreaterEqual(result.stats.resync_events, 2)
        self.assertEqual(result.trailing, b"")

    def test_public_claim_fixture(self):
        result = replay_file(FIXTURES / "public_claim_layout_wire.txt")
        self.assertEqual(len(result.messages), 3)
        self.assertEqual(
            [m.variant for m in result.messages],
            ["public_38B_claim", "public_58B_claim", "public_19B_status_claim"],
        )
        cands = {c.name: c.value for c in result.messages[0].candidates}
        self.assertEqual(cands, {
            "axis0": 1024,
            "axis1": 1684,
            "axis2": 364,
            "axis3": 1024,
            "axis4": 1200,
        })

    def test_log_style_fixture(self):
        result = replay_file(FIXTURES / "log_style_rx.txt")
        self.assertEqual(len(result.messages), 7)
        self.assertEqual(result.stats.frames, 7)
        self.assertEqual(result.stats.crc_errors, 0)
        kinds = [(m.route, m.variant) for m in result.messages]
        self.assertIn(((6, 1), "live_25B_sparrow2"), kinds)
        self.assertIn(((6, 0x27), "live_45B_unknown_layout"), kinds)
        self.assertIn(((6, 0x1E), "live_6B_status_push"), kinds)
        self.assertIn(((6, 1), "request_frame"), kinds)  # TX request retained

    def test_invalid_payload_length_rejected(self):
        text = "  RX 06->2a seq=0x1 t=0x80 0x06/0x01 [25B] 0000\n"
        with self.assertRaises(ValueError):
            parse_fixture_text(text)

    def test_replay_text_plain_hex(self):
        r = replay_text("550d04332a06005340060138e5\n")
        self.assertEqual(len(r.messages), 1)
        self.assertEqual(r.messages[0].route, (6, 1))


class CliTests(unittest.TestCase):
    def _run(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.run(argv)
        return code, out.getvalue(), err.getvalue()

    def test_cli_replay_dry_run_json(self):
        code, out, err = self._run([
            "--replay", str(FIXTURES / "live_wire_20261225.txt"),
            "--dry-run", "--json",
        ])
        self.assertEqual(code, 0)
        self.assertIn("OWNER-GATE", err)
        data = json.loads(out)
        self.assertTrue(data["offline_only"])
        self.assertFalse(data["backend_opened"])
        self.assertTrue(data["dry_run"])
        self.assertEqual(len(data["replay"]["messages"]), 6)
        self.assertEqual(len(data["joystick_steps"]), 6)
        self.assertTrue(data["joystick_final"]["neutral"])
        self.assertTrue(data["joystick_final"]["timed_out"])

    def test_cli_public_opt_in_exposes_active_state_and_timeout(self):
        code, out, err = self._run([
            "--replay", str(FIXTURES / "public_claim_layout_wire.txt"),
            "--dry-run", "--json", "--allow-unverified-public-mapping",
        ])
        self.assertEqual(code, 0)
        self.assertIn("OWNER-GATE", err)
        data = json.loads(out)
        self.assertEqual(len(data["joystick_steps"]), 3)
        self.assertTrue(data["joystick_steps"][0]["applied_to_joystick"])
        self.assertTrue(data["joystick_steps"][1]["applied_to_joystick"])
        self.assertFalse(data["joystick_steps"][2]["applied_to_joystick"])
        active = data["joystick_active"]
        self.assertFalse(active["neutral"])
        self.assertEqual(active["axes"]["left_y"], 32767)
        self.assertEqual(active["axes"]["right_x"], -32767)
        self.assertEqual(active["mode"], 1)
        self.assertEqual(active["buttons"], 2)
        # Explicit timeout demonstration remains neutral.
        self.assertTrue(data["joystick_final"]["neutral"])
        self.assertTrue(data["joystick_final"]["timed_out"])

    def test_cli_public_without_opt_in_stays_neutral(self):
        code, out, err = self._run([
            "--replay", str(FIXTURES / "public_claim_layout_wire.txt"),
            "--dry-run", "--json",
        ])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertTrue(all(not s["applied_to_joystick"]
                            for s in data["joystick_steps"]))
        self.assertTrue(data["joystick_active"]["neutral"])
        self.assertEqual(data["joystick_active"]["axes_raw"], [0] * 6)
        self.assertTrue(data["joystick_final"]["neutral"])

    def test_cli_public_opt_in_text_output(self):
        code, out, err = self._run([
            "--replay", str(FIXTURES / "public_claim_layout_wire.txt"),
            "--dry-run", "--allow-unverified-public-mapping",
        ])
        self.assertEqual(code, 0)
        self.assertIn("applied=True", out)
        self.assertIn("virtual joystick active-before-timeout: neutral=False", out)
        self.assertIn("final_neutral=True", out)

    def test_cli_emit_polls_exact_t2(self):
        code, out, err = self._run(["--emit-polls", "--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("550d04332a06005340060138e5", out)
        self.assertIn("550d04332a06015340062748aa", out)
        self.assertIn("OWNER-GATE", err)
        self.assertIn("never opens a serial port", err)

    def test_cli_replay_text_output_and_timeout_warning(self):
        code, out, err = self._run([
            "--replay", str(FIXTURES / "log_style_rx.txt"),
            "--dry-run",
        ])
        self.assertEqual(code, 0)
        self.assertIn("replayed 7 events", out)
        self.assertIn("final_neutral=True", out)
        self.assertIn("final_timed_out=True", out)
        self.assertIn("OWNER-GATE", err)

    def test_cli_requires_action(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            with self.assertRaises(SystemExit) as ctx:
                cli.run([])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
