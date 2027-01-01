"""Offline v0.3 repository mapping evaluation (retrospective 245 hidden + strict prospective 2024-2026).

Reads the local archive SQLite and frozen GraphQL cache strictly read-only. Never modifies any store or
benchmarks/results/* file. Zero temporal leakage in prospective mode: training sees only links, sites,
and organisation aliases from years strictly before T, with name-only repository stubs (no present-day
stars, descriptions, topics, or fork/rename resolution from after T).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import zlib
from collections import defaultdict
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from statistics import fmean
from typing import Any

from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.repo.facts import RepoFacts, fetch_owner, repo_in_link, with_roots
from gsoc_trackr.repo.mapping import (
    Link,
    Mapper,
    Project,
    canonical_repo,
    in_test_set,
    name_only,
    true_links,
)

OUT = Path(__file__).parent
FROZEN = OUT.parents[1] / "benchmarks/results/mapping-2026-12-27T040343Z.json"


def read_sql(path: Path, sql: str) -> list[tuple[Any, ...]]:
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        return db.execute(sql).fetchall()


def find_store(home: Path) -> Path:
    for name in ("trackr.sqlite", "radar.sqlite"):
        candidate = home / name
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"no trackr.sqlite or radar.sqlite in {home}")


def offline_client(cache: Path) -> Client:
    replies = dict(read_sql(cache, "SELECT key,body FROM response WHERE key LIKE 'GRAPHQL %'"))

    def transport(method: str, url: str, headers: Any, body: bytes | None, timeout: float) -> RawResponse:
        assert body is not None
        original = body.replace(b" defaultBranchRef { name } hasPullRequestsEnabled", b"")
        key = "GRAPHQL " + hashlib.sha256(original).hexdigest()
        return RawResponse(200, {}, zlib.decompress(replies[key]))

    return Client(transport=transport)


def load_archive(
    home: Path,
) -> tuple[list[tuple[Project, str]], dict[tuple[str, int], tuple[str | None, str | None]], dict[tuple[str, int], str]]:
    db_path = find_store(home)
    pairs: list[tuple[Project, str]] = []
    sites: dict[tuple[str, int], tuple[str | None, str | None]] = {}
    org_names: dict[tuple[str, int], str] = {}
    for org, predicate, raw, valid in read_sql(
        db_path,
        "SELECT subject,predicate,value,valid_at FROM evidence "
        "WHERE predicate IN ('project','participated') ORDER BY valid_at,id",
    ):
        value = json.loads(raw)
        year = value["year"]
        if int(valid[:4]) > year:
            continue
        if predicate == "participated":
            sites[org, year] = (value.get("website"), value.get("ideas_url"))
            if value.get("name"):
                org_names[org, year] = value["name"]
        elif 2022 <= year <= 2026 and (name := repo_in_link(value["code_url"])):
            project = Project(
                value["id"],
                org,
                year,
                value["title"],
                value["summary"] or "",
                (*value["tech_tags"], *value["topic_tags"]),
            )
            pairs.append((project, name.lower()))
    return pairs, sites, org_names


def catalogue(
    train: list[Link], facts: dict[str, RepoFacts], accounts: dict[str, list[RepoFacts]]
) -> dict[str, dict[str, RepoFacts]]:
    groups: dict[str, dict[str, RepoFacts]] = defaultdict(dict)
    for link in train:
        group = groups[link.project.org]
        group[link.repo] = facts[link.repo]
        for f in accounts.get(link.repo.split("/")[0], ()):
            group.setdefault(f.name.lower(), f)
    return groups


def with_sites(
    links: list[Link], sites: dict[tuple[str, int], tuple[str | None, str | None]], before: int
) -> list[Link]:
    latest: dict[str, tuple[str | None, str | None]] = {}
    for (org, year), urls in sorted(sites.items()):
        if year < before:
            latest[org] = urls
    result = []
    for link in links:
        site, ideas = latest.get(link.project.org, (None, None))
        result.append(Link(replace(link.project, website=site, ideas_url=ideas), link.repo))
    return result


def org_aliases_before(org_names: dict[tuple[str, int], str], before: int) -> dict[str, tuple[str, ...]]:
    names: dict[str, set[str]] = defaultdict(set)
    for (org, year), name in org_names.items():
        if year < before:
            names[org].add(name)
    return {org: tuple(sorted(vals)) for org, vals in names.items()}


def fitted(
    train: list[Link],
    groups: dict[str, dict[str, RepoFacts]],
    *,
    repo_aliases: dict[str, str] | None = None,
    org_aliases: dict[str, tuple[str, ...]] | None = None,
) -> Mapper:
    by_org: dict[str, list[Link]] = defaultdict(list)
    for link in train:
        by_org[link.project.org].append(link)
    return Mapper(
        by_org,
        {org: list(group.values()) for org, group in groups.items()},
        repo_aliases=repo_aliases or {},
        org_aliases=org_aliases or {},
    ).fit()


def temporal_model(
    pairs: list[tuple[Project, str]],
    sites: dict[tuple[str, int], tuple[str | None, str | None]],
    org_names: dict[tuple[str, int], str],
    year: int,
) -> Mapper:
    """Strict zero-leakage temporal model: only links, sites, and org names strictly before ``year``."""
    history = [Link(p, name) for p, name in pairs if p.year < year]
    train = with_sites(history, sites, year)
    groups = catalogue(train, {x.repo: name_only(x.repo) for x in train}, {})
    return fitted(train, groups, org_aliases=org_aliases_before(org_names, year))


def verify_zero_leakage(
    pairs: list[tuple[Project, str]],
    sites: dict[tuple[str, int], tuple[str | None, str | None]],
    org_names: dict[tuple[str, int], str],
    year: int,
) -> bool:
    """Confirm that adding/altering rows at >= year leaves the temporal model bit-identical."""
    clean = temporal_model(pairs, sites, org_names, year)
    poison_pairs = [
        *pairs,
        (Project("poison-1", "org:test", year, "Secret Repo", "github.com/secret/future", ("python",)), "secret/future"),
    ]
    poison_sites = {**sites, ("org:test", year): ("https://github.com/secret/future", None)}
    poison_names = {**org_names, ("org:test", year): "Future Org Alias"}
    poisoned = temporal_model(poison_pairs, poison_sites, poison_names, year)
    assert clean.weights == poisoned.weights
    return True


def score(model: Mapper, hidden: list[Link]) -> list[dict[str, Any]]:
    rows = []
    for link in hidden:
        guesses = model.rank(link.project)
        names = [g.repo for g in guesses]
        target = canonical_repo(link.repo, model.repo_aliases)
        rows.append(
            {
                "project": link.project.id,
                "org": link.project.org,
                "year": link.project.year,
                "target": target,
                "guesses": names[:5],
                "candidates": len(names),
                "covered": target in names,
                "top1": names[:1] == [target],
                "top3": target in names[:3],
                "top5": target in names[:5],
                "probability": guesses[0].probability if guesses else 0.0,
                "confidence": guesses[0].confidence if guesses else 0.0,
                "status": guesses[0].status if guesses else "experimental",
                "subproject": guesses[0].subproject if guesses else None,
            }
        )
    return rows


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    confident = [r for r in rows if r["status"] == "confident"]
    return {
        "projects": len(rows),
        "top1": fmean(r["top1"] for r in rows),
        "top3": fmean(r["top3"] for r in rows),
        "top5": fmean(r["top5"] for r in rows),
        "coverage": fmean(r["covered"] for r in rows),
        "confident": len(confident),
        "confident_share": len(confident) / len(rows) if rows else 0.0,
        "confident_accuracy": fmean(r["top1"] for r in confident) if confident else None,
        "mean_confidence": fmean(r["confidence"] for r in rows),
        "brier": fmean((r["confidence"] - r["top1"]) ** 2 for r in rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    args = parser.parse_args()

    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))["result"]
    pairs, sites, org_names = load_archive(args.home)
    client = offline_client(args.cache)
    roots = with_roots(client, {name for _, name in pairs})

    train_pairs = [(p, name) for p, name in pairs if not in_test_set(p.id)]
    train, _ = true_links(train_pairs, roots)
    all_links, _ = true_links(pairs, roots)
    hidden = [link for link in all_links if in_test_set(link.project.id)]
    assert len(train) == frozen["known_links"]
    assert len(hidden) == 245

    # Training-only rename/fork alias map (never uses hidden test links).
    train_repo_aliases = {
        asked.lower(): facts.name.lower()
        for _, asked in train_pairs
        if (facts := roots.get(asked.lower())) is not None and asked.lower() != facts.name.lower()
    }
    facts = {f.name.lower(): f for f in roots.values() if f}
    owners = {x.repo.split("/")[0] for x in train if facts[x.repo].owner_kind == "Organization"}
    accounts = {owner: fetch_owner(client, owner) for owner in sorted(owners)}
    groups = catalogue(train, facts, accounts)
    org_aliases_2027 = org_aliases_before(org_names, 2027)

    # Nested validation within the known split for calibration.
    inner_pairs = [(p, n) for p, n in train_pairs if not in_test_set("validation/" + p.id)]
    inner, _ = true_links(inner_pairs, roots)
    inner_aliases = {
        asked.lower(): f.name.lower()
        for _, asked in inner_pairs
        if (f := roots.get(asked.lower())) is not None and asked.lower() != f.name.lower()
    }
    validation = [x for x in train if in_test_set("validation/" + x.project.id)]
    initial = fitted(
        with_sites(inner, sites, 2027),
        catalogue(inner, facts, accounts),
        repo_aliases=inner_aliases,
        org_aliases=org_aliases_2027,
    )
    calibration = initial.calibrate(with_sites(validation, sites, 2027))

    model = fitted(
        with_sites(train, sites, 2027),
        groups,
        repo_aliases=train_repo_aliases,
        org_aliases=org_aliases_2027,
    )
    model.calibration = calibration
    retro_rows = score(model, with_sites(hidden, sites, 2027))
    retro_summary = summary(retro_rows)
    print("retrospective:", retro_summary, flush=True)

    # Strict zero-leakage prospective evaluation (2024-2026)
    leakage_checked = verify_zero_leakage(pairs, sites, org_names, 2024)
    temporal_rows: list[dict[str, Any]] = []
    yearly: dict[str, Any] = {}
    previous = temporal_model(pairs, sites, org_names, 2023)
    for year in (2024, 2025, 2026):
        val = [Link(p, n) for p, n in pairs if p.year == year - 1]
        t_model = temporal_model(pairs, sites, org_names, year)
        t_model.calibration = previous.calibrate(with_sites(val, sites, year - 1))
        labels, _ = true_links([(p, n) for p, n in pairs if p.year <= year], roots)
        t_hidden = [x for x in labels if x.project.year == year]
        rows = score(t_model, with_sites(t_hidden, sites, year))
        yearly[str(year)] = {"summary": summary(rows), "calibration": t_model.calibration}
        print(f"prospective {year}:", yearly[str(year)]["summary"], flush=True)
        temporal_rows.extend(rows)
        previous = t_model

    prospective_summary = summary(temporal_rows)
    print("prospective total:", prospective_summary, flush=True)

    # Decision rule: keep unlinked guesses experimental unless prospective Top-1 >= 75%.
    decision = (
        "validated"
        if prospective_summary["top1"] >= 0.75
        else "experimental"
    )
    report = {
        "schema": "mapping-v03/1",
        "zero_leakage_verified": leakage_checked,
        "decision": decision,
        "frozen_baseline": {
            "top1": frozen["top1"]["radar"],
            "top3": frozen["top3"]["radar"],
            "coverage": 1 - frozen["not_among_candidates"],
        },
        "retrospective": {
            "summary": retro_summary,
            "calibration": calibration,
            "train_repo_aliases_count": len(train_repo_aliases),
        },
        "prospective_yearly": yearly,
        "prospective": prospective_summary,
    }
    (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("decision:", decision)


if __name__ == "__main__":
    main()
