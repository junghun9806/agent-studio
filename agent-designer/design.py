"""Read and export a design without changing a running OpenClaw installation."""

import base64
import json
import re
import shutil
from pathlib import Path, PurePosixPath, PureWindowsPath
from uuid import uuid4

from github_skills import validate_bundle


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".openclaw-runtime" / "research-state" / "openclaw.json"
RUNTIME = ROOT / ".openclaw-runtime/node_modules/openclaw"
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9-]{0,47}\Z")
AGENT_IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9_-]{0,47}\Z")
CHANNELS = {"telegram": "Telegram", "whatsapp": "WhatsApp"}
CHANNEL_DOCS = "https://docs.openclaw.ai/channels"
THINKING_LEVELS = ("off", "minimal", "low", "medium", "high", "xhigh", "adaptive", "max", "ultra")
ACCESS_MODES = {"none": "No access", "read": "Read only", "write": "Read and write"}
RESOURCE_TYPES = {"private": "Internal folder", "published": "Published results"}


def read_catalog(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def channel_catalog():
    catalog = {
        key: (label, f"{CHANNEL_DOCS}/{key}") for key, label in CHANNELS.items()
    }
    catalog["webchat"] = ("WebChat", "https://docs.openclaw.ai/web/webchat")
    dist = RUNTIME / "dist"
    for entry in read_catalog(dist / "channel-catalog.json").get("entries", []):
        channel = entry.get("openclaw", {}).get("channel", {})
        key = channel.get("id", "")
        if IDENTIFIER.fullmatch(key):
            path = channel.get("docsPath", "")
            docs = f"https://docs.openclaw.ai{path}" if path.startswith("/") else path
            catalog[key] = (channel.get("label", key), docs if docs.startswith("https://") else CHANNEL_DOCS)
    for extensions in (dist / "extensions", CONFIG.parent / "extensions"):
        for path in extensions.glob("*/openclaw.plugin.json"):
            manifest = read_catalog(path)
            for key in manifest.get("channels", []):
                if IDENTIFIER.fullmatch(key):
                    catalog.setdefault(key, (manifest.get("name", key), CHANNEL_DOCS))
    return catalog


def bundled_skills():
    return {
        path.parent.name: path for path in sorted((RUNTIME / "skills").glob("*/SKILL.md"))
        if IDENTIFIER.fullmatch(path.parent.name)
    }


def new_design(name="New research system"):
    return {
        "name": name,
        "agents": {},
        "channels": {
            key: {"name": label, "account": "", "x": 230 + index * 255, "y": 45}
            for index, (key, label) in enumerate(CHANNELS.items())
        },
        "connections": [],
        "groups": {},
        "resources": {},
    }


def import_openclaw(path=None):
    path = Path(path) if path else CONFIG
    config = json.loads(path.read_text(encoding="utf-8-sig"))
    try:
        entries = config["agents"]["entries"]
    except (KeyError, TypeError) as error:
        raise ValueError("Expected an OpenClaw JSON configuration with agents.entries.") from error
    if not isinstance(entries, dict):
        raise ValueError("agents.entries must be an object.")
    entries = {
        key: value for key, value in entries.items()
        if key != "main" and not re.match(r"prj-[a-f0-9]{16}-", key)
    }
    ordered = sorted(entries, key=lambda key: key != "coordinator")
    design = new_design("Research Assistant")
    catalog = channel_catalog()
    agents, connections = design["agents"], design["connections"]
    for key in ordered:
        entry = entries[key]
        if not isinstance(entry, dict) or not isinstance(entry.get("workspace"), str) or not entry["workspace"].strip():
            raise ValueError(f"Missing workspace for {key}.")
        workspace = path.parent / Path(entry["workspace"]).expanduser()
        instructions = workspace / "AGENTS.md"
        if key == "coordinator":
            x, y = 355, 135
        else:
            index = len(agents) - int("coordinator" in agents)
            x, y = 110 + (index % 3) * 240, 235 + (index // 3) * 100
        model = entry.get("model") or ""
        agents[key] = {
            "name": entry.get("identity", {}).get("name") or entry.get("name") or key,
            "role": instructions.read_text(encoding="utf-8-sig") if instructions.is_file() else "",
            "input": "",
            "output": "",
            "model": model.get("primary", "") if isinstance(model, dict) else model,
            "thinking": entry.get("thinkingDefault", ""),
            "x": x,
            "y": y,
            "skills": {
                path.parent.name: path.read_text(encoding="utf-8-sig")
                for path in sorted((workspace / "skills").glob("*/SKILL.md"))
                if IDENTIFIER.fullmatch(path.parent.name)
            },
        }
        for target in entry.get("subagents", {}).get("allowAgents", []):
            if target in entries and target != key:
                connections.append({"source": key, "target": target, "input": "", "output": ""})
    for binding in config.get("bindings", []):
        match = binding.get("match", {})
        channel, agent = match.get("channel"), binding.get("agentId")
        if (
            binding.get("type", "route") == "route" and isinstance(channel, str)
            and IDENTIFIER.fullmatch(channel) and channel not in agents
            and agent in agents and set(match) <= {"channel", "accountId"}
            and not any(link["source"] == channel for link in connections)
        ):
            if channel not in design["channels"]:
                label, _ = catalog.get(channel, (channel, CHANNEL_DOCS))
                index = len(design["channels"])
                design["channels"][channel] = {"name": label, "x": 230 + index * 255, "y": 45}
            design["channels"][channel]["account"] = match.get("accountId", "")
            connections.append({"source": channel, "target": agent, "input": "", "output": ""})
    return design


def validate(design):
    if not isinstance(design, dict) or not isinstance(design.get("name"), str):
        raise ValueError("The design file needs a name.")
    agents = design.get("agents")
    connections = design.get("connections")
    if not isinstance(agents, dict) or not isinstance(connections, list):
        raise ValueError("The design needs agent and connection lists.")
    channels = design.setdefault("channels", new_design()["channels"])
    if not isinstance(channels, dict) or any(
        not IDENTIFIER.fullmatch(key) or not isinstance(value, dict)
        or any(not isinstance(value.get(field), str) for field in ("name", "account"))
        or any(type(value.get(field)) not in (int, float) or not 0 <= value[field] <= 100_000 for field in ("x", "y"))
        for key, value in channels.items()
    ):
        raise ValueError("Invalid channel settings.")
    for key, agent in agents.items():
        if not AGENT_IDENTIFIER.fullmatch(key) or key in channels or not isinstance(agent, dict):
            raise ValueError(f"Invalid agent ID: {key}")
        if any(not isinstance(agent.get(field), str) for field in ("name", "role", "input", "output", "model")):
            raise ValueError(f"Invalid role or model for {key}.")
        if agent.get("thinking", "") not in ("", *THINKING_LEVELS):
            raise ValueError(f"Invalid thinking level for {key}.")
        if any(type(agent.get(field)) not in (int, float) or not 0 <= agent[field] <= 100_000 for field in ("x", "y")):
            raise ValueError(f"Invalid coordinates for {key}.")
        skills = agent.get("skills")
        if not isinstance(skills, dict) or any(
            not IDENTIFIER.fullmatch(skill) or not isinstance(content, str)
            for skill, content in skills.items()
        ):
            raise ValueError(f"Invalid skills for {key}.")
        bundled = agent.get("bundled_skills", [])
        if not isinstance(bundled, list) or any(
            not isinstance(skill, str) or skill not in skills for skill in bundled
        ):
            raise ValueError(f"Invalid bundled skills for {key}.")
        github = agent.get("github_skills", {})
        if not isinstance(github, dict) or any(skill not in skills or skill in bundled for skill in github):
            raise ValueError(f"Invalid GitHub skills for {key}.")
        for source in github.values():
            validate_bundle(source)
    pairs = set()
    routed_channels = set()
    for connection in connections:
        if not isinstance(connection, dict) or any(
            not isinstance(connection.get(field), str) for field in ("source", "target", "input", "output")
        ):
            raise ValueError("Check the source, target, and data fields of each connection.")
        pair = (connection["source"], connection["target"])
        source, target = pair
        if (
            source == target or source not in (agents | channels) or target not in (agents | channels)
            or (target in channels and (source in channels or target == "webchat")) or pair in pairs
            or not isinstance(connection.get("recipient", ""), str)
            or (target not in channels and connection.get("recipient"))
        ):
            raise ValueError(f"Invalid or duplicate connection: {pair}")
        if pair[0] in channels:
            if pair[0] in routed_channels:
                raise ValueError(f"{pair[0]} can have only one default receiving agent.")
            routed_channels.add(pair[0])
        pairs.add(pair)
    groups = design.setdefault("groups", {})
    if not isinstance(groups, dict):
        raise ValueError("Invalid groups.")
    for key, group in groups.items():
        if (
            not IDENTIFIER.fullmatch(key) or key in agents or key in channels
            or not isinstance(group, dict) or not isinstance(group.get("name"), str)
            or not isinstance(group.get("description", ""), str)
            or not isinstance(group.get("inherit_access", True), bool)
            or not isinstance(group.get("parent"), str)
            or any(type(group.get(field)) not in (int, float) or not 0 <= group[field] <= 100_000 for field in ("x", "y"))
            or not isinstance(group.get("agents"), list)
            or any(not isinstance(member, str) or member not in agents for member in group["agents"])
            or not isinstance(group.get("membership_only", []), list)
            or any(not isinstance(member, str) or member not in group["agents"]
                   for member in group.get("membership_only", []))
        ):
            raise ValueError(f"Invalid group: {key}")
        if len(set(group["agents"])) != len(group["agents"]):
            raise ValueError(f"An agent is listed more than once in {key}.")
    for key in groups:
        seen = {key}
        parent = groups[key]["parent"]
        while parent:
            if parent in seen or parent not in groups:
                raise ValueError(f"Invalid parent group for {key}.")
            seen.add(parent)
            parent = groups[parent]["parent"]
    resources = design.setdefault("resources", {})
    if not isinstance(resources, dict):
        raise ValueError("Invalid resources.")
    for key, resource in resources.items():
        if (
            not IDENTIFIER.fullmatch(key) or not isinstance(resource, dict)
            or not isinstance(resource.get("name"), str) or not resource["name"].strip()
            or not isinstance(resource.get("owner"), str) or resource["owner"] not in groups
            or resource.get("type") not in tuple(RESOURCE_TYPES)
            or resource.get("default_access") not in tuple(ACCESS_MODES)
            or not isinstance(resource.get("readers"), list)
            or any(not isinstance(reader, str) or reader not in groups or reader == resource["owner"]
                   for reader in resource["readers"])
            or len(set(resource["readers"])) != len(resource["readers"])
            or (resource["type"] == "private" and resource["readers"])
        ):
            raise ValueError(f"Invalid resource: {key}")
    validate_resource_sources(resources)
    for key, agent in agents.items():
        overrides = agent.get("resource_access", {})
        if not isinstance(overrides, dict) or any(
            resource not in resources or mode not in tuple(ACCESS_MODES) for resource, mode in overrides.items()
        ):
            raise ValueError(f"Invalid resource access for {key}.")
    return design


def descendants(groups, key):
    found = [key]
    for group_id in found:
        found.extend(child for child, group in groups.items() if group["parent"] == group_id)
    return found


def group_agents(groups, key):
    return list(dict.fromkeys(agent for child in descendants(groups, key) for agent in groups[child]["agents"]))


def validate_resource_sources(resources):
    linked = {}
    for key, resource in resources.items():
        source = resource.get("source_folder", "")
        if source == "":
            continue
        if not isinstance(source, str) or any(ord(character) < 32 for character in source):
            raise ValueError(f"Invalid linked folder for {key}.")
        windows_path = PureWindowsPath(source)
        path = windows_path if windows_path.drive else PurePosixPath(source)
        if (not path.is_absolute() or path == path.parent or ".." in path.parts
                or windows_path.drive.startswith(("\\\\?\\", "\\\\.\\"))):
            raise ValueError(f"Select an absolute folder below a drive or share root for {key}.")
        for other, existing in linked.items():
            if type(path) is type(existing) and (path == existing or path in existing.parents or existing in path.parents):
                raise ValueError(f"The linked folders for {key} and {other} overlap. Select separate folders.")
        linked[key] = path


def group_lineage(groups, group, *, respect_access_boundaries=False):
    lineage = []
    while group:
        lineage.append(group)
        if respect_access_boundaries and not groups[group].get("inherit_access", True):
            break
        group = groups[group]["parent"]
    return lineage


def agent_access_groups(groups, agent):
    return {
        parent for key, group in groups.items()
        if agent in group["agents"] and agent not in group.get("membership_only", [])
        for parent in group_lineage(groups, key, respect_access_boundaries=True)
    }


def promote_group(groups, key):
    """Remove the hierarchy edge while preserving shared members and their prior access."""
    former_ancestors = group_lineage(groups, groups[key]["parent"])
    members = group_agents(groups, key)
    access_before = {agent: agent_access_groups(groups, agent) for agent in members}
    groups[key]["parent"] = ""
    for ancestor in former_ancestors:
        group = groups[ancestor]
        remaining = set(group_agents(groups, ancestor))
        for agent in members:
            had_access = ancestor in access_before[agent]
            lost_access = had_access and ancestor not in agent_access_groups(groups, agent)
            if agent not in remaining or lost_access:
                if agent not in group["agents"]:
                    group["agents"].append(agent)
                membership_only = group.setdefault("membership_only", [])
                if not had_access:
                    membership_only.append(agent)
                elif agent in membership_only:
                    membership_only.remove(agent)
        if not group.get("membership_only"):
            group.pop("membership_only", None)


def resolve_access(design, agent, resource_id):
    """Return the effective mode, its source, and available override modes."""
    groups = design["groups"]
    resource = design["resources"][resource_id]
    lineage = agent_access_groups(groups, agent)
    owner = resource["owner"]
    belongs_to_owner = owner in lineage
    reader = next((key for key in resource["readers"] if key in lineage), None)
    if not belongs_to_owner and not reader:
        return "none", "Outside the resource's groups", ()
    available = tuple(ACCESS_MODES) if belongs_to_owner else ("none", "read")
    if belongs_to_owner and (resource["default_access"] != "none" or not reader):
        mode = resource["default_access"]
        source = groups[owner]["name"] + " default"
    else:
        mode = "read"
        source = "Published to " + groups[reader]["name"]
    override = design["agents"][agent].get("resource_access", {}).get(resource_id)
    if override in available:
        return override, "Agent override", available
    return mode, source, available


def set_agent_access(design, agent, resource_id, mode):
    """Set an individual override, or remove it to resume group inheritance."""
    _, _, available = resolve_access(design, agent, resource_id)
    if mode is not None and mode not in available:
        raise ValueError("This permission is outside the agent's group access.")
    record = design["agents"][agent]
    if mode is None:
        record.get("resource_access", {}).pop(resource_id, None)
    else:
        record.setdefault("resource_access", {})[resource_id] = mode


def remove_resource(design, key):
    del design["resources"][key]
    for agent in design["agents"].values():
        agent.get("resource_access", {}).pop(key, None)


def save_design(path, design):
    validate(design)
    draft = path.with_name(f".{path.name}-{uuid4().hex}.tmp")
    try:
        with draft.open("x", encoding="utf-8") as output:
            json.dump(design, output, ensure_ascii=False, indent=2)
            output.write("\n")
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def simulate(design, channel, requested_agents):
    """Check one explicit path using only the channel routes and permission edges."""
    validate(design)
    if channel not in design["channels"]:
        return False, [f"Channel not in the design: {channel}"]
    edges = {(edge["source"], edge["target"]) for edge in design["connections"] if edge["target"] in design["agents"]}
    start = next((target for source, target in edges if source == channel), None)
    if not start:
        return False, [f"{channel}: no default receiving agent."]
    trace = [f"{channel} → {start} (channel route allowed)"]
    source = start
    for target in requested_agents:
        if (source, target) not in edges:
            return False, trace + [f"{source} → {target} (delegation blocked)"]
        trace.append(f"{source} → {target} (delegation allowed)")
        source = target
    return True, trace


def export_design(design, destination):
    validate(design)
    if not design["agents"]:
        raise ValueError("Add at least one agent before exporting.")
    if destination.exists():
        raise FileExistsError("A folder with this name already exists.")
    parent = destination.parent.resolve()
    draft = parent / f".agent-export-{uuid4().hex}"
    draft.mkdir()
    try:
        entries = {}
        bundled = bundled_skills()
        resources = design["resources"]
        resource_plan = {"folders": {}, "agents": {}}
        for key, resource in resources.items():
            source = resource.get("source_folder")
            if source:
                resource_plan["folders"][key] = dict(resource, path=source, location="external")
            else:
                relative = f"resources/folder-{key}"
                (draft / relative).mkdir(parents=True)
                resource_plan["folders"][key] = dict(resource, path=relative, location="managed")
        for key, agent in design["agents"].items():
            workspace = draft / "workspaces" / key
            workspace.mkdir(parents=True)
            links = [link for link in design["connections"] if key in (link["source"], link["target"])]
            sections = [agent["role"].strip() or f"# {agent['name']}"]
            if resources:
                mounts = []
                for resource_id in resources:
                    mode, _, _ = resolve_access(design, key, resource_id)
                    if mode != "none":
                        mounts.append({"resource": resource_id, "target": f"/resources/{resource_id}",
                                       "mode": "ro" if mode == "read" else "rw"})
                resource_plan["agents"][key] = mounts
                if mounts:
                    listing = "\n".join(
                        f"- `{mount['target']}` ({'read only' if mount['mode'] == 'ro' else 'read and write'})"
                        for mount in mounts
                    )
                    sections.append("## Resource folders\n\n" + listing)
            for heading, field in (("Input", "input"), ("Expected output", "output")):
                if agent[field].strip():
                    sections.append(f"## {heading}\n\n{agent[field].strip()}")
            for link in links:
                heading = f"### {link['source']} → {link['target']}"
                sections.append(
                    f"{heading}\n\n- Information to send: {link['input'] or 'Unspecified'}\n"
                    f"- Information to return: {link['output'] or 'Unspecified'}"
                )
            (workspace / "AGENTS.md").write_text("\n\n".join(sections) + "\n", encoding="utf-8")
            for skill, content in agent["skills"].items():
                folder = workspace / "skills" / skill
                if skill in agent.get("bundled_skills", []) and skill in bundled:
                    shutil.copytree(bundled[skill].parent, folder)
                else:
                    folder.mkdir(parents=True)
                (folder / "SKILL.md").write_text(content, encoding="utf-8")
                source = agent.get("github_skills", {}).get(skill)
                if source:
                    for relative, data in source["files"].items():
                        file = folder.joinpath(*relative.split("/"))
                        file.parent.mkdir(parents=True, exist_ok=True)
                        file.write_bytes(base64.b64decode(data))
            entries[key] = {
                "workspace": str(destination.resolve() / "workspaces" / key),
                "identity": {"name": agent["name"]},
                "subagents": {"allowAgents": [link["target"] for link in links
                                              if link["source"] == key and link["target"] in design["agents"]]},
            }
            if agent["model"]:
                entries[key]["model"] = agent["model"]
            if agent.get("thinking"):
                entries[key]["thinkingDefault"] = agent["thinking"]
        write_json(draft / "design.json", design)
        if resources:
            write_json(draft / "resource-access.json", resource_plan)
        bindings = []
        outbound = []
        for link in design["connections"]:
            source, target = link["source"], link["target"]
            if source in design["channels"] and source != "webchat":
                match = {"channel": source}
                account = design["channels"][source]["account"].strip()
                if account:
                    match["accountId"] = account
                bindings.append({"type": "route", "agentId": target, "match": match})
            elif target in design["channels"]:
                outbound.append({"agent": source, "channel": target, "account": design["channels"][target]["account"],
                                 "recipient": link.get("recipient", "").strip(), "message": link["input"],
                                 "expected_response": link["output"]})
        if outbound:
            write_json(draft / "channel-outbound.json", {"routes": outbound})
        write_json(draft / "agent-entries.json", {"agents": {"entries": entries}, "bindings": bindings})
        (draft / "README_Codex_ClaudeCode.md").write_text(
            "# Start here with Codex or Claude Code\n\n"
            "Open the entire export folder and use the request below with either coding agent.\n\n"
            "> Read README_Codex_ClaudeCode.md and build this OpenClaw workflow in an isolated test environment. "
            "Ask me how each required model provider should authenticate before configuring it. "
            "Follow the bundle's routing and access rules. Report the verification results and the steps that need my input.\n\n"
            "## Read the bundle\n\n"
            "1. Read [design.json](design.json) for the intended workflow, groups, and connections.\n"
            "2. Follow [CODEX_HANDOFF.md](CODEX_HANDOFF.md) for implementation and testing.\n"
            "3. Use [agent-entries.json](agent-entries.json) as the draft OpenClaw configuration. "
            "Resolve workspace paths against the deployment environment if the bundle moved.\n"
            "4. Use the per-agent instructions and skills in [workspaces/](workspaces/).\n"
            + ("5. Apply [resource-access.json](resource-access.json) as the per-agent sandbox mount plan. "
               "Resolve linked folders on the Gateway host and supply approved files for managed folders.\n" if resources else "")
            + (f"{6 if resources else 5}. Review [channel-outbound.json](channel-outbound.json) for proactive messages. "
               "Confirm the destination of each outbound route before configuring delivery.\n" if outbound else "")
            + "\n## Ask the user how to authenticate each model provider\n\n"
            "Check the models in the design and resolve any inherited default for the test Gateway. "
            "Ask about each required provider separately and wait for an explicit choice before setting up its "
            "authentication or running live model tests. The coding agent's own login is separate from the "
            "credentials used by the OpenClaw workflow.\n\n"
            "- **OpenAI:** Ask, “For OpenClaw's OpenAI models, use your ChatGPT/Codex subscription sign-in "
            "or an OpenAI Platform API key?” A Platform key uses separate API billing. "
            "[OpenClaw OpenAI authentication](https://docs.openclaw.ai/providers/openai/authentication)\n"
            "- **Anthropic:** Ask, “For OpenClaw's Claude models, use your Claude Code subscription sign-in "
            "or an Anthropic API key?” Subscription use requires a compatible Claude Code runtime and login "
            "available to the Gateway. An API key uses separate API billing. "
            "[OpenClaw Anthropic setup](https://docs.openclaw.ai/providers/anthropic)\n"
            "- **Other providers:** Ask which supported authentication method to use.\n\n"
            "If the user defers a choice, continue with offline setup and mark that provider's authentication and "
            "live tests as pending. Use only the confirmed authentication route. If the selected model or environment cannot use it, "
            "ask the user to choose another supported route before continuing. Let the user sign in through the "
            "provider's official flow or enter the key in the local credential store. Keep keys and tokens out of "
            "chat, logs, and export files. Verify the effective authentication route before the first live test.\n"
            + "\n## Build and verify\n\n"
            "- Check for a compatible OpenClaw installation. Reuse it when suitable, or install OpenClaw for the target environment. "
            "Use a separate test Gateway and state directory.\n"
            "- Identify required provider logins, channel authentication, and skill dependencies. Keep secrets in the "
            "environment's credential store and ask the user to complete interactive authorization.\n"
            "- Verify configured channel routes and allowed and blocked agent calls. "
            + ("Inside the actual sandbox, also test read-only, read-write, and denied folder access. " if resources else "")
            + "Report the test results, the files created, and any remaining setup.\n",
            encoding="utf-8",
        )
        title = design["name"].replace("\n", " ").replace("\r", " ")
        (draft / "CODEX_HANDOFF.md").write_text(
            f"# {title} implementation handoff\n\n"
            "Build the OpenClaw workflow described in design.json and the exported workspaces.\n\n"
            "Follow the model-provider authentication questions in "
            "[README_Codex_ClaudeCode.md](README_Codex_ClaudeCode.md) before setting up credentials or running live model tests.\n\n"
            "1. Review the agent models, roles, input, output, and skills. Use the existing default model where "
            "the model is blank. Clarify any requirements that affect implementation.\n"
            "2. Use agent-entries.json as draft configuration. Agent-to-agent arrows grant delegation permission. "
            "Channel-to-agent arrows set default inbound routes. Resource access is listed separately. "
            "Connect and verify any tools or scripts referenced by the skills.\n"
            "3. Use a separate test Gateway, session store, and workspace. For containers, adjust workspace paths to "
            "the mounted paths inside the container. Verify allowed and blocked paths before testing real model responses.\n"
            "4. Connect one channel at a time using test accounts. Have the user complete any required authorization. "
            "Keep credentials separate from the design. Leave channels without routes unconfigured. "
            "For WebChat, configure the client to open a session for the target agent in design.json. "
            "WebChat uses Gateway sessions instead of inbound channel bindings.\n"
            "5. Test replies and recovery for the configured routes. Test project selection and session separation "
            "when specified. Report the checks performed and any remaining setup.\n"
            + ("\n## Outbound channel messages\n\n"
               "Use channel-outbound.json to configure a send action scoped to the listed agent, channel account, "
               "and destination. Confirm the recipient before enabling a route, and leave routes with blank recipients pending. "
               "Keep inbound routing separate. If a question requires its response to return to the same agent or session, "
               "configure and verify the reply route explicitly. Verify sends only to a user-approved test destination. "
               "[OpenClaw message delivery](https://docs.openclaw.ai/cli/message)\n"
               if outbound else "")
            + ("\n## Resource access\n\n"
               "Use resource-access.json as the per-agent mount plan. Resolve managed folder paths relative to this bundle. "
               "Verify external folder paths on the Gateway host and ask for their new locations if the bundle moved to another host. "
               "Check that resolved resource folders remain separate. Set sandbox mode to all with agent scope, and mount only each agent's listed "
               "folders with the specified ro or rw mode. Do not mount the common resources directory or the bundle root. "
               "Restrict elevated execution and other tools that can bypass those mounts. "
               "Put only approved outputs in published folders. Managed folders start empty. "
               "External folders are referenced by path, with their contents kept on the host. "
               "Before deployment, test both allowed and denied operations inside the actual agent sandbox.\n"
               if resources else ""),
            encoding="utf-8",
        )
        draft.rename(destination)
    finally:
        if draft.is_dir() and draft.resolve().parent == parent:
            shutil.rmtree(draft)
