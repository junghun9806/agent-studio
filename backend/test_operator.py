"""Route confirmation tests. The message CLI is always mocked."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from .operator import main
from .runtime import Runtime, write
from .service import Service


class OperatorTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "studio.db"
        Service(self.db)
        rt = Runtime(self.db)
        write(rt.active, {"generation":"test", "design_sha256":"digest"})
        rt.folder().mkdir()
        self.route = {"agent":"writer", "channel":"telegram", "account":"example", "recipient":"123"}
        self.policy = rt.root / "policy.json"
        write(self.policy, {"design_sha256":"digest", "outbound":[self.route]})
        write(rt.folder() / "channel-plan.json", {"outbound":[dict(self.route, approved=True)]})
        rt.store({"id":"a"*32, "status":"succeeded", "deployment":"test", "path":["writer"],
                  "steps":[{"agent":"writer","output":"sample"}]})

    def deliver(self, answer):
        args = ["operator", "--db", str(self.db), "send-result", "a"*32, "0"]
        with patch("sys.argv",args), patch("builtins.input",return_value=answer), \
                patch.dict(os.environ, {"STUDIO_OPENCLAW_ENABLED":"1", "STUDIO_OPENCLAW_POLICY":str(self.policy)}), \
                patch("backend.operator.binary",return_value="/fake/openclaw"), \
                patch("backend.operator.subprocess.call",return_value=0) as launch, \
                patch("os.umask"), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            try:
                main()
            except SystemExit as exc:
                self.assertNotEqual(exc.code,0)
            return launch.call_args

    def test_skipped_final_agent_cannot_send_another_agents_output(self):
        rt = Runtime(self.db)
        job = rt.job("a"*32)
        job["steps"][-1]["agent"] = "other"
        rt.store(job)
        self.assertIsNone(self.deliver("123"))

    def test_only_exact_recipient_and_current_approval(self):
        self.assertIsNone(self.deliver("different"))
        sent = self.deliver("123")
        self.assertIn("--target=123", sent.args[0])
        self.assertIn("--message=sample", sent.args[0])
        self.policy.unlink()
        self.assertIsNone(self.deliver("123"))
        write(self.policy, {"design_sha256":"other", "outbound":[self.route]})
        self.assertIsNone(self.deliver("123"))
