"""Local, append-only roadmap draft commits. Never used as approval receipts."""
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from . import roadmap
from .git_cycle import require
from .quality import read_output


def lineage(job, lookup):
    chain = [job]
    while job.get("resumed_from"):
        parent = lookup(job["resumed_from"])
        require(parent["id"] == job["resumed_from"] and parent["id"] not in {j["id"] for j in chain}
                and parent.get("continued_by") == job["id"]
                and all(parent[k] == job[k] for k in ("project_id","version","path"))
                and parent["round"] <= job["round"],
                "Broken continuation chain.", "이전 작업 연결이 일치하지 않습니다.")
        chain.append(parent)
        job = parent
    return reversed(chain)


def drafts(root, job, lookup):
    # The same round can span multiple workers. Use the first accepted developer
    # response and its original base, even if later workers use a newer harness.
    owners = {}
    task = json.loads(job["input"])["task"]
    for pos,source in enumerate(lineage(job, lookup)):
        packet = json.loads(source["input"])
        require(packet["task"] == task and len(source["rounds"])+1 == source["round"],
                "Inconsistent round history.", "회차 기록이 일치하지 않습니다.")
        if pos == 0:
            key = sha256(source["id"].encode()).hexdigest()[:20]
        for n, steps in enumerate(source["rounds"]+[source["steps"]], 1):
            step = next((s for s in steps if s["agent"] == "developer"), None)
            if not step:
                continue
            if n in owners:
                require(owners[n][0]["output"] == step["output"],
                        "Developer output changed.", "기존 개발자 응답이 변경되었습니다.")
                continue
            require(packet.get("protocol") != "final-v1" or step.get("status") == "final",
                    "Unconfirmed draft.", "완료되지 않은 수정안입니다.")
            owners[n] = step, source
    specs = {}
    for n,(step,source) in sorted(owners.items()):
        packet = json.loads(source["input"])
        base = packet["base"]
        if base not in specs:
            specs[base] = roadmap.plan(root, task, base)
        spec = specs[base]
        require(spec["packet"] == packet, "Draft input changed.", "수정안의 입력이 바뀌었습니다.")
        edits = read_output(step)["edits"]
        cycle = roadmap.RoadmapCycle.preview_draft(root,roadmap.with_reads(spec,step),edits,source["id"],complete=False)
        yield f"development/task-{task}-{key}", n, cycle, len(edits)


def archive(root, job, lookup):
    entries = list(drafts(root,job,lookup))
    if not entries:
        return {"branch":None,"rounds":[]}, {}
    branch, _, first, _ = entries[0]
    ref = "refs/heads/"+branch
    reviews = {r["round"]:r for r in job.get("reviews",[])}
    rows, candidates = [], {}
    lock = Path(root)/"data"/"git-cycles"/(branch.split("/")[-1]+".lock")
    with lock.open("a") as handle:
        fcntl.flock(handle,fcntl.LOCK_EX)
        tip = first.git("for-each-ref","--format=%(objectname)",ref)
        parent = first.base
        existing = first.git("rev-list","--first-parent","--reverse",parent+".."+tip).splitlines() if tip else []
        for index, (_,n,cycle,count) in enumerate(entries):
            message = f"Draft round {n} for {branch}\n\nBase: {cycle.base}\nPatch: {cycle.change['sha256']}"
            with tempfile.TemporaryDirectory() as tmp:
                tree = cycle.candidate_tree(tmp)
            if index < len(existing):
                commit = existing[index]
                require(cycle.git("show","-s","--format=%P%n%T%n%B",commit)==f"{parent}\n{tree}\n{message}",
                        "Draft history diverged. Check the local branch.", "수정 이력이 다릅니다. 로컬 브랜치를 확인하세요.")
            else:
                require((not tip or tip == parent)
                        and "branch "+ref not in cycle.git("worktree","list","--porcelain").splitlines(),
                        "Check the draft branch before appending.", "추가하기 전에 수정 브랜치를 확인하세요.")
                identity = {f"GIT_{role}_{field}": value for role in ("AUTHOR","COMMITTER")
                            for field,value in (("NAME","Agent Studio"),("EMAIL","agent-studio@localhost"))}
                commit = cycle.git("commit-tree",tree,"-p",parent,"-m",message,env=identity)
                cycle.git("update-ref","--no-deref",ref,commit,tip or "0"*40)
                tip = commit
            review = reviews.get(n,{})
            rows.append(dict(round=n,commit=commit,base=cycle.base,edits=count,
                             scores=review.get("scores"),reason=review.get("reason")))
            steps = (job["rounds"]+[job["steps"]])[n-1]
            reports = {s["agent"]:s["draft_tests"] for s in steps if s.get("draft_tests")}
            if reports:
                rows[-1]["draft_tests"] = reports
            candidates[n] = (cycle,commit)
            parent = commit
    return dict(branch=branch,rounds=rows), candidates


def inspect(root, job, lookup, *, compare=None, restore=None, test_round=None):
    summary, candidates = archive(root,job,lookup)
    for n in (compare or [restore,test_round]):
        require(n is None or n in candidates, "Unknown draft round.", "수정 회차를 확인하세요.")
    if compare:
        (a,left),(b,right) = (candidates[n] for n in compare)
        return a.git("diff","--no-ext-diff","--no-textconv",left,right,"--",*sorted(a.digests.keys() | b.digests.keys()),raw=True).decode()
    if restore is not None:
        cycle, commit = candidates[restore]
        dest = cycle.folder/f"round-{restore}-{commit[:10]}"
        require(not dest.exists(), "Restored directory already exists.", "이미 복원된 폴더입니다.")
        cycle.git("worktree","add","--detach",str(dest),commit)
        summary["restored"] = str(dest.relative_to(cycle.root))
    if test_round is not None:
        cycle, commit = candidates[test_round]
        log = cycle.folder/f"round-{test_round}-{commit[:10]}.log"
        with tempfile.TemporaryDirectory() as tmp:
            tree, work = cycle.checkout_candidate(tmp)
            require(tree == cycle.git("rev-parse",commit+"^{tree}"), "Draft mismatch.", "수정안이 일치하지 않습니다.")
            skipped = cycle.test(work,log)
        summary["tested"] = dict(round=test_round,skipped=skipped,log=str(log.relative_to(cycle.root)))
    return summary
