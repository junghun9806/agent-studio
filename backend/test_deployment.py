"""Offline assertions for the OpenClaw deployment boundary."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend.deployment import build_deployment, import_config


EXAMPLES = Path(__file__).resolve().parents[1] / "agent-designer" / "examples"
TOKEN = "private-gateway-test-value"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.design = read(EXAMPLES / "task-review.json")
        self.root = self.base / "new"
        env = patch.dict(os.environ, {"STUDIO_OPENCLAW_POLICY": ""})
        env.start()
        self.addCleanup(env.stop)

    def deploy(self):
        self.summary = build_deployment(self.design, self.root, 19040, TOKEN, "provider/model")
        return read(self.root / "openclaw.json")

    def approve(self, **items):
        policy = self.base / "policy.json"
        policy.write_text(json.dumps(dict(items, design_sha256=self.summary["design_sha256"])))
        os.environ["STUDIO_OPENCLAW_POLICY"] = str(policy)
        self.root = self.base / "approved"

    @patch.dict(os.environ, STUDIO_OPENCLAW_AUTH="siwc")
    def test_subscription_embedded_runtime_preserves_agent_model_overrides(self):
        self.design["agents"]["review-writer"]["model"] = "openrouter/auto"
        build_deployment(self.design, self.root, 19040, TOKEN, "openai/gpt-6-astra")
        config = read(self.root / "openclaw.json")
        models = config["agents"]["defaults"]["models"]
        self.assertEqual(models["openai/gpt-6-astra"]["agentRuntime"]["id"], "openclaw")
        self.assertEqual(models["openrouter/auto"], {})

    def test_taskflow(self):
        self.design["agents"]["evidence-reviewer"].update(model="custom/model", thinking="low")
        config = self.deploy()
        self.assertEqual(config["gateway"]["bind"], "loopback")
        self.assertTrue(config["gateway"]["http"]["endpoints"]["chatCompletions"]["enabled"])
        self.assertTrue(self.summary["streaming"])
        self.assertEqual(config["agents"]["ownership"], "explicit")
        self.assertEqual(config["gateway"]["auth"], {"mode": "token", "token": TOKEN})
        self.assertEqual((self.root / "openclaw.json").stat().st_mode & 0o777, 0o600)
        self.assertNotIn(TOKEN, json.dumps(self.summary))
        self.assertFalse(self.summary["sandbox"])
        self.assertEqual(config["tools"]["deny"], ["*"])
        entries = config["agents"]["entries"]
        self.assertEqual(entries["evidence-reviewer"]["model"], "custom/model")
        self.assertEqual(entries["evidence-reviewer"]["thinkingDefault"], "low")
        self.assertEqual(config["agents"]["defaults"]["model"]["primary"], "provider/model")
        self.assertEqual(list(entries), list(self.design["agents"]))
        for key, targets in zip(entries, [["evidence-reviewer"], ["review-writer"], []]):
            entry = entries[key]
            self.assertEqual(entry["subagents"], {"allowAgents": targets, "requireAgentId": True})
            workspace = self.root / "workspaces" / key
            self.assertEqual(entry["workspace"], str(workspace))
            self.assertIn(self.design["agents"][key]["role"], (workspace / "AGENTS.md").read_text())
        self.assertEqual(import_config(self.root / "openclaw.json"), self.design)
        with self.assertRaises(FileExistsError):
            self.deploy()

    def test_experiment_folder_access(self):
        self.design = read(EXAMPLES / "experiment-analysis.json")
        config = self.deploy()
        sandbox = config["agents"]["defaults"]["sandbox"]
        self.assertEqual((sandbox["mode"], sandbox["scope"], sandbox["docker"]["network"]),
                         ("all", "agent", "none"))
        self.assertFalse(config["tools"]["elevated"]["enabled"])
        self.assertNotIn("exec", config["tools"]["allow"])
        self.assertEqual(config["agents"]["entries"]["reviewer"]["tools"]["allow"], ["read"])
        self.assertEqual(config["agents"]["entries"]["external-analyst"]["tools"]["deny"], ["*"])
        expected = {
            "experimenter": {"experiment-raw": "rw", "experiment-results": "rw"},
            "analyst": {"experiment-results": "ro", "analysis-notes": "rw"},
            "reviewer": {"experiment-results": "ro", "analysis-notes": "ro"},
            "external-analyst": {},
        }
        for key, permissions in expected.items():
            entry = config["agents"]["entries"][key]
            self.assertEqual(entry["sandbox"]["docker"]["binds"], [
                f"{self.root}/resources/{name}:/resources/{name}:{mode}"
                for name, mode in permissions.items()
            ])
        self.assertEqual(import_config(self.root / "openclaw.json"), self.design)

    def test_mapped_paths_are_chosen_by_operator(self):
        self.design = read(EXAMPLES / "experiment-analysis.json")
        self.design["resources"]["experiment-raw"]["source_folder"] = "/etc/untrusted"
        config = self.deploy()
        self.assertNotIn("/etc/untrusted", json.dumps(config))
        self.assertNotIn("/resources/experiment-raw", json.dumps(config))
        source = self.base / "approved-data"
        source.mkdir()
        self.approve(resources={"experiment-raw": str(source)})
        config = self.deploy()
        self.assertIn(f"{source}:/resources/experiment-raw:rw", json.dumps(config))
        self.assertNotIn("/etc/untrusted", json.dumps(config))

    def test_account_store_cannot_be_mounted(self):
        self.design = read(EXAMPLES / "experiment-analysis.json")
        self.deploy()
        private = self.base / "home" / "account"
        (private / "agents").mkdir(parents=True)
        with patch("backend.deployment.account.account_root", return_value=private):
            for path in (private.parent, private, private / "agents"):
                self.approve(resources={"experiment-raw": str(path)})
                with self.assertRaises(ValueError):
                    self.deploy()

    def test_protected_paths_and_overlapping_sources_are_rejected(self):
        self.design = read(EXAMPLES / "experiment-analysis.json")
        self.deploy()
        for child in (".ssh", ".docker", "old.sqlite3.openclaw/previous", ".config/secrets"):
            source = self.base / child
            source.mkdir(parents=True)
            self.approve(resources={"experiment-raw": str(source)})
            with self.assertRaises(ValueError):
                self.deploy()
        parent = self.base / "external"
        child = parent / "nested"
        child.mkdir(parents=True)
        self.approve(resources={"experiment-raw": str(child), "analysis-notes": str(parent)})
        with self.assertRaises(ValueError):
            self.deploy()

    def test_multiple_senders_require_an_approved_owner(self):
        self.design["channels"]["demo"] = {"name":"Demo", "x":0, "y":0, "account":"team"}
        routes = []
        for agent in ("search-planner", "review-writer"):
            self.design["connections"].append({"source":agent,"target":"demo","recipient":"123","input":"","output":""})
            routes.append({"channel":"demo","agent":agent,"recipient":"123","account":"team"})
        self.assertNotIn("systemAgent", self.deploy()["agents"]["defaults"])
        for invalid in (None, "evidence-reviewer"):
            self.approve(outbound=routes, system_agent=invalid)
            with self.assertRaisesRegex(ValueError, "system_agent"):
                self.deploy()
        self.approve(outbound=routes, system_agent="review-writer")
        self.assertEqual(self.deploy()["agents"]["defaults"]["systemAgent"]["agentId"], "review-writer")

    def test_unsafe_policy_paths(self):
        self.design = read(EXAMPLES / "experiment-analysis.json")
        self.deploy()
        link = self.base / "link"
        link.symlink_to(self.base)
        for path in ["/", "/etc", "/tmp/../etc", str(self.base), str(link)]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.approve(resources={"experiment-raw": path})
                self.deploy()
            self.assertFalse(self.root.exists())

    def test_routes_are_explicit_and_pinned_to_design(self):
        self.design["channels"]["telegram"] = {"name": "Telegram", "x": 0, "y": 0, "account": "team"}
        self.design["connections"].extend([
            {"source": "telegram", "target": "search-planner", "input": "", "output": ""},
            {"source": "review-writer", "target": "telegram", "recipient": "123", "input": "", "output": ""},
        ])
        inbound = {"agent": "search-planner", "account": "team", "channel": "telegram"}
        outbound = dict(inbound, agent="review-writer", recipient="123")
        self.assertEqual(self.deploy()["bindings"], [])
        self.assertEqual(self.summary["approved_outbound"], 0)
        self.approve(inbound=[inbound], outbound=[outbound])
        config = self.deploy()
        self.assertEqual(config["bindings"], [
            {"agentId": "search-planner", "match": {"channel": "telegram", "accountId": "team"}}
        ])
        self.assertEqual(config["agents"]["defaults"]["systemAgent"], {"agentId": "review-writer"})
        self.assertNotIn("recipient", json.dumps(config))
        self.assertEqual(read(self.root / "channel-plan.json")["outbound"], [dict(outbound, approved=True)])
        self.design["agents"]["search-planner"]["role"] = "changed"
        self.root = self.base / "different"
        self.assertEqual(self.deploy()["bindings"], [])
        self.assertEqual(self.summary["approved_outbound"], 0)

    def test_reject_env_expansion_and_unapproved_skills(self):
        agent = self.design["agents"]["search-planner"]
        agent["name"] = "${OPENAI_API_KEY}"
        with self.assertRaises(ValueError):
            self.deploy()
        self.assertFalse(self.root.exists())
        agent["name"] = "Planner"
        agent["skills"]["example"] = "untrusted content"
        config = self.deploy()
        self.assertEqual(config["agents"]["entries"]["search-planner"]["skills"], [])
        self.assertFalse(list(self.root.rglob("SKILL.md")))
        self.assertNotIn("untrusted content", (self.root / "workspaces/search-planner/AGENTS.md").read_text())

    def test_skill_installation_is_scoped_and_pinned_including_files(self):
        agent = self.design["agents"]["search-planner"]
        agent["skills"] = {"report": "---\nname: wrong\ncommand-tool: exec\n---\nRead appendix.",
                           "other": "Private"}
        files = {"notes/appendix.txt": "YWJj"}
        agent["github_skills"] = {"report": {"repository": "org/repo", "revision": "a" * 40,
                                             "path": "report/SKILL.md", "files": files}}
        self.deploy()
        self.approve(skills={"search-planner": ["report"]})
        config = self.deploy()
        entry = config["agents"]["entries"]["search-planner"]
        self.assertEqual(entry["skills"], ["report"])
        self.assertEqual(entry["tools"]["allow"], ["read"])
        self.assertEqual(config["tools"]["allow"], ["read"])
        self.assertEqual(config["skills"]["allowBundled"], [])
        self.assertEqual(self.summary["installed_skills"]["search-planner"], ["report"])
        workspace = Path(entry["workspace"])
        manifest = workspace / "skills/report/SKILL.md"
        self.assertEqual(list(self.root.rglob("SKILL.md")), [manifest])
        self.assertIn("name: report", manifest.read_text())
        self.assertIn("Read appendix.", manifest.read_text())
        self.assertNotIn("command-tool", manifest.read_text())
        self.assertEqual((manifest.parent / "notes/appendix.txt").read_bytes(), b"abc")
        self.assertIn("skills/report/SKILL.md", (workspace / "AGENTS.md").read_text())
        self.assertEqual(import_config(self.root / "openclaw.json"), self.design)
        files["notes/appendix.txt"] = "YWJk"
        self.root = self.base / "changed"
        self.assertEqual(self.deploy()["tools"]["deny"], ["*"])
        self.assertFalse(list(self.root.rglob("SKILL.md")))

    def test_exec_grant_is_docker_only_and_does_not_grant_skills(self):
        self.design["agents"]["search-planner"]["skills"]["tool"] = "Run this"
        self.deploy()
        self.approve(exec=["search-planner"])
        config = self.deploy()
        self.assertEqual(config["tools"]["exec"]["host"], "sandbox")
        self.assertFalse(config["tools"]["elevated"]["enabled"])
        sandbox = config["agents"]["defaults"]["sandbox"]
        self.assertEqual((sandbox["mode"], sandbox["backend"], sandbox["scope"], sandbox["workspaceAccess"]),
                         ("all", "docker", "agent", "none"))
        self.assertEqual(sandbox["docker"]["network"], "none")
        self.assertTrue(sandbox["docker"]["readOnlyRoot"])
        self.assertEqual(sandbox["docker"]["capDrop"], ["ALL"])
        for key, entry in config["agents"]["entries"].items():
            gate = {"allow": ["exec"]} if key == "search-planner" else {"deny": ["*"]}
            self.assertEqual(entry["tools"]["sandbox"]["tools"], gate)
            self.assertEqual(entry["skills"], [])
        self.design["agents"]["search-planner"]["role"] = "changed"
        self.root = self.base / "changed"
        self.assertEqual(self.deploy()["tools"]["deny"], ["*"])
        self.assertEqual(self.summary["exec_agents"], [])

    def test_invalid_grants_fail_without_publishing(self):
        self.deploy()
        for grants in ({"skills": []}, {"skills": {"unknown": []}}, {"skills": {"search-planner": ["*"]}},
                       {"exec": True}, {"exec": ["unknown"]}, {"exec": ["search-planner"] * 2}):
            self.approve(**grants)
            with self.subTest(grants=grants), self.assertRaises(ValueError):
                self.deploy()
            self.assertFalse(self.root.exists())

    def test_supporting_files_cannot_install_nested_or_escaping_skills(self):
        agent = self.design["agents"]["search-planner"]
        agent["skills"] = {"report": "Review the evidence."}
        files = {"nested/SKILL.md": "YWJj"}
        agent["github_skills"] = {"report": {"repository": "org/repo", "revision": "a" * 40,
                                             "path": "report/SKILL.md", "files": files}}
        self.deploy()
        self.approve(skills={"search-planner": ["report"]})
        with self.assertRaises(ValueError):
            self.deploy()
        files["../../escaped"] = "YWJj"
        with self.assertRaises(ValueError):
            self.deploy()
        self.assertFalse(self.root.exists())

    def test_round_trip_omits_unknown_fields_and_stale_snapshot(self):
        self.design["auth"] = {"token": TOKEN}
        self.design["agents"]["search-planner"]["extra"] = TOKEN
        config = self.deploy()
        path = self.root / "openclaw.json"
        self.assertNotIn(TOKEN, json.dumps(import_config(path)))
        config["agents"]["entries"]["search-planner"]["name"] = "Changed"
        path.write_text(json.dumps(config))
        self.assertEqual(import_config(path)["agents"]["search-planner"]["name"], "Changed")

    def test_import_external_config_ignores_secrets_and_workspace(self):
        path = self.base / "openclaw.json"
        (self.base / "AGENTS.md").write_text(TOKEN)
        cfg = {"gateway": {"auth": {"token": TOKEN}},
               "agents": {"defaults": {"model": {"primary": "default/model"}}, "entries": {
                   "a": {"workspace": str(self.base), "identity": {"name": "A"},
                         "subagents": {"allowAgents": ["b", "*", "missing"]}},
                   "b": {"model": "other/model", "skills": [TOKEN]},
               }},
               "bindings": [{"agentId": "b", "match": {"channel": "telegram", "accountId": "team"}},
                            {"agentId": "a", "match": {"channel": "discord", "peer": {"id": TOKEN}}}]}
        path.write_text(json.dumps(cfg))
        imported = import_config(path)
        self.assertNotIn(TOKEN, json.dumps(imported))
        self.assertNotIn(str(self.base), json.dumps(imported))
        self.assertEqual(imported["agents"]["a"]["name"], "A")
        self.assertEqual(imported["agents"]["a"]["model"], "default/model")
        self.assertEqual(imported["agents"]["b"]["model"], "other/model")
        self.assertEqual(list(imported["channels"]), ["telegram"])
        self.assertEqual([(e["source"], e["target"]) for e in imported["connections"]],
                         [("a", "b"), ("telegram", "b")])
        path.write_text(json.dumps({"agents": {"list": [{"id": "main"}]}}))
        self.assertEqual(list(import_config(path)["agents"]), ["main"])
