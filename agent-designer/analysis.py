"""Inspect saved Studio designs without running agents or opening resource files."""

import json
from collections import deque
from pathlib import Path

from design import resolve_access, validate


def load_design_file(path):
    def unique_keys(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    design = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
    try:
        return validate(design)
    except (KeyError, TypeError) as error:
        raise ValueError(f"Invalid design field: {error}") from error


def reachable_from(origin, outgoing):
    parents = {origin: None}
    pending = deque([origin])
    while pending:
        source = pending.popleft()
        for target in outgoing[source]:
            if target not in parents:
                parents[target] = source
                pending.append(target)
    return parents


def analyze(design):
    agents = sorted(design["agents"])
    channels = sorted(design["channels"])
    resources = sorted(design["resources"])
    outgoing = {key: [] for key in agents + channels}
    outbound = []
    for link in sorted(design["connections"], key=lambda edge: (edge["source"], edge["target"])):
        source, target = link["source"], link["target"]
        if target in design["channels"]:
            outbound.append({"source": source, "target": target, "recipient": link.get("recipient", "")})
        else:
            outgoing[source].append(target)
    routes = {}
    channel_paths = {}
    for channel in channels:
        routes[channel] = next(iter(outgoing[channel]), None)
        parents = reachable_from(channel, outgoing)
        paths = {}
        for agent in sorted(parents.keys() - {channel}):
            path = [agent]
            while parents[path[-1]] is not None:
                path.append(parents[path[-1]])
            paths[agent] = list(reversed(path))
        channel_paths[channel] = paths
    reached = set().union(*(set(paths) for paths in channel_paths.values()))
    access = {}
    for agent in agents:
        access[agent] = {}
        for resource in resources:
            mode, source, _ = resolve_access(design, agent, resource)
            access[agent][resource] = {"mode": mode, "source": source}
    return {
        "design": design["name"],
        "channel_routes": routes,
        "delegations": [{"source": agent, "target": target} for agent in agents for target in outgoing[agent]],
        "outbound_channels": outbound,
        "channel_paths": channel_paths,
        "agent_reachability": {agent: sorted(reachable_from(agent, outgoing).keys() - {agent}) for agent in agents},
        "unrouted_channels": [channel for channel in channels if routes[channel] is None],
        "agents_unreachable_from_channels": sorted(set(agents) - reached),
        "resource_access": access,
    }


def compare(before, after):
    old, new = analyze(before), analyze(after)

    def links(report):
        return (
            {("route", channel, agent) for channel, agent in report["channel_routes"].items() if agent is not None}
            | {("delegation", edge["source"], edge["target"]) for edge in report["delegations"]}
            | {("outbound", edge["source"], edge["target"]) for edge in report["outbound_channels"]}
        )

    def edges(items):
        return [{"type": kind, "source": source, "target": target} for kind, source, target in sorted(items)]

    def paths(report):
        return {
            (kind, source, target)
            for kind, mapping in (("channel", report["channel_paths"]), ("agent", report["agent_reachability"]))
            for source, targets in mapping.items()
            for target in targets
        }

    def reachability_changes(left, right, report):
        changes = []
        for kind, source, target in sorted(right - left):
            change = {"origin_type": kind, "source": source, "target": target}
            if kind == "channel":
                change["path"] = report["channel_paths"][source][target]
            changes.append(change)
        return changes

    def permissions(report):
        return {(agent, resource): details for agent, folders in report["resource_access"].items()
                for resource, details in folders.items()}

    old_links, new_links = links(old), links(new)
    old_paths, new_paths = paths(old), paths(new)
    old_contracts = {(link["source"], link["target"]): link for link in before["connections"]}
    new_contracts = {(link["source"], link["target"]): link for link in after["connections"]}
    updated_contracts = []
    for pair in sorted(old_contracts.keys() & new_contracts.keys()):
        fields = [field for field in ("input", "output", "recipient")
                  if old_contracts[pair].get(field, "") != new_contracts[pair].get(field, "")]
        if fields:
            updated_contracts.append({"source": pair[0], "target": pair[1], "fields": fields})
    old_access, new_access = permissions(old), permissions(new)
    access_changes = []
    for agent, resource in sorted(old_access.keys() | new_access.keys()):
        previous = old_access.get((agent, resource), {"mode": "none"})
        current = new_access.get((agent, resource), {"mode": "none"})
        if previous["mode"] != current["mode"]:
            access_changes.append({"agent": agent, "resource": resource, "before": previous, "after": current})

    structure = {}
    for kind, fields in (
        ("agents", ("name", "model", "thinking", "bundled_skills")),
        ("channels", ("name", "account")),
        ("groups", ("name", "description", "parent", "inherit_access", "agents", "membership_only")),
        ("resources", ("name", "owner", "type", "default_access", "readers", "source_folder")),
    ):
        left, right = before[kind], after[kind]
        modified = []
        for key in sorted(left.keys() & right.keys()):
            for field in fields:
                default = {"inherit_access": True, "membership_only": [], "bundled_skills": []}.get(field, "")
                first, second = left[key].get(field, default), right[key].get(field, default)
                if isinstance(first, list) and isinstance(second, list):
                    first, second = sorted(first), sorted(second)
                if first != second:
                    modified.append({"id": key, "field": field, "before": first, "after": second})
            if kind == "agents":
                for field in ("role", "input", "output", "skills", "github_skills", "resource_access"):
                    if left[key].get(field) != right[key].get(field):
                        modified.append({"id": key, "field": field})
        structure[kind] = {
            "added": sorted(right.keys() - left.keys()),
            "removed": sorted(left.keys() - right.keys()),
            "modified": modified,
        }
    return {
        "before": old["design"], "after": new["design"],
        "connections_added": edges(new_links - old_links),
        "connections_removed": edges(old_links - new_links),
        "connection_data_changed": updated_contracts,
        "newly_reachable": reachability_changes(old_paths, new_paths, new),
        "no_longer_reachable": reachability_changes(new_paths, old_paths, old),
        "resource_access_changed": access_changes,
        "structure": structure,
    }
