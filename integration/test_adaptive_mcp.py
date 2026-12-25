"""MCP routing and authorization checks with local simulations and a service double."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from agent_tools import invoke, respond
from backend.service import Service


class AdaptiveMCP(unittest.TestCase):
    def setUp(self):
        self.service = Mock()
        self.service.request.return_value = (200, {"ok": True})
        self.project = {"project_id": "a" * 32}
        self.path = "/api/projects/" + self.project["project_id"]
        self.task = {"actor": "analyst", "role": "reviewer", "need": "independent"}
        self.team = dict(self.project, version=3, requests=[self.task])

    def call(self, name, arguments, read_only=True):
        request = dict(jsonrpc="2.0", id=1, method="tools/call",
                       params=dict(name=name, arguments=arguments))
        return respond(self.service, request, read_only)

    def check_post(self, path, expected):
        method, route, body = self.service.request.call_args.args
        self.assertEqual((method, route, json.loads(body)), ("POST", path, expected))
        self.assertEqual(self.service.request.call_args.kwargs, {})

    def test_previews_are_fixed_local_routes(self):
        route = {"kind": "skill", "skill": "chart"}
        for name, endpoint, args in [
            ("preview_organization", "organization/preview", dict(before={}, after={}, unregister="analyst")),
            ("preview_skills", "skills/preview", dict(design={}, agent="analyst", route=route)),
            ("preview_handoffs", "handoffs/preview", dict(design={}, path=["analyst", "team"])),
            ("compare_chart", "chart/compare", {}),
        ]:
            with self.subTest(name=name):
                self.assertFalse(self.call(name, args)["result"]["isError"])
                self.check_post("/api/" + endpoint, args)

    def test_decisions_and_history(self):
        history = dict(version=3, history=[dict(version=2, decisions=[{"reason": "finished"}])])
        self.service.request.return_value = (200, history)
        result = self.call("get_membership", self.project)["result"]
        self.assertEqual(result["structuredContent"], history)
        self.service.request.assert_called_once_with("GET", self.path + "/membership", b"")
        self.service.request.return_value = (409, {"error": "Stale version"})
        result = self.call("simulate_membership", self.team)["result"]
        self.assertTrue(result["isError"])
        self.assertEqual(result["structuredContent"]["http_status"], 409)
        self.check_post(self.path + "/membership/simulate", dict(version=3, requests=[self.task]))

    def test_recorded_simulation_retains_decisions_without_changing_team(self):
        with tempfile.TemporaryDirectory() as folder:
            service = Service(Path(folder) / "mock.db")
            sample = Path(__file__).resolve().parents[1] / "agent-designer/examples/chart-comparison.json"
            project = invoke(service, "create_project", {"design": json.loads(sample.read_bytes())})
            pid = {"project_id": project["id"]}
            before = invoke(service, "get_membership", pid, read_only=True)
            preview = invoke(service, "simulate_membership",
                             dict(pid, version=before["version"], requests=[self.task]), read_only=True)
            self.assertEqual(preview["decisions"][0]["action"], "blocked")
            run = invoke(service, "simulate_path",
                         dict(pid, version=project["version"], path=["analyst"], input="plot",
                              route=dict(kind="skill", skill="chart"), decisions=[self.task]))
            saved = invoke(service, "get_run", {"run_id": run["id"]}, read_only=True)
            self.assertEqual(saved["events"], run["events"])
            self.assertEqual(saved["events"][0]["action"], "blocked")
            self.assertEqual(saved["route"]["kind"], "skill")
            self.assertEqual(invoke(service, "get_membership", pid, read_only=True), before)

    def test_no_authority_overrides_or_policy_writes(self):
        for name in ("save_membership", "restore_membership", "pause_membership", "unregister"):
            self.assertIn("error", self.call(name, self.project, read_only=False))
        for override in (dict(owner=True), dict(policy={}), dict(project_id="../"),
                         dict(requests=[dict(self.task, limits={})]), dict(requests=[self.task] * 65),
                         dict(requests=[dict(self.task, role="owner")]), dict(version=True)):
            result = self.call("simulate_membership", {**self.team, **override}, read_only=False)
            self.assertTrue(result["result"]["isError"])
        self.service.request.assert_not_called()

    def test_route_and_retry_require_write_access(self):
        args = dict(self.project, version=2, decisions=[self.task], path=["analyst"], input="plot",
                    route=dict(kind="skill", skill="chart"), retry_of="b" * 32)
        self.assertIn("error", self.call("simulate_path", args))
        for bad in (dict(route=dict(kind="direct", owner=True)), dict(retry_of="/other")):
            self.assertEqual(invoke(self.service, "simulate_path", {**args, **bad})["http_status"], 422)
        self.service.request.assert_not_called()
        self.service.request.return_value = (200, dict(design={}, route=args["route"]))
        result = self.call("simulate_path", args, read_only=False)["result"]
        self.assertEqual(result["structuredContent"], dict(route=args["route"]))
        self.check_post(self.path + "/runs", args)

    def test_live_route_cannot_set_approval_or_manager(self):
        args = dict(self.project, version=2, path=["analyst"], input="plot",
                    route=dict(kind="skill", skill="chart"))
        self.assertIn("error", self.call("openclaw_run", args))
        for extra in (dict(approved=True), dict(manager="analyst")):
            bad = dict(args, route={**args["route"], **extra})
            self.assertTrue(self.call("openclaw_run", bad, read_only=False)["result"]["isError"])
        self.service.request.assert_not_called()
        self.assertFalse(self.call("openclaw_run", args, read_only=False)["result"]["isError"])
        self.check_post("/api/openclaw/run", args)
