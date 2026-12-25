"""Run ordinary workflow workers against a local store and scripted Gateway."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from . import agent_turn, membership
from .runtime import Problem, Runtime, write
from .service import Service

REQUEST = dict(role="reviewer", need="independent", reason="Verify calculations")
EVIDENCE = dict(event="skill_used", agent="developer", skill="check", version="v1")


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Path(tmp.name) / "local.db"
        Service(db)
        self.runtime = Runtime(db)
        self.runtime.enabled = True
        self.design = dict(agents={"developer": dict(skills={}, skill_refs={"check": "v1"})},
                           skill_library={"check": {"v1": "Check units."}},
                           groups={}, connections=[], resources={})
        self.project = dict(project_id="sample", version=1)
        self.dep = dict(self.project, generation="demo", installed_skills={"developer": ["check"]})
        write(self.runtime.active, self.dep)
        self.policy = dict(enabled=True, persistent=True, managers=["developer"],
                           roles=["reviewer"], criteria={"inactivity": 1})
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("INSERT INTO projects VALUES ('sample','example',1,?)", (json.dumps(self.design),))
            membership.set_policy(conn, "sample", 1, self.policy, live=True)
        for key, value in dict(project=self.design, healthy=True, launch=None, worker_exited=False).items():
            self.enter(patch.object(self.runtime, key, return_value=value))
        self.registry = self.enter(patch("backend.registry.Registry")).return_value
        self.registry.reconcile.return_value = {}
        self.registry.register.return_value = "registered"
        self.registry.remove.return_value = "removed"
        self.change = REQUEST
        self.turn = self.enter(patch("backend.runtime.turn", side_effect=self.reply))

    def enter(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def reply(self, folder, actor, text, session, cancel):
        if actor == "developer":
            self.assertIn("Check units.", text)
            result = json.dumps(dict(output="verified", team=self.change)) if self.change else "ok"
            return dict(agent=actor, output=result, usage={"total": 5}, skill_evidence=EVIDENCE)
        self.assertEqual(actor, "auto-reviewer")
        return dict(agent=actor, output=json.dumps({"findings": [
            {"finding": "independent report", "quote": "verified"}]}), usage={"total": 7})

    def submit(self):
        return self.runtime.start(dict(self.project, input="check", path=["developer"],
                                       route=dict(kind="skill", skill="check")))

    def execute(self):
        self.key = self.submit()["id"]
        self.runtime.work(self.key)
        return self.runtime.job(self.key)

    def test_skill_registration_report_before_removal_promotion_retirement(self):
        def remove(agent):
            saved = self.runtime.job(self.key)
            self.assertIn("independent report", saved["team_outputs"][0]["output"])
            self.assertEqual(saved["team_outputs"][0]["quality"], 100)
            return "removed"
        self.registry.remove.side_effect = remove
        first = self.execute()
        self.assertEqual(first["status"], "succeeded", first["error"])
        self.assertEqual(first["steps"][0]["route"]["use"], "confirmed")
        self.assertEqual(first["team_budget"]["tokens"], 12)
        self.assertEqual([e["action"] for e in first["team_events"]], ["register", "remove"])
        self.assertEqual(self.execute()["team_events"][-1]["action"], "promote")
        self.change = None
        self.assertEqual(self.execute()["team_events"][-1]["action"], "retire")

    def test_unauthorized_changes_and_missing_approval(self):
        self.change = dict(REQUEST, actor="someone")
        self.assertEqual(self.execute()["status"], "failed")
        self.registry.register.assert_not_called()
        write(self.runtime.active, dict(self.dep, installed_skills={}))
        with self.assertRaises(Problem):
            self.submit()

    def test_interruption_cleanup_and_exclusive_reconciliation(self):
        self.registry.register.side_effect = Problem("uncertain", 409)
        failed = self.execute()
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["team_events"][-1]["runtime"], "uncertain")
        self.registry.reconcile.return_value = {"auto-reviewer": "registered"}
        result = self.runtime.reconcile("sample")
        self.assertEqual(result, {"states": {"auto-reviewer": "removed"}})
        self.registry.remove.assert_called_once_with("auto-reviewer")
        self.submit()
        with self.assertRaises(Problem):
            self.runtime.reconcile("sample")
        with self.assertRaises(Problem):
            self.submit()

    def test_report_timeout_leaves_no_registration_and_cannot_reset_budget(self):
        def fail(folder, actor, *args):
            if actor == "developer":
                return self.reply(folder, actor, *args)
            raise Problem("timeout", 504)
        self.turn.side_effect = fail
        failed = self.execute()
        self.assertEqual(failed["status"], "failed")
        self.registry.remove.assert_called_once_with("auto-reviewer")
        with self.assertRaises(Problem):
            self.runtime.start(failed, resume=True)

    def test_trusted_interim_evidence_survives_final_call(self):
        replies = iter([dict(output='{"status":"working","action":"continue"}',
                             skill_evidence=EVIDENCE),
                        dict(output='{"status":"final","answer":{"done":true}}')])
        state = dict(route=dict(EVIDENCE, kind="skill"))
        step = agent_turn.conversation("developer", "check", state, lambda _: next(replies),
                                       lambda *_: None, lambda: False, self.runtime.root)
        self.assertEqual(step["skill_evidence"], EVIDENCE)

    def test_unsupported_findings_do_not_promote(self):
        def unsupported(folder, actor, *args):
            if actor == "developer":
                return self.reply(folder, actor, *args)
            result = {"findings": [{"finding": "unsupported", "quote": "not in work"}]}
            return dict(agent=actor, output=json.dumps(result), usage={"total": 4})
        self.turn.side_effect = unsupported
        for _ in range(2):
            job = self.execute()
            self.assertEqual(job["team_outputs"][0]["quality"], 0)
            self.assertNotIn("promote", [e["action"] for e in job["team_events"]])

    def test_offline_policy_cannot_authorize_live_registration(self):
        with closing(sqlite3.connect(self.runtime.db)) as conn, conn:
            membership.set_policy(conn, "sample", 2, self.policy, live=False)
        self.assertNotIn("team_version", self.execute())
        self.registry.register.assert_not_called()

    def test_replay_cannot_fork_budget(self):
        self.change = dict(REQUEST, actor="other")
        failed = self.execute()
        child = self.runtime.start(failed, resume=True)
        self.runtime.work(child["id"])
        self.assertEqual(self.runtime.job(child["id"])["team_budget"]["tokens"], 10)
        with self.assertRaises(Problem):
            self.runtime.start(failed, resume=True)

    def test_inflight_registration_and_cleanup_failure_survive_stop(self):
        def register(agent, role):
            self.assertEqual(self.runtime.job(self.key)["team_pending"], ["developer"])
            return "registered"
        def remove(agent):
            (self.runtime.root / (self.key + ".stop")).touch()
            raise Problem("uncertain", 409)
        self.registry.register.side_effect = register
        self.registry.remove.side_effect = remove
        job = self.execute()
        self.assertEqual(job["status"], "failed")
        self.assertEqual(job["error"], "uncertain")
        self.assertEqual(job["team_outputs"][0]["quality"], 100)

    def test_baseline_resume_does_not_gain_later_team_grants(self):
        with closing(sqlite3.connect(self.runtime.db)) as conn, conn:
            membership.set_policy(conn, "sample", 2, self.policy, live=False)
        paused = dict(self.submit(), status="stopped")
        self.runtime.store(paused)
        with closing(sqlite3.connect(self.runtime.db)) as conn, conn:
            membership.set_policy(conn, "sample", 3, self.policy, live=True)
        self.assertNotIn("team_version", self.runtime.start(paused, resume=True))

    def test_successful_deployment_records_only_removed_ids(self):
        from .runtime import read
        write(self.runtime.active, dict(self.dep, agents=["developer", "retired-agent"]))
        self.enter(patch.object(self.runtime, "running", return_value=False))
        self.enter(patch.object(self.runtime, "status", return_value={}))
        self.enter(patch("backend.deployment.build_deployment", return_value={"agents": ["developer"]}))
        self.enter(patch("backend.runtime.execute", return_value={"valid": True}))
        self.runtime.deploy(dict(self.project, model="local-test"))
        line = read(self.runtime.root / "events.json")["lines"][-1]
        self.assertIn("retired-agent", line)
        self.assertNotIn("developer", line)
