"""Exercise real HTTP parsing in memory, and the MCP subprocess over pipes."""
from contextlib import contextmanager
from http.client import HTTPResponse
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from backend.service import Service
from studio import Handler

ROOT = Path(__file__).resolve().parents[1]


class Wire:
    def __init__(self, body):
        self.data = body
        self.output = bytearray()

    def makefile(self, *args):
        return io.BytesIO(self.data)

    def settimeout(self, timeout):
        pass

    def sendall(self, data):
        self.output.extend(data)


class StudioIntegration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / 'studio.db'
        self.server = SimpleNamespace(server_port=8765, service=Service(self.db))

    def http(self, method, path, data=None, status=200, host='localhost:8765',
             origin='http://localhost:8765', content_type='application/json', bearer=''):
        body = json.dumps(data).encode() if data is not None else b''
        stream = Wire((f'{method} {path} HTTP/1.1\r\nHost: {host}\r\nOrigin: {origin}\r\n'
                       f'Authorization: Bearer {bearer}\r\nContent-Length: {len(body)}\r\nContent-Type: {content_type}\r\n\r\n').encode() + body)
        with patch.object(Handler, 'log_message'):
            Handler(stream, ('127.0.0.1', 1234), self.server)
        response = HTTPResponse(Wire(stream.output))
        response.begin()
        content = response.read()
        self.assertEqual(response.status, status, content[:200])
        if response.headers.get_content_type() == 'application/json':
            return json.loads(content)
        return content.decode()

    def test_execution_assets(self):
        for file in (ROOT / 'frontend/execution').iterdir():
            if file.suffix in ('.js', '.css'):
                self.assertEqual(self.http('GET', '/execution/' + file.name), file.read_text())
        for path in ('/execution/flow.test.mjs', '/execution/../app.js', '/execution/sub/index.js'):
            self.http('GET', path, status=404)

    def test_workflow_lab_assets(self):
        for file in (ROOT / 'frontend/lab').iterdir():
            if file.suffix in ('.js', '.css'):
                self.assertEqual(self.http('GET', '/lab/' + file.name), file.read_text())
        for path in ('/lab/index.test.mjs', '/lab/../app.js', '/lab/sub/index.js', '/backend/teams/run.py'):
            self.http('GET', path, status=404)

    @contextmanager
    def mcp(self, *flags):
        with subprocess.Popen([sys.executable, '-B', str(ROOT / 'studio.py'), 'mcp', '--db',
                               str(self.db), *flags], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              encoding='utf-8') as process:
            def send(method, params, notify=False):
                msg = {'jsonrpc': '2.0', 'method': method, 'params': params}
                if not notify:
                    msg['id'] = 17
                process.stdin.write(json.dumps(msg) + '\n')
                process.stdin.flush()
                if not notify:
                    response = json.loads(process.stdout.readline())
                    self.assertEqual(response['id'], 17)
                    return response

            def call(tool_name, error=False, **kwargs):
                result = send('tools/call', {'name': tool_name, 'arguments': kwargs})['result']
                self.assertEqual(result['isError'], error, result)
                self.assertEqual(result['structuredContent'], json.loads(result['content'][0]['text']))
                return result['structuredContent']

            try:
                init = send('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {},
                                           'clientInfo': {'name': 'test', 'version': '1'}})
                self.assertIn('tools', init['result']['capabilities'])
                send('notifications/initialized', {}, True)
                yield send, call
            finally:
                process.stdin.close()
                process.wait(timeout=5)

    def test_review_profile_interop(self):
        with self.mcp() as (_,call):
            design=call('get_example',name='parallel-review')['design']
            pid=call('create_project',design=design)['id']
            url='/api/projects/'+pid+'/loop'
            path=list(design['agents'])
            policy=dict(objective='Check requirements',reviewers=['evidence'],max_rounds=8)
            saved=call('save_loop_profile',project_id=pid,version=1,revision=0,path=path,loop=policy)
            self.assertEqual(saved,self.http('GET',url))
            self.http('PUT',url,dict(version=1,revision=0,path=path,loop=policy),status=409)
            report=dict(decision='author_review',critical_errors=0,issues=[],targets=[],
                        scores=dict(quality=99),feedback='')
            data=dict(project_id=pid,version=1,path=path,loop=policy,report=report,
                      votes={'evidence':'pass'},round=1)
            preview=self.http('POST','/api/openclaw/preview',data)
            self.assertEqual(preview,call('openclaw_preview',**data))
            self.assertEqual(preview['result']['reason'],'passed')

    def test_interop(self):
        with self.mcp() as (send, call):
            listed = {item['name'] for item in send('tools/list', {})['result']['tools']}
            self.assertEqual({name for name in listed if not name.startswith('openclaw_')}, {
                'board_read', 'board_post', 'list_projects', 'get_example', 'get_loop_profile',
                'save_loop_profile', 'get_project', 'create_project', 'analyze_design',
                'analyze_project', 'compare_designs', 'save_project', 'preview_agent_edit',
                'edit_agent', 'simulate_path', 'list_runs', 'get_run', 'get_execution', 'get_claims', 'add_claim', 'get_membership',
                'simulate_membership', 'preview_organization', 'preview_handoffs',
                'preview_skills', 'compare_chart',
            })
            self.assertTrue({'save_loop_profile','get_loop_profile','openclaw_preview',
                             'openclaw_approve','openclaw_continue'} <= listed)
            self.assertTrue({'openclaw_status', 'openclaw_run', 'openclaw_gateway'} <= listed)
            sample = call('get_example', name='task-review')['design']
            self.assertEqual(sample, self.http('GET', '/examples/task-review.json'))
            created = call('create_project', design=sample)
            url = '/api/projects/' + created['id']
            self.assertEqual(self.http('GET', url), created)
            scope = dict(project_id=created['id'],version=1)
            call('board_post',**scope,actor='search-planner',task=0,target='',kind='task',body='Check evidence')
            self.assertEqual(call('board_read',**scope,cursor=0),self.http('GET',url+'/board/1/0'))
            args = dict(project_id=created['id'], version=1, agent_id='search-planner', changes={'role':'검색'})
            self.assertEqual(call('preview_agent_edit', **args)['after'], args['changes'])
            self.assertEqual(self.http('GET', url), created)
            self.assertEqual(call('edit_agent', **args)['version'], 2)
            self.http('PUT', url, created, 409)
            self.assertEqual(call('edit_agent', error=True, **args)['http_status'], 409)
            updated = self.http('GET', url)
            self.assertEqual(updated['design']['agents']['search-planner']['role'], '검색')
            run = call('simulate_path', project_id=created['id'], version=2,
                       path=list(sample['agents']), input='test', trace_claims=True)
            self.assertEqual(run['status'], 'succeeded')
            target = dict(kind='simulation', id=run['id'])
            call('add_claim', **target, claim=dict(id='fact',kind='source',text='Example',locator='Demo',refs=[]))
            self.assertEqual(call('get_claims', **target)['claims'][0]['id'], 'fact')
            execution = call('get_execution', kind='simulation', id=run['id'])
            self.assertEqual(execution, self.http('GET', '/api/execution/simulation/' + run['id']))
            self.assertTrue(execution['events'])
            self.assertNotIn('input', execution)
            self.assertEqual(call('get_run', run_id=run['id']), self.http('GET', '/api/runs/' + run['id']))
            self.assertEqual(call('list_runs', project_id=created['id'])['runs'][0]['id'], run['id'])
            self.assertEqual(call('analyze_project', project_id=created['id']),
                             self.http('POST', '/api/designs/analyze', updated['design']))
        with self.mcp('--read-only') as (send, call):
            self.assertTrue(all(t['annotations']['readOnlyHint'] for t in send('tools/list', {})['result']['tools']))
            self.assertIn('error', send('tools/call', {'name':'edit_agent','arguments':args}))
            self.assertEqual(call('list_projects')['projects'][0]['version'], 2)

    def test_cli_to_mcp(self):
        def cli(name, args):
            cmd = [sys.executable, '-B', str(ROOT/'studio.py'), 'tool', name, '-', '--db', str(self.db)]
            return json.loads(subprocess.check_output(cmd, input=json.dumps(args).encode()))

        source = cli('get_example', {'name':'experiment-analysis'})
        created = cli('create_project', source)
        with self.mcp() as (send, call):
            design = created['design']
            design['agents']['analyst']['model'] = 'demo/test'
            delta = call('compare_designs', before=source['design'], after=design)
            self.assertEqual(delta['structure']['agents']['modified'][0]['field'], 'model')
            result = call('save_project', project_id=created['id'], version=1, design=design)
            self.assertEqual(result['version'], 2)
            access = call('analyze_design', design=design)['resource_access']
            self.assertEqual(access['reviewer']['analysis-notes']['mode'], 'read')
            self.assertEqual(access['external-analyst']['analysis-notes']['mode'], 'none')
        self.assertEqual(cli('get_project', {'project_id':created['id']}), result)

    def test_http_guards(self):
        for path in ('/../studio.py','/data/studio.sqlite3','/agent_tools.py','/examples/../studio.py'):
            self.http('GET',path,status=404)
        self.http('GET','/api/projects',host='external.invalid',status=403)
        self.http('POST','/api/projects',{},origin='https://external.invalid',status=403)
        self.http('POST','/api/projects',{},content_type='text/plain',status=415)
        self.assertEqual(self.http('GET','/api/health'), {'status':'ok'})

    def test_live_server_requires_launch_token(self):
        self.server.access = "temporary"
        self.http("GET", "/api/projects", status=401)
        self.http("GET", "/api/execution/job/" + "a"*32, status=401)
        self.http("POST", "/api/openclaw/run", {}, status=401, bearer="wrong")
        self.assertEqual(self.http("GET", "/api/projects", bearer="temporary"), {"projects":[]})
        self.assertNotIn("temporary", self.http("GET", "/"))

    def test_web_assets(self):
        self.assertIn('/app.js', self.http('GET','/'))
        for path in ('/app.js','/style.css','/graph.js','/icons.js','/openclaw.js'):
            self.assertTrue(self.http('GET',path))
