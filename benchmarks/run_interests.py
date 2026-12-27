"""Do somebody's interests lead to the organisation in which people with these interests ended up?

    uv run python benchmarks/run_interests.py --home TRACKR_HOME [--design]

TRACKR_HOME must hold an imported archive (``gsoc-trackr update``). No token is needed. The topic tags of an accepted
project stand for the interests of its contributor. Organisations are put in order with nothing but what was
public in the December before.
"""

from __future__ import annotations

import argparse
import random
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from statistics import fmean
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

import ledger  # noqa: E402

from gsoc_trackr.services.context import Trackr  # noqa: E402
from gsoc_trackr.services.matching import own_words  # noqa: E402
from gsoc_trackr.services.organisations import cards_of  # noqa: E402
from gsoc_trackr.services.subprojects import past_projects  # noqa: E402
from gsoc_trackr.strategy.matching import Candidate, Topics, recent  # noqa: E402
from gsoc_trackr.text import Corpus, cosine  # noqa: E402

# The rule was written after looking at the design years. The others had not been looked at.
DESIGN, YEARS = (2023, 2024), (2025, 2026)
OTHERS = ("projects", "topics")
METHODS = ("radar", *OTHERS)
PLACES = (1, 5, 10)
Order = Callable[[str], Mapping[str, float]]


def organisations(home: Path, year: int) -> list[Candidate]:
    """Those with projects in the three years before, as they were known in the December before."""
    then = Trackr(home, now=f"{year - 1}-12-25T00:00:00Z")
    found = []
    for org, card in cards_of(then).items():
        if projects := recent(past_projects(then, card), year - 1):
            found.append(Candidate(org, 1.0, card.tech_tags, own_words(card), projects, 0))
    return found


def orders(candidates: Sequence[Candidate]) -> dict[str, Order]:
    """How close each organisation is by Trackr, by its projects alone and by a search in the topics it names."""

    def by(topics: Topics) -> Order:
        return lambda interests: {org: closeness for org, (closeness, _) in topics.near(interests).items()}

    named = Corpus((c.description for c in candidates), stems=True)
    own = {c.org: named.vector(c.description) for c in candidates}

    def search(interests: str) -> dict[str, float]:
        wanted = named.vector(interests)
        return {org: cosine(wanted, vector) for org, vector in own.items()}

    return {
        "radar": by(Topics(candidates)),
        "projects": by(Topics([replace(c, description="") for c in candidates])),
        "topics": search,
    }


def place(closeness: Mapping[str, float], org: str) -> float:
    """1 for the first. Organisations that are equally close share the middle of their places."""
    mine = closeness[org]
    values = closeness.values()
    return 1 + sum(v > mine for v in values) + (sum(v == mine for v in values) - 1) / 2


def score(home: Path, year: int) -> tuple[list[dict[str, Any]], Counter[str]]:
    candidates = organisations(home, year)
    known, find = {c.org for c in candidates}, orders(candidates)
    rows, left_out = [], Counter({"organisations to choose from": len(candidates)})
    for row in Trackr(home).view.select("project", prefix="org:"):
        if row.value["year"] != year:
            continue
        interests = " ".join(row.value["topic_tags"])
        if row.subject not in known:
            left_out["projects of organisations without recent projects"] += 1
        elif not interests.strip():
            left_out["projects without topics"] += 1
        else:
            places = {name: place(order(interests), row.subject) for name, order in find.items()}
            rows.append({"year": year, "org": row.subject, "project": row.value["id"], "places": places})
    return rows, left_out


def interval(
    rows: Sequence[Mapping[str, Any]], against: str, *, first: int = 5, seed: int = 1, draws: int = 5000
) -> dict[str, float]:
    """Gain in the share of people whose organisation is among the first five, with a 95% range by organisation."""
    groups: dict[str, list[int]] = {}
    for row in rows:
        gain = (row["places"]["radar"] <= first) - (row["places"][against] <= first)
        groups.setdefault(row["org"], []).append(gain)
    totals = [(sum(g), len(g)) for g in groups.values()]
    rng = random.Random(seed)
    means = []
    for _ in range(draws):
        drawn = rng.choices(totals, k=len(totals))
        means.append(sum(t for t, _ in drawn) / sum(n for _, n in drawn))
    means.sort()
    mean = sum(t for t, _ in totals) / sum(n for _, n in totals)
    return {"mean": mean, "low": means[int(0.025 * draws)], "high": means[int(0.975 * draws) - 1]}


def summarise(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    gains = {other: interval(rows, other) for other in OTHERS}
    return {
        "projects": len(rows),
        "organisations": len({r["org"] for r in rows}),
        "among_the_first": {
            str(n): {m: fmean(r["places"][m] <= n for r in rows) for m in METHODS} for n in PLACES
        },
        "gain_in_the_first_five": gains,
        "claim_rule_met": all(g["low"] > 0 for g in gains.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--design", action="store_true", help="the years the rule was written on")
    parser.add_argument("--note", default="")
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    started = time.monotonic()
    years = DESIGN if options.design else YEARS
    found = {year: score(options.home, year) for year in years}
    rows = [row for scored, _ in found.values() for row in scored]
    result = {
        "years": list(years),
        "design": options.design,
        **summarise(rows),
        "by_year": {year: summarise(scored) for year, (scored, _) in found.items()},
        "left_out": {year: dict(left) for year, (_, left) in found.items()},
        "rows": rows,
    }
    path = ledger.record("interests", result, note=options.note, seconds=time.monotonic() - started)
    sys.stdout.write(f"{path}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
