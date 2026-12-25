from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agent_tools import invoke
from backend.service import Service


class BoardTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.service=Service(Path(tmp.name)/'test.db')
        design=invoke(self.service,'get_example',{'name':'task-review'})['design']
        self.design=design
        self.a,self.b=list(design['agents'])[:2]
        self.project=invoke(self.service,'create_project',dict(design=design))['id']

    def post(self,kind,task=0,actor=None,target='',body='ok',readonly=False):
        return invoke(self.service,'board_post',dict(project_id=self.project,version=1,kind=kind,
                      task=task,actor=actor or self.a,target=target,body=body),read_only=readonly)

    def read(self,cursor=0):
        return invoke(self.service,'board_read',dict(project_id=self.project,version=1,cursor=cursor),read_only=True)

    def test_recent_scoped_and_redacted(self):
        from backend.board import recent
        for i in range(9):
            self.post("note",body=str(i)+" user"+"@example.org")
        job=dict(project_id=self.project,version=1)
        rows=recent(self.service,job,None)
        self.assertEqual([r["body"] for r in rows],[str(i)+" [redacted]" for i in range(1,9)])
        self.assertEqual(recent(self.service,dict(job,version=2),None),[])

    def test_claim_and_finish(self):
        task=self.post('task')['seq']
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(lambda a:self.post('claim',task,a),[self.a,self.b]))
        self.assertEqual(sorted(r.get('http_status',201) for r in results),[201,409])
        winner=self.read()['events'][-1]['owner']
        loser=self.b if winner==self.a else self.a
        self.assertEqual(self.post('landed',task,loser)['http_status'],409)
        self.assertEqual(self.post('landed',task,winner,body=' ')['http_status'],422)
        self.post('release',task,winner)
        self.assertEqual(self.post('assign',task,target=loser)['owner'],loser)
        self.post('landed',task,loser)
        self.assertEqual(self.post('claim',task)['http_status'],409)
        self.assertEqual([e['kind'] for e in self.read(task)['events']],['claim','release','assign','landed'])

    def test_scope(self):
        self.assertEqual(self.post('announce',readonly=True)['http_status'],422)
        self.assertEqual(self.post('task',actor='unknown')['http_status'],422)
        task=self.post('task')['seq']
        old=self.project
        self.project=invoke(self.service,'create_project',dict(design=self.design))['id']
        self.assertEqual(self.post('claim',task)['http_status'],409)
        self.assertEqual(self.read()['events'],[])
        self.project=old
        path='/api/projects/'+old
        self.service.request('PUT',path,json.dumps(dict(version=1,design=self.design)).encode())
        self.assertEqual(self.post('note')['http_status'],409)
        self.assertEqual(len(self.read()['events']),1)
        self.assertEqual(self.service.request('GET',path+'/board/2')[1]['events'],[])

    def test_pages(self):
        self.post('announce')
        for _ in range(100): self.post('note')
        page=self.read()
        self.assertTrue(page['more'])
        self.assertEqual(len(self.read(page['cursor'])['events']),1)

    @patch.dict(os.environ, STUDIO_TEAM_BOARD='1')
    def test_worker_board(self):
        from backend.board import worker_board
        from backend.improvement import design
        self.post('note', body='another project')
        self.project = invoke(self.service, 'create_project', dict(design=design()))['id']
        self.post('note', actor='planner', body='user'+'@example.org')
        job = dict(project_id=self.project, version=1)
        for role in ('planner', 'developer'):
            send, context = worker_board(self.service.db_path, job, role, None, {'packet': {}})
            self.assertEqual(context[0]['body'], '[redacted]')
            self.assertEqual(len(context), 1)
            self.assertEqual(send(dict(action='board_read'))['events'][0]['body'], '[redacted]')
        _, context = worker_board(self.service.db_path, dict(job, version=2), 'planner', None, True)
        self.assertEqual(context, [])

    @patch.dict(os.environ)
    def test_worker_board_skips_database_when_ineligible(self):
        from backend.board import worker_board
        with patch('backend.service.Service') as service:
            for flag, role, spec in ((None, 'planner', True), ('0', 'developer', True),
                                     ('true', 'planner', True), ('1', 'reviewer', True),
                                     ('1', 'unknown', True), ('1', 'developer', None),
                                     ('1', 'planner', {})):
                with self.subTest(flag=flag, role=role, spec=spec):
                    if flag is None:
                        os.environ.pop('STUDIO_TEAM_BOARD', None)
                    else:
                        os.environ['STUDIO_TEAM_BOARD'] = flag
                    self.assertEqual(worker_board(self.service.db_path, {}, role, None, spec),
                                     (None, None))
                    service.assert_not_called()

    def test_bound_worker(self):
        from backend.board import channel
        from backend.improvement import design
        project=invoke(self.service,'create_project',dict(design=design()))
        job=dict(project_id=project['id'],version=1)
        self.assertIsNone(channel(self.service,job,'reviewer',None))
        planner=channel(self.service,job,'planner',None)
        dev=channel(self.service,job,'developer',None)
        with self.assertRaises(ValueError):
            dev(dict(action='board_post',actor='planner',kind='note',body='impersonation'))
        task=planner(dict(action='board_post',kind='task',body='Verify check'))
        dev(dict(action='board_post',kind='claim',task=task['seq']))
        self.assertEqual(planner(dict(action='board_read'))['events'][-1]['owner'],'developer')
