"""Serialize changes to dedicated, tool-free agents in a Studio deployment."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile, TemporaryDirectory
import time
from uuid import uuid4

from .dynamic import agent_id, template
from .i18n import tr
from .openclaw_cli import execute, RuntimeErrorResponse as Problem


def _save(path, data):
    with NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, path)
    _sync(path.parent)


def _sync(folder):
    fd = os.open(folder, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _check(key, role):
    if not isinstance(role, str) or key != agent_id(role):
        raise Problem(tr("Only dedicated automatic role IDs can be managed.", "자동 역할 전용 ID만 관리할 수 있습니다."), 409)


class Registry:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.config = self.folder / "openclaw.json"
        self.journal = self.folder / "automatic-agents.json"

    @contextmanager
    def _locked(self):
        if os.getenv("STUDIO_OPENCLAW_ENABLED") != "1":
            raise Problem(tr("Live execution is off.", "실제 실행이 꺼져 있습니다."), 403)
        try:
            with (self.folder / "automatic-agents.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                data = json.loads(self.journal.read_bytes()) if self.journal.exists() else {}
                config = json.loads(self.config.read_bytes())
                agents = config["agents"]
                if (agents.get("ownership") != "explicit" or not agents["entries"]
                        or not isinstance(agents["entries"], dict) or not isinstance(data, dict)):
                    raise Problem(tr("Expected an explicit Studio deployment.", "명시적 에이전트 목록이 있는 Studio 배포가 필요합니다."), 409)
                yield config, data
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise Problem(tr("Cannot verify the automatic agent registry.", "자동 에이전트 등록 정보를 확인할 수 없습니다."), 409) from exc

    def _entry(self, key, row):
        _check(key, row["role"])
        if (not re.fullmatch("[0-9a-f]{32}", row["nonce"])
                or row["state"] not in ("registering", "registered", "removing", "removed")):
            raise Problem(tr("Invalid agent journal.", "에이전트 작업 기록이 올바르지 않습니다."), 409)
        dedicated = key + "-" + row["nonce"]
        return {"name": key, "workspace": str(self.folder / "workspaces" / dedicated),
                "agentDir": str(self.folder / "state" / "agents" / dedicated / "agent"),
                "skills": [], "tools": {"deny": ["*"]},
                "subagents": {"allowAgents": [], "requireAgentId": True}}

    def _unchanged(self, config):
        if json.loads(self.config.read_bytes()) != config:
            raise Problem(tr("Deployment changed during registration.", "에이전트 변경 중 배포 설정이 바뀌었습니다."), 409)

    def _exclusive(self, config, agent, dedicated):
        paths = {Path(dedicated[field]) for field in ("workspace", "agentDir")}
        if any(path.resolve() != path for path in paths):
            raise Problem(tr("Unexpected workspace link.", "예상하지 못한 작업 공간 링크입니다."), 409)
        for key, entry in config["agents"]["entries"].items():
            if key == agent:
                continue
            targets = entry.get("subagents", {}).get("allowAgents", [])
            if (agent in targets or "*" in targets
                    or any(Path(entry[field]).resolve() in paths
                           for field in ("workspace", "agentDir") if field in entry)):
                raise Problem(tr("A handoff or shared registration requires this agent.", "인계 또는 공유 등록에 필요한 에이전트입니다."), 409)
        if (any(binding.get("agentId") == agent for binding in config.get("bindings", []))
                or config["agents"].get("defaults", {}).get("systemAgent", {}).get("agentId") == agent):
            raise Problem(tr("This agent owns a route.", "이 에이전트가 담당하는 경로가 있습니다."), 409)

    def _observe(self, config, data):
        entries = config["agents"]["entries"]
        for key, row in data.items():
            entry = self._entry(key, row)
            if key in entries:
                self._exclusive(config, key, entry)
            if key in entries and (row["state"] == "removed" or entries[key] != entry):
                raise Problem(tr("Agent ownership changed. Check the deployment.", "에이전트 소유권이 변경되었습니다. 배포 상태를 확인하세요."), 409)
        # A config reload can lag the atomic replacement. Never repeat a write
        # while the two views disagree, even after a worker restart.
        for attempt in range(5):
            result = execute(self.folder, "gateway", "call", "agents.list", "--json")
            agents = result.get("agents") if isinstance(result, dict) else None
            if not isinstance(agents, list):
                raise Problem(tr("Cannot confirm Gateway membership.", "Gateway의 팀 구성을 확인할 수 없습니다."))
            ids = [agent["id"] for agent in agents]
            if len(ids) == len(entries) and set(ids) == set(entries):
                break
            if attempt == 4:
                raise Problem(tr("Gateway membership is uncertain. Reconcile before retrying.", "Gateway의 팀 구성이 불확실합니다. 상태를 확인한 후 다시 시도하세요."), 409)
            time.sleep(.25)
        self._unchanged(config)
        states = {key: "registered" if key in entries else "removed" for key in data}
        if any(data[key]["state"] != state for key, state in states.items()):
            for key, state in states.items():
                data[key]["state"] = state
            _save(self.journal, data)
        return states

    def _apply(self, config, data, key, entry):
        entries = config["agents"]["entries"]
        # Validate privately. Do not journal credentials or overwrite changes
        # made by an operator during validation.
        updated = dict(entries)
        if entry is None:
            del updated[key]
        else:
            updated[key] = entry
        candidate = {**config, "agents": {**config["agents"], "entries": updated}}
        with TemporaryDirectory(dir=self.folder) as temp:
            draft = Path(temp) / self.config.name
            _save(draft, candidate)
            valid = execute(draft.parent, "config", "validate", "--json")
            if not isinstance(valid, dict) or valid.get("valid") is not True:
                raise Problem(tr("Automatic agent configuration rejected.", "자동 에이전트 설정이 거부되었습니다."), 422)
            data[key]["state"] = "registering" if entry else "removing"
            _save(self.journal, data)
            self._unchanged(config)
            os.replace(draft, self.config)
            _sync(self.folder)
        return self._observe(candidate, data)[key]

    def reconcile(self):
        with self._locked() as (config, data):
            return self._observe(config, data) if data else {}

    def register(self, agent, role):
        _check(agent, role)
        with self._locked() as (config, data):
            if self._observe(config, data).get(agent) == "registered":
                return "registered"
            if agent in config["agents"]["entries"]:
                raise Problem(tr("Agent ID is already in use.", "에이전트 ID가 이미 사용 중입니다."), 409)
            data[agent] = {"role": role, "nonce": uuid4().hex, "state": "registering"}
            entry = self._entry(agent, data[agent])
            self._exclusive(config, agent, entry)
            workspace = Path(entry["workspace"])
            workspace.mkdir(mode=0o700, parents=True)
            spec = template(role)
            instructions = "\n\n".join([f"# {spec['name']}", spec["role"], spec["input"], spec["output"],
                                         "Studio controls handoffs. Return your result here."])
            (workspace / "AGENTS.md").write_text(instructions, encoding="utf-8")
            return self._apply(config, data, agent, entry)

    def remove(self, agent):
        with self._locked() as (config, data):
            if agent not in data:
                raise Problem(tr("Cannot remove a shared registration.", "공유 등록은 삭제할 수 없습니다."), 409)
            if self._observe(config, data)[agent] == "removed":
                return "removed"
            return self._apply(config, data, agent, None)
