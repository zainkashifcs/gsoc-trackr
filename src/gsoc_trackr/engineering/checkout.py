"""Fetch a repository to read it. Nothing from it is ever executed on the host."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from gsoc_trackr.repo.names import repo_key, repo_url

# Each line removes one way for a repository to run code or reach a credential during a clone.
_SAFE = (
    "-c", "core.hooksPath=" + os.devnull,
    "-c", "core.fsmonitor=false",
    "-c", "core.symlinks=false",
    "-c", "protocol.allow=never",
    "-c", "protocol.https.allow=always",
    "-c", "credential.helper=",
    "-c", "submodule.recurse=false",
    "-c", "filter.lfs.smudge=",
    "-c", "filter.lfs.process=",
    "-c", "filter.lfs.required=false",
    "-c", "core.longpaths=true",  # not about safety: Windows stops at 260 characters without it
)  # fmt: skip


DEFAULT_TIMEOUT = 120.0


class CheckoutError(RuntimeError):
    pass


def _environment() -> dict[str, str]:
    kept = {
        k: v for k, v in os.environ.items() if k.upper() in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR"}
    }
    return {
        **kept,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ASKPASS": "echo",
        "GCM_INTERACTIVE": "never",
        "GIT_LFS_SKIP_SMUDGE": "1",
    }


def _git(*arguments: str, cwd: Path | None = None, timeout: float = DEFAULT_TIMEOUT) -> str:
    try:
        done = subprocess.run(  # noqa: S603
            ["git", *_SAFE, *arguments],  # noqa: S607
            cwd=cwd, env=_environment(), capture_output=True, timeout=timeout, check=False,
        )  # fmt: skip
    except FileNotFoundError:
        raise CheckoutError("git is not installed, or not on the PATH.") from None
    except subprocess.TimeoutExpired:
        raise CheckoutError(
            f"git timed out after {int(timeout)}s. Pass --timeout SECONDS to raise the limit."
        ) from None
    if done.returncode != 0:
        raise CheckoutError(done.stderr.decode("utf-8", "replace").strip()[-600:])
    return done.stdout.decode("utf-8", "replace")


def checkout(repo: str, folder: Path, *, months: int = 12, timeout: float = DEFAULT_TIMEOUT) -> Path:
    """Clone the default branch with a year of history. File contents come only for the newest commit."""
    url = f"{repo_url(repo)}.git"
    target = folder / repo_key(repo).replace("/", "__")
    if (target / ".git").is_dir():
        return target
    if shutil.disk_usage(_existing(folder)).free < 4 * 1024**3:
        raise CheckoutError("Less than 4 GB free, so nothing was cloned.")
    folder.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".partial")
    remove(partial)
    options = ["--filter=blob:none", "--single-branch", "--no-tags", "--quiet"]
    try:
        _git("clone", *options, f"--shallow-since={months} months ago", url, str(partial), timeout=timeout)
    except CheckoutError:
        # A repository without a commit in that time refuses the shallow date.
        remove(partial)
        try:
            _git("clone", *options, "--depth=1", url, str(partial), timeout=timeout)
        except CheckoutError:
            remove(partial)
            raise
    partial.rename(target)
    return target


def head(folder: Path) -> tuple[str, str]:
    """Commit id and date of the checkout."""
    commit, _, when = _git("log", "-1", "--format=%H %cI", cwd=folder).strip().partition(" ")
    return commit, when


def branch(folder: Path) -> str:
    """The branch that was cloned, which is the default one of the repository."""
    return _git("rev-parse", "--abbrev-ref", "HEAD", cwd=folder).strip()


def changes(folder: Path) -> list[tuple[str, str, list[str]]]:
    """``(author key, date, files)`` for each commit in the clone, newest first."""
    log = _git("log", "--no-merges", "--format=%x00%ae%x09%cI", "--name-only", cwd=folder)
    commits = []
    for block in log.split("\0")[1:]:
        first, *files = [line for line in block.splitlines() if line.strip()]
        author, _, when = first.partition("\t")
        commits.append((author.lower(), when, files))
    return commits


def readable(folder: Path) -> Path:
    """The same folder in the form that lets Windows open paths of more than 260 characters."""
    return Path(f"\\\\?\\{folder.resolve()}") if sys.platform == "win32" else folder


def _existing(folder: Path) -> Path:
    while not folder.exists():
        folder = folder.parent
    return folder


def remove(folder: Path) -> None:
    def unlock(function, path, _):
        # Git marks its object files read-only, and Windows will not delete those.
        os.chmod(path, 0o700)  # noqa: PTH101
        function(path)

    folder = readable(folder)
    if folder.exists():
        if sys.version_info >= (3, 12):
            shutil.rmtree(folder, onexc=unlock)
        else:
            shutil.rmtree(folder, onerror=unlock)
