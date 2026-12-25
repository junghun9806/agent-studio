"""Build a private OpenClaw deployment without reading paths supplied in a design."""

from .i18n import tr, korean
import base64
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from . import designer, account
from design import AGENT_IDENTIFIER, IDENTIFIER, THINKING_LEVELS, resolve_access
from github_skills import FRONTMATTER, skill_description


def _digest(data):
    return sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    path.chmod(0o600)


def _load(path):
    try:
        return designer.parse(path.read_bytes())
    except (OSError, ValueError, RecursionError):
        # Parse errors, duplicate keys and OS errors can contain secrets.
        raise ValueError(tr("Cannot read the OpenClaw JSON file.", "OpenClaw JSON 파일을 읽을 수 없습니다.")) from None


def _policy(digest, warnings):
    name = os.environ.get("STUDIO_OPENCLAW_POLICY")
    if not name:
        return {}
    if not Path(name).is_absolute():
        raise ValueError(tr("STUDIO_OPENCLAW_POLICY requires an absolute path.", "STUDIO_OPENCLAW_POLICY에는 절대 경로가 필요합니다."))
    policy = _load(Path(name))
    if policy.get("design_sha256") != digest:
        warnings.append(tr("The design has changed. Folder, channel, skill and command approvals were not applied.", "승인된 설계와 달라 폴더, 채널, 스킬 및 실행 승인을 적용하지 않았습니다."))
        return {}
    if (not isinstance(policy.get("resources", {}), dict)
            or any(not isinstance(policy.get(key, []), list) for key in ("inbound", "outbound"))):
        raise ValueError(tr("Check the OpenClaw approval file format.", "OpenClaw 승인 파일 형식을 확인하세요."))
    return policy


def _grants(agents, policy, warnings):
    skills = policy.get("skills", {})
    commands = policy.get("exec", [])

    def valid(items, allowed):
        return (isinstance(items, list) and all(isinstance(item, str) and item in allowed for item in items)
                and len(set(items)) == len(items))

    assigned = {key: set(agent["skills"]) | set(agent.get("skill_refs", {}))
                for key, agent in agents.items()}
    if (not isinstance(skills, dict) or not valid(commands, agents)
            or any(key not in agents or not valid(ids, assigned[key]) for key, ids in skills.items())):
        raise ValueError(tr("Check the skills or exec list in the approval file.", "승인 파일의 skills 또는 exec 목록을 확인하세요."))
    for key, names in assigned.items():
        if names.difference(skills.get(key, [])):
            warnings.append((f"{key}의 승인되지 않은 스킬을 설치하지 않았습니다." if korean() else f"Skipped an unapproved skill for {key}."))
    return {key: skills.get(key, []) for key in agents}, commands


def preview_files(design, choice):
    """List relative outputs for a validated design without materializing a deployment."""
    warnings = []
    policy = _policy(_digest(design), warnings)
    grants, _ = _grants(design["agents"], policy, warnings)
    required = ["openclaw.json", "channel-plan.json", "studio-design.json"]
    approved, pending = set(), set()
    for key, agent in design["agents"].items():
        required.append(f"workspaces/{key}/AGENTS.md")
        for name in agent["skills"]:
            files = approved if name in grants[key] else pending
            folder = f"workspaces/{key}/skills/{name}"
            files.add(f"{folder}/SKILL.md")
            package = agent.get("github_skills", {}).get(name, {})
            files.update(f"{folder}/{file}" for file in package.get("files", {}))
        for name, version in agent.get("skill_refs", {}).items():
            files = approved if name in grants[key] else pending
            files.add(f"procedures/{name}/{version}/SKILL.md")
    # A shared version has one file even if only some assignees have approval.
    pending -= approved
    result = {"required_files": required, "approved_files": sorted(approved),
              "pending_files": sorted(pending), "files": required + sorted(approved | pending)}
    if choice["kind"] == "skill":
        result["skill_approved"] = choice["skill"] in grants[choice["agent"]]
    return result


def _install_skill(workspace, agent, skill):
    # Own the manifest identity. Untrusted front matter must not rename a skill,
    # dispatch commands, request environment variables or install dependencies.
    content = agent["skills"][skill].lstrip("\ufeff")
    body = FRONTMATTER.sub("", content, count=1)
    description = skill_description(content) or f"Apply the {skill} instructions for this agent."
    manifest = (f"---\nname: {skill}\ndescription: {json.dumps(description, ensure_ascii=False)}\n"
                f"user-invocable: false\n---\n{body}")
    folder = workspace / "skills" / skill
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(manifest, encoding="utf-8")
    # designer.validate checks relative paths, conflicts, sizes and base64.
    # Never fetch mutable files from a repository or the host's bundled skills.
    package = agent.get("github_skills", {}).get(skill, {})
    for name, encoded in package.get("files", {}).items():
        if Path(name).name.casefold() == "skill.md":
            raise ValueError(tr("The skill contains an additional SKILL.md file.", "스킬에 추가 SKILL.md 파일이 포함되어 있습니다."))
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(base64.b64decode(encoded, validate=True))


def _folders(resources, root, draft, approved, warnings):
    folders = {}
    for key, item in resources.items():
        if key in approved:
            raw = approved[key]
            if not isinstance(raw, str) or not Path(raw).is_absolute() or raw != raw.strip():
                raise ValueError((f"{key}에 승인한 폴더의 절대 경로가 필요합니다." if korean() else f"Provide the absolute path of the approved folder for {key}."))
            source = Path(raw)
            # A bind must stay on the specific approved folder. Never grant access
            # to this deployment's token, sibling workspaces, or another mount.
            if (not source.is_dir() or source.resolve() != source or source == source.parent
                    or source == Path.home() or source.parts[1] in {"dev", "etc", "proc", "sys", "run", "root"}
                    or any(part in {".ssh", ".aws", ".gnupg", ".docker", ".config", ".openclaw", ".kube",
                                    ".git", ".codex", ".agents", ".openclaw-runtime"}
                           or part.endswith(".openclaw") for part in source.parts)
                    or any(source.is_relative_to(p) or p.is_relative_to(source)
                           for p in (root, account.account_root(), account.ROOT / "data",
                                     Path(os.environ["STUDIO_OPENCLAW_POLICY"]).resolve(), *folders.values()))):
                raise ValueError((f"{key} 승인 폴더가 안전하지 않거나 다른 폴더와 겹칩니다." if korean() else f"The approved folder for {key} is unsafe or overlaps another folder."))
        elif item.get("source_folder"):
            warnings.append((f"{key} 외부 폴더는 승인되지 않아 연결하지 않았습니다." if korean() else f"Skipped an unapproved external folder for {key}."))
            continue
        else:
            source = root / "resources" / key
            (draft / "resources" / key).mkdir(parents=True)
        if re.search(r"[:\x00-\x1f]|\$\{", str(source)):
            raise ValueError((f"{key} 폴더를 Docker에 연결할 수 없습니다." if korean() else f"Cannot mount the folder for {key} in Docker."))
        folders[key] = source
    return folders


def _channels(design, policy):
    channels = design["channels"]
    plan = {"inbound": [], "outbound": []}
    bindings = []
    for edge in design["connections"]:
        source, target = edge["source"], edge["target"]
        if source in channels:
            direction, channel, agent = "inbound", source, target
        elif target in channels:
            direction, channel, agent = "outbound", target, source
        else:
            continue
        account = channels[channel]["account"].strip()
        route = {"channel": channel, "account": account, "agent": agent}
        if direction == "outbound":
            route["recipient"] = edge.get("recipient", "").strip()
        approved = (route in policy.get(direction, []) and channel != "webchat"
                    and bool(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", account))
                    and bool(re.fullmatch(r"[^\s*\x00-\x1f]+", route.get("recipient", "inbound"))))
        plan[direction].append(dict(route, approved=approved))
        if approved and direction == "inbound":
            bindings.append({"agentId": agent, "match": {"channel": channel, "accountId": account}})
    return plan, bindings


def _model(value):
    if (not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+:/@-]*", value)
            or value.partition("/")[0].lower().endswith("-cli") or ".." in value):
        raise ValueError(tr("Check the model name.", "모델 이름을 확인하세요."))
    return value


def _agent(design, key, root, draft, folders, skills, command, sandbox):
    agent = design["agents"][key]
    workspace = Path("workspaces") / key
    (draft / workspace).mkdir(parents=True)
    sections = [f"# {agent['name']}", agent["role"], f"## Input\n{agent['input']}",
                f"## Expected output\n{agent['output']}"]
    targets = []
    for edge in design["connections"]:
        source, target = edge["source"], edge["target"]
        if source == key and target in design["agents"]:
            targets.append(target)
            sections.append(f"## Handoff to {target}\n{edge['input']}\nExpected reply\n{edge['output']}")
    binds = []
    for resource, folder in folders.items():
        mode, _, _ = resolve_access(design, key, resource)
        if mode != "none":
            access = "ro" if mode == "read" else "rw"
            binds.append(f"{folder}:/resources/{resource}:{access}")
            sections.append(f"- /resources/{resource} ({access})")
    # Shared procedures are supplied by the host only on an approved turn.
    # They must never enable tools or enter automatic runtime skill discovery.
    for name in skills:
        if name in agent.get("skill_refs", {}):
            version = agent["skill_refs"][name]
            folder = draft / "procedures" / name / version
            if not folder.exists():
                folder.mkdir(parents=True)
                (folder / "SKILL.md").write_text(design["skill_library"][name][version], encoding="utf-8")
    skills = [name for name in skills if name in agent["skills"]]
    for skill in skills:
        _install_skill(draft / workspace, agent, skill)
        sections.append(f"Read skills/{skill}/SKILL.md and follow its instructions when applicable.")
    if command:
        sections.append("Use exec only in the offline Docker sandbox. Python is available as python3.")
    if targets:
        sections.append("## Internal handoff style (default)\n"
                        "Write concise internal messages. Skip greetings, praise, decorative language, "
                        "restatements of the task and repeated summaries. Prefer issue IDs, findings, "
                        "source locations, decisions, actions and open risks. Preserve required fields, "
                        "exact quotations, formulas, conditions, dissent and uncertainty. "
                        "Keep requested deliverables and correspondence complete and appropriately styled.")
    sections.append("Studio controls handoffs. Return your result here without sending messages.")
    (draft / workspace / "AGENTS.md").write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    entry = {
        "workspace": str(root / workspace),
        "agentDir": str(root / "state" / "agents" / key / "agent"),
        "name": agent["name"] or key,
        "skills": skills,
        "subagents": {"allowAgents": targets, "requireAgentId": True},
    }
    if agent.get("model"):
        entry["model"] = _model(agent["model"])
    if agent.get("thinking"):
        entry["thinkingDefault"] = agent["thinking"]
    if sandbox:
        entry["sandbox"] = {"docker": {"binds": binds, "dangerouslyAllowExternalBindSources": bool(binds)}}
        allowed = ["read"] if binds or skills else []
        if any(bind.endswith(":rw") for bind in binds):
            allowed.extend(["write", "edit"])
        if command:
            allowed.append("exec")
        gate = {"allow": allowed} if allowed else {"deny": ["*"]}
        entry["tools"] = {**gate, "sandbox": {"tools": gate}}
    return entry


def build_deployment(design: dict, destination: Path, port: int, token: str, model: str) -> dict:
    """Prepare a new immutable layout. The caller validates it before activation."""
    design = designer.validate(deepcopy(design))
    if not design["agents"]:
        raise ValueError(tr("No agents to deploy.", "배포할 에이전트가 없습니다."))
    if type(port) is not int or not 1 <= port <= 65535 or not isinstance(token, str) or not token.strip():
        raise ValueError(tr("Check the Gateway port or authentication token.", "Gateway 포트 또는 인증 토큰을 확인하세요."))
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(tr("Deployment path already exists.", "이미 존재하는 배포 경로입니다."))
    digest = _digest(design)
    warnings = []
    policy = _policy(digest, warnings)
    skills, commands = _grants(design["agents"], policy, warnings)
    plan, bindings = _channels(design, policy)
    root = destination.resolve()
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root.parent) as temp:
        draft = Path(temp) / "deployment"
        draft.mkdir(mode=0o700)
        folders = _folders(design["resources"], root, draft, policy.get("resources", {}), warnings)
        sandbox = bool(folders or commands or any(
            name in design["agents"][key]["skills"] for key, names in skills.items() for name in names
        ))
        entries = {key: _agent(design, key, root, draft, folders, skills[key], key in commands, sandbox)
                   for key in design["agents"]}
        defaults = {"skipBootstrap": True, "model": {"primary": _model(model)}}
        # OpenClaw's message CLI needs a single system owner in multi-agent deployments.
        senders = {r["agent"] for r in plan["outbound"] if r["approved"]}
        if senders and len(entries) > 1:
            owner = policy.get("system_agent", next(iter(senders)) if len(senders) == 1 else None)
            if not isinstance(owner, str) or owner not in senders:
                raise ValueError(tr("Set system_agent to one approved sender in the operator policy.", "운영 정책의 system_agent에 승인된 발신 에이전트 하나를 지정하세요."))
            defaults["systemAgent"] = {"agentId": owner}
        if model.startswith("openai/") and os.getenv("STUDIO_OPENCLAW_AUTH", "siwc") == "siwc":
            # Select the embedded runtime without requiring the optional Codex plugin.
            # Include explicit agent overrides in the model allowlist.
            models = dict.fromkeys([model, *(entry["model"] for entry in entries.values() if "model" in entry)])
            defaults["models"] = {name: ({"agentRuntime": {"id": "openclaw"}} if name.startswith("openai/") else {})
                                  for name in models}
        tools = {"elevated": {"enabled": False}, "agentToAgent": {"enabled": False}}
        if sandbox:
            defaults["sandbox"] = {"mode": "all", "scope": "agent", "backend": "docker",
                                   "workspaceAccess": "none", "workspaceRoot": str(root / "sandboxes"),
                                   "docker": {"image": "openclaw-sandbox:trixie-slim", "network": "none",
                                              "containerPrefix": f"studio-{_digest(str(root))[:12]}-",
                                              "readOnlyRoot": True, "capDrop": ["ALL"],
                                              "pidsLimit": 128, "memory": "1g", "cpus": 1}}
            if commands:
                tools["exec"] = {"host": "sandbox"}
        allowed = sorted({tool for a in entries.values() for tool in a.get("tools", {}).get("allow", [])})
        tools.update({"allow": allowed} if allowed else {"deny": ["*"]})
        config = {
            "gateway": {"mode": "local", "bind": "loopback", "port": port,
                        "http": {"endpoints": {"chatCompletions": {"enabled": True}}},
                        "auth": {"mode": "token", "token": token}},
            "skills": {"allowBundled": []},
            "agents": {"ownership": "explicit", "entries": entries, "defaults": defaults},
            "tools": tools,
            "bindings": bindings,
        }
        # OpenClaw expands environment references even in ordinary string fields.
        if "${" in json.dumps(config):
            raise ValueError(tr("OpenClaw settings cannot contain environment variable references.", "OpenClaw 설정에는 환경 변수 참조를 사용할 수 없습니다."))
        _write(draft / "openclaw.json", config)
        _write(draft / "channel-plan.json", plan)
        snapshot = _snapshot(design)
        _write(draft / "studio-design.json", {"sha256": _digest([config, snapshot]), "design": snapshot})
        draft.rename(root)
    return {"agents": list(entries), "design_sha256": digest, "sandbox": sandbox,
            "streaming": True, "installed_skills": skills, "exec_agents": commands,
            "warnings": warnings, "inbound": len(plan["inbound"]), "outbound": len(plan["outbound"]),
            "approved_outbound": sum(r["approved"] for r in plan["outbound"])}


def _object(value):
    return value if isinstance(value, dict) else {}


def _snapshot(design):
    """Keep editor fields only. Importing this JSON grants no permissions."""
    fields = {
        "agents": "name role input output model thinking x y skills skill_refs bundled_skills github_skills resource_access",
        "channels": "name account x y",
        "groups": "name parent description x y agents inherit_access membership_only entry_agent accepted_input expected_output",
        "resources": "name owner type default_access readers source_folder",
    }

    def select(item, names):
        return {k: item[k] for k in names.split() if k in item}

    result = {"name": design["name"], "connections": [
        select(edge, "source target input output recipient") for edge in design["connections"]
    ]}
    if "skill_library" in design:
        result["skill_library"] = design["skill_library"]
    for section, names in fields.items():
        result[section] = {k: select(v, names) for k, v in design[section].items()}
    for agent in result["agents"].values():
        if "github_skills" in agent:
            agent["github_skills"] = {
                k: select(v, "repository revision path files") for k, v in agent["github_skills"].items()
            }
    return result


def _import_model(value):
    if isinstance(value, dict):
        value = value.get("primary")
    try:
        return _model(value)
    except ValueError:
        return ""


def import_config(path: Path) -> dict:
    """Import declarative fields only. Do not follow workspaces, includes or secret refs."""
    config = _load(path)
    sidecar = path.with_name("studio-design.json")
    if path.name == "openclaw.json" and sidecar.is_file() and not sidecar.is_symlink():
        saved = _load(sidecar)
        if saved.get("sha256") == _digest([config, saved.get("design")]):
            return _snapshot(designer.validate(saved.get("design")))
    section = _object(config.get("agents"))
    entries = _object(section.get("entries"))
    if not entries and isinstance(section.get("list"), list):
        for entry in section["list"]:
            key = _object(entry).get("id")
            if not isinstance(key, str) or key in entries:
                raise ValueError(tr("Missing or duplicate OpenClaw agent ID.", "OpenClaw 에이전트 ID가 없거나 중복됩니다."))
            entries[key] = entry
    if not entries:
        raise ValueError(tr("Check the OpenClaw agents.entries setting.", "OpenClaw agents.entries 설정을 확인하세요."))
    default = _import_model(_object(section.get("defaults")).get("model"))
    agents, channels, edges = {}, {}, []
    for i, (key, entry) in enumerate(entries.items()):
        if not AGENT_IDENTIFIER.fullmatch(key) or not isinstance(entry, dict):
            raise ValueError(tr("Studio does not support this OpenClaw agent.", "Studio에서 지원하지 않는 OpenClaw 에이전트입니다."))
        name = _object(entry.get("identity")).get("name") or entry.get("name")
        thinking = entry.get("thinkingDefault")
        agents[key] = {
            "name": name if isinstance(name, str) and "${" not in name else key,
            "role": "", "input": "", "output": "", "skills": {},
            "model": _import_model(entry.get("model")) or default,
            "thinking": thinking if thinking in THINKING_LEVELS else "",
            "x": 120 + i % 4 * 240, "y": 150 + i // 4 * 120,
        }
        allowed = _object(entry.get("subagents")).get("allowAgents")
        if isinstance(allowed, list):
            for target in dict.fromkeys(v for v in allowed if isinstance(v, str)):
                if target in entries and key != target:
                    edges.append({"source": key, "target": target, "input": "", "output": ""})
    bindings = config.get("bindings")
    for binding in bindings if isinstance(bindings, list) else []:
        match = _object(_object(binding).get("match"))
        channel, account = match.get("channel"), match.get("accountId", "")
        target = _object(binding).get("agentId")
        if (not isinstance(channel, str) or not IDENTIFIER.fullmatch(channel) or channel in agents
                or channel in channels or not isinstance(target, str) or target not in agents
                or binding.get("type", "route") != "route" or set(match) - {"channel", "accountId"}
                or not isinstance(account, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{0,64}", account)):
            continue
        channels[channel] = {"name": channel, "account": account, "x": 120 + len(channels) * 240, "y": 45}
        edges.append({"source": channel, "target": target, "input": "", "output": ""})
    return designer.validate({"name": "OpenClaw", "agents": agents, "channels": channels, "connections": edges})
