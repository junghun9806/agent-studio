"""Run one roadmap item through the Studio review and Git workflow."""
import argparse
from contextlib import closing
import fcntl
import json
import os
import sqlite3
import subprocess
import tempfile
import time

from backend import roadmap
from backend.git_cycle import require, sandbox
from backend.i18n import tr
from backend.improvement import ASTRA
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
        summary = {k:job.get(k) for k in ("id","status","round","running_agents","tokens_used","stop_reason")}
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
        cmd, env = sandbox(tmp)
        probe = "python3 -c 'import sqlite3' && git --version"
        if any(p.startswith("frontend/") for p in packet["excerpts"]):
            probe += " && node --experimental-default-type=module -e 'void 0'"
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
        return call(db, "openclaw_review_loop", **cfg, mode="parallel", stream=False,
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


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=tr("Preview one roadmap item. Only --run starts paid work.",
                                                   "로드맵 한 항목을 미리 봅니다. --run만 유료 작업을 시작합니다."))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--roadmap", action="store_true", help=tr("Select the next item", "다음 항목 선택"))
    mode.add_argument("--continue", dest="extend", metavar="JOB",
                      help=tr("Preview a token extension. Add --run to resume.",
                              "토큰 연장 미리보기. --run을 붙이면 이어서 실행합니다."))
    mode.add_argument("--deploy", action="store_true", help=tr("Set up the roadmap team and Gateway", "로드맵 팀 배포와 Gateway 시작"))
    mode.add_argument("--git", nargs=2, metavar=("ACTION","JOB"), help="status | prepare | pr | merge | sync")
    parser.add_argument("--task", help=tr("Override priority, e.g. agents.1", "우선 항목 지정, 예: agents.1"))
    parser.add_argument("--check", action="store_true", help=tr("Check isolated tools without model calls", "모델 호출 없이 격리 도구 확인"))
    parser.add_argument("--run", action="store_true", help=tr("Submit or rejoin one paid job", "유료 작업 한 건 시작 또는 재연결"))
    parser.add_argument("--retry", action="store_true", help=tr("Request a new paid attempt", "새 유료 시도 요청"))
    parser.add_argument("--input", action="store_true", help=tr("Show the exact local packet", "로컬 입력 전체 표시"))
    parser.add_argument("--confirm", metavar="SHA")
    args = parser.parse_args()
    if ((args.task or args.input or args.retry or args.check) and not args.roadmap
            or args.run and not (args.extend or args.roadmap)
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
    db = Service(DATA/"studio.sqlite3")
    cfg = configure(db)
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
            return display({k:job.get(k) for k in ("id","status","round","tokens_used","stop_reason")})
    else:
        action = "prepare"
        if args.extend:
            result = extend(db, cfg, args.extend, args.run)
            if result is None:
                return
            spec, child = result
            job = wait(db, child)
        else:
            job = wait(db, launch(db, cfg, spec, args.retry))
        require(job.get("stop_reason") == "passed", "Review stopped. Inspect Jobs before retrying.",
                "검토가 중단되었습니다. 작업 기록을 확인하세요.")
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
    except (ValueError, KeyError, TypeError, SyntaxError, OSError, sqlite3.Error, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
