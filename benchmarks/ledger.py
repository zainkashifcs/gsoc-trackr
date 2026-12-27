"""One place that decides whether a benchmark may run, and that keeps every result."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import freeze  # noqa: E402

from gsoc_trackr.timeutil import utc_now  # noqa: E402

RESULTS = ROOT / "benchmarks" / "results"
CODE = ("src", "tools", "benchmarks", ":(exclude)benchmarks/results")


def _git(*arguments: str) -> str:
    done = subprocess.run(  # noqa: S603
        ["git", *arguments], cwd=ROOT, capture_output=True, text=True, check=True  # noqa: S607
    )  # fmt: skip
    return done.stdout.strip()


def refuse_unless_frozen() -> None:
    if not freeze.FREEZE.exists():
        raise SystemExit("The protocol is not frozen yet, so nothing is run.")
    if moved := freeze.unexplained():
        raise SystemExit(f"Frozen files changed without an amendment: {', '.join(moved)}")


def past_runs() -> list[dict[str, Any]]:
    path = RESULTS / "ledger.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _head(kind: str, extra: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": kind,
        "at": utc_now(),
        "commit": _git("rev-parse", "HEAD"),
        "uncommitted": _git("status", "--porcelain", "--", *CODE).splitlines(),
        "protocol_sha256": freeze.digest(ROOT / "benchmarks" / "PROTOCOL.md"),
        **extra,
    }


def _append(row: dict[str, Any]) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    with (RESULTS / "ledger.jsonl").open("a", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(row, ensure_ascii=False) + "\n")


def note(kind: str, **extra: Any) -> None:
    """One ledger line for a step whose output lies elsewhere, such as an agent run or a batch of labels."""
    _append(_head(kind, extra))


def manifest(files: Iterable[Path]) -> dict[str, str]:
    return {f"{file.parent.name}/{file.name}": freeze.digest(file) for file in sorted(files)}


def runs_as_logged(folder: Path) -> list[Path]:
    """The ``run.json`` files of a batch, if they are exactly the ones the ledger knows.

    A run that was edited, removed or slipped in stops the evaluation.
    """
    logged = {
        r["run"]: r["sha256"] for r in past_runs() if r["kind"] == "agent-run" and r["batch"] == folder.name
    }
    files = {
        f.parent.name: f for f in sorted(folder.glob("*/run.json")) if ".set-aside-" not in f.parent.name
    }
    wrong = sorted(
        name for name in logged.keys() | files.keys()
        if name not in files or freeze.digest(files[name]) != logged.get(name)
    )  # fmt: skip
    if wrong:
        raise SystemExit(f"These runs differ from the ledger: {', '.join(wrong)}")
    return list(files.values())


def record(kind: str, result: Any, *, note: str = "", seconds: float = 0.0, **extra: Any) -> Path:
    """Write a new dated result file and one ledger line. Nothing is ever overwritten."""
    RESULTS.mkdir(parents=True, exist_ok=True)
    head = _head(kind, {"seconds": round(seconds, 1), "note": note, **extra})
    at = head["at"]
    path = RESULTS / f"{kind}-{at.replace(':', '')}.json"
    with path.open("x", encoding="utf-8", newline="\n") as file:
        json.dump({**head, "result": result}, file, indent=1, ensure_ascii=False)
        file.write("\n")
    _append({**head, "file": path.name})
    return path
