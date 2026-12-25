"""Explicit example permissions shared by roadmap jobs, HTTP and MCP."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "agent-designer" / "examples"
SAMPLES = {"1.5": "nested-teams"}


def paths(name):
    return tuple(f"agent-designer/examples/{lang}{name}.json" for lang in ("","ko/"))


def published():
    names = ["task-review","experiment-analysis","parallel-review"]
    for name in (*SAMPLES.values(), "research-handoffs", "chart-comparison"):
        if all(p.is_file() and not p.is_symlink() for p in (ROOT/(name+".json"),ROOT/"ko"/(name+".json"))):
            names.append(name)
    return names
