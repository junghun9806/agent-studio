"""One OpenClaw OAuth owner per Linux user, independent of project and deployment."""
from .i18n import tr
import os
import re
from pathlib import Path
import stat

ROOT = Path(__file__).resolve().parents[1]


def _private(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError(tr("Check the Studio authentication directory owner and permissions (0700).", "Studio 인증 폴더의 소유자와 접근 권한(0700)을 확인하세요."))


def account_root(*, promote=False):
    # A workspace-only migration can stage the original sealed directory here.
    # Move it as a unit on the operator's host. Never copy refresh tokens.
    staged = ROOT / "data" / f"account-{os.getuid()}"
    home = Path.home() / ".local/state/research-agent-studio"
    if staged.exists() or staged.is_symlink():
        _private(staged)
        if home.exists() or home.is_symlink():
            raise PermissionError(tr("Both the current and pending authentication directories exist. Neither was overwritten.", "기존 사용자 인증 폴더와 이전 대기 폴더가 모두 있습니다. 덮어쓰지 않습니다."))
        if not promote:
            return staged
        home.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        staged.rename(home)
    if home.exists() or home.is_symlink():
        _private(home)
    return home


def auth_dir():
    root = account_root()
    # Preserve the original SQLite owner ID when adopting an existing login.
    owner = "main"
    if (root / "owner").is_file():
        owner = (root / "owner").read_text().strip()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", owner):
            raise ValueError(tr("Check the authentication owner ID.", "인증 소유자 ID를 확인하세요."))
    return root / "agents" / owner / "agent"


def connected(status):
    profiles = status.get("auth", {}).get("oauth", {}).get("profiles", [])
    return any(p.get("provider") == "openai" and p.get("status") == "ok" for p in profiles)
