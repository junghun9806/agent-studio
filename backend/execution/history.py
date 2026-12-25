"""Read one execution without contacting a worker or modifying its history."""

from contextlib import closing
import json
import re
import sqlite3

from . import capture, store


def _legacy(db, kind, identifier, after):
    if kind == "simulation":
        row = db.execute(
            "SELECT version, status, design, path, steps, details FROM runs "
            "LEFT JOIN run_details ON run_id = runs.id WHERE runs.id = ?", (identifier,)
        ).fetchone()
        if not row:
            return None
        version, status, design, path, steps, details = row
        design = json.loads(design)
        # Imported design extensions are not a saved membership snapshot.
        design.pop("members", None)
        run = dict(json.loads(details or "{}"), id=identifier, version=version, status=status,
                   design=design, path=json.loads(path), steps=json.loads(steps))
        team, events = capture.simulation_data(run)
    else:
        row = db.execute("SELECT status, record FROM openclaw_jobs WHERE id=?", (identifier,)).fetchone()
        if not row:
            return None
        status, record = row
        job = json.loads(record)
        version = job.get("version")
        job.update(id=identifier, status=status)
        # Today's project may be unrelated to the deployed historical job.
        team, events = capture.job_data(job)

    # Apply identical validation, deduplication and evidence resolution on
    # legacy reads without backfilling the source or claiming a live snapshot.
    with closing(sqlite3.connect(":memory:")) as scratch:
        store.append(scratch, kind, identifier, version, status, team, events)
        return store.read(scratch, kind, identifier, after)


def history(db, kind, identifier, after=0):
    if (kind not in ("simulation", "job") or not isinstance(identifier, str)
            or not re.fullmatch(r"[a-f0-9]{32}", identifier)
            or type(after) is not int or not 0 <= after < 2**53):
        return None
    try:
        record = store.read(db, kind, identifier, after)
        return record if record is not None else _legacy(db, kind, identifier, after)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError, OverflowError):
        # Never return a parser error containing private historical content.
        return None
