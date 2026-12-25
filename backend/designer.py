"""In-memory adapter to the existing desktop and CLI modules."""

from .i18n import tr, korean
import json
from pathlib import Path
import sys

# The desktop modules live in a hyphenated directory and use sibling imports.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent-designer"))
try:
    from analysis import analyze, compare
    from design import agent_access_groups, resolve_access, validate as validate_base
finally:
    sys.path.pop(0)


def _explain_parents(groups):
    """Include the actual child-to-parent links in a rejected move."""
    checked = set()
    for start in groups:
        chain = {}
        key = start
        while key and key not in checked:
            if key in chain or key not in groups:
                label = (tr("Parent cycle", "상위 그룹 순환") if key in chain
                         else tr("Missing parent", "누락된 상위 그룹"))
                raise ValueError(label + " · " + " → ".join([*chain, key]))
            chain[key] = None
            key = groups[key]["parent"]
        checked.update(chain)


def validate(design):
    """Apply the desktop schema first, preserving all optional editor metadata."""
    try:
        validate_base(design)
    except ValueError as exc:
        if str(exc).startswith("Invalid parent group for "):
            _explain_parents(design["groups"])
        raise
    if "skill_library" in design or any("skill_refs" in a for a in design["agents"].values()):
        from . import skills
        skills.validate(design)
    if any({"entry_agent", "accepted_input", "expected_output"}.intersection(g)
           for g in design["groups"].values()):
        from . import handoffs
        handoffs.validate(design)
    return design


def _unique_keys(items):
    # Match analysis.load_design_file, but inspect the original request bytes
    # without accepting a user-provided filename or writing temporary files.
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def parse(body):
    data = json.loads(body.decode("utf-8-sig"), object_pairs_hook=_unique_keys)
    if not isinstance(data, dict):
        raise ValueError(tr("Enter a JSON object.", "JSON 객체를 입력하세요."))
    # Reject unpaired surrogates and non-finite numbers even in custom fields.
    json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return data


def simulate(design, path, value):
    """Walk only the requested path. Never invoke tools or deliver messages."""
    if isinstance(path, list) and any(isinstance(key, str) and key in design.get("groups", {})
                                      for key in path):
        from . import handoffs
        path = handoffs.resolve(design, path)
    agents = design["agents"]
    channels = design["channels"]
    if not isinstance(value, str):
        raise ValueError(tr("Provide a string in the input field.", "input 필드에 문자열을 입력하세요."))
    if not isinstance(path, list) or not path or any(
        not isinstance(node, str) or (node not in agents and node not in channels)
        for node in path
    ):
        raise ValueError(tr("Choose a path using node IDs from the design.", "설계에 있는 노드 ID로 실행 경로를 지정하세요."))
    if len(set(path)) != len(path):
        return "failed", [], tr("The run path contains a repeated node.", "실행 경로에 반복되는 노드가 있습니다.")
    starts_at_channel = path[0] in channels
    if starts_at_channel and len(path) == 1:
        raise ValueError(tr("Select a receiving agent after the channel.", "채널 뒤에 수신 에이전트를 지정하세요."))

    # Desktop simulate() infers the first agent from a required channel.
    # Here the first agent is explicit and a channel is optional.
    edges = {(edge["source"], edge["target"]) for edge in design["connections"]}
    steps = []
    for index, agent in enumerate(path):
        if index == 0 and starts_at_channel:
            continue
        if index:
            source = path[index - 1]
            if agent not in agents or (source, agent) not in edges:
                return "blocked", steps, (f"{source} → {agent} 경로를 실행할 수 없습니다." if korean() else f"Cannot run the path {source} → {agent}.")
        label = agents[agent]["output"] or tr("Result", "처리 결과")
        # Bound the preview so a large input isn't repeated in every step.
        preview = value if len(value) <= 240 else value[:240] + "…"
        output = (f"[가상] {agent} · {label}\n{preview}" if korean() else f"[Simulation] {agent} · {label}\n{preview}")
        steps.append({"agent": agent, "input": value, "output": output})
        value = output
    return "succeeded", steps, None
