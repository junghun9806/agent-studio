"""Exercise the transport-independent API with a local scratch database."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend.service import Service
from backend.test_service import EXAMPLES, PATH, encode


class AdaptiveAPI(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.service = Service(Path(temp.name) / "studio.db")
        self.design = json.loads((EXAMPLES / "task-review.json").read_text())
        self.design["skill_library"] = {"chart": {"v1": "Chart values with units."}}
        self.design["agents"][PATH[0]]["skill_refs"] = {"chart": "v1"}
        self.pid = self.call("POST", "/projects", self.design, status=201)["id"]
        self.project = "/projects/" + self.pid
        self.team = self.project + "/membership"

    def call(self, method, endpoint, data=None, *, status=200, owner=False, live=False):
        actual, payload = self.service.request(method, "/api" + endpoint, encode(data), owner=owner, live=live)
        self.assertEqual(actual, status, payload)
        return payload

    def test_api_previews_and_snapshot(self):
        route = {"kind": "skill", "skill": "chart"}
        choice = dict(agent=PATH[0], route=route)
        preview = self.call("POST", "/skills/preview", dict(design=self.design, **choice))
        self.assertEqual(preview["version"], "v1")
        self.assertEqual(len(self.call("POST", "/chart/compare", {})["runs"]), 2)
        request = dict(version=1, path=PATH, input="chart", **choice)
        run = self.call("POST", self.project + "/runs", request)
        self.assertEqual(run["route"]["use"], "unknown")
        preview = self.call("POST", "/handoffs/preview", dict(design=self.design, path=PATH, simulation=run))
        self.assertTrue(preview["matches"])
        self.assertEqual(run["handoff_preview"], preview)
        request["retry_of"] = run["id"]
        second = self.call("POST", self.project + "/runs", request)
        self.assertEqual(second["retry_of"], run["id"])
        self.assertEqual(self.call("GET", "/runs/" + second["id"]), second)
        other = self.call("POST", "/projects", self.design, status=201)["id"]
        self.call("POST", "/projects/" + other + "/runs", request, status=422)
        self.call("POST", self.project + "/runs", dict(request, agent=PATH[1]), status=422)

    def test_owner_policy_and_read_only_decisions(self):
        data = dict(version=1, policy=dict(enabled=True, managers=[PATH[0]]))
        self.call("PUT", self.team, dict(data, owner=True), status=403)
        saved = self.call("PUT", self.team, data, owner=True)
        self.call("PUT", self.team, data, owner=True, status=409)
        request = dict(version=saved["version"],
                       requests=[dict(actor=PATH[0], need="independent", role="reviewer")])
        result = self.call("POST", self.team + "/simulate", request)
        self.assertTrue(result["decisions"])
        task = dict(path=[PATH[0]], input="review", version=1, decisions=request["requests"])
        self.call("POST", self.project + "/runs", dict(task, team_version=1), status=409)
        run = self.call("POST", self.project + "/runs", dict(task, team_version=saved["version"]))
        self.assertEqual(run["team_version"], saved["version"])
        self.assertTrue(run["events"])
        self.call("POST", self.team + "/simulate", dict(request, path=[{}]), status=422)
        self.assertEqual(saved, self.call("GET", self.team))
        restore = dict(version=saved["version"], target=1)
        self.call("POST", self.team + "/restore", restore, status=403)
        self.call("POST", self.team + "/restore", restore, owner=True)
        self.call("PUT", self.project, dict(version=1, design=self.design))
        self.assertTrue(self.call("GET", self.team)["policy"]["paused"])

    def test_offline_configuration_cannot_grant_live_authority(self):
        policy = dict(enabled=True, managers=[PATH[0]])
        offline = self.call("PUT", self.team, dict(version=1, policy=policy, live=True), owner=True)
        self.assertFalse(offline["live_authorized"])
        saved = self.call("PUT", self.team, dict(version=offline["version"], policy=policy),
                          owner=True, live=True)
        self.assertTrue(saved["live_authorized"])
        self.call("PUT", self.project, dict(version=1, design=self.design))
        self.assertFalse(self.call("GET", self.team)["live_authorized"])

    def test_unregister_only_records_explicit_review(self):
        endpoint = self.project + "/unregister"
        data = dict(agent=PATH[0], version=1)
        with patch("backend.runtime.Runtime") as runtime:
            preview = self.call("POST", "/organization/preview",
                                dict(before=self.design, after=self.design, unregister=PATH[0]))
            self.call("POST", endpoint, data, status=403)
            impact = self.call("POST", endpoint, data, owner=True)
            self.assertEqual(impact["impact"], preview["external"])
            self.assertEqual(self.call("GET", endpoint)["records"], [])
            self.call("POST", endpoint, dict(data, confirm=impact["confirm"]), owner=True)
            self.assertEqual(len(self.call("GET", endpoint)["records"]), 1)
            self.call("POST", self.team + "/reconcile", {}, status=403)
            runtime.assert_not_called()
            runtime.return_value.reconcile.return_value = {"states": {}}
            self.call("POST", self.team + "/reconcile", {}, owner=True, status=403)
            self.call("POST", self.team + "/reconcile", {}, owner=True, live=True)
            runtime.return_value.reconcile.assert_called_once_with(self.pid)
