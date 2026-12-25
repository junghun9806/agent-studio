"""Versioned team overlay, independent of owner routes and runtime registrations.

Callers own the SQLite transaction. Writes serialize before checking the team
version, so a concurrent pause, restore or promotion invalidates stale work.
"""
import json

from . import dynamic
from .i18n import tr


SCHEMA = """
CREATE TABLE IF NOT EXISTS team_versions (
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    policy TEXT NOT NULL, members TEXT NOT NULL, reason TEXT NOT NULL,
    decisions TEXT NOT NULL,
    PRIMARY KEY(project_id, version)
);
CREATE TABLE IF NOT EXISTS team_runs (
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    run_id TEXT NOT NULL, decisions TEXT NOT NULL,
    PRIMARY KEY(project_id, run_id)
);
CREATE TABLE IF NOT EXISTS team_evidence (
    project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    project_version INTEGER NOT NULL, stats TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS team_live_grants (
    project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    project_version INTEGER NOT NULL
);
"""


class Conflict(ValueError):
    """Stale team or project version."""


class Missing(ValueError):
    """Unknown project or team version."""


def _project(db, pid):
    row = db.execute("SELECT version, design FROM projects WHERE id=?", (pid,)).fetchone()
    if not row:
        raise Missing(tr("Unknown project.", "프로젝트를 찾을 수 없습니다."))
    return row[0], json.loads(row[1])


def _current(db, pid):
    row = db.execute("SELECT version,policy,members FROM team_versions WHERE project_id=? "
                     "ORDER BY version DESC LIMIT 1", (pid,)).fetchone()
    if row:
        return row[0], json.loads(row[1]), json.loads(row[2])
    return 1, dynamic.validate_policy({}), {}


def get_policy(db, pid):
    return _current(db, pid)[1]


def members(db, pid):
    return _current(db, pid)[2]


def live_authorized(db, pid):
    return db.execute(
        "SELECT 1 FROM projects p JOIN team_live_grants g ON p.id=g.project_id "
        "AND p.version=g.project_version WHERE p.id=?", (pid,)).fetchone() is not None


def snapshot(db, pid, *, include_history=False):
    """Read grants, project revision and team together, including on runtime checks."""
    query = """
        SELECT p.version, g.project_id, t.version, t.policy, t.members, t.reason, t.decisions
        FROM projects p LEFT JOIN team_live_grants g
          ON p.id=g.project_id AND p.version=g.project_version
        LEFT JOIN team_versions t ON p.id=t.project_id
        WHERE p.id=? ORDER BY t.version DESC
    """
    rows = db.execute(query if include_history else query + " LIMIT 1", (pid,)).fetchall()
    if not rows:
        raise Missing(tr("Unknown project.", "프로젝트를 찾을 수 없습니다."))
    items = [dict(version=v, policy=json.loads(p), members=json.loads(m), reason=r,
                  decisions=json.loads(d)) for _, _, v, p, m, r, d in rows if v is not None]
    if include_history or not items:
        items.append(dict(version=1, policy=dynamic.validate_policy({}), members={},
                          reason=tr("Initial team", "초기 팀"), decisions=[]))
    result = dict(items[0], project_version=rows[0][0], live_authorized=rows[0][1] is not None)
    if include_history:
        result["history"] = items
    return result


def history(db, pid):
    return snapshot(db, pid, include_history=True)


def _lock(db):
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")


def _checked(db, pid, version):
    project_version, design = _project(db, pid)
    current, policy, team = _current(db, pid)
    if type(version) is not int or version != current:
        raise Conflict(tr("Team version changed. Reload the current team.", "팀 버전이 변경되었습니다. 현재 팀을 다시 불러오세요."))
    return project_version, design, policy, team


def _save(db, pid, version, policy, team, reason, decisions):
    db.execute("INSERT INTO team_versions VALUES (?,?,?,?,?,?)",
               (pid, version + 1, json.dumps(policy), json.dumps(team), reason, json.dumps(decisions)))


def _eligible(design, policy, agent, role):
    return (role in policy["roles"] and agent == dynamic.agent_id(role)
            and not any(agent in design.get(k, {}) for k in ("agents", "channels", "groups"))
            and not dynamic.equivalent(design, role))


def _reset(db, pid):
    db.execute("DELETE FROM team_evidence WHERE project_id=?", (pid,))
    db.execute("DELETE FROM team_live_grants WHERE project_id=?", (pid,))


def invalidate(db, pid):
    """Pause grants in the same transaction that replaces the owner design."""
    _lock(db)
    version, policy, team = _current(db, pid)
    # Even a previously disabled policy must reject an enable request
    # prepared against the old project.
    if policy["enabled"]:
        policy["paused"] = True
    reason = tr("Project changed. Review policy before resuming.",
                "프로젝트가 변경되었습니다. 재개하기 전에 정책을 확인하세요.")
    _save(db, pid, version, policy, team, reason, [])
    _reset(db, pid)


def set_policy(db, pid, version, policy, *, live=False):
    _lock(db)
    project_version, design, _, team = _checked(db, pid, version)
    policy = dynamic.validate_policy(policy, design)
    # Revoking a role also removes it from the overlay. Pausing retains the
    # roster and prevents further automatic changes until the owner resumes.
    kept = {a: r for a, r in team.items() if _eligible(design, policy, a, r)}
    decisions = _changes(design, team, kept, tr("Owner changed permitted roles", "소유자가 허용 역할을 변경했습니다."))
    _save(db, pid, version, policy, kept, tr("Owner updated policy", "소유자가 정책을 변경했습니다."), decisions)
    _reset(db, pid)
    if live is True and policy["enabled"] and not policy["paused"]:
        db.execute("INSERT INTO team_live_grants VALUES (?,?)", (pid, project_version))
    return history(db, pid)


def _changes(design, before, after, reason):
    return [dict(actor="owner", action="restore" if a in after else "retire",
                 agent=a, role=(before | after)[a], reason=reason, before=sorted(design["agents"] | before),
                 after=sorted(design["agents"] | after), budget={"tokens": 0},
                 runtime=tr("design only", "설계에만 적용"))
            for a in sorted(before.keys() ^ after.keys())]


def restore(db, pid, version, target):
    _lock(db)
    _, design, policy, team = _checked(db, pid, version)
    if type(target) is not int or not 1 <= target <= version:
        raise Missing(tr("Unknown team version.", "팀 버전을 찾을 수 없습니다."))
    restored = {} if target == 1 else json.loads(db.execute(
        "SELECT members FROM team_versions WHERE project_id=? AND version=?",
        (pid, target)).fetchone()[0])
    if any(not _eligible(design, policy, a, r) for a, r in restored.items()):
        raise Conflict(tr("Current roles or owner design conflict with this team.", "현재 허용 역할 또는 소유자의 설계와 충돌하는 팀입니다."))
    reason = tr(f"Owner restored team version {target}", f"소유자가 팀 버전 {target}을 복원했습니다.")
    _save(db, pid, version, policy, restored, reason, _changes(design, team, restored, reason))
    _reset(db, pid)
    return history(db, pid)


def _sample(rows):
    # Missing evidence is never counted as zero cost or successful work.
    quality = [r.get("quality") for r in rows]
    tokens = [r.get("tokens") for r in rows]
    if (any(type(v) not in (int, float) or not 0 <= v <= 100 for v in quality)
            or any(type(v) is not int or v < 0 for v in tokens)):
        return None
    return [sum(quality), len(rows), sum(tokens)]


def _evaluate(design, policy, team, stats, observations):
    criteria = policy["criteria"]
    decisions = []
    for role in sorted(policy["roles"]):
        agent = dynamic.agent_id(role)
        if not _eligible(design, policy, agent, role):
            continue
        rows = [r for r in observations if r.get("role") == role and r.get("agent") == agent]
        state = stats.setdefault(role, {"idle": 0, "samples": []})
        before = sorted(design["agents"] | team)
        if rows:
            state["idle"] = 0
            samples = state["samples"]
            samples.append(_sample(rows))
            del samples[:-criteria["demand"]]
            if agent in team or len(samples) < criteria["demand"] or None in samples:
                continue
            quality = sum(s[0] for s in samples) / sum(s[1] for s in samples)
            cost = max(s[2] for s in samples)
            if quality < criteria["quality"] or cost > criteria["cost"]:
                continue
            team[agent] = role
            action = "promote"
            reason = tr(f"Demand in {len(samples)} runs, quality {quality:g}%, peak cost {cost} tokens",
                        f"실행 {len(samples)}회 수요, 품질 {quality:g}%, 최대 비용 {cost}토큰")
        else:
            state["idle"] += 1
            if state["idle"] < criteria["inactivity"]:
                continue
            del stats[role]
            if agent not in team:
                continue
            del team[agent]
            action = "retire"
            reason = tr(f"No demand for {state['idle']} consecutive runs",
                        f"연속 {state['idle']}회 실행 동안 수요 없음")
        decisions.append(dict(actor="controller", action=action, role=role, agent=agent,
                              reason=reason, before=before, after=sorted(design["agents"] | team),
                              budget={"tokens": 0}, runtime=tr("design only", "설계에만 적용")))
    return decisions


def finish(db, pid, version, run_id, observations, *, project_version=None):
    """Apply trusted completed-run evidence exactly once. Never call for previews."""
    _lock(db)
    if not isinstance(run_id, str) or not run_id:
        raise ValueError(tr("A run ID is required.", "실행 ID가 필요합니다."))
    prior = db.execute("SELECT decisions FROM team_runs WHERE project_id=? AND run_id=?",
                       (pid, run_id)).fetchone()
    if prior:
        return json.loads(prior[0])
    saved, design, policy, team = _checked(db, pid, version)
    if project_version is not None and saved != project_version:
        raise Conflict(tr("Project version changed.", "프로젝트 버전이 변경되었습니다."))
    if not policy["enabled"] or policy["paused"] or not policy["persistent"]:
        return []
    row = db.execute("SELECT stats FROM team_evidence WHERE project_id=? AND project_version=?",
                     (pid, saved)).fetchone()
    stats = json.loads(row[0]) if row else {}
    decisions = _evaluate(design, policy, team, stats, observations)
    if decisions:
        _save(db, pid, version, policy, team, tr(f"Run {run_id}", f"실행 {run_id}"), decisions)
    db.execute("INSERT OR REPLACE INTO team_evidence VALUES (?,?,?)",
               (pid, saved, json.dumps(stats)))
    db.execute("INSERT INTO team_runs VALUES (?,?,?)", (pid, run_id, json.dumps(decisions)))
    return decisions
