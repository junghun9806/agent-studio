"""JSON endpoints and SQLite persistence, independent of the HTTP transport."""

from .i18n import tr
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from . import designer, board, adaptive_api, membership
from .execution import capture, claims, store
from .execution.history import history
from .openclaw_cli import RuntimeErrorResponse


_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version > 0),
    design TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS loop_profiles (
    project_id TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    version INTEGER NOT NULL, revision INTEGER NOT NULL, config TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY NOT NULL,
    project_id TEXT NOT NULL REFERENCES projects(id),
    version INTEGER NOT NULL,
    design TEXT NOT NULL,
    path TEXT NOT NULL,
    input TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('succeeded', 'blocked', 'failed')),
    steps TEXT NOT NULL,
    error TEXT
);
CREATE INDEX IF NOT EXISTS runs_by_project ON runs(project_id);
CREATE TABLE IF NOT EXISTS openclaw_jobs (
    id TEXT PRIMARY KEY, status TEXT NOT NULL, record TEXT NOT NULL
);
PRAGMA user_version = 1;
"""


def _version(data):
    version = data.get("version")
    if type(version) is not int or version < 1:
        raise ValueError(tr("Use a positive integer for the saved version.", "저장 버전을 양의 정수로 지정하세요."))
    return version


def _read_run(row):
    run = dict(row)
    for field in ("design", "path", "steps"):
        run[field] = json.loads(run[field])
    run.update(json.loads(run.pop("details") or "{}"))
    return run


class Service:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db:
            if db.execute("PRAGMA user_version").fetchone()[0] > 1:
                raise ValueError(tr("This database was created with a newer version.", "새 버전에서 만든 데이터베이스입니다."))
            db.executescript(_SCHEMA + board.SCHEMA + membership.SCHEMA + adaptive_api.SCHEMA)
            store.init(db)
            db.executescript(claims.SCHEMA)

    def _connect(self):
        db = sqlite3.connect(self.db_path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def request(self, method, path, body: bytes = b"", *, owner=False, live=False):
        try:
            if path.startswith("/api/openclaw/"):
                from .runtime import Runtime
                return Runtime(self.db_path).request(method, path.removeprefix("/api/openclaw"), body)
            if method == "POST" and path == "/api/designs/analyze":
                return 200, designer.analyze(designer.validate(designer.parse(body)))
            if method == "POST" and path == "/api/designs/compare":
                data = designer.parse(body)
                return 200, designer.compare(
                    designer.validate(data.get("before")),
                    designer.validate(data.get("after")),
                )
            if method == "POST" and path in adaptive_api.PREVIEWS:
                return 200, adaptive_api.preview(path, designer.parse(body))
            with closing(self._connect()) as db, db:
                match = adaptive_api.PROJECT.fullmatch(path)
                if match:
                    return adaptive_api.handle(db, self.db_path, *match.groups(), method, body, owner, live)
                return self._dispatch(db, method, path, body)
        except membership.Missing as exc:
            return 404, {"error": str(exc)}
        except (membership.Conflict, claims.Conflict) as exc:
            return 409, {"error": str(exc)}
        except RuntimeErrorResponse as exc:
            return exc.status, {"error": str(exc)}
        except (ValueError, RecursionError) as exc:
            message = str(exc).encode("utf-8", "replace").decode("utf-8")
            return 422, {"error": message}
        except sqlite3.Error:
            return 503, {"error": tr("Cannot access the database. Try again later.", "데이터베이스에 접근하지 못했습니다. 잠시 후 다시 시도하세요.")}

    def _dispatch(self, db, method, path, body):
        match = re.fullmatch(r"/api/claims/(simulation|job)/([a-f0-9]{32})", path)
        if match and method in ("GET", "POST"):
            if method == "POST":
                data = designer.parse(body)
                db.execute("BEGIN IMMEDIATE")
                result = claims.append(db, *match.groups(), data)
            else:
                db.execute("BEGIN")
                result = claims.read(db, *match.groups())
            if result is None:
                return 404, {"error": tr("Execution not found.", "실행 기록을 찾을 수 없습니다.")}
            return 200, result

        match = re.fullmatch(r"/api/execution/(simulation|job)/([a-f0-9]{32})(?:/([0-9]{1,16}))?", path)
        if match and method == "GET":
            db.execute("BEGIN")
            record = history(db, match[1], match[2], int(match[3] or 0))
            if record is None:
                return 404, {"error": tr("Execution not found.", "실행 기록을 찾을 수 없습니다.")}
            return 200, record

        match = re.fullmatch(r"/api/projects/([a-f0-9]{32})/board/([1-9][0-9]{0,17})(?:/([0-9]{1,18}))?", path)
        if match and (method == "GET" or (method == "POST" and match[3] is None)):
            return board.handle(db, match[1], int(match[2]), int(match[3] or 0), method, body)
        if path == "/api/projects":
            if method == "GET":
                rows = db.execute("SELECT id, name, version FROM projects ORDER BY rowid DESC")
                return 200, {"projects": [dict(row) for row in rows]}
            if method == "POST":
                design = designer.validate(designer.parse(body))
                project_id = uuid4().hex
                db.execute(
                    "INSERT INTO projects(id, name, version, design) VALUES (?, ?, 1, ?)",
                    (project_id, design["name"], json.dumps(design, ensure_ascii=False)),
                )
                return 201, {"id": project_id, "version": 1, "design": design}

        match = re.fullmatch(r"/api/projects/([a-f0-9]{32})/loop", path)
        if match and method in ("GET","PUT"):
            return self._loop_profile(db,match[1],method,body)

        match = re.fullmatch(r"/api/projects/([^/]+)(/runs)?", path)
        if match:
            project_id, runs = match.groups()
            if method in ("GET", "POST" if runs else "PUT"):
                return self._project(db, project_id, bool(runs), method, body)

        match = re.fullmatch(r"/api/runs/([^/]+)", path)
        if match and method == "GET":
            row = db.execute(
                "SELECT runs.*, details FROM runs LEFT JOIN run_details ON run_id = runs.id "
                "WHERE runs.id = ?", (match[1],)
            ).fetchone()
            if row is None:
                return 404, {"error": tr("Run not found.", "실행 기록을 찾을 수 없습니다.")}
            return 200, _read_run(row)
        return 404, {"error": tr("Requested API not found.", "요청한 API를 찾을 수 없습니다.")}

    def _loop_profile(self,db,pid,method,body):
        from . import workflow, quality
        if method=="PUT":
            db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT version,design FROM projects WHERE id=?",(pid,)).fetchone()
        if not row:
            return 404,{"error":tr("Project not found.", "프로젝트를 찾을 수 없습니다.")}
        saved=db.execute("SELECT version,revision,config FROM loop_profiles WHERE project_id=?",(pid,)).fetchone()
        revision=saved["revision"] if saved else 0
        if method=="GET":
            return 200,dict(revision=revision,version=saved["version"] if saved else row["version"],
                            config=json.loads(saved["config"]) if saved else None)
        data=designer.parse(body)
        if (_version(data)!=row["version"] or type(data.get("revision")) is not int
                or data["revision"]!=revision):
            return 409,{"error":tr("Project or review settings changed. Reload them.", "프로젝트나 검토 설정이 변경되었습니다. 다시 불러오세요.")}
        try:
            plan=workflow.Workflow(json.loads(row["design"]),data.get("path"),"parallel")
            config=dict(path=plan.path,loop=quality.policy(data.get("loop"),plan))
        except workflow.Problem as exc:
            return exc.status,{"error":str(exc)}
        db.execute("INSERT OR REPLACE INTO loop_profiles VALUES(?,?,?,?)",
                   (pid,row["version"],revision+1,json.dumps(config,ensure_ascii=False)))
        return 200,dict(version=row["version"],revision=revision+1,config=config)

    def _project(self, db, project_id, runs, method, body):
        if method != "GET":
            data = designer.parse(body)
            version = _version(data)
            # Acquire the write lock before reading the version, including for
            # simulations, so the run snapshot and the version always agree.
            db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT version, design FROM projects WHERE id = ?", (project_id,)
        ).fetchone()
        if row is None:
            return 404, {"error": tr("Project not found.", "프로젝트를 찾을 수 없습니다.")}
        if method == "GET":
            if runs:
                rows = db.execute(
                    "SELECT runs.*, details FROM runs LEFT JOIN run_details ON run_id = runs.id "
                    "WHERE project_id = ? ORDER BY runs.rowid DESC", (project_id,)
                )
                return 200, {"runs": [_read_run(item) for item in rows]}
            return 200, {"id": project_id, "version": row["version"], "design": json.loads(row["design"])}
        if row["version"] != version:
            return 409, {"error": tr("The saved version changed. Reload the latest version.", "저장된 버전이 변경되었습니다. 최신 버전을 다시 불러오세요.")}
        if runs:
            return self._create_run(db, project_id, row, data)

        design = designer.validate(data.get("design"))
        membership.invalidate(db, project_id)
        db.execute(
            "UPDATE projects SET version = version + 1, name = ?, design = ? WHERE id = ?",
            (design["name"], json.dumps(design, ensure_ascii=False), project_id),
        )
        return 200, {"id": project_id, "version": version + 1, "design": design}

    def _create_run(self, db, project_id, row, data):
        trace_claims = claims.requested(data)
        design = json.loads(row["design"])
        path, value = data.get("path"), data.get("input")
        status, steps, error, details = adaptive_api.simulate(db, project_id, design, data)
        if trace_claims:
            details["trace_claims"] = True
        run_id = uuid4().hex
        db.execute(
            """INSERT INTO runs(id, project_id, version, design, path, input, status, steps, error)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (run_id, project_id, row["version"], row["design"], json.dumps(path),
             value, status, json.dumps(steps, ensure_ascii=False), error),
        )
        db.execute("INSERT INTO run_details VALUES (?, ?)", (run_id, json.dumps(details, ensure_ascii=False)))
        run = {
            **details, "id": run_id, "project_id": project_id, "version": row["version"],
            "design": design, "path": path, "input": value, "status": status,
            "steps": steps, "error": error,
        }
        team = membership.snapshot(db, project_id)
        snapshot = {**design, "members": team["members"]}
        capture.simulation(db, {**run, "design": snapshot, "team_version": team["version"]})
        return 200, run
