"""Umbrella mapping benchmark of PROTOCOL.md section 6.

    uv run python benchmarks/run_mapping.py --home TRACKR_HOME

TRACKR_HOME must hold an imported archive (``gsoc-trackr update``). The token is read as Trackr reads it.
"""

from __future__ import annotations

import argparse
import random
import sys
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from statistics import fmean
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

import ledger  # noqa: E402

from gsoc_trackr.repo.facts import RepoFacts, fetch_owner, repo_in_link, with_roots  # noqa: E402
from gsoc_trackr.repo.mapping import FEATURES, Link, Mapper, Project, in_test_set, true_links  # noqa: E402
from gsoc_trackr.services.context import Trackr  # noqa: E402

YEARS = range(2022, 2027)
METHODS = ("M0", "M1", "radar")


def archived_links(trackr: Trackr) -> list[tuple[Project, str]]:
    pairs = []
    for row in trackr.view.select("project", prefix="org:"):
        value = row.value
        if value["year"] in YEARS and (name := repo_in_link(value["code_url"])):
            tags = (*value["tech_tags"], *value["topic_tags"])
            pairs.append(
                (Project(value["id"], row.subject, value["year"], value["title"], value["summary"] or "",
                         tags, row.id), name)
            )  # fmt: skip
    return pairs


def split(
    pairs: Sequence[tuple[Project, str]], roots: Mapping[str, RepoFacts | None]
) -> tuple[list[Link], list[Link], Counter[str]]:
    """Known links, hidden links and what was left out. Known links are cleaned without seeing hidden ones."""
    known, _ = true_links([p for p in pairs if not in_test_set(p[0].id)], roots)
    everything, dropped = true_links(pairs, roots)
    return known, [link for link in everything if in_test_set(link.project.id)], dropped


def candidates_for(
    links: Sequence[Link], facts: Mapping[str, RepoFacts], owners: Mapping[str, Sequence[RepoFacts]]
) -> dict[str, list[RepoFacts]]:
    """Repositories linked outside the test set, and all others of the organisation accounts behind them."""
    chosen: dict[str, dict[str, RepoFacts]] = {}
    for link in links:
        found = chosen.setdefault(link.project.org, {})
        found[link.repo] = facts[link.repo]
        for other in owners.get(link.repo.split("/")[0], ()):
            found.setdefault(other.name.lower(), other)
    return {org: [found[name] for name in sorted(found)] for org, found in chosen.items()}


def score(mapper: Mapper, hidden: Sequence[Link]) -> list[dict[str, Any]]:
    rows = []
    for link in hidden:
        answers = {
            "M0": mapper.most_linked(link.project),
            "M1": mapper.named_in_title(link.project),
            "radar": [g.repo for g in mapper.rank(link.project)],
        }
        names = {f.name.lower() for f in mapper.candidates.get(link.project.org, ())}
        rows.append(
            {
                "project": link.project.id,
                "org": link.project.org,
                "repo": link.repo,
                "among_candidates": link.repo in names,
                "top1": {m: answers[m][:1] == [link.repo] for m in METHODS},
                "top3": {m: link.repo in answers[m][:3] for m in METHODS},
            }
        )
    return rows


def interval(
    rows: Sequence[Mapping[str, Any]], against: str, *, seed: int = 1, draws: int = 5000
) -> list[float]:
    """95% bootstrap interval over organisations for the difference in top-1 accuracy."""
    groups: dict[str, list[int]] = {}
    for row in rows:
        groups.setdefault(row["org"], []).append(row["top1"]["radar"] - row["top1"][against])
    totals = [(sum(g), len(g)) for g in groups.values()]
    rng = random.Random(seed)
    means = []
    for _ in range(draws):
        drawn = rng.choices(totals, k=len(totals))
        means.append(sum(t for t, _ in drawn) / sum(n for _, n in drawn))
    means.sort()
    return [means[int(0.025 * draws)], means[int(0.975 * draws) - 1]]


def summarise(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "projects": len(rows),
        "organisations": len({r["org"] for r in rows}),
        "not_among_candidates": fmean(not r["among_candidates"] for r in rows),
        "top1": {m: fmean(r["top1"][m] for r in rows) for m in METHODS},
        "top3": {m: fmean(r["top3"][m] for r in rows) for m in METHODS},
    }
    for other in ("M0", "M1"):
        low, high = interval(rows, other)
        result[f"top1_gain_over_{other}"] = {
            "mean": result["top1"]["radar"] - result["top1"][other],
            "low": low,
            "high": high,
        }
    result["claim_rule_met"] = result["top1_gain_over_M1"]["low"] > 0
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--note", default="")
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    started = time.monotonic()
    trackr = Trackr(options.home)
    trackr.need_token("Following project links")
    pairs = archived_links(trackr)
    roots = with_roots(trackr.client, {name for _, name in pairs}, max_age=30 * 86400)
    known, hidden, dropped = split(pairs, roots)
    facts = {f.name.lower(): f for f in roots.values() if f}
    accounts = {r.split("/")[0] for r in {k.repo for k in known} if facts[r].owner_kind == "Organization"}
    owners = {a: fetch_owner(trackr.client, a, max_age=30 * 86400) for a in sorted(accounts)}
    links: dict[str, list[Link]] = {}
    for link in known:
        links.setdefault(link.project.org, []).append(link)
    mapper = Mapper(links, candidates_for(known, facts, owners)).fit()
    rows = score(mapper, hidden)
    result = {
        **summarise(rows),
        "left_out": dict(dropped),
        "known_links": len(known),
        "weights": dict(zip(FEATURES, mapper.weights, strict=True)),
        "rows": rows,
    }
    path = ledger.record("mapping", result, note=options.note, seconds=time.monotonic() - started)
    sys.stdout.write(f"{path}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
