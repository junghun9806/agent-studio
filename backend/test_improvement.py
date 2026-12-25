"""Exercise the scheduler, review decisions and feedback loop with scripted replies."""
from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from . import improvement as team, quality
from .workflow import Workflow
from .deployment import build_deployment


class ImprovementTests(unittest.TestCase):
    def test_models_in_deployment(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "deploy"
            build_deployment(team.design(), root, 19101, "dummy-test-only", team.SOL)
            config = json.loads((root/"openclaw.json").read_text())
            agents = config["agents"]["entries"]
            self.assertEqual({key for key,a in agents.items() if a["model"] == team.ASTRA},
                             {"planner", "architect", "maintainer"})
            self.assertEqual(sum(a["model"] == team.SOL for a in agents.values()), 4)

    def test_review_repair_and_next_cycle(self):
        old = "def label():\n    return 'ok'\n"
        new = old.replace("'ok'", "'Ready'")
        packet = team.request("backend/sample.py", old, "Use a clear status label")
        job = dict(id="local-test", input=json.dumps(packet), steps=[], running_agents=[],
                   partial={}, reviews=[], rounds=[], round=1, path=team.PATH, loop=team.policy())
        calls = Counter()

        def respond(agent, message, cancel, publish):
            calls[agent] += 1
            first = job["round"] == 1
            payload = quality.prompt(job, plan, agent, message)
            reply = {}
            if agent == "developer":
                if not first:
                    self.assertIn("Use sentence case", payload)
                reply = dict(before="'ok'", after="'READY'" if first else "'Ready'")
            if agent in ("reviewer", "qc"):
                reply = dict(verdict="revise" if agent == "qc" and first else "pass")
            if agent == "maintainer":
                reply = dict(decision="revise" if first else "author_review", critical_errors=0,
                             scores=dict(correctness=99, coverage=95), issues=["case"] if first else [],
                             targets=["developer"] if first else [], feedback="Use sentence case" if first else "",
                             next_goal="Check the label with a screen reader")
            return dict(agent=agent, output=json.dumps(reply))

        for expected in ("retry", "pass"):
            plan = Workflow(team.design(), team.PATH, "parallel", job["steps"])
            plan.run(job, respond, lambda: False, lambda _: None)
            result = quality.evaluate(job, plan)
            self.assertEqual(result["action"], expected)
            job["reviews"].append(result)
            if expected == "retry":
                quality.advance(job, plan, result)
        self.assertEqual(calls, dict(planner=1, architect=1, qa=1, developer=2,
                                     reviewer=2, qc=2, maintainer=2))
        job.update(status="succeeded", stop_reason="passed")
        change = team.candidate(packet, job)
        with TemporaryDirectory() as tmp:
            file = Path(tmp)/packet["file"]
            file.parent.mkdir()
            file.write_text(old)
            subprocess.run(["git", "apply", "-"], input=change["patch"].encode(), cwd=tmp, check=True)
            self.assertEqual(file.read_text(), new)
        for content, approval in [(new, False), (old, True)]:
            with self.assertRaises(ValueError):
                team.follow_up(change, content, approval)
        next_task = team.follow_up(change, new, True)
        self.assertEqual(next_task["previous"], job["id"])
        self.assertEqual(next_task["source"], new)
        self.assertEqual(next_task["goal"], change["next_goal"])
        self.assertIsNone(team.follow_up(dict(change, next_goal=""), new, True))
        with self.assertRaises(ValueError):
            team.candidate(packet, dict(job, stop_reason="token_limit"))

    def test_risk_classifier_scope_and_paths(self):
        local = {"components": [{"kind": "local_wording",
                                 "verified_paths": ["frontend/label.html"]}]}
        feature = {"components": [{"kind": "ordinary_feature"}]}
        self.assertEqual(team.classify_risk(local, ["frontend/label.html"]), 1)
        self.assertEqual(team.classify_risk({"components": [
            {"kind": "local_style", "verified_paths": ["frontend/theme.css"]}]},
            ["frontend/theme.css"]), 1)
        self.assertEqual(team.classify_risk(feature, ["backend/sample.py"]), 2)
        disjoint = {"components": local["components"] + [
            {"kind": "local_style", "verified_paths": ["frontend/theme.css"]}]}
        self.assertEqual(team.classify_risk(disjoint,
                         ["frontend/label.html", "frontend/theme.css"]), 1)
        mixed = {"components": local["components"] + [
            {"kind": "ordinary_feature", "paths": ["backend/sample.py"]}]}
        self.assertEqual(team.classify_risk(mixed,
                         ["frontend/label.html", "backend/sample.py"]), 2)
        self.assertEqual(team.classify_risk({"components": local["components"] +
                             feature["components"]}, ["frontend/label.html"]), 2)
        for kind in ("permissions", "credentials", "storage", "execution",
                     "routing", "release", "team_policy"):
            for components in ([{"kind": kind}, {"kind": "ordinary_feature"}],
                               [{"kind": "ordinary_feature"}, {"kind": kind}],
                               local["components"] + [{"kind": kind}],
                               [{"kind": kind}] + local["components"]):
                with self.subTest(kind=kind, components=components):
                    self.assertEqual(team.classify_risk({"components": components},
                                                         ["frontend/label.html"]), 3)
        for path in ("backend/improvement.py", "backend/permissions.py",
                     "backend/Auth.py", "frontend/Permissions.js",
                     "backend/credentials.py", "backend/storage.py",
                     "backend/execution.py", "backend/routing.py",
                     "backend/release.py", "backend/workflow.py", "studio.py"):
            with self.subTest(path=path):
                self.assertEqual(team.classify_risk(feature, ["frontend/label.html", path]), 3)
                self.assertEqual(team.classify_risk({"components": [{"kind": "local_style",
                    "verified_paths": [path]}]}, [path]), 3)

    def test_risk_classifier_rejects_unverified_or_misleading_input(self):
        path = ["frontend/label.html"]
        for scope in (None, {}, {"components": []}, {"components": "local_style"},
                      {"components": [{"kind": "unknown"}]},
                      {"components": [{"kind": "local_wording"}]},
                      {"components": [{"kind": "local_wording", "verified": True,
                                       "verified_paths": path}]},
                      {"components": [{"kind": "ordinary_feature", "claimed_level": 1}]},
                      {"components": [{"kind": "ordinary_feature"}, {"kind": "unknown"}]}):
            with self.subTest(scope=scope):
                self.assertEqual(team.classify_risk(scope, path), 3)
        local = {"components": [{"kind": "local_wording", "verified_paths": path}]}
        for proposed in ([], ["frontend/other.html"],
                         ["frontend/label.html", "backend/new.py"],
                         ["frontend/label.html", "backend/improvement.py"],
                         ["frontend/../label.html"], ["/frontend/label.html"],
                         ["frontend\\label.html"], ["frontend//label.html"],
                         ["unknown/label.html"], [None]):
            with self.subTest(proposed=proposed):
                self.assertEqual(team.classify_risk(local, proposed), 3)
        self.assertEqual(team.classify_risk({"components": [{"kind": "ordinary_feature",
                         "paths": path}]}, path + ["backend/sample.py"]), 3)
        self.assertEqual(team.classify_risk({"components": [{"kind": "local_style",
                         "verified_paths": ["backend/sample.py"]}]}, path), 3)
        self.assertEqual(team.classify_risk(None, path), 3)  # legacy packet
        packet = team.request("backend/sample.py", "x\n", "Only a tiny wording edit")
        packet.update(claimed_level=1, verified=True)
        self.assertEqual(team.classify_risk(None, [packet["file"]]), 3)
        self.assertEqual(team.classify_risk({"components": [{"kind": "storage"}]},
                                            ["frontend/label.html"]), 3)

    def test_risk_classifier_determinism_and_existing_gates(self):
        paths = ["frontend/label.html", "frontend/theme.css"]
        scope = {"components": [{"kind": "local_style", "verified_paths": paths[:]}]}
        original = json.dumps((scope, paths))
        self.assertEqual(team.classify_risk(scope, paths), 1)
        self.assertEqual(team.classify_risk(scope, paths[::-1] + paths[:1]), 1)
        self.assertEqual(team.classify_risk(scope, paths), 1)
        self.assertEqual(json.dumps((scope, paths)), original)
        self.assertEqual(team.classify_risk({"components": scope["components"] +
                          [{"kind": "ordinary_feature"}]}, paths), 2)
        self.assertEqual(team.classify_risk({"components": scope["components"] +
                          [{"kind": "ordinary_feature"}, {"kind": "release"}]}, paths), 3)
        self.assertEqual(team.policy()["reviewers"], ["reviewer", "qc"])
        self.assertEqual(team.PATH, ["planner", "architect", "qa", "developer",
                                     "reviewer", "qc", "maintainer"])

    def test_team_preview_levels_and_publication_requirements(self):
        cases = [
            ({"components": [{"kind": "local_wording",
                              "verified_paths": ["frontend/label.html"]}]},
             ["frontend/label.html"], 1, ["developer"], "verified_local_change"),
            ({"components": [{"kind": "ordinary_feature"}]},
             ["backend/sample.py"], 2, ["planner", "developer", "reviewer"],
             "ordinary_feature"),
            ({"components": [{"kind": "team_policy"}]},
             ["backend/improvement.py"], 3, team.PATH[:], "sensitive_scope"),
        ]
        before_path = team.PATH[:]
        before_links = team.LINKS[:]
        before_policy = team.policy()
        before_design = team.design()
        checks = {"passing_job", "full_seven_role_path", "matching_input",
                  "independent_reviewer_approval", "independent_qc_approval",
                  "candidate_validation", "human_acceptance"}
        publications = []
        with (patch.object(team, "request", side_effect=AssertionError("request")),
              patch.object(team, "candidate", side_effect=AssertionError("candidate")),
              patch.object(team, "follow_up", side_effect=AssertionError("follow_up")),
              patch.object(Workflow, "run", side_effect=AssertionError("run")),
              patch.object(team, "design", wraps=team.design) as design,
              patch.object(team, "policy", wraps=team.policy) as policy,
              patch("backend.test_improvement.build_deployment",
                    side_effect=AssertionError("deployment"))):
            for scope, paths, level, roles, reason in cases:
                original = json.dumps((scope, paths))
                preview = team.team_preview(scope, paths)
                self.assertEqual(preview["level"], team.classify_risk(scope, paths))
                self.assertEqual(preview["level"], level)
                self.assertIn(reason, preview["reasons"])
                self.assertEqual(preview["roles"], roles)
                self.assertEqual(preview["automated_tests"],
                                 {"required": True, "evaluated": False})
                self.assertTrue(preview["preview_only"])
                publications.append(json.loads(json.dumps(preview["publication_checks"])))
                self.assertEqual({item["check"] for item in publications[-1]}, checks)
                self.assertTrue(all(item == {"check": item["check"], "required": True,
                                             "evaluated": False} for item in publications[-1]))
                self.assertEqual(json.dumps((scope, paths)), original)
                self.assertEqual(team.team_preview(scope, paths), preview)
                preview["roles"].clear()
                preview["reasons"].clear()
                preview["publication_checks"][0]["check"] = "changed"
                preview["automated_tests"]["required"] = False
                again = team.team_preview(scope, paths)
                self.assertEqual(again["roles"], roles)
                self.assertIn(reason, again["reasons"])
                self.assertEqual({item["check"] for item in again["publication_checks"]}, checks)
                self.assertTrue(again["automated_tests"]["required"])
            design.assert_not_called()
            policy.assert_not_called()
        self.assertEqual(publications[0], publications[1])
        self.assertEqual(publications[1], publications[2])
        self.assertEqual(team.PATH, before_path)
        self.assertEqual(team.LINKS, before_links)
        self.assertEqual(team.policy(), before_policy)
        self.assertEqual(team.design(), before_design)

    def test_team_preview_escalation_and_classifier_compatibility(self):
        local = {"components": [{"kind": "local_wording",
                                 "verified_paths": ["frontend/label.html"]}]}
        cases = [
            (None, ["frontend/label.html"], "unverified_scope"),
            ({"components": [{"kind": "unknown"}]},
             ["frontend/label.html"], "unknown_scope"),
            ({"components": [{"kind": "ordinary_feature", "claimed_level": 1}]},
             ["frontend/label.html"], "invalid_component"),
            (local, ["frontend/label.html", "backend/new.py"], "uncovered_paths"),
            (local, ["frontend/label.html", "backend/improvement.py"],
             "uncovered_paths"),
            ({"components": [{"kind": "ordinary_feature"}]},
             ["backend/Workflow.py"], "sensitive_path"),
            ({"components": [{"kind": "ordinary_feature"}, {"kind": "release"}]},
             ["backend/sample.py"], "sensitive_scope"),
            (local, ["frontend/../label.html"], "invalid_paths"),
            ({"components": local["components"] + [{"kind": "ordinary_feature"}]},
             ["frontend/label.html"], "ordinary_feature"),
        ]
        for scope, paths, reason in cases:
            with self.subTest(scope=scope, paths=paths):
                preview = team.team_preview(scope, paths)
                self.assertEqual(preview["level"], team.classify_risk(scope, paths))
                self.assertIn(reason, preview["reasons"])
                self.assertEqual(preview["roles"], team.PATH if preview["level"] == 3
                                 else ["planner", "developer", "reviewer"])
        self.assertEqual(team.team_preview(None, ["backend/sample.py"])["level"], 3)

    def test_restrict_inputs(self):
        for name in ["../notes", "data/secrets.py", "backend/../app.py", "/tmp/a.js", ".env"]:
            with self.assertRaises(ValueError):
                team.request(name, "x", "check")
        with self.assertRaises(ValueError):
            team.request("backend/loop.py", "x"*32000, "check")
