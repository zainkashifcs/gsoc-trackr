"""Time the same operations in every tool that offers them, PROTOCOL.md section 9.

    uv run python benchmarks/run_speed.py [--runs 7] [--skip OPERATION] [--note TEXT]

The clock runs inside the sandbox, so the cost of opening it is not counted. Operations are interleaved
between tools, so a slow minute on the network does not hit one of them only. Every cold run works on a new
copy of the workspace as it was right after the documented setup, with the web cache emptied. The warm run
that follows uses what the cold one left.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from statistics import median
from typing import Any

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE / "agents")]

import ledger  # noqa: E402
from box_shell import in_box  # noqa: E402
from run_tasks import WORK, as_root, template, wait_for_quota  # noqa: E402

PLAN = json.loads((HERE / "speed.json").read_text(encoding="utf-8"))
TIMER = """python3 - <<'TIMER'
import json, subprocess, time
command = {command!r}
hello = [{{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {{"protocolVersion": "2025-06-18",
  "capabilities": {{}}, "clientInfo": {{"name": "timer", "version": "1"}}}}}},
  {{"jsonrpc": "2.0", "method": "notifications/initialized"}}, {{"jsonrpc": "2.0", "id": 2, "method": "tools/list"}}]
start = time.perf_counter()
if command.startswith("MCP "):
    child = subprocess.Popen(command[4:].split(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    size = 0
    for message in hello:
        child.stdin.write(json.dumps(message).encode() + b"\\n"); child.stdin.flush()
        if "id" in message:
            size += len(child.stdout.readline())
    took = time.perf_counter() - start
    child.kill(); code = 0 if size else 1
else:
    done = subprocess.run(["bash", "-c", command], capture_output=True)
    took, code, size = time.perf_counter() - start, done.returncode, len(done.stdout)
print("TIMED " + json.dumps({{"seconds": took, "exit": code, "bytes": size}}))
TIMER"""


def timed(workspace: str, command: str) -> dict[str, Any]:
    code, output = in_box(workspace, TIMER.format(command=command), 300)
    line = next((x for x in output.splitlines() if x.startswith("TIMED ")), None)
    if line is None:
        return {"seconds": None, "exit": code, "bytes": 0, "error": output[-300:]}
    return json.loads(line.removeprefix("TIMED "))


def fresh(arm: str) -> str:
    """A copy of the arm's workspace after setup. Nothing that an earlier run stored is in it."""
    workspace = f"speed-{arm.lower()}"
    as_root(f"rm -rf {WORK}/{workspace} && cp -a {WORK}/{template(arm)} {WORK}/{workspace}")
    in_box(workspace, PLAN["clear"][arm], 60)
    return workspace


def verdict(ours: Sequence[float], theirs: Sequence[float]) -> str:
    """The claim rule: the ranges must not overlap."""
    if max(ours) < min(theirs):
        return "Radar faster"
    if max(theirs) < min(ours):
        return "Radar slower"
    return "no clear difference"


def summarise(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    good: dict[tuple[str, str, str], list[float]] = {}
    failed: dict[tuple[str, str, str], int] = {}
    for row in rows:
        key = (row["operation"], row["cache"], row["arm"])
        if row["exit"] == 0:
            good.setdefault(key, []).append(row["seconds"])
        else:
            failed[key] = failed.get(key, 0) + 1
    result: dict[str, Any] = {}
    for (operation, cache, arm), times in good.items():
        about = {"median": median(times), "low": min(times), "high": max(times), "runs": len(times)}
        about["failed"] = failed.get((operation, cache, arm), 0)
        ours = good.get((operation, cache, "A3"))
        if arm != "A3" and ours:
            about["verdict"] = verdict(ours, times)
        result.setdefault(operation, {}).setdefault(cache, {})[arm] = about
    result["failures"] = [[*key, count] for key, count in failed.items()]
    return result


def without(skipped: Sequence[str]) -> dict[str, dict[str, str]]:
    """The operations to time. The two that read GitHub need a token, or an hour of waiting for every run."""
    if unknown := set(skipped) - set(PLAN["operations"]):
        raise SystemExit(f"There is no operation called {', '.join(sorted(unknown))}.")
    return {name: commands for name, commands in PLAN["operations"].items() if name not in skipped}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument("--skip", action="append", default=[], metavar="OPERATION", help="may be repeated")
    parser.add_argument("--note", default="")
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    started, rows = time.monotonic(), []
    for operation, commands in without(options.skip).items():
        for number in range(options.runs):
            for arm, command in commands.items():
                workspace = fresh(arm)
                wait_for_quota(workspace)
                for cache in ("cold", "warm"):
                    rows.append({"operation": operation, "arm": arm, "cache": cache, "run": number,
                                 **timed(workspace, command)})  # fmt: skip
    for arm in PLAN["clear"]:
        as_root(f"rm -rf {WORK}/speed-{arm.lower()}")
    result = {"summary": summarise(rows), "not_run": options.skip, "rows": rows}
    path = ledger.record("speed", result, note=options.note, seconds=time.monotonic() - started)
    sys.stdout.write(f"{path}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
