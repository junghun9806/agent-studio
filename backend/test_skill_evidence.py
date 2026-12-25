"""Mock runtime envelopes only. Neither transport contacts a live service."""
import json
import unittest
from unittest.mock import patch

from . import openclaw_cli, test_streaming as wire
from .skills import history


CLAIM = dict(event="skill_used", agent="editor", skill="chart", version="v1")
ROUTE = dict(kind="skill", agent="editor", skill="chart", version="v1")
DONE = b"data: [DONE]\n\n"


class SkillEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.stream = wire.StreamTests()
        self.addCleanup(self.stream.doCleanups)
        self.stream.setUp()

    def cli(self, meta):
        payload = {"text": json.dumps(CLAIM), "meta": {"skillEvidence": CLAIM}}
        with patch.object(openclaw_cli, "execute", return_value={
                "result": {"meta": meta, "payloads": [payload]}}):
            return openclaw_cli.turn(self.stream.folder, "editor", "question", "sid", lambda: False, 10)

    def test_cli_explicit_metadata_only(self):
        for bad in (None, json.dumps(CLAIM), dict(CLAIM, agent="other"), dict(CLAIM, extra=True),
                    dict(CLAIM, event="selected"), dict(CLAIM, skill=[])):
            self.assertNotIn("skill_evidence", self.cli({"skillEvidence": bad}))
        self.assertNotIn("skill_evidence", self.cli({}))
        result = self.cli({"agentMeta": {"skillEvidence": CLAIM}})
        self.assertEqual(history(ROUTE, result["skill_evidence"])["use"], "confirmed")
        stale = self.cli({"skill_evidence": dict(CLAIM, version="old")})
        self.assertEqual(history(ROUTE, stale["skill_evidence"])["use"], "unknown")

    def test_stream_metadata_must_agree_and_is_local_to_turn(self):
        text = wire.event({"choices": [{"delta": {"content": json.dumps(CLAIM),
                                                   "meta": {"skillEvidence": CLAIM}}}]})
        claim = wire.event({"meta": {"skill_evidence": CLAIM}})
        conflict = wire.event({"meta": {"skill_evidence": dict(CLAIM, version="v2")}})
        receive = self.stream.receive
        self.assertEqual(receive(claim + text + claim + DONE)["skill_evidence"], CLAIM)
        self.assertNotIn("skill_evidence", receive(text + DONE))
        self.assertNotIn("skill_evidence", receive(text + claim + conflict + DONE))
        secret = wire.event({"meta": {"skillEvidence": dict(CLAIM, version=self.stream.secret)}})
        self.assertNotIn("skill_evidence", receive(text + secret + DONE))
