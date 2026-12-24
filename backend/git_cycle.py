"""Job-bound Git operations. Only operator CLI calls may publish or merge."""
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from .i18n import tr
from .improvement import request

OID = re.compile(r"[a-f0-9]{40}")
PRIVATE = re.compile(
    r"-----[B]EGIN [A-Z ]*PRIVATE KEY|\b(?:gh[pousr]_|github[_]pat_|sk-|AIza|xox[baprs]-)[\w-]{15,}"
    r"|\b(?:AKIA|ASIA)[A-Z0-9]{16}|https?://[^/\s]+@|/(?:home|Users)/[^/\s]+/"
    r"|\b[\w.%+-]+@[\w.-]+\.[a-zA-Z]{2,}\b"
    r"|(?i:\b(?:password|api[_-]?key|access[_-]?token|client[_-]?secret)\b[\x22']?\s*[:=]\s*[\x22'][^\x22'\n]{8,})"
)


def require(condition, en, ko):
    if not condition:
        raise ValueError(tr(en, ko))


def sandbox(folder, *, browser=False):
    bwrap = shutil.which("bwrap")
    require(bwrap, "Install bubblewrap to test candidates.", "후보 검사에 bubblewrap이 필요합니다.")
    cmd = [bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
           "--ro-bind", "/usr", "/usr", "--proc", "/proc", "--dev", "/dev",
           "--tmpfs", "/tmp", "--bind", str(folder), "/src", "--chdir", "/src"]
    for path in ("/bin", "/lib", "/lib64", "/sbin"):
        if Path(path).exists():
            cmd += ["--ro-bind", path, path]
    for path in ("/etc/ld.so.cache", "/etc/hosts", "/etc/nsswitch.conf", "/etc/fonts"):
        if Path(path).exists():
            cmd += ["--ro-bind", path, path]
    for name in ("node", "python3"):
        binary = shutil.which(name)
        if binary:
            cmd += ["--ro-bind", str(Path(binary).resolve()), "/tools/" + name]
    env = {"PATH": "/tools:/usr/bin:/bin", "HOME": "/tmp", "LANG": "C.UTF-8",
           "STUDIO_OPENCLAW_ENABLED": "0", "STUDIO_LANG": "en"}
    if browser:
        # Expose individual browser dependencies read-only, never the operator's home or profiles.
        root = Path(__file__).resolve().parents[1]
        for base in (root, root.parent):
            site = base / ".venv/browser/lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages"
            if (site/"playwright").is_dir():
                for package in ("playwright", "greenlet", "pyee", "typing_extensions.py"):
                    path = site/package
                    if path.exists() and not path.is_symlink():
                        cmd += ["--ro-bind", str(path), "/browser/python/"+package]
                env["PYTHONPATH"] = "/browser/python"
                break
        for path in (Path.home()/".cache/ms-playwright").glob("chromium*"):
            if path.is_dir() and not path.is_symlink() and re.fullmatch(r"chromium(?:_headless_shell)?-\d+",path.name):
                cmd += ["--ro-bind",str(path),"/browser/bin/"+path.name]
        env["PLAYWRIGHT_BROWSERS_PATH"] = "/browser/bin"
    return cmd, env


def run_tests(folder, log):
    """Run the committed suite without the checkout's .git, credentials or network."""
    browser = (folder/"tests/e2e/navigation_checks.py").is_file() and 'id="tree"' in (
        folder/"frontend/index.html").read_text(encoding="utf8")
    cmd, env = sandbox(folder, browser=browser)
    cmd += ["/bin/sh", "scripts/test.sh"]
    with log.open("wb") as output:
        test = subprocess.run(cmd, stdout=output, stderr=subprocess.STDOUT, timeout=600,
                              env=env)
    require(test.returncode == 0, f"Sandbox or tests failed. See {log}", f"격리 실행 또는 검사 실패. {log} 확인")
    text = log.read_text(errors="replace")
    require("Ran " in text, "Missing test results.", "검사 결과가 없습니다.")
    text = re.sub(r"(?m)^# skipped 0\s*$", "", text)
    return bool(re.search(r"(?i)\bskip(?:ped)?\b", text))


class GitCycle:
    def __init__(self, root, packet, change):
        request(packet["file"], packet["source"], packet["goal"])
        require(change["file"] == packet["file"], "File mismatch.", "파일이 일치하지 않습니다.")
        self._init(root, packet.get("base", ""), change, {packet["file"]: change["sha256"]})
        require(self.git("show", self.base+":"+self.file, raw=True) == packet["source"].encode(),
                "Source does not match its commit.", "원문과 기준 커밋이 다릅니다.")

    def _init(self, root, base, change, digests):
        self.root = Path(root).resolve()
        self.base = base
        self.file = change["file"]
        self.change = change
        self.digests = digests
        require(OID.fullmatch(self.base), "Start a new job pinned to a Git commit.",
                "Git 커밋이 기록된 새 작업을 시작하세요.")
        require(re.fullmatch("[0-9a-f]{32}", change["job_id"]), "Invalid job ID.", "작업 ID 오류")
        key = sha256(change["job_id"].encode()).hexdigest()[:20]
        self.branch = "studio/" + key
        self.ref = "refs/heads/" + self.branch
        self.folder = self.root / "data/git-cycles" / key
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.record = self.folder / "status.json"
        self.meta = dict(base=self.base, branch=self.branch, file=self.file, sha256=change["sha256"])
        if len(digests) > 1:
            self.meta["files"] = digests

    def matches(self, tree):
        return all(sha256(self.git("show", tree+":"+name, raw=True)).hexdigest() == digest
                   for name, digest in self.digests.items())

    def git(self, *args, raw=False, data=None, env=None):
        clean = {k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
        clean.update(GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1")
        clean.update(env or {})
        out = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "push.followTags=false",
                              *args], cwd=self.root, check=True, input=data, stdout=subprocess.PIPE,
                             env=clean, timeout=120).stdout
        return out if raw else out.decode().strip()

    def save(self, **fields):
        self.state.update(fields)
        tmp = self.record.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2)+"\n")
        tmp.replace(self.record)

    def execute(self, action, approved=False, confirm=None):
        with (self.folder/"lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.state = json.loads(self.record.read_text()) if self.record.exists() else dict(self.meta)
            require(all(self.state.get(k) == v for k,v in self.meta.items()),
                    "Proposal changed. Start another job.", "수정안이 변경되었습니다. 새 작업이 필요합니다.")
            if action == "prepare":
                self.prepare()
            elif action == "pr":
                self.publish()
            elif action == "merge":
                require(approved and confirm and confirm == self.state.get("commit"),
                        "Approve the job in Studio and confirm the full commit ID.",
                        "Studio에서 작업 승인 후 전체 커밋 ID를 지정하세요.")
                self.merge()
            elif action == "sync":
                self.sync()
            elif action != "status":
                raise ValueError(action)
            return dict({"stage": "pending", **self.state}, tests_log=str((self.folder/"tests.log").relative_to(self.root)),
                        local_main=self.git("rev-parse", "refs/heads/main"))

    def verify(self):
        commit = self.state.get("commit", "")
        require(OID.fullmatch(commit) and self.git("rev-parse", self.ref) == commit
                and self.git("show", "-s", "--format=%P", commit) == self.base
                and set(self.git("diff", "--name-only", self.base, commit).splitlines()) == self.digests.keys()
                and self.matches(commit)
                and self.git("rev-parse", commit+"^{tree}") == self.state["tree"],
                "Candidate branch or commit changed.", "후보 브랜치 또는 커밋이 변경되었습니다.")
        return commit

    def test(self, work, log):
        return run_tests(work, log)

    def candidate_tree(self, tmp):
        patch = self.change["patch"].encode()
        added = "\n".join(line[1:] for line in self.change["patch"].splitlines() if line.startswith("+"))
        require(not PRIVATE.search(added), "Potential secret or personal data in changes.",
                "추가된 내용에서 인증 정보 또는 개인정보가 감지되었습니다.")
        index = {"GIT_INDEX_FILE": str(Path(tmp)/"index")}
        self.git("read-tree", self.base, env=index)
        self.git("apply", "--cached", "--whitespace=error", "-", data=patch, env=index)
        require(set(self.git("diff", "--cached", "--name-only", self.base, env=index).splitlines())
                == self.digests.keys(),
                "Unexpected change scope.", "요청 범위를 벗어난 변경입니다.")
        require(all(row.startswith(("100644 ", "100755 ")) for row in
                    self.git("ls-files", "-s", env=index).splitlines()),
                "Only regular files supported.", "일반 파일만 지원합니다.")
        tree = self.git("write-tree", env=index)
        require(self.matches(tree),
                "Candidate content mismatch.", "수정안 내용이 일치하지 않습니다.")
        return tree

    def checkout_candidate(self, tmp):
        tree = self.candidate_tree(tmp)
        index = {"GIT_INDEX_FILE": str(Path(tmp)/"index")}
        work = Path(tmp)/"candidate"
        work.mkdir()
        self.git("checkout-index", "--all", "--prefix="+str(work)+"/", env=index)
        return tree, work

    def prepare(self):
        if self.state.get("commit"):
            if self.state.get("stage") == "committing":
                self.finish_commit()
            self.verify()
            return
        require(self.git("rev-parse", "refs/heads/main") == self.base,
                "Local main changed. Start a new review.", "로컬 main이 변경됐습니다. 다시 검토하세요.")
        with tempfile.TemporaryDirectory() as tmp:
            tree, work = self.checkout_candidate(tmp)
            self.save(stage="testing", tree=tree)
            try:
                skipped = self.test(work, self.folder/"tests.log")
            except (OSError, ValueError, subprocess.SubprocessError):
                self.save(stage="test_failed")
                raise
        identity = {f"GIT_{role}_{field}": value for role in ("AUTHOR", "COMMITTER")
                    for field,value in (("NAME","Agent Studio"),("EMAIL","agent-studio@localhost"))}
        commit = self.git("commit-tree", tree, "-p", self.base, "-m", "Update "+self.file,
                          "-m", "Reviewed change. Local suite exited successfully.", env=identity)
        self.save(stage="committing", commit=commit, skipped=skipped)
        self.finish_commit()

    def finish_commit(self):
        # Recover if the process stopped on either side of update-ref.
        if not self.git("for-each-ref", "--format=%(refname)", self.ref):
            self.git("update-ref", self.ref, self.state["commit"], "0"*40)
        self.verify()
        self.save(stage="tested")

    @classmethod
    def remote_probe(cls, root, base, expected=None):
        probe = cls.__new__(cls)
        probe.root, probe.base = root, base
        probe.state = {"repo":expected} if expected else {}
        return probe

    def remote(self):
        urls = [self.git("remote","get-url",*flags,"--all","origin") for flags in ([],["--push"])]
        matches = [re.fullmatch(r"(?:https://github\.com/|git@github\.com:)([A-Za-z0-9-]+/[\w.-]+?)"
                                r"(?:\.git)?", url) for url in urls]
        require(all(matches) and matches[0][1] == matches[1][1], "Check GitHub origin URLs.",
                "GitHub origin 주소를 확인하세요.")
        repo = matches[0][1]
        require(self.state.get("repo",repo) == repo, "Origin changed.", "원격 저장소가 변경되었습니다.")
        return repo

    def api(self, endpoint, method="GET", **body):
        require(shutil.which("gh"), "Install gh and sign in to GitHub.", "gh 설치 및 GitHub 로그인이 필요합니다.")
        cmd = ["gh","api","repos/"+self.remote()+endpoint,"--hostname","github.com","--method",method]
        if body:
            cmd.extend(["--input","-"])
        return json.loads(subprocess.check_output(cmd, cwd=self.root, timeout=60,
                         input=json.dumps(body).encode() if body else None))

    def remote_main(self):
        require(self.api("/git/ref/heads/main")["object"]["sha"] == self.base,
                "Remote main differs from the review base.", "원격 main이 검토 기준과 다릅니다.")

    def check_pr(self, pr, commit):
        require(pr["base"]["ref"]=="main" and pr["head"]["ref"]==self.branch
                and pr["head"]["repo"]["full_name"] == self.state["repo"]
                and pr["head"]["sha"] == commit and pr["base"]["sha"] == self.base,
                "PR base or head changed.", "PR 기준 또는 후보가 변경되었습니다.")

    def publish(self):
        commit = self.verify()
        require(self.git("rev-parse", "refs/heads/main") == self.base,
                "Local main changed.", "로컬 main이 변경됐습니다.")
        repo = self.remote()
        self.remote_main()
        self.save(repo=repo)
        require(not self.state.get("merged"), "Already merged.", "이미 병합되었습니다.")
        remote_ref = self.git("ls-remote", "--heads", "origin", self.ref)
        # The empty expected value makes this a create-only push even in a race.
        if remote_ref:
            require(remote_ref == commit+"\t"+self.ref, "Remote branch changed.", "원격 브랜치가 변경됐습니다.")
        else:
            self.git("push", "--force-with-lease="+self.ref+":", "origin", commit+":"+self.ref)
        owner = repo.split("/")[0]
        found = self.api("/pulls?state=all&base=main&head="+owner+":"+self.branch)
        if found:
            pr = found[0]
        else:
            note = "Some checks were skipped. Inspect the local log." if self.state["skipped"] else "No skips reported."
            pr = self.api("/pulls", "POST", title="Update "+self.file, head=self.branch, base="main",
                          body="Local test suite exited successfully. "+note+"\n\nReview the diff before merging.")
        self.check_pr(pr, commit)
        require(pr["state"]=="open", "This PR is closed.", "이미 닫힌 PR입니다.")
        self.save(stage="open", pr=pr["number"], url=pr["html_url"])

    def merge(self):
        commit = self.verify()
        require(self.state.get("pr"), "Create a PR first.", "먼저 PR을 만드세요.")
        path = "/pulls/"+str(self.state["pr"])
        pr = self.api(path)
        if not pr.get("merged"):
            self.remote_main()
            self.check_pr(pr, commit)
            require(pr["state"]=="open" and not pr["draft"], "PR is not ready.", "병합 가능한 PR이 아닙니다.")
            result = self.api(path+"/merge", "PUT", sha=commit, merge_method="merge")
            require(result.get("merged"), "GitHub declined the merge.", "GitHub에서 병합을 거부했습니다.")
            merged = result["sha"]
        else:
            require(pr["head"]["sha"]==commit and pr["base"]["ref"]=="main",
                    "Unexpected merged PR.", "병합된 PR을 확인하세요.")
            merged = pr["merge_commit_sha"]
        require(OID.fullmatch(merged), "Missing merge commit.", "병합 커밋이 없습니다.")
        self.save(stage="merged", merged=merged)

    def sync(self):
        merged = self.state.get("merged","")
        require(OID.fullmatch(merged) and self.remote(), "Merge the PR first.", "먼저 PR을 병합하세요.")
        require(self.git("symbolic-ref","HEAD")=="refs/heads/main" and not self.git("status","--porcelain"),
                "Switch to a clean main checkout.", "변경 사항이 없는 main에서 실행하세요.")
        self.git("fetch", "--no-tags", "origin", "refs/heads/main")
        self.git("merge-base", "--is-ancestor", merged, "FETCH_HEAD")
        require(self.git("rev-parse",merged+"^{tree}") == self.state["tree"]
                and self.git("rev-parse","HEAD") in (self.base, merged),
                "Merge tree or local state differs. Inspect manually.", "병합 결과 또는 로컬 상태가 다릅니다.")
        self.git("merge","--ff-only",merged)
        self.save(stage="synced")
        # A busy ref or an offline remote must not turn a completed sync into a failed merge.
        try:
            self.cleanup_synced()
        except (OSError,subprocess.SubprocessError):
            self.save(cleanup="deferred")

    def cleanup_synced(self):
        """Retire only the verified candidate. Never touch draft or user branches."""
        commit = self.state.get("commit","")
        if (self.state.get("stage")!="synced" or not OID.fullmatch(commit)
                or not re.fullmatch(r"refs/heads/studio/[0-9a-f]{20}",self.ref)):
            return
        self.git("merge-base","--is-ancestor",commit,self.state["merged"])
        self.git("merge-base","--is-ancestor",self.state["merged"],"refs/heads/main")
        def tip(ref):
            return self.git("for-each-ref","--format=%(refname) %(objectname) %(symref)",ref).splitlines()
        local = tip(self.ref)
        if ("branch "+self.ref in self.git("worktree","list","--porcelain").splitlines()
                or local not in ([],[self.ref+" "+commit])):
            self.save(cleanup="preserved")
            return
        if local:
            self.git("update-ref","--no-deref","-d",self.ref,commit)
        self.save(cleanup="retired")
        tracking = "refs/remotes/origin/"+self.branch
        if tip(tracking)==[tracking+" "+commit] and not self.git("ls-remote","--heads","origin",self.ref):
            self.git("update-ref","--no-deref","-d",tracking,commit)
