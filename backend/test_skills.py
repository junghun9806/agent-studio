"""Offline coverage of assignment, prompt disclosure and operator approval."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import deployment, designer, skills
from .openclaw_cli import RuntimeErrorResponse

ACTOR = "search-planner"
OTHER = "evidence-reviewer"
ROUTE = {"kind": "skill", "skill": "chart"}


class SkillsTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        example = Path(__file__).resolve().parents[1] / "agent-designer/examples/task-review.json"
        self.design = json.loads(example.read_text())
        self.design["skill_library"] = {"chart": {
            "v1": "---\ndescription: Draw a chart\n---\nPublish the labelled chart.",
            "v2": "Draft text",
        }}
        self.agent = self.design["agents"][ACTOR]
        self.agent.update(skill_refs={"chart": "v1"}, role="Never publish the chart.")
        self.design["agents"]["review-writer"]["skill_refs"] = {"chart": "v1"}
        designer.validate(self.design)

    def test_preview_discloses_only_selected_version(self):
        default = skills.preview(self.design, ACTOR)
        self.assertEqual(default["kind"], "direct")
        self.assertEqual(default["available"], [{"id": "chart", "version": "v1", "description": "Draw a chart"}])
        self.assertNotIn("labelled chart", json.dumps(default))
        self.assertEqual(skills.instruction(self.design, default), "")
        selected = skills.preview(self.design, ACTOR, ROUTE)
        self.assertIn("labelled chart", selected["procedure"])
        self.assertNotIn("Draft text", json.dumps(selected))
        self.assertTrue(selected["conflicts"])
        self.assertIn("procedures/chart/v1/SKILL.md", selected["files"])
        self.assertEqual(skills.available(self.design, OTHER), [])
        self.assertEqual(skills.plan(self.design, ACTOR, {"kind": "handoff", "target": OTHER})["target"], OTHER)

    def test_reject_invalid_routes_and_refs(self):
        for agent, route in [(OTHER, ROUTE), (ACTOR, {"kind": "handoff", "target": "review-writer"}),
                             (ACTOR, dict(ROUTE, use="confirmed")), (ACTOR, {})]:
            with self.assertRaises(RuntimeErrorResponse):
                skills.plan(self.design, agent, route)
        for refs in [[], {"chart": "missing"}, {"../chart": "v1"}, {"chart": []}]:
            self.agent["skill_refs"] = refs
            with self.assertRaises(ValueError):
                designer.validate(self.design)
        self.agent.update(skill_refs={"chart": "v1"}, skills={"chart": "Local"})
        with self.assertRaises(ValueError):
            designer.validate(self.design)

    def test_evidence_is_specific_to_agent_and_version(self):
        choice = skills.plan(self.design, ACTOR, ROUTE)
        event = dict(event="skill_used", skill="chart", agent=ACTOR, version="v1")
        for value in [None, "Used chart", dict(event, version="v2"), dict(event, agent=OTHER)]:
            self.assertEqual(skills.history(choice, value)["use"], "unknown")
        self.assertEqual(skills.history(choice, event)["use"], "confirmed")

    def test_preview_matches_whole_deployment_and_separates_agent_approval(self):
        other = self.design["agents"][OTHER]
        other["skills"] = {"report": "Read appendix", "draft": "Unapproved"}
        other["github_skills"] = {"report": {
            "repository": "org/repo", "revision": "a" * 40, "path": "report/SKILL.md",
            "files": {"notes/appendix.txt": "YWJj"},
        }}
        designer.validate(self.design)
        policy = {"design_sha256": deployment._digest(self.design),
                  "skills": {"review-writer": ["chart"], OTHER: ["report"]},
                  "resources": {"unused": "/private/mock-folder"}}
        with TemporaryDirectory() as folder:
            root = Path(folder) / "deployment"
            path = Path(folder) / "mock-policy.json"
            path.write_text(json.dumps(policy))
            os.environ["STUDIO_OPENCLAW_POLICY"] = str(path)
            report = skills.preview(self.design, ACTOR, ROUTE)
            deployment.build_deployment(self.design, root, 19040, "mock", "provider/model")
            actual = {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}
            self.assertEqual(actual, set(report["required_files"] + report["approved_files"]))
            self.assertEqual(report["pending_files"], [f"workspaces/{OTHER}/skills/draft/SKILL.md"])
            self.assertEqual(len(report["files"]), len(actual) + 1)
            self.assertIn("procedures/chart/v1/SKILL.md", report["approved_files"])
            self.assertFalse(report["skill_approved"])
            self.assertTrue(skills.preview(self.design, "review-writer", ROUTE)["skill_approved"])
            for private in (folder, "/private/mock-folder", policy["design_sha256"]):
                self.assertNotIn(private, json.dumps(report))
            other["role"] += " Changed"
            stale = skills.preview(self.design, ACTOR)
            self.assertEqual(stale["approved_files"], [])
            self.assertEqual(set(stale["pending_files"]), set(report["approved_files"] + report["pending_files"]))

    def test_approval_installs_once_without_tools_or_sandbox(self):
        choice = skills.plan(self.design, ACTOR, ROUTE)
        with TemporaryDirectory() as folder:
            base = Path(folder)
            def build(name):
                return deployment.build_deployment(self.design, base / name, 19040, "mock", "provider/model")
            initial = build("initial")
            with self.assertRaises(RuntimeErrorResponse):
                skills.require_approval(choice, initial["installed_skills"])
            self.assertFalse((base / "initial/procedures").exists())
            policy = base / "policy.json"
            policy.write_text(json.dumps({"design_sha256": initial["design_sha256"],
                                          "skills": {ACTOR: ["chart"], "review-writer": ["chart"]}}))
            os.environ["STUDIO_OPENCLAW_POLICY"] = str(policy)
            approved = build("approved")
            skills.require_approval(choice, approved["installed_skills"])
            self.assertFalse(approved["sandbox"])
            root = base / "approved"
            self.assertEqual(list(root.rglob("SKILL.md")), [root / "procedures/chart/v1/SKILL.md"])
            config = json.loads((root / "openclaw.json").read_text())
            self.assertEqual(config["tools"]["deny"], ["*"])
            self.assertEqual(config["agents"]["entries"][ACTOR]["skills"], [])
            self.assertEqual(deployment.import_config(root / "openclaw.json")["skill_library"],
                             self.design["skill_library"])
            self.design["skill_library"]["chart"]["v1"] += "Changed"
            self.assertEqual(build("changed")["installed_skills"][ACTOR], [])
