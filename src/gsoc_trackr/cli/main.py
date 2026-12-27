from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from gsoc_trackr import __version__
from gsoc_trackr.services.catalogue import COMMANDS, Argument, Command


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gsoc-trackr",
        description="Evidence-backed answers about Google Summer of Code. Reads public data and never writes to it.",
    )
    parser.add_argument("--version", action="version", version=f"gsoc-trackr {__version__}")
    parser.add_argument("--home", type=Path, help="data folder (or set GSOC_TRACKR_HOME)")
    commands = parser.add_subparsers(dest="command", metavar="command", required=True)
    for command in COMMANDS:
        sub = commands.add_parser(command.name, help=command.help, description=command.help)
        for argument in command.arguments:
            _add(sub, argument, command.name)
        sub.add_argument("--json", action="store_true", help="print the full result as JSON")
    commands.add_parser("mcp", help="run the MCP server on standard input and output")
    for name, about in (
        ("install", "add the skill to your agents"),
        ("uninstall", "take the skill away again"),
    ):
        sub = commands.add_parser(name, help=about, description=f"{about}. Only touches files it wrote.")
        sub.add_argument(
            "agents", nargs="*", help="claude, codex, gemini, antigravity; default: those found here"
        )
        sub.add_argument(
            "--mcp", action="store_true", help="also the MCP server, through each agent's own command"
        )
        sub.add_argument("--dry-run", action="store_true", help="only show what would happen")
    return parser


# Optional arguments that read better without a dash, except where another word already has the place.
_POSITIONAL = ("query", "names", "name", "kind", "subject")
_OPTIONS = {("issues", "kind"), ("talk", "query")}


def _add(parser: argparse.ArgumentParser, argument: Argument, command: str) -> None:
    if argument.kind is bool:
        parser.add_argument(
            f"--{argument.name.replace('_', '-')}", action="store_const", const=True, help=argument.help
        )
        return
    options: dict = {"help": argument.help, "type": argument.kind}
    if argument.choices:
        options["choices"] = argument.choices
    positional = argument.required or (
        argument.name in _POSITIONAL and (command, argument.name) not in _OPTIONS
    )
    if positional:
        if argument.many:
            options["nargs"] = "+" if argument.required else "*"
        elif not argument.required:
            options["nargs"] = "?"
        parser.add_argument(argument.name, **options)
    else:
        if argument.many:
            options["action"] = "append"
        parser.add_argument(f"--{argument.name.replace('_', '-')}", **options)


def _run(command: Command, options: argparse.Namespace) -> int:
    # Imported here so that --help and --version start at once.
    from gsoc_trackr.net import FetchError
    from gsoc_trackr.services.context import Trackr, TrackrError

    values = {k: tuple(v) if isinstance(v, list) else v for k, v in vars(options).items()}
    trackr = Trackr(options.home)
    if not options.json:  # agents often read both streams as one, and JSON must stay readable
        trackr.say = lambda text: print(text, file=sys.stderr, flush=True)
    try:
        data = command.run(trackr, values)
    except (TrackrError, ValueError, FetchError) as error:
        print(f"gsoc-trackr: {error}", file=sys.stderr)
        return 1
    finally:
        trackr.close()
    print(json.dumps(data, ensure_ascii=False, indent=2) if options.json else command.render(data))
    return 0


def _install(options: argparse.Namespace) -> int:
    from gsoc_trackr import installer

    try:
        action = getattr(installer, options.command)
        report = action(options.agents, mcp=options.mcp, dry_run=options.dry_run)
    except installer.InstallError as error:
        print(f"gsoc-trackr: {error}", file=sys.stderr)
        return 1
    print("\n".join(report))
    return int(any(line.startswith("FAILED") for line in report))


def main(arguments: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        # Windows consoles default to a code page that cannot print many project names.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    options = build_parser().parse_args(arguments)
    if options.command == "mcp":
        from gsoc_trackr.mcp.server import serve

        return serve(options.home)
    if options.command in ("install", "uninstall"):
        return _install(options)
    command = next(c for c in COMMANDS if c.name == options.command)
    try:
        return _run(command, options)
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        # The reader closed early, as `head` does.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
