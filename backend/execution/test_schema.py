"""Synthetic execution schema and privacy checks."""
import unittest

from .schema import clean_event, clean_id, clean_status, clean_team


class SchemaTests(unittest.TestCase):
    def test_public_event_fields(self):
        public = dict(type="step", basis="observed", agent="agent_2", status="final",
                      tokens=0, round=1, duration_ms=42, skill="read-doc")
        raw = dict(public, seq=9, ref=1, key="internal", prompt="private",
                   output={"text": "private"}, logs=["private"], error="private")
        self.assertEqual(clean_event(raw), public)
        self.assertEqual(clean_event(dict(raw, type="evidence")),
                         dict(public, type="evidence", ref=1))

    def test_private_or_malformed_values(self):
        self.assertEqual(clean_id("a" * 32), "a" * 32)
        for bad in ("private text", "/tmp/path", "name@example.com", "<tag>",
                    "sk-test", "github_pat_example", "xoxb-example", "a" * 49, {}, []):
            self.assertIsNone(clean_id(bad))
            self.assertEqual(clean_status(bad), "unknown")
            for field in ("source", "target", "agent", "group", "skill"):
                self.assertNotIn(field, clean_event(dict(type="step", basis="planned",
                                                         **{field: bad})))
        for bad in (True, None, -1, 2**53, float("nan"), 1.5, "1", [], {}):
            base = dict(type="evidence", basis="observed")
            self.assertEqual(clean_event(dict(base, tokens=bad, duration_ms=bad,
                                              round=bad, ref=bad)), base)

    def test_event_shape(self):
        edge = dict(type="handoff", basis="simulated", source="a", target="b")
        self.assertEqual(clean_event(edge), edge)
        for bad in (None, [], {}, dict(edge, type=[]), dict(edge, basis={}),
                    dict(edge, target="invalid target"), dict(edge, basis="private"),
                    dict(edge, type="join"), dict(edge, type="leave")):
            self.assertIsNone(clean_event(bad))

    def test_team_only_exposes_membership(self):
        self.assertIsNone(clean_team(None))
        raw = dict(agents=["a", "b", "b", {}, "private text"], input="private", groups=[
            dict(id="team", parent="missing", agents=["a", "unknown"], description="private"),
            dict(id="sub", parent="team", agents=["a", "b", "a"]),
            dict(id="team", parent="sub"), dict(id="bad id"), None])
        public = dict(agents=["a", "b"], groups=[
            dict(id="team", parent=None, agents=["a"]),
            dict(id="sub", parent="team", agents=["a", "b"])])
        self.assertEqual(clean_team(raw), public)
        self.assertEqual(clean_team(public), public)

    def test_deep_cycle(self):
        groups = [dict(id=str(i), parent=str((i+1) % 2000)) for i in range(2000)]
        result = clean_team(dict(agents=[], groups=groups))
        self.assertIsNone(result["groups"][-1]["parent"])
        self.assertEqual(clean_team(result), result)
