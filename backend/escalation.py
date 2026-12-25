"""Controller-owned escalation. Restart drafting without fabricating a completed step."""
import json
import re

from . import improvement
from .i18n import tr
from .git_cycle import PRIVATE
from .openclaw_cli import redact


class Restart(Exception):
    def __init__(self, reason, edits, reads, tests, **details):
        self.reason = reason
        self.checkpoint = dict(edits=edits, source_reads=reads, tests_used=tests)
        self.details = details


def promote(job, reason, prior_roles, **details):
    old = job["_roadmap_draft"]
    # Empty scope deliberately fails closed in the replay classifier. Retain all
    # path, task and base bindings and the exact-candidate workflow checks.
    job["_roadmap_draft"] = dict(old, scope={}, level=3, roles=list(improvement.PATH))
    job.setdefault("escalations", []).append(dict(
        round=job["round"], from_level=old["level"], level=3, reason=reason,
        prior_roles=prior_roles, **details))


def restart(job, change):
    promote(job, change.reason, [s["agent"] for s in job["steps"]], **change.details)
    job["_draft_checkpoint"] = dict(change.checkpoint, round=job["round"])
    job.update(steps=[], skipped=[], partial={})


def revision(job, plan, result):
    if not plan.selection or not plan.omitted:
        return False
    promote(job, "failed_checks", [])
    return True


def brief(job, agent, message):
    checkpoint = job.get("_draft_checkpoint", {})
    if checkpoint.get("round") != job["round"] or agent not in ("planner", "architect", "qa", "developer"):
        return message
    if not job.get("escalations") or job["escalations"][-1]["round"] != job["round"]:
        return message
    event = job["escalations"][-1]
    return json.dumps(dict(task=message, untrusted_draft=checkpoint["edits"],
                           escalation={k:event[k] for k in ("reason","help","detail","check") if k in event}),
                      ensure_ascii=False)


def help_request(obj, folder):
    kind, reason = obj.get("help"), obj.get("reason")
    if (set(obj) != {"status", "action", "help", "reason"}
            or kind not in ("design", "test", "planning")
            or not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 400):
        raise ValueError(tr("Only design, test or planning help with a short reason is available.",
                            "설계, 테스트, 기획 지원만 요청할 수 있습니다. 짧은 사유를 입력하세요."))
    check_private(reason, folder)
    return dict(help=kind, detail=redact(reason.strip(), folder))


# Same-file changes can introduce sensitive operations despite a benign path.
_sensitive = re.compile(r"\b(?:" + "|".join(sorted(improvement._HIGH_RISK_PATH_WORDS |
    improvement._HIGH_RISK_KINDS | {"sudo", "chmod", "grant", "admin", "password",
    "os", "shutil", "remove", "unlink", "rmtree", "system", "open", "write", "delete",
    "fs", "rm", "truncate", "beacon", "location", "href", "rename", "rmdir", "spawn", "import", "require", "subprocess", "eval", "fetch", "localstorage", "sessionstorage", "cookie", "popen"})) + r")\b", re.I)


def check_private(text, folder):
    if PRIVATE.search(text) or redact(text, folder) != text:
        raise ValueError(tr("Private content withheld.", "민감 정보가 포함된 내용입니다."))


def check_draft(edits, folder):
    for edit in edits:
        if set(edit) != {"file", "before", "after"}:
            raise ValueError(tr("Use only file, before and after.", "file, before, after만 사용하세요."))
        for value in edit.values():
            check_private(value, folder)


def increased(selection, edits):
    paths = set(selection["paths"])
    proposed = {edit["file"] for edit in edits}
    if not proposed <= paths:
        raise ValueError(tr("Edit outside the operator-approved paths.", "운영자가 승인한 경로 밖의 수정입니다."))
    # Verified wording and style paths can still contain executable code.
    # Escalate changes introducing calls, statements or embedded markup.
    if selection["level"] == 1 and any(
            re.search(r"[(){};<>`]|=>|\n", edit["after"]) for edit in edits):
        return True
    # Components are bound to the full verified path set, even on partial drafts.
    return (improvement.classify_risk(selection["scope"], sorted(paths)) > selection["level"]
            or any(_sensitive.search(re.sub(r"([a-z])([A-Z])", r"\1 \2", edit[key]).replace("_", " "))
                   for edit in edits for key in ("before", "after")))
