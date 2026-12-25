"""Controller-owned team decisions. Preview uses the same engine without a registry."""
from threading import RLock

from . import budgets
from .i18n import tr
from .openclaw_cli import RuntimeErrorResponse as Problem


ROLES = {
    "reviewer": "Independently assess the supplied work. Report findings and evidence.",
    "assistant": "Analyze the supplied subtask and return a concise report.",
}
CRITERIA = {"demand": (2, 2, 1000), "quality": (80, 0, 100),
            "cost": (8000, 1, 100000000), "inactivity": (3, 1, 1000)}


def agent_id(role):
    if role not in ROLES:
        raise Problem(tr("Unknown team role.", "알 수 없는 팀 역할입니다."), 422)
    return "auto-" + role


def template(role):
    return dict(name=role.title(), role=ROLES[role], input="Task and evidence",
                output="Report", model="", x=0, y=0, skills={})


def equivalent(design, role):
    """Use explicit role labels or IDs, never infer authority from free-form instructions."""
    suffix = ("-" + role, " " + role, "_" + role)
    return [key for key, spec in design["agents"].items()
            if spec.get("role", "").casefold() == role
            or any(label.casefold() == role or label.casefold().endswith(suffix)
                   for label in (key, spec.get("name", "")))]


def validate_policy(policy, design=None):
    flags = {"enabled", "paused", "persistent"}
    if (not isinstance(policy, dict)
            or set(policy) - flags - {"managers", "roles", "limits", "criteria"}
            or any(type(policy.get(key, False)) is not bool for key in flags)):
        raise Problem(tr("Invalid team policy.", "팀 정책이 잘못되었습니다."), 422)
    result = {key: policy.get(key, False) for key in flags}
    for key, default in (("managers", []), ("roles", list(ROLES))):
        values = policy.get(key, default)
        if (not isinstance(values, list) or (result["enabled"] and not values)
                or any(not isinstance(v, str) or not v or len(v) > 128 for v in values)
                or len(set(values)) != len(values)):
            raise Problem(tr("Select distinct team managers and roles.", "팀 관리자와 역할을 중복 없이 선택하세요."), 422)
        result[key] = values.copy()
    if set(result["roles"]) - ROLES.keys():
        raise Problem(tr("Unknown team role.", "알 수 없는 팀 역할입니다."), 422)
    if (design is not None and result["enabled"] and not result["paused"]
            and set(result["managers"]) - design["agents"].keys()):
        raise Problem(tr("Select existing agents as team managers.", "기존 에이전트 중에서 팀 관리자를 선택하세요."), 422)
    criteria = policy.get("criteria", {})
    if not isinstance(criteria, dict) or set(criteria) - CRITERIA.keys():
        raise Problem(tr("Invalid team criteria.", "팀 기준이 잘못되었습니다."), 422)
    result["criteria"] = {}
    for key, (default, low, high) in CRITERIA.items():
        value = criteria.get(key, default)
        if type(value) is not int or not low <= value <= high:
            raise Problem(tr(f"Invalid team criterion {key}.", f"팀 기준 {key} 값이 잘못되었습니다."), 422)
        result["criteria"][key] = value
    result["limits"] = budgets.validate_limits(policy.get("limits", {}))
    return result


def validate_request(request):
    if (not isinstance(request, dict) or set(request) - {"actor", "role", "need", "skill", "agent"}
            or any(not isinstance(v, str) or not v or len(v) > 128 for v in request.values())
            or "actor" not in request or request.get("role") not in ROLES
            or request.get("need") not in ("routine", "independent", "parallel", "finished")
            or ("skill" in request and request["need"] != "routine")
            or ("agent" in request and request["need"] != "finished")):
        raise Problem(tr("Invalid team request.", "팀 요청이 잘못되었습니다."), 422)
    return request.copy()


class Team:
    def __init__(self, design, policy, *, registry=None, members=None, path=None):
        self.design = design
        self.policy = validate_policy(policy, design)
        self.path = set(design["agents"] if path is None else path)
        self.registry = registry
        self.members = dict(members or {})
        self.budget = budgets.Budget(self.policy["limits"], roots=design["agents"])
        self.events = []
        self.observations = []
        self.templates = {}
        self._active = {}
        self._pending = set()
        self._lock = RLock()
        self._closed = False

    def _ids(self):
        return sorted(set(self.design["agents"]) | self.members.keys() | self._active.keys())

    def _record(self, actor, role, agent, before, action, reason, state="unchanged", dispatch=False):
        event = dict(actor=actor, role=role, agent=agent, action=action, reason=reason,
                     before=before, after=self._ids(), budget=self.budget.snapshot(),
                     runtime="preview" if self.registry is None else state, dispatch=dispatch)
        self.events.append(event)
        return event

    def decide(self, request):
        request = validate_request(request)
        with self._lock:
            return self._decide(request)

    def _decide(self, request):
        actor, role, need = request["actor"], request["role"], request["need"]
        agent = request.get("agent", agent_id(role))
        before = self._ids()

        def blocked(reason):
            return self._record(actor, role, agent, before, "blocked", reason)

        policy = self.policy
        if self._closed or not policy["enabled"] or policy["paused"]:
            return blocked(tr("Team automation is disabled, paused or closed.", "팀 자동화가 비활성화되었거나 일시 중지 또는 종료되었습니다."))
        if actor not in self.path or actor not in policy["managers"] or role not in policy["roles"]:
            return blocked(tr("Manager or role outside the owner policy. Use an existing route.", "소유자가 허용하지 않은 관리자 또는 역할입니다. 기존 경로를 사용하세요."))
        if need == "finished":
            if self._active.get(agent) != role or agent in self.members:
                return blocked(tr("Owner routes and persistent members are protected.", "소유자 경로와 상시 팀원은 보호됩니다."))
            if agent in self._pending:
                return blocked(tr("Wait for the report to be saved.", "보고서가 저장될 때까지 기다리세요."))
            return self._remove(actor, role, agent, tr("Report saved. Role finished.", "보고서 저장 후 역할이 종료되었습니다."))
        if need == "routine":
            from .skills import assigned, history, plan
            skill = request.get("skill")
            if skill and assigned(self.design, actor, skill):
                choice = plan(self.design, actor, {"kind": "skill", "skill": skill})
                event = self._record(actor, role, actor, before, "skill",
                                     tr(f"Use assigned skill {skill}.", f"할당된 스킬 {skill}을 사용합니다."))
                event["plan"] = history(choice)
                return event
            return self._record(actor, role, actor, before, "direct", tr("Routine work needs no new agent.", "일상 작업에는 새 에이전트가 필요하지 않습니다."))
        if need == "independent" and role != "reviewer":
            return blocked(tr("Independent work requires a reviewer.", "독립 평가에는 검토자가 필요합니다."))
        matches = set(equivalent(self.design, role)) - {actor}
        for edge in self.design.get("connections", []):
            target = edge["target"]
            if edge["source"] == actor and target in matches and target in self.path:
                return self._record(actor, role, target, before, "reuse", tr("Existing handoff covers this role.", "기존 인계 경로에서 이 역할을 처리합니다."))
        if matches:
            return blocked(tr("An equivalent teammate exists. Select its authorized handoff or pause.",
                              "같은 역할의 팀원이 있습니다. 허용된 인계를 선택하거나 일시 중지하세요."))
        if any(agent in self.design.get(key, {}) for key in ("agents", "channels", "groups")):
            return blocked(tr("Dedicated ID belongs to an owner-defined node.", "전용 ID가 소유자가 정의한 노드에 사용되고 있습니다."))
        if agent in self._active:
            try:
                self.budget.check()
            except Problem as error:
                return blocked(str(error))
            idle = agent not in self._pending
            if idle:
                self._pending.add(agent)
            return self._record(actor, role, agent, before, "reuse",
                                tr("Reuse registered teammate.", "등록된 팀원을 다시 사용합니다.") if idle else tr("Equivalent work is pending.", "같은 작업이 진행 중입니다."),
                                "registered", idle)
        try:
            self.budget.reserve(agent, actor)
        except Problem as error:
            return blocked(str(error))
        try:
            if self.registry is not None and self.registry.register(agent, role) != "registered":
                raise Problem(tr("Registration was not confirmed.", "등록을 확인하지 못했습니다."), 409)
        except Exception:
            self._uncertain(actor, role, agent, before)
            raise
        self._active[agent] = role
        self._pending.add(agent)
        self.templates[agent] = template(role)
        reason = (tr("Activate persistent teammate.", "상시 팀원을 활성화합니다.") if agent in self.members else
                  tr("No independent reviewer on this route.", "이 경로에 독립 검토자가 없습니다.") if need == "independent" else
                  tr("Parallel capacity needed beyond existing handoffs.", "기존 인계 외에 병렬 작업을 담당할 팀원이 필요합니다."))
        return self._record(actor, role, agent, before, "register", reason, "registered", True)

    def _uncertain(self, actor, role, agent, before):
        self._closed = True
        self._record(actor, role, agent, before, "blocked",
                     tr("Reconcile registration before retrying.", "다시 시도하기 전에 등록 상태를 확인하세요."), "uncertain")

    def complete(self, agent, quality, tokens):
        """Called only by the host after output persistence. Budget accounts all turns separately."""
        with self._lock:
            if agent not in self._pending:
                raise Problem(tr("No outstanding team report.", "대기 중인 팀 보고서가 없습니다."), 409)
            self._pending.remove(agent)
            self.observations.append(dict(agent=agent, role=self._active[agent],
                                          quality=quality, tokens=tokens))

    def _remove(self, actor, role, agent, reason):
        before = self._ids()
        try:
            if self.registry is not None and self.registry.remove(agent) != "removed":
                raise Problem(tr("Removal was not confirmed.", "등록 해제를 확인하지 못했습니다."), 409)
        except Exception:
            self._uncertain(actor, role, agent, before)
            raise
        del self._active[agent], self.templates[agent]
        self._pending.discard(agent)
        self.budget.release(agent)
        return self._record(actor, role, agent, before, "remove", reason, "removed")

    def close(self):
        """Run boundary, after the worker has drained calls including failed turns."""
        with self._lock:
            self._closed = True
            for agent, role in list(self._active.items()):
                reason = (tr("Run ended with incomplete report.", "보고서가 완료되기 전에 실행이 종료되었습니다.") if agent in self._pending else
                          tr("Run ended. Release dedicated registration.", "실행 종료 후 전용 등록을 해제합니다."))
                self._remove("system", role, agent, reason)


def preview(design, policy, requests, members=None, path=None):
    if not isinstance(requests, list) or not 1 <= len(requests) <= 64:
        raise Problem(tr("Supply 1–64 team requests.", "팀 요청을 1~64개 입력하세요."), 422)
    team = Team(design, policy, members=members, path=path)
    for request in requests:
        event = team.decide(request)
        if event["dispatch"]:
            team.complete(event["agent"], None, None)
    team.close()
    return team.events
