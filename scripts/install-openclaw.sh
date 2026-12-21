#!/bin/sh
# Use a private Node for OpenClaw. Do not change nvm, global npm or shell startup files.
set -eu
umask 077
cd "$(dirname "$0")/.."
case "${1:---user}" in
    --user)
        prefix="$HOME/.local/share/openclaw-cli"
        launcher="$HOME/.local/bin/openclaw"
        if [ -L "$launcher" ] || { [ -e "$launcher" ] && ! grep -qx '# Agent Studio managed OpenClaw launcher' "$launcher"; }; then
            echo "Existing launcher left untouched: $launcher" >&2
            exit 1
        fi
        ;;
    --project)
        prefix="$PWD/.openclaw-runtime"
        launcher=""
        ;;
    *) echo "Usage: $0 [--user|--project]" >&2; exit 2 ;;
esac
command -v npm >/dev/null || { echo 'npm is required' >&2; exit 1; }
export npm_config_cache="$prefix/cache"
export npm_config_fetch_retries=1
export npm_config_fetch_retry_mintimeout=1000
export npm_config_fetch_timeout=30000
version="${STUDIO_OPENCLAW_VERSION:-latest}"
npm view "openclaw@$version" version --json >/dev/null
mkdir -p "$prefix"
if [ ! -f "$prefix/package.json" ]; then
    printf '%s\n' '{"name":"studio-runtime","private":true}' > "$prefix/package.json"
fi
npm install --prefix "$prefix" --save-exact --no-audit --no-fund node@24
export PATH="$prefix/node_modules/node/bin:$PATH"
npm install --prefix "$prefix" --save-exact --no-audit --no-fund "openclaw@$version"
node --version
"$prefix/node_modules/.bin/openclaw" --version
if [ -n "$launcher" ]; then
    mkdir -p "$HOME/.local/bin"
    tmp=$(mktemp "$HOME/.local/bin/.studio-openclaw.XXXXXX")
    trap 'rm -f "$tmp"' EXIT
    cat > "$tmp" <<'END'
#!/bin/sh
# Agent Studio managed OpenClaw launcher
prefix="$HOME/.local/share/openclaw-cli"
export PATH="$prefix/node_modules/node/bin:$prefix/node_modules/.bin:$PATH"
exec "$prefix/node_modules/.bin/openclaw" "$@"
END
    chmod 700 "$tmp"
    mv -T "$tmp" "$launcher"
    echo "Installed: $launcher"
    if [ "$(command -v openclaw || true)" != "$launcher" ]; then
        echo 'Check PATH order. Put $HOME/.local/bin before other OpenClaw installations.'
    fi
fi
