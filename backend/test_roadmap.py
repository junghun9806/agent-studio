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

    def test_workshop_queue_preserves_ids_and_limits_edit_scopes(self):
        tasks = [f"5.{i}" for i in range(1, 9)]
        for name in roadmap.DOCS:
            (self.root / name).write_text("## 5. Workshop\n" + "".join(
                f"- [ ] Pilot {key}\n" for key in tasks))
        for scope in roadmap.PILOT_SCOPES.values():
            for filename in scope.split():
                path = self.root / filename
                path.parent.mkdir(exist_ok=True, parents=True)
                path.touch()
        self.git("add", ".")
        self.git("commit", "-qm", "workshop")
        self.assertEqual(roadmap.plan(self.root)["queue"], tasks)
        for key in tasks:
            spec = roadmap.plan(self.root, key)
            self.assertEqual(set(spec["sources"]), set(roadmap.PILOT_SCOPES[key].split()))
            self.assertTrue(any(roadmap.is_test(p) for p in spec["sources"]))
            self.assertNotIn("backend/deployment.py", spec["sources"])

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

    def test_round_history_resume_diff_restore_and_retest(self):
        from .round_history import inspect
        parent = self.reviewed()
        parent.update(continued_by="a"*32)
        parent["reviews"] = [dict(round=1,reason="retry")]
        base = self.git("rev-parse","HEAD")
        first = inspect(self.root,parent,None)
        self.assertEqual(first["rounds"][0]["reason"],"retry")
        self.git("commit","--allow-empty","-qm","new controller")
        self.spec = roadmap.plan(self.root)
        self.edits = [dict(e,after=e["after"].replace("1","2")) for e in self.edits]
        child = self.reviewed()
        child.update(id=parent["continued_by"],resumed_from=parent["id"],round=2,rounds=[parent["steps"]])
        def view(**kwargs):
            return inspect(self.root,child,lambda key:parent,**kwargs)
        result = view()
        a,b = result["rounds"]
        self.assertEqual(result,view())
        self.assertEqual(first["branch"],result["branch"])
        self.assertEqual(self.git("rev-parse",b["commit"]+"^"),a["commit"])
        self.assertEqual(self.git("rev-parse",a["commit"]+"^"),base)
        self.assertEqual(self.git("diff","HEAD",b["commit"],"--","docs"),"")
        self.assertIn("+export const count = 2;",view(compare=[1,2]))
        self.assertEqual(view(compare=[2,2]),"")
        saved = self.root/view(restore=1)["restored"]
        self.assertIn("count = 1",(saved/"frontend/graph.js").read_text())
        self.assertEqual(self.git("-C",str(saved),"rev-parse","HEAD"),a["commit"])
        with self.assertRaises(ValueError):
            view(restore=1)
        with patch("backend.git_cycle.run_tests",return_value=False) as suite:
            def run(work,log):
                self.assertIn("count = 2",(work/"frontend/graph.js").read_text())
                log.write_text("OK")
                return False
            suite.side_effect = run
            self.assertEqual(view(test_round=2)["tested"]["round"],2)
        self.assertEqual(self.git("branch","--show-current"),"main")
        self.assertEqual(self.git("status","--porcelain"),"")
        self.assertFalse(self.git("branch","--list","studio/*"))
        self.git("branch","-f",result["branch"],"HEAD")
        with self.assertRaises(ValueError):
            view()

    def test_round_history_rejects_private_or_unlinked_edits(self):
        from .round_history import archive
        self.edits[0]["after"] = "password = 'example_only'"
        job = self.reviewed()
        with self.assertRaises(ValueError):
            archive(self.root,job,None)
        self.assertEqual(self.git("branch","--list","development/*"),"")
        with self.assertRaises(ValueError):
            archive(self.root,dict(job,resumed_from="x"),lambda _:job)

    def test_opt_in_scripted_selection_and_publication_replay(self):
        from .runtime import Runtime, write
        from scripts import automatic
        from threading import local
        (self.root/"backend").mkdir()
        (self.root/"backend/agent_turn.py").write_text("# final protocol\n")
        self.git("add", "backend")
        self.git("commit", "-qm", "enable final answers")
        spec = roadmap.plan(self.root)
        packet = spec["packet"]
        cfg = roadmap.task_config(self.cfg, packet)
        rt = Runtime(self.database)
        write(rt.active, dict(project_id=cfg["project_id"], version=cfg["version"], generation="mock"))
        paths = sorted(spec["sources"])
        seen, maintainer_messages = [], []
        worker = local()
        failure = None
        current_round = 1
        def suite(root, job, spec, edits):
            nonlocal current_round
            current_round = job["round"]
            return dict(passed=not (failure == worker.agent and job["round"] == 1),
                        tree="candidate-tree" if job["round"] == 1 else "repaired-tree",
                        optional_checks_skipped=False)
        def turn(folder, agent, message, *args):
            worker.agent = agent
            seen.append(agent)
            payload = json.loads(message)
            if agent == "developer":
                if "observation" not in payload:
                    revising = '"previous":' in payload.get("task", "")
                    changes = [dict(index=i, edit=dict(edit, after=edit["after"].replace("1", "2"))
                               if revising else edit) for i, edit in enumerate(self.edits)]
                    answer = dict(status="working", action="stage", changes=changes)
                elif "count" in payload["observation"]:
                    answer = dict(status="working", action="test")
                else:
                    answer = dict(status="final", answer=dict(use_draft=True,
                                  rationale="Scripted candidate", test_plan="Isolated suite"))
            elif agent in ("reviewer", "qc") and "observation" not in payload:
                answer = dict(status="working", action="test")
            else:
                body = {"planner": {"steps": ["plan"]}, "architect": {"design": "design"},
                        "qa": {"acceptance_tests": ["check"]}}
                if agent == "planner" and failure:
                    body[agent]["steps"] = [dict(issue="failed-isolated-test",
                        reproduction="Run the isolated suite", files=[e["file"] for e in self.edits],
                        acceptance="Both isolated checks pass on the revised count")]
                if agent == "maintainer":
                    maintainer_messages.append(message)
                    if failure and current_round == 1:
                        body[agent] = dict(decision="revise", critical_errors=1,
                            scores=dict(correctness=70, coverage=70), issues=["failed-isolated-test"],
                            targets=["developer"], feedback="Repair the isolated failure.")
                    else:
                        body[agent] = dict(decision="author_review", critical_errors=0,
                            scores=dict(correctness=99, coverage=98), issues=[], targets=[], feedback="")
                if agent in ("reviewer", "qc"):
                    verdict = "revise" if failure == agent and current_round == 1 else "pass"
                    body[agent] = dict(verdict=verdict)
                    if verdict == "revise":
                        body[agent]["repair"] = dict(target="developer", issue="failed-isolated-test",
                                                     feedback="Repair the isolated failure.")
                answer = dict(status="final", answer=body[agent])
            return dict(agent=agent, output=json.dumps(answer), usage={"total":5})
        scopes = [
            {"components": [{"kind": "local_style", "verified_paths": paths}]},
            {"components": [{"kind": "ordinary_feature", "paths": paths}]},
            {"components": [{"kind": "team_policy"}]},
        ]
        with patch("backend.runtime.ROOT", self.root), patch.object(rt, "healthy", return_value=True), \
                patch.object(rt, "launch"), patch("backend.runtime.alive", return_value=True), \
                patch("backend.runtime.Runtime.worker_exited", return_value=False), \
                patch("backend.runtime.turn", side_effect=turn), \
                patch("backend.agent_turn.check_draft", side_effect=suite), \
                patch.dict("os.environ", {"STUDIO_ADAPTIVE_ROADMAP":"1"}):
            for level, scope in enumerate(scopes, 1):
                with self.subTest(level=level):
                    failure = None
                    write(rt.root/"adaptive-team.json", {packet["task"]:dict(
                        base=packet["base"], paths=paths, scope=scope)})
                    seen.clear()
                    request = dict(cfg, mode="parallel", input=json.dumps(packet, ensure_ascii=False))
                    with self.assertRaises(Problem):
                        rt.start(dict(request, loop=dict(cfg["loop"], reviewers=["reviewer"])))
                    original = rt.start(request)
                    self.assertEqual(original["path"], cfg["path"])
                    self.assertEqual(original["_roadmap_draft"]["level"], level)
                    rt.work(original["id"])
                    result = rt.job(original["id"])
                    self.assertEqual(result.get("stop_reason"), "passed", result.get("error"))
                    draft = set(original["_roadmap_draft"]["roles"])
                    required = draft | {"reviewer", "qc", "maintainer"}
                    self.assertEqual({s["agent"] for s in result["steps"]}, required)
                    self.assertEqual(set(result["skipped"]), set(cfg["path"]) - required)
                    self.assertEqual(set(seen), required)
                    self.assertTrue(all(next(s for s in result["steps"] if s["agent"]==a)
                                        ["draft_tests"][0]["passed"] for a in ("developer","reviewer","qc")))
                    automatic.check_review(result)
                    for change in (lambda j: j["steps"].pop(),
                                   lambda j: next(s for s in j["steps"] if s["agent"]=="developer").pop("draft_tests"),
                                   lambda j: next(s for s in j["steps"] if s["agent"]=="developer").update(
                                       output=json.dumps({"edits":[] })),
                                   lambda j: next(s for s in j["steps"] if s["agent"]=="reviewer")
                                       ["draft_tests"][0].update(tree="different-tree"),
                                   lambda j: next(s for s in j["steps"] if s["agent"]=="qc")
                                       ["draft_tests"][0].update(passed=False),
                                   lambda j: next(s for s in j["steps"] if s["agent"]=="qc")
                                       .update(output=json.dumps({"verdict":"revise"}))):
                        altered = json.loads(json.dumps(result))
                        change(altered)
                        with self.assertRaises((ValueError, Problem)):
                            automatic.check_review(altered)
            for failure, level in (("reviewer", 1), ("qc", 1), ("qc", 3)):
                with self.subTest(failed_role=failure, level=level):
                    write(rt.root/"adaptive-team.json", {packet["task"]:dict(
                        base=packet["base"], paths=paths, scope=scopes[level - 1])})
                    seen.clear()
                    maintainer_messages.clear()
                    repaired = rt.start(dict(cfg, mode="parallel", input=json.dumps(packet, ensure_ascii=False)))
                    rt.work(repaired["id"])
                    outcome = rt.job(repaired["id"])
                    self.assertEqual(outcome["round"], 2)
                    self.assertEqual(len(outcome["rounds"]), 1)
                    self.assertEqual(len(maintainer_messages), 2)
                    self.assertIn("repair_steps", maintainer_messages[-1])
                    self.assertEqual(seen.count("planner"), 1 if level == 1 else 2)
                    for role in ("reviewer", "qc", "maintainer"):
                        checked = next(s for s in outcome["steps"] if s["agent"] == role)
                        self.assertEqual(checked["_candidate_tree"], "repaired-tree")
                    failed = next(s for s in outcome["rounds"][0] if s["agent"] == failure)
                    self.assertEqual(json.loads(failed["output"])["verdict"], "revise")
                    self.assertFalse(failed["draft_tests"][-1]["passed"])
                    self.assertTrue(failed["draft_tests"][-1]["matches_final"])
                    self.assertEqual(failed["_candidate_tree"], "candidate-tree")
                    self.assertEqual(outcome["reviews"][0]["votes"][failure], "revise")
                    self.assertEqual(outcome["reviews"][0]["decision"], "revise")
                    self.assertIn("revise", maintainer_messages[0])
                    self.assertEqual(outcome.get("stop_reason"), "passed", outcome.get("error"))
                    automatic.check_review(outcome)
            failure = None
            write(rt.root/"adaptive-team.json", {packet["task"]:dict(
                base="0"*40, paths=paths, scope=scopes[0])})
            default = rt.start(dict(cfg, mode="parallel", input=json.dumps(packet, ensure_ascii=False)))
            self.assertNotIn("_roadmap_draft", default)
            self.assertEqual(default["path"], cfg["path"])

    def test_worker_archives_final_draft_before_approval(self):
        from .runtime import Runtime, write
        (self.root/"backend").mkdir()
        (self.root/"backend/agent_turn.py").write_text("# explicit completion\n")
        self.git("add","backend")
        self.git("commit","-qm","enable final")
        packet = roadmap.plan(self.root)["packet"]
        cfg = roadmap.task_config(self.cfg,packet)
        rt = Runtime(self.database)
        write(rt.active,dict(project_id=cfg["project_id"],version=cfg["version"],generation="mock"))
        def turn(folder,agent,*rest):
            body = {"planner":{"steps":["plan"]},"architect":{"design":"design"},
                    "qa":{"acceptance_tests":["check"]},"developer":{"edits":self.edits},
                    "maintainer":dict(decision="author_review",critical_errors=0,
                    scores=dict(correctness=99,coverage=98),issues=[],targets=[],feedback="")}
            answer = body.get(agent,{"verdict":"pass"})
            return dict(agent=agent,output=json.dumps(dict(status="final",answer=answer)),usage={"total":5})
        with patch("backend.runtime.ROOT",self.root), patch.object(rt,"healthy",return_value=True), \
                patch.object(rt,"launch"), patch("backend.runtime.alive",return_value=True), patch("backend.runtime.Runtime.worker_exited",return_value=False), \
                patch("backend.runtime.turn",side_effect=turn):
            job = rt.start(dict(cfg,mode="parallel",input=json.dumps(packet,ensure_ascii=False)))
            rt.work(job["id"])
            result = rt.job(job["id"])
        self.assertEqual(result.get("stop_reason"),"passed",result.get("error"))
        branch = self.git("branch","--list","development/*","--format=%(refname:short)")
        self.assertIn("count = 1",self.git("show",branch+":frontend/graph.js"))
        self.assertEqual(packet["base"],self.git("rev-parse","HEAD"))
        self.assertTrue(any("Git "+branch in line for line in result["logs"]))

    @patch.dict("os.environ", STUDIO_TEAM_BOARD="1")
    def test_worker_clarifies_and_requires_fresh_review(self):
        from .runtime import Runtime, write
        (self.root/"backend").mkdir()
        (self.root/"backend/agent_turn.py").write_text("# explicit completion\n")
        self.git("add","backend")
        self.git("commit","-qm","enable final")
        packet = roadmap.plan(self.root)["packet"]
        cfg = roadmap.task_config(self.cfg,packet)
        rt = Runtime(self.database)
        write(rt.active,dict(project_id=cfg["project_id"],version=cfg["version"],generation="mock"))
        discussions, revisions = [], []
        def turn(folder,agent,text,session,*rest):
            message = json.loads(text)
            if "clarification" in message:
                discussions.append((agent, session, message))
                answer = (dict(question="Which viewport?") if agent=="developer"
                          else dict(criterion=agent+" check at 720px"))
            else:
                if agent=="developer":
                    revisions.append(text)
                pending = len(revisions) < 3
                body = {"planner":{"steps":["plan"],"board_note":"plan"},"architect":{"design":"design"},
                        "qa":{"acceptance_tests":["check"]},"developer":{"edits":self.edits,"board_note":"draft"},
                        "maintainer":dict(decision="revise" if pending else "author_review",critical_errors=0,
                            scores=dict(correctness=99,coverage=98),issues=["panel"] if pending else [],
                            targets=["developer"] if pending else [],feedback="Fix panel" if pending else "")}
                answer = body.get(agent,{"verdict":"revise" if pending else "pass"})
            return dict(agent=agent,output=json.dumps(dict(status="final",answer=answer)),usage={"total":5})
        with patch("backend.runtime.ROOT",self.root), patch.object(rt,"healthy",return_value=True), \
                patch.object(rt,"launch"), patch("backend.runtime.alive",return_value=True), \
                patch.object(rt,"worker_exited",return_value=False), patch("backend.runtime.turn",side_effect=turn):
            job = rt.start(dict(cfg,mode="parallel",input=json.dumps(packet,ensure_ascii=False)))
            rt.work(job["id"])
            result = rt.job(job["id"])
        self.assertEqual(result.get("stop_reason"),"passed",result.get("error"))
        self.assertEqual([r["reason"] for r in result["reviews"]],["retry","clarified_objection","passed"])
        self.assertEqual([a for a,_,_ in discussions],["developer","reviewer","qc"])
        self.assertEqual(len({s for _,s,_ in discussions}),3)
        self.assertNotIn("reviewer check",str(discussions[-1]))
        self.assertIn("qc check at 720px",revisions[-1])
        self.assertEqual(result["tokens_used"],(7+4+3+4)*5)
        self.assertGreater(result["reviews"][1]["clarification"]["board_seq"],0)

    def test_campaign_budget_stops_at_five_and_preserves_original_job(self):
        from .runtime import Runtime
        rt = Runtime(self.database)
        job = self.reviewed()
        job.update(round=4, stop_reason="round_limit", elapsed=1703, tokens_used=653458,
                   resumed_from="previous", reviews=[dict(round=4,reason="round_limit",targets=["developer"],
                   feedback="Refresh labels",issues=["nav-live"])])
        job["loop"] = dict(roadmap.task_config(self.cfg,self.spec["packet"])["loop"],max_seconds=3600)
        next(s for s in job["steps"] if s["agent"]=="reviewer")["output"] = '{"verdict":"revise"}'
        rt.store(job)
        with patch.object(develop,"ROOT",self.root):
            result = develop.set_budget(self.db,self.cfg,job["id"],180,5000000,30)
        self.assertEqual((result["checkpoint"],result["remaining_tokens"]),(5,4346542))
        saved = rt.job(job["id"])
        self.assertEqual(saved["loop"],job["loop"])
        _, child = develop.repair_checkpoint(self.root,self.cfg,saved)
        self.assertEqual((child["loop"]["max_seconds"],child["loop"]["max_tokens"]),(10800,5000000))
        self.assertEqual(child["loop"]["max_rounds"],5)
        with self.assertRaises(ValueError):
            develop.repair_checkpoint(self.root,self.cfg,saved,rounds=30)
        child.update(status="succeeded",steps=job["steps"],reviews=[dict(job["reviews"][0],round=5)])
        _, second = develop.repair_checkpoint(self.root,self.cfg,child)
        self.assertEqual((second["round"],second["loop"]["max_rounds"]),(6,10))

    def test_auth_recovery_and_current_round_summary(self):
        from scripts import automatic
        from .runtime import Runtime,write
        rt = Runtime(self.database)
        write(rt.active,dict(generation="deployment",auth_method="siwc"))
        job = dict(round=5,roadmap_budget=dict(offset=0),reviews=[dict(round=4,scores={"coverage":90})],
                   status="failed",deployment="deployment",logs=["time developer failed"],path=["developer"],
                   error="OpenClaw agent failed (exit 1). Check configuration and authentication.")
        self.assertIsNone(automatic.review_summary(job)["scores"])
        with patch.object(automatic,"cli",return_value={}) as cli,patch.object(rt,"control") as control:
            with self.assertRaises(ValueError):
                automatic.refresh_gateway(rt,job)
            control.assert_not_called()
            cli.return_value = {"auth":{"oauth":{"profiles":[{"provider":"openai","status":"ok"}]}}}
            automatic.refresh_gateway(rt,job)
            self.assertIn("developer",cli.call_args.args)
            control.assert_called_once_with("restart")
            with patch.object(rt,"current",return_value=True),self.assertRaises(ValueError):
                automatic.refresh_gateway(rt,job)
            control.assert_called_once()

    def test_automatic_publish_gates_and_follow_up(self):
        from scripts import automatic
        from .runtime import Runtime, write
        job = self.reviewed()
        job.update(logs=[],tokens_used=100,elapsed=10,roadmap_budget=dict(max_seconds=1200,max_tokens=1000000,
                   max_rounds=30,offset=27))
        for step in job["steps"]:
            step["status"]="final"
        rt = Runtime(self.database)
        rt.store(job)
        write(rt.active,dict(project_id=job["project_id"],version=job["version"],generation="mock"))
        self.git("init","-q","--bare","-b","main",str(self.data/"remote-auto"))
        self.git("remote","add","origin",str(self.data/"remote-auto"))
        self.git("push","-q","origin","main")
        job = rt.job(job["id"])
        cycle = roadmap.RoadmapCycle(self.root,self.spec,job,self.cfg)
        repo = "example/studio"
        def api(path,method="GET",**body):
            if path=="/git/ref/heads/main":
                return {"object":{"sha":cycle.base}}
            if path.startswith("/pulls?"):
                return []
            if path=="/pulls/2/merge":
                self.assertEqual(body["sha"],cycle.state["commit"])
                merged = self.git("commit-tree",cycle.state["tree"],"-p",cycle.base,"-p",body["sha"],"-m","merge")
                self.git("push","-q","origin",merged+":refs/heads/main")
                return dict(merged=True,sha=merged)
            return dict(number=2,state="open",draft=False,html_url="example",base=dict(ref="main",sha=cycle.base),
                        head=dict(ref=cycle.branch,repo=dict(full_name=repo),sha=cycle.state["commit"]))
        def suite(work,log):
            log.write_text("Ran 3 tests")
            return False
        with patch.object(cycle,"remote",return_value=repo),patch.object(cycle,"api",side_effect=api), \
                patch.object(cycle,"test",side_effect=suite),redirect_stdout(io.StringIO()):
            with self.assertRaises(ValueError):
                automatic.promote(rt,dict(job,missing_usage=True),cycle,repo)
            state = automatic.promote(rt,job,cycle,repo)
            self.assertEqual(state["stage"],"synced")
            self.assertEqual(rt.job(job["id"])["automatic_commit"],state["commit"])
        with patch.object(automatic,"ROOT",self.root), patch.object(automatic,"DATA",self.data), \
                patch.object(automatic,"check_remote"), patch.object(automatic,"preflight"), \
                patch.object(automatic,"provision"),patch.object(Runtime,"healthy",return_value=True), \
                patch.object(Runtime,"launch") as launch,patch("backend.runtime.alive",return_value=True), patch("backend.runtime.Runtime.worker_exited",return_value=False):
            child=automatic.next_task(self.db,self.cfg,job,repo)
            self.assertEqual((child["tokens_used"],child["elapsed"],child["loop"]["max_rounds"]),(100,10,2))
            self.assertEqual(json.loads(child["input"])["base"],state["merged"])
            self.assertEqual(json.loads(child["input"])["task"],"1.2")
            self.assertEqual(child["steps"],[])
            self.assertEqual(automatic.next_task(self.db,self.cfg,job,repo)["id"],child["id"])
            launch.assert_called_once()

        (self.root/"controller.py").write_text("# controller update\n")
        self.git("add","controller.py")
        self.git("commit","-qm","update controller")
        updated = self.git("rev-parse","HEAD")
        with self.assertRaises(ValueError):
            automatic.promote(rt,job,cycle,repo)
        self.assertEqual(automatic.promote(rt,job,cycle,repo,next_base=updated)["merged"],state["merged"])
        (self.root/"frontend/graph.js").write_text("export const count = 7;\n")
        self.git("commit","-qam","change reviewed source")
        with self.assertRaises(ValueError):
            automatic.promote(rt,job,cycle,repo,next_base=self.git("rev-parse","HEAD"))

    def test_recheck_limits_and_synced_reload(self):
        from scripts import automatic
        budget = dict(max_rounds=15,offset=5,max_tokens=100,max_seconds=60)
        job = dict(id="a"*32,status="succeeded",stop_reason="repeated_objection",round=2,
                   tokens_used=70,elapsed=30,loop=dict(max_rounds=5),roadmap_budget=budget)
        self.assertTrue(automatic.can_recheck(job))
        for change in (dict(round=5),dict(tokens_used=100),dict(elapsed=60),dict(missing_usage=True),
                       dict(stop_reason="author_required"),dict(status="failed")):
            self.assertFalse(automatic.can_recheck(dict(job,**change)))
        head = self.git("rev-parse","HEAD")
        state = dict(stage="synced",local_main=head,merged=head)
        with patch.object(automatic,"ROOT",self.root), patch("os.execv") as launch, patch("os.chdir"), redirect_stdout(io.StringIO()):
            automatic.reload_synced(head,state,job,budget)
            automatic.reload_synced("before",state,job,dict(budget,max_rounds=7))
            launch.assert_not_called()
            automatic.reload_synced("before",state,job,budget)
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[1][-5:],["--auto",job["id"],"--rounds","15","--run"])
            (self.root/"unexpected").touch()
            with self.assertRaises(ValueError):
                automatic.reload_synced("before",state,job,budget)

    def test_lower_campaign_limit_only_after_approval(self):
        from scripts.automatic import continuation_budget
        job = dict(roadmap_budget=dict(offset=0,max_rounds=30),round=5,stop_reason="passed",approved=True)
        self.assertEqual(continuation_budget(job,15)["max_rounds"],15)
        self.assertEqual(job["roadmap_budget"]["max_rounds"],30)
        for value in (4,31):
            with self.assertRaises(ValueError):
                continuation_budget(job,value)
        with self.assertRaises(ValueError):
            continuation_budget(dict(job,approved=False),15)

    def test_planner_session_reuse_and_isolation(self):
        from .runtime import Runtime
        from uuid import uuid4
        rt = Runtime(self.database)
        job = self.reviewed()
        previous = str(uuid4())
        next(s for s in job["steps"] if s["agent"]=="planner")["session_id"] = previous
        rt.store(job)
        project = job["project_id"]
        with rt.planner_session(project) as session:
            self.assertEqual(session,previous)
            with self.assertRaises(Problem), rt.planner_session(project):
                pass
            with rt.planner_session("other") as other:
                self.assertNotEqual(session,other)
        with Runtime(self.database).planner_session(project) as session:
            self.assertEqual(session,previous)

    def test_role_sessions_follow_project_or_task(self):
        from .runtime import Runtime
        from uuid import UUID
        rt = Runtime(self.database)
        project = self.cfg["project_id"]
        first = dict(self.spec["packet"],protocol="final-v1")
        other = dict(first,task="1.2",goal="Search")
        ids = set()
        for agent in self.cfg["path"]:
            with rt.roadmap_session(project,agent,first) as session:
                ids.add(UUID(session))
                with self.assertRaises(Problem), rt.roadmap_session(project,agent,first):
                    pass
                with rt.roadmap_session("other",agent,first) as separate:
                    self.assertNotEqual(session,separate)
            with Runtime(self.database).roadmap_session(project,agent,dict(first,base="b"*40)) as again:
                self.assertEqual(session,again)
            for packet in (other,dict(first,goal="Replacement")):
                with rt.roadmap_session(project,agent,packet) as later:
                    self.assertEqual(session==later,agent in ("planner","architect"))
        self.assertEqual(len(ids),len(self.cfg["path"]))

    def test_role_session_upgrade_prefers_matching_completed_work(self):
        from .runtime import Runtime
        from uuid import uuid4
        rt = Runtime(self.database)
        packet = dict(self.spec["packet"],protocol="final-v1")
        job = self.reviewed()
        project = job["project_id"]
        for task in (packet,dict(packet,task="1.2")):
            previous = str(uuid4())
            rt.store(dict(job,id=uuid4().hex,input=json.dumps(task),
                          steps=[dict(agent=role,status="final",session_id=previous)
                                 for role in ["developer","architect"]]))
            if task==packet:
                original = previous
        with rt.roadmap_session(project,"developer",packet) as session:
            self.assertEqual(session,original)
        with rt.roadmap_session(project,"architect",packet) as session:
            self.assertEqual(session,previous)

    def test_architecture_priority_and_separate_scopes(self):
        for name in roadmap.DOCS:
            path = self.root/name
            path.write_text("## 0. Modules\n- [ ] Map\n- [ ] Board\n- [ ] Canvas\n"+path.read_text())
        for name in ("backend/source_map.py","backend/test_roadmap.py","backend/runtime.py",
                     "backend/board.py","backend/test_board.py","frontend/app.js",roadmap.NAV_TEST):
            path = self.root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text("# fixture\n")
        self.git("add",".")
        self.git("commit","-qm","queue module work")
        first = roadmap.plan(self.root)
        self.assertEqual(first["queue"][:4],["0.1","0.2","0.3","1.1"])
        self.assertEqual(first["packet"]["task"],"0.1")
        self.assertIn("architecture", first["packet"]["procedure"])
        self.assertEqual(set(first["sources"]),{"backend/source_map.py","backend/test_roadmap.py"})
        self.assertEqual(set(roadmap.plan(self.root,"0.2")["sources"]),
                         {"backend/runtime.py","backend/board.py","backend/test_board.py"})
        self.assertEqual(set(roadmap.plan(self.root,"0.3")["sources"]),
                         {"frontend/app.js","frontend/graph.js","frontend/graph.test.mjs",roadmap.NAV_TEST})

    def test_adaptive_team_queue_preserves_review_requirements(self):
        for name in roadmap.DOCS:
            path = self.root/name
            path.write_text("## 0. Modules\n" + "- [x] Earlier\n"*3 +
                            "".join(f"- [ ] Team {i}\n" for i in range(4,10)) + path.read_text())
        for scope in roadmap.TEAM_SCOPES.values():
            for name in scope.split():
                path = self.root/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text("# fixture\n")
        self.git("add",".")
        self.git("commit","-qm","queue team changes")
        self.assertEqual(roadmap.plan(self.root)["queue"][:6], [f"0.{i}" for i in range(4,10)])
        for task, scope in roadmap.TEAM_SCOPES.items():
            spec = roadmap.plan(self.root,task)
            self.assertEqual(set(spec["sources"]),set(scope.split()))
            self.assertIn("adaptive_team",spec["packet"]["procedure"])
            self.assertNotIn("scripts/automatic.py",spec["sources"])
            cfg = roadmap.task_config(self.cfg,spec["packet"])
            self.assertEqual(cfg["loop"]["reviewers"],["reviewer","qc"])
            self.assertEqual(cfg["path"],self.cfg["path"])

    def test_team_priority_keeps_task_ids_and_skips_closed_items(self):
        for name in roadmap.DOCS:
            path = self.root/name
            path.write_text("## 0. Modules\n" + "".join(
                f"- [{'x' if i == 5 else ' '}] Module {i}\n" for i in range(1,10)) + path.read_text())
        for scope in [*roadmap.ARCHITECTURE_SCOPES.values(), *roadmap.TEAM_SCOPES.values()]:
            for name in scope.split():
                path = self.root/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text("# fixture\n")
        self.git("add",".")
        self.git("commit","-qm","mixed priority")
        spec = roadmap.plan(self.root)
        self.assertEqual(spec["queue"][:9],["0.4","0.6","0.7","0.8","0.9","0.1","0.2","0.3","1.1"])
        self.assertEqual(spec["packet"]["goal"],"Module 4")
        from scripts import automatic
        prior = dict(input='{"task":"2.3"}',reviews=[dict(round=1,reason="repeated_objection")],
                     roadmap_budget=dict(offset=0,max_rounds=5),round=2)
        spec["queue"].append("improve.1")
        with patch.object(roadmap,"plan",return_value=spec) as plan, \
                patch.object(automatic,"check_remote",side_effect=RuntimeError("offline")):
            with self.assertRaisesRegex(RuntimeError,"offline"):
                automatic.next_task(None,None,prior,"example")
            plan.assert_called_once_with(automatic.ROOT)
        self.assertEqual(roadmap.plan(self.root,"0.1")["packet"]["goal"],"Module 1")
        self.assertEqual(roadmap.plan(self.root,"1.1")["packet"]["goal"],"Groups")
        with self.assertRaises(ValueError):
            roadmap.plan(self.root,"0.5")

    def test_source_map_and_planner_brief(self):
        from .agent_turn import read_sources
        for name in ("backend/source_map.py","backend/agent_turn.py",roadmap.NAV_TEST,roadmap.BROWSER_CHECKS,"integration/editor.mjs"):
            path = self.root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text("# source only on request\n")
        self.git("add",".")
        self.git("commit","-qm","map")
        spec = roadmap.plan(self.root)
        packet = spec["packet"]
        self.assertIn("frontend/graph.js",packet["files"])
        self.assertNotIn("count = 0",json.dumps(packet))
        self.assertNotIn("source only on request",json.dumps(roadmap.task_config(self.cfg,packet)))
        brief = json.loads(roadmap.planner_brief(packet,{}))
        self.assertEqual(brief["goal"],packet["goal"])
        self.assertNotIn("files",brief)
        self.assertNotIn("integration/editor.mjs",packet["excerpts"])
        self.assertIn("integration/editor.mjs",spec["references"])
        self.assertNotIn(roadmap.BROWSER_CHECKS,packet["excerpts"])
        self.assertIn("source only on request",read_sources(spec,dict(file=roadmap.BROWSER_CHECKS),{},self.root))
        with self.assertRaises(ValueError):
            roadmap.draft(spec,self.edits,"f"*32)
        seen = {}
        read_sources(spec,dict(ranges=[dict(file=e["file"]) for e in self.edits]),seen,self.root)
        roadmap.draft(roadmap.with_reads(spec,dict(source_reads=seen)),self.edits,"f"*32)

    def test_create_scoped_bilingual_examples(self):
        from . import examples
        (self.root/"backend").mkdir()
        for name in ("source_map.py","agent_turn.py","examples.py"):
            (self.root/"backend"/name).touch()
        self.git("add",".")
        self.git("commit","-qm","support examples")
        self.assertNotIn("create_examples",roadmap.plan(self.root)["packet"])
        with patch.dict(examples.SAMPLES,{"1.1":"nested-teams"}):
            spec = roadmap.plan(self.root)
        en,ko = spec["packet"]["create_examples"]
        self.assertNotIn("agent-designer/examples/task-review.json",spec["packet"]["excerpts"])
        additions = [dict(file=n,before="",after=(examples.ROOT/path).read_text())
                     for n,path in ((en,"task-review.json"),(ko,"ko/task-review.json"))]
        spec = roadmap.with_reads(spec,dict(source_reads={e["file"]:[[1,1]] for e in self.edits}))
        for invalid in (additions[:1], additions*2, [dict(additions[0],after="{}\n"),additions[1]],
                        [dict(additions[0],file="arbitrary.json"),additions[1]]):
            with self.assertRaises(ValueError):
                roadmap.draft(spec,self.edits+invalid,"f"*32)
        cycle = roadmap.RoadmapCycle.preview_draft(self.root,spec,self.edits+additions,"f"*32)
        with tempfile.TemporaryDirectory() as tmp:
            _,work = cycle.checkout_candidate(tmp)
            for edit in additions:
                self.assertEqual((work/edit["file"]).read_text(),edit["after"])
            with patch.object(examples,"ROOT",work/"agent-designer/examples"):
                self.assertIn("nested-teams",examples.published())
                (work/ko).unlink()
                self.assertNotIn("nested-teams",examples.published())

    def test_large_packet_keeps_browser_checks_and_rejects_private_content(self):
        (self.root/"integration").mkdir()
        (self.root/roadmap.NAV_TEST).write_text("assert.ok(true);\n")
        browser = self.root/roadmap.BROWSER_CHECKS
        browser.parent.mkdir(parents=True)
        browser.write_text("# check navigation\n"*1800)
        self.git("add",".")
        self.git("commit","-qm","large navigation checks")
        packet = roadmap.plan(self.root)["packet"]
        self.assertGreater(len(json.dumps(packet,ensure_ascii=False)),32000)
        self.assertEqual(packet["browser_checks"],browser.read_text())
        browser.write_text(browser.read_text()+"# password = 'example_only'\n")
        self.git("commit","-qam","private example")
        with self.assertRaises(ValueError):
            roadmap.plan(self.root)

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
    def stopped(self):
        job = self.reviewed()
        job.update(loop=dict(self.cfg["loop"],max_tokens=80000), stop_reason="token_limit",
                   tokens_used=103605,elapsed=189, reviews=[dict(reason="token_limit")],
                   deployment="mock", stream=False)
        job["steps"] = [s for s in job["steps"] if s["agent"] != "maintainer"]
        for step in job["steps"]:
            if step["agent"] in ("reviewer","qc"):
                step["output"] = json.dumps(dict(verdict="needs_author",reason="Missing UI tests"))
        return job

    def test_repair_rechecks_git_and_reviews(self):
        from .runtime import Runtime, write
        job = self.stopped()
        rt = Runtime(self.database)
        rt.store(job)
        write(rt.active,dict(project_id=job["project_id"],version=job["version"],generation="mock"))
        (self.root/"integration").mkdir()
        (self.root/roadmap.NAV_TEST).write_text("assert.ok(true);\n")
        self.git("add", "integration")
        self.git("commit","-qm","add harness")
        calls = []
        def turn(folder, agent, text, *args):
            calls.append(agent)
            self.assertIn("Groups",text)
            self.assertIn("integration/navigation.test.mjs",text)
            reply = dict(verdict="pass")
            if agent == "developer":
                if calls.count(agent) == 1:
                    self.assertIn("Missing UI tests",text)
                reply = dict(edits=self.edits)
            if agent == "reviewer" and calls.count(agent) == 1:
                reply = dict(verdict="revise",repair=dict(target="developer",issue="ui",feedback="Add cases"))
            if agent == "maintainer":
                reply = dict(decision="author_review", critical_errors=0,
                             scores=dict(correctness=99, coverage=98), issues=[], targets=[], feedback="")
            return dict(agent=agent, output=json.dumps(reply), usage=dict(total=10))

        with patch.object(develop,"ROOT",self.root), patch.object(develop,"DATA",self.data), \
                patch.dict("os.environ",{"STUDIO_OPENCLAW_ENABLED":"1"}), \
                patch.object(develop,"preflight"), patch.object(develop,"provision"), \
                patch.object(Runtime,"healthy",return_value=True), patch.object(Runtime,"launch") as start, \
                patch("backend.runtime.alive",return_value=True), patch("backend.runtime.Runtime.worker_exited",return_value=False), patch("backend.runtime.turn",side_effect=turn), \
                redirect_stdout(io.StringIO()):
            spec, child = develop.repair(self.db,self.cfg,job["id"],True)
            self.assertEqual(spec["packet"]["base"], self.git("rev-parse","HEAD"))
            self.assertEqual(child["round"],2)
            self.assertEqual(len(child["steps"]),3)
            self.assertEqual(child["rounds"][0],job["steps"])
            self.assertEqual(child["resumed_from"],job["id"])
            self.assertEqual(develop.repair(self.db,self.cfg,job["id"],True)[1]["id"],child["id"])
            start.assert_called_once()
            rt.work(child["id"])
            result = rt.job(child["id"])
            self.assertEqual(result["stop_reason"],"passed")
            self.assertEqual(result["round"],3)
            self.assertEqual(result["tokens_used"],103685)
            self.assertEqual(calls.count("developer"),2)
            self.assertNotIn("planner",calls)
            cfg = roadmap.task_config(self.cfg,spec["packet"])
            roadmap.materialize(spec,result,cfg)

    def test_repair_refuses_changed_sources_and_approval(self):
        job = self.stopped()
        with self.assertRaises(ValueError):
            develop.repair_checkpoint(self.root,self.cfg,dict(job, approved=True))
        (self.root/"frontend/graph.js").write_text("export const count = 2;\n")
        self.git("commit","-qam","change source")
        with self.assertRaises(ValueError):
            develop.repair_checkpoint(self.root,self.cfg,job)

    def test_real_human_gate_survives_repair_suggestions(self):
        job = self.reviewed()
        for step in job["steps"]:
            if step["agent"] == "reviewer":
                step["output"] = json.dumps(dict(verdict="revise",repair=dict(
                    target="developer",issue="fix",feedback="Rewrite")))
            if step["agent"] == "qc":
                step["output"] = json.dumps(dict(verdict="needs_author"))
        graph = Workflow(roadmap.team(),job["path"],job["mode"],job["steps"])
        self.assertEqual(quality.evaluate(job,graph)["reason"],"author_required")

    def test_repeated_objection_requires_new_browser_evidence(self):
        (self.root/"integration").mkdir()
        (self.root/roadmap.NAV_TEST).write_text("assert.ok(true);\n")
        self.git("add","integration")
        self.git("commit","-qm","DOM fixture")
        self.spec = roadmap.plan(self.root)
        job = self.stopped()
        job.update(round=3,stop_reason="repeated_objection",tokens_used=278218,elapsed=443,
                   loop=roadmap.task_config(self.cfg,self.spec["packet"])["loop"],
                   reviews=[dict(reason="repeated_objection",targets=["qa","developer"],
                                 issues=["review-feedback"])])
        for step in job["steps"]:
            if step["agent"] in ("reviewer","qc"):
                step["output"] = json.dumps(dict(verdict="revise",repair=dict(
                    target="developer",issue="locale" if step["agent"]=="reviewer" else "keyboard",
                    feedback="Browser tests required")))
        with self.assertRaises(ValueError):
            develop.repair_checkpoint(self.root,self.cfg,job)
        (self.root/"tests/e2e").mkdir(parents=True)
        (self.root/roadmap.BROWSER_CHECKS).write_text('page.keyboard.press("Tab")\n')
        self.git("add","tests")
        self.git("commit","-qm","browser tests")
        spec, child = develop.repair_checkpoint(self.root,self.cfg,job)
        self.assertEqual(child["round"],4)
        self.assertEqual(child["tokens_used"],278218)
        self.assertEqual(child["elapsed"],443)
        self.assertEqual(child["feedback"]["targets"],["qa","developer"])
        self.assertEqual(child["feedback"]["issues"],["locale","keyboard"])
        self.assertEqual([s["agent"] for s in child["steps"]],["planner","architect"])
        self.assertIn("page.keyboard.press",child["loop"]["context"])
        self.assertNotIn(roadmap.BROWSER_CHECKS, spec["packet"]["excerpts"])

    def test_recheck_needs_new_specific_evidence(self):
        job = self.stopped()
        job.update(stop_reason="repeated_objection",tokens_used=100,
                   loop=roadmap.task_config(self.cfg,self.spec["packet"])["loop"],
                   reviews=[dict(reason="repeated_objection",targets=["developer"],issues=["locale"],
                                 feedback="Fix the language test")])
        for step in job["steps"]:
            step["status"]="final"
            if step["agent"] in ("reviewer","qc"):
                step["output"] = json.dumps(dict(verdict="revise",repair=dict(
                    target="developer",issue="locale",feedback="Fix the language test")))
        def retry(report,note=None):
            with patch("backend.agent_turn.check_draft",return_value=report),redirect_stdout(io.StringIO()):
                return develop.repair_checkpoint(self.root,self.cfg,job,recheck=True,recheck_note=note)[1]
        for result in (dict(kind="incomplete"),dict(kind="sandbox_unavailable"),dict(kind="test_failure"),
                       dict(passed=True,optional_checks_skipped=True)):
            with self.assertRaises(ValueError):
                retry(result)
        report = dict(passed=False,kind="test_failure",locations=["frontend/graph.test.mjs:1"],tree="original")
        with self.assertRaises(ValueError):
            retry(report,"x"*601)
        child = retry(report,"Check callback arity")
        self.assertIn("Check callback arity",child["feedback"]["feedback"])
        self.assertEqual(child["round"],2)
        self.assertEqual(child["tokens_used"],100)
        self.assertIn("graph.test.mjs:1",child["feedback"]["feedback"])
        self.assertEqual(job["round"],1)
        job["notes"] = child["notes"]
        with self.assertRaises(ValueError):
            retry(dict(report,tree="changed"),"A different hint")
        self.assertEqual(retry(dict(passed=True,optional_checks_skipped=False))["round"],2)

    def test_different_reviewer_ids_do_not_count_as_same_objection(self):
        job = self.reviewed()
        job.update(round=2,reviews=[dict(round=1, gap=2, issues=["first"])])
        for s in job["steps"]:
            if s["agent"] == "maintainer":
                report = json.loads(s["output"])
                report.update(decision="revise",issues=["review-feedback"],targets=["developer"],feedback="Fix")
                s["output"] = json.dumps(report)
            if s["agent"] == "reviewer":
                s["output"] = json.dumps(dict(verdict="revise",repair=dict(issue="second")))
        graph = Workflow(roadmap.team(),job["path"],job["mode"],job["steps"])
        result = quality.evaluate(job,graph)
        self.assertEqual(result["issues"],["second"])
        self.assertEqual(result["reason"],"retry")
        job["reviews"][0]["issues"] = ["second"]
        self.assertEqual(quality.evaluate(job,graph)["reason"],"repeated_objection")

    def test_explicit_round_extension_retains_draft_and_cumulative_limits(self):
        job = self.reviewed()
        job.update(round=4, stop_reason="round_limit", elapsed=1703, tokens_used=653458,
                   resumed_from="previous", reviews=[dict(round=4,reason="round_limit",targets=["developer"],
                   feedback="Refresh labels immediately",issues=["nav-live"])])
        job["loop"] = dict(roadmap.task_config(self.cfg,self.spec["packet"])["loop"],max_seconds=3600)
        reviewer = next(s for s in job["steps"] if s["agent"]=="reviewer")
        reviewer["output"] = json.dumps(dict(verdict="revise"))
        for limit in (None,4,51):
            with self.assertRaises(ValueError):
                develop.repair_checkpoint(self.root,self.cfg,job,rounds=limit)
        _, child = develop.repair_checkpoint(self.root,self.cfg,job,rounds=5)
        self.assertEqual((child["round"],child["loop"]["max_rounds"],job["round"]),(5,5,4))
        self.assertEqual((child["elapsed"],child["loop"]["max_seconds"],child["tokens_used"]),(1703,3600,653458))
        self.assertEqual({s["agent"] for s in child["steps"]},{"planner","architect","qa"})
        self.assertEqual(json.loads(child["feedback"]["previous"]["developer"])["edits"],self.edits)
        self.assertEqual(child["feedback"]["feedback"],"Refresh labels immediately")
        reviewer["output"] = json.dumps(dict(verdict="needs_author"))
        with self.assertRaises(ValueError):
            develop.repair_checkpoint(self.root,self.cfg,job,rounds=5)

    def test_token_stop_preserves_partial_round(self):
        job = self.stopped()
        job["loop"] = roadmap.task_config(self.cfg,self.spec["packet"])["loop"]
        job["roadmap_budget"] = dict(max_tokens=job["loop"]["max_tokens"],offset=5,max_rounds=15)
        job["reviews"][-1]["round"] = 1
        job["tokens_used"] = job["loop"]["max_tokens"]+42
        job["steps"] = [dict(agent="planner",status="final",output='{"steps":["plan"]}')]
        _,child = develop.repair_checkpoint(self.root,self.cfg,job,resume=True,tokens=35_000_000)
        self.assertEqual(child["reviews"],[])
        self.assertEqual(child["roadmap_budget"]["max_tokens"],35_000_000)
        self.assertEqual(child["loop"]["max_tokens"],35_000_000)
        for key in ("elapsed","tokens_used","round","steps"):
            self.assertEqual(child[key],job[key])
        self.assertEqual(job["reviews"][-1]["reason"],"token_limit")
        for limit in (job["tokens_used"],35_000_001):
            with self.assertRaises(ValueError):
                develop.repair_checkpoint(self.root,self.cfg,job,resume=True,tokens=limit)
        with self.assertRaises(ValueError):
            develop.repair_checkpoint(self.root,self.cfg,dict(job,stop_reason="passed"),resume=True,tokens=35_000_000)

    def test_resume_failed_developer_without_new_round(self):
        job = self.stopped()
        job.update(status="failed",round=4,elapsed=822,tokens_used=306295,loop=roadmap.task_config(
            self.cfg,self.spec["packet"])["loop"],feedback={"previous":{"developer":job["steps"][3]["output"]}})
        job["steps"] = [dict(agent=k,output=json.dumps({field:["done"]})) for k,field in
                        (("planner","steps"),("architect","design"),("qa","acceptance_tests"))]
        (self.root/"backend").mkdir()
        (self.root/"backend/agent_turn.py").write_text("# protocol marker\n")
        self.git("add","backend")
        self.git("commit","-qm","enable explicit completion")
        spec, child = develop.repair_checkpoint(self.root,self.cfg,job,resume=True,minutes=40)
        self.assertTrue(child["loop"]["final_answer"])
        self.assertEqual((child["round"],child["loop"]["max_seconds"],child["tokens_used"]),(4,2400,306295))
        self.assertEqual(child["steps"],job["steps"])
        self.assertEqual(child["feedback"],job["feedback"])
        self.assertEqual(spec["packet"]["base"],self.git("rev-parse","HEAD"))
        with self.assertRaises(ValueError):
            develop.repair_checkpoint(self.root,self.cfg,job,resume=True,minutes=5)

    def test_second_resume_requires_unchanged_legacy_steps(self):
        parent = self.stopped()
        parent.update(deployment="g", continued_by="next")
        child = dict(parent, id="next", resumed_from=parent["id"], continued_by=None,
                     input=json.dumps({"protocol":"final-v1"}))
        with patch.object(develop,"call",return_value=parent):
            inherited = develop.legacy_steps(self.db,child)
            self.assertEqual({s["agent"] for s in inherited},{"planner","architect","qa"})
            child["steps"] = [dict(s,output="changed") for s in child["steps"]]
            self.assertEqual(develop.legacy_steps(self.db,child),[])
            child["steps"] = parent["steps"]
            parent["continued_by"] = "other"
            self.assertEqual(develop.legacy_steps(self.db,child),[])

    def test_improvement_changes_next_packet_but_not_product_status(self):
        from .team_learning import FILES
        (self.root/"backend").mkdir()
        for name,content in zip(FILES,('{"2":["stable_layout"],"3":["stable_membership"]}',
                                       '{"2.1":["stable_layout"],"3.1":["stable_membership"]}')):
            (self.root/name).write_text(content+"\n")
        for name,heading in zip(roadmap.DOCS,("Continuous improvement","지속적 개선")):
            with (self.root/name).open("a") as out:
                out.write("## 2. Canvas\n- [ ] Canvas\n### "+heading+"\n- [ ] Improve\n")
        self.git("add",".")
        self.git("commit","-qm","queue")
        old = roadmap.plan(self.root,"2.1")["packet"]
        spec = roadmap.plan(self.root,"improve.1")
        self.assertEqual(set(spec["sources"]),set(FILES))
        edits = [dict(file=name,before='"stable_layout"',after='"stable_layout","cycle_owner","zoom_drag"')
                 for name in FILES]
        with self.assertRaises(ValueError):
            roadmap.draft(spec,[dict(edits[0],file="backend/quality.py"),edits[1]],"a"*32)
        patch,_ = roadmap.draft(spec,edits,"a"*32)
        subprocess.run(["git","apply","-"],input=patch["patch"],text=True,cwd=self.root,check=True)
        self.git("commit","-qam","improve")
        updated = roadmap.plan(self.root,"2.1")
        self.assertNotIn("improve.1",updated["queue"])
        self.assertEqual(roadmap.plan(self.root,"2.1",old["base"])["packet"],old)
        self.assertIn("24 CSS",roadmap.planner_brief(updated["packet"],{}))
        self.assertIn("24 CSS",roadmap.task_config(self.cfg,updated["packet"])["loop"]["context"])
