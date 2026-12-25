#!/usr/bin/env python3
"""Socket-free OpenClaw CLI fixture copied into a temporary test directory."""

import json
import os
from pathlib import Path
import signal
import sys
import time


ROOT = Path(__file__).resolve().parent
CONTROL = ROOT / "control.json"
EVENTS = ROOT / "events.jsonl"
GATEWAY = ROOT / "gateway.pid"
MODEL = "openai/studio-test"


def control():
    try:
        return json.loads(CONTROL.read_text())
    except FileNotFoundError:
        return {}


def record(command, **fields):
    line = json.dumps({"command": command, **fields}) + "\n"
    with EVENTS.open("a", encoding="utf-8") as stream:
        stream.write(line)


def respond(value):
    print(json.dumps(value))
    return 0


def diagnostic(reason):
    for name in ("OPENAI_API_KEY", "OPENCLAW_GATEWAY_TOKEN"):
        if name in os.environ:
            print(f"{name}={os.environ[name]}", file=sys.stderr)
    print(reason, file=sys.stderr)
    return 1


def gateway(args):
    pid = str(os.getpid())
    stopped = False

    def stop(_signal, _frame):
        nonlocal stopped
        stopped = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    record("gateway run", pid=int(pid), port=int(args[args.index("--port") + 1]))
    GATEWAY.write_text(pid)
    try:
        deadline = time.monotonic() + 60
        while not stopped and ROOT.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
    finally:
        if GATEWAY.exists() and GATEWAY.read_text() == pid:
            GATEWAY.unlink()
    return 0


def agent(args):
    if "--json" not in args or args[args.index("--message-file") + 1] != "-":
        return diagnostic("Expected an agent request in JSON mode with stdin input")
    name = args[args.index("--agent") + 1]
    session = args[args.index("--session-id") + 1]
    timeout = int(args[args.index("--timeout") + 1])
    message = sys.stdin.read()
    record("agent", agent=name, session=session, timeout=timeout, input=message)
    deadline = time.monotonic() + 20
    while control().get("pause_agent") == name and time.monotonic() < deadline:
        time.sleep(0.05)
    if control().get("failure_agent") == name:
        return diagnostic(f"Fixture failure in {name}")
    text = f"Response from {name}"
    if "\nAllowed next: " in message:
        allowed = json.loads(message.rsplit("\nAllowed next: ", 1)[1])
        targets = control().get("delegate", {}).get(name, allowed)
        text = json.dumps({"output": text, "next": targets})
    if control().get("handoff_fixture"):
        text = message + {"search-planner":"-A", "evidence-reviewer":"-B", "review-writer":"-C"}[name]
    if control().get("claims_fixture") and "STUDIO_CLAIMS:" in message:
        previous = {"search-planner": None, "evidence-reviewer":"a1_s1", "review-writer":"a2_c1"}[name]
        if not previous or previous in message:
            row = {
                "search-planner": dict(id="s1",kind="source",text="5 orders",locator="orders.csv v1"),
                "evidence-reviewer": dict(id="c1",kind="calculation",text="5 x 2 = 10"),
                "review-writer": dict(id="c2",kind="claim",text="10 units are needed")
            }[name]
            row["refs"] = [dict(id=previous,relation="derived")] if previous else []
            text = row["text"] + "\nSTUDIO_CLAIMS: " + json.dumps([row])
    if control().get("echo_credentials_agent") == name:
        config = json.loads(Path(os.environ["OPENCLAW_CONFIG_PATH"]).read_text())
        token = config["gateway"]["auth"]["token"]
        text += f"\nProvider: {os.environ['OPENAI_API_KEY']}\nGateway: {token}"
    return respond({
        "result": {
            "payloads": [{"text": text}],
            "meta": {"agentMeta": {"usage": {"input": 1, "output": 2}}},
        },
    })


def main(args):
    if "--version" in args:
        print("OpenClaw 2026.12.19")
        return 0
    if args[:2] == ["gateway", "run"]:
        return gateway(args)
    if args and args[0] == "agent":
        return agent(args)
    if "--json" not in args:
        return diagnostic("Expected a JSON CLI query")
    if args[:2] == ["config", "validate"]:
        record("config validate")
        if control().get("reject_config"):
            return diagnostic("Fixture rejected the generated configuration")
        return respond({"valid": True})
    if args[0] == "health":
        return respond({"ok": GATEWAY.is_file()})
    if args[0] in ("models", "skills") and Path(os.environ["OPENCLAW_CONFIG_PATH"]).is_file():
        if "--agent" not in args or args[args.index("--agent") + 1] not in ("search-planner", "manager"):
            return diagnostic("Missing inspection agent")
    if args[:2] == ["models", "list"]:
        return respond({"models": [{"key": MODEL, "name": "Studio test"}]})
    if args[:2] == ["models", "status"]:
        secret = os.environ.get("OPENAI_API_KEY", "")
        return respond({
            "providers": [{"provider": "openai", "status": "ok"}],
            "auth": {"oauth": {"profiles": [{"provider": "openai", "status": "ok"}]
                               if os.getenv("OPENCLAW_AGENT_DIR") else []},
                     "providers": [
                {"provider": "openai", "effective": {"kind": "env", "detail": secret}},
            ]},
        })
    if args[:2] == ["skills", "list"]:
        return respond({"skills": [{"name": "summarize"}]})
    return diagnostic("Unexpected CLI command")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
