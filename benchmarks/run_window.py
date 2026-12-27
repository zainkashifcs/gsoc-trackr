"""The quick reading of a repository against a stored reading of every pull request.

    uv run python benchmarks/run_window.py --home NEW_FOLDER --against benchmarks/results/founding-DATE.json

``gsoc-trackr repo`` lists the older pull requests of the half-year and reads only newcomers' first ones among
them in full (``repo/window.py``). ``run_founding.py`` read all of them in full. Both are described as they
stood when the stored reading was made, so every number must agree. GitLab is always read in full and is
left out.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

import ledger  # noqa: E402
from run_founding import describe  # noqa: E402
from run_repositories import READ_FROM  # noqa: E402

from gsoc_trackr.repo.github import load_pulls  # noqa: E402
from gsoc_trackr.repo.names import elsewhere, repo_subject  # noqa: E402
from gsoc_trackr.repo.newcomers import newcomer_report  # noqa: E402
from gsoc_trackr.services.context import Trackr  # noqa: E402
from gsoc_trackr.services.repositories import refresh_pulls  # noqa: E402

# More than any of the repositories has, so that the whole window is read.
AT_MOST = 20_000


def compare(trackr: Trackr, stored: dict[str, Any], window: list[str]) -> dict[str, Any]:
    repo, label = stored["repository"], stored["label"]
    sent, started = trackr.client.requests_sent, time.monotonic()
    refresh_pulls(trackr, repo, since=READ_FROM, label=label, at_most=AT_MOST)
    seconds = time.monotonic() - started
    pulls, _ = load_pulls(trackr.view, repo, label=label)
    quick = describe(newcomer_report(pulls, since=window[0], until=window[1], seen_at=stored["read_at"]))
    reading = trackr.view.select("pulls_read", repo_subject(repo))[-1].value
    return {
        "repository": repo,
        "label": label,
        "first_pull_requests": quick["opened"],
        "differences": {k: [stored["first"][k], quick[k]] for k in quick if quick[k] != stored["first"][k]},
        "looked_through": reading["looked_through"],
        "read_in_full": reading["count"],
        "requests": trackr.client.requests_sent - sent,
        "seconds": round(seconds, 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--against", type=Path, required=True)
    parser.add_argument("--note", default="")
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    if (options.home / "radar.sqlite").exists():
        parser.error(
            "--home must be a new folder, or the pull requests of an earlier reading would be reused"
        )
    started = time.monotonic()
    trackr = Trackr(options.home)
    stored = json.loads(options.against.read_text(encoding="utf-8"))["result"]
    rows = []
    for row in stored["repositories"]:
        if not elsewhere(row["repository"]):
            rows.append(compare(trackr, row, stored["window"]))
            sys.stderr.write(f"{rows[-1]['repository']} {rows[-1]['differences'] or 'identical'}\n")
    result = {
        "against": options.against.name,
        "identical": sum(not r["differences"] for r in rows),
        "of": len(rows),
        "repositories": rows,
    }
    path = ledger.record("window", result, note=options.note, seconds=time.monotonic() - started)
    sys.stdout.write(f"{path}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
