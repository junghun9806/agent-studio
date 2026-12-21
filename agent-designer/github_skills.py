"""Browse public GitHub repositories and download a skill at a pinned commit."""

import base64
import json
import os
import re
import subprocess
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+")
COMMIT = re.compile(r"[0-9a-f]{40}")
RESERVED = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]", re.I)
MAX_FILES = 24
MAX_BYTES = 4 * 1024 * 1024
MAX_MARKDOWN_BYTES = 512 * 1024
MAX_RESPONSE_BYTES = 12 * 1024 * 1024
FRONTMATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", re.S)


def skill_description(content):
    metadata = FRONTMATTER.match(content.lstrip("\ufeff"))
    if not metadata:
        return ""
    field = re.search(r"^description:[ \t]*([^\r\n]*)(?:\r?\n((?:[ \t]+[^\r\n]*(?:\r?\n|$))*))?",
                      metadata[1], re.M)
    if not field:
        return ""
    value = field[1].strip()
    if re.fullmatch(r"[>|][0-9+-]{0,2}", value) or not value:
        value = field[2] or ""
    if value.startswith('"') and value.endswith('"'):
        try:
            value = json.loads(value)
        except ValueError:
            value = value[1:-1]
    elif value.startswith("'") and value.endswith("'"):
        value = value[1:-1].replace("''", "'")
    value = " ".join(value.split())
    return value if len(value) <= 220 else value[:219].rstrip() + "…"


def safe_path(path):
    return isinstance(path, str) and all(
        part and part.casefold() not in (".", "..", ".git") and not part.endswith((" ", "."))
        and not re.search(r'[\x00-\x1f<>:"\\|?*]', part)
        and not RESERVED.fullmatch(part.split(".", 1)[0].rstrip(" "))
        for part in path.split("/")
    )


def validate_bundle(source):
    if (
        not isinstance(source, dict)
        or not isinstance(source.get("repository"), str) or not REPOSITORY.fullmatch(source["repository"])
        or not isinstance(source.get("revision"), str) or not COMMIT.fullmatch(source["revision"])
        or not safe_path(source.get("path")) or source["path"].split("/")[-1] != "SKILL.md"
        or not isinstance(source.get("files"), dict) or len(source["files"]) >= MAX_FILES
    ):
        raise ValueError("Invalid GitHub skill source.")
    paths = {"skill.md"}
    directories = set()
    total = 0
    for path, encoded in source["files"].items():
        if not safe_path(path) or not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_BYTES + 2) // 3):
            raise ValueError("Invalid supporting file in GitHub skill.")
        normalized = path.casefold()
        parts = normalized.split("/")
        ancestors = {"/".join(parts[:i]) for i in range(1, len(parts))}
        if normalized in paths or normalized in directories or paths.intersection(ancestors):
            raise ValueError("Conflicting file paths in GitHub skill.")
        paths.add(normalized)
        directories.update(ancestors)
        total += len(base64.b64decode(encoded, validate=True))
        if total > MAX_BYTES:
            raise ValueError("The GitHub skill exceeds the 4 MB import limit.")


def api(path, params=None):
    url = "https://api.github.com/" + path
    if params:
        url += "?" + urlencode(params)
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "Research-Agent-Studio"}
    curl = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32" / "curl.exe"
    if os.name == "nt" and curl.is_file():
        # Use Windows' HTTPS trust store, including certificates configured by the network administrator.
        try:
            result = subprocess.run(
                [str(curl), "--disable", "--silent", "--show-error", "--location", "--proto", "=https",
                 "--proto-redir", "=https", "--max-time", "12", "--max-filesize", str(MAX_RESPONSE_BYTES),
                 "--header", f"Accept: {headers['Accept']}", "--user-agent", headers["User-Agent"],
                 "--write-out", "\n%{http_code}", "--", url],
                capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as error:
            raise OSError("The GitHub request timed out.") from error
        if result.returncode:
            raise OSError(result.stderr.decode("utf-8", errors="replace").strip() or "GitHub connection failed.")
        body, _, status = result.stdout.rpartition(b"\n")
        if status == b"429" or (status == b"403" and b"rate limit" in body.lower()):
            raise ValueError("GitHub's public request limit was reached. Try again later.")
        if status != b"200":
            raise ValueError(f"GitHub returned HTTP {status.decode('ascii', errors='replace')}. Check the repository or try again.")
        return json.loads(body)
    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=12) as response:
            data = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as error:
        if error.code == 429 or (error.code == 403 and (
            error.headers.get("X-RateLimit-Remaining") == "0" or error.headers.get("Retry-After")
        )):
            raise ValueError("GitHub's public request limit was reached. Try again later.") from error
        raise ValueError(f"GitHub returned HTTP {error.code}. Check the repository or try again.") from error
    if len(data) > MAX_RESPONSE_BYTES:
        raise ValueError("The GitHub response is too large to browse in Studio.")
    return json.loads(data)


def search_repositories(query=""):
    direct = query.removeprefix("https://github.com/").rstrip("/").removesuffix(".git")
    if query and REPOSITORY.fullmatch(direct):
        return [api(f"repos/{direct}")]
    if query:
        return api("search/repositories", {
            "q": f"{query} skill in:name,description,readme archived:false", "per_page": 20,
        })["items"]
    since = (date.today() - timedelta(days=90)).isoformat()
    return api("search/repositories", {
        "q": f"topic:openclaw-skills pushed:>={since} archived:false",
        "sort": "stars", "order": "desc", "per_page": 8,
    })["items"]


def list_skills(repository):
    name = repository["full_name"]
    if not REPOSITORY.fullmatch(name):
        raise ValueError("Invalid GitHub repository name.")
    branch = quote(repository["default_branch"], safe="")
    commit = api(f"repos/{name}/commits/{branch}")
    revision = commit["sha"]
    if not COMMIT.fullmatch(revision):
        raise ValueError("GitHub returned an invalid revision.")
    tree_sha = commit["commit"]["tree"]["sha"]
    if not COMMIT.fullmatch(tree_sha):
        raise ValueError("GitHub returned an invalid file tree.")
    tree = api(f"repos/{name}/git/trees/{tree_sha}", {"recursive": 1})
    if tree.get("truncated"):
        raise ValueError("This repository is too large to browse. Import a downloaded SKILL.md from a specific folder.")
    entries = tree["tree"]
    paths = sorted(entry["path"] for entry in entries
                   if entry["type"] == "blob" and entry["mode"] in ("100644", "100755")
                   and entry["path"].split("/")[-1] == "SKILL.md" and safe_path(entry["path"]))
    return revision, entries, paths


def read_blob(repository, entry):
    if not COMMIT.fullmatch(entry["sha"]):
        raise ValueError("This skill contains an unsupported Git object.")
    blob = api(f"repos/{repository}/git/blobs/{entry['sha']}")
    raw = base64.b64decode("".join(blob["content"].split()), validate=True)
    if len(raw) != entry["size"] or raw.startswith(b"version https://git-lfs.github.com/spec/v1\n"):
        raise ValueError("A skill file could not be downloaded as a regular Git file.")
    return raw


def preview_skill(repository, entries, path):
    entry = next((entry for entry in entries if entry["path"] == path), None)
    if not entry or entry["size"] > MAX_MARKDOWN_BYTES:
        raise ValueError("SKILL.md preview is unavailable.")
    return skill_description(read_blob(repository, entry).decode("utf-8-sig"))


def download_skill(repository, revision, entries, path):
    prefix = path.rpartition("/")[0]
    prefix = prefix + "/" if prefix else ""
    # Separate nested skills so choosing a parent folder imports only its own bundle.
    nested = tuple(entry["path"][:-len("SKILL.md")] for entry in entries
                   if entry["path"] != path and entry["path"].startswith(prefix)
                   and entry["path"].endswith("/SKILL.md"))
    selected = [entry for entry in entries
                if entry["path"].startswith(prefix) and not entry["path"].startswith(nested)]
    if any(entry["mode"] in ("120000", "160000") for entry in selected):
        raise ValueError("This skill folder contains a symbolic link or Git submodule.")
    files = [entry for entry in selected if entry["type"] == "blob" and entry["mode"] in ("100644", "100755")]
    if len(files) > MAX_FILES or sum(entry["size"] for entry in files) > MAX_BYTES:
        raise ValueError("Choose a skill folder with at most 24 files and 4 MB of content.")
    source = {"repository": repository, "revision": revision, "path": path, "files": {}}
    content = None
    for entry in files:
        relative = entry["path"][len(prefix):]
        if not safe_path(relative):
            raise ValueError("This skill contains an unsupported file path.")
        if relative == "SKILL.md" and entry["size"] > MAX_MARKDOWN_BYTES:
            raise ValueError("SKILL.md exceeds the 512 KB import limit.")
        raw = read_blob(repository, entry)
        if relative == "SKILL.md":
            content = raw.decode("utf-8-sig")
        else:
            source["files"][relative] = base64.b64encode(raw).decode("ascii")
    if not content or not content.strip():
        raise ValueError("The selected folder needs a readable SKILL.md.")
    validate_bundle(source)
    frontmatter = FRONTMATTER.match(content)
    title = re.search(r"(?m)^name:[ \t]*([^\r\n]+)", frontmatter[1]) if frontmatter else None
    fallback = prefix.rstrip("/").split("/")[-1] or repository.rsplit("/", 1)[-1]
    name = re.sub(r"[^a-z0-9-]+", "-", (title[1] if title else fallback).lower()).strip("-")[:48] or "github-skill"
    if not safe_path(name):
        name = f"{name}-skill"
    return name, content, source


def source_url(source):
    return f"https://github.com/{source['repository']}/blob/{source['revision']}/{quote(source['path'])}"
