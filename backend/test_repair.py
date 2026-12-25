"""Synthetic adaptive revision histories. No model or repository required."""
import json
from types import SimpleNamespace
import unittest

from . import repair


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.job = dict(round=1, rounds=[], reviews=[], tokens_used=93, elapsed=8)
        self.edits = [dict(file="view", before="old", after="updated"),
                      dict(file="test", before="empty", after="assert width")]
        self.step = dict(issue="width", reproduction="Resize to 360px", files=["view"],
                         acceptance="No horizontal scrollbar at 360px")

    def revise(self, issues, reports=(), checks=None, tree="tree", objection=None):
        job = self.job
        developer = dict(agent="developer", output=json.dumps(dict(edits=self.edits)),
                         _candidate_tree=tree)
        steps = [*job.get("steps", []), developer, dict(agent="qc", draft_tests=reports, output=json.dumps(objection or dict(verdict="pass")))]
        job["steps"] = steps
        plan = SimpleNamespace(order=["planner", "developer", "qc"],
                               children=dict(planner=["developer"], developer=["qc"], qc=[]),
                               done={s["agent"]: s for s in steps}, selection=dict(paths=["view","test","extra"]))
        review = dict(round=job["round"], targets=["developer"], issues=issues,
                      feedback="Reproduce the viewport failure", checks=checks or {})
        job["reviews"].append(review)
        repair.advance(job, plan, review, dict(packet=dict(excerpts=["view","test","extra","denied"])))
        self.assertEqual(job["steps"], [])
        self.assertEqual(job["feedback"]["previous"]["developer"], developer["output"])
        return job["feedback"]["repair"]

    def plan(self, steps):
        repair.validate_plan(self.job, steps)
        self.job["steps"] = [dict(agent="planner", output=json.dumps(dict(steps=steps)))]

    def test_partial_fix_then_regression(self):
        self.revise(["width", "height"])
        height = dict(self.step, issue="height", reproduction="Resize to 320px high",
                      acceptance="Footer reachable by scrolling")
        self.plan([self.step, height])
        self.edits[0]["after"] = "fixed width"
        context = self.revise(["height"], checks=dict(width=True, height=False), tree="partial")
        self.assertEqual(context["resolved_issues"], ["width"])
        self.assertEqual(context["regression_tests"], {"width": self.step["acceptance"]})
        self.assertEqual(context["passed_checks"], ["width"])
        self.assertEqual(context["candidate_tree"], "partial")
        self.plan([height])
        self.edits[0]["after"] = "height fixed but width broken"
        context = self.revise(["width"], checks=dict(width=False, height=True), tree="regression")
        self.assertEqual(context["reopened_issues"], ["width"])
        self.assertEqual(context["resolved_issues"], ["height"])
        self.assertEqual(context["passed_checks"], ["height"])
        self.assertEqual(context["regression_tests"], {"height": height["acceptance"]})
        self.assertEqual((self.job["tokens_used"], self.job["elapsed"]), (93, 8))
        planner = json.loads(repair.brief(self.job, "planner", "{}"))
        self.assertEqual(planner["revision"]["issues"], ["width"])
        self.assertNotIn("broken", json.dumps(planner))
        self.plan([self.step])
        for agent in ("developer", "reviewer", "qc", "maintainer"):
            prompt = json.loads(repair.brief(self.job, agent, '{"input":"current"}'))
            self.assertEqual(prompt["input"], "current")
            self.assertEqual(prompt["repair_steps"], [self.step])

    def test_incomplete_or_duplicate_plan_and_unplanned_changes(self):
        self.revise(["width", "height"])
        height = dict(self.step, issue="height")
        for bad in ([], ["plan"], [height], [height, height], [height, dict(self.step, files=[])],
                    [height, dict(self.step, acceptance=" ")], [height, dict(self.step, reproduction=None)]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.plan(bad)
        self.plan([height, self.step])
        repair.validate_edits(self.job, [dict(self.edits[0], after="fixed"), self.edits[1]])
        for candidate in (self.edits[:1], [self.edits[0], dict(self.edits[1], after="skip")],
                          [*self.edits, dict(file="extra")]):
            with self.assertRaises(ValueError):
                repair.validate_edits(self.job, candidate)

    def test_expansion_requires_new_specific_evidence_on_matching_tree(self):
        report = dict(tree="tree", matches_final=True, passed=False, kind="test_failure",
                      locations=["extra:7", "denied:4", "outside:5"])
        reports = [dict(report, locations=["extra:9"], **change) for change in (
            dict(matches_final=False), dict(tree="other"), dict(kind="timeout"), dict(passed=True))]
        context = self.revise(["width"], [report, *reports])
        self.assertEqual(context["new_failure_sites"], {"extra": ["extra:7"]})
        for evidence in ([], ["trust me"], ["extra:9"], "extra:7"):
            with self.assertRaises(ValueError):
                self.plan([dict(self.step, files=["extra"], evidence=evidence)])
        self.plan([dict(self.step, files=["extra"], evidence=["extra:7"])])
        repair.validate_edits(self.job, [*self.edits, dict(file="extra")])
        self.assertFalse(self.revise(["width"], [report])["new_failure_sites"])

    def test_maintainer_omission_keeps_independent_objection(self):
        objection = dict(verdict="revise", repair=dict(issue="Height", feedback="Check footer"))
        context = self.revise(["width"], objection=objection)
        self.assertEqual(context["objections"]["qc"], dict(issue="height", feedback="Check footer"))
        self.assertEqual(self.job["reviews"][0]["issues"], ["width"])
        with self.assertRaises(ValueError):
            self.plan([self.step])
        self.plan([self.step, dict(self.step, issue="height")])
        self.assertEqual(self.revise(["width"])["resolved_issues"], ["height"])

    def test_legacy_feedback(self):
        job = dict(feedback={"issues": ["legacy"]})
        repair.validate_plan(job, ["plan"])
        repair.validate_edits(job, self.edits)
        self.assertEqual(repair.brief(job, "planner", "original"), "original")


class ManualRevisionTests(unittest.TestCase):
    def setUp(self):
        from . import roadmap
        from .workflow import Workflow
        paths = ["frontend/graph.js", "frontend/graph.test.mjs"]
        scope = dict(components=[dict(kind="local_style", verified_paths=paths)])
        preview = roadmap.improvement.team_preview(scope, paths)
        selection = dict(version=1, level=preview["level"], roles=preview["roles"],
                         task="1.1", base="a"*40, paths=paths, scope=scope)
        self.plan = Workflow(roadmap.team(), roadmap.improvement.PATH, "parallel", selection=selection)
        self.job = dict(input="{}", steps=[], partial={}, running_agents=[], skipped=[],
                        loop=roadmap.rules(), status="succeeded", stop_reason="round_limit",
                        reviews=[dict(round=1, issues=["width"])], round=1, rounds=[],
                        tokens_used=93, elapsed=8, _roadmap_draft=selection)
        self.request = dict(note="Check width at 360px", targets=["planner"])

        def invoke(agent, *_):
            answer = dict(verdict="pass")
            if agent == "developer":
                answer = dict(edits=[dict(file=paths[0], before="x", after="y")])
            if agent == "qc":
                answer = dict(verdict="revise", repair=dict(issue="height", feedback="Check footer"))
            step = dict(agent=agent, output=json.dumps(answer), status="final")
            if agent in ("developer", "reviewer", "qc"):
                step["draft_tests"] = [dict(matches_final=True, passed=True,
                                             optional_checks_skipped=False, tree="prior-tree")]
            return step

        self.plan.run(self.job, invoke, lambda: False, lambda _: None)

    def test_manual_revision_replans_omitted_role_and_preserves_review(self):
        from . import quality
        from .workflow import Problem
        with self.assertRaises(Problem):
            quality.continuation(dict(self.job, approved=True), self.request, self.plan)
        prior = json.loads(json.dumps(self.job["steps"]))
        child = quality.continuation(self.job, self.request, self.plan)
        self.assertEqual(child["rounds"], [prior])
        self.assertEqual(child["steps"], [])
        self.assertEqual(child["_roadmap_draft"]["level"], 3)
        self.assertEqual(child["reviews"][0]["issues"], ["width"])
        self.assertEqual(child["feedback"]["issues"], ["height", "width"])
        self.assertEqual(child["feedback"]["repair"]["candidate_tree"], "prior-tree")
        self.assertEqual(child["feedback"]["previous"], {"developer": prior[0]["output"]})
        self.assertEqual((child["round"], child["tokens_used"], child["elapsed"]), (2, 93, 8))

    def test_manual_note_requires_plan_even_when_all_checks_passed(self):
        from . import quality
        self.job.update(stop_reason="passed", reviews=[dict(round=1, issues=[])])
        self.plan.done["qc"]["output"] = '{"verdict":"pass"}'
        child = quality.continuation(self.job, self.request, self.plan)
        self.assertEqual(child["feedback"]["issues"], ["operator-revision-1"])
        self.assertEqual(child["feedback"]["feedback"], self.request["note"])

    def test_budget_only_continuation_preserves_current_round(self):
        from . import quality
        self.job["stop_reason"] = "token_limit"
        original = json.loads(json.dumps(self.job))
        child = quality.continuation(self.job, dict(limits=dict(max_tokens=2000000)), self.plan)
        for key in ("steps", "round", "rounds", "_roadmap_draft", "reviews", "elapsed", "tokens_used"):
            self.assertEqual(child[key], original[key])
        self.assertNotIn("feedback", child)
        self.assertNotIn("escalations", child)

    def test_repeat_gate_includes_issue_omitted_by_maintainer(self):
        from . import quality
        report = dict(decision="revise", targets=["developer"], issues=["width"],
                      scores=dict(correctness=80, coverage=80), critical_errors=0, feedback="Check width")
        self.plan.done["maintainer"]["output"] = json.dumps(report)
        self.job["reviews"] = []
        first = quality.evaluate(self.job, self.plan)
        self.assertEqual(first["issues"], ["height", "width"])
        self.job.update(round=2, reviews=[first])
        self.plan.done["maintainer"]["output"] = json.dumps(dict(report, issues=["color"]))
        second = quality.evaluate(self.job, self.plan)
        self.assertEqual(second["reason"], "repeated_objection")
        self.assertEqual(second["issues"], ["color", "height"])
        self.plan.selection = None
        self.assertEqual(quality.evaluate(self.job, self.plan)["issues"], ["color"])
