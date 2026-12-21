import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

from studio import Handler, Service, ROOT, copy_db


class Stream:
    def __init__(self, request):
        self.input = io.BytesIO(request)
        self.output = bytearray()

    def settimeout(self, timeout):
        self.timeout = timeout

    def makefile(self, *args):
        return self.input

    def sendall(self, data):
        self.output.extend(data)


class StudioTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.db = self.root / 'db'
        self.server = SimpleNamespace(service=Service(self.db), server_port=8765)
        self.example = (ROOT / 'agent-designer/examples/task-review.json').read_bytes()

    def http(self, path, method='GET', body=b'', origin='http://localhost:8765', mime='application/json'):
        req = (f'{method} {path} HTTP/1.1\r\nHost: localhost:8765\r\nOrigin: {origin}\r\n'
               f'Content-Type: {mime}\r\nContent-Length: {len(body)}\r\n\r\n').encode() + body
        stream = Stream(req)
        Handler(stream, ('127.0.0.1', 12345), self.server)
        headers, result = stream.output.split(b'\r\n\r\n', 1)
        status = int(headers.split()[1])
        return status, json.loads(result) if b'application/json' in headers else result

    def test_http(self):
        self.assertIn(b'Agent Studio', self.http('/')[1])
        for name in ('style.css', 'app.js', 'graph.js', 'icons.js', 'examples/experiment-analysis.json'):
            self.assertEqual(self.http('/' + name)[0], 200)
        self.assertEqual(self.http('/../studio.py')[0], 404)
        self.assertEqual(self.http('/api/projects', origin='http://untrusted.invalid')[0], 403)
        self.assertEqual(self.http('/api/projects', 'POST', self.example, mime='text/plain')[0], 415)
        self.assertEqual(self.http('/api/projects', 'POST', b'{"a":1,"a":2}')[0], 422)
        status, project = self.http('/api/projects', 'POST', self.example)
        self.assertEqual(status, 201)
        url = '/api/projects/' + project['id']
        self.assertEqual(self.http(url)[1], project)
        self.assertEqual(self.http(url, 'PUT', json.dumps(project).encode())[1]['version'], 2)
        self.assertEqual(self.http(url, 'PUT', json.dumps(project).encode())[0], 409)

    def mcp(self, *flags):
        proc = subprocess.Popen([sys.executable, str(ROOT/'studio.py'), 'mcp', '--db', str(self.db), *flags],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=self.root, text=True)
        def stop():
            proc.stdin.close()
            proc.wait(5)
            proc.stdout.close()
            self.assertEqual(proc.returncode, 0)
        self.addCleanup(stop)

        def request(method, params, notify=False):
            message = {'jsonrpc':'2.0', 'method':method, 'params':params}
            if not notify:
                message['id'] = 1
            print(json.dumps(message), file=proc.stdin, flush=True)
            if not notify:
                return json.loads(proc.stdout.readline())
        init = request('initialize', {'protocolVersion':'2025-06-18', 'capabilities':{},
                                      'clientInfo':{'name':'test','version':'1'}})
        self.assertIn('tools', init['result']['capabilities'])
        request('notifications/initialized', {}, True)
        return request

    def test_mcp_web_round_trip_and_backup(self):
        rpc = self.mcp()
        def tool(name, **args):
            result = rpc('tools/call', {'name':name, 'arguments':args})['result']
            self.assertEqual(json.loads(result['content'][0]['text']), result['structuredContent'])
            return result['structuredContent']
        sample = tool('get_example', name_ignored='x')
        self.assertEqual(sample['http_status'], 422)
        project = tool('create_project', design=json.loads(self.example))
        key = {'project_id':project['id']}
        edit = dict(**key, version=1, agent_id='search-planner', changes={'role':'변경'})
        self.assertEqual(tool('preview_agent_edit', **edit)['after'], edit['changes'])
        self.assertEqual(tool('get_project', **key), project)
        self.assertEqual(tool('edit_agent', **edit)['version'], 2)
        self.assertEqual(tool('edit_agent', **edit)['http_status'], 409)
        url = '/api/projects/' + key['project_id']
        design = self.http(url)[1]['design']
        self.assertEqual(design['agents']['search-planner']['role'], '변경')
        self.assertTrue(tool('analyze_project', **key)['delegations'])
        run = tool('simulate_path', **key, version=2, path=list(design['agents']), input='topic')
        self.assertEqual(run['status'], 'succeeded')
        self.assertEqual(tool('get_run', run_id=run['id'])['design'], design)
        self.assertEqual(len(tool('list_runs', **key)['runs']), 1)
        self.assertEqual(tool('simulate_path', **key, version=2,
                              path=['search-planner','review-writer'],input='topic')['status'], 'blocked')
        snapshot, restored = self.root/'snapshot', self.root/'restored'
        copy_db(self.db, snapshot)
        copy_db(snapshot, restored)
        self.assertEqual(Service(restored).request('GET', url+'/runs'), self.http(url+'/runs'))
        with self.assertRaises(FileExistsError):
            copy_db(snapshot, restored)

    def test_read_only(self):
        rpc = self.mcp('--read-only')
        listed = rpc('tools/list', {})['result']['tools']
        self.assertTrue(listed)
        self.assertTrue(all(t['annotations']['readOnlyHint'] for t in listed))
        self.assertIn('error', rpc('tools/call', {'name':'create_project','arguments':{'design':{}}}))
        self.assertEqual(self.http('/api/projects')[1], {'projects':[]})
