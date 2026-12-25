"""In-memory agents and an isolated job store. No Gateway or account required."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from .runtime import Runtime, Problem, write
from .service import Service
from .workflow import Workflow


def graph(edges, members=()):
    nodes = list(dict.fromkeys(a for edge in edges for a in edge))
    design = {
        "agents": {a: {} for a in nodes},
        "connections": [{"source": a, "target": b} for a, b in edges],
        "groups": {}, "resources": {},
    }
    if members:
        design["groups"]["team"] = {"name": "team", "agents": members, "parent": ""}
        design["resources"]["notes"] = {"owner": "team", "readers": [], "default_access": "write"}
    return design


DIAMOND = [("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")]


def step(agent, **kw):
    return {"agent": agent, "output": agent.upper(), **kw}


def job():
    return {"input": "topic", "steps": [], "partial": {}, "running_agents": [], "skipped": []}


class WorkflowTests(unittest.TestCase):
    def test_adaptive_replay_requires_independent_tests_and_final_edits(self):
        from . import roadmap
        path = roadmap.improvement.PATH
        paths = ["frontend/graph.js", "frontend/graph.test.mjs"]
        scopes = [
            {"components": [{"kind": "local_style", "verified_paths": paths}]},
            {"components": [{"kind": "ordinary_feature", "paths": paths}]},
            {"components": [{"kind": "team_policy"}]},
        ]
        for level, scope in enumerate(scopes, 1):
            with self.subTest(level=level):
                preview = roadmap.improvement.team_preview(scope, paths)
                self.assertEqual(preview["level"], level)
                selection = dict(version=1, level=level, roles=preview["roles"],
                                 task="1.1", base="a"*40, paths=paths, scope=scope)
                plan = Workflow(roadmap.team(), path, "parallel", selection=selection)
                state = job()
                def invoke(agent, *_):
                    result = dict(agent=agent, output=json.dumps({"verdict": "pass"}), status="final")
                    if agent == "developer":
                        result["output"] = json.dumps({"edits": [{"file": "frontend/graph.js",
                                                                  "before": "x", "after": "y"}]})
                    if agent in ("developer", "reviewer", "qc"):
                        result["draft_tests"] = [dict(matches_final=True, passed=True,
                                                      optional_checks_skipped=False, tree="tree-1")]
                    return result
                plan.run(state, invoke, lambda: False, lambda _: None)
                required = set(preview["roles"]) | {"reviewer", "qc", "maintainer"}
                self.assertEqual({s["agent"] for s in state["steps"]}, required)
                self.assertEqual(set(state["skipped"]), set(path) - required)
                self.assertEqual(state["steps"][0]["_roadmap_draft"], selection)
                replay = Workflow(roadmap.team(), path, "parallel", state["steps"])
                self.assertEqual(replay.done.keys(), plan.done.keys())
                self.assertEqual(replay.skipped, plan.skipped)
                self.assertEqual(replay.ready, {})
                for mutation in (lambda s: s[0].pop("_roadmap_draft"),
                                 lambda s: s[-1].update(status="working"),
                                 lambda s: s[-1].update(_candidate_tree="stale"),
                                 lambda s: next(x for x in s if x["agent"]=="developer").pop("draft_tests"),
                                 lambda s: next(x for x in s if x["agent"]=="developer").update(
                                     output=json.dumps({"edits":[{"file":"frontend/graph.js",
                                                                   "before":"x","after":"z"}]})),
                                 lambda s: next(x for x in s if x["agent"]=="reviewer").pop("draft_tests"),
                                 lambda s: next(x for x in s if x["agent"]=="qc")["draft_tests"][0].update(
                                     passed=False),
                                 lambda s: next(x for x in s if x["agent"]=="qc")["draft_tests"][0].update(
                                     tree="different-tree")):
                    steps = json.loads(json.dumps(state["steps"]))
                    mutation(steps)
                    with self.assertRaises(Problem):
                        Workflow(roadmap.team(), path, "parallel", steps, selection=selection)
                for reviewer in ("reviewer", "qc"):
                    steps = json.loads(json.dumps(state["steps"]))
                    review = next(s for s in steps if s["agent"] == reviewer)
                    review["output"] = json.dumps({"verdict": "revise", "repair": {
                        "target": "developer", "issue": "failed-isolated-test", "feedback": "Fix failed suite."}})
                    review["draft_tests"][0]["passed"] = False
                    self.assertFalse(review["draft_tests"][0]["passed"])
                    Workflow(roadmap.team(), path, "parallel", steps, selection=selection)
                    review["output"] = json.dumps({"verdict": "pass"})
                    with self.assertRaises(Problem):
                        Workflow(roadmap.team(), path, "parallel", steps, selection=selection)
                    review["output"] = json.dumps({"verdict": "revise"})
                    review["draft_tests"][0]["tree"] = "different-tree"
                    with self.assertRaises(Problem):
                        Workflow(roadmap.team(), path, "parallel", steps, selection=selection)
        self.assertEqual(Workflow(roadmap.team(), path, "parallel").skipped, [])

    def test_selected_graph_only(self):
        design = graph(DIAMOND + [("d", "a"), ("a", "other")])
        for path, mode in (("abcd", "parallel"), ("ad", "delegate"), ("aa", "sequential"),
                           ("ab", "invalid"), ("ad", "sequential"), ("acb", "sequential"),
                           ("abc", "delegate-invalid"), ("ba", "parallel"), ("", "parallel")):
            with self.subTest(path=path, mode=mode), self.assertRaises(Problem):
                Workflow(design, list(path), mode)
        self.assertEqual(Workflow(design, list("acb"), "delegate").children["a"], ["c", "b"])
        self.assertEqual(Workflow(design, list("abd"), "sequential").children["d"], [])

    def test_parallel_bound_join_and_progress(self):
        agents = list("bcdefgh")
        design = graph([("a", x) for x in agents] + [(x, "z") for x in agents])
        plan = Workflow(design, ["a", "z", *agents], "parallel")
        state, inputs, snapshots = job(), {}, []
        barrier = threading.Barrier(4, timeout=3)

        def invoke(agent, message, cancel, publish):
            inputs[agent] = message
            publish("partial " + agent)
            if agent in agents[:4]:
                barrier.wait()
            return step(agent)

        def save(line):
            snapshots.append((len(state["running_agents"]), state["partial"].copy()))

        plan.run(state, invoke, lambda: False, save)
        self.assertEqual(len(state["steps"]), 9)
        self.assertEqual(inputs["a"], "topic")
        self.assertEqual(inputs["c"], "A")
        self.assertEqual(json.loads(inputs["z"]), {a: a.upper() for a in agents})
        self.assertEqual(max(n for n, _ in snapshots), 4)
        self.assertTrue(any("b" in partial for _, partial in snapshots))
        self.assertEqual(state["partial"], {})

    def test_delegate_prunes_branches_and_replays_joins(self):
        design = graph(DIAMOND + [("d", "e"), ("b", "f")])
        history = [step("a", next=["c"]), step("c", next=["d"])]
        plan = Workflow(design, list("afedcb"), "delegate", history)
        self.assertEqual(set(plan.skipped), {"b", "f"})
        self.assertEqual(plan.ready, {"d": ["c"]})
        self.assertTrue(plan.message("d", "unused").startswith("C\n"))
        reply = plan.decode("d", step("d", output='{"output":"D","next":[]}'))
        plan.record(reply)
        self.assertEqual(plan.ready, {})
        self.assertEqual(set(plan.skipped), {"b", "f", "e"})
        self.assertEqual(plan.decode("e", step("e")), step("e", next=[]))

    def test_nonselected_parent_cannot_inject_input(self):
        plan = Workflow(graph(DIAMOND), list("abcd"), "delegate", [
            step("a", next=["b", "c"]), step("c", next=["d"])])
        self.assertEqual(plan.ready, {"b": ["a"]})
        plan.record(step("b", next=[]))
        self.assertEqual(plan.message("d", "unused"), "C")

    def test_reject_malformed_delegation_and_impossible_history(self):
        design = graph(DIAMOND)
        plan = Workflow(design, list("abcd"), "delegate")
        for reply in ("bad", "{}", '{"output":"A","next":[],"next":[]}',
                      '{"output":"A","next":["b","b"]}', '{"output":"A","next":["d"]}',
                      '{"output":"A","next":[[]]}', '{"output":" ","next":[]}'):
            with self.subTest(reply=reply), self.assertRaises(Problem):
                plan.decode("a", step("a", output=reply))
        for steps in ([step("a", next=["d"])], [step("a", next=[]), step("c", next=[])],
                      [step("a", next=["b", "c"]), step("c", next=["d"]), step("d", next=[])],
                      [step("a")], [step("a", next=[])] * 2, [step("a", output="", next=[])]):
            with self.subTest(steps=steps), self.assertRaises(Problem):
                Workflow(design, list("abcd"), "delegate", steps)

    def test_serialize_shared_writes(self):
        design = graph(DIAMOND, ["b", "c"])
        design["agents"]["b"]["resource_access"] = {"notes": "read"}
        plan = Workflow(design, list("abcd"), "parallel")
        state, counts = job(), []
        plan.run(state, lambda a, *_: step(a), lambda: False,
                 lambda _: counts.append(len(state["running_agents"])))
        self.assertEqual(max(counts), 1)
        self.assertEqual(len(state["steps"]), 4)

    def test_failure_drains_completed_peers_then_resumes_once(self):
        design = graph(DIAMOND)
        plan = Workflow(design, list("abcd"), "parallel")
        state, barrier = job(), threading.Barrier(2, timeout=3)

        def invoke(agent, message, cancel, publish):
            if agent in ("b", "c"):
                barrier.wait()
            if agent == "b":
                raise Problem("failed b")
            return step(agent)

        with self.assertRaisesRegex(Problem, "failed b"):
            plan.run(state, invoke, lambda: False, lambda _: None)
        self.assertEqual(state["steps"], [step("a"), step("c")])
        resume = Workflow(design, list("abcd"), "parallel", state["steps"])
        resume.run(state, lambda a, *_: step(a), lambda: False, lambda _: None)
        self.assertEqual([s["agent"] for s in state["steps"]], list("acbd"))

    def test_stop_prevents_downstream_calls(self):
        stop = threading.Event()
        plan = Workflow(graph(DIAMOND), list("abcd"), "parallel")
        state = job()

        def invoke(agent, message, cancel, publish):
            stop.set()
            self.assertTrue(cancel())
            return step(agent)

        plan.run(state, invoke, stop.is_set, lambda _: None)
        self.assertEqual(state["steps"], [step("a")])


class JobAdmissionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Path(tmp.name) / "db"
        Service(db)
        self.rt = Runtime(db)
        self.rt.enabled = True
        self.project = {"project_id": "test", "version": 1}
        write(self.rt.active, dict(self.project, generation="demo"))
        self.design = graph(DIAMOND, ["b", "c"])
        self.design["agents"]["c"]["resource_access"] = {"notes": "read"}
        for name, value in (("project", self.design), ("healthy", True), ("running", True), ("launch", None)):
            mock = patch.object(self.rt, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)
        alive = patch("backend.runtime.alive", return_value=True)
        lease = patch("backend.runtime.Runtime.worker_exited",return_value=False)
        lease.start()
        self.addCleanup(lease.stop)
        alive.start()
        self.addCleanup(alive.stop)

    def submit(self, agent, **extra):
        data = dict(self.project, path=[agent], input="topic", **extra)
        return self.rt.request("POST", "/run", json.dumps(data).encode())

    def test_max_jobs_readers_coexist_writers_block(self):
        self.assertEqual(self.submit("c")[0], 200)
        self.assertEqual(self.submit("b")[0], 409)
        self.assertEqual(self.submit("c")[0], 200)
        self.assertEqual(self.submit("a")[0], 200)
        self.assertEqual(self.submit("d")[0], 409)
        self.assertEqual(self.rt.request("POST", "/gateway", b'{"action":"stop"}')[0], 409)
        self.assertEqual(self.rt.request("POST", "/deploy", json.dumps(self.project).encode())[0], 409)
        self.assertEqual(self.rt.launch.call_count, 3)

    def test_invalid_stream_and_injected_steps(self):
        self.assertEqual(self.submit("a", stream=1)[0], 422)
        self.assertEqual(self.submit("a", stream=True)[0], 409)
        status, created = self.submit("a", steps=[step("a")], resumed_from="fake")
        self.assertEqual(status, 200)
        self.assertEqual(created["steps"], [])
        self.assertNotIn("resumed_from", created)

    def test_resume_uses_only_validated_snapshot(self):
        _, original = self.submit("a")
        url = "/jobs/" + original["id"] + "/resume"
        for status, steps in (("running", []), ("failed", [step("b")]), ("succeeded", [step("a")])):
            self.rt.store(dict(original, status=status, steps=steps))
            self.assertEqual(self.rt.request("POST", url, b"")[0], 409)
        self.rt.store(dict(original, status="stopped", steps=[step("a")]))
        status, new = self.rt.request("POST", url, b'{"input":"changed"}')
        self.assertEqual(status, 200)
        self.assertEqual(new["resumed_from"], original["id"])
        self.assertNotEqual(new["id"], original["id"])
        self.assertEqual(new["steps"], [step("a")])
        self.assertEqual(new["input"], "topic")
        write(self.rt.active, dict(self.project, generation="replacement"))
        self.assertEqual(self.rt.request("POST", url, b"")[0], 409)
