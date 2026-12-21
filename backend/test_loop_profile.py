import tempfile
import unittest
from pathlib import Path
from agent_tools import invoke,respond
from .service import Service
from .test_quality import answer


class ProjectLoopTests(unittest.TestCase):
    def test_profile_and_readonly_mcp(self):
        with tempfile.TemporaryDirectory() as folder:
            db=Service(Path(folder)/"sandbox.db")
            design=invoke(db,"get_example",{"name":"parallel-review"})
            project=invoke(db,"create_project",design)
            pid={"project_id":project["id"]}
            self.assertIsNone(invoke(db,"get_loop_profile",pid)["config"])
            data=dict(pid,version=1,revision=0,path=list(design["design"]["agents"]),
                      loop={"objective":"Check source coverage","reviewers":["methods","evidence"]})
            self.assertEqual(invoke(db,"save_loop_profile",data,read_only=True)["http_status"],422)
            saved=invoke(db,"save_loop_profile",data)
            self.assertEqual(saved["revision"],1)
            self.assertEqual(saved,invoke(db,"get_loop_profile",pid))
            self.assertEqual(invoke(db,"save_loop_profile",data)["http_status"],409)
            args=dict(pid,version=1,**saved["config"],votes={"methods":"pass","evidence":"pass"},
                      report=answer(),round=1)
            result=respond(db,dict(jsonrpc="2.0",id=1,method="tools/call",
                           params=dict(name="openclaw_preview",arguments=args)),True)
            self.assertEqual(result["result"]["structuredContent"]["result"]["reason"],"passed")
            self.assertEqual(invoke(db,"openclaw_jobs",{})["jobs"],[])
