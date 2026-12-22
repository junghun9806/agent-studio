import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from .agent_turn import conversation
from .openclaw_cli import RuntimeErrorResponse as Problem, turn


class TurnTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = {"frontend/graph.js":"const value = 1;\n", "frontend/graph.test.mjs":"test(1);\n"}
        self.spec = dict(packet=dict(excerpts={k:[v] for k,v in self.source.items()},task="1.1"),
                         sources=self.source,docs={},lines=[])
        self.edits = [dict(file=k,before="1",after="2") for k in self.source]
        self.job = {"id":"a"*32,"feedback":{"previous":{"developer":json.dumps({"edits":self.edits})}}}
        self.job["steps"] = [{"agent":"developer","output":self.job["feedback"]["previous"]["developer"]}]
        self.calls = []
        self.costs = []

    def run_role(self, messages, role="developer"):
        def request(prompt):
            self.calls.append(json.loads(prompt))
            value = messages[len(self.calls)-1]
            return {"agent":role,"output":json.dumps(value),"usage":{"total":4}}
        return conversation(role,"task",self.job,request,lambda u,n:self.costs.append(u["total"]),
                            lambda:False,self.root,root=self.root,spec=self.spec)

    def test_scoped_tools_then_final(self):
        with patch("backend.agent_turn.check_draft",return_value={"passed":True}) as suite:
            step = self.run_role([
                {"status":"working","action":"read","file":"frontend/graph.js","line":1},
                {"status":"working","action":"stage","index":0,"edit":dict(self.edits[0],after="3")},
                {"status":"working","action":"test"},
                {"status":"final","answer":{"use_draft":True}}])
        self.assertEqual(step["status"],"final")
        self.assertEqual(step["usage"]["total"],16)
        self.assertEqual(json.loads(step["output"])["edits"][0]["after"],"3")
        self.assertIn("const value",self.calls[1]["observation"])
        suite.assert_called_once()

    def test_unauthorized_and_invalid_output_not_forwarded(self):
        step = self.run_role([
            {"status":"working","action":"read","file":"../data","line":1},
            {"status":"working","action":"stage","index":0,"edit":{}},
            {"status":"final","answer":{"verdict":"later"}},
            {"status":"final","answer":{"verdict":"revise"}}],role="reviewer")
        self.assertEqual(step["actions"],["invalid"]*3)
        self.assertEqual(json.loads(step["output"]),{"verdict":"revise"})

    def test_final_after_more_than_six_calls(self):
        step = self.run_role([{"status":"working","action":"continue"}]*9 +
                             [{"status":"final","answer":{"use_draft":True}}])
        self.assertEqual(step["calls"],10)
        self.assertEqual(step["usage"]["total"],40)
        self.assertTrue(all("remaining" not in message for message in self.calls))

    def test_cancel_stops_repeated_invalid_replies(self):
        with self.assertRaises(Problem):
            conversation("qa","task",self.job,lambda _: {"output":"still thinking"},
                         lambda usage,n:self.calls.append(n), lambda:len(self.calls)>=8, self.root)
        self.assertEqual(self.calls,list(range(1,9)))

    def test_block(self):
        with self.assertRaisesRegex(Problem,"permission"):
            self.run_role([{"status":"blocked","reason":"permission"}])

    def test_cli_payload_filter(self):
        with patch("backend.openclaw_cli.execute",return_value={"result":{"payloads":[
                {"text":"progress","phase":"commentary"},{"text":"answer"},{"text":"tool","type":"tool_result"}]}}):
            self.assertEqual(turn(self.root,"qa","task","a",lambda:False)["output"],"answer")
