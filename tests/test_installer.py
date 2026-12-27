"""The installer, always in a throwaway home."""

from __future__ import annotations

import pytest

from gsoc_trackr import installer
from gsoc_trackr.installer import InstallError, install, uninstall
from gsoc_trackr.services.catalogue import COMMANDS


def files(home):
    return sorted(p.relative_to(home).as_posix() for p in home.rglob("*") if p.is_file())


def test_install_is_repeatable_and_uninstall_leaves_nothing(tmp_path):
    names = ["claude", "codex", "antigravity"]
    assert all("would write" in line for line in install(names, dry_run=True, home=tmp_path, environ={}))
    assert files(tmp_path) == []
    report = install(names, home=tmp_path, environ={})
    assert len(report) == 2  # Codex and Antigravity share one folder
    assert [f for f in files(tmp_path) if f.endswith("SKILL.md")] == [
        ".agents/skills/gsoc-trackr/SKILL.md", ".claude/skills/gsoc-trackr/SKILL.md"
    ]  # fmt: skip
    assert all("up to date" in line for line in install(names, home=tmp_path, environ={}))
    uninstall(names, home=tmp_path, environ={})
    assert files(tmp_path) == []


def test_it_never_touches_what_it_did_not_write(tmp_path):
    folder = tmp_path / ".claude/skills/gsoc-trackr"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("mine")
    with pytest.raises(InstallError, match="not made by this installer"):
        install(["claude"], home=tmp_path, environ={})
    assert "not ours" in uninstall(["claude"], home=tmp_path, environ={})[0]
    assert (folder / "SKILL.md").read_text() == "mine"


def test_own_changes_are_kept(tmp_path):
    install(["claude"], home=tmp_path, environ={})
    file = tmp_path / ".claude/skills/gsoc-trackr/SKILL.md"
    file.write_text(file.read_text(encoding="utf-8") + "my note", encoding="utf-8")
    with pytest.raises(InstallError, match="your own changes"):
        install(["claude"], home=tmp_path, environ={})


def test_agents_are_found_and_settings_folders_respected(tmp_path, monkeypatch):
    monkeypatch.setattr(installer.shutil, "which", lambda name: None)
    with pytest.raises(InstallError, match="No agent found"):
        install(home=tmp_path, environ={})
    moved = tmp_path / "elsewhere"
    moved.mkdir()
    install(home=tmp_path, environ={"CLAUDE_CONFIG_DIR": str(moved)})
    assert files(tmp_path)[-1] == "elsewhere/skills/gsoc-trackr/SKILL.md"
    with pytest.raises(InstallError, match="Unknown agent: emacs"):
        install(["emacs"], home=tmp_path, environ={})


def test_mcp_goes_through_the_agents_own_command(tmp_path, monkeypatch):
    monkeypatch.setattr(installer.shutil, "which", lambda name: None if name == "gemini" else f"/bin/{name}")
    report = install(["claude", "codex", "gemini"], mcp=True, dry_run=True, home=tmp_path, environ={})
    assert "would run    claude mcp add --scope user gsoc-trackr -- /bin/gsoc-trackr mcp" in report
    assert "would run    codex mcp add gsoc-trackr -- /bin/gsoc-trackr mcp" in report
    assert any("Gemini CLI has no `gemini` command" in line for line in report)


def test_an_existing_server_is_left_alone(tmp_path, monkeypatch):
    import subprocess

    monkeypatch.setattr(installer.shutil, "which", lambda name: f"/bin/{name}")
    said = "MCP server gsoc-trackr already exists in user config"
    monkeypatch.setattr(
        installer.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, stdout="", stderr=said)
    )
    report = install(["claude"], mcp=True, home=tmp_path, environ={})
    assert report[-1].startswith("already set")


def test_the_skill_names_only_real_commands():
    import re

    text = installer.skill_text()
    front = text.split("---")[1]
    description = re.search(r"description: (.+)", front)[1]
    assert len(description) <= 1024
    known = {c.name for c in COMMANDS} | {"mcp", "install"}
    used = set(re.findall(r"`(?:gsoc-trackr )?([a-z]+) (?:--|owner|\"X|URL|X |dates|org|issues|FILE)", text))
    used |= set(re.findall(r"gsoc-trackr ([a-z]+)", text))
    assert used - {"command"} <= known, used - known
