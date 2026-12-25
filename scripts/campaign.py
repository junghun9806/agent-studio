"""Per-task review limits, independent from elapsed time and token accounting."""
from backend.git_cycle import require
from backend.quality import MAX_TOKENS


def limits(tasks, rounds_per_task, seconds, tokens, *, number=1, offset=0):
    values = (tasks, rounds_per_task, seconds, tokens, number, offset)
    require(all(type(v) is int for v in values) and 1 <= number <= tasks <= 50
            and 1 <= rounds_per_task <= 50 and 1 <= seconds <= 86400
            and 1 <= tokens <= MAX_TOKENS and 0 <= offset,
            "Check task, round, time and token limits.", "과제, 회차, 시간과 토큰 한도를 확인하세요.")
    return dict(max_tasks=tasks, task_number=number, rounds_per_task=rounds_per_task,
                offset=offset, max_seconds=seconds, max_tokens=tokens)


def ceiling(budget):
    if "rounds_per_task" in budget:
        return budget["rounds_per_task"]
    return budget["max_rounds"] - budget["offset"]


def another_task(budget, job):
    if "max_tasks" in budget:
        return budget["task_number"] < budget["max_tasks"]
    return job["round"] < ceiling(budget)


def advance(budget, job):
    if (not another_task(budget, job) or job.get("missing_usage")
            or job.get("elapsed",0) >= budget.get("max_seconds",float("inf"))
            or job.get("tokens_used",0) >= budget.get("max_tokens",float("inf"))):
        return None
    child = dict(budget, offset=budget["offset"] + job["round"])
    if "max_tasks" in child:
        child["task_number"] += 1
    return child


def progress(job):
    b = job.get("roadmap_budget", {})
    if "max_tasks" not in b:
        return {}
    return dict(task_number=b["task_number"], max_tasks=b["max_tasks"],
                task_round=job["round"], rounds_per_task=b["rounds_per_task"])


def migrate(rt, job, tasks, rounds_per_task):
    """Count previous tasks once, following repair links without counting retries."""
    b = job.get("roadmap_budget")
    require(b and job["status"] in ("succeeded","failed","stopped")
            and not job.get("continued_by") and not job.get("automatic_next")
            and not job.get("missing_usage") and job["round"] <= rounds_per_task
            and job["loop"]["max_rounds"] <= rounds_per_task,
            "Select the last inactive job and preserve its allocation.",
            "마지막 실행이 끝난 작업을 선택하고 기존 배정 회차를 유지하세요.")
    current, seen = job, set()
    number = b.get("task_number")
    count = 1
    while number is None and current["roadmap_budget"]["offset"]:
        repair = current.get("resumed_from")
        key = repair or current.get("automatic_from")
        require(key and key not in seen, "Broken task history.", "과제 이력이 끊겼습니다.")
        seen.add(key)
        prior = rt.job(key)
        incoming = "continued_by" if repair else "automatic_next"
        require(prior.get(incoming) == current["id"] and
                prior["roadmap_budget"]["offset"] + (0 if repair else prior["round"])
                == current["roadmap_budget"]["offset"] and
                all(prior[k] == current[k] for k in ("project_id","version","path")),
                "Inconsistent task history.", "과제 이력이 일치하지 않습니다.")
        count += int(not repair)
        current = prior
    return limits(tasks, rounds_per_task, b["max_seconds"], b["max_tokens"],
                  number=number or count, offset=b["offset"])
