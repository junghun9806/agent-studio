"""Exercise synthetic team routes without an agent runtime."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from backend import designer, examples, handoffs


TEAMS = ["experiment", "analysis", "icons", "document-writer"]
AGENTS = ["experiment-designer", "result-analyst", "icon-designer", "document-writer"]


def example(language=""):
    source = examples.ROOT / language / "research-handoffs.json"
    return designer.validate(designer.parse(source.read_bytes()))


class HandoffTests(unittest.TestCase):
    def test_expanded_graph_matches_both_examples(self):
        for language in ("", "ko"):
            design = example(language)
            saved = deepcopy(design)
            status, steps, error = designer.simulate(design, TEAMS, "800 × 600 px")
            self.assertIsNone(error)
            report = handoffs.preview(design, TEAMS, dict(status=status, steps=steps))
            self.assertEqual(report["path"], AGENTS)
            self.assertEqual(report["events"], AGENTS)
            self.assertEqual(report["handoffs"], design["connections"])
            self.assertTrue(report["matches"])
            self.assertTrue(report["live_ready"])
            self.assertEqual(handoffs.live_path(design, TEAMS, "sample"), AGENTS)
            self.assertEqual(design, saved)

    def test_contracts_describe_selected_membership_without_editing_edges(self):
        design = example()
        team = design["groups"]["structure"]
        team.update(accepted_input="Table", expected_output="Diagram")
        report = handoffs.preview(design, ["experiment", "structure"])
        self.assertIsNone(report["matches"])
        self.assertFalse(report["live_ready"])
        edge, = report["handoffs"]
        self.assertEqual((edge["input"], edge["output"]), ("Table", "Diagram"))
        self.assertNotEqual(edge, design["connections"][0])
        self.assertTrue(handoffs.preview(design, ["analysis", "structure"])["error"])

    def test_missing_or_invalid_entry(self):
        design = example()
        with self.assertRaises(ValueError):
            handoffs.resolve(design, ["research"])
        for field, invalid in (("entry_agent", AGENTS[1]), ("entry_agent", []),
                               ("accepted_input", False), ("expected_output", None)):
            design = example()
            design["groups"]["experiment"][field] = invalid
            with self.assertRaises(ValueError):
                designer.validate(design)

    def test_missing_connection_remains_blocked(self):
        design = example()
        design["connections"].pop(1)
        status, steps, _ = designer.simulate(design, TEAMS, "sample")
        self.assertEqual(status, "blocked")
        report = handoffs.preview(design, TEAMS, dict(status=status, steps=steps))
        self.assertFalse(report["matches"])
        self.assertIn("result-analyst → icon-designer", report["error"])
        with self.assertRaises(ValueError):
            handoffs.live_path(design, AGENTS, "sample")

    def test_live_rechecks_fresh_step_order_and_status(self):
        design = example()
        steps = [dict(agent=a) for a in AGENTS]
        for status, evidence in (("failed", steps), ("succeeded", steps[:-1]),
                                 ("succeeded", steps[::-1]), ("succeeded", steps + steps)):
            with patch.object(designer, "simulate", return_value=(status, evidence, None)):
                with self.assertRaises(ValueError):
                    handoffs.live_path(design, TEAMS, "sample")

    def test_channel_is_simulation_only(self):
        design = example()
        design["channels"]["inbox"] = dict(name="Inbox", account="", x=0, y=0)
        design["connections"].append(dict(source="inbox", target=AGENTS[0], input="", output=""))
        path = ["inbox", *TEAMS]
        status, steps, _ = designer.simulate(designer.validate(design), path, "sample")
        report = handoffs.preview(design, path, dict(status=status, steps=steps))
        self.assertEqual(report["events"], AGENTS)
        self.assertTrue(report["matches"])
        self.assertFalse(report["live_ready"])
        with self.assertRaises(ValueError):
            handoffs.live_path(design, path, "sample")

    def test_parallel_branches_and_legacy_design(self):
        design = example()
        design["connections"][1]["source"] = AGENTS[0]
        with patch.object(designer, "simulate", wraps=designer.simulate) as simulate:
            self.assertEqual(handoffs.live_path(design, TEAMS, "sample", "parallel"), AGENTS)
            self.assertEqual([call.args[1] for call in simulate.call_args_list],
                             [AGENTS[:2], AGENTS[0:3:2], AGENTS[2:]])
            design["groups"] = {}
            handoffs.live_path(design, AGENTS, "sample", "delegate")
            self.assertEqual(simulate.call_count, 3)
