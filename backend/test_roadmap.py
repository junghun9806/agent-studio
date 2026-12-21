"""Exercise the live controller with a disposable project and scripted model replies."""
from contextlib import closing, redirect_stdout
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from . import quality, roadmap
from .workflow import Workflow, Problem
from scripts import develop


class RoadmapTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null",
                                        "-c", "user.name=Test", "-c", "user.email=test@localhost",
                                        *args], cwd=self.root, text=True).strip()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q", "-b", "main")
        self.data = self.root/"data"
        self.database = self.data/"studio.sqlite3"
        for folder in ("docs","frontend"):
            (self.root/folder).mkdir()
        (self.root/".gitignore").write_text("/data/\n")
        for name, label in zip(roadmap.DOCS, ("Groups", "그룹")):
            (self.root/name).write_text("### First implementation slice\n- [ ] Route\n"
                                        f"## 1. {label}\n- [ ] {label}\n- [ ] Search\n")
        (self.root/"frontend/manage.js").write_text("export const route = 1;\n")
        (self.root/"frontend/openclaw.test.mjs").write_text("assert.ok(route);\n")
        (self.root/"frontend/graph.js").write_text("export const count = 0;\n")
        (self.root/"frontend/graph.test.mjs").write_text("assert.equal(count, 0);\n")
        self.git("add", ".")
        self.git("commit", "-qm", "start")
        self.spec = roadmap.plan(self.root)
        self.db = develop.Service(self.database)
        self.cfg = develop.setup(self.db, roadmap.team(), roadmap.rules())
        self.edits = [dict(file="frontend/graph.js", before="count = 0", after="count = 1"),
                      dict(file="frontend/graph.test.mjs", before="count, 0", after="count, 1")]

    def reviewed(self):
        job = dict(self.cfg, id="f"*32, input=json.dumps(self.spec["packet"],ensure_ascii=False),
                   steps=[], running_agents=[], partial={}, reviews=[], rounds=[], round=1, mode="parallel")
        plan = Workflow(roadmap.team(), self.cfg["path"], "parallel")

        def respond(agent, message, cancel, publish):
            prompt = quality.prompt(job, plan, agent, message)
            reply = {}
            if agent == "developer":
                self.assertEqual(json.loads(prompt)["shared"]["original_input"], job["input"])
                reply["edits"] = self.edits
            elif agent in ("reviewer", "qc"):
                reply["verdict"] = "pass"
            elif agent == "maintainer":
                reply = dict(decision="author_review", critical_errors=0,
                             scores=dict(correctness=99, coverage=98), issues=[], targets=[], feedback="")
            return dict(agent=agent, output=json.dumps(reply))

        plan.run(job, respond, lambda:False, lambda _:None)
        result = quality.evaluate(job, plan)
        self.assertEqual(result["action"], "pass")
        job.update(status="succeeded",stop_reason=result["reason"])
        return job

    def test_controller_rejoins_prepares_and_advances(self):
        self.assertEqual(self.spec["queue"], ["1.1", "1.2", "routing.1"])
        job = self.reviewed()
        with closing(sqlite3.connect(self.database)) as conn, conn:
            conn.execute("INSERT INTO openclaw_jobs VALUES (?,?,?)", (job["id"],job["status"],json.dumps(job)))

        def suite(folder, log):
            for name in roadmap.DOCS:
                self.assertIn("- [x]", (folder/name).read_text())
            self.assertIn("count = 1", (folder/"frontend/graph.js").read_text())
            self.assertIn("count, 1", (folder/"frontend/graph.test.mjs").read_text())
            log.write_text("Ran 2 tests\n")
            return False

        with patch.object(develop,"ROOT",self.root), patch.object(develop,"DATA",self.data), \
                patch("sys.argv", ["run-development","--roadmap","--run"]), patch("os.umask"), \
                patch.dict("os.environ",{}), patch.object(develop,"provision") as provision, \
                patch("backend.git_cycle.run_tests",side_effect=suite) as runner, redirect_stdout(io.StringIO()):
            develop.main()
            develop.main()
            provision.assert_not_called()
            runner.assert_called_once()
        self.assertEqual(roadmap.plan(self.root)["packet"]["task"], "1.1")
        branch = self.git("branch","--list","studio/*","--format=%(refname:short)")
        self.git("merge","--ff-only",branch)
        self.assertEqual(roadmap.plan(self.root)["packet"]["task"], "1.2")

    def test_invalid_edits_and_vote(self):
        job = self.reviewed()
        next(s for s in job["steps"] if s["agent"]=="qc")["output"] = '{"verdict":"revise"}'
        with self.assertRaises(ValueError):
            roadmap.materialize(self.spec, job, self.cfg)
        edits = self.edits
        for invalid in (edits[:1], edits + edits, edits+[dict(edits[0],file="../outside.py")],
                        edits+[dict(edits[0],before="missing")]):
            self.edits = invalid
            with self.assertRaises(ValueError):
                roadmap.materialize(self.spec, self.reviewed(), self.cfg)

    def test_failed_suite_and_changed_translation(self):
        cycle = roadmap.RoadmapCycle(self.root,self.spec,self.reviewed(),self.cfg)
        with patch("backend.git_cycle.run_tests",side_effect=ValueError("test failed")):
            with self.assertRaises(ValueError):
                cycle.execute("prepare")
        self.assertFalse(self.git("branch","--list","studio/*"))
        self.assertEqual(cycle.execute("status")["stage"],"test_failed")
        translated = self.root/roadmap.DOCS[1]
        translated.write_text(translated.read_text().replace("[ ]","[x]",1))
        self.git("commit","-qam","drift")
        with self.assertRaises(ValueError):
            roadmap.plan(self.root)

    def test_fresh_submission_and_preflight_gate(self):
        with patch.object(develop,"DATA",self.data), patch.object(develop,"provision") as provision, \
                patch.object(develop,"call",return_value={"id":"test"}) as submit, \
                patch.object(develop,"preflight",side_effect=ValueError("denied")) as check:
            with self.assertRaises(ValueError):
                develop.launch(self.db,self.cfg,self.spec,False)
            provision.assert_not_called()
            submit.assert_not_called()
            check.side_effect = None
            develop.launch(self.db,self.cfg,self.spec,False)
            submit.assert_called_once()
            self.assertEqual(submit.call_args.args[1],"openclaw_review_loop")
            self.assertEqual(json.loads(submit.call_args.kwargs["input"]), self.spec["packet"])

    def test_previous_budget_migration_and_extension(self):
        old = dict(self.cfg["loop"], max_tokens=80_000)
        saved = develop.call(self.db, "save_loop_profile", project_id=self.cfg["project_id"],
                             version=self.cfg["version"], revision=1, path=self.cfg["path"], loop=old)
        self.assertEqual(saved["revision"], 2)
        cfg = develop.configure(self.db)
        self.assertEqual(cfg["loop"]["max_tokens"], 1_000_000)
        self.assertEqual(develop.configure(self.db), cfg)
        self.assertEqual(develop.call(self.db, "get_loop_profile",
                                     project_id=cfg["project_id"])["revision"], 3)
        job = self.reviewed()
        job.update(loop=old, stop_reason="token_limit", tokens_used=103605, elapsed=189,
                   reviews=[dict(reason="token_limit")])
        job["steps"] = [s for s in job["steps"] if s["agent"] != "maintainer"]
        graph = Workflow(roadmap.team(),job["path"],job["mode"],job["steps"])
        self.assertEqual(list(graph.ready), ["maintainer"])
        with patch.object(develop,"call",side_effect=[job,job,{"id":"child"}]) as api, \
                patch.object(develop, "preflight"), patch.object(develop, "provision"), \
                patch.object(develop, "ROOT", self.root), redirect_stdout(io.StringIO()) as out:
            develop.extend(self.db, cfg, job["id"], False)
            self.assertEqual(json.loads(out.getvalue())["remaining"],896395)
            self.assertEqual(api.call_count, 1)
            develop.extend(self.db, cfg, job["id"], True)
            self.assertEqual(api.call_args.args[1], "openclaw_continue")
            child = quality.continuation(job,api.call_args.kwargs,graph)
            self.assertEqual(child["loop"],cfg["loop"])
            self.assertEqual((len(child["steps"]),child["round"],child["tokens_used"]),(6,1,103605))

    def test_provision_protects_other_deployment_and_reuses_gateway(self):
        status = dict(installed=True, authenticated=True, deployment={"project_id":"other"},
                      gateway={"healthy":True, "running":True})
        with patch.object(develop, "call", return_value=status) as invoke:
            with self.assertRaises(ValueError):
                develop.provision(self.db, self.cfg)
            invoke.assert_called_once_with(self.db, "openclaw_status")
            invoke.reset_mock()
            status["deployment"] = self.cfg
            develop.provision(self.db, self.cfg)
            invoke.assert_called_once_with(self.db, "openclaw_status")
            invoke.reset_mock()
            status["deployment"] = None
            develop.provision(self.db, self.cfg)
            self.assertEqual(invoke.call_args.args[1], "openclaw_deploy")

    def test_context_restricted_to_direct_recipients(self):
        workflow = Workflow(roadmap.team(), self.cfg["path"], "parallel")
        with self.assertRaises(Problem):
            quality.policy(dict(roadmap.rules(),input_agents=["maintainer"]), workflow)
        self.assertEqual(roadmap.plan(self.root,"routing.1")["packet"]["goal"], "Route")
        with self.assertRaises(ValueError):
            roadmap.plan(self.root,"1.99")
