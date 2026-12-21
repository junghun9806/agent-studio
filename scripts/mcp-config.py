"""Print a portable MCP client config for this checkout without editing client settings."""
import argparse
import json
from pathlib import Path
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--write", action="store_true", help="Include tools for saving projects and simulation results.")
parser.add_argument("--db", type=Path, help="Select the database also used by the web editor.")
parser.add_argument("--openclaw", action="store_true", help="Enable real OpenClaw actions including paid calls.")
args = parser.parse_args()
if args.openclaw and not args.write:
    parser.error("--openclaw requires --write")
command = [str(Path(__file__).resolve().parents[1] / "studio.py"), "mcp"]
if args.db:
    command.extend(["--db", str(args.db.resolve())])
if not args.write:
    command.append("--read-only")
server = {"command": sys.executable, "args": command, "env": {"STUDIO_OPENCLAW_ENABLED": "1" if args.openclaw else "0"}}
print(json.dumps({"mcpServers": {"research-studio": server}},
                 indent=2, ensure_ascii=False))
