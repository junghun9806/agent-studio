"""Operator-only bounded roadmap driver. No model or MCP tool can enable publishing."""
import fcntl
import json
import os
import shutil
from pathlib import Path

from backend import account, quality, roadmap
from backend.git_cycle import GitCycle, require
from backend.runtime import Runtime, now, read
from backend.openclaw_cli import execute as cli
from backend.i18n import tr
from backend.workflow import Workflow
from scripts.develop import (ROOT, DATA, carry_limits, display, latest, preflight,
                             provision, repair, wait)


def check_remote(root, base, expected=None):
    probe = GitCycle.remote_probe(root,base,expected)
    repo = probe.remote()
    probe.remote_main()
    require(probe.api("")["permissions"].get("push") is True,
            "Check GitHub API write access.", "GitHub API 쓰기 권한을 확인하세요.")
    require(probe.git("ls-remote","--heads","origin","refs/heads/main") == base+"\trefs/heads/main",
            "Check Git access and remote main.", "Git 접근 권한과 원격 main을 확인하세요.")
    return repo


def check_review(job):
    graph = Workflow(roadmap.team(),job["path"],job["mode"],job["steps"])
    result = quality.evaluate(job,graph)
    require(job["status"] == "succeeded" and job.get("stop_reason") == result["reason"] == "passed"
            and not job.get("continued_by") and not job.get("missing_usage")
            and job["tokens_used"] < job["loop"]["max_tokens"] and job["elapsed"] < job["loop"]["max_seconds"]
            and result.get("votes") == {"reviewer":"pass","qc":"pass"}
            and result["critical_errors"] == 0 and result["scores"]["correctness"] >= 95
            and result["scores"]["coverage"] >= 90
            and all(graph.done[k].get("status") == "final" for k in ("developer","reviewer","qc","maintainer")),
            "Automatic approval withheld.", "자동 승인 기준을 통과하지 못했습니다.")


def promote(rt, job, cycle, repo):
    check_review(job)
    state = cycle.execute("status")
    if state["stage"] == "synced":
        require(state["local_main"] == state["merged"] and state["repo"] == repo,
                "Main changed since sync.", "동기화 후 main이 변경되었습니다.")
        return state
    require(cycle.remote() == repo, "Origin changed.", "원격 저장소가 변경되었습니다.")
    state = cycle.execute("prepare")
    require(state.get("skipped") is False, "Skipped tests block automatic publication.",
            "생략된 테스트가 있어 자동 게시를 보류합니다.")
    commit = state["commit"]
    if state["stage"] not in ("open","merged"):
        state = cycle.execute("pr")
        display(dict(pr=state["url"],commit=commit))
    with rt.lock():
        current = rt.job(job["id"])
        require(current == job and current.get("automatic_commit",commit) == commit,
                "Review or commit changed.", "검토 결과 또는 커밋이 변경되었습니다.")
        if not current.get("approved"):
            current.update(approved=now(),outcome="approved",automatic_commit=commit)
            current["logs"].append(now()+" "+tr("Approved by roadmap policy ", "로드맵 정책 자동 승인 ")+commit)
            rt.store(current)
    if state["stage"] != "merged":
        cycle.execute("merge", True, commit)
    return cycle.execute("sync")


def next_task(db,cfg,job,repo):
    budget = dict(job["roadmap_budget"])
    budget["offset"] += job["round"]
    remaining = budget["max_rounds"] - budget["offset"]
    if remaining <= 0:
        return None
    spec = roadmap.plan(ROOT)
    if not spec:
        return None
    packet = spec["packet"]
    check_remote(ROOT,packet["base"],repo)
    config = roadmap.task_config(cfg,packet)
    config["loop"].update(max_rounds=min(5,remaining),max_seconds=budget["max_seconds"],
                          max_tokens=budget["max_tokens"])
    preflight(packet)
    provision(db,cfg)
    rt = Runtime(db.db_path)
    with (DATA/"roadmap.lock").open("a") as lock, rt.lock():
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        parent = rt.job(job["id"])
        require(parent.get("approved") and not parent.get("continued_by")
                and roadmap.git(ROOT,"rev-parse","HEAD").strip() == packet["base"]
                and not roadmap.git(ROOT,"status","--porcelain"),
                "Review the synced job and checkout.", "동기화된 작업과 저장소를 확인하세요.")
        previous = latest(db.db_path,packet)
        if previous:
            child = rt.job(previous)
            require(child.get("automatic_from") == job["id"], "Task already started.", "이미 시작된 과제입니다.")
        else:
            carry = dict(roadmap_budget=budget,automatic_from=job["id"],
                         elapsed=job["elapsed"],tokens_used=job["tokens_used"])
            child = rt.start(dict(config,mode="parallel",stream=False,input=json.dumps(packet,ensure_ascii=False)),
                             campaign=carry)
        parent["automatic_next"] = child["id"]
        rt.store(parent)
        return child


def review_summary(job):
    last = next((row for row in reversed(job.get("reviews",[])) if row["round"] == job["round"]),{})
    return dict(total_rounds=job["roadmap_budget"]["offset"] + job["round"],
                reason=job.get("stop_reason") or job["status"],scores=last.get("scores"),votes=last.get("votes"))


def refresh_gateway(rt, job):
    """Reload shared OAuth on explicit recovery only. Never retry an in-flight call."""
    if not (job.get("stop_reason") == "model_auth" or
            (job.get("error") or "").startswith(("OpenClaw agent failed (exit", "OpenClaw agent 명령 실패"))):
        return
    with rt.lock():
        dep = read(rt.active)
        require(dep.get("generation") == job["deployment"] and not rt.current(),
                "Check deployment and running jobs before restart.", "배포와 실행 중인 작업을 확인하세요.")
        if dep.get("auth_method") != "siwc":
            return
        failed = [agent for agent in job["path"]
                  if any(line.endswith((" "+agent+" failed"," "+agent+" 실패")) for line in job["logs"])]
        for agent in failed:
            status = cli(rt.folder(),"models","status","--agent",agent,"--json",timeout=60)
            require(account.connected(status), "Check ChatGPT OAuth for "+agent, agent+"의 ChatGPT 인증을 확인하세요.")
        rt.control("restart")


def run(db,cfg,key,execute,*,resume_failed=False):
    rt = Runtime(db.db_path)
    with (DATA/"automatic.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        seen = set()
        job = rt.job(key)
        while job.get("continued_by") or job.get("automatic_next"):
            require(job["id"] not in seen,"Invalid job chain.","작업 연결 오류")
            seen.add(job["id"])
            job = rt.job(job.get("continued_by") or job["automatic_next"])
        budget = job.get("roadmap_budget")
        require(budget and all(job[k]==cfg[k] for k in ("project_id","version","path")),
                "Set a roadmap budget first.", "먼저 로드맵 예산을 저장하세요.")
        display(dict(job=job["id"],budget=budget,round=job["round"],interval=5,
                     publish_and_merge=execute,remaining_tokens=budget["max_tokens"]-job["tokens_used"],
                     remaining_seconds=int(budget["max_seconds"]-job["elapsed"])))
        resume = resume_failed and job["id"] == key and job["status"] in ("failed","stopped")
        if not execute:
            if resume:
                return repair(db,cfg,key,False,resume=True)
            if job.get("stop_reason") == "round_limit" and job["round"]+budget["offset"] < budget["max_rounds"]:
                repair(db,cfg,job["id"],False)
            return
        require(roadmap.git(ROOT,"symbolic-ref","HEAD").strip()=="refs/heads/main"
                and not roadmap.git(ROOT,"status","--porcelain"),
                "Start from clean main.", "변경 사항이 없는 main에서 시작하세요.")
        local = Path(DATA)/"github-cli/usr/bin"
        if not shutil.which("gh") and (local/"gh").is_file():
            os.environ["PATH"] += os.pathsep+str(local)
        base = roadmap.git(ROOT,"rev-parse","HEAD").strip()
        # On restart the remote may already contain a merge waiting for local sync.
        repo = None if job.get("stop_reason")=="passed" else check_remote(ROOT,base)
        if resume:
            refresh_gateway(rt,job)
            _,job = repair(db,cfg,key,True,resume=True)
        while job:
            job = wait(db,job)
            budget = job["roadmap_budget"]
            used = budget["offset"] + job["round"]
            reason = job.get("stop_reason")
            display(review_summary(job))
            if reason == "round_limit" and used < budget["max_rounds"]:
                if job["reviews"][-1].get("reason") == "round_limit":
                    # Re-evaluate at a batch boundary before resetting the history.
                    graph = Workflow(roadmap.team(),job["path"],job["mode"],job["steps"])
                    probe = dict(job,loop=dict(job["loop"],max_rounds=job["round"]+1),reviews=job["reviews"][:-1])
                    decision = quality.evaluate(probe,graph)
                    if decision["reason"] != "retry":
                        return display(dict(paused=decision["reason"]))
                _,job = repair(db,cfg,job["id"],True)
                continue
            if reason != "passed":
                return
            packet = json.loads(job["input"])
            spec = roadmap.plan(ROOT,packet["task"],packet["base"])
            config = roadmap.task_config(cfg,packet)
            carry_limits(config["loop"],job)
            cycle = roadmap.RoadmapCycle(ROOT,spec,job,config)
            if repo is None:
                cycle.execute("status")
                repo = cycle.remote()
            state = promote(rt,job,cycle,repo)
            display(dict(stage=state["stage"],merged=state["merged"],pr=state["url"]))
            job = next_task(db,cfg,job,repo)
