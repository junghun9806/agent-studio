"""Service tests with isolated on-disk databases."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from backend.service import Service


EXAMPLES = Path(__file__).resolve().parents[1] / "agent-designer" / "examples"
PATH = ["search-planner", "evidence-reviewer", "review-writer"]


def encode(value):
    return json.dumps(value).encode()


class TestService(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db_path = Path(directory.name) / "studio.sqlite3"
        self.service = Service(self.db_path)
        self.design = json.loads((EXAMPLES / "task-review.json").read_bytes())

    def call(self, method, path, data=None, expected=200):
        body = data if isinstance(data, bytes) else encode(data)
        status, result = self.service.request(method, "/api/" + path, body)
        self.assertEqual(status, expected, result)
        if expected >= 400:
            self.assertIsInstance(result["error"], str)
        return result

    def create(self):
        result = self.call("POST", "projects", self.design, 201)
        self.assertEqual(result["design"], self.design)
        self.assertEqual(result["version"], 1)
        return "projects/" + result["id"]

    def test_bom_nested_keys_and_custom_fields(self):
        self.design["extra"] = {"텍스트": "🌿", "notes": [None, True]}
        body = b"\xef\xbb\xbf" + json.dumps(self.design, ensure_ascii=False).encode()
        result = self.call("POST", "projects", body, 201)
        self.assertEqual(self.call("GET", "projects/" + result["id"])["design"], self.design)
        self.assertEqual(self.call("GET", "projects")["projects"], [
            {"id": result["id"], "version": 1, "name": self.design["name"]}
        ])

    def test_invalid_import_does_not_create_project(self):
        bodies = [
            b"", b"[]", b"\xff", b"/etc/passwd", b'{"file":"/etc/passwd"}',
        ]
        bodies.extend(
            b'{"name":"test","agents":{},"connections":[],"extra":' + extra + b"}"
            for extra in (b"NaN", b"1e999", b'{"a":1,"a":2}', encode(chr(0xd800)))
        )
        for body in bodies:
            with self.subTest(body=body):
                self.call("POST", "projects", body, 422)
        self.assertEqual(self.call("GET", "projects")["projects"], [])

    def test_rejected_changes_preserve_saved_version(self):
        project = self.create()
        original = self.call("GET", project)
        for version in ("1", False, True, 1.0, -1, 0, None):
            with self.subTest(version=version):
                self.call("PUT", project, {"version": version, "design": self.design}, 422)
        self.design["connections"][0]["target"] = "missing"
        self.call("PUT", project, {"version": 1, "design": self.design}, 422)
        self.call("PUT", project, b'{"version":1,"version":2}', 422)
        self.assertEqual(self.call("GET", project), original)
        self.call("GET", "projects/missing", expected=404)
        self.call("GET", "projects/missing/runs", expected=404)
        self.call("GET", "runs/missing", expected=404)

    def test_concurrent_updates_only_one_commit(self):
        project = self.create()
        ready = Barrier(2)

        def save(name):
            body = encode({"version": 1, "design": dict(self.design, name=name)})
            ready.wait(timeout=5)
            return self.service.request("PUT", "/api/" + project, body)

        with ThreadPoolExecutor(2) as pool:
            results = sorted(pool.map(save, ("first", "second")))
        self.assertEqual([status for status, result in results], [200, 409])
        self.assertEqual(self.call("GET", project), results[0][1])
        self.assertEqual(self.call("GET", project)["version"], 2)

    def test_analysis_and_comparison_use_only_design_data(self):
        design = json.loads((EXAMPLES / "experiment-analysis.json").read_bytes())
        design["resources"]["analysis-notes"]["source_folder"] = "/absent/research"
        with patch.object(Path, "open", side_effect=AssertionError("unexpected file read")):
            access = self.call("POST", "designs/analyze", design)["resource_access"]
            self.assertEqual(access["reviewer"]["analysis-notes"]["mode"], "read")
            self.assertEqual(access["external-analyst"]["analysis-notes"]["mode"], "none")
            after = json.loads(encode(design))
            after["agents"]["reviewer"]["resource_access"]["analysis-notes"] = "none"
            delta = self.call("POST", "designs/compare", {"before": design, "after": after})
            self.assertEqual(delta["resource_access_changed"][0]["after"]["mode"], "none")
        self.call("POST", "designs/compare", {"before": design}, 422)

    def test_snapshot_persistence_repeatability_and_stale_run(self):
        project = self.create()
        runs = project + "/runs"
        request = {"version": 1, "path": PATH, "input": "작업 검토"}
        run = self.call("POST", runs, request)
        self.assertEqual(run["status"], "succeeded")
        self.assertEqual([step["agent"] for step in run["steps"]], PATH)
        self.assertEqual(run["steps"][0]["input"], request["input"])
        self.assertEqual(run["steps"][1]["input"], run["steps"][0]["output"])
        repeat = self.call("POST", runs, request)
        self.assertEqual(repeat["steps"], run["steps"])
        self.design["agents"][PATH[0]]["output"] = "changed"
        self.call("PUT", project, {"version": 1, "design": self.design})
        self.call("POST", runs, request, 409)
        self.service = Service(self.db_path)
        self.assertEqual(self.call("GET", "runs/" + run["id"]), run)
        self.assertEqual(self.call("GET", runs), {"runs": [repeat, run]})
        self.assertEqual(self.call("GET", project)["design"], self.design)
        self.assertNotEqual(run["design"], self.design)

    def test_explicit_channel_path_does_not_infer_or_send(self):
        self.design["channels"]["telegram"] = {"name": "Chat", "account": "", "x": 10, "y": 50}
        self.design["connections"].extend([
            {"source": "telegram", "target": PATH[0], "input": "", "output": ""},
            {"source": PATH[0], "target": "telegram", "input": "", "output": ""},
        ])
        runs = self.create() + "/runs"

        def submit(path, expected=200):
            return self.call("POST", runs, {"path": path, "version": 1, "input": ""}, expected)

        for invalid in ([], "telegram", ["telegram"], ["unknown"], [{}]):
            submit(invalid, 422)
        self.assertEqual(self.call("GET", runs)["runs"], [])
        run = submit(["telegram", PATH[0]])
        self.assertEqual(run["status"], "succeeded")
        self.assertEqual(len(run["steps"]), 1)
        self.assertEqual(submit(["telegram", PATH[1]])["status"], "blocked")
        self.assertEqual(submit([PATH[0], "telegram"])["status"], "blocked")
        blocked = submit([PATH[0], PATH[2]])
        self.assertEqual(blocked["status"], "blocked")
        self.assertEqual(len(blocked["steps"]), 1)
        cycle = submit(["telegram", PATH[0], "telegram"])
        self.assertEqual(cycle["status"], "failed")
        self.assertEqual(cycle["steps"], [])
        self.assertEqual(self.call("GET", runs)["runs"][:2], [cycle, blocked])


if __name__ == "__main__":
    unittest.main()
