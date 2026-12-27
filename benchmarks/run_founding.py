"""First pull requests in the repositories of the founding shortlist, as `gsoc-trackr repo` measures them.

    uv run python benchmarks/run_founding.py --home TRACKR_HOME

Not a comparison with another tool. The founding research labelled newcomers by GitHub's
``author_association``, which is worked out when it is read, so people whose first pull request was merged
were missing from its groups. This run counts them again with the window and the definitions of PROTOCOL.md
section 6. The second group holds the later pull requests of people without write access.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

import ledger  # noqa: E402
from run_repositories import READ_FROM, WINDOW  # noqa: E402

from gsoc_trackr.repo.github import load_pulls, pulls_coverage  # noqa: E402
from gsoc_trackr.repo.model import MAINTAINER_ASSOCIATIONS, PullRequest  # noqa: E402
from gsoc_trackr.repo.newcomers import NewcomerReport, newcomer_report  # noqa: E402
from gsoc_trackr.repo.signals import compare  # noqa: E402
from gsoc_trackr.services.context import Trackr  # noqa: E402
from gsoc_trackr.services.repositories import changes, refresh_pulls  # noqa: E402

# Founding rank, repository, label. A label stands for the part of a large repository that was meant.
SHORTLIST = (
    (1, "TheHPXProject/hpx", None),
    (2, "llvm/llvm-project", "libc"),
    (3, "MariaDB/server", None),
    (4, "root-project/root", "in:RNTuple"),
    (5, "gitlab.com/nsnam/ns-3-dev", None),
    (6, "vgvassilev/clad", None),
    (7, "code.videolan.org/videolan/vlc", None),
    (8, "openvinotoolkit/openvino", "category: CPU"),
    (9, "AIDASoft/podio", None),
    (10, "p4lang/behavioral-model", None),
    (11, "CGAL/cgal", None),
    (12, "opencv/opencv", None),
    (14, "checkpoint-restore/criu", None),
    (15, "lfortran/lfortran", None),
)
LEFT_OUT = {"postgres/postgres": "rank 13, takes patches on a mailing list and not as pull requests"}


def _chance(curve: Any, hours: float) -> list[float] | None:
    found = curve.by(hours)
    return None if found is None else [round(x, 3) for x in found]


def describe(report: NewcomerReport) -> dict[str, Any]:
    answered, merged = report.answer_curve.median(), report.merge_curve.median()
    return {
        "opened": report.opened,
        "merged": report.merged,
        "closed_unmerged": report.closed_unmerged,
        "still_open": report.still_open,
        "answered_by_maintainer": report.answered_by_maintainer,
        "now_staff": report.now_staff,
        "not_checked": report.unchecked,
        "median_hours_to_answer": None if answered is None else round(answered, 1),
        "median_hours_to_merge": None if merged is None else round(merged, 1),
        # Estimate with a 95% range. Open pull requests count as waiting, not as refused.
        "answered_within_7_days": _chance(report.answer_curve, 7 * 24),
        "merged_within_30_days": _chance(report.merge_curve, 30 * 24),
        "numbers": list(report.numbers),
    }


def later_ones(pulls: Sequence[PullRequest]) -> list[PullRequest]:
    """Everything that is not a first pull request and not by staff, marked so that the report takes it."""
    return [
        replace(p, first_by_author=p.first_by_author is False)
        for p in pulls
        if p.association_when_read not in MAINTAINER_ASSOCIATIONS
    ]


def measure(trackr: Trackr, repo: str, label: str | None) -> dict[str, Any]:
    refresh_pulls(trackr, repo, since=READ_FROM, label=label)
    pulls, _ = load_pulls(trackr.view, repo, label=label)
    read_at = pulls_coverage(trackr.view, repo, label)[1]
    window = {"since": WINDOW[0], "until": WINDOW[1], "seen_at": read_at}
    return {
        "read_at": read_at,
        "first": describe(newcomer_report(pulls, **window)),
        "later": describe(newcomer_report(later_ones(pulls), **window)),
        "changes": changes(compare(pulls, read_at)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--note", default="")
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    started = time.monotonic()
    trackr = Trackr(options.home)
    rows = []
    for rank, repo, label in SHORTLIST:
        rows.append(
            {"founding_rank": rank, "repository": repo, "label": label, **measure(trackr, repo, label)}
        )
        sys.stderr.write(f"{repo} {label or ''} read after {time.monotonic() - started:.0f} s\n")
    result = {"window": list(WINDOW), "repositories": rows, "left_out": LEFT_OUT}
    path = ledger.record("founding", result, note=options.note, seconds=time.monotonic() - started)
    sys.stdout.write(f"{path}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
