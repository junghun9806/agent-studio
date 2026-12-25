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

    def run_role(self, messages, role="developer", board=None, board_context=None, diagnostic=None):
        def request(prompt):
            self.calls.append(json.loads(prompt))
            value = messages[len(self.calls)-1]
            return {"agent":role,"output":json.dumps(value),"usage":{"total":4}}
        return conversation(role,"task",self.job,request,lambda u,n:self.costs.append(u["total"]),
                            lambda:False,self.root,root=self.root,spec=self.spec,board=board,board_context=board_context,diagnostic=diagnostic)

    def test_board_handoff_after_valid_final(self):
        self.job["round"] = 2
        posts = []
        def post(event):
            posts.append(event)
            return dict(seq=42)
        with patch("backend.agent_turn.check_draft",return_value={"passed":True}):
            step = self.run_role([
                dict(status="working",action="test"),
                dict(status="final",answer=dict(board_note="invalid")),
                dict(status="final",answer=dict(use_draft=True,board_note="checked"))],
                board=post,board_context=[dict(seq=41)])
        self.assertEqual(self.calls[0]["board_events"],[dict(seq=41)])
        self.assertEqual(len(posts),1)
        self.assertIn("draft suite=passed checked",posts[0]["body"])
        self.assertEqual(step["board_seq"],42)
        self.assertNotIn("board_note",json.loads(step["output"]))

    def test_board_round_trip(self):
        step=self.run_role([dict(status="working", action="board_read", cursor=0),
                            dict(status="working", action="board_post",kind="note",body="checked"),
                            dict(status="final", answer=dict(use_draft=True))],
                           board=lambda obj:dict(received=obj["action"]))
        self.assertEqual(step["actions"],["board_read","board_post"])
        self.assertEqual(self.calls[1]["observation"]["received"],"board_read")
        self.assertEqual(step["status"],"final")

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

    def test_full_batch_opens_only_returned_lines_and_keeps_packet_immutable(self):
        from . import roadmap
        name = "frontend/graph.js"
        self.source[name] += "const target = 403;\n"
        edit = dict(file=name,before="403",after="404")
        stage = dict(status="working",action="stage",index=0,edit=edit)
        batch = dict(status="working",action="read",ranges=[dict(file=n) for n in self.source])
        step = self.run_role([stage,batch,stage,dict(status="final",answer=dict(use_draft=True))])
        self.assertIn("edit[0]",self.calls[1]["observation"])
        self.assertIn("403",self.calls[2]["observation"])
        self.assertIn("test(1)",self.calls[2]["observation"])
        self.assertEqual(step["source_reads"][name],[[1,2]])
        edits = json.loads(step["output"])["edits"]
        with self.assertRaises(ValueError):
            roadmap.draft(self.spec,edits,self.job["id"])
        roadmap.draft(roadmap.with_reads(self.spec,step),edits,self.job["id"])
        self.job.update(rounds=[[dict(step,agent="developer")]],feedback={"previous":{"developer":step["output"]}})
        self.calls.clear()
        next_step = self.run_role([dict(status="final",answer=dict(use_draft=True))])
        self.assertEqual(next_step["source_reads"],step["source_reads"])

    def test_overlap_read_private_batch_and_named_function(self):
        from .agent_turn import read_sources
        seen = {}
        name = "frontend/graph.js"
        self.source[name] = "one\ntwo\nfunction demo() {\n  return 3;\n}\nfunction other() {}\n"
        def read(**opts):
            return read_sources(self.spec,dict(file=name,**opts),seen,self.root)
        read(line=1,end=2)
        self.assertNotIn("two",read(line=2,end=3))
        block = read(function="demo")
        self.assertIn("return 3",block)
        self.assertNotIn("other",block)
        with self.assertRaisesRegex(ValueError,"Already read"):
            read(line=1,end=5)
        self.source["frontend/graph.test.mjs"] = "password = 'private_example'"
        with self.assertRaisesRegex(ValueError,"Private content"):
            read(ranges=[dict(file=n) for n in self.source])
        self.assertEqual(seen,{name:[[1,5]]})

    def test_unread_source_claim_and_repeated_error_stop(self):
        name = "frontend/graph.js"
        self.source[name] += "const target = 403;\n"
        edit = dict(file=name,before="403",after="404")
        attempt = dict(status="final",answer=dict(edits=[edit,self.edits[1]],source_reads={name:[[1,2]]}))
        with self.assertRaisesRegex(Problem,"Repeated validation error"):
            self.run_role([attempt]*3)
        self.assertEqual(len(self.costs),3)

    def test_sanitized_suite_diagnostics(self):
        import subprocess
        from .suite_evidence import failure
        log = self.root/"suite.log"
        files = {"integration/navigation.test.mjs","backend/test_quality.py"}
        log.write_text("""AssertionError [ERR_ASSERTION]: PRIVATE-TEXT
    at verifyNavigation (file:///src/integration/navigation.test.mjs:75:10)
    at file:///src/unapproved.js:321:9
    actual: 'en',
    expected: 'ko',
    operator: 'strictEqual'
""")
        self.assertEqual(failure(log,ValueError(),files),dict(kind="test_failure",error="AssertionError",
            locations=["integration/navigation.test.mjs:75"],actual="'en'",expected="'ko'",operator="strictEqual"))
        log.write_text('  File "/src/backend/test_quality.py", line 46, in test_run\nAssertionError: hidden')
        self.assertEqual(failure(log,ValueError(),files)["locations"],["backend/test_quality.py:46"])
        log.write_text("bwrap: unavailable")
        self.assertEqual(failure(log,ValueError(),files),dict(kind="sandbox_unavailable"))
        self.assertEqual(failure(log,subprocess.TimeoutExpired("test",1),files),dict(kind="timeout"))

    def test_in_turn_diagnostic_repair(self):
        failure = dict(kind="test_failure",passed=False,error="TypeError",locations=["frontend/graph.js:1"])
        log = []
        with patch("backend.agent_turn.check_draft",side_effect=[failure,{"passed":True}]):
            step = self.run_role([
                dict(status="working",action="test"),
                dict(status="blocked",need="diagnostics",reason="mapping"),
                dict(status="final",answer=dict(use_draft=True)),
                dict(status="working",action="stage",index=0,edit=dict(self.edits[0],after="3")),
                dict(status="working",action="test"),
                dict(status="final",answer=dict(use_draft=True))],diagnostic=log.append)
        self.assertEqual(log,[failure])
        self.assertEqual(self.calls[2]["staged_sites"][0]["edit_index"],0)
        self.assertEqual(step["actions"],["test","diagnose","invalid","stage","test"])
        self.assertEqual([r["matches_final"] for r in step["draft_tests"]],[False,True])

    def test_diagnostic_does_not_retry_permissions_or_repeat(self):
        blocked = dict(status="blocked",need="diagnostics",reason="mapping")
        for replies in ([dict(status="blocked",reason="permission")],[blocked,blocked]):
            with patch("backend.agent_turn.check_draft",return_value=dict(
                    kind="test_failure",passed=False,locations=["frontend/graph.js:1"])):
                self.calls.clear()
                with self.assertRaises(Problem):
                    self.run_role([dict(status="working",action="test"),*replies])
                self.assertEqual(len(self.calls),1+len(replies))

    def test_terminal_error_wins_over_jsdom_noise(self):
        from .suite_evidence import failure
        log = self.root/"suite.log"
        log.write_text("Error: Uncaught [TypeError: e.target.matches is not a function]\n"
                       "    at shortcut (file:///src/frontend/app.js:22:5)\n"
                       "TypeError: document.querySelector(...).click is not a function\n"
                       "    at verifyNavigation (file:///src/integration/navigation.test.mjs:169:47)\n")
        report = failure(log,ValueError(),{"frontend/app.js","integration/navigation.test.mjs"})
        self.assertEqual(report["locations"],["integration/navigation.test.mjs:169"])
        self.assertEqual(report["method"],"click")
        self.assertIn("MouseEvent",report["hint"])
        log.write_text("TypeError: Cannot read properties of null (reading 'privateValue')")
        report = failure(log,ValueError(),set())
        self.assertEqual(report["symptom"],"cannot read properties of null")
        self.assertNotIn("privateValue",str(report))

    def test_editor_assertion_preserves_nested_cause(self):
        from .suite_evidence import failure
        log = self.root/"suite.log"
        log.write_text("AssertionError [ERR_ASSERTION]: path is not iterable\n"
                       "    at click (file:///src/integration/editor.mjs:22:10)\n"
                       "    at async file:///src/integration/editor.mjs:116:1 {\n")
        report = failure(log,ValueError(),{"integration/editor.mjs"})
        self.assertEqual(report["locations"],["integration/editor.mjs:22","integration/editor.mjs:116"])
        self.assertEqual(report["symptom"],"is not iterable")
        log.write_text("TypeError: sensitiveName is not a function")
        report = failure(log,ValueError(),set())
        self.assertEqual(report["symptom"],"is not a function")
        self.assertNotIn("sensitiveName",str(report))

    def test_retest_only_changed_draft_and_forward_matching_result(self):
        test = dict(status="working",action="test")
        stage = dict(status="working",action="stage",index=0,edit=dict(self.edits[0],after="3"))
        with patch("backend.agent_turn.check_draft",side_effect=[
                dict(passed=False,tree="old"),dict(passed=True,tree="new")]) as suite:
            step = self.run_role([test,test,stage,test,dict(status="final",answer={"use_draft":True})])
        self.assertEqual(suite.call_count,2)
        self.assertEqual([r["matches_final"] for r in step["draft_tests"]],[False,True])
        self.job["steps"] = [step]
        self.calls.clear()
        self.run_role([dict(status="final",answer=dict(verdict="pass"))],"reviewer")
        self.assertIn('"tree": "new"',self.calls[0]["protocol"])
        self.assertNotIn('"tree": "old"',self.calls[0]["protocol"])

    def test_five_developer_tests_and_late_diagnostic(self):
        test = dict(status="working",action="test")
        failure = dict(kind="test_failure",passed=False,locations=["frontend/graph.js:1"])
        messages = [test]
        for value in range(3,7):
            if value == 5:
                messages.append(dict(status="blocked",need="diagnostics",reason="mapping"))
            messages.extend([dict(status="working",action="stage",index=0,
                                  edit=dict(self.edits[0],after=str(value))),test])
        messages.extend([test,dict(status="final",answer=dict(use_draft=True))])
        with patch("backend.agent_turn.check_draft",side_effect=[failure]*4+[dict(passed=True)]) as suite:
            step = self.run_role(messages)
        self.assertEqual(suite.call_count,5)
        self.assertEqual(step["actions"].count("diagnose"),1)
        self.assertEqual([r["matches_final"] for r in step["draft_tests"]],[False]*4+[True])
        self.assertEqual(self.calls[-2]["observation"]["remaining_tests"],0)
        self.assertIn("allowance exhausted",self.calls[-1]["observation"])

    def test_independent_reviewers_keep_one_test_each(self):
        test = dict(status="working",action="test")
        for role in ("reviewer","qc"):
            self.calls.clear()
            with patch("backend.agent_turn.check_draft",return_value=dict(passed=True)) as suite:
                self.run_role([test,test,dict(status="final",answer=dict(verdict="pass"))],role)
            self.assertEqual(suite.call_count,1)
            self.assertIn("allowance exhausted",self.calls[-1]["observation"])

    def test_atomic_stage_batch(self):
        changes = [dict(index=i,edit=dict(e,after="3")) for i,e in enumerate(self.edits)]
        batch = dict(status="working",action="stage",changes=changes)
        final = dict(status="final",answer=dict(use_draft=True))
        self.job["feedback"] = {}
        step = self.run_role([batch,final])
        self.assertEqual(step["calls"],2)
        self.assertEqual(json.loads(step["output"])["edits"],[c["edit"] for c in changes])
        self.calls.clear()
        self.job["feedback"] = {"previous":{"developer":self.job["steps"][0]["output"]}}
        invalid = dict(index=1,edit=dict(self.edits[1],before="missing"))
        step = self.run_role([dict(batch,changes=[changes[0],invalid]),
                              dict(batch,changes=[changes[0],changes[0]]),final])
        self.assertEqual(step["actions"],["invalid","invalid"])
        self.assertEqual(json.loads(step["output"])["edits"],self.edits)

    def test_block(self):
        with self.assertRaisesRegex(Problem,"permission"):
            self.run_role([{"status":"blocked","reason":"permission"}])

    def test_cli_payload_filter(self):
        with patch("backend.openclaw_cli.execute",return_value={"result":{"payloads":[
                {"text":"progress","phase":"commentary"},{"text":"answer"},{"text":"tool","type":"tool_result"}]}}):
            self.assertEqual(turn(self.root,"qa","task","a",lambda:False)["output"],"answer")
