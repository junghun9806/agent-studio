"""Interactive operator commands, unavailable through web and MCP requests."""
from .i18n import tr
import argparse
import json
import os
from pathlib import Path
import subprocess

from .openclaw_cli import ROOT, RuntimeErrorResponse, binary, environment, execute
from .runtime import Runtime, read


def login_chatgpt(dep):
    if dep.get("auth_method") != "siwc":
        raise RuntimeErrorResponse(tr("Select a deployment configured for ChatGPT login first.", "ChatGPT 로그인용 배포를 먼저 선택하세요."))
    from .account import account_root, auth_dir, connected
    from .runtime import write

    root = account_root(promote=True)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    owner = auth_dir()
    agent = owner.parent.name
    # A dedicated one-agent config keeps login changes out of deployed configs.
    folder = root / "login"
    folder.mkdir(mode=0o700, exist_ok=True)
    (folder / "chatgpt-only").touch(mode=0o600)
    config = folder / "openclaw.json"
    settings = read(config)
    settings["agents"] = {"ownership": "explicit", "entries": {
        agent: {"agentDir": str(owner), "workspace": str(folder / "workspace")}}}
    settings["tools"] = {"deny": ["*"]}
    write(config, settings)

    def signed_in():
        return connected(execute(folder, "models", "status", "--agent", agent, "--json", timeout=90))

    if not signed_in():
        result = subprocess.call([binary(), "models", "auth", "login", "--provider", "openai",
                                  "--method", "siwc", "--agent", agent], cwd=folder, env=environment(folder))
        if result or not signed_in():
            raise RuntimeErrorResponse(tr("Could not verify ChatGPT login for this user.", "사용자 ChatGPT 로그인 완료를 확인하지 못했습니다."))
    print(tr("User ChatGPT OAuth connection verified", "사용자 ChatGPT OAuth 연결 확인"), flush=True)
    return 0


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "data/studio.sqlite3")
    parser.add_argument("command", choices=["models", "channels", "config", "sandbox", "doctor", "health",
                                             "paths", "send-result", "login-chatgpt"])
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error(tr("Studio database not found.", "Studio DB를 찾을 수 없습니다."))
    rt = Runtime(args.db)
    with rt.lock():
        dep = read(rt.active)
        if not dep:
            parser.error(tr("Deploy a project first.", "프로젝트를 먼저 배포하세요."))
        folder = rt.folder()
        if args.command == "paths":
            print(json.dumps({"config": str(folder / "openclaw.json"), "state": str(folder / "state"),
                              "channel_plan": str(folder / "channel-plan.json"), "deployment": dep},
                             ensure_ascii=False, indent=2))
            return 0
        if not binary():
            parser.error(tr("OpenClaw CLI not found.", "OpenClaw CLI를 찾을 수 없습니다."))
        if args.command == "login-chatgpt":
            if rt.running() or rt.current():
                parser.error(tr("Stop running jobs and the Gateway before signing in.", "로그인 설정 전에 실행 중인 작업과 Gateway를 중지하세요."))
            try:
                return login_chatgpt(dep)
            except (RuntimeErrorResponse, OSError, ValueError) as error:
                parser.error(str(error))
        command = [args.command, *args.arguments]
        if args.command == "send-result":
            if not rt.enabled or len(args.arguments) != 2 or not args.arguments[0].isalnum():
                parser.error(tr("Enable live runs and use send-result JOB_ID ROUTE_INDEX.", "실행 활성화 후 send-result JOB_ID ROUTE_INDEX 형식으로 지정하세요."))
            try:
                job = rt.job(args.arguments[0])
                index = int(args.arguments[1])
                if index < 0:
                    raise ValueError()
                route = read(folder / "channel-plan.json")["outbound"][index]
            except (ValueError, IndexError, RuntimeErrorResponse):
                parser.error(tr("Check the job ID and outbound route index.", "실행 ID와 발신 경로 번호를 확인하세요."))
            if (job["status"] != "succeeded" or job["deployment"] != dep["generation"]
                    or not route["approved"] or job["path"][-1] != route["agent"]
                    or not job["steps"] or job["steps"][-1].get("agent") != route["agent"]):
                parser.error(tr("The last successful step in this deployment must match the approved outbound route.", "현재 배포에서 성공한 마지막 단계와 승인된 발신 경로가 일치해야 합니다."))
            from .deployment import _policy
            try:
                policy = _policy(dep["design_sha256"], [])
            except ValueError:
                parser.error(tr("Check the active outbound approval file.", "현재 발신 승인 파일을 확인하세요."))
            expected = {k:v for k,v in route.items() if k != "approved"}
            if expected not in policy.get("outbound", []):
                parser.error(tr("Current policy does not permit sending.", "현재 운영 정책에서 발신이 승인되지 않았습니다."))
            output = job["steps"][-1]["output"]
            print(json.dumps({"route":route, "text":output}, ensure_ascii=False, indent=2))
            if input(tr("Type the exact recipient to send the result above > ", "위 결과를 발송하려면 수신자를 그대로 입력하세요 > ")) != route["recipient"]:
                parser.error(tr("Delivery cancelled.", "발송을 취소했습니다."))
            command = ["message", "send", "--channel", route["channel"], "--account", route["account"],
                       f"--target={route['recipient']}", "--message=" + output, "--json"]
        return subprocess.call([binary(), *command], cwd=folder, env=environment(folder))


if __name__ == "__main__":
    raise SystemExit(main())
