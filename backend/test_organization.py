"""Organization changes on local drafts and saved project review records."""

from copy import deepcopy
import json
import sqlite3
import unittest

from backend.organization import preview, review


def draft():
    groups = {}
    for name, parent, agents in [
        ("research", "", []), ("analysis", "research", ["analyst"]),
        ("visual", "", ["analyst"]), ("charts", "visual", []),
    ]:
        groups[name] = dict(name=name, parent=parent, agents=agents, x=0, y=0)
    groups["visual"]["membership_only"] = ["analyst"]
    return {
        "name": "Project", "groups": groups, "channels": {},
        "agents": {key: dict(name=key, role="", input="", output="", model="", skills={}, x=0, y=0)
                   for key in ("analyst", "writer")},
        "connections": [dict(source="analyst", target="writer", input="", output="")],
        "resources": {"data": dict(name="Data", owner="research", default_access="write",
                                   type="published", readers=["visual"])},
    }


class OrganizationTests(unittest.TestCase):
    def test_move_and_undo_preserve_routes_and_respect_boundaries(self):
        before = draft()
        after = deepcopy(before)
        after["groups"]["analysis"]["parent"] = "charts"
        change = preview(before, after)
        self.assertEqual(change["routes"], dict(removed=[], added=[], changed=[]))
        self.assertEqual(change["membership_changes"][0]["after"]["ancestors"], ["charts", "visual"])
        access = change["access_changes"][0]
        self.assertEqual((access["before"]["mode"], access["after"]["mode"]), ("write", "read"))
        self.assertEqual(preview(after, before)["access_changes"][0]["after"]["mode"], "write")
        after["groups"]["charts"]["inherit_access"] = False
        self.assertEqual(preview(before, after)["access_changes"][0]["after"]["mode"], "none")
        self.assertEqual(before, draft())

    def test_owner_to_reader_and_entry_change(self):
        before = draft()
        before["resources"]["data"]["default_access"] = "read"
        after = deepcopy(before)
        after["groups"]["analysis"].update(parent="visual", entry_agent="analyst")
        change = preview(before, after)
        self.assertEqual(change["access_changes"][0]["after"]["source"], "Published to visual")
        fields = {item["field"] for item in change["group_changes"]["modified"]}
        self.assertEqual(fields, {"parent", "entry_agent"})

    def test_cycle_identifies_conflicting_relationship(self):
        after = draft()
        after["groups"]["visual"]["parent"] = "charts"
        with self.assertRaisesRegex(ValueError, "visual → charts → visual"):
            preview(draft(), after)

    def test_unlink_delete_and_external_review_are_distinct(self):
        after = draft()
        after["groups"]["analysis"]["agents"].clear()
        unlink = preview(draft(), after)
        self.assertFalse(unlink["deleted"])
        self.assertFalse(unlink["routes"]["removed"])
        self.assertEqual(unlink["access_changes"][0]["after"]["mode"], "none")
        after["groups"]["visual"]["agents"].clear()
        after["groups"]["visual"]["membership_only"].clear()
        del after["agents"]["analyst"]
        after["connections"].clear()
        deleted = preview(draft(), after)
        self.assertIsNone(deleted["external"])
        self.assertEqual(deleted["routes"]["removed"][0]["target"], "writer")
        external = preview(draft(), draft(), unregister="analyst")
        self.assertEqual(external["external"], deleted["deleted"]["analyst"])
        self.assertFalse(external["deleted"])

    def test_review_is_versioned_scoped_and_idempotent(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE projects(id TEXT PRIMARY KEY, version INTEGER, design TEXT)")
        db.executemany("INSERT INTO projects VALUES (?,1,?)", [(k, json.dumps(draft())) for k in "ab"])
        request = {"agent": "analyst", "version": 1}
        status, plan = review(db, "a", request)
        self.assertEqual(status, 200)
        self.assertEqual(plan["impact"]["resources"][0]["mode"], "write")
        self.assertEqual(review(db, "a")[1]["records"], [])
        request["confirm"] = plan["confirm"]
        with self.assertRaises(ValueError):
            review(db, "b", request)
        with self.assertRaises(ValueError):
            review(db, "a", dict(request, agent="writer"))
        status, saved = review(db, "a", request)
        self.assertEqual((status, saved["status"]), (200, "reviewed"))
        self.assertEqual(review(db, "a", request)[1], saved)
        self.assertEqual(review(db, "b")[1]["records"], [])
        self.assertEqual(json.loads(db.execute("SELECT design FROM projects WHERE id='a'").fetchone()[0]), draft())
        db.execute("UPDATE projects SET version=2")
        self.assertEqual(review(db, "a", request)[0], 409)
        self.assertEqual(review(db, "a")[1]["records"], [saved])
