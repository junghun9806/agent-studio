"""Synthetic execution records only. No worker, gateway or filesystem."""
import sqlite3
import unittest

from . import capture, store


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.design = dict(
            agents={"a": {"role": "PRIVATE"}, "b": {}, "c": {}},
            groups={"parent": dict(agents=["b"]), "child": dict(parent="parent", agents=["a", "b"])},
            connections=[dict(source="a", target=x) for x in ("b", "c")],
            members={"regular": "reviewer"}, channels={"inbox": {}},
        )
        self.job = dict(id="job", status="running", path=["a", "b", "c"], mode="parallel", steps=[])

    def checkpoint(self, **values):
        self.job.update(values)
        capture.job(self.db, self.job, self.design)
        return store.read(self.db, "job", "job")["events"]

    def test_simulated_prefix(self):
        run = dict(id="run", status="blocked", design=self.design, path=["inbox", "a", "b", "c"],
                   steps=[dict(agent="a", input="PRIVATE", plan=dict(kind="skill", skill="check")),
                          dict(agent="b", output="PRIVATE")])
        capture.simulation(self.db, run)
        record = store.read(self.db, "simulation", "run")
        self.assertNotIn("PRIVATE", str(record))
        self.assertEqual(record["team"]["agents"], ["a", "b", "c", "regular"])
        self.assertEqual(record["team"]["groups"][1]["parent"], "parent")
        events = record["events"]
        self.assertEqual([(e["source"], e["target"]) for e in events if e["type"] == "handoff"],
                         [("inbox", "a"), ("a", "b")])
        self.assertEqual(events[1]["basis"], "planned")
        self.assertEqual(events[-1]["status"], "blocked")
        self.assertFalse(any("tokens" in e or e["type"] == "evidence" for e in events))

    def test_checkpoint_dag_and_evidence(self):
        route = dict(agent="a", kind="skill", skill="check", version="v1")
        self.checkpoint(route=route, running_agents=["a"])
        a = dict(agent="a", route=dict(route, use="confirmed"), usage={"input": 1, "output": 2})
        before = self.checkpoint(steps=[a], running_agents=["b", "c"])
        self.assertEqual(before, self.checkpoint(partial={"b": "PRIVATE"}))
        c = dict(agent="c", duration_ms=0, usage={"total": True})
        after = self.checkpoint(steps=[a, c, dict(agent="b")], running_agents=[], status="succeeded")
        self.assertEqual(after[:len(before)], before)
        evidence, = [e for e in after if e["type"] == "evidence"]
        step = after[evidence["ref"] - 1]
        self.assertEqual((step["type"], step["tokens"]), ("step", 3))
        self.assertEqual([(e["source"], e["target"]) for e in after if e["type"] == "handoff"],
                         [("a", "b"), ("a", "c")])
        c_step, = [e for e in after if e.get("agent") == "c" and e["type"] == "step"]
        self.assertNotIn("tokens", c_step)
        self.assertEqual(c_step["duration_ms"], 0)

    def test_temporary_report_and_persistent_registration(self):
        def change(action, agent="temp", **kw):
            return dict(action=action, actor="a", agent=agent, **kw)
        changes = [change("register", dispatch=True)]
        initial = self.checkpoint(team_events=changes)
        self.assertEqual(initial[-1]["type"], "join")
        self.assertFalse(any(e["type"] == "handoff" for e in initial))
        changes.extend([change("remove"), change("register", "regular", before=["regular"]),
                        change("remove", "regular", after=["regular"])])
        events = self.checkpoint(team_outputs=[dict(agent="temp", actor="a", tokens=9, output="PRIVATE")])
        self.assertEqual([e["type"] for e in events[len(initial):]],
                         ["handoff", "step", "leave", "status", "status"])
        self.assertNotIn("PRIVATE", str(events))

    def test_delegation_and_carried_steps(self):
        a = dict(agent="a", next=["c"], route=dict(kind="skill", agent="a", skill="check", use="unknown"))
        c = dict(agent="c", output="PRIVATE")
        self.checkpoint(mode="delegate", steps=[a, c])
        events = self.checkpoint(rounds=[[a, c]], steps=[a, dict(agent="c", output="updated")])
        self.assertEqual([(e["round"], e["agent"]) for e in events if e["type"] == "step"],
                         [(1, "a"), (1, "c"), (2, "c")])
        self.assertFalse(any(e["type"] == "evidence" for e in events))
        self.assertEqual([e["target"] for e in events if e["type"] == "handoff"], ["c", "c"])

    def test_identical_replies_after_revision(self):
        steps = [dict(agent=x, output="same") for x in ("a", "b", "c")]
        events = self.checkpoint(rounds=[steps], steps=steps, reviews=[dict(round=1, targets=["a"])])
        self.assertEqual([e["agent"] for e in events if e["type"] == "step" and e["round"] == 2],
                         ["a", "b", "c"])

    def test_resumed_work_has_no_new_charge(self):
        prior = dict(agent="a", usage={"total": 14})
        reuse = dict(round=1, steps=1, changes=1, reports=1, attempt=0)
        self.checkpoint(steps=[prior], _execution_reused=reuse, team_version=3,
                        team_events=[dict(action="register", actor="a", agent="temp", dispatch=True)],
                        team_outputs=[dict(agent="temp", actor="a", tokens=9)])
        events = self.checkpoint(steps=[prior, dict(agent="b", usage={"total": 2})])
        self.assertEqual([e["tokens"] for e in events if "tokens" in e], [2])
        self.assertEqual([e["agent"] for e in events if e.get("status") == "reuse"], ["a"])
        self.assertEqual(store.read(self.db, "job", "job")["team_version"], 3)
        self.assertEqual([e["source"] for e in events if e["type"] == "handoff"], ["a"])

    def test_unresolved_actor_and_copied_plan(self):
        choice = dict(kind="skill", skill="check", agent="a")
        decision = dict(actor="a", action="skill", plan=choice)
        _, events = capture.simulation_data(dict(design=self.design, steps=[dict(agent="a", plan=choice)],
            events=[decision, decision, dict(action="blocked", actor="untrusted")]))
        self.assertEqual(len([e for e in events if e["type"] == "plan"]), 2)
        self.assertNotIn("untrusted", str(events))

    def test_legacy_resumed_prefix_unknown(self):
        step = dict(agent="a", usage={"total": 123}, duration_ms=34,
                    route=dict(agent="a", kind="skill", skill="check", use="confirmed"))
        events = self.checkpoint(steps=[step], resumed_from="prior")
        self.assertEqual(events[-1]["status"], "unknown")
        self.assertFalse(any("tokens" in e or "duration_ms" in e or e["type"] == "evidence" for e in events))
