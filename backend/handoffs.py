"""Read-only team route resolution and preflight against explicit graph edges."""

from .i18n import tr


def validate(design):
    for key, team in design.get("groups", {}).items():
        for field in ("entry_agent", "accepted_input", "expected_output"):
            if not isinstance(team.get(field, ""), str):
                raise ValueError(tr(f"Invalid {field} for {key}.", f"{key}의 {field} 값을 확인하세요."))
        entry = team.get("entry_agent")
        if entry and (entry not in team["agents"] or entry not in design["agents"]):
            raise ValueError(tr(f"Choose a direct member of {key} as its entry agent.",
                                f"{key}의 직속 구성원 중에서 진입 에이전트를 선택하세요."))
    return design


def resolve(design, path):
    """Expand only explicitly named teams. Never infer edges from membership."""
    validate(design)
    if not isinstance(path, list) or not path or any(not isinstance(n, str) for n in path):
        raise ValueError(tr("Choose a path of node IDs.", "노드 ID로 경로를 지정하세요."))
    result = []
    for node in path:
        team = design.get("groups", {}).get(node)
        if team is not None:
            if not team.get("entry_agent"):
                raise ValueError(tr(f"Select an entry agent for {node}.",
                                    f"{node}의 진입 에이전트를 선택하세요."))
            node = team["entry_agent"]
        if node not in design["agents"] and node not in design.get("channels", {}):
            raise ValueError(tr(f"Unknown node {node}.", f"알 수 없는 노드 {node}입니다."))
        result.append(node)
    return result


def preview(design, path, simulation=None):
    """Compare a sequential run with the requested portion of the expanded graph."""
    nodes = resolve(design, path)
    events = [node for node in nodes if node in design["agents"]]
    edges = {(e["source"], e["target"]): e for e in design["connections"]}
    error = None
    if not events or any(node not in design["agents"] for node in nodes[1:]):
        error = tr("Only the first node can be a channel.", "첫 노드만 채널일 수 있습니다.")
    elif len(set(nodes)) != len(nodes):
        error = tr("The run path contains a repeated node.", "실행 경로에 반복되는 노드가 있습니다.")
    handoffs = []
    for index, (source, target) in enumerate(zip(nodes, nodes[1:]), 1):
        edge = edges.get((source, target))
        if not edge:
            error = error or tr(f"Missing connection {source} → {target}.",
                                f"{source} → {target} 연결이 없습니다.")
            break
        team = design.get("groups", {}).get(path[index], {})
        handoffs.append(dict(source=source, target=target,
                             input=team.get("accepted_input") or edge["input"],
                             output=team.get("expected_output") or edge["output"]))
    matches = None
    if simulation is not None:
        steps = simulation.get("steps") if isinstance(simulation, dict) else None
        matches = (not error and isinstance(steps, list)
                   and simulation.get("status") == "succeeded"
                   and all(isinstance(s, dict) for s in steps)
                   and [s.get("agent") for s in steps] == events)
        if not matches:
            error = error or tr("Simulation did not complete the expected sequence.",
                                "시뮬레이션이 예상 순서대로 완료되지 않았습니다.")
    return dict(path=nodes, handoffs=handoffs, events=events, matches=matches,
                live_ready=bool(matches and events == nodes and len(events) <= 32), error=error)


def live_path(design, path, value, mode="sequential"):
    """Always obtain fresh local evidence. A client preview cannot authorize a run."""
    from .designer import simulate

    if not any(team.get("entry_agent") for team in design.get("groups", {}).values()):
        return path
    nodes = resolve(design, path)
    if len(nodes) > 32 or len(set(nodes)) != len(nodes) or any(
            node not in design["agents"] for node in nodes):
        raise ValueError(tr("Select 1–32 distinct agents.", "1–32개 에이전트의 중복 없는 경로를 확인하세요."))
    routes = [nodes]
    if mode in ("parallel", "delegate"):
        # The simulator walks chains. Check each possible branch independently.
        # Workflow still enforces reachability, acyclicity and resource access.
        selected = set(nodes)
        routes = [[e["source"], e["target"]] for e in design["connections"]
                  if e["source"] in selected and e["target"] in selected] or routes
    for route in routes:
        status, steps, _ = simulate(design, route, value)
        report = preview(design, route, {"status": status, "steps": steps})
        if not report["live_ready"]:
            raise ValueError(report["error"])
    return nodes
