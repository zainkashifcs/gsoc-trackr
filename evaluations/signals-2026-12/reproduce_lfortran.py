"""Offline reproduction of the registered Saturday replay and window diagnostics."""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from gsoc_trackr.repo.model import PullRequest
from gsoc_trackr.repo.newcomers import newcomer_group
from gsoc_trackr.repo.signals import _hazard_at, _shift, _wait, chance_of, cumulative_hazard

START = "2026-07-04T00:00:00Z"
END = "2026-12-19T00:00:00Z"
CHANGE = "2026-10-14T00:00:00Z"
TARGET = "lfortran/lfortran"


def stored(home: Path) -> dict[str, list[PullRequest]]:
    uri = (home / "radar.sqlite").resolve().as_uri() + "?mode=ro&immutable=1"
    latest = defaultdict(dict)
    with closing(sqlite3.connect(uri, uri=True)) as db:
        for subject, value in db.execute(
            "SELECT subject,value FROM evidence WHERE predicate='pull_request' ORDER BY observed_at,id"
        ):
            name = subject.removeprefix("pr:").removeprefix("github.com/").split("#")[0]
            pull = PullRequest.from_value(json.loads(value))
            latest[name][pull.number] = pull
    return {name: list(group.values()) for name, group in sorted(latest.items())}


def diagnostics(pulls, moment, days):
    cut = _shift(moment, -days)
    past = [p.as_seen(cut) for p in newcomer_group(pulls, _shift(cut, -180), cut)]
    recent = [p.as_seen(moment) for p in newcomer_group(pulls, cut, moment)]
    row = dict(
        date=moment[:10],
        days=days,
        baseline=len(past),
        recent=len(recent),
        closed_unmerged=sum(p.outcome == "closed" for p in recent),
    )
    for measure in ("answered", "merged"):
        old = [_wait(p, measure, cut) for p in past]
        events = sum(event for hours, event in old if hours <= days * 24)
        steps = cumulative_hazard(old)
        waits = [_wait(p, measure, moment) for p in recent]
        observed = sum(event for _, event in waits)
        expected = sum(_hazard_at(steps, hours) for hours, _ in waits)
        row[measure] = dict(
            observed=observed,
            expected=expected,
            events=events,
            eligible=events >= 3 and expected >= 2,
            lower_tail=chance_of(observed, expected, events)[0] if expected else 1.0,
        )
    return row


def reproduce(pulls):
    active, hits, rows = set(), [], []
    for week in range(25):
        moment = _shift(START, 7 * week)
        row = diagnostics(pulls, moment, 28)
        below = {m for m in ("answered", "merged") if row[m]["eligible"] and row[m]["lower_tail"] < 0.003}
        if CHANGE <= moment < _shift(CHANGE, 31):
            hits.extend((moment, m) for m in sorted(below - active))
            rows.extend([row, diagnostics(pulls, moment, 21), diagnostics(pulls, moment, 14)])
        active = below
    return dict(registered_hits=hits, windows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", required=True, type=Path)
    result = reproduce(stored(parser.parse_args().home)[TARGET])
    print(json.dumps(result, indent=2))
    if result["registered_hits"]:
        raise SystemExit("Expected the frozen miss")
