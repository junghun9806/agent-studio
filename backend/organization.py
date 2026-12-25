"""Read-only organization comparisons and a local unregister review ledger."""

from copy import deepcopy
import hashlib
import json

from . import designer
from .i18n import tr


def _memberships(design, agent):
    groups = design["groups"]
    direct = sorted(key for key, group in groups.items() if agent in group["agents"])
    inherited = set()
    for key in direct:
        parent = groups[key]["parent"]
        while parent and parent not in inherited:
            inherited.add(parent)
            parent = groups[parent]["parent"]
    return {
        "direct": direct,
        "ancestors": sorted(inherited),
        "membership_only": [key for key in direct if agent in groups[key].get("membership_only", [])],
        "access_groups": sorted(designer.agent_access_groups(groups, agent)),
    }


def _impact(design, agent):
    if not isinstance(agent, str) or agent not in design["agents"]:
        raise ValueError(tr("Unknown agent.", "알 수 없는 에이전트입니다."))
    resources = []
    for key in sorted(design["resources"]):
        mode, source, _ = designer.resolve_access(design, agent, key)
        if mode != "none":
            resources.append({"resource": key, "mode": mode, "source": source})
    return {
        "memberships": _memberships(design, agent)["direct"],
        "entries": sorted(key for key, group in design["groups"].items()
                          if group.get("entry_agent") == agent),
        "resources": resources,
        "routes": [{"source": edge["source"], "target": edge["target"]}
                   for edge in design["connections"] if agent in (edge["source"], edge["target"])],
    }


def preview(before, after, *, unregister=""):
    """Compare local drafts without normalizing either caller-owned object."""
    left = designer.validate(deepcopy(before))
    right = designer.validate(deepcopy(after))
    changes = designer.compare(left, right)
    for key in sorted(left["groups"].keys() & right["groups"].keys()):
        for field in ("entry_agent", "accepted_input", "expected_output"):
            old = left["groups"][key].get(field, "")
            new = right["groups"][key].get(field, "")
            if old != new:
                changes["structure"]["groups"]["modified"].append(
                    {"id": key, "field": field, "before": old, "after": new})
    memberships = []
    for agent in sorted(left["agents"].keys() | right["agents"].keys()):
        old, new = _memberships(left, agent), _memberships(right, agent)
        if old != new:
            memberships.append({"agent": agent, "before": old, "after": new})
    access = changes["resource_access_changed"]
    for item in memberships:
        agent = item["agent"]
        if agent not in left["agents"] or agent not in right["agents"]:
            continue
        for key in sorted(left["resources"].keys() & right["resources"].keys()):
            mode, source, _ = designer.resolve_access(left, agent, key)
            new_mode, new_source, _ = designer.resolve_access(right, agent, key)
            if mode == new_mode and source != new_source:
                access.append({"agent": agent, "resource": key,
                               "before": {"mode": mode, "source": source},
                               "after": {"mode": new_mode, "source": new_source}})
    return {
        "membership_changes": memberships,
        "group_changes": changes["structure"]["groups"],
        "access_changes": access,
        "routes": {"removed": changes["connections_removed"], "added": changes["connections_added"],
                   "changed": changes["connection_data_changed"]},
        "deleted": {key: _impact(left, key) for key in changes["structure"]["agents"]["removed"]},
        "external": _impact(left, unregister) if unregister != "" else None,
    }


def review(db, project_id, data=None):
    """Record only an explicit review of saved impact. Never contact OpenClaw."""
    db.execute("""CREATE TABLE IF NOT EXISTS unregister_reviews (
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
        version INTEGER NOT NULL, agent TEXT NOT NULL, impact TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""")
    row = db.execute("SELECT version, design FROM projects WHERE id=?", (project_id,)).fetchone()
    if row is None:
        return 404, {"error": tr("Project not found.", "프로젝트를 찾을 수 없습니다.")}

    def record(item):
        return dict(dict(item), impact=json.loads(item["impact"]), status="reviewed")

    if data is None:
        items = db.execute("SELECT * FROM unregister_reviews WHERE project_id=? ORDER BY rowid DESC",
                           (project_id,))
        return 200, {"records": [record(item) for item in items]}
    version = data.get("version")
    stale = 409, {"error": tr("Review the latest saved version.", "최신 저장 버전을 검토하세요.")}
    if type(version) is not int or version != row["version"]:
        return stale
    agent = data.get("agent")
    impact = _impact(designer.validate(json.loads(row["design"])), agent)
    payload = json.dumps([project_id, version, agent, impact], sort_keys=True)
    token = hashlib.sha256(payload.encode()).hexdigest()
    if "confirm" not in data:
        return 200, {"impact": impact, "confirm": token}
    if data["confirm"] != token:
        raise ValueError(tr("Confirm this exact review.", "해당 검토 내용을 확인하세요."))
    # Check the current version in the write itself and make retries idempotent.
    db.execute("""INSERT OR IGNORE INTO unregister_reviews(id,project_id,version,agent,impact)
                  SELECT ?,id,version,?,? FROM projects WHERE id=? AND version=?""",
               (token, agent, json.dumps(impact), project_id, version))
    saved = db.execute("""SELECT r.* FROM unregister_reviews r JOIN projects p
                          ON p.id=r.project_id AND p.version=r.version WHERE r.id=?""",
                       (token,)).fetchone()
    return stale if saved is None else (200, record(saved))
