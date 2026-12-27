"""Newcomer groups and changed signals of PROTOCOL.md section 6, as Trackr measures them.

    uv run python benchmarks/run_repositories.py --home TRACKR_HOME [--reference FILE]

FILE is what the reference script wrote: ``{"owner/name": {"numbers": [...], "merged": 1, ...}}``. Run the
reference first and this right after it. Trackr then reports each group as it stood when the reference read
that repository, so what happened between the two runs does not count as a difference.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

import ledger  # noqa: E402

from gsoc_trackr.repo.github import load_pulls  # noqa: E402
from gsoc_trackr.repo.model import PullRequest  # noqa: E402
from gsoc_trackr.repo.newcomers import newcomer_report  # noqa: E402
from gsoc_trackr.repo.signals import replay  # noqa: E402
from gsoc_trackr.services.context import Trackr  # noqa: E402
from gsoc_trackr.services.repositories import refresh_pulls  # noqa: E402

REPOSITORIES = (
    "root-project/root",
    "lfortran/lfortran",
    "TheHPXProject/hpx",
    "vgvassilev/clad",
    "AIDASoft/podio",
    "p4lang/behavioral-model",
)
WINDOW = ("2026-06-01T00:00:00Z", "2026-12-20T00:00:00Z")  # the end is not included
REPLAY = ("2026-07-04T00:00:00Z", "2026-12-19T00:00:00Z")
READ_FROM = "2025-11-01T00:00:00Z"  # 208 days before the first replay day, and some to spare
POSITIVE = ("lfortran/lfortran", "2026-10-14T00:00:00Z", "2026-11-13T23:59:59Z")
COUNTS = {
    "size": "opened",
    "merged": "merged",
    "closed_unmerged": "closed_unmerged",
    "still_open": "still_open",
    "answered_by_maintainer": "answered_by_maintainer",
}


def measure(pulls: Sequence[PullRequest], seen_at: str) -> dict[str, Any]:
    report = newcomer_report(pulls, since=WINDOW[0], until=WINDOW[1], seen_at=seen_at)
    alerts = replay(pulls, *REPLAY)
    return {
        "group": {
            **{name: getattr(report, field) for name, field in COUNTS.items()},
            "now_staff": report.now_staff,
            "excluded_bots": report.excluded_bots,
            "unchecked": report.unchecked,
            "numbers": list(report.numbers),
        },
        "alerts": [asdict(a) for a in alerts],
    }


def against(ours: Mapping[str, Any], reference: Mapping[str, Any]) -> dict[str, Any]:
    mine, theirs = set(ours["numbers"]), set(reference["numbers"])
    return {
        "agree": {name: ours[name] == reference[name] for name in COUNTS},
        "only_radar": sorted(mine - theirs),
        "only_reference": sorted(theirs - mine),
    }


def positive_case(found: Mapping[str, Any]) -> dict[str, Any]:
    repo, start, end = POSITIVE
    # Fewer answers and merges are what is known to have happened. An alert in the other direction is a miss.
    hits = [a for a in found[repo]["alerts"] if start <= a["seen_at"] <= end and a["direction"] == "fell"]
    return {
        "repository": repo,
        "changed_on": start[:10],
        "first_alert": hits[0] if hits else None,
        "passed": bool(hits),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--note", default="")
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    started = time.monotonic()
    reference = json.loads(options.reference.read_text(encoding="utf-8")) if options.reference else {}
    trackr = Trackr(options.home)
    found = {}
    for repo in REPOSITORIES:
        refresh_pulls(trackr, repo, since=READ_FROM)
        seen_at = reference[repo]["read_at"] if reference else trackr.now
        found[repo] = measure(load_pulls(trackr.view, repo)[0], seen_at)
    result: dict[str, Any] = {
        "repositories": found,
        "positive_case": positive_case(found),
        "other_alerts": {r: len(f["alerts"]) for r, f in found.items() if r != POSITIVE[0]},
    }
    if reference:
        result["reference_sha256"] = ledger.freeze.digest(options.reference)
        result["against_reference"] = {r: against(found[r]["group"], reference[r]) for r in REPOSITORIES}
    path = ledger.record("repositories", result, note=options.note, seconds=time.monotonic() - started)
    sys.stdout.write(f"{path}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
