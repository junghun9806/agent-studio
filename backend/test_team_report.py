"""Synthetic controller checkpoints, without a deployment or worker process."""
from copy import deepcopy
import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from . import team_report


def fixture(key, level=1, tokens=50, elapsed=3.5):
    job = dict(id=key, project_id="one", version=1, steps=[], round=1, rounds=[],
               status="succeeded", stop_reason="passed", elapsed=elapsed, tokens_used=tokens,
               reviews=[dict(round=1, decision="author_review", feedback="private",
                             votes=dict(reviewer="pass", qc="pass"))])
    if level != 3:
        job["_roadmap_draft"] = dict(level=level, roles=["planner", "developer"])
    team_report.begin(job, dict(task="1.1", base="a"*40))
    return job


class TeamReportTests(unittest.TestCase):
    def test_empty_and_partial_metering(self):
        empty = team_report.summarize({})
        for key in ("tokens", "elapsed_seconds", "reviews", "actual_roles", "retries",
                    "initial_level", "highest_level", "escalation_reasons", "resumes", "review_passed"):
            self.assertIsNone(empty[key])
        job = fixture("a", level=3, tokens=0, elapsed=0)
        job.update(status="running", reviews=[])
        row = team_report.summarize(job)
        self.assertEqual(row, dict(initial_level=3, highest_level=3, actual_roles=[],
                                   tokens=0, elapsed_seconds=0, escalation_reasons=[],
                                   reviews=[], review_passed=None, retries=0, resumes=0))
        job.update(tokens_used=45, missing_usage=True)
        self.assertIsNone(team_report.summarize(job)["tokens"])

    def test_observed_roles_and_review_results_only(self):
        job = fixture("a")
        job["_team_run"]["roles"] = ["developer"]
        job.update(escalations=[dict(from_level=1, level=3, reason="developer_request",
                                    help="test", detail="private", prior_roles=["architect"])],
                   round=2, rounds=[[dict(agent="qa", output="private")]],
                   steps=[dict(agent="developer"), dict(agent="reviewer")])
        job["reviews"][0]["round"] = 2
        job["reviews"].insert(0, dict(round=1, decision="revise", votes=dict(qc="revise")))
        before = deepcopy(job)
        row = team_report.summarize(job)
        self.assertEqual(job, before)
        self.assertEqual((row["initial_level"], row["highest_level"]), (1, 3))
        self.assertEqual(row["escalation_reasons"], ["developer_request"])
        self.assertEqual(row["actual_roles"], ["architect", "qa", "developer", "reviewer"])
        self.assertEqual(row["retries"], 1)
        self.assertEqual(row["reviews"][0]["votes"], {"qc": "revise"})
        self.assertTrue(row["review_passed"])
        self.assertNotIn("private", json.dumps(row))
        del job["reviews"][-1]["votes"]["qc"]
        self.assertIsNone(team_report.summarize(job)["review_passed"])

    def test_resume_uses_latest_cumulative_checkpoint_once(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE openclaw_jobs (id TEXT PRIMARY KEY, record TEXT)")
        first = fixture("a")
        first.update(status="stopped", reviews=[])
        child = deepcopy(first)
        child.update(id="b", resumed_from="a", status="failed", elapsed=4)
        child["_team_run"] = team_report.resume(first["_team_run"])
        last = deepcopy(child)
        last.update(id="c", resumed_from="b", status="succeeded", elapsed=5,
                    tokens_used=90, reviews=fixture("other")["reviews"])
        last["_team_run"] = team_report.resume(child["_team_run"])
        others = [dict(fixture("d"), version=2), dict(fixture("e"), project_id="two"),
                  fixture("f"), fixture("g")]
        others[2]["_team_run"]["task"] = "2.1"
        others[3]["_team_run"]["base"] = "b"*40
        for job in [first, child, last, *others]:
            db.execute("INSERT INTO openclaw_jobs VALUES (?, ?)", (job["id"], json.dumps(job)))
        before = db.total_changes
        result = team_report.report(db, "c")
        self.assertEqual(result["summary"]["resumes"], 2)
        self.assertEqual(len(result["summary"]["reviews"]), 1)
        self.assertEqual(result["comparison"]["by_initial_level"], [
            dict(initial_level=1, runs=1, mean_tokens=90, mean_seconds=5, pass_rate=1)])
        self.assertIsNone(team_report.report(db, "unknown"))
        self.assertEqual(db.total_changes, before)

    def test_advice_requires_replicated_outcomes_and_both_cost_measures(self):
        jobs = [fixture("a"), fixture("b"), fixture("c", 3, 90, 5), fixture("d", 3, 100, 6)]
        def pilot():
            return team_report.compare(jobs)["advisory_pilot_level"]
        self.assertEqual(pilot(), 1)
        jobs[0]["reviews"][0].update(decision="needs_author", votes=dict(qc="revise", reviewer="pass"))
        jobs[0]["stop_reason"] = "round_limit"
        self.assertIs(team_report.summarize(jobs[0])["review_passed"], False)
        self.assertIsNone(pilot())
        jobs[0] = fixture("a")
        jobs[2]["elapsed"] = 0
        self.assertIsNone(pilot())
        jobs[2].update(elapsed=5, missing_usage=True)
        self.assertIsNone(pilot())
        jobs.pop(2)
        self.assertIsNone(pilot())

    def test_interrupted_runs_cannot_drive_policy_advice(self):
        complete = [fixture("a"), fixture("b")]
        before_review = dict(fixture("c", 3, 90, 5), status="stopped", reviews=[])
        after_revision = dict(fixture("d", 3, 100, 6), status="failed", round=2,
                              reviews=[dict(round=1, decision="revise",
                                            votes=dict(qc="pass", reviewer="revise"))])
        for incomplete in (before_review, after_revision, dict(after_revision, status="succeeded"),
                           dict(before_review, status="succeeded", stop_reason="time_limit",
                                reviews=[dict(round=1, decision="needs_author", reason="time_limit")])):
            self.assertIsNone(team_report.summarize(incomplete)["review_passed"])
        for reason in ("time_limit", "token_limit", "usage_unavailable"):
            interrupted = dict(before_review, status="succeeded", stop_reason=reason,
                               reviews=[dict(round=1, decision="needs_author", reason=reason,
                                             votes=dict(qc="revise", reviewer="pass"))])
            self.assertIsNone(team_report.summarize(interrupted)["review_passed"])
        comparison = team_report.compare(complete + [before_review, after_revision])
        self.assertEqual(comparison, team_report.compare(complete))
        self.assertIsNone(comparison["advisory_pilot_level"])

    def test_read_only_endpoint_and_private_checkpoints(self):
        from .runtime import Runtime
        from .service import Service
        with TemporaryDirectory() as directory:
            path = Path(directory) / "studio.sqlite3"
            service = Service(path)
            runtime = Runtime(path)
            job = fixture("a"*32)
            job.update(_draft_checkpoint={"edits": "private"}, status="running",
                       escalations=[dict(from_level=1, level=3, reason="failed_checks", detail="private")])
            runtime.store(job)
            url = f"/api/openclaw/jobs/{job['id']}/team-report"
            with patch.object(Runtime, "worker_exited", side_effect=AssertionError):
                code, result = service.request("GET", url)
            self.assertEqual(code, 200)
            self.assertEqual(result["summary"]["highest_level"], 3)
            self.assertNotIn("private", json.dumps(result))
            job.update(status="stopped")
            runtime.store(job)
            code, listing = service.request("GET", "/api/openclaw/jobs")
            self.assertEqual(code, 200)
            self.assertNotIn("private", json.dumps(listing))
            self.assertNotIn("_team_run", listing["jobs"][0])
            del job["_team_run"]
            runtime.store(job)
            self.assertEqual(service.request("GET", url)[0], 404)

    @patch.dict("os.environ", STUDIO_ADAPTIVE_ROADMAP="0", STUDIO_TEAM_BOARD="0")
    def test_controller_counts_interrupted_participation_and_ignores_injected_history(self):
        from . import roadmap
        from .runtime import Runtime, write
        from .service import Service
        from .workflow import Problem
        with TemporaryDirectory() as directory:
            path = Path(directory) / "studio.sqlite3"
            Service(path)
            runtime = Runtime(path)
            packet = dict(task="1.1", base="a"*40, protocol="final-v1", goal="Test")
            write(runtime.active, dict(project_id="one", version=1, generation="mock"))
            data = dict(project_id="one", version=1, mode="parallel", path=roadmap.improvement.PATH,
                        input=json.dumps(packet), loop=dict(roadmap.rules(), final_answer=True),
                        _team_run={"initial": 1}, escalations=[{"reason": "failed_checks"}])

            def interrupted(agent, message, job, request, progress, *args, **kwargs):
                progress({"total": 4}, 1)
                raise Problem("Interrupted", 409)

            with patch.object(runtime, "project", return_value=roadmap.team()), \
                    patch.object(runtime, "launch"), patch.object(runtime, "healthy", return_value=True), \
                    patch.object(runtime, "worker_exited", return_value=False), \
                    patch.object(roadmap, "plan", return_value={"packet": packet}), \
                    patch.object(roadmap, "git", return_value=packet["base"]), \
                    patch("backend.agent_turn.conversation", side_effect=interrupted):
                job = runtime.start(data)
                runtime.work(job["id"])
                failed = runtime.job(job["id"])
                self.assertEqual(failed["status"], "failed")
                self.assertEqual(failed["steps"], [])
                child = runtime.start(failed, resume=True)
                runtime.work(child["id"])
            result = runtime.dispatch("GET", f"/jobs/{child['id']}/team-report", {})
            summary = result["summary"]
            self.assertEqual(summary["initial_level"], 3)
            self.assertEqual(summary["actual_roles"], ["planner"])
            self.assertEqual(summary["escalation_reasons"], [])
            self.assertEqual(summary["resumes"], 1)
            self.assertEqual(summary["tokens"], 8)
            self.assertIsNone(summary["review_passed"])
            self.assertEqual(result["comparison"]["by_initial_level"], [])
