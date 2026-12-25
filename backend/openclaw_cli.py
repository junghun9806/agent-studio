"""Small, non-shell boundary to the operator's local OpenClaw installation."""
from .i18n import tr, korean
from concurrent.futures import ThreadPoolExecutor, wait
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]


class RuntimeErrorResponse(Exception):
    def __init__(self, message, status=503):
        self.status = status
        super().__init__(message)


def binary():
    explicit = os.getenv("STUDIO_OPENCLAW_BIN")
    local = ROOT / ".openclaw-runtime/node_modules/.bin/openclaw"
    user = Path.home() / ".local/bin/openclaw"
    value = explicit or (str(user) if user.is_file() else str(local) if local.is_file() else "openclaw")
    found = shutil.which(value)
    return str(Path(found).absolute()) if found else None


def environment(folder):
    # Keep provider credentials in the operator's credential store/environment.
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("OPENCLAW_", "STUDIO_OPENCLAW_"))
           and not k.endswith(("_BOT_TOKEN", "_APP_TOKEN"))}
    if (folder / "chatgpt-only").is_file():
        from .account import auth_dir
        env["OPENCLAW_AGENT_DIR"] = str(auth_dir())
        # Do not silently switch a subscription deployment to ambient API billing.
        for name in ("OPENAI_API_KEY", "OPENAI_API_KEYS", "OPENAI_API_KEY_EXTRA", "CODEX_API_KEY"):
            env.pop(name, None)
    env.update(OPENCLAW_STATE_DIR=str(folder / "state"), OPENCLAW_CONFIG_PATH=str(folder / "openclaw.json"),
               OPENCLAW_NO_RESPAWN="1", NO_COLOR="1")
    cli = binary()
    for launcher, modules in (
        (ROOT / ".openclaw-runtime/node_modules/.bin/openclaw", ROOT / ".openclaw-runtime/node_modules"),
        (Path.home() / ".local/bin/openclaw", Path.home() / ".local/share/openclaw-cli/node_modules"),
    ):
        if cli == str(launcher) and (modules / "node/bin/node").is_file():
            env["PATH"] = os.pathsep.join([str(modules / "node/bin"), str(modules / ".bin"), env.get("PATH", "")])
            break
    return env


def redact(text, folder=None):
    if folder and (folder / "openclaw.json").exists():
        token = json.loads((folder / "openclaw.json").read_bytes()).get("gateway", {}).get("auth", {}).get("token")
        if isinstance(token, str) and token:
            text = text.replace(token, "[redacted]")
    for key, secret in os.environ.items():
        if len(secret) >= 8 and key.endswith(("_KEY", "_SECRET", "_TOKEN", "_PASSWORD")):
            text = text.replace(secret, "[redacted]")
    return re.sub(r'(?i)\b(?:sk-[\w-]{12,}|bearer\s+[\w.-]+)', '[redacted]', text)


def terminate(proc):
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(4)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        except ProcessLookupError:
            proc.wait()


def execute(folder, *args, text=None, timeout=25, cancel=None):
    executable = binary()
    if not executable:
        raise RuntimeErrorResponse(tr("OpenClaw CLI not found.", "OpenClaw CLI를 찾을 수 없습니다."))
    label = args[0]
    try:
        with subprocess.Popen([executable, *args], env=environment(folder), cwd=folder,
                              stdin=subprocess.PIPE if text is not None else subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE if label=="agent" else subprocess.DEVNULL, start_new_session=True) as proc:
            deadline = time.monotonic() + timeout
            payload = text.encode() if text is not None else None
            # Keep one continuous pipe writer. Retrying communicate(None) after a
            # poll timeout can abandon a partially written input and never send EOF.
            with ThreadPoolExecutor(max_workers=1) as io:
                try:
                    if cancel and cancel():
                        raise RuntimeErrorResponse(tr("Stop requested.", "중지 요청을 받았습니다."), 409)
                    transfer = io.submit(proc.communicate, payload, timeout=timeout)
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise subprocess.TimeoutExpired(label, timeout)
                        done, _ = wait([transfer], timeout=min(.25, remaining) if cancel else remaining)
                        if done:
                            output, diagnostic = transfer.result()
                            break
                        if cancel and cancel():
                            raise RuntimeErrorResponse(tr("Stop requested.", "중지 요청을 받았습니다."), 409)
                except subprocess.TimeoutExpired:
                    raise RuntimeErrorResponse((f"OpenClaw {label} 시간 초과" if korean() else f"OpenClaw {label} timed out"), 504) from None
                finally:
                    # Terminate before joining the I/O thread so a blocked pipe is released.
                    terminate(proc)
            if proc.returncode:
                # Match only known diagnostics. Never persist stderr or profile identifiers.
                if label == "agent" and any(b"No credentials found for profile" in stream
                                            for stream in (diagnostic or b"",output)):
                    raise RuntimeErrorResponse(tr("OpenClaw could not load the model authentication profile.",
                                                  "OpenClaw가 모델 인증 프로필을 불러오지 못했습니다."),401)
                if label == "skills" and b"connect EPERM" in output:
                    raise RuntimeErrorResponse(tr("Gateway connection blocked during skill lookup.", "스킬 조회를 위한 Gateway 연결이 차단되었습니다."))
                raise RuntimeErrorResponse((f"OpenClaw {label} 명령 실패 (종료 코드 {proc.returncode}). 설정과 인증을 확인하세요." if korean() else f"OpenClaw {label} failed (exit {proc.returncode}). Check configuration and authentication."))
    except OSError as error:
        raise RuntimeErrorResponse((f"OpenClaw {label} 실행 불가" if korean() else f"Cannot run OpenClaw {label}")) from error
    if label == "--version":
        return redact(output.decode(errors="replace").strip(), folder)[:120]
    try:
        data = json.loads(output)
        if isinstance(data, (dict, list)):
            return data
    except (ValueError, RecursionError):
        pass
    raise RuntimeErrorResponse((f"OpenClaw {label} JSON 응답을 확인할 수 없습니다." if korean() else f"Invalid JSON response from OpenClaw {label}."))


def turn_seconds(default):
    try:
        timeout = int(os.getenv("STUDIO_OPENCLAW_TURN_SECONDS", str(default)))
    except ValueError:
        timeout = 0
    if not 1 <= timeout <= 3600:
        raise RuntimeErrorResponse(tr("Model timeout must be 1–3600 seconds.", "모델 응답 제한은 1–3600초입니다."))
    return timeout


def skill_claims(meta):
    """Read only the runtime envelope, never payloads, choices or tool output."""
    if isinstance(meta, dict):
        for source in (meta, meta.get("agentMeta")):
            if isinstance(source, dict):
                for key in ("skillEvidence", "skill_evidence"):
                    if key in source:
                        yield source[key]


def turn_result(folder, agent, session, output, usage, claims):
    result = {"agent": agent, "output": redact(output, folder), "usage": usage, "session_id": session}
    # A stream may repeat one attestation. Ambiguous or malformed claims stay unknown.
    evidence = None
    for claim in claims:
        if (not isinstance(claim, dict) or set(claim) != {"agent", "event", "skill", "version"}
                or claim["event"] != "skill_used" or claim["agent"] != agent
                or not isinstance(claim["skill"], str) or not isinstance(claim["version"], str)
                or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}", claim["skill"])
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", claim["version"])
                or (evidence is not None and evidence != claim)):
            return result
        evidence = claim
    if evidence and redact(json.dumps(evidence), folder) == json.dumps(evidence):
        result["skill_evidence"] = evidence
    return result


def turn(folder, agent, message, session, cancel, timeout=None):
    if timeout is None:
        timeout = turn_seconds(300)
    data = execute(folder, "agent", "--agent", agent, "--session-id", session, "--message-file", "-",
                   "--json", "--timeout", str(timeout), text=message, timeout=timeout+30, cancel=cancel)
    result = data.get("result", data)
    meta = result.get("meta") or {}
    payloads = result.get("payloads") or []
    if (data.get("status") in ("error", "failed", "aborted", "timeout") or data.get("error") or
            meta.get("error") or meta.get("aborted") or any(pick.get("isError") for pick in payloads)):
        raise RuntimeErrorResponse(tr("OpenClaw reported a failed step.", "OpenClaw가 단계 실패를 보고했습니다."))
    if (meta.get("stopReason") or result.get("stopReason")) in ("length","max_tokens","tool_calls","toolUse","cancelled","aborted"):
        raise RuntimeErrorResponse(tr("Incomplete agent response.", "에이전트 응답이 완료되지 않았습니다."))
    texts = [p["text"].strip() for p in payloads if isinstance(p.get("text"),str)
             and p["text"].strip() and p.get("phase") not in ("commentary","progress","tool","thinking")
             and p.get("type") not in ("tool_call","tool_result","thinking")]
    output = "\n".join(texts)
    if not output:
        raise RuntimeErrorResponse(tr("The agent returned no text.", "에이전트가 텍스트 응답을 반환하지 않았습니다."))
    info = meta.get("agentMeta") or {}
    usage = {k: v for k, v in (info.get("usage") or {}).items()
             if k in ("input", "output", "total", "cacheRead", "cacheWrite") and type(v) in (int, float)}
    return turn_result(folder, agent, session, output, usage, skill_claims(meta))
