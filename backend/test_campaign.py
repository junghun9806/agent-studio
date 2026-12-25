from unittest import TestCase
from unittest.mock import Mock, patch
import json
from . import roadmap, test_roadmap
from scripts import develop, automatic, campaign


class CampaignTests(TestCase):
    def test_campaign_token_ceiling(self):
        budget = campaign.limits(50, 5, 86400, 35_000_000, number=4, offset=6)
        child = campaign.advance(budget, dict(round=1, elapsed=4500, tokens_used=30_000_001))
        self.assertEqual(child["max_tokens"], 35_000_000)
        self.assertEqual(child["task_number"], 5)
        with self.assertRaises(ValueError):
            campaign.limits(50, 5, 86400, 35_000_001)

    def test_tasks_have_independent_allowances(self):
        b = campaign.limits(5,5,5400,5000000)
        for n, rounds in enumerate([2,5,1,4,2],1):
            self.assertEqual((b["task_number"],campaign.ceiling(b)),(n,5))
            self.assertEqual((b["max_seconds"],b["max_tokens"]),(5400,5000000))
            job = dict(round=rounds,elapsed=n*100,tokens_used=n*50000,roadmap_budget=b)
            self.assertEqual(campaign.progress(job)["task_round"],rounds)
            self.assertEqual(automatic.continuation_budget(job,None),b)
            b = campaign.advance(b,job)
        self.assertIsNone(b)

    def test_shared_budget_and_legacy_mode(self):
        b = campaign.limits(5,5,100,1000)
        for reason in [dict(elapsed=100),dict(tokens_used=1000),dict(missing_usage=True)]:
            self.assertIsNone(campaign.advance(b,dict(round=1,**reason)))
        legacy = dict(max_rounds=5,offset=0)
        self.assertEqual(campaign.ceiling(campaign.advance(legacy,dict(round=2))),3)
        with self.assertRaises(ValueError):
            automatic.continuation_budget(dict(roadmap_budget=b),2)
        for args in ((0,5,10,30),(5,0,10,30),(5,51,10,30),(1,5,0,30),(1,5,10,-1)):
            with self.assertRaises(ValueError):
                campaign.limits(*args)

    def test_migration_counts_repairs_once(self):
        common = dict(project_id="project",version=1,path=["dev"],status="succeeded",loop=dict(max_rounds=3))
        first = dict(common,id="a",round=2,automatic_next="b",roadmap_budget=dict(offset=0))
        second = dict(common,id="b",round=1,automatic_from="a",continued_by="c",roadmap_budget=dict(offset=2))
        third = dict(common,id="c",round=2,resumed_from="b",
                     roadmap_budget=dict(offset=2,max_rounds=5,max_seconds=90,max_tokens=400))
        rt = Mock()
        rt.job.side_effect = {"a":first,"b":second}.__getitem__
        self.assertEqual(campaign.migrate(rt,third,5,5),campaign.limits(5,5,90,400,number=2,offset=2))
        with self.assertRaises(ValueError):
            campaign.migrate(rt,third,1,5)
        with self.assertRaises(ValueError):
            campaign.migrate(rt,dict(third,status="running"),5,5)
        first["automatic_next"] = "other"
        with self.assertRaises(ValueError):
            campaign.migrate(rt,third,5,5)


class CampaignIntegrationTests(TestCase):
    setUp = test_roadmap.RoadmapTests.setUp
    git = test_roadmap.RoadmapTests.git
    reviewed = test_roadmap.RoadmapTests.reviewed

    def test_migrated_task_can_finish_five_rounds_but_not_six(self):
        job = self.reviewed()
        job.update(round=3,stop_reason="round_limit",elapsed=200,tokens_used=1000,
                   reviews=[dict(round=3,reason="round_limit",targets=["developer"],
                                 feedback="Refresh labels",issues=["label"])],
                   roadmap_budget=campaign.limits(5,5,5400,5000000,number=2,offset=2))
        job["loop"] = dict(roadmap.task_config(self.cfg,self.spec["packet"])["loop"],
                           max_rounds=3,max_seconds=5400,max_tokens=5000000)
        next(s for s in job["steps"] if s["agent"]=="reviewer")["output"] = '{"verdict":"revise"}'
        _, child = develop.repair_checkpoint(self.root,self.cfg,job)
        self.assertEqual((child["round"],child["loop"]["max_rounds"]),(4,5))
        self.assertEqual(child["roadmap_budget"],job["roadmap_budget"])
        child.update(status="succeeded",round=5,steps=job["steps"],stop_reason="round_limit",
                     reviews=[dict(job["reviews"][0],round=5)])
        with self.assertRaises(ValueError):
            develop.repair_checkpoint(self.root,self.cfg,child,rounds=6)

    def test_start_campaign_uses_saved_limits(self):
        from .runtime import Runtime,write
        rt = Runtime(self.database)
        write(rt.active,dict(project_id=self.cfg["project_id"],version=self.cfg["version"],generation="mock"))
        budget = develop.campaign.limits(5,5,5400,5000000)
        with patch.object(develop,"ROOT",self.root), patch.object(develop,"DATA",self.data), \
                patch("scripts.automatic.check_remote"), patch.object(develop,"preflight"), \
                patch.object(develop,"provision"),patch.object(Runtime,"healthy",return_value=True), \
                patch.object(Runtime,"launch"),patch.object(Runtime,"worker_exited",return_value=False), \
                patch("scripts.automatic.run") as run:
            develop.start_campaign(self.db,self.cfg,self.spec,budget)
            child=rt.job(run.call_args.args[2])
            self.assertEqual(child["roadmap_budget"],budget)
            self.assertEqual((child["round"],child["loop"]["max_rounds"]),(1,5))
            with self.assertRaises(ValueError):
                develop.start_campaign(self.db,self.cfg,self.spec,budget)
            run.assert_called_once()

    def test_child_gets_full_rounds_after_early_success(self):
        from .runtime import Runtime,write
        rt = Runtime(self.database)
        job = self.reviewed()
        job.update(round=2,approved=True,elapsed=90,tokens_used=9000,
                   roadmap_budget=campaign.limits(5,5,5400,5000000))
        rt.store(job)
        write(rt.active,dict(project_id=self.cfg["project_id"],version=self.cfg["version"],generation="mock"))
        for file in roadmap.DOCS:
            path = self.root/file
            path.write_text(path.read_text().replace("- [ ]","- [x]",1))
        self.git("commit","-qam","complete first task")
        with patch.object(automatic,"ROOT",self.root),patch.object(automatic,"DATA",self.data), \
                patch.object(automatic,"check_remote"),patch.object(automatic,"preflight"), \
                patch.object(automatic,"provision"),patch.object(Runtime,"healthy",return_value=True), \
                patch.object(Runtime,"launch"):
            child = automatic.next_task(self.db,self.cfg,job,"sample")
        self.assertEqual((child["round"],child["loop"]["max_rounds"]),(1,5))
        self.assertEqual((child["tokens_used"],child["elapsed"]),(9000,90))
        self.assertEqual(child["roadmap_budget"],campaign.limits(5,5,5400,5000000,number=2,offset=2))

    def test_migrated_failed_worker_resumes_in_same_round_with_full_allowance(self):
        job = self.reviewed()
        job.update(status="failed",round=1,elapsed=100,tokens_used=7000,steps=[],
                   roadmap_budget=campaign.limits(5,5,5400,5000000,number=3,offset=3))
        job["loop"] = dict(roadmap.task_config(self.cfg,self.spec["packet"])["loop"],
                           max_rounds=2,max_seconds=5400,max_tokens=5000000)
        _, checkpoint = develop.repair_checkpoint(self.root,self.cfg,job,resume=True)
        self.assertEqual((checkpoint["round"],checkpoint["loop"]["max_rounds"]),(1,5))
        self.assertEqual((checkpoint["tokens_used"],checkpoint["elapsed"]),(7000,100))

    def test_team_can_inspect_but_not_edit_publication(self):
        from .agent_turn import read_sources
        for name in roadmap.DOCS:
            path = self.root/name
            path.write_text("## 0. Team\n"+"- [x] Done\n"*5+"- [ ] Run selected roles\n"+path.read_text())
        for name in (*roadmap.TEAM_SCOPES["0.6"].split(),*roadmap.TEAM_REFERENCES,"backend/source_map.py"):
            path = self.root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text("# publication contract\n")
        self.git("add",".")
        self.git("commit","-qm","policy references")
        spec = roadmap.plan(self.root,"0.6")
        self.assertEqual(set(spec["references"]),set(roadmap.TEAM_REFERENCES))
        self.assertFalse(set(spec["sources"]) & set(spec["references"]))
        seen = {}
        name = "scripts/automatic.py"
        self.assertIn("publication contract",read_sources(spec,dict(file=name),seen,self.root))
        with self.assertRaises(ValueError):
            roadmap.edit_span(spec,dict(file=name,before="contract",after="other"),0)
