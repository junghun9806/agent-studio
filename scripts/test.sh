#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s agent-designer
python3 -m unittest discover -s backend -t .
python3 -m unittest discover -s tests/contract
python3 -m unittest discover -s integration
if command -v node >/dev/null; then
  for file in frontend/*.js; do node --input-type=module --check < "$file"; done
  node --experimental-default-type=module frontend/graph.test.mjs
  node --experimental-default-type=module frontend/organization.test.mjs
  export NODE_PATH="${NODE_PATH:-/usr/share/nodejs}"
  if node -e 'require("jsdom")' 2>/dev/null; then
    node --experimental-default-type=module integration/editor.mjs
    for file in frontend/adaptive-ko.test.mjs frontend/openclaw.test.mjs frontend/handoffs.test.mjs frontend/routing.test.mjs frontend/automation.test.mjs; do
      node --experimental-default-type=module "$file"
    done
  else
    echo 'SKIP • DOM checks need jsdom'
  fi
else
  echo 'SKIP • JS checks need Node.js 20.10+'
fi
python3 -m unittest discover -s tests/e2e -v
