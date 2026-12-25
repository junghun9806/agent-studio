"""Offline checks for team decisions and lifecycle boundaries."""
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import Mock

from . import dynamic
from .openclaw_cli import RuntimeErrorResponse as Problem


POLICY = dict(enabled=True, managers=["developer"])
REVIEW = dict(actor="developer", need="independent", role="reviewer")
FINISH = dict(REVIEW, need="finished")
AGENT = "auto-reviewer"


class DynamicTests(TestCase):
    def setUp(self):
        self.design = dict(agents={"developer": dict(skills={"lint": "Check formatting"})},
                           connections=[])
        self.registry = Mock()
        self.registry.register.return_value = "registered"
        self.registry.remove.return_value = "removed"
        self.team = dynamic.Team(self.design, POLICY, registry=self.registry)

    def test_preview_compares_skills_and_expires(self):
        routine = dict(REVIEW, need="routine")
        result = dynamic.preview(self.design, POLICY, [
            routine, dict(routine, skill="lint"), REVIEW])
        self.assertEqual([r["action"] for r in result], ["direct", "skill", "register", "remove"])
        self.assertTrue(all(r["runtime"] == "preview" for r in result))
        self.assertEqual(result[2]["before"], result[3]["after"])
        self.assertEqual(result[2]["budget"]["registrations"], 1)
        self.assertEqual(result[3]["budget"]["concurrent"], 0)
        self.assertNotIn(AGENT, self.design["agents"])

    def test_existing_handoff_and_protection(self):
        self.design["agents"]["reviewer"] = {}
        self.design["connections"].append(dict(source="developer", target="reviewer"))
        events = dynamic.preview(self.design, POLICY, [REVIEW, dict(FINISH, agent="reviewer")])
        self.assertEqual([e["action"] for e in events], ["reuse", "blocked"])
        self.assertEqual(events[0]["agent"], "reviewer")

    def test_no_grants_or_overrides(self):
        for policy in ({}, dict(POLICY, paused=True), dict(POLICY, roles=["assistant"])):
            self.assertEqual(dynamic.preview(self.design, policy, [REVIEW])[0]["action"], "blocked")
        for field in ("limits", "roles", "skills", "managers", "access"):
            with self.assertRaises(Problem):
                self.team.decide(dict(REVIEW, **{field: "extra"}))
        for policy in (dict(POLICY, enabled=1), dict(POLICY, managers=[AGENT]),
                       dict(POLICY, criteria={"quality": True}), dict(POLICY, roles=["owner"])):
            with self.assertRaises(Problem):
                dynamic.validate_policy(policy, self.design)
        self.assertEqual(self.team.decide(dict(REVIEW, actor=AGENT))["action"], "blocked")
        self.registry.register.assert_not_called()

    def test_competing_requests_and_pending_report(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            events = list(pool.map(self.team.decide, [REVIEW] * 16))
        self.assertEqual(sum(e["dispatch"] for e in events), 1)
        self.registry.register.assert_called_once_with(AGENT, "reviewer")
        self.assertEqual(self.team.decide(FINISH)["action"], "blocked")
        self.registry.remove.assert_not_called()
        self.team.complete(AGENT, 90, 100)
        self.assertEqual(self.team.decide(FINISH)["runtime"], "removed")
        self.team.close()
        self.registry.remove.assert_called_once_with(AGENT)
        self.assertEqual(self.team.observations, [dict(agent=AGENT, role="reviewer",
                                                      quality=90, tokens=100)])

    def test_interrupted_registration_stops_retries(self):
        self.registry.register.side_effect = Problem("interrupted")
        with self.assertRaises(Problem):
            self.team.decide(REVIEW)
        self.assertEqual(self.team.events[-1]["runtime"], "uncertain")
        self.assertEqual(self.team.decide(REVIEW)["action"], "blocked")
        self.registry.register.assert_called_once()

    def test_persistent_member_is_not_retired_by_teardown(self):
        team = dynamic.Team(self.design, dict(POLICY, persistent=True), registry=self.registry,
                            members={AGENT: "reviewer"})
        team.decide(REVIEW)
        team.complete(AGENT, 90, 100)
        self.assertEqual(team.decide(FINISH)["action"], "blocked")
        team.close()
        self.registry.remove.assert_called_once()
        self.assertIn(AGENT, team.events[-1]["after"])

    def test_registration_budget_survives_removal(self):
        events = dynamic.preview(self.design, dict(POLICY, limits={"registrations": 1}),
                                 [REVIEW, FINISH, REVIEW])
        self.assertEqual(events[-1]["action"], "blocked")
        self.assertEqual(events[-1]["budget"]["registrations"], 1)

    def test_no_duplicate_outside_path(self):
        self.design["agents"]["evidence-reviewer"] = {}
        self.design["connections"].append(dict(source="developer", target="evidence-reviewer"))
        events = dynamic.preview(self.design, POLICY, [REVIEW], path=["developer"])
        self.assertEqual([event["action"] for event in events], ["blocked"])
        self.assertEqual(events[0]["budget"]["registrations"], 0)

    def test_exhaustion_stops_idle_reuse_but_allows_cleanup(self):
        self.team.decide(REVIEW)
        self.team.complete(AGENT, 90, 32000)
        self.team.budget.charge(32000)
        self.assertEqual(self.team.decide(REVIEW)["action"], "blocked")
        self.assertEqual(self.team.decide(FINISH)["action"], "remove")

    def test_collision_with_group_and_pause_after_manager_removal(self):
        self.design["groups"] = {AGENT: {}}
        self.assertEqual(self.team.decide(REVIEW)["action"], "blocked")
        self.registry.register.assert_not_called()
        self.design["agents"].clear()
        events = dynamic.preview(self.design, dict(POLICY, paused=True), [REVIEW])
        self.assertEqual(events[0]["action"], "blocked")
