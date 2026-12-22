"""Small, deterministic navigation hints for pinned roadmap sources."""
import re
from pathlib import Path

ROLES = {
    "app.js":"editor and navigation", "graph.js":"graph and tree model",
    "manage.js":"group and resource management", "index.html":"page structure",
    "style.css":"layout", "ko.js":"translations", "openclaw.js":"live jobs UI",
    "workflow.py":"routing", "runtime.py":"worker and gateway", "deployment.py":"deployment",
}


def describe(name, source):
    file = Path(name).name
    lines = source.splitlines()
    if file.endswith(".html"):
        pattern = r'\bid="([\w-]+)"'
    elif file.endswith(".css"):
        pattern = r'^\s*([.#][\w-]+)'
    else:
        pattern = r'^\s*(?:export )?(?:async )?(?:function|def|class) ([a-zA-Z_]\w*)'
    symbols = {}
    for n,line in enumerate(lines,1):
        match = re.search(pattern,line)
        if match:
            symbols.setdefault(match[1][:64],n)
    role = ROLES.get(file,"regression tests")
    return dict(role=role,lines=len(lines),landmarks=list(f"{key}@{n}" for key,n in symbols.items())[:48])
