"""Scripted task choices exercise the real scheduler without a Gateway."""
import unittest

from .test_workflow import DIAMOND, graph, job, step
from .workflow import Problem, Workflow, plan_route


class AdaptiveWorkflowTests(unittest.TestCase):
    def test_capacity_is_shared_by_parallel_branches(self):
        design = graph(DIAMOND)
        for cap, expected in [(1, 1), (2, 2)]:
            state = job()
            active = []
            Workflow(design, list("abcd"), "parallel").run(
                state, lambda agent, *_: step(agent), lambda: False,
                lambda _: active.append(len(state["running_agents"])), concurrent=cap)
            self.assertEqual(max(active), expected)
            self.assertEqual(len(state["steps"]), 4)
        for invalid in (0, -1, True, 1.2):
            with self.assertRaises(Problem):
                Workflow(design, ["a"], "parallel").run(
                    job(), self.fail, lambda: False, self.fail, concurrent=invalid)

    def test_explicit_handoff_must_reach_selected_recipient(self):
        design = graph(DIAMOND)
        route = dict(kind="handoff", target="c")
        for path, mode in [(["a"], "parallel"), (["a", "b"], "sequential"),
                           (["a", "c"], "delegate")]:
            with self.assertRaises(Problem):
                plan_route(design, path, mode, route)
        state = dict(job(), route=route)
        calls = []
        def invoke(agent, message, *_):
            calls.append((agent, message))
            return step(agent)
        Workflow(design, ["a", "c"], "sequential").run(
            state, invoke, lambda: False, lambda _: None)
        self.assertEqual(calls, [("a", "topic"), ("c", "A")])
        self.assertEqual(state["steps"][0]["route"]["target"], "c")

    def test_skill_injected_once_and_independent_review_retained(self):
        design = graph([("analyst", "reviewer")])
        design["skill_library"] = {"chart": {"1.0": "Plot measured units.", "2.0": "Other version."}}
        design["agents"]["analyst"].update(skills={}, skill_refs={"chart": "1.0"})
        path = ["analyst", "reviewer"]
        route = plan_route(design, path, "sequential", dict(kind="skill", skill="chart"))
        state = dict(job(), route=route)
        calls = []
        def invoke(agent, message, *_):
            calls.append((agent, message))
            return step(agent, output="Claimed skill use", route={"use": "confirmed"})
        Workflow(design, path, "sequential").run(
            state, invoke, lambda: bool(state["steps"]), lambda _: None)
        self.assertEqual(len(calls), 1)
        self.assertIn("Plot measured units.", calls[0][1])
        self.assertNotIn("Other version.", calls[0][1])
        self.assertEqual(state["steps"][0]["route"], dict(route, use="unknown"))
        state["route"]["reason"] = "A translated explanation."
        Workflow(design, path, "sequential", state["steps"]).run(
            state, invoke, lambda: False, lambda _: None)
        self.assertEqual(calls[1:], [("reviewer", "Claimed skill use")])
        self.assertNotIn("route", state["steps"][1])

        design["agents"]["analyst"]["skill_refs"]["chart"] = "2.0"
        with self.assertRaises(Problem):
            plan_route(design, path, "sequential", route)
        with self.assertRaises(Problem):
            plan_route(design, ["reviewer"], "parallel", dict(kind="skill", skill="chart"))

    def test_direct_choice_does_not_load_procedure(self):
        design = graph([("a", "b")])
        design["agents"]["a"]["skills"] = {"chart": "Plot measured units."}
        state = dict(job(), route=dict(kind="direct"))
        messages = []
        def invoke(agent, message, *_):
            messages.append(message)
            return step(agent)
        Workflow(design, ["a"], "parallel").run(
            state, invoke, lambda: False, lambda _: None)
        self.assertEqual(messages, ["topic"])
        self.assertEqual(state["steps"][0]["route"]["kind"], "direct")

    def test_runtime_evidence_is_bound_to_the_selected_version(self):
        design = graph([("a", "b")])
        design["agents"]["a"]["skills"] = {"chart": "Plot measured units."}
        route = plan_route(design, ["a"], "parallel", dict(kind="skill", skill="chart"))
        for version, use in [(route["version"], "confirmed"), ("stale", "unknown")]:
            state = dict(job(), route=route)
            evidence = dict(event="skill_used", agent="a", skill="chart", version=version)
            Workflow(design, ["a"], "parallel").run(
                state, lambda agent, *_: step(agent, skill_evidence=evidence),
                lambda: False, lambda _: None)
            self.assertEqual(state["steps"][0]["route"]["use"], use)
            self.assertNotIn("skill_evidence", state["steps"][0])
            Workflow(design, ["a"], "parallel", state["steps"]).run(
                state, self.fail, lambda: False, self.fail)

    def test_selection_must_include_both_route_participants(self):
        from .improvement import PATH, design, team_preview
        team = design()
        team["agents"]["planner"]["skills"]["outline"] = "Outline changes."
        paths = ["frontend/graph.js", "frontend/graph.test.mjs"]
        for component, route in [
            (dict(kind="local_style", verified_paths=paths), dict(kind="skill", skill="outline")),
            (dict(kind="ordinary_feature", paths=paths), dict(kind="handoff", target="qa")),
        ]:
            scope = dict(components=[component])
            preview = team_preview(scope, paths)
            selection = dict(version=1, level=preview["level"], roles=preview["roles"],
                             task="1.1", base="a"*40, paths=paths, scope=scope)
            resolved = plan_route(team, PATH, "parallel", route)
            with self.assertRaises(Problem):
                plan_route(team, PATH, "parallel", route, selection=selection)
            workflow = Workflow(team, PATH, "parallel", selection=selection)
            with self.assertRaises(Problem):
                workflow.run(dict(job(), route=resolved), self.fail, lambda: False, self.fail)
            if preview["level"] == 2:
                allowed = plan_route(team, PATH, "parallel", dict(kind="handoff", target="developer"),
                                     selection=selection)
                self.assertEqual(allowed["target"], "developer")
