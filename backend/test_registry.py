"""Offline deployment and Gateway fault injection."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend.registry import Registry, Problem


KEY = "auto-reviewer"


class RegistryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.registry = Registry(self.folder)
        self.original = {"agents": {"entries": {"dev": {}}, "ownership": "explicit"},
                         "gateway": {"auth": {"token": "fixture-only"}}}
        self.write(self.original)
        self.validations = 0
        self.interrupt = False
        self.stale = False
        for context in (patch.dict(os.environ, STUDIO_OPENCLAW_ENABLED="1"),
                        patch("backend.registry.execute", side_effect=self.execute),
                        patch("backend.registry.time.sleep")):
            context.start()
            self.addCleanup(context.stop)

    def write(self, config):
        self.registry.config.write_text(json.dumps(config))

    def read(self):
        return json.loads(self.registry.config.read_bytes())

    def execute(self, folder, *args):
        if args == ("config", "validate", "--json"):
            self.assertNotEqual(folder, self.folder)
            self.validations += 1
            if self.interrupt:
                self.interrupt = False
                self.fail_next = True
            return {"valid": True}
        self.assertEqual(args, ("gateway", "call", "agents.list", "--json"))
        if getattr(self, "fail_next", False):
            self.fail_next = False
            raise Problem("timeout")
        config = self.original if self.stale else self.read()
        return {"agents": [{"id": key} for key in config["agents"]["entries"]]}

    def register(self):
        return Registry(self.folder).register(KEY, "reviewer")

    def test_concurrent_registration_removal_and_outputs(self):
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(list(pool.map(lambda _: self.register(), range(4))), ["registered"] * 4)
        self.assertEqual(self.validations, 1)
        entry = self.read()["agents"]["entries"][KEY]
        self.assertEqual(entry["tools"], {"deny": ["*"]})
        self.assertEqual(entry["skills"], [])
        workspace = Path(entry["workspace"])
        self.assertTrue((workspace / "AGENTS.md").is_file())
        output = workspace / "report"
        output.write_text("review")
        self.assertEqual(self.registry.remove(KEY), "removed")
        self.assertEqual(self.read(), self.original)
        self.assertEqual(output.read_text(), "review")
        self.assertNotIn("fixture-only", self.registry.journal.read_text())

    def test_interrupted_write_is_observed_before_retry(self):
        self.interrupt = True
        with self.assertRaises(Problem):
            self.register()
        self.assertEqual(self.register(), "registered")
        self.assertEqual(self.validations, 1)
        self.interrupt = True
        with self.assertRaises(Problem):
            self.registry.remove(KEY)
        self.assertEqual(Registry(self.folder).reconcile(), {KEY: "removed"})
        self.assertEqual(self.registry.remove(KEY), "removed")
        self.assertEqual(self.validations, 2)

    def test_crash_before_config_swap_does_not_claim_a_registration(self):
        replace = os.replace

        def interrupted(source, destination):
            if destination == self.registry.config:
                raise OSError("interrupted")
            return replace(source, destination)

        with patch("backend.registry.os.replace", side_effect=interrupted):
            with self.assertRaises(Problem):
                self.register()
        self.assertEqual(self.read(), self.original)
        self.assertEqual(Registry(self.folder).reconcile(), {KEY: "removed"})
        self.assertEqual(self.register(), "registered")
        self.assertEqual(self.validations, 2)

    def test_stale_gateway_blocks_retry_until_confirmed(self):
        self.stale = True
        with self.assertRaises(Problem):
            self.register()
        with self.assertRaises(Problem):
            self.register()
        self.assertEqual(self.validations, 1)
        self.stale = False
        self.assertEqual(self.registry.reconcile(), {KEY: "registered"})

    def test_protected_routes_and_replaced_entry(self):
        self.register()
        config = self.read()
        config["bindings"] = [{"agentId": KEY}]
        self.write(config)
        with self.assertRaises(Problem):
            self.registry.remove(KEY)
        del config["bindings"]
        config["agents"]["entries"]["dev"]["subagents"] = {"allowAgents": [KEY]}
        self.write(config)
        with self.assertRaises(Problem):
            self.registry.remove(KEY)
        config["agents"]["entries"]["dev"].clear()
        config["agents"]["entries"][KEY]["name"] = "owner"
        self.write(config)
        with self.assertRaises(Problem):
            self.registry.remove(KEY)
        self.assertEqual(self.read(), config)

    def test_dangling_binding_cannot_grant_a_route(self):
        config = self.read()
        config["bindings"] = [{"agentId": KEY}]
        self.write(config)
        with self.assertRaises(Problem):
            self.register()
        self.assertEqual(self.validations, 0)
        self.assertEqual(self.read(), config)

    def test_config_drift_during_confirmation(self):
        self.register()

        def drift(folder, *args):
            result = self.execute(folder, *args)
            config = self.read()
            config["agents"]["entries"][KEY]["tools"] = {"allow": ["exec"]}
            self.write(config)
            return result

        with patch("backend.registry.execute", side_effect=drift):
            with self.assertRaises(Problem):
                self.registry.reconcile()
        with self.assertRaises(Problem):
            self.registry.remove(KEY)
        self.assertEqual(self.validations, 1)

    def test_shared_id_and_live_gate(self):
        config = self.read()
        config["agents"]["entries"][KEY] = {}
        self.write(config)
        with self.assertRaises(Problem):
            self.register()
        with self.assertRaises(Problem):
            self.registry.remove(KEY)
        with self.assertRaises(Problem):
            self.registry.register("../reviewer", "reviewer")
        with patch.dict(os.environ, STUDIO_OPENCLAW_ENABLED="0"):
            with self.assertRaises(Problem) as caught:
                self.registry.reconcile()
            self.assertEqual(caught.exception.status, 403)
        self.assertEqual(self.read(), config)
