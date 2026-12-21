"""Exercise the scheduler, review decisions and feedback loop with scripted replies."""
from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from . import improvement as team, quality
from .workflow import Workflow
from .deployment import build_deployment


class ImprovementTests(unittest.TestCase):
    def test_models_in_deployment(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "deploy"
            build_deployment(team.design(), root, 19101, "dummy-test-only", team.SOL)
            config = json.loads((root/"openclaw.json").read_text())
            agents = config["agents"]["entries"]
            self.assertEqual({key for key,a in agents.items() if a["model"] == team.ASTRA},
                             {"planner", "architect", "maintainer"})
            self.assertEqual(sum(a["model"] == team.SOL for a in agents.values()), 4)

    def test_review_repair_and_next_cycle(self):
        old = "def label():\n    return 'ok'\n"
        new = old.replace("'ok'", "'Ready'")
        packet = team.request("backend/sample.py", old, "Use a clear status label")
        job = dict(id="local-test", input=json.dumps(packet), steps=[], running_agents=[],
                   partial={}, reviews=[], rounds=[], round=1, path=team.PATH, loop=team.policy())
        calls = Counter()

        def respond(agent, message, cancel, publish):
            calls[agent] += 1
            first = job["round"] == 1
            payload = quality.prompt(job, plan, agent, message)
            reply = {}
            if agent == "developer":
                if not first:
                    self.assertIn("Use sentence case", payload)
                reply = dict(before="'ok'", after="'READY'" if first else "'Ready'")
            if agent in ("reviewer", "qc"):
                reply = dict(verdict="revise" if agent == "qc" and first else "pass")
            if agent == "maintainer":
                reply = dict(decision="revise" if first else "author_review", critical_errors=0,
                             scores=dict(correctness=99, coverage=95), issues=["case"] if first else [],
                             targets=["developer"] if first else [], feedback="Use sentence case" if first else "",
                             next_goal="Check the label with a screen reader")
            return dict(agent=agent, output=json.dumps(reply))

        for expected in ("retry", "pass"):
            plan = Workflow(team.design(), team.PATH, "parallel", job["steps"])
            plan.run(job, respond, lambda: False, lambda _: None)
            result = quality.evaluate(job, plan)
            self.assertEqual(result["action"], expected)
            job["reviews"].append(result)
            if expected == "retry":
                quality.advance(job, plan, result)
        self.assertEqual(calls, dict(planner=1, architect=1, qa=1, developer=2,
                                     reviewer=2, qc=2, maintainer=2))
        job.update(status="succeeded", stop_reason="passed")
        change = team.candidate(packet, job)
        with TemporaryDirectory() as tmp:
            file = Path(tmp)/packet["file"]
            file.parent.mkdir()
            file.write_text(old)
            subprocess.run(["git", "apply", "-"], input=change["patch"].encode(), cwd=tmp, check=True)
            self.assertEqual(file.read_text(), new)
        for content, approval in [(new, False), (old, True)]:
            with self.assertRaises(ValueError):
                team.follow_up(change, content, approval)
        next_task = team.follow_up(change, new, True)
        self.assertEqual(next_task["previous"], job["id"])
        self.assertEqual(next_task["source"], new)
        self.assertEqual(next_task["goal"], change["next_goal"])
        self.assertIsNone(team.follow_up(dict(change, next_goal=""), new, True))
        with self.assertRaises(ValueError):
            team.candidate(packet, dict(job, stop_reason="token_limit"))

    def test_restrict_inputs(self):
        for name in ["../notes", "data/secrets.py", "backend/../app.py", "/tmp/a.js", ".env"]:
            with self.assertRaises(ValueError):
                team.request(name, "x", "check")
        with self.assertRaises(ValueError):
            team.request("backend/loop.py", "x"*32000, "check")
