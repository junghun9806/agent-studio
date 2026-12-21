"""Discover model IDs through the installed OpenClaw runtime."""

import json
import shutil
import subprocess
from pathlib import Path

from design import ROOT


PROVIDERS = {"OpenAI (GPT)": "openai", "Anthropic (Claude)": "anthropic", "Manual": ""}


def bundled_models(provider):
    manifest = ROOT / ".openclaw-runtime/node_modules/openclaw/dist/extensions" / provider / "openclaw.plugin.json"
    try:
        config = json.loads(manifest.read_text(encoding="utf-8-sig"))
        entries = config["modelCatalog"]["providers"][provider]["models"]
    except (OSError, ValueError, KeyError, TypeError):
        return ()
    return tuple(dict.fromkeys(
        f"{provider}/{row['id']}" for row in entries
        if isinstance(row, dict) and isinstance(row.get("id"), str) and "text" in row.get("input", ["text"])
    ))


def launcher_command():
    launcher = ROOT / "research-openclaw.mjs"
    if not launcher.is_file():
        cli = shutil.which("openclaw")
        if not cli:
            raise OSError("OpenClaw is unavailable.")
        return [cli]
    node = shutil.which("node")
    if not node:
        bundled = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe"
        node = str(bundled) if bundled.is_file() else None
    if not node:
        raise OSError("Node.js is unavailable.")
    return [node, str(launcher)]


def installed_models(provider):
    result = subprocess.run(
        [*launcher_command(), "models", "list", "--all", "--provider", provider, "--json"],
        cwd=ROOT, capture_output=True, encoding="utf-8", timeout=45, check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    rows = json.loads(result.stdout)["models"]
    return tuple(dict.fromkeys(
        row["key"] for row in rows
        if isinstance(row, dict) and isinstance(row.get("key"), str) and row["key"].startswith(provider + "/")
        and "text" in row.get("input", ["text"])
    ))
