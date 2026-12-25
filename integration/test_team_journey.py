"""Exercise automatic membership through Studio with a socket-free Gateway."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend.deployment import _digest
from backend.runtime import Runtime, read
from backend.service import Service


CHECK = "Check that the two subtotals sum to the reported total."
REASON = "A second opinion is required on rounding."
WORK = "The subtotals 1.125 and 2.125 were rounded separately to 1.13 and 2.13, totaling 3.26."
REPORT = json.dumps({"findings": [{
    "finding": "Rounding after addition gives 3.25, one cent less than the reported total.",
    "quote": "rounded separately to 1.13 and 2.13, totaling 3.26",
}]})


class TeamJourneyTests(unittest.TestCase):
    policy = dict(enabled=True, persistent=True, managers=["developer"], roles=["reviewer"],
                  criteria=dict(quality=80, demand=2, cost=500, inactivity=2))
    report = REPORT

    def api(self, method, path, data=None):
        body = json.dumps(data).encode() if data is not None else b""
        status, result = self.service.request(method, "/api/" + path, body, owner=True, live=True)
        self.assertIn(status, range(200, 300), result)
        return result

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        approval = root / "approval.json"
        environment = patch.dict("os.environ", {
            "HOME": str(root), "STUDIO_OPENCLAW_POLICY": str(approval),
            "STUDIO_OPENCLAW_ENABLED": "1",
        }, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.service = Service(root / "studio.db")
        self.runtime = Runtime(self.service.db_path)
        developer = dict(name="Developer", role="Developer", input="", output="",
                         model="", x=1, y=1, skills={"totals": CHECK})
        project = self.api("POST", "projects", dict(name="Audit", agents={"developer": developer},
                                                      channels={}, connections=[]))
        self.project = dict(project_id=project["id"], version=project["version"])
        self.team = f"projects/{project['id']}/membership"
        approval.write_text(json.dumps(dict(design_sha256=_digest(project["design"]),
                                            skills={"developer": ["totals"]})))
        for mock in (
            patch("backend.runtime.binary", return_value=None),
            patch("backend.runtime.execute", side_effect=self.execute),
            patch("backend.registry.execute", side_effect=self.execute),
            patch.object(Runtime, "healthy", return_value=True),
            patch.object(Runtime, "launch"),
            patch.object(Runtime, "worker_exited", return_value=False),
            patch("backend.openclaw_cli.execute", side_effect=self.turn),
        ):
            mock.start()
            self.addCleanup(mock.stop)
        self.api("POST", "openclaw/deploy", self.project)

    def execute(self, folder, *args):
        if args == ("config", "validate", "--json"):
            return {"valid": True}
        self.assertEqual(args, ("gateway", "call", "agents.list", "--json"))
        entries = read(folder / "openclaw.json")["agents"]["entries"]
        if self.reviewed and "auto-reviewer" not in entries:
            # Observe the checkpoint before the Gateway confirms removal.
            saved = self.runtime.job(self.job_id)
            self.assertEqual(saved["team_outputs"][0]["output"], self.report)
            self.removed = True
        return {"agents": [{"id": key} for key in entries]}

    def turn(self, folder, command, *args, text, timeout, cancel):
        self.assertEqual(command, "agent")
        agent = args[args.index("--agent") + 1]
        meta = {"usage": {"input": 200, "output": 80, "total": 280}}
        self.calls.append(agent)
        if agent == "developer":
            self.assertIn(CHECK, text)
            reply = {"output": WORK}
            if self.request_review:
                meta["skillEvidence"] = dict(agent=agent, skill="totals", event="skill_used",
                                             version=self.skill_version)
                reply["team"] = dict(role="reviewer", need="independent", reason=REASON)
            output = json.dumps(reply)
        else:
            self.assertEqual(agent, "auto-reviewer")
            self.assertIn(agent, read(folder / "openclaw.json")["agents"]["entries"])
            self.assertIn(WORK, text)
            self.reviewed = True
            output = self.report
        return {"result": {"payloads": [{"text": output}], "meta": {"agentMeta": meta}}}

    def check_totals(self, review):
        self.request_review = review
        self.reviewed = self.removed = False
        self.calls = []
        job = self.api("POST", "openclaw/run", dict(
            self.project, path=["developer"], input="Audit the quarterly totals.",
            route={"kind": "skill", "skill": "totals"}))
        self.skill_version = job["route"]["version"]
        self.job_id = job["id"]
        self.runtime.work(self.job_id)
        saved = self.api("GET", "openclaw/jobs/" + self.job_id)
        self.assertEqual(saved["status"], "succeeded", saved)
        self.assertEqual(self.calls, ["developer", "auto-reviewer"] if review else ["developer"])
        self.assertEqual(saved["steps"][0]["route"]["use"], "confirmed" if review else "unknown")
        return saved

    def test_independent_review_then_promotion_and_retirement(self):
        state = self.api("PUT", self.team, dict(version=1, policy=self.policy))
        request = dict(actor="developer", role="reviewer")
        preview = self.api("POST", self.team + "/simulate", dict(
            version=state["version"], path=["developer"], requests=[
                dict(request, need="routine", skill="totals"), dict(request, need="independent")]))
        self.assertEqual([event["action"] for event in preview["decisions"]],
                         ["skill", "register", "remove"])
        self.assertEqual(self.api("GET", self.team), state)

        first = self.check_totals(review=True)
        self.assertTrue(self.removed)
        self.assertEqual(first["team_budget"]["tokens"], 560)
        registered, removed = first["team_events"]
        self.assertEqual(registered["actor"], "developer")
        self.assertEqual(registered["requested_reason"], REASON)
        self.assertEqual(registered["after"], ["auto-reviewer", "developer"])
        self.assertEqual(removed["after"], ["developer"])
        self.assertEqual(first["steps"][0]["route"]["skill"], "totals")
        self.assertEqual(first["team_outputs"][0]["output"], REPORT)
        self.assertEqual(first["team_outputs"][0]["quality_metric"], "quote_coverage")
        self.assertEqual(first["team_outputs"][0]["quality"], 100)
        self.assertEqual([(e["action"], e["runtime"]) for e in first["team_events"]],
                         [("register", "registered"), ("remove", "removed")])
        self.assertEqual(self.api("GET", self.team)["members"], {})

        self.check_totals(review=True)
        promoted = self.api("GET", self.team)
        self.assertEqual(promoted["members"], {"auto-reviewer": "reviewer"})
        self.assertEqual(promoted["decisions"][0]["action"], "promote")
        self.check_totals(review=False)
        self.assertEqual(self.api("GET", self.team)["members"], promoted["members"])
        self.check_totals(review=False)
        retired = self.api("GET", self.team)
        self.assertEqual(retired["members"], {})
        self.assertEqual(retired["decisions"][0]["action"], "retire")
        restored = self.api("POST", self.team + "/restore",
                            dict(version=retired["version"], target=promoted["version"]))
        self.assertEqual(restored["members"], promoted["members"])
        self.assertFalse(restored["live_authorized"])
        self.api("PUT", self.team, dict(version=restored["version"], policy=self.policy))
        resumed = self.check_totals(review=True)
        self.assertEqual(resumed["team_budget"]["registrations"], 1)
        self.assertEqual(self.api("GET", self.team)["members"], promoted["members"])
        self.assertEqual(self.api("GET", "openclaw/jobs/" + first["id"])["team_outputs"],
                         first["team_outputs"])

    def test_unverified_quote_does_not_support_promotion(self):
        self.api("PUT", self.team, dict(version=1, policy=self.policy))
        self.report = REPORT.replace("totaling 3.26", "totaling 3.99")
        first = self.check_totals(review=True)
        self.assertEqual(first["team_outputs"][0]["quality"], 0)
        self.check_totals(review=True)
        self.assertEqual(self.api("GET", self.team)["members"], {})
