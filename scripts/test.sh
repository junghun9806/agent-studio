#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s agent-designer
python3 -m unittest discover -s backend -t .
python3 -m unittest discover -s tests/contract
python3 -m unittest discover -s integration
if command -v node >/dev/null; then
  for file in frontend/*.js frontend/lab/*.js frontend/execution/*.js; do node --input-type=module --check < "$file"; done
  node --experimental-default-type=module frontend/graph.test.mjs
  node --experimental-default-type=module frontend/organization.test.mjs
  for file in frontend/execution/projection.test.mjs frontend/execution/replay.test.mjs; do node --experimental-default-type=module "$file"; done
  export NODE_PATH="${NODE_PATH:-/usr/share/nodejs}"
  if node -e 'require("jsdom")' 2>/dev/null; then
    failed=0
    for file in integration/editor.mjs integration/qa-*.mjs frontend/*.test.mjs frontend/lab/*.test.mjs frontend/execution/*.test.mjs; do
      case "$file" in
        frontend/graph.test.mjs|frontend/organization.test.mjs|frontend/execution/projection.test.mjs|frontend/execution/replay.test.mjs) continue ;;
      esac
      node --experimental-default-type=module "$file" || failed=1
    done
    [ "$failed" -eq 0 ] || exit 1
  else
    echo 'SKIP • DOM checks need jsdom'
  fi
else
  echo 'SKIP • JS checks need Node.js 20.10+'
fi
python3 -m unittest discover -s tests/e2e -v
