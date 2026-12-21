"""Stage, validate and atomically switch Studio's managed user launcher."""
import argparse
import fcntl
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.i18n import tr
from backend.runtime import Runtime
from backend.openclaw_cli import execute, RuntimeErrorResponse

MARKER = b"# Agent Studio managed OpenClaw launcher\n"
BASE = Path.home() / ".local/share/openclaw-cli"
LAUNCHER = Path.home() / ".local/bin/openclaw"
PREVIOUS = BASE / "previous-launcher"


def managed(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_uid != os.getuid():
        raise SystemExit(tr("Studio-managed launcher not found.", "Studio에서 관리하는 실행기를 찾을 수 없습니다."))
    content = path.read_bytes()
    if not content.startswith(b"#!/bin/sh\n" + MARKER):
        raise SystemExit(tr("User-installed launchers are left unchanged.", "직접 설치한 실행기는 변경하지 않습니다."))
    return content


def replace(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(content)
        os.fchmod(temp.fileno(), 0o700)
    os.replace(temp.name, path)


def stage(version):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.-]+)?", version):
        raise SystemExit(tr("Specify an exact version such as 2026.12.15.", "고정 버전을 지정하세요. 예시 2026.12.15"))
    release = Path(tempfile.mkdtemp(prefix="release-", dir=BASE))
    try:
        (release / "package.json").write_text('{"name":"studio-release","private":true}')
        env = dict(os.environ, npm_config_cache=str(BASE / "cache"))
        npm = ["npm","install","--prefix",str(release),"--save-exact","--no-audit","--no-fund"]
        subprocess.run([*npm, "node@24"], check=True, env=env)
        env["PATH"] = str(release / "node_modules/node/bin") + os.pathsep + env["PATH"]
        subprocess.run([*npm, "openclaw@" + version], check=True, env=env)
        launcher = release / "launcher"
        content = b"#!/bin/sh\n" + MARKER + f"""prefix="$HOME/.local/share/openclaw-cli/{release.name}"
export PATH="$prefix/node_modules/node/bin:$prefix/node_modules/.bin:$PATH"
exec "$prefix/node_modules/.bin/openclaw" "$@"
""".encode()
        replace(launcher, content)
        os.environ["STUDIO_OPENCLAW_BIN"] = str(launcher)
        if execute(release, "--version", timeout=30).split()[:2] != ["OpenClaw",version]:
            raise SystemExit(tr("Installed version differs from the requested version.", "설치된 버전이 요청한 버전과 다릅니다."))
        return release, content
    except BaseException:
        shutil.rmtree(release, ignore_errors=True)
        raise


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    ops = parser.add_mutually_exclusive_group(required=True)
    ops.add_argument("--version")
    ops.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    managed(LAUNCHER)
    db = ROOT / "data/studio.sqlite3"
    if not db.is_file():
        parser.error(tr("Initialize the default Studio database first.", "기본 Studio DB를 먼저 준비하세요."))
    runtime = Runtime(db)
    with (BASE / "update.lock").open("a") as lock, runtime.lock():
        fcntl.flock(lock, fcntl.LOCK_EX)
        if runtime.running() or runtime.current():
            parser.error(tr("Stop the Gateway and jobs first.", "Gateway와 작업을 먼저 종료하세요."))
        current = managed(LAUNCHER)
        release = None
        if args.rollback:
            content = managed(PREVIOUS)
            os.environ["STUDIO_OPENCLAW_BIN"] = str(PREVIOUS)
        else:
            release, content = stage(args.version)
        try:
            if runtime.active.exists():
                # Check against a disposable state. Never migrate the live credential DB.
                with tempfile.TemporaryDirectory() as name:
                    temp = Path(name)
                    shutil.copyfile(runtime.folder() / "openclaw.json", temp / "openclaw.json")
                    if execute(temp, "config", "validate", "--json", timeout=90).get("valid") is not True:
                        parser.error(tr("Existing configuration failed validation", "기존 설정 검증 실패"))
            replace(PREVIOUS, current)
            replace(LAUNCHER, content)
        except BaseException:
            if release and managed(LAUNCHER) == current:
                shutil.rmtree(release, ignore_errors=True)
            raise
    print(tr("OpenClaw launcher updated. Use --rollback to restore the previous launcher.", "OpenClaw 실행기 교체 완료. 이전 실행기는 --rollback으로 복구할 수 있습니다."))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeErrorResponse, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
