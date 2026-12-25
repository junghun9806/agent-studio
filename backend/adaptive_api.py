"""Local design previews, versioned team controls and simulation snapshots."""
import json
import re

from . import designer, membership
from .i18n import tr

SCHEMA = """
CREATE TABLE IF NOT EXISTS run_details (
    run_id TEXT PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,
    details TEXT NOT NULL
);
"""

PROJECT = re.compile(r"/api/projects/([a-f0-9]{32})/(unregister|membership(?:/restore|/simulate|/reconcile)?)")
PREVIEWS = {"/api/chart/compare", "/api/skills/preview", "/api/handoffs/preview",
            "/api/organization/preview"}


def preview(path, data):
    if path == "/api/chart/compare":
        from . import chart
        return chart.compare()
    if path == "/api/organization/preview":
        from . import organization
        return organization.preview(data.get("before"), data.get("after"),
                                    unregister=data.get("unregister", ""))
    design = designer.validate(data.get("design"))
    if path == "/api/skills/preview":
        from . import skills
        return skills.preview(design, data.get("agent"), data.get("route"))
    from . import handoffs
    simulation = data.get("simulation")
    if simulation is not None and (not isinstance(simulation, dict)
                                   or not isinstance(simulation.get("steps"), list)
                                   or not all(isinstance(s, dict) for s in simulation["steps"])):
        raise ValueError(tr("Invalid simulation.", "잘못된 시뮬레이션입니다."))
    return handoffs.preview(design, data.get("path"), simulation)


def _check_version(state, version):
    if type(version) is not int or version != state["version"]:
        raise membership.Conflict(tr("Reload the current team.", "현재 팀을 다시 불러오세요."))


def handle(db, db_path, pid, action, method, body, owner, live):
    # The transport grants this capability. JSON and tool arguments never do.
    if method != "GET" and action != "membership/simulate" and not owner:
        return 403, {"error": tr("Owner access required.", "소유자 권한이 필요합니다.")}
    if action == "unregister" and method in ("GET", "POST"):
        from . import organization
        if method == "POST":
            db.execute("BEGIN IMMEDIATE")
        return organization.review(db, pid, None if method == "GET" else designer.parse(body))
    if action == "membership" and method == "GET":
        return 200, membership.history(db, pid)
    if action == "membership" and method == "PUT":
        data = designer.parse(body)
        return 200, membership.set_policy(db, pid, data.get("version"), data.get("policy"), live=live)
    if method == "POST":
        data = designer.parse(body)
        if action == "membership/restore":
            return 200, membership.restore(db, pid, data.get("version"), data.get("target"))
        if action == "membership/reconcile":
            if not live:
                return 403, {"error": tr("Use the private Studio URL.", "스튜디오 전용 주소를 사용하세요.")}
            from .runtime import Runtime
            if not db.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone():
                raise membership.Missing(tr("Project not found.", "프로젝트를 찾을 수 없습니다."))
            return 200, Runtime(db_path).reconcile(pid)
        if action == "membership/simulate":
            from . import dynamic, handoffs
            db.execute("BEGIN")
            state = membership.history(db, pid)
            _check_version(state, data.get("version"))
            design = db.execute("SELECT design FROM projects WHERE id=?", (pid,)).fetchone()[0]
            design = json.loads(design)
            path = data.get("path")
            if path is not None:
                path = handoffs.resolve(design, path)
            state["decisions"] = dynamic.preview(design, state["policy"], data.get("requests"),
                                                 members=state["members"], path=path)
            return 200, state
    return 404, {"error": tr("Requested API not found.", "요청한 API를 찾을 수 없습니다.")}


def simulate(db, pid, design, data):
    from . import handoffs, simulation
    details = {}
    if "retry_of" in data:
        retry = data["retry_of"]
        if not isinstance(retry, str) or not db.execute(
                "SELECT 1 FROM runs WHERE project_id=? AND id=?", (pid, retry)).fetchone():
            raise ValueError(tr("Unknown original run.", "원래 실행 기록을 찾을 수 없습니다."))
        details["retry_of"] = retry
    path = data.get("path")
    if "agent" in data:
        nodes = handoffs.resolve(design, path)
        first = next((node for node in nodes if node in design["agents"]), None)
        if not first or data["agent"] != first:
            raise ValueError(tr("Choose the first agent in the path.", "경로의 첫 번째 에이전트를 선택하세요."))
    team = membership.snapshot(db, pid)
    if "team_version" in data:
        _check_version(team, data["team_version"])
    if data.get("decisions") is not None:
        details["team_version"] = team["version"]
    status, steps, error, events = simulation.simulate(
        design, path, data.get("input"), route=data.get("route"), decisions=data.get("decisions"),
        policy=team["policy"], members=team["members"])
    details["events"] = events
    details["handoff_preview"] = handoffs.preview(design, path, {"status": status, "steps": steps})
    details["route"] = next((s["plan"] for s in steps if s.get("plan")), None)
    return status, steps, error, details
