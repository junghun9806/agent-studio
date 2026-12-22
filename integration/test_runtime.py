"""Exercise the OpenClaw REST contract with a subprocess CLI fixture."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import UUID

from backend.service import Service


ROOT = Path(__file__).resolve().parents[1]
PATH = ["search-planner", "evidence-reviewer", "review-writer"]
MODEL = "openai/studio-test"
TOPIC = "공개 업무 예제"
SECRET = "studio-fixture-api-secret-9065355278"


class OpenClawRuntimeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.db = self.root / "studio.sqlite3"
        binary = self.root / "openclaw"
        shutil.copyfile(Path(__file__).with_name("fake_openclaw.py"), binary)
        binary.chmod(0o700)
        self.import_path = self.root / "import.json"
        environment = patch.dict(os.environ, {
            "STUDIO_OPENCLAW_BIN": str(binary),
            "STUDIO_OPENCLAW_ENABLED": "1",
            "STUDIO_OPENCLAW_IMPORT": str(self.import_path),
            "STUDIO_OPENCLAW_PORT": "18797",
            "STUDIO_OPENCLAW_POLICY": "",
            "OPENAI_API_KEY": SECRET,
            "STUDIO_OPENCLAW_AUTH": "api-key",
            "HOME": str(self.root),
        })
        environment.start()
        self.addCleanup(environment.stop)
        root_patch = patch("backend.account.ROOT", self.root)
        root_patch.start()
        self.addCleanup(root_patch.stop)
        self.service = Service(self.db)
        example = ROOT / "agent-designer/examples/task-review.json"
        self.design = json.loads(example.read_bytes())

    def make_request(self, method, path, data=None):
        body = json.dumps(data, ensure_ascii=False).encode() if data is not None else b""
        status, result = self.service.request(method, "/api/" + path, body)
        self.assertNotIn(SECRET, json.dumps(result))
        if status >= 400:
            self.assertTrue(result["error"], result)
        return status, result

    def call(self, method, path, data=None, expected=None):
        status, result = self.make_request(method, path, data)
        if expected is None:
            self.assertIn(status, range(200, 300), result)
        else:
            self.assertEqual(status, expected, result)
        return result

    def openclaw(self, method, path, data=None, expected=None):
        return self.call(method, "openclaw/" + path, data, expected)

    def mcp(self, calls, *flags):
        messages = [
            {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
                "protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "openclaw-fixture", "version": "1"},
            }},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
        ]
        messages.extend(
            {"jsonrpc": "2.0", "id": index, "method": method, "params": params}
            for index, (method, params) in enumerate(calls, 1)
        )
        process = subprocess.run(
            [sys.executable, "-B", str(ROOT / "studio.py"), "mcp", "--db", str(self.db), *flags],
            input="".join(json.dumps(message) + "\n" for message in messages),
            capture_output=True, encoding="utf-8", timeout=10, check=True,
        )
        init, *responses = [json.loads(line) for line in process.stdout.splitlines()]
        self.assertIn("tools", init["result"]["capabilities"])
        self.assertEqual([message["id"] for message in responses], list(range(1, len(calls) + 1)))
        self.assertNotIn(SECRET, process.stdout + process.stderr)
        return responses

    def project(self):
        project = self.call("POST", "projects", self.design)
        return {"project_id": project["id"], "version": project["version"]}

    def deploy(self, project):
        deployed = self.openclaw("POST", "deploy", {**project, "model": MODEL})
        for name, value in project.items():
            self.assertEqual(deployed["deployment"][name], value)
        self.assertEqual(deployed["deployment"]["agents"], PATH)
        return deployed

    @patch.dict(os.environ, STUDIO_OPENCLAW_MODEL="", STUDIO_OPENCLAW_AUTH="siwc", CODEX_API_KEY=SECRET)
    def test_default_chatgpt_deployment_excludes_api_keys(self):
        from backend.openclaw_cli import environment
        from backend.runtime import Runtime

        project = self.project()
        deployment = self.openclaw("POST", "deploy", project)["deployment"]
        self.assertEqual(deployment["model"], "openai/gpt-6-astra")
        self.assertEqual(deployment["auth_method"], "siwc")
        env = environment(Runtime(self.db).folder())
        self.assertNotIn("OPENAI_API_KEY", env)
        self.assertNotIn("CODEX_API_KEY", env)

        self.assertEqual(deployment["auth_scope"], "user")
        self.assertTrue(self.openclaw("POST", "deploy", project)["authenticated"])
        again = environment(Runtime(self.db).folder())
        self.assertEqual(env["OPENCLAW_AGENT_DIR"], again["OPENCLAW_AGENT_DIR"])
        self.assertNotEqual(env["OPENCLAW_STATE_DIR"], again["OPENCLAW_STATE_DIR"])

    def test_single_chatgpt_login_and_recheck(self):
        from backend.operator import login_chatgpt
        from backend.openclaw_cli import RuntimeErrorResponse
        dep = {"agents": PATH, "auth_method": "siwc"}
        ok = {"auth": {"oauth": {"profiles": [{"provider": "openai", "status": "ok"}]}}}
        with patch("backend.operator.execute", side_effect=[ok, {}, ok, {}, {}]), \
                patch("backend.operator.subprocess.call", return_value=0) as login:
            self.assertEqual(login_chatgpt(dep), 0)
            login.assert_not_called()
            self.assertEqual(login_chatgpt(dep), 0)
            login.assert_called_once()
            self.assertEqual(login.call_args.args[0][-2:], ["--agent", "main"])
            with self.assertRaises(RuntimeErrorResponse):
                login_chatgpt(dep)

    def test_existing_owner_moves_once_without_copying(self):
        from backend.account import account_root, auth_dir
        staged = self.root / "data" / f"account-{os.getuid()}"
        staged.mkdir(parents=True, mode=0o700)
        (staged / "owner").write_text("search-planner")
        before = auth_dir()
        before.mkdir(parents=True)
        inode = before.stat().st_ino
        self.assertEqual(account_root(promote=True), self.root / ".local/state/research-agent-studio")
        self.assertFalse(staged.exists())
        self.assertEqual(auth_dir().stat().st_ino, inode)
        self.assertEqual(auth_dir().parent.name, "search-planner")

    def start_gateway(self):
        self.addCleanup(self.stop_gateway)
        self.openclaw("POST", "gateway", {"action": "start"})
        return self.wait_for(
            lambda: self.openclaw("GET", "status")["gateway"],
            lambda gateway: gateway["running"] and gateway["healthy"],
        )

    def stop_gateway(self):
        self.openclaw("POST", "gateway", {"action": "stop"})
        return self.wait_for(
            lambda: self.openclaw("GET", "status")["gateway"],
            lambda gateway: not gateway["running"],
        )

    def run_path(self, project, **changes):
        request = {**project, "path": PATH, "input": TOPIC, **changes}
        job = self.openclaw("POST", "run", request)
        self.assertEqual({field: job[field] for field in request}, request)
        return job

    def get_job(self, job):
        return self.openclaw("GET", "jobs/" + job["id"])

    def finish_job(self, job, status):
        final = self.wait_for(lambda: self.get_job(job),
                              lambda current: current["status"] in {"succeeded", "failed", "stopped"})
        self.assertEqual(final["status"], status, final)
        return final

    def set_control(self, **control):
        temporary = self.root / "control.new"
        temporary.write_text(json.dumps(control))
        temporary.replace(self.root / "control.json")

    def events(self, command):
        events = self.root / "events.jsonl"
        if not events.exists():
            return []
        return [entry for entry in map(json.loads, events.read_text().splitlines())
                if entry["command"] == command]

    def wait_for(self, read, ready):
        deadline = time.monotonic() + 10
        while True:
            value = read()
            if ready(value):
                return value
            if time.monotonic() >= deadline:
                self.fail(f"Timed out waiting for runtime state. Last response: {value!r}")
            time.sleep(0.05)

    def test_disabled_runtime_rejects_real_execution(self):
        project = self.project()
        with patch.dict(os.environ, {"STUDIO_OPENCLAW_ENABLED": "0"}):
            self.service = Service(self.db)
            self.assertFalse(self.openclaw("GET", "status")["enabled"])
            for route, arguments in (
                ("deploy", {**project, "model": MODEL}),
                ("gateway", {"action": "start"}),
                ("run", {**project, "path": PATH, "input": TOPIC}),
            ):
                with self.subTest(route=route):
                    status, _ = self.make_request("POST", "openclaw/" + route, arguments)
                    self.assertGreaterEqual(status, 400)
        for command in ("config validate", "gateway run", "agent"):
            self.assertEqual(self.events(command), [])

    def test_gateway_and_ordered_run_survive_service_reopen(self):
        project = self.project()
        status = self.openclaw("GET", "status")
        self.assertTrue(status["installed"])
        self.assertTrue(status["enabled"])
        self.assertIn("2026.12.19", status["version"])
        self.assertIsNone(status["deployment"])
        self.assertFalse(status["gateway"]["running"])
        self.assertIn(MODEL, self.openclaw("GET", "models")["models"])
        self.assertIn("summarize", self.openclaw("GET", "skills")["skills"])

        self.assertIs(self.deploy(project)["authenticated"], True)
        gateway = self.start_gateway()
        launches = self.events("gateway run")
        self.assertEqual([event["port"] for event in launches], [gateway["port"]])
        self.openclaw("POST", "gateway", {"action": "restart"})
        self.wait_for(lambda: self.events("gateway run"), lambda events: len(events) == 2)
        self.wait_for(lambda: self.openclaw("GET", "status")["gateway"],
                      lambda state: state["running"] and state["healthy"])
        self.assertNotEqual(self.events("gateway run")[1]["pid"], launches[0]["pid"])

        created = self.run_path(project)
        self.service = Service(self.db)
        self.assertTrue(self.openclaw("GET", "status")["gateway"]["healthy"])
        job = self.finish_job(created, "succeeded")
        self.assertEqual([step["agent"] for step in job["steps"]], PATH)
        outputs = [step["output"] for step in job["steps"]]
        self.assertEqual(outputs, [f"Response from {agent}" for agent in PATH])
        for step in job["steps"]:
            self.assertEqual(step["usage"]["input"], 1)
            self.assertEqual(step["usage"]["output"], 2)
        calls = self.events("agent")
        self.assertEqual([event["agent"] for event in calls], PATH)
        self.assertEqual([event["input"] for event in calls], [TOPIC, *outputs[:-1]])
        for event in calls:
            UUID(event["session"])
            self.assertGreater(event["timeout"], 0)
        self.assertEqual([item["id"] for item in self.openclaw("GET", "jobs")["jobs"]], [job["id"]])
        stopped = self.stop_gateway()
        self.assertFalse(stopped["healthy"])

    def test_blocked_route_and_stale_version_never_call_an_agent(self):
        project = self.project()
        self.deploy(project)
        self.start_gateway()
        self.openclaw("POST", "run", {**project, "path": [PATH[0], PATH[-1]], "input": TOPIC}, 422)
        status, _ = self.make_request("POST", "openclaw/deploy", {**project, "model": MODEL})
        self.assertGreaterEqual(status, 400)
        updated = self.call("PUT", "projects/" + project["project_id"],
                            {"version": project["version"], "design": dict(self.design, name="Updated")})
        self.openclaw("POST", "run", {**project, "path": PATH, "input": TOPIC}, 409)
        self.openclaw("POST", "run", {**project, "version": updated["version"], "path": PATH, "input": TOPIC}, 409)
        self.assertEqual(self.events("agent"), [])
        self.assertEqual(self.openclaw("GET", "jobs")["jobs"], [])

    def test_invalid_deployment_preserves_previous_validated_deployment(self):
        original = self.project()
        active = self.deploy(original)["deployment"]
        candidate = self.project()
        self.set_control(reject_config=True)
        status, _ = self.make_request("POST", "openclaw/deploy", {**candidate, "model": MODEL})
        self.assertGreaterEqual(status, 400)
        self.assertEqual(self.openclaw("GET", "status")["deployment"], active)
        self.assertEqual(len(self.events("config validate")), 2)
        self.set_control()
        self.start_gateway()
        self.finish_job(self.run_path(original), "succeeded")

    def test_failed_stage_stops_path_and_restart_keeps_history(self):
        project = self.project()
        self.deploy(project)
        self.start_gateway()
        self.set_control(failure_agent=PATH[1])
        failed = self.finish_job(self.run_path(project), "failed")
        self.assertTrue(failed["error"])
        self.assertEqual([event["agent"] for event in self.events("agent")], PATH[:2])
        self.assertEqual(failed["steps"][0]["output"], f"Response from {PATH[0]}")

        self.set_control()
        restarted = self.openclaw("POST", f"jobs/{failed['id']}/restart", {})
        self.assertNotEqual(restarted["id"], failed["id"])
        for field in ("project_id", "version", "path", "input"):
            self.assertEqual(restarted[field], failed[field])
        self.finish_job(restarted, "succeeded")
        self.assertEqual(self.get_job(failed), failed)
        self.assertEqual([event["agent"] for event in self.events("agent")], PATH[:2] + PATH)

    def test_stop_interrupts_a_running_stage_and_restart_uses_same_input(self):
        project = self.project()
        self.deploy(project)
        self.start_gateway()
        self.set_control(pause_agent=PATH[0])
        job = self.run_path(project)
        self.wait_for(lambda: self.events("agent"), bool)
        stopping = self.openclaw("POST", f"jobs/{job['id']}/stop", {})
        self.assertIn(stopping["status"], {"stopping", "stopped"})
        stopped = self.finish_job(job, "stopped")
        self.assertEqual([event["agent"] for event in self.events("agent")], PATH[:1])

        self.set_control()
        restarted = self.openclaw("POST", f"jobs/{job['id']}/restart", {})
        self.assertNotEqual(restarted["id"], stopped["id"])
        succeeded = self.finish_job(restarted, "succeeded")
        self.assertEqual(succeeded["input"], TOPIC)
        self.assertEqual(self.get_job(stopped), stopped)
        self.assertEqual([event["agent"] for event in self.events("agent")], PATH[:1] + PATH)

    def test_import_returns_design_fields_without_runtime_credentials(self):
        self.import_path.write_text(json.dumps({
            "gateway": {"auth": {"token": SECRET}},
            "agents": {"list": [{"id": "reader", "name": "Reader", "model": MODEL}]},
            "channels": {"telegram": {"enabled": True, "botToken": SECRET}},
        }))
        imported = self.openclaw("POST", "import", {})
        self.assertEqual(imported["agents"]["reader"]["name"], "Reader")
        self.assertEqual(imported["agents"]["reader"]["model"], MODEL)

    def test_credentials_are_removed_from_agent_output_and_next_input(self):
        project = self.project()
        self.deploy(project)
        self.start_gateway()
        self.set_control(echo_credentials_agent=PATH[0])
        config_path, = self.root.glob("*.openclaw/*/openclaw.json")
        configuration = json.loads(config_path.read_text())
        token = configuration["gateway"]["auth"]["token"]
        job = self.finish_job(self.run_path(project), "succeeded")
        self.assertIn(f"Response from {PATH[0]}", job["steps"][0]["output"])
        self.assertNotIn(token, json.dumps(job))
        self.assertNotIn(token, json.dumps(self.openclaw("GET", "jobs")))
        second_input = self.events("agent")[1]["input"]
        self.assertEqual(second_input, job["steps"][0]["output"])
        self.assertNotIn(SECRET, second_input)

    def parallel_example(self):
        self.design = json.loads((ROOT / "agent-designer/examples/parallel-review.json").read_bytes())
        project = self.project()
        deployed = self.openclaw("POST", "deploy", {**project, "model": MODEL})
        self.assertTrue(deployed["deployment"]["streaming"])
        self.start_gateway()
        return dict(project, path=list(self.design["agents"]), input=TOPIC, mode="parallel", stream=False)

    def test_streamed_delegation_through_local_http_and_job_store(self):
        from http.client import HTTPResponse
        from backend.runtime import Runtime
        from backend.test_streaming import Wire, chunk
        from threading import Thread, Event

        args = self.parallel_example()
        rt = Runtime(self.db)
        hold = Event()
        self.addCleanup(hold.set)

        class Gateway:
            sock = None

            def __init__(inner, host, port, **options):
                self.assertEqual((host,port), ("127.0.0.1",18797))

            def request(inner, method, route, headers, body):
                self.assertEqual((method,route), ("POST","/v1/chat/completions"))
                inner.data = json.loads(body)

            def getresponse(inner):
                name = inner.data["model"].split("/")[1]
                if name == "editor":
                    self.assertEqual(json.loads(inner.data["messages"][0]["content"]),
                                     {"methods":"methods answer","evidence":"evidence answer"})
                    value = "final answer"
                else:
                    targets = ["methods","evidence"] if name == "manager" else ["editor"]
                    value = json.dumps({"output":name+" answer","next":targets})
                response = HTTPResponse(Wire(chunk(value) + b"data: [DONE]\n\n"))
                response.begin()
                if name == "editor":
                    read = response.readline
                    def delayed(size):
                        line = read(size)
                        if b"[DONE]" in line:
                            hold.wait(5)
                        return line
                    response.readline = delayed
                return response

            def close(inner):
                pass

        with patch("backend.runtime.alive", return_value=True), patch.object(rt, "launch"), patch.object(Runtime, "worker_exited", return_value=False), \
                patch("backend.streaming.HTTPConnection", Gateway):
            job = rt.start(dict(args, stream=True, mode="delegate"))
            worker = Thread(target=rt.work, args=(job["id"],))
            worker.start()
            try:
                self.wait_for(lambda:self.get_job(job), lambda j:j["partial"].get("editor") == "final ")
                self.assertNotIn("partial", self.openclaw("GET","jobs")["jobs"][0])
            finally:
                hold.set()
                worker.join(10)
            result = self.finish_job(job, "succeeded")
            self.assertEqual(result["steps"][-1]["output"], "final answer")
            self.assertEqual(result["partial"], {})

    def test_parallel_fanout_join_and_job_limit(self):
        data = self.parallel_example()
        self.set_control(pause_agent="methods")
        jobs = [self.openclaw("POST", "run", data) for _ in range(3)]
        self.openclaw("POST", "run", data, 409)
        def ready(job):
            return "methods" in job["running_agents"] and "evidence" in [s["agent"] for s in job["steps"]]
        self.wait_for(lambda: self.get_job(jobs[0]), ready)
        self.assertNotIn("editor", [e["agent"] for e in self.events("agent")])
        self.set_control()
        for job in jobs:
            completed = self.finish_job(job, "succeeded")
            self.assertEqual(len(completed["steps"]), 4)
            self.assertEqual(completed["steps"][-1]["agent"], "editor")
        joins = [json.loads(e["input"]) for e in self.events("agent") if e["agent"] == "editor"]
        self.assertEqual(joins, [{"methods":"Response from methods", "evidence":"Response from evidence"}]*3)

    def test_mcp_design_deploy_delegate_and_resume(self):
        def call(name, args):
            frame, = self.mcp([("tools/call", {"name":name, "arguments":args})])
            self.assertFalse(frame["result"]["isError"], frame)
            return frame["result"]["structuredContent"]
        example = call("get_example", {"name":"parallel-review"})
        saved = call("create_project", example)
        ref = {"project_id":saved["id"], "version":saved["version"]}
        call("openclaw_deploy", dict(ref, model=MODEL))
        self.addCleanup(self.stop_gateway)
        call("openclaw_gateway", {"action":"start"})
        self.set_control(delegate={"manager":["methods"]}, failure_agent="editor")
        args = dict(ref, path=list(example["design"]["agents"]), input=TOPIC, mode="delegate", stream=False)
        previous = self.finish_job(call("openclaw_workflow", args), "failed")
        self.assertEqual(previous["skipped"], ["evidence"])
        self.assertEqual(previous["steps"][0]["next"], ["methods"])
        self.set_control()
        job = self.finish_job(call("openclaw_resume", {"job_id":previous["id"]}), "succeeded")
        self.assertEqual(job["resumed_from"], previous["id"])
        self.assertEqual([e["agent"] for e in self.events("agent")], ["manager","methods","editor","editor"])
        self.assertEqual(self.get_job(previous), previous)
        self.openclaw("POST", "jobs/"+job["id"]+"/resume", {}, 409)

    def test_delegation_cannot_jump_over_an_edge(self):
        args = self.parallel_example()
        self.set_control(delegate={"manager":["editor"]})
        job = self.openclaw("POST","run", dict(args, mode="delegate"))
        self.finish_job(job, "failed")
        self.assertEqual([e["agent"] for e in self.events("agent")], ["manager"])

    def test_mcp_submits_jobs_and_denies_read_only_mutations(self):
        project = self.project()
        self.deploy(project)
        self.start_gateway()
        run = {**project, "path": PATH, "input": TOPIC}
        submitted, = self.mcp([("tools/call", {"name": "openclaw_run", "arguments": run})])
        result = submitted["result"]
        self.assertFalse(result["isError"], result)
        job = self.finish_job(result["structuredContent"], "succeeded")
        self.assertEqual(job["input"], TOPIC)
        reads = [
            ("openclaw_status", {}, "status"),
            ("openclaw_job", {"job_id": job["id"]}, "jobs/" + job["id"]),
        ]
        writes = {
            "openclaw_deploy": {**project, "model": MODEL},
            "openclaw_gateway": {"action": "stop"},
            "openclaw_run": run,
            "openclaw_stop": {"job_id": job["id"]},
            "openclaw_restart": {"job_id": job["id"]},
            "openclaw_resume": {"job_id": job["id"]},
            "openclaw_workflow": dict(run, mode="parallel", stream=True),
        }
        arguments = {name: args for name, args, _ in reads} | writes
        calls = [("tools/list", {})]
        calls.extend(("tools/call", {"name": name, "arguments": args})
                     for name, args in arguments.items())
        listed, *responses = self.mcp(calls, "--read-only")
        tools = listed["result"]["tools"]
        self.assertTrue(all(tool["annotations"]["readOnlyHint"] for tool in tools))
        names = {tool["name"] for tool in tools}
        self.assertTrue({name for name, _, _ in reads} <= names)
        self.assertTrue(names.isdisjoint(writes))
        for (_, _, path), response in zip(reads, responses):
            result = response["result"]
            self.assertFalse(result["isError"])
            self.assertEqual(result["structuredContent"], self.openclaw("GET", path))
        for response in responses[len(reads):]:
            self.assertIn("error", response)
        self.assertTrue(self.openclaw("GET", "status")["gateway"]["running"])
        self.assertEqual([entry["id"] for entry in self.openclaw("GET", "jobs")["jobs"]], [job["id"]])
