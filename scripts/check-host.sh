#!/bin/sh
# Host-only verification. No real project content is sent to model providers.
set -eu
cd "$(dirname "$0")/.."
umask 077
export PYTHONDONTWRITEBYTECODE=1
install="" live="" serve=""
for flag in "$@"; do
    case "$flag" in
        --install) install=--install ;;
        --live) live=--live ;;
        --serve) serve=yes ;;
        *) echo 'Usage: ./scripts/check-host.sh [--install] [--live] [--serve]' >&2; exit 2 ;;
    esac
done
python3 - <<'PY'
import socket, sys
from backend.i18n import tr
try:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
except OSError as exc:
    sys.exit(tr(f"Cannot open local port ({exc}). Run in a host terminal.", f"로컬 포트 열기 실패 ({exc}). 호스트의 일반 터미널에서 실행하세요."))
PY
export STUDIO_OPENCLAW_ENABLED=1 STUDIO_OPENCLAW_AUTH=siwc
model=$(python3 -c 'from backend.runtime import DEFAULT_MODEL; print(DEFAULT_MODEL)')
./scripts/openclaw-operator.sh login-chatgpt
failed=0
./scripts/check-browser.sh ${install:+"$install"} || failed=1
python3 -B scripts/check-openclaw.py --model "$model" ${live:+"$live"} || failed=1
if [ "$failed" = 1 ]; then
    if [ "${STUDIO_LANG:-en}" = ko ]; then echo '검증 실패 항목이 있습니다. 위의 오류를 확인하세요.' >&2
    else echo 'Some checks failed. Review the errors above.' >&2; fi
    exit 1
fi
if [ "$serve" = yes ]; then
    exec python3 studio.py serve
fi
