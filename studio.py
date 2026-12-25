"""Local Agent Studio launchers. No third-party runtime dependencies."""
from backend.i18n import language, korean, tr
import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
from urllib.parse import urlsplit

from backend.service import Service
from backend.examples import published
from agent_tools import serve_stdio, tools, invoke

ROOT = Path(__file__).resolve().parent
DB = ROOT / "data" / "studio.sqlite3"
MAX_SIZE = 16 * 1024 * 1024
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json"}


def asset(path):
    if path.startswith("/examples/") and path in {f"/examples/{key}.json" for key in published()}:
        return ROOT / "agent-designer" / "examples" / ("ko" if korean() else "") / Path(path).name
    if path == "/":
        path = "/index.html"
    if re.fullmatch(r"/(?:lab|execution)/[a-z0-9-]+\.(?:js|css)", path):
        return ROOT / "frontend" / path[1:]
    if re.fullmatch(r"/[a-zA-Z0-9_-]+\.(?:js|css|html)", path):
        return ROOT / "frontend" / path[1:]


class Handler(BaseHTTPRequestHandler):
    timeout = 20

    def reply(self, status, payload, content_type="application/json"):
        if not isinstance(payload, bytes):
            payload = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def handle_request(self):
        lang = self.headers.get("X-Studio-Language")
        token = language.set(lang if lang in ("ko", "en") else None)
        try:
            return self._handle_request()
        finally:
            language.reset(token)

    def _handle_request(self):
        host = self.headers.get("Host")
        port = self.server.server_port
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if host not in allowed or self.headers.get("Origin", "http://" + host) != "http://" + host:
            return self.reply(403, {"error": "Use the local Studio URL."})
        path = urlsplit(self.path).path
        access = getattr(self.server, "access", None)
        if access and path.startswith("/api/") and not secrets.compare_digest(
                self.headers.get("Authorization", "").encode(), ("Bearer " + access).encode()):
            return self.reply(401, {"error": tr("Open the private URL printed in the server terminal.", "서버 터미널에 표시된 전용 주소를 열어 주세요.")})
        body = b""
        if self.command != "GET":
            if self.headers.get_content_type() != "application/json":
                return self.reply(415, {"error": "Expected application/json."})
            size = self.headers.get("Content-Length", "")
            if not re.fullmatch(r"[0-9]{1,9}", size) or int(size) > MAX_SIZE:
                return self.reply(413, {"error": "Send a JSON body up to 16 MiB."})
            body = self.rfile.read(int(size))
        if path == "/api/health" and self.command == "GET":
            return self.reply(200, {"status": "ok"})
        if path.startswith("/api/"):
            return self.reply(*self.server.service.request(
                self.command, path, body, owner=True, live=bool(access)))
        file = asset(path)
        if file and file.is_file() and self.command == "GET":
            return self.reply(200, file.read_bytes(), TYPES[file.suffix])
        self.reply(404, {"error": "Unknown path."})

    do_GET = do_POST = do_PUT = handle_request


def copy_db(source, target):
    """Take a consistent SQLite snapshot, always into a new file."""
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
        if src.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise ValueError("Unknown Studio schema.")
        for table in ("projects", "runs"):
            src.execute(f"SELECT id, version, design FROM {table} LIMIT 0")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.touch(exist_ok=False, mode=0o600)
        try:
            with closing(sqlite3.connect(target)) as dest:
                src.backup(dest)
                if dest.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("Invalid snapshot.")
        except BaseException:
            target.unlink(missing_ok=True)
            raise


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("serve", "mcp", "tool", "backup", "restore"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--db", type=Path, default=DB)
        if name == "serve":
            cmd.add_argument("--port", type=int, default=8765)
        if name in ("backup", "restore"):
            cmd.add_argument("snapshot", type=Path)
        if name == "tool":
            cmd.add_argument("name", choices=["list", *tools])
            cmd.add_argument("arguments", nargs="?", default="{}", help="JSON object, or - for stdin")
        if name == "mcp":
            cmd.add_argument("--read-only", action="store_true", help="Expose only inspection and preview tools")
    args = parser.parse_args()
    if args.command in ("backup", "restore"):
        if args.command == "backup":
            copy_db(args.db, args.snapshot)
        else:
            copy_db(args.snapshot, args.db)
        return
    service = Service(args.db)
    if args.command == "serve":
        with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
            server.service = service
            server.access = secrets.token_urlsafe(32) if os.getenv("STUDIO_OPENCLAW_ENABLED") == "1" else None
            if server.access and args.db.resolve() == DB:
                from backend.account import account_root
                from backend.runtime import Runtime, read
                rt = Runtime(args.db)
                with rt.lock():
                    if read(rt.active).get("auth_method") == "siwc" and not rt.running() and not rt.current():
                        account_root(promote=True)
            fragment = "#access=" + server.access if server.access else ""
            url = f"http://127.0.0.1:{server.server_port}{fragment}"
            if os.getenv("STUDIO_SERVICE") == "1":
                # systemd creates a per-user 0700 runtime directory. Keep the URL out of journalctl.
                target = Path(os.environ["RUNTIME_DIRECTORY"]) / "access-url"
                file_temp = target.with_suffix("." + secrets.token_hex(8))
                with file_temp.open("x") as file:
                    file.write(url + "\n")
                file_temp.replace(target)
                print("Studio ready. Run ./scripts/studio-service.sh url", flush=True)
            else:
                print(f"Agent Studio  {url}", flush=True)
            server.serve_forever()
    elif args.command == "mcp":
        serve_stdio(service, args.read_only)
    else:
        if args.name == "list":
            result = {"tools": list(tools.values())}
        else:
            from backend.designer import parse
            body = sys.stdin.buffer.read() if args.arguments == "-" else args.arguments.encode()
            result = invoke(service, args.name, parse(body))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int("error" in result and result.get("http_status", 200) >= 400)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, sqlite3.Error) as exc:
        sys.exit(str(exc))
