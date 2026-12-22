"""Exercise CLI pipes without a Gateway, credentials or model calls."""
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from .openclaw_cli import RuntimeErrorResponse, execute


class CliPipeTests(unittest.TestCase):
    def run_stub(self, code, **options):
        with TemporaryDirectory() as folder, patch("backend.openclaw_cli.binary", return_value=sys.executable), \
                patch("backend.openclaw_cli.environment", return_value={}):
            return execute(Path(folder), "-c", code, **options)

    def test_slow_reader_consumes_whole_input_after_multiple_polls(self):
        message = "작업\n" * 40000
        polls = []
        result = self.run_stub("""
import hashlib, json, sys, time
time.sleep(.65)
data = sys.stdin.buffer.read()
print(json.dumps({"digest": hashlib.sha256(data).hexdigest()}))
""", text=message, timeout=5, cancel=lambda: polls.append(1))
        self.assertGreaterEqual(len(polls), 3)
        self.assertEqual(result["digest"], sha256(message.encode()).hexdigest())

    def test_cancel_while_input_is_blocked(self):
        checks = iter([False, True])
        with self.assertRaises(RuntimeErrorResponse) as caught:
            self.run_stub("import time; time.sleep(10)", text="x"*250000, timeout=4,
                          cancel=lambda: next(checks))
        self.assertEqual(caught.exception.status, 409)

    def test_real_timeout_is_preserved(self):
        with self.assertRaises(RuntimeErrorResponse) as caught:
            self.run_stub("import time; time.sleep(10)", text="x"*250000, timeout=.35,
                          cancel=lambda: False)
        self.assertEqual(caught.exception.status, 504)

    def test_agent_profile_error_does_not_expose_stderr(self):
        with TemporaryDirectory() as folder, patch("backend.openclaw_cli.binary",return_value=sys.executable), \
                patch("backend.openclaw_cli.environment",return_value={}):
            (Path(folder)/"agent").write_text("import sys\nsys.exit('No credentials found for profile private-id')\n")
            with self.assertRaises(RuntimeErrorResponse) as caught:
                execute(Path(folder),"agent")
        self.assertEqual(caught.exception.status,401)
        self.assertNotIn("private-id",str(caught.exception))
