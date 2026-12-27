"""Put the skill where agents look for it, and register the MCP server if asked.

It writes one folder per place, shows what it will do first with ``--dry-run``, never replaces a file it did
not write, and removes exactly what it added. MCP settings are changed only through each agent's own command.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

NAME = "gsoc-trackr"
MARKER = ".installed-by-gsoc-trackr"


class InstallError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Agent:
    key: str
    title: str
    folder: str  # of its own settings, relative to the home folder
    folder_variable: str | None  # environment variable that moves that folder
    skills: str  # where skills go, relative to the home folder
    program: str
    add: tuple[str, ...]
    remove: tuple[str, ...]


# Codex, Gemini CLI and Antigravity all read the shared Agent Skills folder. Claude Code has its own.
AGENTS = (
    Agent("claude", "Claude Code", ".claude", "CLAUDE_CONFIG_DIR", ".claude/skills", "claude",
          ("mcp", "add", "--scope", "user", NAME, "--"), ("mcp", "remove", "--scope", "user", NAME)),
    Agent("codex", "Codex", ".codex", "CODEX_HOME", ".agents/skills", "codex",
          ("mcp", "add", NAME, "--"), ("mcp", "remove", NAME)),
    Agent("gemini", "Gemini CLI", ".gemini", None, ".agents/skills", "gemini",
          ("mcp", "add", "--scope", "user", NAME), ("mcp", "remove", "--scope", "user", NAME)),
    Agent("antigravity", "Antigravity", ".gemini", None, ".agents/skills", "agy",
          ("mcp", "add", NAME), ("mcp", "remove", NAME)),
)  # fmt: skip


def skill_text() -> str:
    return (resources.files("gsoc_trackr.data") / "skill" / "SKILL.md").read_text(encoding="utf-8")


def _digest(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").encode()).hexdigest()


def skills_folder(agent: Agent, home: Path, environ: Mapping[str, str]) -> Path:
    # Claude Code moves its skills together with its settings. The shared folder never moves.
    moved = environ.get(agent.folder_variable) if agent.key == "claude" and agent.folder_variable else None
    return Path(moved) / "skills" if moved else home / agent.skills


def present(agent: Agent, home: Path, environ: Mapping[str, str]) -> bool:
    moved = environ.get(agent.folder_variable) if agent.folder_variable else None
    return Path(moved or home / agent.folder).is_dir() or shutil.which(agent.program) is not None


def chosen(names: Sequence[str], home: Path, environ: Mapping[str, str]) -> list[Agent]:
    if not names:
        found = [a for a in AGENTS if present(a, home, environ)]
        if not found:
            raise InstallError(f"No agent found. Name one of: {', '.join(a.key for a in AGENTS)}.")
        return found
    if unknown := set(names) - {a.key for a in AGENTS}:
        raise InstallError(
            f"Unknown agent: {', '.join(sorted(unknown))}. Known: {', '.join(a.key for a in AGENTS)}."
        )
    return [a for a in AGENTS if a.key in names]


def _write_skill(target: Path, dry_run: bool) -> str:
    text, file, marker = skill_text(), target / "SKILL.md", target / MARKER
    if target.exists():
        if not marker.exists():
            raise InstallError(f"{target} exists and was not made by this installer. Nothing was changed.")
        if file.exists():
            current = _digest(file.read_text(encoding="utf-8"))
            if current == _digest(text):
                return f"up to date   {file}"
            if current != marker.read_text(encoding="utf-8").strip():
                raise InstallError(f"{file} has your own changes. Move them away first. Nothing was changed.")
    if dry_run:
        return f"would write  {file}"
    target.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8", newline="\n")
    marker.write_text(_digest(text) + "\n", encoding="utf-8")
    return f"wrote        {file}"


def _server_command() -> list[str]:
    program = shutil.which(NAME)
    if not program:
        raise InstallError(
            f"{NAME} is not on the PATH, so agents could not start it. Use `uv tool install` first."
        )
    return [program, "mcp"]


def _call(agent: Agent, arguments: Sequence[str], dry_run: bool) -> str:
    program = shutil.which(agent.program)
    shown = " ".join([agent.program, *arguments])
    if program is None:
        return f"skipped      {agent.title} has no `{agent.program}` command here, so its MCP settings were left alone"
    if dry_run:
        return f"would run    {shown}"
    done = subprocess.run(  # noqa: S603
        [program, *arguments], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        stdin=subprocess.DEVNULL, check=False,
    )  # fmt: skip
    if done.returncode != 0 and "already exists" in done.stderr + done.stdout:
        # It may hold a token or other settings of the user's, so it is not replaced.
        return (
            f"already set  {agent.title} has a server called {NAME}. To renew it, run uninstall --mcp first"
        )
    if done.returncode != 0:
        return f"FAILED       {shown}: {(done.stderr or done.stdout).strip()[-300:]}"
    return f"ran          {shown}"


def install(
    names: Sequence[str] = (), *, mcp: bool = False, dry_run: bool = False, home: Path | None = None,
    environ: Mapping[str, str] = os.environ,
) -> list[str]:  # fmt: skip
    home = home or Path.home()
    agents = chosen(names, home, environ)
    folders = dict.fromkeys(skills_folder(a, home, environ) / NAME for a in agents)
    report = [_write_skill(folder, dry_run) for folder in folders]
    if mcp:
        command = _server_command()
        report += [_call(a, [*a.add, *command], dry_run) for a in agents]
    return report


def uninstall(
    names: Sequence[str] = (), *, mcp: bool = False, dry_run: bool = False, home: Path | None = None,
    environ: Mapping[str, str] = os.environ,
) -> list[str]:  # fmt: skip
    home = home or Path.home()
    agents = chosen(names, home, environ)
    report = []
    for folder in dict.fromkeys(skills_folder(a, home, environ) / NAME for a in agents):
        if not (folder / MARKER).exists():
            report.append(f"not ours     {folder}")
            continue
        others = [p for p in folder.iterdir() if p.name not in ("SKILL.md", MARKER)]
        if not dry_run:
            for name in ("SKILL.md", MARKER):
                (folder / name).unlink(missing_ok=True)
            if not others:
                folder.rmdir()
        report.append(f"{'would remove' if dry_run else 'removed     '} {folder}")
    if mcp:
        report += [_call(a, a.remove, dry_run) for a in agents]
    return report
