#!/bin/sh
set -eu

studio_dir=$(CDPATH= cd "$(dirname "$0")" && pwd)
python_bin=${PYTHON_BIN:-python3}
export PYTHONDONTWRITEBYTECODE=1

if ! command -v "$python_bin" >/dev/null 2>&1 ||
   ! "$python_bin" -c 'import sys, tkinter; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
    printf '%s\n' 'Install Python 3.10 or newer from https://www.python.org/downloads/macos/ and reopen launch.command.' >&2
    exit 1
fi

exec "$python_bin" "$studio_dir/app.py" "$@"
