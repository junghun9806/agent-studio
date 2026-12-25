"""Local SQLite tests for the team overlay. No live runtime or credentials."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest

from backend import membership
from backend.service import Service


POLICY = dict(enabled=True, persistent=True, managers=["developer"], roles=["reviewer"],
              criteria=dict(quality=80, demand=2, cost=100, inactivity=2))
WORK = dict(agent="auto-reviewer", role="reviewer", quality=100, tokens=100)


class TestMembership(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.service = Service(Path(tmp.name) / "db")
        developer = dict(name="Developer", role="Developer", input="", output="",
                         model="", x=1, y=1, skills={})
        self.design = dict(name="Example", agents={"developer": developer}, connections=[])
        code, result = self.service.request("POST", "/api/projects", json.dumps(self.design).encode())
        self.assertEqual(code, 201, result)
        self.pid = result["id"]
        self.db = self.service._connect()
        self.addCleanup(self.db.close)
        with self.db:
            self.assertFalse(membership.get_policy(self.db, self.pid)["enabled"])
            membership.set_policy(self.db, self.pid, 1, POLICY)

    def finish(self, run, rows, version=2):
        with self.db:
            return membership.finish(self.db, self.pid, version, run, rows, project_version=1)

    def test_promote_retire_restore_and_pause(self):
        self.assertEqual(self.finish("1", [WORK, dict(WORK, tokens=0)]), [])
        promoted = self.finish("2", [WORK])
        self.assertEqual(promoted[0]["action"], "promote")
        self.assertEqual(promoted[0]["before"], ["developer"])
        self.assertEqual(promoted[0]["after"], ["auto-reviewer", "developer"])
        self.assertEqual(self.finish("2", [WORK]), promoted)
        self.assertEqual(self.finish("3", [], 3), [])
        self.assertEqual(self.finish("4", [], 3)[0]["action"], "retire")
        self.assertEqual(membership.members(self.db, self.pid), {})
        with self.db:
            membership.set_policy(self.db, self.pid, 4, dict(POLICY, paused=True))
            state = membership.restore(self.db, self.pid, 5, 3)
        self.assertTrue(state["policy"]["paused"])
        self.assertEqual([s["version"] for s in state["history"]], [6, 5, 4, 3, 2, 1])
        for run in ["5", "6"]:
            self.assertEqual(self.finish(run, [], 6), [])
        self.assertEqual(membership.members(self.db, self.pid), {"auto-reviewer": "reviewer"})
        self.assertEqual(self.db.execute("SELECT version FROM projects").fetchone()[0], 1)
        with self.db:
            membership.set_policy(self.db, self.pid, 6, dict(POLICY, roles=["assistant"]))
        with self.assertRaises(membership.Conflict), self.db:
            membership.restore(self.db, self.pid, 7, 3)
        self.assertEqual(membership.members(self.db, self.pid), {})

    def test_cost_quality_identity_and_missing_evidence(self):
        for i, change in enumerate([dict(tokens=None), dict(quality=0), dict(tokens=101),
                                    dict(tokens=-1), dict(agent="developer"), dict(quality=None)]):
            self.assertEqual(self.finish(str(i), [dict(WORK, **change)]), [])
        self.assertEqual(self.finish("valid", [WORK]), [])
        self.assertEqual(self.finish("valid2", [WORK])[0]["action"], "promote")

    def test_concurrent_runs_and_stale_writer(self):
        def complete(run):
            with closing(self.service._connect()) as db, db:
                return membership.finish(db, self.pid, 2, run, [WORK])

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(list(pool.map(complete, ["one"] * 4)), [[]] * 4)
            results = list(pool.map(complete, ["two"] * 4))
        self.assertTrue(all(items[0]["action"] == "promote" for items in results))
        self.assertEqual(membership.history(self.db, self.pid)["version"], 3)
        with self.assertRaises(membership.Conflict):
            self.finish("late", [])
        with self.assertRaises(membership.Conflict), self.db:
            membership.restore(self.db, self.pid, 2, 1)

    def test_project_revision_invalidates_pending_work(self):
        with self.db:
            self.db.execute("UPDATE projects SET version=2")
        with self.assertRaises(membership.Conflict):
            self.finish("late", [WORK])

    def test_live_grants_are_explicit_and_never_restored(self):
        with self.db:
            self.assertFalse(membership.snapshot(self.db, self.pid)["live_authorized"])
            approved = membership.set_policy(self.db, self.pid, 2, POLICY, live=True)
            self.assertTrue(approved["live_authorized"])
            self.assertTrue(membership.live_authorized(self.db, self.pid))
            self.assertFalse(membership.restore(self.db, self.pid, 3, 1)["live_authorized"])
            membership.set_policy(self.db, self.pid, 4, POLICY, live=True)
            membership.invalidate(self.db, self.pid)
            self.assertFalse(membership.live_authorized(self.db, self.pid))
            for version, change in enumerate([dict(paused=True), dict(enabled=False)], 7):
                state = membership.set_policy(self.db, self.pid, version - 1,
                                              dict(POLICY, **change), live=True)
                self.assertFalse(state["live_authorized"])

    def test_design_edits_revoke_stale_enable_even_when_paused_or_disabled(self):
        for project_version, policy in enumerate([POLICY, dict(POLICY, paused=True), {}], 1):
            with self.db:
                current = membership.history(self.db, self.pid)
                previous = membership.set_policy(self.db, self.pid, current["version"], policy)
            body = json.dumps(dict(version=project_version, design=self.design)).encode()
            code, result = self.service.request("PUT", "/api/projects/" + self.pid, body)
            self.assertEqual(code, 200, result)
            with self.assertRaises(membership.Conflict), self.db:
                membership.set_policy(self.db, self.pid, previous["version"], POLICY)
            with self.db:
                state = membership.history(self.db, self.pid)
                self.assertEqual(state["project_version"], project_version + 1)
                self.assertTrue(state["policy"]["paused"] or not state["policy"]["enabled"])
