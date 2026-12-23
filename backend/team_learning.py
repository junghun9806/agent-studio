"""Controller-owned checks. Agent proposals may only select predefined IDs."""
import json

from .designer import parse
from .git_cycle import require

FILES = ("backend/team_checks.json", "backend/test_team_checks.json")
CHECKS = {
    "stable_layout": "Check that unrelated cards retain their position after a local interaction.",
    "stable_membership": "Check memberships and routing of untouched agents.",
    "cycle_owner": "When folding groups, test a cycle root owning a card, its hidden endpoint and expansion.",
    "zoom_drag": "When dragging, test 24 CSS pixels at 2x zoom against 12 model units and unrelated cards.",
    "undo_membership": "When editing membership, undo and verify the original memberships and connections.",
    "clipboard_isolation": "When copying cards, switch projects and verify the clipboard cannot leak across them.",
}
TARGETS = {"improve.1": ("2", ["cycle_owner","zoom_drag"]),
           "improve.2": ("3", ["undo_membership","clipboard_isolation"])}


def read(files):
    rules, cases = (parse(files[path].encode()) for path in FILES)
    require(set(rules)=={"2","3"} and set(cases)=={"2.1","3.1"},
            "Invalid check sections.", "검사 단계 오류")
    for section, base in (("2","stable_layout"),("3","stable_membership")):
        ids = rules[section]
        allowed = {base}
        for target, extra in TARGETS.values():
            if target == section:
                allowed.update(extra)
        require(isinstance(ids,list) and all(isinstance(i,str) and i in allowed for i in ids)
                and len(ids)==len(set(ids)) and base in ids and cases[section+".1"]==ids,
                "Check IDs and regression expectations must agree.", "검사 항목과 회귀 검사 예시를 확인하세요.")
    return rules


def validate_change(task, before, after):
    require(task in TARGETS and set(after)==set(FILES),
            "Edit only the checklist and its regression cases.", "목록과 회귀 검사 예시만 수정하세요.")
    expected = read(before)
    section, additions = TARGETS[task]
    expected[section].extend(additions)
    require(read(after)==expected, "Append the assigned checks in order, keeping other checks intact.",
            "기존 검사를 유지하고 지정한 항목을 순서대로 추가하세요.")


def assessment(job, queue):
    """Derive a local proposal without copying review text, source, or credentials."""
    task = json.loads(job["input"])["task"]
    reviews = job.get("reviews",[])
    repeated = [r["round"] for r in reviews if r.get("reason")=="repeated_objection"]
    proposal = None
    if repeated:
        proposal = next((key for key,(section,_) in TARGETS.items()
                         if key in queue and task.split(".")[0]==section),None)
    return dict(task=task, repeated_rounds=repeated, proposal=proposal,
                review_count=len(reviews), revision_requests_from=[k for k in ("qc","reviewer")
                    if any((r.get("votes") or {}).get(k)=="revise" for r in reviews)],
                action=("review_new_category" if repeated and not proposal else
                        "queue_after_sync" if proposal else "continue_product"))
