"""Explicit task routing. A design assignment alone is never a runtime grant."""

from hashlib import sha256
import json
import re

from . import designer  # Load the desktop schema and its sibling modules.
from .i18n import tr
from .openclaw_cli import RuntimeErrorResponse as Problem
from design import IDENTIFIER, resolve_access
from github_skills import FRONTMATTER, skill_description


def validate(design):
    library = design.get("skill_library", {})
    if not isinstance(library, dict):
        raise ValueError(tr("Invalid skill library.", "스킬 라이브러리를 확인하세요."))
    for name, versions in library.items():
        if (not isinstance(name, str) or not IDENTIFIER.fullmatch(name)
                or not isinstance(versions, dict) or not versions):
            raise ValueError(tr("Invalid shared skill.", "공유 스킬을 확인하세요."))
        for version, text in versions.items():
            if (not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", version)
                    or not isinstance(text, str) or not _body(text).strip()):
                raise ValueError(tr("Invalid skill version or procedure.", "스킬 버전 또는 절차를 확인하세요."))
    for agent in design["agents"].values():
        refs = agent.get("skill_refs", {})
        if not isinstance(refs, dict) or any(
            name in agent["skills"] or not isinstance(version, str) or version not in library.get(name, {})
            for name, version in refs.items()
        ):
            raise ValueError(tr("Missing or conflicting skill assignment.", "스킬 할당이 없거나 충돌합니다."))
    return design


def _body(text):
    return FRONTMATTER.sub("", text.lstrip("\ufeff"), count=1)


def assigned(design, actor, skill):
    agent = design["agents"].get(actor, {}) if isinstance(actor, str) else {}
    return isinstance(skill, str) and (skill in agent.get("skills", {})
                                      or skill in agent.get("skill_refs", {}))


def _content(design, agent, name):
    if name in agent["skills"]:
        return agent["skills"][name]
    return design["skill_library"][name][agent["skill_refs"][name]]


def _metadata(design, agent, name):
    content = _content(design, agent, name)
    version = agent.get("skill_refs", {}).get(name)
    if version is None:
        bundle = agent.get("github_skills", {}).get(name)
        version = sha256(json.dumps([content, bundle], sort_keys=True).encode()).hexdigest()[:16]
    return {"id": name, "version": version, "description": skill_description(content) or
            tr("No description provided.", "설명이 없습니다.")}


def available(design, agent):
    item = design["agents"][agent]
    return [_metadata(design, item, name)
            for name in sorted(set(item["skills"]) | set(item.get("skill_refs", {})))]


def _targets(design, agent):
    return [e["target"] for e in design["connections"]
            if e["source"] == agent and e["target"] in design["agents"] and e["target"] != agent]


def plan(design, agent, route=None):
    if not isinstance(agent, str) or agent not in design["agents"]:
        raise Problem(tr("Choose an existing agent.", "기존 에이전트를 선택하세요."), 422)
    if route is None:
        route = {"kind": "direct"}
    if route == {"kind": "direct"}:
        return dict(route, agent=agent, reason=tr("Keep the task with the current agent by default.",
                                                  "기본적으로 현재 에이전트가 작업을 처리합니다."))
    if isinstance(route, dict):
        if (set(route) == {"kind", "skill"} and route["kind"] == "skill"
                and assigned(design, agent, route["skill"])):
            info = _metadata(design, design["agents"][agent], route["skill"])
            return dict(route, agent=agent, version=info["version"],
                        reason=tr("The assigned procedure was explicitly selected.",
                                  "할당된 절차를 명시적으로 선택했습니다."))
        if (set(route) == {"kind", "target"} and route["kind"] == "handoff"
                and route["target"] in _targets(design, agent)):
            return dict(route, agent=agent, reason=tr("An existing handoff was explicitly requested.",
                                                      "기존 위임 경로를 명시적으로 요청했습니다."))
    raise Problem(tr("Select an assigned skill or connected agent.", "할당된 스킬 또는 연결된 에이전트를 선택하세요."), 422)


def require_approval(choice, installed_skills):
    if choice["kind"] == "skill":
        allowed = installed_skills.get(choice["agent"]) if isinstance(installed_skills, dict) else None
        if not isinstance(allowed, list) or choice["skill"] not in allowed:
            raise Problem(tr("Deploy this skill with operator approval first.",
                             "먼저 운영자 승인을 받아 스킬을 배포하세요."), 403)


def _procedure(design, choice):
    agent = design["agents"][choice["agent"]]
    return _body(_content(design, agent, choice["skill"]))


def instruction(design, choice):
    if choice["kind"] != "skill":
        return ""
    return (f"Selected procedure {choice['skill']} @ {choice['version']}. "
            "Standing rules and access restrictions take precedence.\n" + _procedure(design, choice))


def history(choice, evidence=None):
    """Only trusted runtime events can attest use. Never inspect generated prose."""
    if choice["kind"] != "skill":
        return dict(choice)
    expected = {key: choice[key] for key in ("agent", "skill", "version")}
    confirmed = evidence == dict(expected, event="skill_used")
    return dict(choice, use="confirmed" if confirmed else "unknown")


def _conflicts(rules, procedure):
    # Conservative lexical warnings, never a permission decision.
    negative = re.compile(r"\b(?:never|no|not|avoid|forbid\w*|don['’]t)\b|금지|하지\s*마|않", re.I)

    def actions(text):
        for sentence in re.split(r"[.?!;\n]", text.casefold()):
            for verb in re.findall(r"\b(?:read|write|edit|delete|send|publish|share|run|execute|upload|download|"
                                   r"include|omit|cite|use|delegate|access)\b|읽기|쓰기|삭제|전송|실행|공유", sentence):
                yield verb, bool(negative.search(sentence))

    standing = set(actions("\n".join(rules)))
    return [tr(f"Possible conflict with standing rules about “{verb}”.",
               f"‘{verb}’ 관련 상시 규칙과 충돌할 수 있습니다.")
            for verb in sorted({v for v, neg in actions(procedure) if (v, not neg) in standing})]


def preview(design, agent, route=None):
    choice = plan(design, agent, route)
    item = design["agents"][agent]
    rules = [item[k] for k in ("role", "input", "output") if item.get(k)]
    for resource in design.get("resources", {}):
        mode, _, _ = resolve_access(design, agent, resource)
        rules.append(f"/resources/{resource} ({mode})")
    if choice["kind"] == "handoff":
        edge = next(e for e in design["connections"]
                    if e["source"] == agent and e["target"] == choice["target"])
        rules.extend(value for value in (edge.get("input"), edge.get("output")) if value)
    from .deployment import preview_files
    if choice["kind"] == "skill":
        choice["procedure"] = _procedure(design, choice)
    return dict(choice, rules=rules, available=available(design, agent), handoffs=_targets(design, agent),
                conflicts=_conflicts(rules, choice.get("procedure", "")), **preview_files(design, choice))
