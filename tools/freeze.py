"""Record or check the SHA-256 of every file the benchmark depends on.

    uv run python tools/freeze.py write     refuses to replace an existing freeze
    uv run python tools/freeze.py check     exits 1 if a file changed without an amendment
    uv run python tools/freeze.py amend --seen "which results were known" --reason "why"

Everything that can change a result is covered: the package, the benchmark code, tasks and texts, the
tools and the locked dependencies. ``amend`` adds one line per changed, new or deleted file to
benchmarks/AMENDMENTS.md:

    AMEND 2026-12-27 path/to/file OLD_SHA -> NEW_SHA | seen: ... | reason: ...

A change counts as explained only if its latest line leads to the hash the file has now.
Line endings are normalised to LF first, so a checkout on another system gives the same hashes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from gsoc_trackr.timeutil import utc_now

ROOT = Path(__file__).parents[1]
FREEZE = ROOT / "benchmarks" / "FREEZE.json"
AMENDMENTS = ROOT / "benchmarks" / "AMENDMENTS.md"
COVERED = ("src/gsoc_trackr", "benchmarks", "tools", "pyproject.toml", "uv.lock")
OUTPUT = (
    "benchmarks/results/",
    "benchmarks/competitors/",
    "benchmarks/FREEZE.json",
    "benchmarks/AMENDMENTS.md",
)
ABSENT = "none"
_LINE = re.compile(
    r"^AMEND (\d{4}-\d\d-\d\d) (\S+) ([0-9a-f]{64}|none) -> ([0-9a-f]{64}|none) \| seen: (.*\S.*) \| reason: (.*\S.*)$",
    re.M,
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def covered() -> dict[str, str]:
    """Every file in version control, or about to be, that can change a result."""
    listing = subprocess.run(  # noqa: S603
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *COVERED],  # noqa: S607
        cwd=ROOT, capture_output=True, check=True,
    )  # fmt: skip
    names = {n for n in listing.stdout.decode("utf-8").split("\0") if n and not n.startswith(OUTPUT)}
    return {name: digest(ROOT / name) for name in sorted(names) if (ROOT / name).is_file()}


def _expected() -> dict[str, str]:
    """The hash each file must have: the frozen one, moved along by the amendments that connect to it."""
    hashes = dict(json.loads(FREEZE.read_text(encoding="utf-8"))["files"])
    text = AMENDMENTS.read_text(encoding="utf-8") if AMENDMENTS.exists() else ""
    for _, name, old, new, *_ in _LINE.findall(text):
        if hashes.get(name, ABSENT) == old:
            hashes[name] = new
    return hashes


def unexplained() -> dict[str, tuple[str, str]]:
    """Files that differ from the freeze and its amendments, with the hash expected and the hash found."""
    wanted, found = _expected(), covered()
    pairs = {n: (wanted.get(n, ABSENT), found.get(n, ABSENT)) for n in sorted(wanted.keys() | found.keys())}
    return {name: pair for name, pair in pairs.items() if pair[0] != pair[1]}


def amended() -> list[str]:
    frozen = json.loads(FREEZE.read_text(encoding="utf-8"))["files"]
    return sorted(name for name, now in _expected().items() if frozen.get(name, ABSENT) != now)


def write() -> int:
    if FREEZE.exists():
        sys.stderr.write("There is a freeze already. Explain changes with: freeze.py amend\n")
        return 2
    record = {"frozen_at": utc_now(), "files": covered()}
    FREEZE.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


def check() -> int:
    silent = unexplained()
    lines = [f"amended: {name}" for name in amended() if name not in silent]
    lines += [f"changed WITHOUT AN AMENDMENT: {name} {old} -> {new}" for name, (old, new) in silent.items()]
    sys.stdout.write("\n".join(lines or ["all match"]) + "\n")
    return int(bool(silent))


def amend(seen: str, reason: str) -> int:
    seen, reason = (" ".join(text.replace("|", "/").split()) for text in (seen, reason))
    if not seen or not reason:
        sys.stderr.write("Say which results had been seen, and why the change is made.\n")
        return 2
    lines = [
        f"AMEND {utc_now()[:10]} {name} {old} -> {new} | seen: {seen} | reason: {reason}\n"
        for name, (old, new) in unexplained().items()
    ]
    if not AMENDMENTS.exists():
        AMENDMENTS.write_text("# Amendments to the frozen benchmark\n\n", encoding="utf-8", newline="\n")
    with AMENDMENTS.open("a", encoding="utf-8", newline="\n") as file:
        file.writelines(lines)
    sys.stdout.write(f"{len(lines)} files\n")
    return 0


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("write")
    actions.add_parser("check")
    entry = actions.add_parser("amend")
    entry.add_argument("--seen", required=True)
    entry.add_argument("--reason", required=True)
    options = parser.parse_args(arguments)
    if options.action == "amend":
        return amend(options.seen, options.reason)
    return write() if options.action == "write" else check()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
