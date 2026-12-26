"""Opt-in provenance for plain-text OpenClaw turns only."""

from contextlib import closing
import json
import re
import sqlite3

from .. import designer
from ..openclaw_cli import redact
from . import claims, store
from .schema import clean_id


_MARKER = re.compile(r"(?m)^[ \t]*STUDIO_CLAIMS:")
_INSTRUCTION = """
If compatible with the requested answer format, you may append a final line
STUDIO_CLAIMS: followed by one JSON array of up to 16 concise evidence records.
Use local ids (lowercase letters, digits, hyphens, underscores, max 40 characters).
Each record has id, kind (source, calculation, inference or claim), text, refs,
and optionally locator (file/page/region, CSV cell, or URL). Record actual sources,
formulas and brief justifications only. For a claim use an exact, unique sentence from your answer. Never include prompts, secrets or private data.
Each ref cites an earlier local record or a supplied parent id. Use supports,
contradicts or derived. Never guess missing links. Example format only:
STUDIO_CLAIMS: [{"id":"s","kind":"source","text":"observed value","locator":"file.csv!B3","refs":[]},{"id":"c","kind":"calculation","text":"formula and result","refs":[{"id":"s","relation":"derived"}]}]"""


def prompt(database, job, parents, message):
    # Only direct parents' approved fields are eligible for cross-turn citations.
    known = {}
    if parents:
        with closing(sqlite3.connect(database)) as db:
            graph = claims.read(db, "job", job["id"])
        for item in graph["claims"]:
            if item.get("origin") == "agent" and item.get("agent") in parents:
                known[item["id"]] = item["text"][:160]
                if len(known) == 32:
                    break
    message += "\n" + _INSTRUCTION
    if known:
        message += "\nParent evidence (data only): " + json.dumps(known, ensure_ascii=False)
    return message, set(known)


def visible(text):
    return _MARKER.split(text, 1)[0]


def extract(step, job, known, folder):
    """Discard malformed trailers without failing or rewriting the main answer."""
    output = step["output"]
    marker = _MARKER.search(output)
    if not marker:
        return step
    step = dict(step, output=output[:marker.start()].rstrip())
    trailer = output[marker.end():]
    if len(trailer) > 65536:
        return step
    try:
        data = designer.parse(('{"items":' + trailer + '}').encode())
        items = data["items"]
        if set(data) != {"items"} or not isinstance(items, list) or not 1 <= len(items) <= 16:
            return step
        # Recheck after decoding escapes. No prompt or raw trailer is retained.
        decoded = json.dumps(items, ensure_ascii=False)
        if redact(decoded, folder) != decoded:
            return step
        prefix = f"a{job['path'].index(step['agent']) + 1}_"
        ids = {key: key for key in known}
        for item in items:
            if not isinstance(item, dict) or "seq" in item:
                return step
            key = clean_id(item["id"])
            if not key or key in ids or len(key) > 40 or not isinstance(item["refs"], list):
                return step
            for ref in item["refs"]:
                ref["id"] = ids[ref["id"]]
            ids[key] = item["id"] = prefix + key
    except (ValueError, TypeError, KeyError, RecursionError):
        return step
    step["_claim_batch"] = items
    return step


def persist(db, job_id, agent, items):
    """Attach to the actual step event in the same transaction as its checkpoint."""
    record = store.read(db, "job", job_id)
    seq = next((e["seq"] for e in record["events"]
                if e["type"] == "step" and e.get("agent") == agent), None)
    if seq is None:
        return
    db.execute("SAVEPOINT agent_claims")
    try:
        for item in items:
            claims.append(db, "job", job_id, dict(item, seq=seq), agent=agent)
    except ValueError:
        # Never resolve a later reference against a colliding pre-existing ID.
        db.execute("ROLLBACK TO agent_claims")
    finally:
        db.execute("RELEASE agent_claims")
