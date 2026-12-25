"""Run one roadmap item through the Studio review and Git workflow."""
import argparse
from contextlib import closing
from copy import deepcopy
import fcntl
import json
import os
import sqlite3
import subprocess
import tempfile
import time

from backend import quality, roadmap, team_learning
from backend.runtime import Runtime, Problem
from backend.workflow import Workflow
from backend.git_cycle import require, sandbox
from backend.i18n import tr
from backend.improvement import ASTRA
from scripts import campaign
from scripts.improve import DATA, ROOT, Service, call, setup


def display(value):
    print(json.dumps(value, ensure_ascii=False, indent=2), flush=True)


def preview(spec):
    packet = spec["packet"]
    limits = roadmap.rules()
    display(dict(task=packet["task"], goal=tr(packet["goal"], spec["lines"][1][6:]),
                 base=packet["base"], remaining=len(spec["queue"]), upcoming=[t for t in spec["queue"] if t != packet["task"]][:4],
                 procedure=list(packet["procedure"]), files=list(packet["excerpts"]),
                 models={k:v["model"] for k,v in roadmap.team()["agents"].items()},
                 limits={k:limits[k] for k in ("max_rounds","max_tokens","max_seconds")}, paid=False))


def provision(db, cfg, replace=False):
    ref = {key:cfg[key] for key in ("project_id", "version")}
    status = call(db, "openclaw_status")
    require(status["installed"], "Install OpenClaw first.", "OpenClaw를 먼저 설치하세요.")
    dep = status["deployment"]
    if not dep or any(dep.get(k) != v for k,v in ref.items()):
        require(not dep or replace, "Another deployment exists. Stop it and use --deploy to switch.",
                "다른 배포가 있습니다. 중지 후 --deploy로 전환하세요.")
        status = call(db, "openclaw_deploy", **ref, model=ASTRA)
    require(status["authenticated"] is True,
            "Check account access with ./scripts/openclaw-operator.sh login-chatgpt",
            "./scripts/openclaw-operator.sh login-chatgpt 로 계정 연결을 확인하세요.")
    if not status["gateway"]["running"]:
        status = call(db, "openclaw_gateway", action="start")
    require(status["gateway"]["healthy"], "Gateway is unhealthy.", "Gateway 상태를 확인하세요.")


def latest(database, packet):
    # The job row is the durable submission receipt, even if the caller lost its reply.
    with closing(sqlite3.connect(database)) as conn:
        row = conn.execute("SELECT id FROM openclaw_jobs WHERE json_extract(record, '$.input') = ? "
                           "ORDER BY rowid DESC LIMIT 1", (json.dumps(packet, ensure_ascii=False),)).fetchone()
        return row[0] if row else None


def wait(db, job):
    last = None
    while True:
        summary = {k:job.get(k) for k in ("id","status","round","running_agents","tokens_used","stop_reason","error")}
        summary.update(campaign.progress(job))
        if job.get("loop", {}).get("final_answer") and job.get("logs"):
            summary["latest_event"] = job["logs"][-1]
        if summary != last:
            display(summary)
            last = summary
        if job["status"] not in ("running","stopping"):
            return job
        time.sleep(4)
        job = call(db, "openclaw_job", job_id=job["id"])


def preflight(packet):
    # Probe the actual isolated environment before starting a billable job.
    with tempfile.TemporaryDirectory() as tmp:
        cmd, env = sandbox(tmp, browser="browser_checks" in packet)
        probe = "python3 -c 'import sqlite3' && git --version"
        if any(p.startswith("frontend/") for p in packet["excerpts"]):
            probe += " && node --experimental-default-type=module -e 'void 0'"
        if roadmap.NAV_TEST in packet["excerpts"]:
            probe += """ && NODE_PATH=/usr/share/nodejs node -e 'require("jsdom")'"""
        if "browser_checks" in packet:
            probe += """ && python3 -c 'from playwright.sync_api import sync_playwright; p=sync_playwright().start(); b=p.chromium.launch(); b.close(); p.stop()'"""
        test = subprocess.run(cmd+["/bin/sh", "-ec", probe], env=env, timeout=20,
                              stdout=subprocess.DEVNULL)
        require(test.returncode == 0, "Sandbox preflight failed. No model call submitted.",
                "격리 환경 사전 점검 실패. 모델을 호출하지 않았습니다.")


def launch(db, cfg, spec, retry):
    packet = spec["packet"]
    with (DATA/"roadmap.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        prior = latest(DATA/"studio.sqlite3", packet)
        if prior:
            job = call(db, "openclaw_job", job_id=prior)
            require(job["project_id"] == cfg["project_id"], "Use the original project language.",
                    "원래 프로젝트의 언어로 실행하세요.")
            if not retry:
                return job
            require(job["status"] in ("succeeded","failed","stopped") and not job.get("approved"),
                    "Check the active or approved job.", "진행 중이거나 승인된 작업을 확인하세요.")
        require(not retry or prior, "No previous attempt.", "이전 시도가 없습니다.")
        preflight(packet)
        provision(db, cfg)
        return call(db, "openclaw_review_loop", **roadmap.task_config(cfg,packet), mode="parallel", stream=False,
                    input=json.dumps(packet, ensure_ascii=False), seed_job="")


def configure(db):
    rules = roadmap.rules()
    return setup(db, roadmap.team(), rules, previous_rules=dict(rules, max_tokens=80_000))


def extend(db, cfg, job_id, run):
    job = call(db, "openclaw_job", job_id=job_id)
    packet = json.loads(job["input"])
    spec = roadmap.plan(ROOT, packet["task"], packet["base"])
    limit = cfg["loop"]["max_tokens"]
    require(job.get("status") == "succeeded" and job.get("stop_reason") == "token_limit"
            and job.get("mode") == "parallel" and packet == spec["packet"]
            and job["loop"]["max_tokens"] < limit and job["tokens_used"] < limit
            and all(job[k] == cfg[k] for k in ("project_id","version","path"))
            and dict(job["loop"], max_tokens=limit) == cfg["loop"],
            "Expected a compatible token-limited roadmap job.", "토큰 한도로 멈춘 호환 로드맵 작업이 필요합니다.")
    if not run:
        display(dict(task=packet["task"], job=job_id, completed=[s["agent"] for s in job["steps"]],
                     tokens_used=job["tokens_used"], max_tokens=limit, remaining=limit-job["tokens_used"],
                     continued_by=job.get("continued_by"), paid=False))
        return None
    if job.get("continued_by"):
        child = call(db, "openclaw_job", job_id=job["continued_by"])
    else:
        preflight(packet)
        provision(db, cfg)
        child = call(db, "openclaw_continue", job_id=job_id, limits={"max_tokens":limit}, note="", targets=[])
    return spec, child


def legacy_steps(db, job):
    """Trace unchanged pre-protocol records back to the linked parent that produced them."""
    steps = [s for s in job["steps"] if "status" not in s and s["agent"] in ("planner","architect","qa")]
    seen = set()
    while steps and json.loads(job["input"]).get("protocol"):
        parent_id = job.get("resumed_from")
        if not parent_id or parent_id in seen:
            return []
        seen.add(parent_id)
        parent = call(db, "openclaw_job", job_id=parent_id)
        if (parent.get("continued_by") != job["id"] or
                any(parent[k] != job[k] for k in ("project_id","version","path","deployment"))):
            return []
        steps = [s for s in steps if s in parent["steps"]]
        job = parent
    return steps


def carry_limits(loop, job):
    """Keep previously granted limits while validating all other policy fields."""
    if job.get("resumed_from") or job.get("roadmap_budget"):
        for key, cap in (("max_seconds",86400),("max_rounds",50),("max_tokens",quality.MAX_TOKENS)):
            value = job["loop"][key]
            minimum = 1 if key == "max_rounds" and job.get("roadmap_budget") else loop[key]
            if type(value) is int and minimum <= value <= cap:
                loop[key] = value
    return loop


def repair_checkpoint(root, cfg, job, *, resume=False, minutes=None, db=None, rounds=None, recheck=False, recheck_note=None, tokens=None):
    """Revalidate a stopped proposal and start a fresh developer round on current main."""
    if tokens is not None:
        budget = job.get("roadmap_budget",{})
        require(resume and job["status"]=="succeeded" and job.get("stop_reason")=="token_limit"
                and job["reviews"] and job["reviews"][-1].get("reason")=="token_limit"
                and job["reviews"][-1].get("round")==job["round"]
                and budget and budget["max_tokens"]==job["loop"]["max_tokens"]
                and type(tokens) is int and max(budget["max_tokens"],job["tokens_used"])<tokens<=quality.MAX_TOKENS
                and job["round"]<=campaign.ceiling(budget),
                "Check the interrupted campaign and new token limit.", "중단된 자동 작업과 새 토큰 한도를 확인하세요.")
        job = dict(job,status="stopped",stop_reason=None,reviews=job["reviews"][:-1],
                   roadmap_budget=dict(budget,max_tokens=tokens),loop=dict(job["loop"],max_tokens=tokens))
    previous = json.loads(job["input"])
    old = roadmap.plan(root, previous["task"], previous["base"])
    spec = roadmap.plan(root, previous["task"])
    packet = spec["packet"]
    prior_cfg = carry_limits(roadmap.task_config(cfg,previous)["loop"], job)
    limit = prior_cfg["max_tokens"]
    expected = dict(job["loop"], max_tokens=limit)
    saved = job.get("roadmap_budget", {})
    if saved and not resume and job.get("stop_reason") == "round_limit":
        ceiling = min(campaign.ceiling(saved), (job["round"]//5+1)*5)
        rounds = ceiling if rounds is None else rounds
        require(rounds <= ceiling, "Stop at the next five-round checkpoint.", "다음 5차 간격 점검 한도를 확인하세요.")
    extra_round = rounds is not None
    if extra_round:
        require(not resume and job["status"] == "succeeded" and job.get("stop_reason") == "round_limit"
                and job["round"] == job["loop"]["max_rounds"] and type(rounds) is int
                and job["round"] < rounds <= 50,
                "Use a higher total round limit (up to 50) after a round stop.",
                "회차 한도에 도달한 작업에 더 큰 총회차를 지정하세요(최대 50).")
    eligible = (job["status"] in ("failed","stopped") if resume else
                job["status"] == "succeeded" and job.get("stop_reason") in
                ("token_limit","author_required","repeated_objection") and job["round"] < job["loop"]["max_rounds"])
    require(job["mode"] == "parallel" and (eligible or extra_round)
            and not job.get("continued_by") and not job.get("approved")
            and all(job.get(k) == cfg[k] for k in ("project_id","version","path"))
            and job["loop"]["max_tokens"] <= limit
            and expected in (cfg["loop"], prior_cfg)
            and previous == old["packet"],
            "Check the stopped review and its budget.", "중단된 검토와 남은 예산을 확인하세요.")
    subprocess.run(["git","--no-replace-objects","merge-base","--is-ancestor",previous["base"],packet["base"]],
                   cwd=root, check=True)
    require(old["docs"] == spec["docs"] and all(spec["sources"].get(k) == v for k,v in old["sources"].items())
            and all(packet[k] == v for k,v in previous.items() if k not in ("base","excerpts")),
            "Reviewed files or requirements changed. Start a new review.",
            "검토 대상 파일 또는 요구사항이 변경되었습니다. 새 검토가 필요합니다.")
    graph = Workflow(roadmap.team(), job["path"], job["mode"], job["steps"])
    if resume:
        from backend.agent_turn import validate
        checkpoint = deepcopy(job)
        checkpoint.update(input=json.dumps(packet,ensure_ascii=False),loop=carry_limits(roadmap.task_config(cfg,packet)["loop"], job))
        if "rounds_per_task" in saved:
            checkpoint["loop"]["max_rounds"] = campaign.ceiling(saved)
        seconds = job["loop"]["max_seconds"] if minutes is None else minutes*60
        require(job["loop"]["max_seconds"] <= seconds <= 86400 and seconds > job["elapsed"]
                and limit > job["tokens_used"] and not job.get("missing_usage"),
                "Check remaining time and tokens.", "남은 시간과 토큰을 확인하세요.")
        checkpoint["loop"]["max_seconds"] = seconds
        if saved:
            checkpoint["roadmap_budget"]["max_seconds"] = seconds
        inherited = legacy_steps(db,job)
        for step in job["steps"]:
            require(step.get("status") == "final" or step in inherited,
                    "Cannot reuse unconfirmed work.", "확인되지 않은 결과는 재사용할 수 없습니다.")
            validate(step["agent"],quality.read_output(step),roadmap.with_reads(spec,step),job,[])
        return spec, checkpoint
    require(all(k in graph.done for k in ("developer","reviewer","qc")),
            "Complete both reviews first.", "먼저 두 검토를 완료하세요.")
    reports = {key:quality.read_output(graph.done[key]) for key in ("reviewer","qc")}
    require(any(r.get("verdict") in ("needs_author","revise") for r in reports.values()),
            "No review objections to repair.", "수정할 검토 의견이 없습니다.")
    feedback = ("Address the prior reviews using the current checkbox and supplied test harness. "
                "Keep valid prior edits. Return the full replacement set against current sources. "
                "Report unresolved human decisions. Prior review data: " +
                json.dumps(reports,ensure_ascii=False)[:2400])
    data = dict(limits={"max_tokens":limit})
    if saved:
        require(saved["max_tokens"] >= limit and saved["max_seconds"] >= job["loop"]["max_seconds"],
                "Check saved review limits.", "저장된 검토 한도를 확인하세요.")
        data["limits"].update(max_tokens=saved["max_tokens"],max_seconds=saved["max_seconds"])
    budget_stop = job["stop_reason"] == "token_limit"
    targets = ["developer"]
    if extra_round:
        last = job["reviews"][-1]
        require(last.get("reason") == "round_limit" and last.get("round") == job["round"]
                and last.get("targets") and last.get("feedback","").strip()
                and all(r.get("verdict") in ("pass","revise") for r in reports.values()),
                "A concrete revision request is required.", "구체적인 수정 요청이 필요합니다.")
        targets, feedback = last["targets"], last["feedback"]
        data["limits"]["max_rounds"] = rounds
    evidence = None
    if job["stop_reason"] == "repeated_objection":
        last = job["reviews"][-1]
        browser_added = "browser_checks" in packet and "browser_checks" not in previous
        require(last.get("reason") == "repeated_objection" and (browser_added or recheck),
                "New evidence required. Use --auto JOB --recheck to test the stopped draft.",
                "새 근거가 필요합니다. --auto JOB --recheck로 중단된 수정안을 검사하세요.")
        targets = [k for k in ("qa", "developer") if k in last["targets"]]
        require("developer" in targets, "Check revision targets.", "수정 담당자를 확인하세요.")
        if browser_added:
            feedback = ("Review the newly supplied Playwright assertions in the shared brief. "
                        "Resolve remaining gaps against existing tests. " + feedback)
        else:
            from backend.agent_turn import check_draft
            step = graph.done["developer"]
            require(step.get("status")=="final" and all(r.get("verdict") in ("pass","revise") for r in reports.values())
                    and not job.get("missing_usage") and job["tokens_used"]<limit
                    and job["elapsed"]<job["loop"]["max_seconds"] and job["round"]<job["loop"]["max_rounds"],
                    "Check review, confirmation and remaining budget.", "검토 결과와 남은 예산을 확인하세요.")
            hint = ""
            if recheck_note is not None:
                require(0<len(recheck_note.strip())<=600 and recheck_note.isprintable()
                        and len(recheck_note)<=600 and not roadmap.PRIVATE.search(recheck_note),
                        "Provide a short public diagnostic hint.", "공개 가능한 짧은 진단 메모를 입력하세요.")
                hint = "Operator hypothesis (verify separately): "+recheck_note+" "
            started = time.monotonic()
            result = check_draft(root,job,roadmap.with_reads(spec,step),quality.read_output(step)["edits"])
            job = dict(job,elapsed=job["elapsed"]+time.monotonic()-started)
            display(dict(recheck=result))
            require((result.get("passed") and not result.get("optional_checks_skipped"))
                    or (result.get("kind")=="test_failure" and result.get("locations")),
                    "No actionable result. Check isolation, dependencies and test output.",
                    "검사 근거가 부족합니다. 격리 환경과 의존성, 검사 출력을 확인하세요.")
            evidence = {k:v for k,v in result.items() if k!="tree"}
            prior = [n.get("recheck") for n in job.get("notes",[])]
            prior += [{k:v for k,v in r.items() if k not in ("tree","matches_final")}
                      for item in job["steps"] for r in item.get("draft_tests",[]) if r["matches_final"]]
            require(evidence not in prior, "No new test evidence.", "새로운 검사 근거가 없습니다.")
            feedback = ("Isolated recheck of the previous draft (candidate line numbers): "+json.dumps(result)+
                        ". Repair the identified failure and address remaining review gaps. Retest the changed draft. "
                        +hint+last.get("feedback",""))[:3000]
    if not budget_stop:
        data.update(note=feedback, targets=targets)
    checkpoint = quality.continuation(deepcopy(job),data,graph)
    if evidence is not None:
        checkpoint["notes"][-1]["recheck"] = evidence
    if budget_stop:
        issues = quality.issue_ids(["review-feedback"],reports)
        quality.advance(checkpoint,graph,dict(targets=targets,issues=[] if issues == ["review-feedback"] else issues,
                                              feedback=feedback))
    checkpoint["feedback"]["issues"] = quality.issue_ids(checkpoint["feedback"]["issues"], reports)
    checkpoint.update(input=json.dumps(packet,ensure_ascii=False),loop=carry_limits(roadmap.task_config(cfg,packet)["loop"], job))
    checkpoint["loop"].update(data["limits"])
    return spec, checkpoint


def set_task_limits(db, cfg, key, tasks, per_task):
    rt = Runtime(db.db_path)
    with (DATA/"automatic.lock").open("a") as lock, rt.lock():
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        job = rt.job(key)
        require(not rt.current() and all(job[k]==cfg[k] for k in ("project_id","version","path")),
                "Check active jobs and project.", "실행 중인 작업과 프로젝트를 확인하세요.")
        budget = campaign.migrate(rt, job, tasks, per_task)
        rt.store(dict(job,roadmap_budget=budget))
    return dict(**budget, current_round=job["round"], paid=False)


def start_campaign(db, cfg, spec, budget):
    from scripts.automatic import check_remote, run
    packet = spec["packet"]
    config = roadmap.task_config(cfg,packet)
    config["loop"].update(max_rounds=budget["rounds_per_task"],max_seconds=budget["max_seconds"],
                          max_tokens=budget["max_tokens"])
    rt = Runtime(db.db_path)
    with (DATA/"automatic.lock").open("a") as driver, (DATA/"roadmap.lock").open("a") as lock:
        for handle in (driver,lock):
            fcntl.flock(handle,fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(not latest(db.db_path,packet) and not rt.current(),
                "Check existing jobs before starting.", "기존 작업을 먼저 확인하세요.")
        check_remote(ROOT,packet["base"])
        preflight(packet)
        provision(db,cfg)
        with rt.lock():
            require(not rt.current() and not latest(db.db_path,packet)
                    and roadmap.git(ROOT,"symbolic-ref","HEAD").strip()=="refs/heads/main"
                    and roadmap.git(ROOT,"rev-parse","HEAD").strip()==packet["base"]
                    and not roadmap.git(ROOT,"status","--porcelain"),
                    "Checkout or job changed.", "작업 또는 기준 커밋이 바뀌었습니다.")
            job = rt.start(dict(config,mode="parallel",stream=False,input=json.dumps(packet,ensure_ascii=False)),
                           campaign=dict(roadmap_budget=budget))
    return run(db,cfg,job["id"],True)


def set_budget(db, cfg, key, minutes, tokens, rounds):
    """Reserve limits for a round-limited job without launching a worker."""
    rt = Runtime(db.db_path)
    job = rt.job(key)
    require(type(rounds) is int and 1 <= rounds <= 50, "Set 1–50 rounds.", "1~50차까지 설정할 수 있습니다.")
    require("max_tasks" not in job.get("roadmap_budget",{}), "Use --tasks.", "--tasks를 사용하세요.")
    budget = dict(max_seconds=minutes*60,max_tokens=tokens,max_rounds=rounds,
                  offset=job.get("roadmap_budget",{}).get("offset",0))
    _, child = repair_checkpoint(ROOT,cfg,dict(job,roadmap_budget=budget),db=db)
    with rt.lock():
        require(rt.job(key) == job, "Job changed. Check current work.", "작업 상태가 바뀌었습니다.")
        rt.store(dict(job,roadmap_budget=budget))
    return dict(next_round=child["round"], checkpoint=child["loop"]["max_rounds"], **budget, remaining_tokens=tokens-job["tokens_used"],
                remaining_seconds=round(minutes*60-job["elapsed"],2), paid=False)


def repair(db, cfg, job_id, run, *, resume=False, minutes=None, rounds=None, recheck=False, recheck_note=None, tokens=None):
    job = call(db,"openclaw_job",job_id=job_id)
    if job.get("continued_by"):
        child = call(db,"openclaw_job",job_id=job["continued_by"])
        packet = json.loads(child["input"])
        if not run:
            display(dict(continued_by=child["id"], status=child["status"], paid=False))
            return None
        return roadmap.plan(ROOT,packet["task"],packet["base"]), child
    spec, checkpoint = repair_checkpoint(ROOT,cfg,job,resume=resume,minutes=minutes,db=db,rounds=rounds,recheck=recheck,recheck_note=recheck_note,tokens=tokens)
    packet = spec["packet"]
    display(dict(task=packet["task"], previous_base=json.loads(job["input"])["base"],base=packet["base"],
                 retained=[s["agent"] for s in checkpoint["steps"]],round=checkpoint["round"],max_rounds=checkpoint["loop"]["max_rounds"],
                 tokens_used=checkpoint["tokens_used"], max_tokens=checkpoint["loop"]["max_tokens"],
                 elapsed=checkpoint["elapsed"], max_seconds=checkpoint["loop"]["max_seconds"], files=list(packet["excerpts"])))
    if not run:
        return None
    require(roadmap.git(ROOT,"symbolic-ref","HEAD").strip()=="refs/heads/main"
            and not roadmap.git(ROOT,"status","--porcelain"),
            "Start from clean main.", "변경 사항이 없는 main에서 시작하세요.")
    preflight(packet)
    provision(db,cfg)
    rt = Runtime(db.db_path)
    with (DATA/"roadmap.lock").open("a") as lock, rt.lock():
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(rt.enabled and rt.job(job_id) == job and roadmap.git(ROOT,"rev-parse","HEAD").strip()==packet["base"]
                and latest(db.db_path,packet) in (None,job_id),
                "Job or base changed. Check current work.", "작업이나 기준 커밋이 바뀌었습니다. 현재 작업을 확인하세요.")
        child = rt.start(checkpoint,resume=True)
        job["continued_by"] = child["id"]
        rt.store(job)
        return spec, child


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=tr("Preview one roadmap item. Only --run calls models.",
                                                   "로드맵 한 항목을 미리 봅니다. --run에서만 모델을 호출합니다."))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--campaign", action="store_true", help=tr(
        "Preview a task-limited campaign. --run enables model calls and automatic PRs and merges.",
        "과제별 한도 미리보기. --run은 모델 호출과 PR 생성 및 병합을 자동으로 진행합니다."))
    parser.add_argument("--tasks",type=int,help=tr("Maximum tasks", "최대 과제 수"))
    parser.add_argument("--rounds-per-task",type=int,help=tr("Rounds including initial implementation", "최초 구현 포함 과제별 회차"))
    mode.add_argument("--auto", metavar="JOB", help=tr("Run bounded roadmap reviews and GitHub merges with --run", "--run으로 한도 내 로드맵 검토와 GitHub 병합 자동 진행"))
    parser.add_argument("--next-base",metavar="SHA",help=tr("Pin updated main after sync for an unchanged next task", "동기화 후 다음 과제가 그대로일 때 갱신된 main 커밋 지정"))
    parser.add_argument("--recheck-note",help=tr("Optional non-sensitive diagnostic hint for the named recheck", "지정한 재검사에만 추가할 공개 가능한 진단 메모"))
    parser.add_argument("--recheck",action="store_true",help=tr("Retest a repeated objection once before resuming", "반복 지적으로 멈춘 수정안을 한 번 재검사"))
    parser.add_argument("--resume-failed",action="store_true",help=tr("Resume the named interrupted auto job once", "지정한 자동 작업의 중단 회차를 한 번 재개"))
    mode.add_argument("--history", metavar="JOB", help=tr("Save and list local draft commits", "로컬 회차별 커밋 저장 및 조회"))
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--compare", nargs=2, type=int, metavar=("FROM","TO"), help=tr("Compare draft files", "회차별 파일 비교"))
    view.add_argument("--restore", type=int, metavar="N", help=tr("Create a detached draft worktree", "별도 작업 폴더에 회차 복원"))
    view.add_argument("--test-round", type=int, metavar="N", help=tr("Run isolated draft tests", "회차별 격리 테스트"))
    mode.add_argument("--roadmap", action="store_true", help=tr("Select the next item", "다음 항목 선택"))
    mode.add_argument("--resume", metavar="JOB", help=tr("Resume a failed or stopped round with --run",
                                                        "실패하거나 멈춘 회차를 --run으로 재개"))
    mode.add_argument("--set-budget", metavar="JOB", help=tr("Save limits for the next repair without running", "실행 없이 다음 수정 검토 한도 저장"))
    parser.add_argument("--tokens", type=int, help=tr("Cumulative token limit", "누적 토큰 한도"))
    parser.add_argument("--minutes", type=int, help=tr("Cumulative time limit in minutes", "누적 시간 한도(분)"))
    parser.add_argument("--rounds", type=int, help=tr("Total rounds for --repair, --set-budget or --auto", "수정 검토, 예산 설정 또는 자동 진행의 총회차 한도"))
    mode.add_argument("--repair", metavar="JOB", help=tr("Recheck inputs and request a revised proposal with --run",
                                                          "기존 입력 재검증 후 --run으로 수정 요청"))
    mode.add_argument("--continue", dest="extend", metavar="JOB",
                      help=tr("Preview a token extension. Add --run to resume.",
                              "토큰 연장 미리보기. --run을 붙이면 이어서 실행합니다."))
    mode.add_argument("--deploy", action="store_true", help=tr("Set up the roadmap team and Gateway", "로드맵 팀 배포와 Gateway 시작"))
    mode.add_argument("--git", nargs=2, metavar=("ACTION","JOB"), help="status | prepare | pr | merge | sync")
    mode.add_argument("--team-review", metavar="JOB", help=tr("Inspect review bottlenecks without model calls", "모델 호출 없이 반복 지적 분석"))
    parser.add_argument("--task", help=tr("Override priority, e.g. agents.1", "우선 항목 지정, 예: agents.1"))
    parser.add_argument("--check", action="store_true", help=tr("Check isolated tools without model calls", "모델 호출 없이 격리 도구 확인"))
    parser.add_argument("--run", action="store_true", help=tr("Submit or rejoin a model job", "모델 작업 한 건 시작 또는 재연결"))
    parser.add_argument("--retry", action="store_true", help=tr("Request a new model run", "새 모델 실행 요청"))
    parser.add_argument("--input", action="store_true", help=tr("Show the exact local packet", "로컬 입력 전체 표시"))
    parser.add_argument("--confirm", metavar="SHA")
    args = parser.parse_args()
    task_limits = args.tasks is not None or args.rounds_per_task is not None
    if args.campaign:
        if any((args.task,args.input,args.retry,args.check,args.confirm,args.recheck,args.recheck_note,
                args.next_base,args.resume_failed,args.compare,args.restore is not None,
                args.test_round is not None,args.rounds is not None)):
            parser.error(tr("Invalid campaign options.", "자동 진행 옵션을 확인하세요."))
        budget = campaign.limits(5 if args.tasks is None else args.tasks,
                                 5 if args.rounds_per_task is None else args.rounds_per_task,
                                 60*(90 if args.minutes is None else args.minutes),
                                 5_000_000 if args.tokens is None else args.tokens)
        spec = roadmap.plan(ROOT)
        if not spec:
            return display(dict(remaining=0))
        display(dict(task=spec["packet"]["task"],budget=budget,publish_and_merge=args.run))
        if not args.run:
            return
        os.environ["STUDIO_OPENCLAW_ENABLED"] = "1"
        db = Service(DATA/"studio.sqlite3")
        return start_campaign(db,configure(db),spec,budget)
    if (task_limits and (not args.set_budget or None in (args.tasks,args.rounds_per_task)
                         or any(x is not None for x in (args.rounds,args.minutes,args.tokens)))
            or (args.task or args.input or args.retry or args.check) and not args.roadmap
            or args.run and not (args.auto or args.extend or args.roadmap or args.repair or args.resume)
            or (args.compare or args.restore is not None or args.test_round is not None) and not args.history
            or args.set_budget and not task_limits and None in (args.minutes,args.tokens,args.rounds)
            or args.tokens is not None and not (args.set_budget or args.auto)
            or args.tokens is not None and (args.recheck or args.resume_failed)
            or (args.resume_failed or args.next_base or args.recheck) and not args.auto
            or args.recheck_note is not None and not args.recheck
            or args.recheck and args.resume_failed
            or args.rounds is not None and not (args.repair or args.set_budget or args.auto)
            or args.minutes is not None and not (args.resume or args.set_budget)
            or args.retry and not args.run or sum((args.input, args.run, args.check)) > 1
            or args.confirm and (not args.git or args.git[0] != "merge")
            or args.git and args.git[0] not in ("status","prepare","pr","merge","sync")):
        parser.error(tr("Invalid option combination.", "옵션 조합을 확인하세요."))
    if args.roadmap:
        spec = roadmap.plan(ROOT, args.task)
        if not spec:
            print(tr("All roadmap tasks complete.", "로드맵 과제가 모두 완료되었습니다."))
            return
        if args.check:
            preflight(spec["packet"])
        if not args.run:
            return display(spec["packet"]) if args.input else preview(spec)
        require(roadmap.git(ROOT,"symbolic-ref","HEAD").strip()=="refs/heads/main"
                and not roadmap.git(ROOT,"status","--porcelain"),
                "Start from a clean main checkout.", "변경 사항이 없는 main에서 시작하세요.")
    if args.run or args.deploy:
        os.environ["STUDIO_OPENCLAW_ENABLED"] = "1"
    if args.team_review:
        with closing(sqlite3.connect((DATA/"studio.sqlite3").resolve().as_uri()+"?mode=ro",uri=True)) as conn:
            row = conn.execute("SELECT record FROM openclaw_jobs WHERE id=?",(args.team_review,)).fetchone()
        require(row is not None, "Unknown job.", "작업을 찾을 수 없습니다.")
        job = json.loads(row[0])
        require(job.get("roadmap_budget"), "Expected a roadmap campaign.", "로드맵 작업을 선택하세요.")
        spec = roadmap.plan(ROOT)
        return display(team_learning.assessment(job,spec["queue"] if spec else []))
    db = Service(DATA/"studio.sqlite3")
    if args.history:
        from backend.round_history import inspect
        def lookup(key):
            return call(db,"openclaw_job",job_id=key)
        job = lookup(args.history)
        require(job.get("path") == roadmap.improvement.PATH and job.get("mode") == "parallel",
                "Select a roadmap job.", "로드맵 작업을 선택하세요.")
        result = inspect(ROOT,job,lookup,compare=args.compare,restore=args.restore,test_round=args.test_round)
        return print(result,end="") if args.compare else display(result)
    cfg = configure(db)
    if args.auto:
        from scripts.automatic import run
        return run(db,cfg,args.auto,args.run,resume_failed=args.resume_failed,next_base=args.next_base,rounds=args.rounds,recheck=args.recheck,recheck_note=args.recheck_note,tokens=args.tokens)
    if args.set_budget and task_limits:
        return display(set_task_limits(db,cfg,args.set_budget,args.tasks,args.rounds_per_task))
    if args.set_budget:
        return display(set_budget(db,cfg,args.set_budget,args.minutes,args.tokens,args.rounds))
    if args.deploy:
        provision(db, cfg, replace=True)
        print(tr("Roadmap team ready.", "로드맵 팀 준비 완료"))
        return
    if args.git:
        action, job_id = args.git
        job = call(db, "openclaw_job", job_id=job_id)
        packet = json.loads(job["input"])
        spec = roadmap.plan(ROOT, packet["task"], packet["base"])
        if action == "status" and job.get("stop_reason") != "passed":
            return display({k:job.get(k) for k in ("id","status","round","tokens_used","stop_reason","error")})
    else:
        action = "prepare"
        if args.extend or args.repair or args.resume:
            if args.resume:
                result = repair(db,cfg,args.resume,args.run,resume=True,minutes=args.minutes)
            else:
                result = (repair(db,cfg,args.repair,args.run,rounds=args.rounds) if args.repair
                          else extend(db,cfg,args.extend,args.run))
            if result is None:
                return
            spec, child = result
            job = wait(db, child)
        else:
            job = wait(db, launch(db, cfg, spec, args.retry))
        require(job.get("stop_reason") == "passed", "Review stopped. Inspect Jobs before retrying.",
                "검토가 중단되었습니다. 작업 기록을 확인하세요.")
    if job.get("loop") != cfg["loop"]:
        cfg = roadmap.task_config(cfg, spec["packet"])
        carry_limits(cfg["loop"], job)
    cycle = roadmap.RoadmapCycle(ROOT, spec, job, cfg)
    display(cycle.execute(action, job.get("approved"), args.confirm))
    if action == "sync":
        following = roadmap.plan(ROOT)
        if following:
            preview(following)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(tr("Detached. Repeat the command to rejoin.", "연결을 종료했습니다. 같은 명령으로 재연결하세요."))
    except (Problem, ValueError, KeyError, TypeError, SyntaxError, OSError, sqlite3.Error, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
