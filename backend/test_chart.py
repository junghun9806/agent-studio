"""The offline benchmark and the separate reviewer path require no Gateway."""
import json
import unittest

from . import chart
from .i18n import language
from .workflow import Workflow


class ChartTests(unittest.TestCase):
    def test_same_data_and_costs_in_both_languages(self):
        for lang in ("en", "ko"):
            with self.subTest(lang=lang):
                token = language.set(lang)
                try:
                    report = chart.compare()
                finally:
                    language.reset(token)
                local, delegated = report["runs"]
                self.assertEqual(local["agents"], ["analyst"])
                self.assertEqual(delegated["agents"], ["analyst", "chart-agent"])
                self.assertEqual(local["svg"], delegated["svg"])
                self.assertEqual(report["input"]["unit"], "ms")
                self.assertEqual("출처" in report["input"]["source"], lang == "ko")
                for run in report["runs"]:
                    self.assertEqual(run["checks"], dict(values=True, units=True, source=True))
                    self.assertGreaterEqual(run["elapsed_ms"], 0)
                    self.assertEqual((run["model_calls"], run["tokens"]), (0, 0))

    def test_local_skill_works_without_another_agent(self):
        design = chart._example()
        design["agents"] = {"analyst": design["agents"]["analyst"]}
        design["connections"] = []
        chart.designer.validate(design)
        data = dict(labels=["X"], values=[7], unit="ms", source="Sample A & B")
        run = chart._run(design, data, dict(kind="skill", skill="chart"))
        self.assertTrue(all(run["checks"].values()))
        self.assertEqual(list(design["agents"]), ["analyst"])
        for old, new, failed in [
            ('width="70"', 'width="90"', "values"),
            (">7<", ">9<", "values"),
            (">X<", ">Y<", "values"),
            (">ms<", ">s<", "units"),
            ("Sample A", "Sample C", "source"),
        ]:
            with self.subTest(old=old):
                changed = run["svg"].replace(old, new)
                self.assertFalse(chart._checks(changed, data)[failed])

    def test_explicit_independent_review_receives_artifact_and_original(self):
        design = chart._example()
        data = dict(labels=["X"], values=[7], unit="ms", source="Sample")
        svg = chart._draw(data).replace(">7<", ">9<")
        job = dict(input=json.dumps(dict(data=data, svg=svg)), steps=[], running_agents=[],
                   partial={}, route=dict(kind="handoff", target="reviewer"))

        def respond(agent, message, *_):
            if agent == "analyst":
                return dict(agent=agent, output=message)
            self.assertEqual(agent, "reviewer")
            request = json.loads(message)
            return dict(agent=agent, output=json.dumps(chart._checks(**request)))

        workflow = Workflow(design, ["analyst", "reviewer"], "sequential")
        workflow.run(job, respond, lambda: False, lambda _: None)
        self.assertEqual([step["agent"] for step in job["steps"]], ["analyst", "reviewer"])
        self.assertEqual(json.loads(job["steps"][-1]["output"]),
                         dict(values=False, units=True, source=True))
