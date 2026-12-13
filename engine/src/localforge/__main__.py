"""LocalForge prerequisite and operational command-line entry points."""

import argparse
import json
from pathlib import Path

from localforge.config import Settings
from localforge.doctor import collect_report
from localforge.errors import ConfigurationError
from localforge.serialization import canonical_json_bytes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="localforge")
    commands = parser.add_subparsers(dest="command", required=True)
    doctor = commands.add_parser("doctor", help="Inspect prerequisites without installing them")
    doctor.add_argument("--output", type=Path, help="Also save this JSON report to a new file")
    config = commands.add_parser("config", help="Validate canonical LocalForge configuration")
    config_commands = config.add_subparsers(dest="config_command", required=True)
    validate = config_commands.add_parser("validate", help="Validate and normalize a TOML file")
    validate.add_argument("path", type=Path)
    mcp = commands.add_parser('mcp', help='Serve the approved tools over stdio; requires an existing conductor')
    mcp.add_argument('--state-root', type=Path, required=True)
    from localforge.cli.commands import add_commands, dispatch
    add_commands(commands)
    args = parser.parse_args(argv)
    if args.command == 'mcp':
        from localforge.mcp.server import main as mcp_main
        return mcp_main(['--state-root', str(args.state_root)])
    if args.command == "config":
        try:
            settings = Settings.from_toml(args.path)
        except ConfigurationError as exc:
            parser.error(str(exc))
        print(canonical_json_bytes(settings).decode("utf-8"))
        return 0
    if args.command != 'doctor':
        return dispatch(args, parser)
    report = collect_report()
    document = json.dumps(report, indent=2, ensure_ascii=True) + "\n"
    if args.output:
        try:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(document)
        except FileExistsError:
            parser.error(f"Report already exists: {args.output}; choose a new path")
        except OSError as exc:
            parser.error(f"Could not write report {args.output}: {exc}")
    print(document, end="")
    return 0 if report["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
