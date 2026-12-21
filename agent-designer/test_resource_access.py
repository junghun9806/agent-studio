import json
import shutil
import unittest
from pathlib import Path
from uuid import uuid4

from design import export_design, group_agents, promote_group, remove_resource, resolve_access, save_design, set_agent_access, validate


STUDIO = Path(__file__).resolve().parent


class ResourceAccessTest(unittest.TestCase):
    def setUp(self):
        path = STUDIO / "examples" / "experiment-analysis.json"
        self.design = validate(json.loads(path.read_text(encoding="utf-8")))

    def mode(self, agent, folder):
        return resolve_access(self.design, agent, folder)[0]

    def test_only_published_results_reach_analysis(self):
        self.assertEqual(self.mode("experimenter", "experiment-raw"), "write")
        self.assertEqual(self.mode("experimenter", "experiment-results"), "write")
        for agent in ("analyst", "reviewer"):
            self.assertEqual(self.mode(agent, "experiment-raw"), "none")
            self.assertEqual(self.mode(agent, "experiment-results"), "read")
        self.assertEqual(self.mode("external-analyst", "experiment-results"), "none")

    def test_agent_override_and_recipient_limit(self):
        self.assertEqual(self.mode("analyst", "analysis-notes"), "write")
        self.assertEqual(self.mode("reviewer", "analysis-notes"), "read")
        self.design["agents"]["analyst"]["resource_access"] = {
            "experiment-results": "write",
            "experiment-raw": "read",
        }
        self.assertEqual(self.mode("analyst", "experiment-results"), "read")
        self.assertEqual(self.mode("analyst", "experiment-raw"), "none")
        self.design["agents"]["analyst"]["resource_access"]["experiment-results"] = "none"
        self.assertEqual(self.mode("analyst", "experiment-results"), "none")
        self.design["groups"]["analysis"]["agents"].remove("analyst")
        self.design["groups"]["other-project"]["agents"].append("analyst")
        self.assertEqual(self.mode("analyst", "analysis-notes"), "none")

    def test_resource_removal_clears_overrides(self):
        remove_resource(self.design, "analysis-notes")
        self.assertNotIn("analysis-notes", self.design["agents"]["reviewer"]["resource_access"])
        validate(self.design)

    def test_individual_access_can_be_added_removed_and_reset(self):
        set_agent_access(self.design, "reviewer", "experiment-results", "none")
        self.assertEqual(self.mode("reviewer", "experiment-results"), "none")
        self.assertEqual(self.mode("analyst", "experiment-results"), "read")
        set_agent_access(self.design, "reviewer", "experiment-results", None)
        self.assertEqual(self.mode("reviewer", "experiment-results"), "read")
        self.design["resources"]["analysis-notes"]["default_access"] = "none"
        self.assertEqual(self.mode("analyst", "analysis-notes"), "none")
        set_agent_access(self.design, "analyst", "analysis-notes", "write")
        self.assertEqual(self.mode("analyst", "analysis-notes"), "write")
        for resource, mode in (("experiment-raw", "read"), ("experiment-results", "write")):
            with self.assertRaises(ValueError):
                set_agent_access(self.design, "analyst", resource, mode)
        validate(self.design)

    def test_independent_subgroup_keeps_membership_and_explicit_access(self):
        self.design["groups"]["review"]["inherit_access"] = False
        validate(self.design)
        self.assertEqual(self.design["groups"]["review"]["parent"], "analysis")
        self.assertEqual(self.mode("reviewer", "experiment-results"), "none")
        self.assertEqual(self.mode("reviewer", "analysis-notes"), "none")
        self.assertEqual(self.mode("analyst", "experiment-results"), "read")
        self.design["resources"]["experiment-results"]["readers"].append("review")
        self.assertEqual(self.mode("reviewer", "experiment-results"), "read")
        self.design["groups"]["review"]["inherit_access"] = True
        self.assertEqual(self.mode("reviewer", "analysis-notes"), "read")

    def test_overlapping_peer_groups_grant_access_only_to_their_members(self):
        groups = self.design["groups"]
        groups["analysis"]["agents"].append("reviewer")
        groups["review"]["parent"] = ""
        self.design["resources"]["review-notes"] = {
            "name": "Review notes", "owner": "review", "type": "private", "default_access": "write", "readers": [],
        }
        validate(self.design)
        self.assertEqual(self.mode("reviewer", "review-notes"), "write")
        self.assertEqual(self.mode("reviewer", "experiment-results"), "read")
        self.assertEqual(self.mode("analyst", "review-notes"), "none")
        self.assertEqual(self.mode("external-analyst", "review-notes"), "none")

    def test_top_level_promotion_preserves_membership_and_access(self):
        groups = self.design["groups"]
        groups["review"]["inherit_access"] = False
        groups["lab"] = {"name": "Lab", "parent": "", "x": 30, "y": 50, "agents": []}
        groups["analysis"]["parent"] = "lab"
        self.design["resources"]["lab-notes"] = {
            "name": "Lab notes", "owner": "lab", "type": "private", "default_access": "write", "readers": [],
        }
        modes = {(agent, resource): self.mode(agent, resource)
                 for agent in self.design["agents"] for resource in self.design["resources"]}
        promote_group(groups, "review")
        self.assertEqual(groups["review"]["parent"], "")
        self.assertEqual(groups["review"]["agents"], ["reviewer"])
        self.assertEqual(group_agents(groups, "analysis"), ["analyst", "reviewer"])
        self.assertIn("reviewer", groups["analysis"]["membership_only"])
        self.assertEqual(group_agents(groups, "lab"), ["analyst", "reviewer"])
        promote_group(groups, "analysis")
        self.assertEqual(groups["analysis"]["parent"], "")
        self.assertEqual(group_agents(groups, "lab"), ["analyst", "reviewer"])
        self.assertEqual(groups["lab"]["membership_only"], ["reviewer"])
        self.assertEqual({pair: self.mode(*pair) for pair in modes}, modes)
        validate(self.design)

    def test_save_and_export_effective_mounts(self):
        source = r"C:\Research\Approved"
        self.design["resources"]["experiment-results"]["source_folder"] = source
        self.design["resources"]["experiment-raw"]["source_folder"] = r"c:\research\approved\raw"
        with self.assertRaisesRegex(ValueError, "overlap"):
            validate(self.design)
        del self.design["resources"]["experiment-raw"]["source_folder"]
        self.design["channels"]["telegram"] = {"name": "Telegram", "account": "test-bot", "x": 20, "y": 20}
        self.design["connections"] = [
            {"source": "telegram", "target": "analyst", "input": "", "output": ""},
            {"source": "experimenter", "target": "telegram", "recipient": "test-chat", "input": "Results ready", "output": ""},
        ]
        directory = (STUDIO / f".resource-test-{uuid4().hex}").resolve()
        self.assertEqual(directory.parent, STUDIO)
        directory.mkdir()
        self.addCleanup(shutil.rmtree, directory)
        saved = directory / "design.json"
        save_design(saved, self.design)
        reopened = json.loads(saved.read_text(encoding="utf-8"))
        bundle = directory / "bundle"
        export_design(reopened, bundle)
        plan = json.loads((bundle / "resource-access.json").read_text(encoding="utf-8"))
        readme = (bundle / "README_Codex_ClaudeCode.md").read_text(encoding="utf-8")
        for filename in ("design.json", "CODEX_HANDOFF.md", "agent-entries.json", "resource-access.json"):
            self.assertIn(f"]({filename})", readme)
        for choice in ("ChatGPT/Codex subscription sign-in", "OpenAI Platform API key",
                       "Claude Code subscription sign-in", "Anthropic API key"):
            self.assertIn(choice, readme)
        self.assertIn("wait for an explicit choice", readme)
        handoff = (bundle / "CODEX_HANDOFF.md").read_text(encoding="utf-8")
        self.assertIn("](README_Codex_ClaudeCode.md)", handoff)
        analyst = {entry["resource"]: entry["mode"] for entry in plan["agents"]["analyst"]}
        self.assertEqual(analyst, {"experiment-results": "ro", "analysis-notes": "rw"})
        self.assertEqual(plan["agents"]["external-analyst"], [])
        linked = plan["folders"]["experiment-results"]
        self.assertEqual((linked["location"], linked["path"]), ("external", source))
        self.assertFalse((bundle / "resources" / "folder-experiment-results").exists())
        for key, folder in plan["folders"].items():
            if key != "experiment-results":
                self.assertTrue((bundle / folder["path"]).is_dir())
        outbound = json.loads((bundle / "channel-outbound.json").read_text(encoding="utf-8"))["routes"]
        self.assertEqual(outbound, [{"agent": "experimenter", "channel": "telegram", "account": "test-bot",
                                     "recipient": "test-chat", "message": "Results ready", "expected_response": ""}])
        entries = json.loads((bundle / "agent-entries.json").read_text(encoding="utf-8"))
        self.assertEqual(entries["agents"]["entries"]["experimenter"]["subagents"]["allowAgents"], [])
        self.assertEqual(entries["bindings"][0]["agentId"], "analyst")
        instructions = (bundle / "workspaces" / "analyst" / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("/resources/experiment-results", instructions)
        self.assertNotIn("/resources/experiment-raw", instructions)


if __name__ == "__main__":
    unittest.main()
