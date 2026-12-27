"""The newcomer merge rate that rabbive/contrib-scout reports, PROTOCOL.md section 6.

    uv run python benchmarks/run_rival_rates.py --reference FILE [--note TEXT]

It is the only audited tool that rebuilds a newcomer group and states its merge rate. Its own script runs
over the same days with its option for the exact group. It counts pull requests closed in the window, so its
rate has two natural counterparts in the reference, and both errors are given. Its samples of waiting times
and of patch sizes are switched off, because nothing here uses them and they cost quota.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE / "agents")]

import ledger  # noqa: E402
from box_shell import in_box  # noqa: E402
from run_repositories import REPOSITORIES, WINDOW  # noqa: E402

WORKSPACE = "arm-a2"
SECONDS = 4 * 3600
COMMAND = (
    "python3 tool/scripts/pr_census.py {repo} --start {start} --end {end} --verify-firsttimers --no-resume"
    " --latency-sample 0 --substance-sample 0 --out /work/tmp/census.json >&2 && cat /work/tmp/census.json"
)


def errors(told: Mapping[str, Any] | None, reference: Mapping[str, Any]) -> dict[str, Any]:
    closed = reference["merged"] + reference["closed_unmerged"]
    true = {
        "of_all_opened": reference["merged"] / reference["size"] if reference["size"] else None,
        "of_all_closed": reference["merged"] / closed if closed else None,
    }
    rate = told["their_merge_rate"] / 100 if told and told.get("their_merge_rate") is not None else None
    return {
        "rate": rate,
        "newcomers": told and told.get("true_first_timers"),
        "reference": {**true, "newcomers": reference["size"]},
        "absolute_error": {
            name: abs(rate - value) if rate is not None and value is not None else None
            for name, value in true.items()
        },
    }


def census(repo: str) -> dict[str, Any]:
    command = COMMAND.format(repo=repo, start=WINDOW[0][:10], end=WINDOW[1][:10])
    code, output = in_box(WORKSPACE, command, SECONDS)
    start = output.find('{\n  "repo"') if '{\n  "repo"' in output else output.find('{"repo"')
    if code or start < 0:
        return {"error": f"exit {code}", "output": output[-600:]}
    told = json.JSONDecoder().raw_decode(output[start:])[0]
    return {k: told.get(k) for k in ("window", "invariant", "truncated", "bots_excluded", "first_timers")}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--note", default="")
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    started = time.monotonic()
    reference = json.loads(options.reference.read_text(encoding="utf-8"))
    told = {repo: census(repo) for repo in REPOSITORIES}
    result = {
        "tool": "rabbive/contrib-scout",
        "reference_sha256": ledger.freeze.digest(options.reference),
        "census": told,
        "against_reference": {
            r: errors(told[r].get("first_timers"), reference[r]) for r in REPOSITORIES
        },
    }  # fmt: skip
    path = ledger.record("rival-rates", result, note=options.note, seconds=time.monotonic() - started)
    sys.stdout.write(f"{path}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
