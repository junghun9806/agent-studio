#!/bin/sh
# Install a per-user service only on explicit invocation.
set -eu
umask 077
cd "$(dirname "$0")/.."
unit=research-agent-studio.service
path="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/$unit"
emit_unit() {
    python3 - <<'PY'
from pathlib import Path
import sys
def quote(value):
    if any(ord(c) < 32 for c in value):
        raise SystemExit("Invalid service path")
    return value.replace(chr(92),chr(92)*2).replace('"',chr(92)+'"').replace('%','%%')
base=quote(str(Path.cwd()))
python=quote(sys.executable)
print(f'''# Agent Studio managed service
[Unit]
Description=Agent Studio
After=network.target

[Service]
Type=simple
WorkingDirectory={base}
ExecStart="{python}" -B studio.py serve
Environment=STUDIO_OPENCLAW_ENABLED=1 STUDIO_SERVICE=1
EnvironmentFile=-%h/.config/research-agent-studio/service.env
RuntimeDirectory=research-agent-studio
RuntimeDirectoryMode=0700
UMask=0077
Restart=on-failure
RestartSec=5
TimeoutStopSec=30

[Install]
WantedBy=default.target''')
PY
}
case "${1:-help}" in
    print) emit_unit ;;
    install)
        mkdir -p "$(dirname "$path")"
        if [ -L "$path" ] || { [ -e "$path" ] && ! grep -qx '# Agent Studio managed service' "$path"; }; then
            echo "Existing service left untouched" >&2
            exit 1
        fi
        tmp=$(mktemp "$path.XXXXXX")
        trap 'rm -f "$tmp"' EXIT
        emit_unit > "$tmp"
        mv -T "$tmp" "$path"
        systemctl --user daemon-reload
        systemctl --user enable --now "$unit"
        ;;
    url)
        systemctl --user is-active --quiet "$unit"
        cat "${XDG_RUNTIME_DIR:?}/research-agent-studio/access-url"
        ;;
    status|start|stop|restart) systemctl --user "$1" "$unit" ;;
    disable) systemctl --user disable --now "$unit" ;;
    logs) journalctl --user -u "$unit" --no-pager -n 120 ;;
    *) echo "Usage: $0 print|install|url|status|start|stop|restart|disable|logs"; exit 2 ;;
esac
