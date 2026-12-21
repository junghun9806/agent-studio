"""Deterministic control flow for review loops. No model or storage dependency."""
from .i18n import tr
from operator import eq, ge, gt, le, lt, ne

OPS = {"eq": eq, "ne": ne, "gte": ge, "gt": gt, "lte": le, "lt": lt}


def validate_condition(node, metrics, depth=0):
    """Return the names of any user-defined boolean checks the judge must report."""
    if not isinstance(node, dict) or depth > 5:
        raise ValueError(tr("Use a JSON object with at most five levels of conditions.", "조건은 깊이 5 이하의 JSON 객체여야 합니다."))
    for key in ("all", "any"):
        if set(node) == {key}:
            children = node[key]
            if not isinstance(children, list) or not 1 <= len(children) <= 12:
                raise ValueError(tr("Each all or any group requires 1–12 conditions.", "all과 any에는 1–12개 조건이 필요합니다."))
            return set().union(*(validate_condition(c, metrics, depth+1) for c in children))
    if set(node) != {"field", "op", "value"}:
        raise ValueError(tr("Specify field, op and value for each condition.", "각 조건에 field, op, value를 지정하세요."))
    field, op, value = node["field"], node["op"], node["value"]
    if not isinstance(field, str) or not isinstance(op, str) or op not in OPS:
        raise ValueError(tr("Unsupported condition or operator.", "지원하지 않는 조건 또는 연산자입니다."))
    if field.startswith("check."):
        name = field[6:]
        if not (1 <= len(name) <= 48 and name.replace("_","").replace("-","").isalnum()
                and type(value) is bool and op in ("eq", "ne")):
            raise ValueError(tr("Use a named check with eq or ne and true or false.", "check 조건은 이름과 eq 또는 ne, true 또는 false를 사용하세요."))
        return {name}
    if field == "consensus":
        if op not in ("eq","ne") or type(value) is not bool:
            raise ValueError(tr("Use eq or ne and a boolean for consensus.", "consensus에는 eq 또는 ne와 참·거짓 값이 필요합니다."))
    elif (field not in ("round","issues","critical_errors","passes","reviewers")
          and not (field.startswith("score.") and field[6:] in metrics)) or type(value) is not int:
        raise ValueError(tr("Check the decision field and integer comparison value.", "판정 필드 이름과 정수 비교값을 확인하세요."))
    return set()


def matches(node, facts):
    if "all" in node:
        return all(matches(item, facts) for item in node["all"])
    if "any" in node:
        return any(matches(item, facts) for item in node["any"])
    return OPS[node["op"]](facts[node["field"]], node["value"])


def budget_reason(seconds_left, tokens_left, missing_usage=False):
    if seconds_left <= 0:
        return "time_limit"
    if tokens_left <= 0:
        return "token_limit"
    if missing_usage:
        return "usage_unavailable"


def transition(*, passed, pending, round_no, max_rounds, pause=None):
    """Shared boundary for a complete evaluation, including the final round."""
    if pause:
        return "pause", pause
    if passed and not pending:
        return "pass", "passed"
    if not pending:
        return "pause", "author_required"
    if round_no >= max_rounds:
        return "pause", "round_limit"
    return "retry", "retry"


def stalled(history, window, improved):
    """Check the last N comparisons using a project-specific improvement test."""
    return window>0 and len(history)>=window and not any(improved(r) for r in history[-window:])


def repeated(history, issues, limit):
    return limit>0 and any(1+sum(issue in past for past in history)>=limit for issue in issues)


def evaluate(cfg, current, history, decision):
    votes = list(current["votes"].values())
    issues = current["issues"]
    facts = {"round":current["round"], "issues":len(issues),
             "critical_errors":current["critical_errors"], "reviewers":len(votes),
             "passes":votes.count("pass"), "consensus":bool(votes) and all(v=="pass" for v in votes)}
    facts.update({"score."+k:v for k,v in current["scores"].items()})
    facts.update({"check."+k:v for k,v in current.get("checks",{}).items()})
    condition_ok = "success_when" not in cfg or matches(cfg["success_when"],facts)
    should_pause = "pause_when" in cfg and matches(cfg["pause_when"],facts)
    current.update(condition_met=condition_ok, pause_met=should_pause)
    passed = (decision=="author_review" and not current["gap"] and not facts["critical_errors"]
              and not issues and not current["targets"] and (not votes or facts["consensus"]) and condition_ok)
    repair = bool(current["targets"] and current["feedback"].strip() and issues)
    pause = None
    if decision=="needs_author" or "needs_author" in votes:
        pause = "author_required"
    elif should_pause:
        pause = "pause_condition"
    elif not passed and not repair:
        pause = "missing_repair_plan" if condition_ok else "condition_unmet"
    action, reason = transition(passed=passed, pending=repair, round_no=current["round"],
                                max_rounds=cfg["max_rounds"], pause=pause)
    if action=="retry":
        repeats = cfg.get("repeat_limit",2)
        window = cfg.get("stall_rounds",2)
        if repeated([r["issues"] for r in history],issues,repeats):
            return "pause","repeated_objection"
        def improved(r):
            return (current["critical_errors"]<r["critical_errors"] or current["gap"]<r["gap"]
                    or len(issues)<len(r["issues"]))
        if stalled(history,window,improved):
            return "pause","no_progress"
    return action,reason
