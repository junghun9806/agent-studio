"""Construct execution v1 public objects from structural metadata only.

Callers must source IDs from identifier fields, never from content. The grammar
cannot distinguish ordinary words from valid agent names.
"""
import re


# Match the designer's agent ID grammar without loading the designer runtime.
_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,47}")
_CREDENTIAL = re.compile(
    r"(?:^|[-_])(?:sk[-_]|gh[pousr]_|github_pat_|xox[baprs]-|glpat-|"
    r"akia[a-z0-9]{16}|asia[a-z0-9]{16}|aiza[a-z0-9_-]{20}|"
    r"(?:api[-_]?key|access[-_]?token|client[-_]?secret|password|bearer)[-_])"
)
_TYPES = {"step", "handoff", "join", "leave", "status", "plan", "evidence"}
_BASES = {"observed", "planned", "simulated"}
_STATUSES = {
    "running", "stopping", "stopped", "failed", "succeeded", "blocked",
    "skipped", "completed", "working", "final", "direct", "skill", "handoff",
    "confirmed", "unknown", "reuse", "register", "remove", "promote", "retire",
}
_MAX_SAFE_INTEGER = 2**53 - 1


def clean_id(value):
    if isinstance(value, str) and _ID.fullmatch(value) and not _CREDENTIAL.search(value):
        return value
    return None


def clean_status(value):
    return value if isinstance(value, str) and value in _STATUSES else "unknown"


def _ids(values):
    if not isinstance(values, list):
        return []
    return list(dict.fromkeys(value for value in values if clean_id(value)))


def clean_team(team):
    if not isinstance(team, dict) or not isinstance(team.get("agents"), list):
        return None
    agents = _ids(team["agents"])
    known = set(agents)
    groups = {}
    rows = team.get("groups")
    for row in rows if isinstance(rows, list) else ():
        if not isinstance(row, dict):
            continue
        key = clean_id(row.get("id"))
        if key and key not in groups:
            groups[key] = {
                "id": key,
                "parent": clean_id(row.get("parent")),
                "agents": [a for a in _ids(row.get("agents")) if a in known],
            }

    # Break broken ancestry in legacy records without recursing on deep trees.
    checked = set()
    for key in groups:
        path = set()
        while key not in checked:
            path.add(key)
            parent = groups[key]["parent"]
            if parent not in groups or parent in path:
                groups[key]["parent"] = None
                break
            key = parent
        checked.update(path)
    return {"agents": agents, "groups": list(groups.values())}


def clean_event(event):
    """Leave sequencing, deduplication and earlier-reference checks to the store."""
    if not isinstance(event, dict):
        return None
    kind, basis = event.get("type"), event.get("basis")
    if not isinstance(kind, str) or kind not in _TYPES:
        return None
    if not isinstance(basis, str) or basis not in _BASES:
        return None
    result = {"type": kind, "basis": basis}
    for field in ("agent", "source", "target", "group", "skill"):
        value = clean_id(event.get(field))
        if value:
            result[field] = value
    if kind in ("join", "leave") and "agent" not in result:
        return None
    if kind == "handoff" and ("source" not in result or "target" not in result):
        return None
    if "status" in event:
        result["status"] = clean_status(event["status"])
    for field in ("tokens", "duration_ms", "round"):
        value = event.get(field)
        if type(value) is int and 0 <= value <= _MAX_SAFE_INTEGER:
            result[field] = value
    ref = event.get("ref")
    if kind == "evidence" and type(ref) is int and 0 < ref <= _MAX_SAFE_INTEGER:
        result["ref"] = ref
    return result
