"""Set up and run Studio's development team. Only --run submits model calls."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agent_tools import invoke
from backend.i18n import tr
from backend.improvement import PATH, candidate, design, follow_up, policy, request
from backend.service import Service

DATA = ROOT / "data"


def call(db, name, **args):
    result = invoke(db, name, args)
    if result.get("http_status", 200) >= 400:
        raise ValueError(result["error"])
    return result


def setup(db, team=None, rules=None, *, previous_rules=None):
    team = team or design()
    rules = rules or policy()
    for row in call(db, "list_projects")["projects"]:
        if row["name"] == team["name"]:
            saved = call(db, "get_project", project_id=row["id"])
            if saved["design"] != team:
                raise ValueError(tr("Team modified. Rename the custom project first.",
                                    "개발팀 설정이 변경됐습니다. 사용자 프로젝트 이름을 먼저 변경하세요."))
            break
    else:
        saved = call(db, "create_project", design=team)
    ref = dict(project_id=saved["id"], version=saved["version"])
    profile = call(db, "get_loop_profile", project_id=saved["id"])
    if profile["config"] is None or (
            previous_rules is not None and profile["version"] == saved["version"]
            and profile["config"] == dict(path=PATH, loop=previous_rules)):
        profile = call(db, "save_loop_profile", **ref, revision=profile["revision"], path=PATH, loop=rules)
    if profile["version"] != saved["version"] or profile["config"] != dict(path=PATH, loop=rules):
        raise ValueError(tr("Review profile changed. Check settings before running.",
                            "검토 설정이 변경되었습니다. 실행 전 확인하세요."))
    return dict(**ref, **profile["config"])


def head():
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()


def source(name, rev):
    request(name, "", "validate")
    return subprocess.check_output(["git", "show", rev+":"+name], cwd=ROOT).decode("utf-8")


def preview(db, cfg):
    for decision, errors, expected in [("revise", 0, "retry"), ("revise", 2, "pause_condition"),
                                        ("author_review", 0, "passed")]:
        fix = decision == "revise"
        report = dict(decision=decision, critical_errors=errors,
                      scores=dict(correctness=98, coverage=85 if fix else 95),
                      issues=["missing-case"] if fix else [], targets=["developer"] if fix else [],
                      feedback="Cover the missing case." if fix else "")
        result = call(db, "openclaw_preview", **cfg, report=report, round=1,
                      votes=dict(reviewer="pass", qc="revise" if fix else "pass"))["result"]
        if result["reason"] != expected:
            raise ValueError(result["reason"])
        print(tr("Preview", "가상 판정"), result["action"], result["reason"])


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--save", action="store_true", help=tr("Save the team and policy", "팀과 정책 저장"))
    mode.add_argument("--run", action="store_true", help=tr("Start one paid cycle", "유료 사이클 1회 시작"))
    mode.add_argument("--export", metavar="JOB", help=tr("Write a reviewed patch", "검토한 패치 저장"))
    mode.add_argument("--git", nargs=2, metavar=("ACTION", "JOB"),
                      help=tr("Manage a job (prepare, status, pr, merge, sync)",
                              "작업 Git 관리 (prepare, status, pr, merge, sync)"))
    parser.add_argument("--confirm", metavar="SHA", help=tr("Full commit ID for merge", "병합할 전체 커밋 ID"))
    parser.add_argument("--file")
    parser.add_argument("--goal")
    parser.add_argument("--next-from", metavar="JOB")
    args = parser.parse_args()
    if args.git and (args.file or args.goal or args.next_from or
                     args.git[0] not in ("prepare", "status", "pr", "merge", "sync")):
        parser.error(tr("Check Git action and arguments.", "Git 작업과 인자를 확인하세요."))
    if args.confirm and (not args.git or args.git[0] != "merge"):
        parser.error("--confirm requires --git merge JOB")
    if args.next_from and (args.file or args.goal):
        parser.error("Use --next-from alone or --file and --goal.")
    if not any((args.git, args.save, args.run, args.export, args.next_from, args.file, args.goal)):
        with TemporaryDirectory() as tmp:
            db = Service(Path(tmp)/"demo.sqlite3")
            preview(db, setup(db))
        return
    db = Service(DATA/"studio.sqlite3")
    cfg = setup(db)
    if args.save:
        preview(db, cfg)
        print(tr("Saved project", "저장된 프로젝트"), cfg["project_id"])
        return
    if args.git or args.export or args.next_from:
        job = call(db, "openclaw_job", job_id=args.git[1] if args.git else args.export or args.next_from)
        if any(job[k] != cfg[k] for k in ("project_id", "version", "path", "loop")):
            raise ValueError(tr("Job does not match this team.", "이 팀과 일치하지 않는 작업입니다."))
        packet = json.loads(job["input"])
        if request(packet["file"], packet["source"], packet["goal"], packet.get("previous"), packet.get("base")) != packet:
            raise ValueError(tr("Unexpected input.", "입력 형식을 확인하세요."))
        result = candidate(packet, job)
        if args.git:
            from backend.git_cycle import GitCycle
            cycle = GitCycle(ROOT, packet, result)
            state = cycle.execute(args.git[0], job.get("approved"), args.confirm)
            print(json.dumps(state, indent=2))
            return
        rev = head()
        current = source(packet["file"], rev)
        if args.export:
            if current != packet["source"]:
                raise ValueError(tr("Source has changed.", "원문이 변경됐습니다."))
            patch = result["patch"].encode()
            subprocess.run(["git", "apply", "--check", "-"], cwd=ROOT, input=patch, check=True)
            folder = DATA/"proposals"
            folder.mkdir(exist_ok=True)
            dest = folder/(args.export+".patch")
            if not dest.exists() or dest.read_bytes() != patch:
                with dest.open("xb") as out:
                    out.write(patch)
            print(dest)
            return
        packet = follow_up(result, current, job.get("approved"), base=rev)
        if not packet:
            print(tr("No follow-up proposed.", "후속 과제가 없습니다."))
            return
    else:
        if not args.file or not args.goal:
            parser.error("Supply --file and --goal or --next-from.")
        rev = head()
        packet = request(args.file, source(args.file, rev), args.goal, base=rev)
    text = json.dumps(packet, ensure_ascii=False)
    if not args.run:
        print(text)
        return
    if os.environ.get("STUDIO_OPENCLAW_ENABLED") != "1":
        raise ValueError("STUDIO_OPENCLAW_ENABLED=1 required")
    job = call(db, "openclaw_review_loop", **cfg, mode="parallel", stream=False,
               input=text, seed_job="")
    print(tr("Job", "작업"), job["id"])


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, SyntaxError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
