"""Offline opt-in, provenance isolation and append-only checks."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest

from ..service import Service
from . import capture, claims


SOURCE = dict(id="src", kind="source", text="12.5", locator="photo p1 [25,60,40,20]", refs=[])
CELL = dict(id="cell", kind="claim", text="12.5", locator="data.csv B2",
            refs=[dict(id="src", relation="derived")])


class ClaimsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.service = Service(Path(tmp.name) / "studio.db")
        example = Path(__file__).resolve().parents[2] / "agent-designer/examples/task-review.json"
        design = json.loads(example.read_text())
        project = self.call("POST", "/api/projects", design, 201)
        self.runs = f"/api/projects/{project['id']}/runs"
        self.data = dict(version=1, path=list(design["agents"]), input="PRIVATE run input")

    def call(self, method, path, data=None, expected=200):
        status, result = self.service.request(method, path, json.dumps(data).encode())
        self.assertEqual(status, expected, result)
        return result

    def enabled(self):
        run = self.call("POST", self.runs, dict(self.data, trace_claims=True))
        self.assertIs(self.call("GET", "/api/runs/" + run["id"])["trace_claims"], True)
        return "/api/claims/simulation/" + run["id"]

    def test_opt_in(self):
        for extra in ({}, {"trace_claims": False}):
            run = self.call("POST", self.runs, dict(self.data, **extra))
            path = "/api/claims/simulation/" + run["id"]
            self.assertEqual(self.call("GET", path), dict(enabled=False, claims=[]))
            self.call("POST", path, SOURCE, 409)
        for value in (1, "true", None, {}):
            self.call("POST", self.runs, dict(self.data, trace_claims=value), 422)
        self.call("GET", "/api/claims/job/" + run["id"], expected=404)
        self.call("POST", "/api/claims/other/" + run["id"], SOURCE, 404)

    def test_chain_persists_separately(self):
        path = self.enabled()
        history = path.replace("claims", "execution")
        before = self.call("GET", history)
        self.assertEqual(self.call("GET", path), dict(enabled=True, claims=[]))
        total = dict(id="total", text="B2 * 2 = 25", kind="calculation", seq=1,
                     refs=[dict(id="cell", relation="derived")])
        opinion = dict(id="conclusion", text="Review", kind="inference",
                       refs=[dict(id="total", relation="supports"), dict(id="src", relation="contradicts")])
        expected = []
        for item in (SOURCE, CELL, total, opinion):
            expected.append(dict(item, origin="manual"))
            self.assertEqual(self.call("POST", path, item), dict(enabled=True, claims=expected))
        self.service = Service(self.service.db_path)
        self.assertEqual(self.call("GET", path)["claims"], expected)
        self.assertEqual(self.call("GET", history), before)

    def test_bad_references_limits_and_spoofing(self):
        path = self.enabled()
        self.call("POST", self.enabled(), SOURCE)
        self.call("POST", path, CELL, 422)
        self.call("POST", path, SOURCE)
        for change in (dict(id="sk-secret"), dict(id="bad id"), dict(id=[]), dict(text=" "),
                       dict(text="x"*2001), dict(locator="x"*513), dict(kind="code"),
                       dict(origin="agent"), dict(agent="reviewer"), dict(refs=None),
                       dict(refs=CELL["refs"] * 17), dict(refs=[dict(id="cell", relation="supports")]),
                       dict(refs=[dict(id="src", relation="wrong")]), dict(refs=[{}]),
                       dict(seq=True), dict(seq=2**70), dict(seq=0), dict(seq=9999)):
            with self.subTest(change=change):
                self.call("POST", path, dict(CELL, **change), 422)
        self.assertEqual(self.call("GET", path)["claims"], [dict(SOURCE, origin="manual")])

    def test_concurrent_id_collision(self):
        path = self.enabled()
        def send(text):
            return self.service.request("POST", path, json.dumps(dict(SOURCE, text=text)).encode())[0]
        with ThreadPoolExecutor(2) as executor:
            self.assertCountEqual(executor.map(send, ("first", "second")), [200, 409])
        self.assertEqual(len(self.call("GET", path)["claims"]), 1)

    def test_job_agent_and_manual_claims(self):
        job = dict(id="f"*32, trace_claims=True, status="running", input="PRIVATE",
                   steps=[dict(agent="author", output="PRIVATE")])
        with closing(self.service._connect()) as db, db:
            db.execute("INSERT INTO openclaw_jobs VALUES (?,?,?)", (job["id"], job["status"], json.dumps(job)))
            capture.job(db, job)
            claims.append(db, "job", job["id"], SOURCE, agent="author")
        path = "/api/claims/job/" + job["id"]
        self.assertEqual(self.call("POST", path, CELL)["claims"],
                         [dict(SOURCE, origin="agent", agent="author"), dict(CELL, origin="manual")])
