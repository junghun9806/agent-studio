"""JSON command-line interface for Studio designs."""

import argparse
import json
import sys
from pathlib import Path

from design import export_design

from analysis import analyze, compare, load_design_file


def main(argv=None):
    parser = argparse.ArgumentParser(prog="studio", description="Validate, analyze, or compare Studio designs.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("validate", help="Check a design file.").add_argument("design")
    commands.add_parser("analyze", help="Show channel paths and effective folder access.").add_argument("design")
    export = commands.add_parser("export", help="Export a design to a new folder.")
    export.add_argument("design")
    export.add_argument("destination", type=Path)
    diff = commands.add_parser("diff", help="Compare two designs and their effective access.")
    diff.add_argument("before")
    diff.add_argument("after")
    args = parser.parse_args(argv)
    try:
        if args.command == "diff":
            result = compare(load_design_file(args.before), load_design_file(args.after))
        else:
            design = load_design_file(args.design)
            if args.command == "export":
                export_design(design, args.destination)
                result = {"design": design["name"], "destination": str(args.destination.resolve())}
            elif args.command == "analyze":
                result = analyze(design)
            else:
                result = {"valid": True, "design": design["name"]}
    except (OSError, ValueError) as error:
        print(json.dumps({"valid": False, "error": str(error)}, indent=2))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
