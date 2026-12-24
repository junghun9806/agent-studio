import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from .clarification import discuss


class ClarificationTests(unittest.TestCase):
    def setUp(self):
        self.job = dict(loop=dict(max_rounds=5, max_tokens=100), reviews=[], tokens_used=0)
        self.plan = SimpleNamespace(done={"reviewer": dict(output="layout"), "qc": dict(output="coverage")})
        self.review = dict(round=2, reason="repeated_objection", decision="needs_author",
                           targets=["developer"], feedback="Fix layout", issues=["panel"],
                           votes={"reviewer":"revise", "qc":"pass"})
        self.turn = Mock(side_effect=self.reply)

    def reply(self, folder, role, prompt, session, cancelled, remaining):
        field = "question" if role == "developer" else "criterion"
        return dict(agent=role, usage={"total":5},
                    output=json.dumps(dict(status="final", answer={field:role+" text"})))

    def run_exchange(self):
        discuss(self.job, self.plan, self.review, None, time.monotonic()+60,
                lambda:False, lambda line:None, self.turn)

    def test_only_objectors_and_one_exchange(self):
        self.run_exchange()
        self.assertEqual(self.review["decision"], "revise")
        self.assertEqual(self.review["clarification"]["criteria"], {"reviewer":"reviewer text"})
        self.assertEqual(self.job["tokens_used"], 10)
        self.job["reviews"].append(dict(self.review))
        self.review.update(reason="repeated_objection",decision="needs_author")
        self.run_exchange()
        self.assertEqual(self.turn.call_count, 2)
        self.assertEqual(self.review["decision"], "needs_author")

    def test_no_bypass(self):
        original = self.review
        for change in (dict(reason="author_required"),dict(reason="pause_condition"),
                       dict(round=5),dict(targets=["architect"]),dict(votes={"qc":"pass"})):
            self.review = dict(original, **change)
            self.run_exchange()
        self.turn.assert_not_called()

    def test_exhaustion_blocks_retry(self):
        self.job["loop"]["max_tokens"] = 5
        self.run_exchange()
        self.assertEqual(self.turn.call_count, 1)
        self.assertEqual(self.review["reason"], "token_limit")
        self.assertEqual(self.review["decision"], "needs_author")

    def test_invalid_answer_cannot_grant_retry(self):
        self.turn.side_effect = None
        self.turn.return_value = dict(agent="developer",usage={"total":7},output='{"status":"working"}')
        self.run_exchange()
        self.assertEqual(self.review["clarification"]["status"], "incomplete")
        self.assertEqual(self.review["decision"], "needs_author")
        self.assertEqual(self.job["tokens_used"], 7)
