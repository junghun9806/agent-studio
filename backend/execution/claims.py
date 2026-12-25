"""Opt-in annotations, kept separate from the structural execution stream.

Callers hold a write transaction for append. Only explicitly submitted fields
are stored. Locators are labels and are never opened or fetched.
"""

import json

from ..i18n import tr
from .schema import clean_id


SCHEMA = """
CREATE TABLE IF NOT EXISTS execution_claims (
    kind TEXT NOT NULL CHECK(kind IN ('simulation','job')),
    run_id TEXT NOT NULL,
    claim_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY(kind, run_id, claim_id),
    FOREIGN KEY(kind, run_id) REFERENCES execution_records(kind, id)
);
"""


class Conflict(ValueError):
    """The execution or its existing claims prevent an append."""


def requested(data):
    flag = data.get("trace_claims", False)
    if type(flag) is not bool:
        raise ValueError(tr("trace_claims must be a boolean.", "trace_claims는 불리언 값이어야 합니다."))
    return flag


def read(db, kind, identifier):
    if kind == "simulation":
        row = db.execute("SELECT details FROM runs LEFT JOIN run_details ON run_id=runs.id "
                         "WHERE runs.id=?", (identifier,)).fetchone()
    elif kind == "job":
        row = db.execute("SELECT record FROM openclaw_jobs WHERE id=?", (identifier,)).fetchone()
    else:
        return None
    if row is None:
        return None
    if json.loads(row[0] or "{}").get("trace_claims") is not True:
        return {"enabled": False, "claims": []}
    rows = db.execute("SELECT payload FROM execution_claims WHERE kind=? AND run_id=? ORDER BY rowid",
                      (kind, identifier))
    return {"enabled": True, "claims": [json.loads(item[0]) for item in rows]}


def _validate(data, known):
    if (not isinstance(data, dict) or data.keys() - {"kind", "id", "text", "refs", "locator", "seq"}
            or not clean_id(data.get("id"))
            or data.get("kind") not in ("claim", "source", "calculation", "inference")):
        raise ValueError(tr("Invalid claim fields, ID or kind.", "기록 필드, ID 또는 유형을 확인하세요."))
    for name, limit in (("text", 2000), ("locator", 512)):
        if name == "locator" and name not in data:
            continue
        value = data.get(name)
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError(tr(f"Enter 1–{limit} characters for {name}.",
                                f"{name}에 1~{limit}자를 입력하세요."))
    refs = data.get("refs")
    if not isinstance(refs, list) or len(refs) > 16:
        raise ValueError(tr("Provide a list of up to 16 references.", "참조 목록은 최대 16개까지 허용됩니다."))
    seen = set()
    for ref in refs:
        if (not isinstance(ref, dict) or set(ref) != {"id", "relation"}
                or not clean_id(ref["id"]) or ref["id"] not in known or ref["id"] in seen
                or ref["relation"] not in ("supports", "contradicts", "derived")):
            raise ValueError(tr("Use distinct, earlier references from this execution and valid relations.",
                                "같은 실행의 이전 기록을 중복 없이 참조하고 올바른 관계를 지정하세요."))
        seen.add(ref["id"])
    if data["id"] in known:
        raise Conflict(tr("Claim ID already exists.", "이미 사용한 기록 ID입니다."))
    if len(known) >= 200:
        raise Conflict(tr("This execution has reached 200 entries.", "이 실행은 기록 한도 200개에 도달했습니다."))


def append(db, kind, identifier, claim, *, agent=None):
    result = read(db, kind, identifier)
    if result is None:
        return None
    if not result["enabled"]:
        raise Conflict(tr("Claim tracing was disabled for this execution.", "이 실행에서는 주장 추적이 꺼져 있습니다."))
    _validate(claim, {item["id"] for item in result["claims"]})
    if "seq" in claim:
        seq = claim["seq"]
        if type(seq) is not int or not 0 < seq < 2**53 or not db.execute(
                "SELECT 1 FROM execution_events WHERE kind=? AND id=? AND seq=?",
                (kind, identifier, seq)).fetchone():
            raise ValueError(tr("Choose an event from this execution.", "이 실행에 속한 이벤트를 선택하세요."))
    entry = dict(claim, origin="manual")
    if agent is not None:
        if not clean_id(agent):
            raise ValueError(tr("Invalid agent ID.", "에이전트 ID를 확인하세요."))
        entry.update(origin="agent", agent=agent)
    db.execute("INSERT INTO execution_claims(kind,run_id,claim_id,payload) VALUES (?,?,?,?)",
               (kind, identifier, entry["id"], json.dumps(entry, ensure_ascii=False)))
    result["claims"].append(entry)
    return result
