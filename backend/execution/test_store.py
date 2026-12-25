import json
import sqlite3
import unittest

from . import store


TEAM = {"agents": ["dev"], "groups": []}
STEP = {"type": "step", "basis": "observed", "agent": "dev", "key": "internal-marker"}


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")

    def test_retry_snapshot_and_delta(self):
        store.append(self.db, "job", "one", 2, "running", TEAM, [STEP, STEP], team_version=7)
        store.append(self.db, "job", "one", 3, "succeeded", None, [
            STEP, None, {"type": "invalid"},
            {"type": "evidence", "basis": "observed", "agent": "dev",
             "key": "proof", "ref_key": STEP["key"]},
            dict(STEP, key="next", seq=100),
        ], team_version=8)
        record = store.read(self.db, "job", "one")
        self.assertEqual(record["team"], TEAM)
        self.assertEqual(record["version"], 2)
        self.assertEqual(record["team_version"], 7)
        self.assertEqual(record["schema"], 1)
        self.assertEqual(record["status"], "succeeded")
        self.assertEqual([event["seq"] for event in record["events"]], [1, 2, 3])
        self.assertEqual(record["events"][1]["ref"], 1)
        delta = store.read(self.db, "job", "one", after=1)
        self.assertEqual(delta, dict(record, events=record["events"][1:]))
        self.assertEqual(store.read(self.db, "job", "one", after=3)["events"], [])
        with self.assertRaises(ValueError):
            store.read(self.db, "job", "one", after=-1)

    def test_untrusted_fields_and_stream_isolation(self):
        for kind, identity in (("job", "one"), ("job", "two"), ("simulation", "one")):
            store.append(self.db, kind, identity, None, "private-marker",
                         dict(TEAM, design="private-marker"),
                         [dict(STEP, output="private-marker", ref=1)])
            record = store.read(self.db, kind, identity)
            self.assertEqual(record["events"], [
                dict(seq=1, type="step", basis="observed", agent="dev")])
        dump = "\n".join(self.db.iterdump())
        self.assertNotIn("internal-marker", dump)
        self.assertNotIn("private-marker", dump)

    def test_imported_snapshot_and_unresolved_evidence(self):
        evidence = {"type": "evidence", "basis": "observed"}
        store.append(self.db, "job", "one", 1, "running", None, [
            dict(evidence, ref=2), dict(evidence, ref_key="missing", ref=1)])
        self.db.execute("UPDATE execution_events SET payload=? WHERE seq=1",
                        (json.dumps(dict(evidence, output="private", ref=2)),))
        self.assertEqual(store.read(self.db, "job", "one")["events"],
                         [dict(evidence, seq=1), dict(evidence, seq=2)])

    def test_pre_team_version_records(self):
        self.db.execute("""CREATE TABLE execution_records (
            kind TEXT, id TEXT, schema_version INTEGER, version INTEGER,
            status TEXT, team TEXT, PRIMARY KEY (kind, id))""")
        self.db.execute("CREATE TABLE execution_events (kind TEXT, id TEXT, seq INTEGER, event_key BLOB, payload TEXT)")
        self.db.execute("INSERT INTO execution_records VALUES ('job','old',1,2,'running','null')")
        self.db.execute("PRAGMA query_only=ON")
        self.assertIsNone(store.read(self.db, "job", "old")["team_version"])
        self.db.execute("PRAGMA query_only=OFF")
        store.append(self.db, "job", "old", 2, "succeeded", TEAM, [STEP], team_version=9)
        self.assertIsNone(store.read(self.db, "job", "old")["team_version"])
        store.append(self.db, "job", "new", 2, "running", TEAM, [], team_version=9)
        self.assertEqual(store.read(self.db, "job", "new")["team_version"], 9)

    def test_legacy_read_and_transaction(self):
        self.db.execute("CREATE TABLE runs (id TEXT)")
        self.db.execute("PRAGMA user_version=1")
        self.assertIsNone(store.read(self.db, "simulation", "legacy"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0], 1)
        store.init(self.db)
        store.init(self.db)
        self.db.execute("INSERT INTO runs VALUES ('pending')")
        store.append(self.db, "simulation", "pending", 1, "succeeded", None, [STEP])
        self.db.rollback()
        self.assertIsNone(store.read(self.db, "simulation", "pending"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM runs").fetchone()[0], 0)
        self.assertEqual(self.db.execute("PRAGMA user_version").fetchone()[0], 1)
