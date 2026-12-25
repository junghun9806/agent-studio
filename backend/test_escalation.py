"""Scripted adaptive turns using a disposable job store and no external workers."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from . import escalation, improvement, roadmap
from .runtime import Runtime, write
from .service import Service


class EscalationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        rt = self.rt = Runtime(Path(tmp.name)/"db")
        Service(rt.db)
        sources = {"frontend/graph.js":"const value = 1;\n", "frontend/graph.test.mjs":"test(1);\n"}
        packet = dict(task="1.1", base="b"*40, goal="Example", protocol="final-v1",
                      excerpts={k:[v] for k,v in sources.items()})
        spec = dict(packet=packet, sources=sources, docs={}, lines=[])
        self.edits = [dict(file=k, before="1", after="2") for k in sources]
        self.help = dict(status="working", action="help", help="design", reason="Check layout")
        write(rt.active, dict(project_id="example", version=1, generation="mock"))
        write(rt.root/"adaptive-team.json", {"1.1":dict(base=packet["base"], paths=sorted(sources),
            scope=dict(components=[dict(kind="local_style",verified_paths=sorted(sources))]))})
        for mock in (patch.object(rt, "project", return_value=roadmap.team()),
                     patch.object(rt, "healthy", return_value=True),
                     patch.object(rt, "worker_exited", return_value=False),
                     patch.object(rt, "launch"), patch("backend.roadmap.plan", return_value=spec),
                     patch("backend.roadmap.git", return_value=packet["base"]),
                     patch.dict("os.environ", STUDIO_ADAPTIVE_ROADMAP="1", STUDIO_TEAM_BOARD="0")):
            mock.start()
            self.addCleanup(mock.stop)
        self.job = rt.start(dict(project_id="example", version=1, path=improvement.PATH,
                                 input=json.dumps(packet), mode="parallel",
                                 loop=dict(roadmap.rules(), final_answer=True)))
        self.sessions = []

    def run_script(self, job, actions):
        script = iter(actions)
        def turn(folder, agent, message, session, *args):
            if agent == "developer":
                self.sessions.append(session)
                obj = next(script)
            elif agent in ("reviewer", "qc"):
                if "observation" in json.loads(message):
                    obj = dict(status="final", answer=dict(verdict="pass"))
                else:
                    obj = dict(status="working", action="test")
            elif agent == "maintainer":
                obj = dict(status="final", answer=dict(decision="author_review", critical_errors=0,
                    scores=dict(correctness=99, coverage=99), issues=[], targets=[], feedback=""))
            else:
                obj = dict(status="final", answer={"planner":dict(steps=["plan"]),
                    "architect":dict(design="layout"), "qa":dict(acceptance_tests=["test"])}[agent])
            return dict(agent=agent, output=json.dumps(obj), usage=dict(total=5))
        with patch("backend.runtime.turn", side_effect=turn):
            self.rt.work(job["id"])
        return self.rt.job(job["id"])

    def stage(self):
        return dict(status="working", action="stage",
                    changes=[dict(index=i,edit=e) for i,e in enumerate(self.edits)])

    def test_interrupted_help_and_duplicate_preserve_checkpoint(self):
        blocked = dict(status="blocked", reason="pause")
        first = self.run_script(self.job, [self.stage(), self.help, blocked])
        self.assertEqual(first["status"], "failed")
        self.assertEqual(first["_draft_checkpoint"]["edits"], self.edits)
        self.assertEqual(first["_roadmap_draft"]["roles"], improvement.PATH)
        child = self.rt.start(first, resume=True)
        second = self.run_script(child, [self.help, blocked])
        self.assertEqual(len(second["escalations"]), 1)
        self.assertEqual(second["escalations"][0]["help"], "design")
        self.assertEqual(second["tokens_used"], first["tokens_used"] + 10)
        self.assertGreaterEqual(second["elapsed"], first["elapsed"])
        self.assertEqual(len(set(self.sessions)), 1)
        self.assertCountEqual([s["agent"] for s in second["steps"]], ["planner", "architect", "qa"])
        self.assertFalse(second["reviews"])

        child = self.rt.start(second, resume=True)
        suite = dict(passed=True, tree="retested", optional_checks_skipped=False)
        with patch("backend.agent_turn.check_draft", return_value=suite) as test, \
                patch("backend.round_history.archive", return_value=({"branch":"local",
                      "rounds":[{"commit":"mock"}]}, None)):
            completed = self.run_script(child, [dict(status="working", action="test"),
                dict(status="final", answer=dict(use_draft=True))])
        self.assertEqual(completed.get("stop_reason"), "passed", completed["error"])
        self.assertEqual(test.call_count, 3)
        self.assertEqual(completed["reviews"][0]["votes"], {"reviewer":"pass", "qc":"pass"})
        self.assertEqual(len(set(self.sessions)), 1)

        report = self.rt.dispatch("GET", f"/jobs/{completed['id']}/team-report", {})
        summary = report["summary"]
        self.assertEqual((summary["initial_level"], summary["highest_level"]), (1, 3))
        self.assertEqual(summary["resumes"], 2)
        self.assertEqual(summary["tokens"], completed["tokens_used"])
        self.assertTrue(summary["review_passed"])
        self.assertCountEqual(summary["actual_roles"], improvement.PATH)
        self.assertEqual(report["comparison"]["by_initial_level"][0]["runs"], 1)
        self.assertNotIn("Check layout", json.dumps(report))
        for entry in self.rt.dispatch("GET", "/jobs", {})["jobs"]:
            self.assertFalse({"_draft_checkpoint", "escalations", "_team_run"} & entry.keys())

    def test_policy_work_always_uses_full_team(self):
        selection = self.job["_roadmap_draft"]
        for task in ("0.7", "0.8", "0.9"):
            packet = dict(json.loads(self.job["input"]), task=task)
            write(self.rt.root/"adaptive-team.json", {
                task: {k: selection[k] for k in ("paths", "base", "scope")}})
            spec = dict(packet=packet, sources=dict.fromkeys(selection["paths"]))
            with patch("backend.roadmap.plan", return_value=spec):
                observed = self.rt.roadmap_draft_selection(
                    roadmap.team(), improvement.PATH, "parallel", json.dumps(packet), self.job["loop"])
            self.assertEqual(observed["level"], 3)
            self.assertEqual(observed["roles"], improvement.PATH)

    def test_help_at_test_limit_preserves_exact_evidence(self):
        actions = []
        for n in range(2, 7):
            self.edits = [dict(edit, after=str(n)) for edit in self.edits]
            actions.extend([self.stage(), dict(status="working", action="test")])
        actions.extend([self.help, dict(status="final", answer=dict(use_draft=True))])
        suite = dict(passed=True, tree="same-tree", optional_checks_skipped=False)
        with patch("backend.agent_turn.check_draft", return_value=suite) as check, patch(
                "backend.round_history.archive", return_value=({"branch":"local",
                "rounds":[{"commit":"mock"}]}, None)):
            job = self.run_script(self.job, actions)
        self.assertEqual(job.get("stop_reason"), "passed", job["error"])
        self.assertEqual(check.call_count, 7)
        self.assertEqual(job["_draft_checkpoint"]["tests_used"], 5)

    def test_validation_errors_consume_test_allowance(self):
        test = dict(status="working", action="test")
        with patch("backend.agent_turn.check_draft", side_effect=[
                ValueError("invalid"), dict(passed=True, tree="tested")]):
            job = self.run_script(self.job, [self.stage(), test, test, self.help,
                                             dict(status="blocked", reason="pause")])
        self.assertEqual(job["_draft_checkpoint"]["tests_used"], 2)

    def test_updated_checkpoint_and_test_budget_survive_resume(self):
        blocked = dict(status="blocked", reason="pause")
        test = dict(status="working", action="test")
        initial = self.stage()
        self.edits = [dict(edit, after="3") for edit in self.edits]
        with patch("backend.agent_turn.check_draft", return_value=dict(passed=True, tree="tested")):
            first = self.run_script(self.job, [initial, self.help, self.stage(), test, blocked])
            self.assertEqual(first["_draft_checkpoint"]["edits"], self.edits)
            self.assertEqual(first["_draft_checkpoint"]["tests_used"], 1)
            child = self.rt.start(first, resume=True)
            self.edits = [dict(edit, after="4") for edit in self.edits]
            second = self.run_script(child, [self.stage(), test, blocked])
        self.assertEqual(second["_draft_checkpoint"]["tests_used"], 2)
        self.assertEqual(second["_draft_checkpoint"]["edits"], self.edits)

    def test_sensitive_operations_and_private_fields(self):
        for operation in ("os.remove(name)", "Path(name).unlink()", "shutil.rmtree(name)",
                          "fs.rmSync(file)", "fs.truncateSync(file)", "navigator.sendBeacon(url, data)",
                          "location.href = next", "unknownOperation()", "os.system(cmd)", "open(name, 'w')"):
            edit = dict(self.edits[0], after=operation)
            self.assertTrue(escalation.increased(self.job["_roadmap_draft"], [edit]))
        for text in ("example@example.org", "bearer placeholder"):
            with self.assertRaises(ValueError):
                escalation.help_request(dict(self.help, reason=text), None)
            with self.assertRaises(ValueError):
                escalation.check_draft([dict(self.edits[0], after=text)], None)
        with self.assertRaises(ValueError):
            escalation.check_draft([dict(self.edits[0], extra="discard")], None)

    def test_failed_suite_promotes_before_review(self):
        evidence = dict(tree="failed", kind="test_failure", locations=["frontend/graph.js:1"])
        with patch("backend.agent_turn.check_draft", return_value=dict(evidence, passed=False, log="private")):
            job = self.run_script(self.job, [self.stage(), dict(status="working", action="test"),
                                            dict(status="blocked", reason="pause")])
        self.assertEqual(job["escalations"][0]["reason"], "failed_checks")
        brief = json.loads(escalation.brief(job, "qa", "inspect"))
        self.assertEqual(brief["escalation"]["check"], evidence)
        self.assertNotIn("private", json.dumps(brief))
        self.assertEqual(job["_draft_checkpoint"]["tests_used"], 1)
        self.assertNotIn("developer", [s["agent"] for s in job["steps"]])

    def test_risk_rechecked_on_direct_final(self):
        self.edits[0]["after"] = "localStorage.getItem('key')"
        job = self.run_script(self.job, [dict(status="final", answer=dict(edits=self.edits, level=1)),
                                        dict(status="blocked", reason="pause")])
        self.assertEqual(job["escalations"][0]["reason"], "increased_risk")
        self.assertFalse(job["reviews"])

    def test_requests_never_change_permissions(self):
        for kind in ("design", "test", "planning"):
            self.assertEqual(escalation.help_request(dict(self.help, help=kind), None)["help"], kind)
        for obj in (dict(self.help, help="admin"), dict(self.help, permissions=["write"]),
                    dict(self.help, reason=" ")):
            with self.assertRaises(ValueError):
                escalation.help_request(obj, None)
        with self.assertRaises(ValueError):
            escalation.increased(self.job["_roadmap_draft"], [dict(file="backend/runtime.py")])
