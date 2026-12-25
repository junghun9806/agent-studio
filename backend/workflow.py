"""Validate the selected graph and schedule direct handoffs in one job worker."""

from .i18n import tr
from concurrent.futures import ThreadPoolExecutor
from graphlib import CycleError, TopologicalSorter
import json
from queue import Queue
from threading import Event

from . import designer
from .openclaw_cli import RuntimeErrorResponse as Problem
from design import resolve_access


MAX_CALLS = 4


def access(design, agents):
    """Reserve effective group permissions, including inherited access and overrides."""
    result = {}
    for agent in agents:
        modes = {key: resolve_access(design, agent, key)[0] for key in design["resources"]}
        result[agent] = {key: mode for key, mode in modes.items() if mode != "none"}
    return result


def conflicts(left, right):
    return any(left[k] == "write" or right[k] == "write" for k in left.keys() & right.keys())


def valid_targets(targets, allowed):
    return (isinstance(targets, list) and len(targets) <= len(allowed)
            and all(target in allowed for target in targets) and len(set(targets)) == len(targets))


def _edits_digest(step):
    """Bind the canonical final developer edits, not just a test label."""
    from hashlib import sha256
    from .quality import read_output
    edits = read_output(step)["edits"]
    if not isinstance(edits, list) or not edits:
        raise Problem("Missing final developer edits.", 409)
    encoded = json.dumps(edits, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(encoded.encode()).hexdigest()


class Workflow:
    def __init__(self, design, path, mode, steps=(), *, selection=None):
        if mode not in ("sequential", "parallel", "delegate"):
            raise Problem(tr("Check the execution mode.", "실행 방식을 확인하세요."), 422)
        if (not isinstance(path, list) or not 1 <= len(path) <= 32
                or any(not isinstance(a, str) or a not in design["agents"] for a in path)
                or len(set(path)) != len(path)):
            raise Problem(tr("Select 1–32 distinct agents.", "1–32개 에이전트의 중복 없는 경로를 확인하세요."), 422)
        self.mode = mode
        self.path = path
        edges = {(e["source"], e["target"]) for e in design["connections"]}
        if mode == "sequential":
            chain = set(zip(path, path[1:]))
            if not chain <= edges:
                raise Problem(tr("Delegation is not allowed on this connection.", "위임할 수 없는 연결입니다."), 422)
            edges = chain
        self.children = {a: [b for b in path if (a, b) in edges] for a in path}
        self.parents = {b: [a for a in path if (a, b) in edges] for b in path}
        try:
            self.order = list(TopologicalSorter(self.parents).static_order())
        except CycleError:
            raise Problem(tr("The selected path contains a cycle.", "선택한 경로에 순환 연결이 있습니다."), 422) from None
        # In a DAG every node is reachable from a source. Require exactly one.
        if [a for a in path if not self.parents[a]] != path[:1]:
            raise Problem(tr("Some nodes cannot be reached from the starting agent.", "시작 에이전트에서 도달할 수 없는 노드가 있습니다."), 422)
        self.access = access(design, path)
        # The first genuine step carries the host decision for publication
        # and repair replay; the deployed graph and job.path stay unchanged.
        recorded = steps[0].get("_roadmap_draft") if steps and isinstance(steps[0], dict) else None
        if selection is not None and steps and recorded != selection:
            raise Problem("Roadmap selection changed during replay.", 409)
        self.selection = selection if selection is not None else recorded
        self.omitted = set()
        if self.selection is not None:
            from .improvement import PATH, team_preview
            policy = self.selection
            if (mode != "parallel" or path != PATH or not isinstance(policy, dict)
                    or set(policy) != {"version", "level", "roles", "base", "task", "paths", "scope"}
                    or policy["version"] != 1 or type(policy["level"]) is not int
                    or not isinstance(policy["base"], str) or not isinstance(policy["task"], str)
                    or not isinstance(policy["paths"], list) or not isinstance(policy["scope"], dict)
                    or policy["roles"] != team_preview(policy["scope"], policy["paths"])["roles"]
                    or policy["level"] != team_preview(policy["scope"], policy["paths"])["level"]):
                raise Problem("Invalid roadmap drafting selection.", 409)
            self.omitted = set(PATH) - set(policy["roles"]) - {"reviewer", "qc", "maintainer"}
        self.done = {}
        self.skipped = [a for a in self.order if a in self.omitted]
        self.advance()
        for step in steps:
            self.record(step)

    def advance(self):
        """Wait for every possible parent to finish or be ruled out before joining."""
        self.ready = {}
        for agent in self.order:
            if agent in self.done or agent in self.skipped:
                continue
            parents = self.parents[agent]
            if any(p not in self.done and p not in self.skipped for p in parents):
                continue
            active = [p for p in parents if p in self.done and
                      (self.mode != "delegate" or agent in self.done[p]["next"])]
            if parents and not active and not (agent == "developer" and self.selection
                                                  and set(parents) <= self.omitted):
                self.skipped.append(agent)
            else:
                self.ready[agent] = active

    def record(self, step):
        agent = step.get("agent") if isinstance(step, dict) else None
        if (not isinstance(agent, str) or agent not in self.ready
                or not isinstance(step.get("output"), str) or not step["output"].strip()
                or (self.mode == "delegate" and not valid_targets(step.get("next"), self.children[agent]))
                or (self.mode != "delegate" and "next" in step)):
            raise Problem(tr("Check the order and delegation records of completed steps.", "완료된 단계의 실행 순서와 위임 기록을 확인하세요."), 409)
        if self.selection:
            if not self.done:
                if step.get("_roadmap_draft") != self.selection:
                    raise Problem("Missing roadmap selection on first step.", 409)
            elif "_roadmap_draft" in step:
                raise Problem("Roadmap selection may only occur on the first step.", 409)
            if step.get("status") != "final":
                raise Problem("Roadmap roles require confirmed final answers.", 409)
            if agent == "developer":
                try:
                    digest = _edits_digest(step)
                except (ValueError, KeyError, TypeError, RecursionError):
                    raise Problem("Invalid final developer edits.", 409) from None
                if step.get("_edits_sha256") != digest:
                    raise Problem("Developer output changed after testing.", 409)
            if agent in ("developer", "reviewer", "qc"):
                reports = step.get("draft_tests", [])
                if not isinstance(reports, list):
                    raise Problem("Missing independent isolated test evidence.", 409)
                vote = "pass"
                if agent in ("reviewer", "qc"):
                    try:
                        from .quality import read_output
                        vote = read_output(step)["verdict"]
                    except (ValueError, KeyError, TypeError, RecursionError):
                        raise Problem("Invalid final review verdict.", 409) from None
                qualifying = [r for r in reports if isinstance(r, dict) and r.get("matches_final") is True
                              and (r.get("passed") is True and r.get("optional_checks_skipped") is False
                                   or vote == "revise" and r.get("passed") is False)
                              and isinstance(r.get("tree"), str) and r["tree"]]
                if not qualifying or step.get("_candidate_tree") != qualifying[-1]["tree"]:
                    raise Problem("Isolated test evidence must match this role's candidate and verdict.", 409)
            if agent in ("reviewer", "qc", "maintainer"):
                developer = self.done["developer"]
                if (step.get("_candidate_tree") != developer.get("_candidate_tree")
                        or step.get("_edits_sha256") != developer.get("_edits_sha256")):
                    raise Problem("Publication checks must match the tested final edits.", 409)
        self.done[agent] = step
        self.advance()

    def message(self, agent, initial):
        inputs = {p: self.done[p]["output"] for p in self.ready[agent]}
        text = (json.dumps(inputs, ensure_ascii=False) if len(inputs) > 1
                else next(iter(inputs.values()), initial))
        if self.mode == "delegate" and self.children[agent]:
            text += ('\n\nReturn only a JSON object {"output":"your result","next":["agent-id"]}. '
                     'Choose distinct direct recipients or [] to stop this branch.\nAllowed next: '
                     + json.dumps(self.children[agent]))
        return text

    def decode(self, agent, step):
        if step.get("agent") != agent:
            raise Problem(tr("The responding agent differs from the requested agent.", "응답 에이전트가 요청과 다릅니다."))
        if self.mode != "delegate":
            return step
        allowed = self.children[agent]
        if not allowed:
            return dict(step, next=[])
        try:
            reply = designer.parse(step["output"].encode())
            if (set(reply) != {"output", "next"} or not isinstance(reply["output"], str)
                    or not reply["output"].strip() or not valid_targets(reply["next"], allowed)):
                raise ValueError
        except (ValueError, RecursionError):
            raise Problem(tr("Check delegation JSON and allowed recipient IDs.", "위임 응답의 JSON 형식과 허용된 대상 ID를 확인하세요.")) from None
        return dict(step, **reply)

    def run(self, job, invoke, stopped, save, *, account=None):
        """Only this thread mutates the job. Drain completed siblings even after a failure."""
        events = Queue()
        abort = Event()
        running = job["running_agents"]
        failure = None

        def cancel():
            return abort.is_set() or stopped()

        def call(agent, message):
            def publish(text):
                if not cancel():
                    events.put((agent, "partial", text))
            try:
                if cancel():
                    events.put((agent, "cancel", None))
                    return
                result = invoke(agent, message, cancel, publish)
                events.put((agent, "step", result))
            except Exception as error:
                events.put((agent, "error", error))
                abort.set()

        with ThreadPoolExecutor(max_workers=MAX_CALLS) as pool:
            try:
                while True:
                    for agent in self.ready:
                        if cancel() or len(running) >= MAX_CALLS:
                            break
                        if agent in running or any(conflicts(self.access[agent], self.access[b]) for b in running):
                            continue
                        running.append(agent)
                        save(agent + tr(" started", " 시작"))
                        pool.submit(call, agent, self.message(agent, job["input"]))
                    if not running:
                        break
                    agent, kind, value = events.get()
                    if kind == "partial":
                        if not cancel():
                            job["partial"][agent] = value
                            save(None)
                        continue
                    running.remove(agent)
                    job["partial"].pop(agent, None)
                    if kind == "step":
                        if self.selection:
                            value = dict(value)
                            if not self.done:
                                value["_roadmap_draft"] = self.selection
                            if agent == "developer":
                                try:
                                    value["_edits_sha256"] = _edits_digest(value)
                                except (ValueError, KeyError, TypeError, RecursionError):
                                    raise Problem("Invalid final developer edits.", 409) from None
                            if agent in ("developer", "reviewer", "qc"):
                                vote = "pass"
                                if agent in ("reviewer", "qc"):
                                    try:
                                        from .quality import read_output
                                        vote = read_output(value)["verdict"]
                                    except (ValueError, KeyError, TypeError, RecursionError):
                                        raise Problem("Invalid final review verdict.", 409) from None
                                reports = value.get("draft_tests", [])
                                if isinstance(reports, list):
                                    qualifying = [r for r in reports if isinstance(r, dict)
                                                  and r.get("matches_final") is True
                                                  and (r.get("passed") is True and r.get("optional_checks_skipped") is False
                                                       or vote == "revise" and r.get("passed") is False)
                                                  and isinstance(r.get("tree"), str) and r["tree"]]
                                    if qualifying:
                                        value["_candidate_tree"] = qualifying[-1]["tree"]
                            if agent in ("reviewer", "qc", "maintainer") and "developer" in self.done:
                                value["_edits_sha256"] = self.done["developer"].get("_edits_sha256")
                                if agent == "maintainer":
                                    value["_candidate_tree"] = self.done["developer"].get("_candidate_tree")
                        self.record(value)
                        if account:
                            account(job,value)
                        job["steps"].append(value)
                        job["skipped"] = self.skipped.copy()
                        save(agent + tr(" completed", " 완료"))
                    elif kind == "error":
                        failure = failure or value
                        abort.set()
                        save(agent + tr(" failed", " 실패"))
                if failure:
                    raise failure
            finally:
                abort.set()
