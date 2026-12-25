"""Offline job lifecycle checks with a scripted turn and isolated database."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from ..runtime import Runtime, write
from ..service import Service
from . import claims, store


class RuntimeCaptureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "local.db"
        Service(path)
        self.runtime = Runtime(path)
        self.project = dict(project_id="sample", version=1)
        write(self.runtime.active, dict(self.project, generation="demo"))
        self.design = dict(agents={"author": {"prompt": "private instructions"}},
                           groups={"team": dict(parent="", agents=["author"])},
                           resources={}, connections=[], members={"invented": {}})
        for key, result in dict(project=self.design, healthy=True, launch=None,
                                worker_exited=False).items():
            mock = patch.object(self.runtime, key, return_value=result)
            mock.start()
            self.addCleanup(mock.stop)

    def start(self):
        return self.runtime.start(dict(self.project, input="private input", path=["author"]))

    def record(self, job):
        with closing(sqlite3.connect(self.runtime.db)) as db:
            return store.read(db, "job", job["id"])

    def test_checkpoints_and_terminal_save(self):
        job = self.start()
        initial = self.record(job)
        self.assertEqual(initial["status"], "running")
        self.assertEqual(initial["team"]["agents"], ["author"])
        self.assertEqual(initial["team"]["groups"][0]["agents"], ["author"])
        reply = dict(agent="author", output="private output", usage={"total": 7})
        with patch("backend.runtime.turn", return_value=reply), \
                patch("backend.runtime.redact", side_effect=lambda text, folder: text):
            self.runtime.work(job["id"])
        final = self.record(job)
        self.assertEqual(final["status"], "succeeded")
        self.assertEqual(final["events"][:len(initial["events"])], initial["events"])
        step, = [event for event in final["events"] if event["type"] == "step"]
        self.assertEqual(step["tokens"], 7)
        self.assertGreaterEqual(step["duration_ms"], 0)
        self.assertNotIn("private", json.dumps(final))
        self.runtime.store(self.runtime.job(job["id"]))
        self.assertEqual(self.record(job), final)

    def test_parallel_worker_records_both_parents(self):
        self.design["agents"].update(editor={}, reviewer={})
        self.design["connections"] = [dict(source=a, target="reviewer") for a in ("author", "editor")]
        self.design["connections"].append(dict(source="author", target="editor"))
        job = self.runtime.start(dict(self.project, input="private input", mode="parallel",
                                      path=["author", "editor", "reviewer"]))

        def reply(folder, agent, *args):
            return dict(agent=agent, output="private output")

        with patch("backend.runtime.turn", side_effect=reply), \
                patch("backend.runtime.redact", side_effect=lambda text, folder: text):
            self.runtime.work(job["id"])
        record = self.record(job)
        self.assertEqual(record["status"], "succeeded")
        self.assertCountEqual([(e["source"], e["target"]) for e in record["events"]
                               if e["type"] == "handoff"],
                              [("author", "editor"), ("author", "reviewer"), ("editor", "reviewer")])

    def test_seed_and_resumed_round_count_only_new_work(self):
        self.design["agents"]["judge"] = {}
        self.design["connections"] = [dict(source="author", target="judge")]
        request = dict(self.project, input="private input", mode="parallel", path=["author", "judge"])
        seed = self.runtime.start(request)
        author = dict(agent="author", output="private result", usage={"total": 91}, duration_ms=300)
        judge = dict(agent="judge", output="private review", usage={"total": 7})
        seed.update(status="succeeded", steps=[author, judge])
        self.runtime.store(seed)
        child = self.runtime.start(dict(request, loop={}, seed_job=seed["id"]))
        self.assertEqual(child["steps"], [author])
        child.update(status="stopped", steps=[author, judge])
        self.runtime.store(child)
        events = self.record(child)["events"]
        self.assertTrue(any(e.get("status") == "reuse" and e.get("agent") == "author" for e in events))
        self.assertEqual([e["tokens"] for e in events if "tokens" in e], [7])
        self.assertFalse(any("duration_ms" in e for e in events))

        child.update(round=2, rounds=[child["steps"]], steps=[],
                     reviews=[dict(round=1, targets=["author"])])
        self.runtime.store(child)
        resumed = self.runtime.start(self.runtime.job(child["id"]), resume=True)
        resumed.update(status="stopped", steps=[dict(author, usage={"total": 13})])
        self.runtime.store(resumed)
        events = self.record(resumed)["events"]
        self.assertEqual([e["tokens"] for e in events if "tokens" in e], [13])
        self.assertNotIn("_execution_reused", json.dumps(events))
        code, response = self.runtime.request("GET", "/jobs/" + resumed["id"], b"")
        self.assertEqual(code, 200)
        self.assertNotIn("_execution_reused", response)

    def test_resuming_does_not_repeat_helper_activity(self):
        state = dict(live_authorized=True, policy=dict(enabled=True, paused=False),
                     version=3, members={})
        helper = dict(actor="author", agent="auto-reviewer")
        changes = [dict(helper, action="register", dispatch=True), dict(helper, action="remove")]
        report = dict(helper, output="private report", tokens=45)
        with patch("backend.membership.live_authorized", return_value=True), \
                patch("backend.membership.snapshot", return_value=state):
            first = self.start()
            first.update(status="stopped", team_events=changes, team_outputs=[report])
            self.runtime.store(first)
            child = self.runtime.start(self.runtime.job(first["id"]), resume=True)
        child["team_events"].extend(changes)
        child["team_outputs"].append(dict(report, tokens=12))
        self.runtime.store(child)
        events = self.record(child)["events"]
        self.assertEqual([e["tokens"] for e in events if "tokens" in e], [12])
        self.assertEqual([e["type"] for e in events if e["type"] in ("join", "leave")],
                         ["join", "leave"])

    def test_worker_exit_keeps_original_membership(self):
        state = dict(live_authorized=True, policy=dict(enabled=True, paused=False),
                     version=3, members={"auto-reviewer": {"role": "reviewer"}})
        with patch("backend.membership.live_authorized", return_value=True), \
                patch("backend.membership.snapshot", return_value=state):
            job = self.start()
        self.design["groups"].clear()
        with patch.object(self.runtime, "worker_exited", return_value=True):
            self.assertEqual(self.runtime.job(job["id"])["status"], "failed")
        record = self.record(job)
        self.assertEqual(record["status"], "failed")
        self.assertIn("auto-reviewer", record["team"]["agents"])
        self.assertEqual(record["team"]["groups"][0]["id"], "team")
        self.assertNotIn("private", json.dumps(record))

    def test_opt_in_claims_follow_handoffs_without_leaking_trailers(self):
        self.runtime.enabled = True
        self.design["agents"]["editor"] = {}
        self.design["connections"] = [dict(source="author", target="editor")]
        payload = dict(self.project, input="private input", path=["author", "editor"])
        status, _ = self.runtime.request("POST", "/run", json.dumps(dict(payload, trace_claims=1)).encode())
        self.assertEqual(status, 422)
        status, job = self.runtime.request("POST", "/run", json.dumps(dict(payload, trace_claims=True)).encode())
        self.assertEqual(status, 200)
        prompts = {}
        responses = {
            "author": [dict(id="s", kind="source", text="5 kg", locator="sales.csv!B2", refs=[]),
                       dict(id="c", kind="calculation", text="5*2=10 kg",
                            refs=[dict(id="s", relation="derived")])],
            "editor": [dict(id="s", kind="inference", text="Over limit",
                            refs=[dict(id="a1_c", relation="supports")])],
        }

        def reply(folder, agent, message, *args):
            prompts[agent] = message
            return dict(agent=agent, output="Answer\nSTUDIO_CLAIMS: " + json.dumps(responses[agent]))

        with patch("backend.runtime.turn", side_effect=reply):
            self.runtime.work(job["id"])
        saved = self.runtime.job(job["id"])
        self.assertEqual(saved["status"], "succeeded")
        self.assertEqual([step["output"] for step in saved["steps"]], ["Answer", "Answer"])
        self.assertNotIn("sales.csv", json.dumps(saved))
        self.assertIn("STUDIO_CLAIMS:", prompts["author"])
        self.assertTrue(prompts["editor"].startswith("Answer\n\n"))
        self.assertIn("a1_c", prompts["editor"])
        self.assertNotIn("sales.csv", prompts["editor"])
        record = self.record(saved)
        self.assertNotIn("sales.csv", json.dumps(record))
        with closing(sqlite3.connect(self.runtime.db)) as db:
            evidence = claims.read(db, "job", job["id"])["claims"]
        self.assertNotIn("private", json.dumps(evidence))
        self.assertEqual([item["id"] for item in evidence], ["a1_s", "a1_c", "a2_s"])
        self.assertEqual(evidence[1]["refs"], [dict(id="a1_s", relation="derived")])
        self.assertEqual(evidence[2]["refs"], [dict(id="a1_c", relation="supports")])
        for item in evidence:
            self.assertEqual(item["origin"], "agent")
            event = record["events"][item["seq"] - 1]
            self.assertEqual((event["type"], event["agent"]), ("step", item["agent"]))

    def test_structured_and_default_turns_remain_unchanged(self):
        self.design["agents"]["editor"] = {}
        self.design["connections"] = [dict(source="author", target="editor")]
        for mode, trace in [("sequential", False), ("delegate", True)]:
            job = self.runtime.start(dict(self.project, path=["author", "editor"], input="test",
                                          mode=mode, trace_claims=trace))
            answer = '{"output":"answer","next":[]}' if trace else "Answer\nSTUDIO_CLAIMS: []"
            def reply(folder, agent, *args):
                return dict(agent=agent, output=answer)

            with patch("backend.runtime.turn", side_effect=reply) as turn:
                self.runtime.work(job["id"])
            self.assertNotIn("STUDIO_CLAIMS:", turn.call_args_list[0].args[2])
            saved = self.runtime.job(job["id"])
            self.assertEqual(saved["status"], "succeeded")
            self.assertEqual(saved["steps"][0]["output"], "answer" if trace else answer)

    def test_bad_trailers_do_not_break_answers_or_create_partial_evidence(self):
        valid = dict(id="s", text="Observed", kind="source", refs=[])
        for trailer in ("invalid", json.dumps([valid, dict(valid, id="t", kind="bad")]),
                        json.dumps([valid, dict(valid, id="t", refs=[dict(id="absent", relation="derived")])]),
                        json.dumps([dict(valid, seq=1)]), json.dumps([dict(valid, text="sk-0123456789abc")])):
            with self.subTest(trailer=trailer):
                job = self.runtime.start(dict(self.project, path=["author"], input="test", trace_claims=True))
                reply = dict(agent="author", output="Answer\nSTUDIO_CLAIMS: " + trailer)
                with patch("backend.runtime.turn", return_value=reply):
                    self.runtime.work(job["id"])
                saved = self.runtime.job(job["id"])
                self.assertEqual(saved["status"], "succeeded")
                self.assertEqual(saved["steps"][0]["output"], "Answer")
                with closing(sqlite3.connect(self.runtime.db)) as db:
                    self.assertEqual(claims.read(db, "job", job["id"])["claims"], [])

    def test_streaming_hides_trailer_in_each_checkpoint(self):
        write(self.runtime.active, dict(self.project, generation="demo", streaming=True))
        job = self.runtime.start(dict(self.project, path=["author"], input="test", stream=True,
                                      trace_claims=True))
        partials = []
        save = self.runtime.store

        def observe(job, **kwargs):
            partials.extend(job["partial"].values())
            save(job, **kwargs)

        def stream(folder, agent, message, session, check, publish):
            text = 'Answer\nSTUDIO_CLAIMS: [{"id":"s","kind":"source","text":"Observed","refs":[]}]'
            publish(text[:25])
            publish(text)
            return dict(agent=agent, output=text)

        with patch("backend.streaming.stream_turn", side_effect=stream), \
                patch.object(self.runtime, "store", side_effect=observe):
            self.runtime.work(job["id"])
        self.assertEqual(partials, ["Answer\n", "Answer\n"])
        with closing(sqlite3.connect(self.runtime.db)) as db:
            item, = claims.read(db, "job", job["id"])["claims"]
        self.assertEqual(item["id"], "a1_s")
