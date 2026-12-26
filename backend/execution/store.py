"""Append-only execution events. Writers share the caller's SQLite transaction."""

from hashlib import sha256
import json

from .schema import clean_event, clean_id, clean_status, clean_team


def _columns(db):
    return {row[1] for row in db.execute("PRAGMA table_info(execution_records)")}


def init(db):
    # Separate statements because executescript would commit a pending run/job write.
    db.execute("""
        CREATE TABLE IF NOT EXISTS execution_records (
            kind TEXT NOT NULL CHECK (kind IN ('simulation', 'job')),
            id TEXT NOT NULL,
            schema_version INTEGER NOT NULL,
            version INTEGER,
            status TEXT NOT NULL,
            team TEXT,
            team_version INTEGER,
            PRIMARY KEY (kind, id)
        )""")
    if "team_version" not in _columns(db):
        db.execute("ALTER TABLE execution_records ADD COLUMN team_version INTEGER")
    db.execute("""
        CREATE TABLE IF NOT EXISTS execution_events (
            kind TEXT NOT NULL,
            id TEXT NOT NULL,
            seq INTEGER NOT NULL CHECK (seq > 0),
            event_key BLOB,
            payload TEXT NOT NULL,
            PRIMARY KEY (kind, id, seq),
            UNIQUE (kind, id, event_key),
            FOREIGN KEY (kind, id) REFERENCES execution_records (kind, id)
        )""")


def _key(value):
    # Keys can contain internal identifiers. Persist only a fixed-size digest.
    if isinstance(value, str) and value:
        return sha256(value.encode("utf-8", "surrogatepass")).digest()
    return None


def _version(value):
    return value if type(value) is int and 0 < value < 2**53 else None


def _event(raw, seq):
    event = clean_event(raw)
    if event and "ref" in event and event["ref"] >= seq:
        del event["ref"]
    return event


def append(db, kind, id, version, status, team, events, *, team_version=None):
    """Freeze the initial design and assign contiguous sequence numbers on insert."""
    if kind not in ("simulation", "job") or not clean_id(id):
        raise ValueError("Invalid execution identity")
    init(db)
    # Take the SQLite writer lock before inspecting the stream's current tail.
    db.execute("""
        INSERT INTO execution_records(kind, id, schema_version, version, status, team, team_version)
        VALUES (?, ?, 1, ?, ?, ?, ?)
        ON CONFLICT(kind, id) DO UPDATE SET status = excluded.status
        """, (kind, id, _version(version), clean_status(status), json.dumps(clean_team(team)),
              _version(team_version)))
    known = dict(db.execute(
        "SELECT event_key, seq FROM execution_events WHERE kind=? AND id=? AND event_key IS NOT NULL",
        (kind, id)))
    seq = db.execute(
        "SELECT coalesce(max(seq), 0) FROM execution_events WHERE kind=? AND id=?",
        (kind, id)).fetchone()[0]
    for raw in events:
        if not isinstance(raw, dict):
            continue
        key = _key(raw.get("key"))
        if key in known:
            continue
        if "ref_key" in raw:
            raw = dict(raw, ref=known.get(_key(raw["ref_key"])))
        event = _event(raw, seq + 1)
        if not event:
            continue
        seq += 1
        db.execute("""
            INSERT INTO execution_events(kind, id, seq, event_key, payload)
            VALUES (?, ?, ?, ?, ?)
            """, (kind, id, seq, key, json.dumps(event, allow_nan=False)))
        if key is not None:
            known[key] = seq


def read(db, kind, id, after=0):
    """Return a consistent prefix or delta without migrating a legacy database."""
    if type(after) is not int or not 0 <= after < 2**53:
        raise ValueError("Invalid event cursor")
    if kind not in ("simulation", "job") or not clean_id(id):
        return None
    columns = _columns(db)
    if not columns:
        return None
    team_column = "team_version" if "team_version" in columns else "NULL"
    # Bound the second query to the same snapshot even in autocommit mode.
    row = db.execute(f"""
        SELECT schema_version, version, status, team, {team_column},
               (SELECT coalesce(max(seq), 0) FROM execution_events WHERE kind=? AND id=?)
        FROM execution_records WHERE kind=? AND id=?
        """, (kind, id, kind, id)).fetchone()
    if row is None:
        return None
    schema, version, status, team, team_version, last = row
    if schema != 1:
        raise ValueError("Unsupported execution schema")
    rows = db.execute("""
        SELECT seq, payload FROM execution_events
        WHERE kind=? AND id=? AND seq>? AND seq<=? ORDER BY seq
        """, (kind, id, after, last))
    # Reapply the public allowlist when reading imported database snapshots.
    events = []
    for seq, payload in rows:
        event = _event(json.loads(payload), seq)
        if not event or seq != after + len(events) + 1:
            raise ValueError("Invalid execution event")
        events.append(dict(event, seq=seq))
    return dict(schema=schema, kind=kind, id=id, version=_version(version),
                team_version=_version(team_version),
                status=clean_status(status), team=clean_team(json.loads(team)), events=events)
