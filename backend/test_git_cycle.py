"""Exercise Git plumbing locally. Never contact GitHub or execute generated code."""
from contextlib import redirect_stdout
import io
import json
import sqlite3
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from .git_cycle import GitCycle, run_tests
from .improvement import request, candidate, PATH


class GitTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null",
                                        "-c", "user.name=Test", "-c", "user.email=test@localhost",
                                        *args], cwd=self.root, text=True).strip()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/"local"
        self.root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("init", "-q", "--bare", "-b", "main", "../remote")
        self.git("remote", "add", "origin", "../remote")
        (self.root/".gitignore").write_text("/data/\n")
        self.file = self.root/"studio.py"
        self.file.write_text("label = 'old'\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD")
        self.git("push", "-q", "origin", "main")
        self.packet = request("studio.py", self.file.read_text(), "Update label", base=self.base)
        self.cycle = self.proposal("ready")

    def proposal(self, label):
        steps = [dict(agent=a, output=json.dumps(v)) for a,v in
                 [("developer", dict(before="'old'", after=repr(label))),
                  ("reviewer", dict(verdict="pass")), ("qc", dict(verdict="pass")),
                  ("maintainer", {})]]
        job = dict(id="c"*32, input=json.dumps(self.packet), status="succeeded",
                   stop_reason="passed", path=PATH, steps=steps)
        self.job = job
        return GitCycle(self.root, self.packet, candidate(self.packet, job))

    def test_cli_from_saved_job(self):
        from scripts import improve
        data = self.root/"data"
        database = data/"studio.sqlite3"
        self.job.update(improve.setup(improve.Service(database)))
        with sqlite3.connect(database) as db:
            db.execute("INSERT INTO openclaw_jobs VALUES (?,?,?)",
                       (self.job["id"], self.job["status"], json.dumps(self.job)))
        db.close()
        output = io.StringIO()
        with patch("os.umask"), patch.object(improve, "DATA", data), patch.object(improve, "ROOT", self.root), \
                patch("sys.argv", ["improve.py", "--git", "prepare", self.job["id"]]), \
                patch("backend.git_cycle.run_tests", side_effect=self.check), redirect_stdout(output):
            improve.main()
        self.assertEqual(json.loads(output.getvalue())["stage"], "tested")

    def check(self, folder, log):
        self.assertFalse((folder/".git").exists())
        self.assertEqual((folder/"studio.py").read_text(), "label = 'ready'\n")
        log.write_text("Ran 1 test\n")
        return False

    def prepare(self):
        with patch("backend.git_cycle.run_tests", side_effect=self.check) as runner:
            state = self.cycle.execute("prepare")
            self.assertEqual(self.proposal("ready").execute("prepare"), state)
            runner.assert_called_once()
        return state["commit"]

    def test_preserve_checkout_and_detect_moved_branch(self):
        self.file.write_text("staged\n")
        self.git("add", "studio.py")
        self.file.write_text("unstaged\n")
        commit = self.prepare()
        self.assertEqual(self.git("show", ":studio.py"), "staged")
        self.assertEqual(self.file.read_text(), "unstaged\n")
        self.assertEqual(self.git("show", commit+":studio.py"), "label = 'ready'")
        self.assertEqual(self.git("show", "-s", "--format=%an", commit), "Agent Studio")
        self.git("update-ref", self.cycle.ref, self.base)
        with self.assertRaises(ValueError):
            self.cycle.execute("pr")

    def test_rejections_and_retry(self):
        with patch("backend.git_cycle.run_tests", side_effect=ValueError("failed")) as runner:
            with self.assertRaises(ValueError):
                self.proposal("private"+"@example.org").execute("prepare")
            runner.assert_not_called()
            with self.assertRaises(ValueError):
                self.cycle.execute("prepare")
            self.assertEqual(self.cycle.execute("status")["stage"], "test_failed")
            self.assertFalse(self.git("branch", "--list", "studio/*"))
        self.prepare()

    def test_stale(self):
        self.git("commit", "--allow-empty", "-qm", "other")
        with self.assertRaises(ValueError):
            self.cycle.execute("prepare")

    def test_sandbox_command(self):
        log = self.root/"test.log"

        def run(cmd, **kwargs):
            self.assertIn("--unshare-all", cmd)
            self.assertNotIn("GH_TOKEN", kwargs["env"])
            kwargs["stdout"].write(b"Ran 3 tests\nSKIP optional\n")
            return subprocess.CompletedProcess(cmd, 0)

        with patch("shutil.which", return_value="/bin/true"), patch("subprocess.run", side_effect=run):
            self.assertTrue(run_tests(self.root, log))

    def test_zero_skipped_does_not_block_automation(self):
        def run(cmd,**kwargs):
            kwargs["stdout"].write(b"Ran 3 tests\n# skipped 0\n")
            return subprocess.CompletedProcess(cmd,0)
        with patch("shutil.which",return_value="/bin/true"),patch("subprocess.run",side_effect=run):
            self.assertFalse(run_tests(self.root,self.root/"test.log"))

    def test_cleanup_preserves_checked_out_and_moved_branches(self):
        c = self.cycle
        commit = self.prepare()
        self.git("merge","--ff-only",commit)
        c.save(stage="synced",merged=commit)
        self.git("worktree","add","-q","../active",c.branch)
        c.cleanup_synced()
        self.assertEqual(c.state["cleanup"],"preserved")
        self.assertEqual(self.git("rev-parse",c.ref),commit)
        self.git("worktree","remove","../active")
        self.git("update-ref",c.ref,self.base,commit)
        c.cleanup_synced()
        self.assertEqual(self.git("rev-parse",c.ref),self.base)
        self.git("update-ref",c.ref,commit,self.base)
        self.git("branch","development/history",commit)
        self.git("update-ref","refs/remotes/origin/"+c.branch,commit)
        c.cleanup_synced()
        c.cleanup_synced()
        self.assertEqual(self.git("rev-parse","development/history"),commit)
        self.assertFalse(self.git("branch","-a","--list","*studio/*"))

    def test_publish_merge_and_sync(self):
        c = self.cycle
        commit = self.prepare()
        repo = "example/studio"
        pr = dict(number=1, state="open", draft=False, html_url="local",
                  base=dict(ref="main", sha=self.base),
                  head=dict(ref=c.branch, repo=dict(full_name=repo), sha=commit))
        created = []

        def api(path, method="GET", **body):
            if path == "/git/ref/heads/main":
                return {"object": {"sha": self.git("ls-remote", "origin", "refs/heads/main").split()[0]}}
            if path.startswith("/pulls?"):
                return created
            if path == "/pulls" and method == "POST":
                created.append(pr)
                return pr
            if path == "/pulls/1":
                return pr
            self.assertEqual((path, method, body["sha"]), ("/pulls/1/merge", "PUT", commit))
            merged = self.git("commit-tree", c.state["tree"], "-p", self.base, "-p", commit, "-m", "merge")
            self.git("push", "-q", "origin", merged+":refs/heads/main")
            return dict(merged=True, sha=merged)

        with patch.object(c, "remote", return_value=repo), patch.object(c, "api", side_effect=api):
            self.assertEqual(c.execute("pr")["stage"], "open")
            c.execute("pr")
            self.assertEqual(len(created), 1)
            for approved, sha in [(False, commit), (True, self.base)]:
                with self.assertRaises(ValueError):
                    c.execute("merge", approved, sha)
            pr["head"]["sha"] = self.base
            with self.assertRaises(ValueError):
                c.execute("merge", True, commit)
            pr["head"]["sha"] = commit
            merged = c.execute("merge", True, commit)["merged"]
            self.file.write_text("busy")
            with self.assertRaises(ValueError):
                c.execute("sync")
            self.file.write_text(self.packet["source"])
            self.assertEqual(c.execute("sync")["local_main"], merged)
            self.assertEqual(c.execute("status")["cleanup"],"retired")
            self.assertFalse(self.git("branch","--list",c.branch))
            self.assertEqual(self.git("rev-parse","origin/"+c.branch),commit)
            self.assertEqual(self.file.read_text(), "label = 'ready'\n")
