"""Offline history integration checks using a disposable Studio database."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from backend import membership
from backend.service import Service
from .history import history


class HistoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "studio.sqlite3"
        self.service = Service(self.path)
        example = Path(__file__).resolve().parents[2] / "agent-designer/examples/task-review.json"
        self.design = json.loads(example.read_text())
        self.design["agents"]["search-planner"]["role"] = "PRIVATE role"
        self.design["members"] = {"forged": {}}
        self.project = self.call("POST", "/api/projects", self.design, 201)["id"]
        self.runs = f"/api/projects/{self.project}/runs"
        self.data = dict(input="PRIVATE input", version=1, path=list(self.design["agents"]))

    def call(self, method, path, data=None, expected=200):
        code, result = self.service.request(method, path, json.dumps(data).encode())
        self.assertEqual(code, expected, result)
        return result

    def test_capture_snapshot_delta_and_legacy_read(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            membership.set_policy(db, self.project, 1, {})
        run = self.call("POST", self.runs, self.data)
        self.assertNotIn("team_version", run)
        url = "/api/execution/simulation/" + run["id"]
        self.call("PUT", "/api/projects/" + self.project, dict(version=1, design=self.design))
        self.service = Service(self.path)
        record = self.call("GET", url)
        self.assertNotIn("PRIVATE", json.dumps(record))
        self.assertEqual(record["version"], 1)
        self.assertEqual(record["team_version"], 2)
        self.assertEqual(record["schema"], 1)
        self.assertCountEqual(record["team"]["agents"], self.data["path"])
        events = record["events"]
        self.assertGreaterEqual(len(events), 3)
        self.assertEqual(self.call("GET", url + "/1"), dict(record, events=events[1:]))
        self.assertEqual(self.call("GET", url + "/9007199254740991")["events"], [])
        self.assertEqual(self.call("GET", "/api/runs/" + run["id"]), run)

        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute("SELECT count(*) FROM execution_events").fetchone()[0], len(events))
            for table in ("execution_records", "execution_events"):
                self.assertNotIn("PRIVATE", str(db.execute(f"SELECT * FROM {table}").fetchall()))
            # Reproduce a historical row that predates capture.
            legacy = "c" * 32
            db.execute("INSERT INTO runs SELECT ?, project_id, version, design, path, input, "
                       "status, steps, error FROM runs WHERE id=?", (legacy, run["id"]))
            db.execute("INSERT INTO run_details SELECT ?, details FROM run_details WHERE run_id=?",
                       (legacy, run["id"]))
            db.execute("PRAGMA query_only=ON")
            self.assertEqual(history(db, "simulation", legacy, 1),
                             dict(record, id=legacy, team_version=None, events=events[1:]))

    def test_legacy_job_unknown_team_and_invalid_requests(self):
        identifier = "a" * 32
        url = "/api/execution/job/" + identifier
        job = dict(id=identifier, project_id=self.project, version=1, status="running",
                   input="PRIVATE input", steps=[dict(agent="reviewer", output="PRIVATE output")])
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO openclaw_jobs VALUES (?, ?, ?)",
                       (identifier, job["status"], json.dumps(job)))
        record = self.call("GET", url)
        self.assertIsNone(record["team"])
        self.assertNotIn("PRIVATE", json.dumps(record))
        self.assertEqual(record["status"], "running")
        for suffix in ("/-1", "/1.0", "/9007199254740992", "/", "extra"):
            self.call("GET", url + suffix, expected=404)
        self.call("GET", "/api/execution/simulation/" + identifier, expected=404)
        self.call("POST", url, expected=404)

    def test_failed_capture_rolls_back_run(self):
        with patch("backend.service.capture.simulation", side_effect=sqlite3.OperationalError):
            self.call("POST", self.runs, self.data, 503)
        self.assertEqual(self.call("GET", self.runs), {"runs": []})
