"""Read-only draft statistics. No result is a publication or routing decision."""
from collections import defaultdict
import json
import math
from statistics import mean

from .improvement import PATH

REVIEW_REASONS = {
    "passed", "retry", "missing_independent_reviews", "author_required", "round_limit",
    "invalid_report", "time_limit", "token_limit", "usage_unavailable", "pause_condition",
    "missing_repair_plan", "condition_unmet", "repeated_objection", "no_progress",
    "clarified_objection",
}


def begin(job, packet):
    """After packet verification, retain one identity across cumulative checkpoints."""
    if "_team_run" not in job:
        selection = job.get("_roadmap_draft")
        # A pre-report checkpoint has no reliable resume count or original team.
        legacy = bool(job.get("resumed_from"))
        level = selection["level"] if selection else 3
        job["_team_run"] = dict(root=job["id"], task=packet["task"], base=packet["base"],
                                initial=None if legacy else level,
                                roles=[], resumes=None if legacy else 0)


def resume(run):
    count = run["resumes"]
    return dict(run, roles=list(run["roles"]), resumes=None if count is None else count + 1)


def _number(value, *, seconds=False):
    if type(value) is int and value >= 0:
        return value
    if seconds and type(value) is float and math.isfinite(value) and value >= 0:
        return value


def _review(event):
    votes = event.get("votes", {})
    decision = event.get("decision")
    reason = event.get("reason")
    return dict(round=_number(event.get("round")),
                reason=reason if reason in REVIEW_REASONS else None,
                decision=decision if decision in ("revise", "author_review", "needs_author") else None,
                votes={role: votes[role] for role in ("reviewer", "qc")
                       if votes.get(role) in ("pass", "revise", "needs_author")})


def _review_outcome(job, reviews, current_round):
    """Only a terminal decision with both votes measures an observed review outcome."""
    if job.get("status") != "succeeded" or not reviews or not current_round:
        return None
    last = reviews[-1]
    if last["round"] != current_round or len(last["votes"]) != 2:
        return None
    if last["reason"] in ("time_limit", "token_limit", "usage_unavailable"):
        return None
    if last["decision"] == "needs_author":
        return False
    if last["decision"] == "author_review" and job.get("stop_reason") == "passed":
        return all(vote == "pass" for vote in last["votes"].values())


def summarize(job):
    """Read a single checkpoint. A retry is a new review round, separate from a resume."""
    run = job.get("_team_run", {})
    events = job.get("escalations", [])
    selection = job.get("_roadmap_draft") or {}
    initial = (events[0].get("from_level") if events else
               run.get("initial", selection.get("level")))
    levels = [n for n in [initial, selection.get("level"), *(event.get("level") for event in events)]
              if type(n) is int and 1 <= n <= 3]
    reasons = [e["reason"] for e in events
               if e.get("reason") in ("developer_request", "increased_risk", "failed_checks", "manual_revision")]
    roles = set(run.get("roles", []))
    for event in events:
        roles.update(event.get("prior_roles", []))
    if not job.get("seed_job"):
        for steps in [*job.get("rounds", []), job.get("steps", [])]:
            roles.update(step.get("agent") for step in steps)
    rounds = _number(job.get("round"))
    reviews = [_review(event) for event in job["reviews"]] if "reviews" in job else None
    return dict(initial_level=initial if type(initial) is int and initial in levels else None,
                highest_level=max(levels, default=None),
                escalation_reasons=reasons if run or "escalations" in job else None,
                actual_roles=[role for role in PATH if role in roles] if roles or run or "steps" in job else None,
                tokens=None if job.get("missing_usage") else _number(job.get("tokens_used")),
                elapsed_seconds=_number(job.get("elapsed"), seconds=True),
                retries=rounds - 1 if rounds else None, resumes=_number(run.get("resumes")),
                reviews=reviews, review_passed=_review_outcome(job, reviews, rounds))


def compare(jobs):
    """Newest first, same project, version, task and base. Count only the latest child per run."""
    seen = set()
    groups = defaultdict(list)
    for job in jobs:
        root = job["_team_run"]["root"]
        if root in seen:
            continue
        seen.add(root)
        row = summarize(job)
        if row["initial_level"] and row["review_passed"] is not None:
            groups[row["initial_level"]].append(row)

    def average(rows, field):
        if all(row[field] is not None for row in rows):
            return mean(row[field] for row in rows)

    stats = [dict(initial_level=level, runs=len(rows), pass_rate=average(rows, "review_passed"),
                  mean_tokens=average(rows, "tokens"), mean_seconds=average(rows, "elapsed_seconds"))
             for level, rows in sorted(groups.items())]
    # Suggest only an experiment when one level strictly improves costs at equal or
    # better review outcomes. Require replication and complete costs for every arm.
    pilot = None
    if len(stats) > 1 and all(s["runs"] >= 2 and s["mean_tokens"] is not None
                             and s["mean_seconds"] is not None for s in stats):
        for candidate in stats:
            if candidate["pass_rate"] and all(
                    candidate["pass_rate"] >= other["pass_rate"]
                    and candidate["mean_tokens"] < other["mean_tokens"]
                    and candidate["mean_seconds"] < other["mean_seconds"]
                    for other in stats if other is not candidate):
                pilot = candidate["initial_level"]
    return dict(by_initial_level=stats, advisory_pilot_level=pilot)


def report(db, key):
    """Return a projection without invoking runtime recovery or exposing agent text."""
    row = db.execute("SELECT record FROM openclaw_jobs WHERE id=?", (key,)).fetchone()
    if not row:
        return None
    job = json.loads(row[0])
    run = job.get("_team_run")
    if not run:
        return None
    records = db.execute("""
        SELECT record FROM openclaw_jobs
        WHERE json_extract(record, '$.project_id')=?
          AND json_extract(record, '$.version')=?
          AND json_extract(record, '$._team_run.task')=?
          AND json_extract(record, '$._team_run.base')=?
        ORDER BY rowid DESC LIMIT 100""",
        (job["project_id"], job["version"], run["task"], run["base"]))
    return dict(summary=summarize(job), comparison=compare(json.loads(record) for record, in records))
