"""Local previews must leave the project and runtime untouched."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

from backend import simulation


EXAMPLE = Path(__file__).resolve().parents[1] / "agent-designer/examples/task-review.json"
PLANNER, REVIEWER, WRITER = "search-planner", "evidence-reviewer", "review-writer"


class TestSimulation(unittest.TestCase):
    def setUp(self):
        self.design = json.loads(EXAMPLE.read_bytes())

    def test_selected_path_preserves_payload_and_explains_choices(self):
        status, steps, error, events = simulation.simulate(
            self.design, [PLANNER, REVIEWER, WRITER], "sample")
        self.assertEqual((status, error, events), ("succeeded", None, []))
        self.assertEqual([s["plan"].get("target") for s in steps], [REVIEWER, WRITER, None])
        self.assertEqual(steps[-1]["plan"]["kind"], "direct")
        self.assertTrue(all(s["plan"]["reason"] for s in steps))
        self.assertEqual(steps[0]["input"], "sample")
        self.assertEqual(steps[1]["input"], steps[0]["output"])

    def test_explicit_handoff_must_reach_the_selected_recipient(self):
        route = {"kind": "handoff", "target": REVIEWER}
        with self.assertRaises(ValueError):
            simulation.simulate(self.design, [PLANNER], "sample", route)
        _, steps, _, _ = simulation.simulate(self.design, [PLANNER, REVIEWER], "sample", route)
        self.assertEqual(steps[0]["plan"]["target"], REVIEWER)

    def test_blocked_path_does_not_claim_team_changes(self):
        status, steps, error, events = simulation.simulate(
            self.design, [PLANNER, WRITER], "sample", {"kind": "direct"},
            decisions=[{"actor": PLANNER, "role": "reviewer", "need": "independent"}])
        self.assertEqual(status, "blocked")
        self.assertTrue(error)
        self.assertEqual(len(steps), 1)
        self.assertEqual(events, [])

    def test_channel_team_and_skill_are_resolved_without_claiming_use(self):
        self.design["channels"]["inbox"] = {}
        self.design["groups"]["research"] = {"agents": [PLANNER], "entry_agent": PLANNER}
        self.design["connections"].append({"source": "inbox", "target": PLANNER})
        self.design["skill_library"] = {"chart": {"1.0": "Draw a chart"}}
        self.design["agents"][PLANNER]["skill_refs"] = {"chart": "1.0"}
        original = deepcopy(self.design)
        route = {"kind": "skill", "skill": "chart"}
        _, steps, _, _ = simulation.simulate(
            self.design, ["inbox", "research"], "sample", route)
        plan = steps[0]["plan"]
        self.assertEqual((plan["agent"], plan["version"], plan["use"]),
                         (PLANNER, "1.0", "unknown"))
        self.assertNotIn("Draw a chart", json.dumps(steps))
        self.assertEqual(self.design, original)
        with self.assertRaises(ValueError):
            simulation.simulate(self.design, [REVIEWER], "sample", route)

    def test_routine_then_independent_review_expires_without_mutation(self):
        self.design = dict(agents={WRITER: self.design["agents"][WRITER]},
                           channels={}, groups={}, connections=[], resources={})
        self.design["agents"][WRITER]["skills"]["check"] = "Check units"
        original = deepcopy(self.design)
        policy = {"enabled": True, "managers": [WRITER]}
        members = {}
        request = {"actor": WRITER, "role": "reviewer"}
        _, steps, _, events = simulation.simulate(
            self.design, [WRITER], "sample", policy=policy, members=members,
            decisions=[dict(request, need="routine", skill="check"),
                       dict(request, need="independent")])
        self.assertEqual([e["action"] for e in events], ["skill", "register", "remove"])
        self.assertEqual(steps[0]["plan"], events[0]["plan"])
        self.assertEqual(steps[0]["plan"]["use"], "unknown")
        self.assertEqual(steps[0]["plan"]["skill"], "check")
        self.assertTrue(all(e["runtime"] == "preview" for e in events))
        self.assertEqual(events[-1]["after"], events[0]["before"])
        self.assertIn(events[1]["agent"], events[1]["after"])
        self.assertEqual(self.design, original)
        self.assertEqual(members, {})

    def test_manager_outside_selected_path_cannot_expand_team(self):
        _, _, _, events = simulation.simulate(
            self.design, [PLANNER], "sample", policy={"enabled": True, "managers": [WRITER]},
            decisions=[{"actor": WRITER, "role": "assistant", "need": "parallel"}])
        self.assertEqual([e["action"] for e in events], ["blocked"])
