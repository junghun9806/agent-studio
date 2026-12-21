import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from analysis import analyze, compare, load_design_file
from design import validate


EXAMPLE = Path(__file__).resolve().parent / "examples" / "experiment-analysis.json"


class DesignAnalysisTest(unittest.TestCase):
    def setUp(self):
        self.before = load_design_file(EXAMPLE)
        self.before["channels"] = {
            channel: {"name": channel, "account": "", "x": 140, "y": 50}
            for channel in ("telegram", "whatsapp")
        }
        self.before["connections"] = [
            {"source": source, "target": target, "input": "", "output": ""}
            for source, target in (("telegram", "experimenter"), ("experimenter", "analyst"), ("analyst", "experimenter"))
        ]
        validate(self.before)

    def test_channel_paths_with_cycle_and_unreachable_agents(self):
        report = analyze(self.before)
        self.assertEqual(report["channel_paths"]["telegram"]["analyst"], ["telegram", "experimenter", "analyst"])
        self.assertEqual(report["agent_reachability"]["analyst"], ["experimenter"])
        self.assertEqual(report["unrouted_channels"], ["whatsapp"])
        self.assertEqual(report["agents_unreachable_from_channels"], ["external-analyst", "reviewer"])
        self.assertEqual(report["resource_access"]["analyst"]["experiment-raw"]["mode"], "none")

    def test_diff_separates_edges_reachability_and_effective_access(self):
        after = deepcopy(self.before)
        after["connections"][1]["output"] = "Approved results"
        after["connections"].append({"source": "analyst", "target": "reviewer", "input": "", "output": ""})
        after["resources"]["analysis-notes"]["default_access"] = "read"
        after["agents"]["reviewer"]["resource_access"]["experiment-results"] = "none"
        report = compare(self.before, validate(after))
        self.assertEqual(report["connections_added"], [{"type": "delegation", "source": "analyst", "target": "reviewer"}])
        channel = next(change for change in report["newly_reachable"] if change["origin_type"] == "channel")
        self.assertEqual(channel["path"], ["telegram", "experimenter", "analyst", "reviewer"])
        self.assertFalse(report["no_longer_reachable"])
        self.assertEqual(report["connection_data_changed"], [
            {"source": "experimenter", "target": "analyst", "fields": ["output"]},
        ])
        changes = {(row["agent"], row["resource"]): (row["before"]["mode"], row["after"]["mode"])
                   for row in report["resource_access_changed"]}
        self.assertEqual(changes, {("analyst", "analysis-notes"): ("write", "read"),
                                   ("reviewer", "experiment-results"): ("read", "none")})
        self.assertEqual(report["resource_access_changed"][1]["after"]["source"], "Agent override")
        reverse = compare(after, self.before)
        self.assertEqual(reverse["no_longer_reachable"], report["newly_reachable"])

    def test_duplicate_id_is_rejected_before_validation(self):
        with patch.object(Path, "read_text", return_value='{"agents":{"reviewer":{},"reviewer":{}}}'):
            with self.assertRaisesRegex(ValueError, "Duplicate JSON key: reviewer"):
                load_design_file(EXAMPLE)

    def test_changed_bundled_skill_source(self):
        self.before["agents"]["analyst"]["skills"]["sample"] = "Instructions"
        after = deepcopy(self.before)
        after["agents"]["analyst"]["bundled_skills"] = ["sample"]
        changes = compare(self.before, validate(after))["structure"]["agents"]["modified"]
        self.assertEqual(changes, [{"id": "analyst", "field": "bundled_skills", "before": [], "after": ["sample"]}])

    def test_outbound_links_are_terminal(self):
        after = deepcopy(self.before)
        after["connections"].append(
            {"source": "external-analyst", "target": "telegram", "recipient": "test-chat", "input": "", "output": ""},
        )
        report = analyze(validate(after))
        self.assertEqual(report["agent_reachability"]["external-analyst"], [])
        self.assertEqual(report["outbound_channels"], [
            {"source": "external-analyst", "target": "telegram", "recipient": "test-chat"},
        ])
        impact = compare(self.before, after)
        self.assertEqual(impact["connections_added"], [
            {"type": "outbound", "source": "external-analyst", "target": "telegram"},
        ])
        self.assertFalse(impact["newly_reachable"])


if __name__ == "__main__":
    unittest.main()
