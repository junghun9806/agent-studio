"""Loop tests exercise the real worker against local model doubles."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from .runtime import Runtime,write,Problem
from .service import Service
from .test_workflow import graph,DIAMOND
from . import quality


def answer(score=100, issue=None, **extra):
    result=dict(decision="revise" if issue else "author_review",critical_errors=0,
                scores={"quality":score},issues=[issue] if issue else [],
                targets=["b"] if issue else [],feedback="fix A" if issue else "")
    result.update(extra)
    return result


class LoopTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db=Path(tmp.name)/"db"
        Service(db)
        self.rt=Runtime(db)
        self.rt.enabled=True
        self.data=dict(project_id="p",version=1,mode="parallel",input="test",path=list("abcd"),loop={})
        write(self.rt.active,dict(project_id="p",version=1,generation="g"))
        self.calls=[]
        self.vote="pass"
        self.usage={"total":10}
        self.design=graph(DIAMOND)
        for name,value in (("launch",None),("healthy",True),("project",self.design)):
            self.enter_patch(patch.object(self.rt,name,return_value=value))
        self.enter_patch(patch("backend.runtime.alive",return_value=True))
        self.enter_patch(patch.object(self.rt,"worker_exited",return_value=False))
        self.enter_patch(patch("backend.runtime.turn",side_effect=self.turn))

    def enter_patch(self,mock):
        mock.start()
        self.addCleanup(mock.stop)

    def turn(self,folder,agent,msg,*rest):
        self.calls.append((agent,msg))
        if agent=="d":
            report=self.answers.pop(0)
            if report is None: raise Problem("interrupted")
        else:
            report=dict(verdict=self.vote,agent=agent)
        return dict(agent=agent,output=json.dumps(report),usage=self.usage)

    def start(self,*answers,route="/run",**overrides):
        self.answers=list(answers)
        data={**self.data,**overrides}
        code,j=self.rt.request("POST",route,json.dumps(data).encode())
        self.assertEqual(code,200,j)
        self.rt.work(j["id"])
        return self.rt.job(j["id"])

    def test_large_initial_input_reaches_first_agent(self):
        text = "가" * 32808
        job = self.start(answer(),input=text)
        self.assertEqual(job["stop_reason"],"passed")
        self.assertIn(text,self.calls[0][1])
        for invalid in ("   ",123):
            code,_=self.rt.request("POST","/run",json.dumps(dict(self.data,input=invalid)).encode())
            self.assertEqual(code,422)

    def test_explicit_final_only_and_shared_session(self):
        sessions = []
        def reply(folder,agent,text,session,*rest):
            sessions.append((agent,session,text))
            if len(sessions)==1:
                body={"status":"working","action":"continue"}
            else:
                body={"status":"final","answer":answer() if agent=="d" else {"result":agent}}
            return dict(agent=agent,output=json.dumps(body),usage={"total":10})
        with patch("backend.runtime.turn",side_effect=reply):
            job=self.start(loop={"final_answer":True})
        self.assertEqual(job["stop_reason"],"passed")
        self.assertEqual(job["tokens_used"],50)
        self.assertEqual(sessions[0][:2],sessions[1][:2])
        self.assertEqual(job["steps"][0]["calls"],2)
        self.assertTrue(all(s["status"]=="final" for s in job["steps"]))
        self.assertEqual(len(job["steps"]),4)

    def test_soft_wait_and_requested_extension_share_deadline(self):
        clock = [0]
        calls = []
        def reply(folder, agent, text, session, cancel, timeout):
            calls.append((session, timeout, json.loads(text)))
            if len(calls) == 1:
                clock[0] = 601
                self.assertFalse(cancel())
                self.assertFalse(cancel())
                body = dict(status="working",action="request_time",additional_seconds=300,reason="Review")
            else:
                if len(calls) == 2:
                    clock[0] += 601
                    self.assertFalse(cancel())
                body = dict(status="final",answer=answer() if agent=="d" else {"result":agent})
            return dict(agent=agent,output=json.dumps(body),usage={"total":10})
        with patch("time.monotonic",side_effect=lambda:clock[0]), patch("backend.runtime.turn",side_effect=reply), \
                patch.dict("os.environ",{"STUDIO_OPENCLAW_TURN_SECONDS":"600"}):
            job = self.start(loop={"final_answer":True,"max_seconds":1800})
        self.assertEqual(job["stop_reason"],"passed",job.get("error"))
        self.assertEqual([c[1] for c in calls],[1800,1199,598,598,598])
        self.assertEqual(calls[0][0],calls[1][0])
        self.assertEqual(calls[1][2]["observation"],dict(granted_seconds=300,
                         remaining_job_seconds=1199,next_alert_seconds=900))
        self.assertEqual(job["steps"][0]["actions"],["request_time"])
        self.assertEqual(job["tokens_used"],50)
        self.assertEqual(sum("600s" in line or "600초" in line for line in job["logs"]),1)

    def test_extension_cannot_override_deadline_or_stop(self):
        for stop in (False,True):
            clock = [0]
            def reply(folder,agent,text,session,cancel,timeout):
                if api.call_count == 1:
                    body = dict(status="working",action="request_time",additional_seconds=9999,reason="Review")
                    return dict(agent=agent,output=json.dumps(body),usage={"total":10})
                self.assertEqual(json.loads(text)["observation"]["next_alert_seconds"],750)
                if stop:
                    with self.rt.lock():
                        (self.rt.root / (self.rt.active_jobs()[0]["id"]+".stop")).touch()
                else:
                    clock[0] = 750
                self.assertTrue(cancel())
                raise Problem("Stopped",409)
            with patch("time.monotonic",side_effect=lambda:clock[0]), patch("backend.runtime.turn",side_effect=reply) as api:
                job = self.start(loop={"final_answer":True,"max_seconds":750})
            self.assertEqual(api.call_count,2)
            self.assertEqual(job["status"] if stop else job["stop_reason"],"stopped" if stop else "time_limit")
            self.assertFalse(job["steps"])

    def test_intermediate_usage_blocks_further_calls(self):
        with patch("backend.runtime.turn",return_value=dict(agent="a",usage={"total":10},
                   output='{"status":"working","action":"continue"}')) as api:
            job=self.start(loop={"final_answer":True,"max_tokens":10})
        api.assert_called_once()
        self.assertEqual(job["stop_reason"],"token_limit")
        self.assertEqual(job["steps"],[])

    def test_progress_summary_and_final_round(self):
        j=self.start(answer(75,"fix"),answer(),loop={"share_progress":True,"max_rounds":2})
        self.assertEqual(j["stop_reason"],"passed")
        shared=json.loads(json.loads(self.calls[4][1])["input"])["shared"]
        self.assertEqual(shared["open_issues"],["fix"])
        self.assertEqual(shared["progress"][0]["scores"],{"quality":75})
        self.assertNotIn("feedback",shared["progress"][0])

    def test_boolean_conditions_and_unknown_checks(self):
        cfg={"reviewers":["c"],"objective":"Verify reports", "context":"Shared data",
             "success_when":{"all":[{"field":"consensus","op":"eq","value":True},
                {"any":[{"field":"score.quality","op":"gte","value":99},
                        {"field":"check.tests","op":"eq","value":True}]}]}}
        j=self.start(answer(95,checks={"tests":False}),loop=cfg)
        self.assertTrue(all('Verify reports' in msg and 'Shared data' in msg for _,msg in self.calls))
        self.assertEqual(j["stop_reason"],"condition_unmet")
        self.assertEqual(self.start(answer(95,checks={"tests":True}),loop=cfg)["stop_reason"],"passed")
        self.assertEqual(self.start(answer(99,checks={"tests":False}),loop=cfg)["stop_reason"],"passed")
        self.assertEqual(self.start(answer(99),loop=cfg)["stop_reason"],"invalid_report")
        self.vote="revise"
        self.assertNotEqual(self.start(answer(99,checks={"tests":True}),loop=cfg)["stop_reason"],"passed")

    def test_pause_and_stall_policy(self):
        j=self.start(answer(10,"fix"),loop={"pause_when":{"field":"issues","op":"gt","value":0}})
        self.assertEqual(j["stop_reason"],"pause_condition")
        j=self.start(answer(60,"x"),answer(60,"x"),answer(60,"x"),loop={"repeat_limit":3})
        self.assertEqual(j["stop_reason"],"repeated_objection")
        j=self.start(answer(60,"x"),answer(60,"x"),loop={"repeat_limit":0,"stall_rounds":1})
        self.assertEqual(j["stop_reason"],"no_progress")

    def test_human_revision_and_approval(self):
        j=self.start(answer(60,"missing"),loop={"max_rounds":1})
        link='/jobs/'+j['id']
        self.assertEqual(self.rt.request('POST',link+'/approve',b'{}')[0],409)
        self.assertEqual(self.rt.request('POST',link+'/continue',b'{}')[0],422)
        body=json.dumps(dict(note='Use the corrected table',targets=['b'],limits=dict(max_rounds=2))).encode()
        status,child=self.rt.request('POST',link+'/continue',body)
        self.assertEqual(status,200,child)
        self.assertEqual(self.rt.request('POST',link+'/continue',body)[0],409)
        self.assertEqual(self.rt.job(j['id'])['round'],1)
        self.answers=[answer()]
        self.rt.work(child['id'])
        j=self.rt.job(child['id'])
        self.assertEqual(j['tokens_used'],60)
        self.assertEqual(len(j['rounds']),1)
        self.assertEqual([a for a,_ in self.calls[4:]],['b','d'])
        self.assertTrue(all('corrected table' in m for _,m in self.calls[4:]))
        link='/jobs/'+j['id']
        status,done=self.rt.request('POST',link+'/approve',b'{}')
        self.assertEqual(status,200,done)
        self.assertEqual(done['outcome'],'approved')
        self.assertEqual(self.rt.request('POST',link+'/approve',b'{}')[0],409)
        self.assertEqual(self.rt.request('POST',link+'/continue',body)[0],409)
        self.assertEqual(len(self.calls),6)

    def test_budget_extension_keeps_completed_work(self):
        j=self.start(loop={"max_tokens":10})
        link='/jobs/'+j['id']+'/continue'
        self.assertEqual(self.rt.request('POST',link,b'{}')[0],422)
        status,child=self.rt.request('POST',link,b'{"limits":{"max_tokens":100}}')
        self.assertEqual(status,200,child)
        self.answers=[answer()]
        self.rt.work(child['id'])
        j=self.rt.job(child['id'])
        self.assertEqual((j['tokens_used'],j['round'],j['stop_reason']),(40,1,'passed'))
        self.assertEqual(len(self.calls),4)

    def test_policy_preview_offline(self):
        self.rt.enabled=False
        data=dict(self.data,report=answer(),votes={},round=1)
        code,result=self.rt.request('POST','/preview',json.dumps(data).encode())
        self.assertEqual(code,200,result)
        self.assertEqual(result['result']['reason'],'passed')
        for condition in ({"any":[]},{"field":"score.other","op":"eq","value":1},
                          {"all":[{"field":"issues","op":"eq","value":True}]},
                          {"field":"check.test","op":"lte","value":True},{"exec":"test"}):
            data['loop']=dict(success_when=condition)
            self.assertEqual(self.rt.request("POST","/preview",json.dumps(data).encode())[0],422)
        self.assertEqual(self.calls,[])

    def test_selective_and_feedback(self):
        j=self.start(answer(70,"b1"),answer())
        self.assertEqual(j["stop_reason"],"passed")
        self.assertEqual(j["tokens_used"],60)
        self.assertEqual([a for a,m in self.calls[4:]],["b","d"])
        self.assertEqual(json.loads(self.calls[4][1])['feedback'],'fix A')
        self.assertEqual(len(j["rounds"][0]),4)

    def test_author_and_invalid(self):
        for raw,reason in ((answer(decision="needs_author"),"author_required"),
                           (answer(89),"missing_repair_plan"),(answer(critical_errors=1),"missing_repair_plan"),
                           (answer(targets=["unknown"]),"invalid_report"),("bad","invalid_report")):
            j=self.start(raw)
            self.assertEqual(j["outcome"],"needs_author")
            self.assertEqual(j["stop_reason"],reason)
        self.vote="revise"
        j=self.start(answer(),loop={"targets":["b"],"reviewers":["c"]})
        self.assertEqual(j["outcome"],"needs_author")

    def test_stopping(self):
        j=self.start(answer(70,"x"),answer(85,"X"))
        self.assertEqual(j["stop_reason"],"repeated_objection")
        j=self.start(*(answer(60,x) for x in "abc"))
        self.assertEqual(j["stop_reason"],"no_progress")
        j=self.start(*(answer(60+i,str(i)) for i in range(5)))
        self.assertEqual(j["stop_reason"],"round_limit")
        self.assertEqual(j["round"],5)

    def test_limits(self):
        j=self.start(loop=dict(max_tokens=10))
        self.assertEqual(j["stop_reason"],"token_limit")
        self.assertEqual(len(j["steps"]),1)
        self.usage={}
        self.assertEqual(self.start()["stop_reason"],"usage_unavailable")
        with patch.object(quality,"budget",return_value="time_limit"):
            self.assertEqual(self.start()["stop_reason"],"time_limit")

    def test_resume_round(self):
        j=self.start(answer(80,"x"),None)
        self.assertEqual(j["status"],"failed")
        self.assertEqual(j["round"],2)
        j=self.start(answer(),route="/jobs/"+j["id"]+"/resume")
        self.assertEqual(j["stop_reason"],"passed")
        self.assertEqual(j["tokens_used"],60)
        self.assertEqual(len(j["reviews"]),2)
        self.assertEqual(len(j["rounds"]),1)

    def test_failed_seed(self):
        del self.data["loop"]
        seed=self.start(None)
        self.assertEqual(seed["status"],"failed")
        self.calls.clear()
        j=self.start(answer(),loop={},seed_job=seed["id"])
        self.assertEqual([a for a,m in self.calls],["d"])
        self.assertEqual(j["stop_reason"],"passed")

    def test_dead_worker(self):
        _,j=self.rt.request("POST","/run",json.dumps(self.data).encode())
        with patch.object(self.rt,"worker_exited",return_value=True):
            self.assertEqual(self.rt.job(j["id"])["status"],"failed")

    def test_seed_and_validation(self):
        del self.data["loop"]
        seed=self.start(answer())
        self.calls.clear()
        j=self.start(answer(),loop={"reviewers":["c"],"targets":["b"]},seed_job=seed["id"])
        self.assertEqual([a for a,m in self.calls],["c","d"])
        self.assertEqual(j["stop_reason"],"passed")
        for overrides in (dict(loop={"max_rounds":51}),dict(mode="delegate",loop={}),
                          dict(loop={"thresholds":{"q":True}}),dict(loop={},path=list("abc")),
                          dict(loop={},seed_job=seed["id"],input="different")):
            code,_=self.rt.request("POST","/run",json.dumps({**self.data,**overrides}).encode())
            self.assertEqual(code,422)


class WorkerLeaseTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Path(tmp.name)/"db"
        Service(db)
        self.rt = Runtime(db)
        self.key = "a"*32
        self.rt.store(dict(id=self.key,status="running"))

    def test_inherited_lock_survives_hidden_pid_and_releases_on_kill(self):
        import subprocess
        import sys
        children = []

        def launch(*args, **kwargs):
            child = subprocess.Popen([sys.executable,"-c","import time; time.sleep(60)"],**kwargs)
            children.append(child)
            self.addCleanup(child.wait)
            self.addCleanup(child.kill)
            return child

        with patch("backend.runtime.spawn",side_effect=launch), patch("backend.runtime.alive",return_value=False):
            self.rt.launch(self.key)
            self.assertEqual(self.rt.job(self.key)["status"],"running")
            children[0].kill()
            children[0].wait(timeout=5)
            self.assertEqual(self.rt.job(self.key)["status"],"failed")

    def test_invisible_legacy_pid_is_inconclusive(self):
        write(self.rt.root/(self.key+".worker"),dict(pid=987654,marker="old"))
        self.assertEqual(self.rt.job(self.key)["status"],"running")

    def test_final_save_wins_race(self):
        def finished(key):
            self.rt.store(dict(id=key,status="succeeded"))
            return True
        with patch.object(self.rt,"worker_exited",side_effect=finished):
            self.assertEqual(self.rt.job(self.key)["status"],"succeeded")
