"""Exercise the Studio API directly so contract tests need no listening socket."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from backend.service import Service


ROOT = Path(__file__).resolve().parents[2]
LEGACY = ROOT / "agent-designer"
FIXTURES = ROOT / "tests" / "fixtures"
TASKFLOW_PATH = ["search-planner", "evidence-reviewer", "review-writer"]


def example_path(name):
    return LEGACY / "examples" / f"{name}.json"


def cli(*args):
    result = subprocess.run(
        [sys.executable, str(LEGACY / "studio_cli.py"), *map(str, args)],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    return json.loads(result.stdout)


class ServiceContractTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.db_path = self.temp / "studio.sqlite3"
        self.service = Service(self.db_path)

    def request(self, method, path, expected_status, body=None):
        if body is None:
            body = b""
        elif not isinstance(body, bytes):
            body = json.dumps(body).encode("utf-8")
        status, data = self.service.request(method, path, body)
        self.assertEqual(status, expected_status, data)
        if status >= 400:
            self.assertIsInstance(data["error"], str)
            self.assertTrue(data["error"].strip())
        return data

    def create(self, design=None):
        if design is None:
            design = example_path("task-review").read_bytes()
        project = self.request("POST", "/api/projects", 201, design)
        self.assertIsInstance(project["id"], str)
        self.assertTrue(project["id"])
        self.assertEqual(project["version"], 1)
        return project

    def update(self, project, design, status=200):
        return self.request(
            "PUT", f"/api/projects/{project['id']}", status,
            {"version": project["version"], "design": design},
        )

    def run_path(self, project, path, text="How does soil moisture affect seed germination?", status=200):
        return self.request(
            "POST", f"/api/projects/{project['id']}/runs", status,
            {"version": project["version"], "path": path, "input": text},
        )

    def test_original_examples_round_trip_and_match_legacy_cli_analysis(self):
        self.assertEqual(self.request("GET", "/api/projects", 200)["projects"], [])
        listed = []
        for name in ("task-review", "experiment-analysis"):
            with self.subTest(example=name):
                source = example_path(name)
                original = json.loads(source.read_bytes())
                project = self.create(source.read_bytes())
                self.assertEqual(project["design"], original)
                current = self.request("GET", f"/api/projects/{project['id']}", 200)
                self.assertEqual(current, project)
                downloaded = self.temp / f"{name}.json"
                downloaded.write_text(json.dumps(current["design"]), encoding="utf-8")
                self.assertEqual(cli("validate", downloaded), {"valid": True, "design": original["name"]})
                baseline = json.loads((FIXTURES / f"{name}-analysis.json").read_text(encoding="utf-8"))
                self.assertEqual(cli("analyze", source), baseline)
                self.assertEqual(cli("analyze", downloaded), baseline)
                actual = self.request("POST", "/api/designs/analyze", 200, current["design"])
                self.assertEqual(actual, baseline)
                listed.append({"id": project["id"], "version": 1, "name": original["name"]})
        self.assertCountEqual(self.request("GET", "/api/projects", 200)["projects"], listed)

    def test_save_role_and_coordinates_preserves_hidden_fields_and_edge_order(self):
        design = json.loads(example_path("experiment-analysis").read_bytes())
        design["custom_metadata"] = {"notes": ["측정", {"active": False}], "number": 0}
        design["agents"]["experimenter"]["skills"]["log-results"] = "# Record approved summaries\n"
        design["agents"]["experimenter"]["bundled_skills"] = ["log-results"]
        design["agents"]["experimenter"]["custom_field"] = {"tags": ["lab"]}
        design["resources"]["analysis-notes"]["custom_field"] = [1, None]
        design["connections"] = [
            {"source": "reviewer", "target": "experimenter", "input": "", "output": "", "custom": [3]},
            {"source": "experimenter", "target": "analyst", "input": "Approved data", "output": "Report"},
        ]
        project = self.create(design)
        edited = deepcopy(design)
        edited["agents"]["experimenter"].update(role="Check calibration before each measurement.", x=200.5, y=156)
        saved = self.update(project, edited)
        self.assertEqual(saved["version"], project["version"] + 1)
        self.assertEqual(saved["design"], edited)
        self.assertEqual(list(saved["design"]["agents"]), list(design["agents"]))
        reopened = Service(self.db_path).request("GET", f"/api/projects/{project['id']}")
        self.assertEqual(reopened, (200, saved))

    def test_duplicate_and_invalid_links_do_not_create_or_overwrite_projects(self):
        raw = example_path("task-review").read_bytes()
        duplicate = raw.replace(b'"search-planner": {', b'"search-planner": {}, "search-planner": {', 1)
        error = self.request("POST", "/api/projects", 422, duplicate)
        self.assertIn("duplicate", error["error"].lower())
        self.assertEqual(self.request("GET", "/api/projects", 200)["projects"], [])

        project = self.create(raw)
        path = f"/api/projects/{project['id']}"
        duplicate_update = b'{"version": 1, "design": ' + duplicate + b"}"
        self.request("PUT", path, 422, duplicate_update)
        for target in ("missing-agent", "search-planner", "evidence-reviewer"):
            with self.subTest(target=target):
                invalid = deepcopy(project["design"])
                invalid["connections"].append({"source": "search-planner", "target": target, "input": "", "output": ""})
                self.update(project, invalid, status=422)
                self.assertEqual(self.request("GET", path, 200), project)

    def test_conflicting_concurrent_updates_commit_exactly_one_design(self):
        project = self.create()
        path = f"/api/projects/{project['id']}"
        start = Barrier(2, timeout=10)

        def submit(role):
            client = Service(self.db_path)
            draft = deepcopy(project["design"])
            draft["agents"]["search-planner"]["role"] = role
            body = json.dumps({"version": project["version"], "design": draft}).encode("utf-8")
            start.wait()
            return client.request("PUT", path, body)

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = dict(pool.map(submit, ["First editor", "Second editor"]))
        self.assertCountEqual(responses.keys(), [200, 409])
        self.assertTrue(responses[409]["error"])
        self.assertEqual(responses[200]["version"], project["version"] + 1)
        self.assertEqual(self.request("GET", path, 200), responses[200])

    def test_compare_exposes_link_and_permission_changes_consistent_with_cli(self):
        source = example_path("experiment-analysis")
        before = json.loads(source.read_bytes())
        after = deepcopy(before)
        del after["agents"]["reviewer"]["resource_access"]["analysis-notes"]
        after["connections"].append({"source": "analyst", "target": "reviewer", "input": "Notes", "output": "Review"})
        report = self.request("POST", "/api/designs/compare", 200, {"before": before, "after": after})
        edited_file = self.temp / "edited.json"
        edited_file.write_text(json.dumps(after), encoding="utf-8")
        self.assertEqual(report, cli("diff", source, edited_file))
        self.assertEqual(report["connections_added"], [{"type": "delegation", "source": "analyst", "target": "reviewer"}])
        permissions = self.request("POST", "/api/designs/analyze", 200, before)["resource_access"]
        self.assertEqual(permissions["reviewer"]["analysis-notes"]["mode"], "read")
        self.assertEqual(permissions["reviewer"]["experiment-results"]["mode"], "read")
        self.assertTrue(all(item["mode"] == "none" for item in permissions["external-analyst"].values()))
        self.assertEqual(report["resource_access_changed"], [{
            "agent": "reviewer", "resource": "analysis-notes",
            "before": {"mode": "read", "source": "Agent override"},
            "after": {"mode": "write", "source": "Analysis default"},
        }])

    def test_run_hands_off_explicit_path_and_persists_an_immutable_snapshot(self):
        project = self.create()
        first = self.run_path(project, TASKFLOW_PATH)
        self.assertEqual(first["project_id"], project["id"])
        self.assertEqual(first["version"], project["version"])
        self.assertEqual(first["path"], TASKFLOW_PATH)
        self.assertEqual(first["design"], project["design"])
        self.assertEqual(first["status"], "succeeded")
        self.assertIsNone(first["error"])
        self.assertEqual([step["agent"] for step in first["steps"]], TASKFLOW_PATH)
        self.assertEqual(first["steps"][0]["input"], first["input"])
        self.assertEqual(first["steps"][1]["input"], first["steps"][0]["output"])
        self.assertEqual(first["steps"][2]["input"], first["steps"][1]["output"])
        self.assertTrue(first["steps"][-1]["output"])

        second = self.run_path(project, TASKFLOW_PATH, first["input"])
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["steps"], second["steps"])
        start_only = self.run_path(project, TASKFLOW_PATH[:1])
        self.assertEqual(start_only["status"], "succeeded")
        self.assertEqual([step["agent"] for step in start_only["steps"]], TASKFLOW_PATH[:1])

        edited = deepcopy(project["design"])
        edited["connections"].pop()
        self.update(project, edited)
        self.run_path(project, TASKFLOW_PATH, status=409)
        self.service = Service(self.db_path)
        self.assertEqual(self.request("GET", f"/api/runs/{first['id']}", 200), first)
        history = self.request("GET", f"/api/projects/{project['id']}/runs", 200)
        self.assertCountEqual(history["runs"], [first, second, start_only])

    def test_denied_and_cyclic_routes_are_recorded_without_unapproved_steps(self):
        project = self.create()
        search, reviewer, writer = TASKFLOW_PATH
        denied = self.run_path(project, [search, writer])
        self.assertEqual(denied["status"], "blocked")
        self.assertEqual([step["agent"] for step in denied["steps"]], [search])
        self.assertTrue(denied["error"])
        partial = self.run_path(project, [search, reviewer, "unknown"], status=422)
        self.assertTrue(partial["error"])

        cyclic = deepcopy(project["design"])
        cyclic["connections"].append({"source": writer, "target": search, "input": "", "output": ""})
        saved = self.update(project, cyclic)
        self.assertEqual(saved["design"], cyclic)
        repeated = self.run_path(saved, [*TASKFLOW_PATH, search])
        self.assertEqual(repeated["status"], "failed")
        self.assertTrue(repeated["error"])
        self.assertEqual(repeated["steps"], [])
        self.assertEqual(self.run_path(saved, TASKFLOW_PATH)["status"], "succeeded")
        for run in (denied, repeated):
            self.assertEqual(self.request("GET", f"/api/runs/{run['id']}", 200), run)

    def test_channel_ingress_requires_following_its_configured_default_route(self):
        source = json.loads(example_path("task-review").read_bytes())
        search, reviewer, writer = TASKFLOW_PATH
        source["channels"]["telegram"] = {"name": "Telegram", "account": "", "x": 120, "y": 60}
        source["connections"].append({"source": "telegram", "target": search, "input": "", "output": ""})
        project = self.create(source)
        allowed = self.run_path(project, ["telegram", search, reviewer, writer])
        self.assertEqual(allowed["status"], "succeeded")
        self.assertEqual([step["agent"] for step in allowed["steps"]], TASKFLOW_PATH)
        denied = self.run_path(project, ["telegram", reviewer])
        self.assertEqual(denied["status"], "blocked")
        self.assertEqual(denied["steps"], [])
        self.assertTrue(denied["error"])

    def test_project_and_run_recover_from_sqlite_backup_at_an_independent_path(self):
        project = self.create()
        run = self.run_path(project, TASKFLOW_PATH)
        snapshot = self.temp / "snapshot.sqlite3"
        restored = self.temp / "restored.sqlite3"
        for command, database in [("backup", self.db_path), ("restore", restored)]:
            subprocess.run(
                [sys.executable, str(ROOT / "studio.py"), command, "--db", str(database), str(snapshot)],
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
        client = Service(restored)
        self.assertEqual(client.request("GET", f"/api/projects/{project['id']}"), (200, project))
        self.assertEqual(client.request("GET", f"/api/runs/{run['id']}"), (200, run))

    def test_missing_records_and_invalid_json_report_client_errors(self):
        self.request("GET", "/api/projects/nonexistent", 404)
        self.request("GET", "/api/runs/nonexistent", 404)
        self.request("GET", "/api/projects/nonexistent/runs", 404)
        for invalid in (b"{", b"\xff", b"[]", b'{"name": NaN}'):
            with self.subTest(body=invalid):
                self.request("POST", "/api/projects", 422, invalid)


if __name__ == "__main__":
    unittest.main()
