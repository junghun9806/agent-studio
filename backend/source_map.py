"""Small, deterministic navigation hints for pinned roadmap sources."""
import ast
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


def _imports(source, package, modules):
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in modules:
                    yield modules[alias.name]
        elif isinstance(node, ast.ImportFrom):
            parts = []
            if node.level:
                if node.level > len(package):
                    continue
                parts = package[:len(package) - node.level + 1]
            if node.module:
                parts.append(node.module)
            base = ".".join(parts)
            for alias in node.names:
                # Prefer an explicitly supplied submodule over a package attribute.
                child = f"{base}.{alias.name}"
                if child in modules:
                    yield modules[child]
                elif base in modules:
                    yield modules[base]


def _cycle_groups(graph):
    # Kosaraju's two traversals group overlapping cycles without enumerating
    # every possible loop. Explicit stacks also handle long dependency chains.
    reverse = {path: [] for path in graph}
    for path, targets in graph.items():
        for target in targets:
            reverse[target].append(path)

    seen = set()
    finished = []
    for root in graph:
        stack = [(root, False)]
        while stack:
            path, exiting = stack.pop()
            if exiting:
                finished.append(path)
            elif path not in seen:
                seen.add(path)
                stack.append((path, True))
                stack.extend((target, False) for target in graph[path])

    groups = []
    while finished:
        root = finished.pop()
        if root not in seen:
            continue
        group = []
        stack = [root]
        while stack:
            path = stack.pop()
            if path in seen:
                seen.remove(path)
                group.append(path)
                stack.extend(reverse[path])
        if len(group) > 1 or root in graph[root]:
            groups.append(sorted(group))
    return sorted(groups)


def dependency_report(sources):
    """Map backend/*.py paths (including subpackages) to direct local imports.

    Only explicit AST imports resolving within the supplied sources count.
    Cycles are sorted strongly connected groups, including self-imports.
    Invalid Python raises SyntaxError instead of returning an incomplete graph.
    """
    modules = {}
    packages = {}
    for path in sorted(sources):
        file = Path(path)
        if file.suffix != ".py" or file.parts[0] != "backend" or ".." in file.parts:
            continue
        package = list(file.parent.parts)
        packages[path] = package
        parts = package if file.name == "__init__.py" else [*package, file.stem]
        modules[".".join(parts)] = path

    dependencies = {
        path: sorted(set(_imports(sources[path], package, modules)))
        for path, package in packages.items()
    }
    return {"dependencies": dependencies, "cycles": _cycle_groups(dependencies)}
