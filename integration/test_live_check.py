"""Verify the live-check harness itself without contacting a provider."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class CheckHarnessTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.cli = self.folder / "openclaw"
        shutil.copyfile(Path(__file__).with_name("fake_openclaw.py"), self.cli)
        self.cli.chmod(0o700)

    def check_cli(self, mode):
        check = Path(__file__).resolve().parents[1] / "scripts/check-openclaw.py"
        return subprocess.run([sys.executable, str(check), "--model", "openai/studio-test", mode],
                              env={**os.environ, "STUDIO_OPENCLAW_BIN": str(self.cli)},
                              timeout=30, text=True, capture_output=True)

    def test_config_only_does_not_start_gateway(self):
        result = self.check_cli("--config-only")
        self.assertEqual(result.returncode, 0, result.stderr)
        events = (self.folder / "events.jsonl").read_text().splitlines()
        self.assertEqual([json.loads(row)["command"] for row in events], ["config validate"])

    def test_unrelated_responses_are_rejected_and_gateway_stops(self):
        result = self.check_cli("--live")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unexpected handoff", result.stderr)
        self.assertFalse((self.folder / "gateway.pid").exists())

    def test_correct_handoffs(self):
        (self.folder / "control.json").write_text('{"handoff_fixture": true}')
        result = self.check_cli("--live")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("handoff verified"), 3)
        self.assertFalse((self.folder / "gateway.pid").exists())
