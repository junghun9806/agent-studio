#!/bin/sh
# One-command isolated browser checks from a regular Linux terminal.
set -eu
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
python3 - <<'PY'
import socket, sys
from backend.i18n import tr
try:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
except OSError as error:
    sys.exit(tr(f"Cannot start local server ({error}). Use a terminal that allows local sockets.", f"로컬 서버를 열 수 없습니다 ({error}). 로컬 소켓을 허용하는 터미널에서 다시 실행하세요."))
print(tr("Local server port available", "로컬 서버 포트 확인 완료"))
PY
if [ "${1:-}" = "--install" ]; then
    if [ ! -x .venv/browser/bin/python ]; then
        python3 -m venv .venv/browser
    fi
    .venv/browser/bin/python -m pip install 'playwright>=1.45,<2'
    if [ -z "${STUDIO_CHROMIUM:-}" ]; then
        .venv/browser/bin/python -m playwright install chromium
    fi
fi
python=python3
if [ -x .venv/browser/bin/python ]; then python=.venv/browser/bin/python; fi
"$python" - <<'PY'
import sys, unittest
from backend.i18n import tr
suite = unittest.defaultTestLoader.discover("tests/e2e")
result = unittest.TextTestRunner(verbosity=2).run(suite)
if result.skipped:
    sys.exit(tr("Some browser tests were skipped. To install dependencies run ./scripts/check-browser.sh --install.", "건너뛴 브라우저 테스트가 있습니다. 설치가 필요하면 ./scripts/check-browser.sh --install 을 사용하세요."))
sys.exit(0 if result.testsRun and result.wasSuccessful() else 1)
PY
