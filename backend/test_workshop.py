import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from agent_tools import invoke
from . import workshop
from .agent_turn import conversation
from .runtime import Runtime, write
from .service import Service


class WorkshopTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.service = Service(Path(tmp.name)/"test.sqlite3")
        rt = Runtime(self.service.db_path)
        write(rt.active,dict(agents=list(workshop.ROLES),generation="sample"))
        self.folder = rt.folder()
        self.folder.mkdir()
        self.c = workshop.Catalog(self.folder,"developer")
        self.p = dict(name="test-svg-events",trigger="When SVG click fails in jsdom",
                      tags=["SVG","클릭 오류"],steps=["Check the failing DOM type.","Verify the event."])

    def activate(self):
        self.assertEqual(self.c.propose(self.p),"draft")
        draft = next((self.c.root/".drafts").iterdir())
        dest = self.c.root/self.p["name"]
        draft.rename(dest)
        return dest/"SKILL.md"

    def test_discovery_and_approval(self):
        self.assertEqual(self.c.propose(self.p),"draft")
        self.assertEqual(self.c.search("클릭 오류")[0]["status"],"draft")
        self.assertFalse(self.c.search("svg",active_only=True))
        with self.assertRaises(ValueError):
            self.c.read(self.p["name"])
        self.assertFalse(workshop.Catalog(self.folder,"planner").search("svg"))
        page=invoke(self.service,"openclaw_workshop_search",dict(role="developer",query="svg",offset=0),True)
        self.assertEqual(page["skills"][0]["name"],self.p["name"])
        self.assertNotIn("steps",page["skills"][0])
        self.assertEqual(self.c.propose(self.p),"duplicate")
        self.assertEqual(self.c.propose(dict(self.p,name="other")),"similar:test-svg-events")
        self.assertEqual(self.c.propose(dict(self.p,steps=["Replace."])),"pending")

    def test_use_and_invalidation(self):
        path = self.activate()
        self.assertEqual(self.c.read(self.p["name"]),self.p)
        self.assertEqual(self.c.propose(dict(self.p,steps=["New evidence."])),"update_draft")
        with patch("backend.workshop.time.time",return_value=path.stat().st_mtime+32*86400):
            result=self.c.search("svg",active_only=True)[0]
            self.assertTrue(result["review_idle"])
            self.assertEqual(result["reads"],1)
        path.write_text("unexpected content")
        self.assertFalse(self.c.search("svg",active_only=True))
        with self.assertRaises(ValueError):
            self.c.read(self.p["name"])

    def test_rejected_inputs_and_symlinks(self):
        for p in (dict(self.p,name="../secret"),dict(self.p,trigger="a\nb"),dict(self.p,steps=["x"+"@example.org"]),
                  dict(self.p,files={}),dict(self.p,tags=[])):
            self.assertEqual(self.c.propose(p),"invalid")
        with self.assertRaises(ValueError):
            workshop.Catalog(self.folder,"reviewer")
        self.c.root.mkdir(parents=True)
        (self.c.root/".drafts").symlink_to(self.folder)
        with self.assertRaises(ValueError):
            self.c.propose(self.p)

    def test_requires_matching_approved_sync(self):
        step=dict(agent="developer",status="final",skill_proposal=self.p)
        job=dict(steps=[step],deployment=self.folder.name,automatic_commit="a",stop_reason="passed",approved=True)
        state=dict(stage="synced",commit="a")
        for bad in (dict(job,approved=False),dict(job,deployment="other"),dict(job,automatic_commit="b")):
            self.assertEqual(workshop.collect(self.folder,bad,state),{})
        self.assertEqual(workshop.collect(self.folder,job,dict(state,stage="merged")),{})
        self.assertEqual(workshop.collect(self.folder,job,state),{"developer":"draft"})
        self.assertEqual(workshop.collect(self.folder,job,state),{"developer":"duplicate"})

    def test_suggestion_ranking_bound_and_wrong_revision(self):
        for word in ("tree","drag","input","canvas","keyboard"):
            p = dict(name=word+"-event",trigger=word+" action",tags=[word],steps=["Check "+word])
            self.assertEqual(self.c.propose(p),"draft")
            draft = next((self.c.root/".drafts").iterdir())
            draft.rename(self.c.root/p["name"])
        ranked = workshop.suggestions(self.c,"drag event")
        self.assertEqual(len(ranked),3)
        self.assertEqual(ranked[0]["name"],"drag-event")
        self.assertEqual(len(self.c.search(offset=3)),2)
        with self.assertRaises(ValueError):
            self.c.apply(ranked[0]["revision"])
        self.assertFalse(workshop.suggestions(self.c,"unrelated"))

    def test_unreviewed_files_block_activation(self):
        self.c.propose(self.p)
        item = self.c.search()[0]
        draft = next((self.c.root/".drafts").iterdir())
        (draft/"extra.txt").write_text("Unreviewed content")
        with patch("backend.workshop.execute") as rpc:
            with self.assertRaises(ValueError):
                self.c.apply(item["revision"])
            rpc.assert_not_called()

    def test_refuse_changed_draft_before_applying(self):
        self.c.propose(self.p)
        item = self.c.search()[0]
        p,row = self.c.revision(item["revision"])
        rpc_list = dict(root=str(self.c.root),agentId="developer",
                        drafts=[dict(id=row["draft"],skillName=p["name"])])
        with patch("backend.workshop.execute",side_effect=[rpc_list,dict(content="changed")]) as call:
            with self.assertRaises(ValueError):
                self.c.apply(item["revision"])
            self.assertEqual(call.call_count,2)

    def test_agent_requests_details_and_proposes(self):
        self.c = workshop.Catalog(self.folder,"planner")
        self.activate()
        messages = iter([dict(status="working",action="skill_search",query="클릭"),
                         dict(status="working",action="skill_read",name=self.p["name"]),
                         dict(status="final",answer=dict(steps=["planned"],skill_proposal=self.p))])
        calls=[]
        def request(msg):
            calls.append(json.loads(msg))
            return dict(agent="planner",output=json.dumps(next(messages)))
        spec = dict(packet=dict(task="2.1",goal="SVG",excerpts={}),sources={})
        step = conversation("planner","task",dict(id="a"*32,round=1),request,lambda *_:None,
                            lambda:False,self.folder,spec=spec,library=self.c)
        self.assertNotIn("steps",calls[0]["skill_matches"][0])
        self.assertEqual(calls[2]["observation"],self.p)
        self.assertEqual(step["skill_proposal"],self.p)
        self.assertNotIn("skill_proposal",json.loads(step["output"]))
