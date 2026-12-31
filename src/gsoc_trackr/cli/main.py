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
    _display_flags(parser)
    commands = parser.add_subparsers(dest="command", metavar="command", required=True)
    for command in COMMANDS:
        sub = commands.add_parser(command.name, help=command.help, description=command.help)
        for argument in command.arguments:
            _add(sub, argument, command.name)
        _display_flags(sub, default=argparse.SUPPRESS)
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
        _display_flags(sub, default=argparse.SUPPRESS)
    return parser


def _display_flags(parser: argparse.ArgumentParser, *, default: bool | str = False) -> None:
    parser.add_argument("-v", "--verbose", action="store_true", default=default, help="show the full report")
    parser.add_argument("--no-color", action="store_true", default=default, help="disable colors and terminal links")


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
    from gsoc_trackr.render import render_result
    from gsoc_trackr.services.context import NeedsTokenError, Trackr, TrackrError
    from gsoc_trackr.ui import Terminal

    values = {k: tuple(v) if isinstance(v, list) else v for k, v in vars(options).items()}
    trackr = Trackr(options.home)
    errors = Terminal.detect(sys.stderr, no_color=options.no_color or options.json)
    if not options.json:  # agents often read both streams as one, and JSON must stay readable
        trackr.say = lambda text: errors.progress(text, sys.stderr)
    try:
        data = command.run(trackr, values)
    except (TrackrError, ValueError, FetchError) as error:
        message = str(error)
        next_step = f"Run `gsoc-trackr {command.name} --help` to check the command arguments."
        if isinstance(error, NeedsTokenError):
            next_step = 'Run `gsoc-trackr recommend --interests "..." --fast` without a token, or set a read-only GSOC_TRACKR_GITHUB_TOKEN.'
        elif "gsoc-trackr update" in message or command.name == "update":
            next_step = "Run `gsoc-trackr update` to load the programme archive."
        elif "organisation called" in message or "organisations:" in message:
            next_step = "Run `gsoc-trackr orgs SEARCH`, then use the organisation id."
        elif isinstance(error, FetchError):
            next_step = f"Check your connection and retry `gsoc-trackr {command.name}` with the same arguments."
        print(errors.error(message, next_step), file=sys.stderr)
        return 1
    finally:
        trackr.close()
    if options.json:
        print(json.dumps(data, indent=2))
    else:
        terminal = Terminal.detect(no_color=options.no_color)
        print(render_result(command, data, detail="full" if options.verbose else "summary", terminal=terminal))
    return 0


def _install(options: argparse.Namespace) -> int:
    from gsoc_trackr import installer
    from gsoc_trackr.ui import Terminal, strip_controls

    try:
        action = getattr(installer, options.command)
        report = action(options.agents, mcp=options.mcp, dry_run=options.dry_run)
    except installer.InstallError as error:
        terminal = Terminal.detect(sys.stderr, no_color=options.no_color)
        print(terminal.error(str(error), f"Run `gsoc-trackr {options.command} --help`."), file=sys.stderr)
        return 1
    print(strip_controls("\n".join(report)))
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
