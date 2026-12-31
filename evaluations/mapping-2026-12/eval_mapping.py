"""Offline archive evaluation. The GitHub transport reads only the frozen response cache."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import zlib
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from statistics import fmean

from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.repo.facts import fetch_owner, repo_in_link, with_roots
from gsoc_trackr.repo.mapping import Link, Mapper, Project, in_test_set, name_only, true_links

OUT = Path(__file__).parent
FROZEN = OUT.parents[1] / "benchmarks/results/mapping-2026-12-27T040343Z.json"


def read(path, sql):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        return db.execute(sql).fetchall()


def offline(cache):
    replies = dict(read(cache, "SELECT key,body FROM response WHERE key LIKE 'GRAPHQL %'"))

    def transport(method, url, headers, body, timeout):
        # Match the exact selection set at the frozen commit. Missing requests fail closed.
        original = body.replace(b" defaultBranchRef { name } hasPullRequestsEnabled", b"")
        key = "GRAPHQL " + hashlib.sha256(original).hexdigest()
        return RawResponse(200, {}, zlib.decompress(replies[key]))

    return Client(transport=transport)


def archive(home):
    pairs, sites = [], {}
    for org, predicate, raw, valid in read(
        home / "radar.sqlite",
        "SELECT subject,predicate,value,valid_at FROM evidence "
        "WHERE predicate IN ('project','participated') ORDER BY valid_at,id",
    ):
        value = json.loads(raw)
        year = value["year"]
        if int(valid[:4]) > year:
            continue
        if predicate == "participated":
            sites[org, year] = (value.get("website"), value.get("ideas_url"))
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
    return pairs, sites


def retrospective(pairs, client, frozen):
    roots = with_roots(client, {name for _, name in pairs})
    train, _ = true_links([(p, name) for p, name in pairs if not in_test_set(p.id)], roots)
    all_links, _ = true_links(pairs, roots)
    hidden = [link for link in all_links if in_test_set(link.project.id)]
    assert len(train) == frozen["known_links"]
    assert Counter((x.project.id, x.project.org, x.repo) for x in hidden) == Counter(
        (r["project"], r["org"], r["repo"]) for r in frozen["rows"]
    )
    facts = {f.name.lower(): f for f in roots.values() if f}
    owners = {x.repo.split("/")[0] for x in train if facts[x.repo].owner_kind == "Organization"}
    accounts = {owner: fetch_owner(client, owner) for owner in sorted(owners)}
    groups = catalogue(train, facts, accounts)
    missing = Counter()
    for link in hidden:
        candidate = link.repo in groups.get(link.project.org, {})
        assert candidate == next(
            r["among_candidates"] for r in frozen["rows"] if r["project"] == link.project.id
        )
        if not candidate:
            owner = link.repo.split("/")[0]
            if link.project.org not in groups:
                missing["no known organisation links"] += 1
            elif owner not in {r.split("/")[0] for r in groups[link.project.org]}:
                missing["owner absent from organisation candidates"] += 1
            else:
                missing["owner present but repository absent"] += 1
    return roots, train, hidden, groups, missing, facts, accounts


def catalogue(train, facts, accounts):
    groups = defaultdict(dict)
    for link in train:
        group = groups[link.project.org]
        group[link.repo] = facts[link.repo]
        for f in accounts.get(link.repo.split("/")[0], ()):
            group.setdefault(f.name.lower(), f)
    return groups


def with_sites(links, sites, before):
    latest = {}
    for (org, year), urls in sorted(sites.items()):
        if year < before:
            latest[org] = urls
    result = []
    for link in links:
        site, ideas = latest.get(link.project.org, (None, None))
        result.append(Link(replace(link.project, website=site, ideas_url=ideas), link.repo))
    return result


def fitted(train, groups):
    by_org = defaultdict(list)
    for link in train:
        by_org[link.project.org].append(link)
    return Mapper(by_org, {org: list(group.values()) for org, group in groups.items()}).fit()


def temporal_model(pairs, sites, year):
    # Raw dated links only. Even the identity of a fork's parent at collection
    # time could reveal later information. No owners, stars or topics from 2026.
    history = [Link(p, name) for p, name in pairs if p.year < year]
    train = with_sites(history, sites, year)
    groups = catalogue(train, {x.repo: name_only(x.repo) for x in train}, {})
    return fitted(train, groups)


def score(model, hidden):
    rows = []
    for link in hidden:
        guesses = model.rank(link.project)
        names = [g.repo for g in guesses]
        rows.append(
            dict(
                project=link.project.id,
                org=link.project.org,
                year=link.project.year,
                target=link.repo,
                guesses=names[:3],
                candidates=len(names),
                covered=link.repo in names,
                top1=names[:1] == [link.repo],
                top3=link.repo in names[:3],
                probability=guesses[0].probability if guesses else 0,
                confidence=guesses[0].confidence if guesses else 0,
                status=guesses[0].status if guesses else "experimental",
            )
        )
    return rows


def summary(rows):
    confident = [r for r in rows if r["status"] == "confident"]
    return dict(
        projects=len(rows),
        top1=fmean(r["top1"] for r in rows),
        top3=fmean(r["top3"] for r in rows),
        coverage=fmean(r["covered"] for r in rows),
        confident=len(confident),
        confident_share=len(confident) / len(rows),
        confident_accuracy=fmean(r["top1"] for r in confident) if confident else None,
        mean_confidence=fmean(r["confidence"] for r in rows),
        brier=fmean((r["confidence"] - r["top1"]) ** 2 for r in rows),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    args = parser.parse_args()
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))["result"]
    pairs, sites = archive(args.home)
    roots, train, hidden, groups, missing, facts, accounts = retrospective(pairs, offline(args.cache), frozen)
    results = {
        "frozen": dict(
            top1=frozen["top1"]["radar"],
            top3=frozen["top3"]["radar"],
            coverage=1 - frozen["not_among_candidates"],
            missing=missing,
        )
    }
    # Nested validation within the known split. Re-clean personal links without
    # the calibration projects and regenerate candidate accounts from scratch.
    inner, _ = true_links(
        [(p, n) for p, n in pairs if not in_test_set(p.id) and not in_test_set("validation/" + p.id)], roots
    )
    validation = [x for x in train if in_test_set("validation/" + x.project.id)]
    initial = fitted(with_sites(inner, sites, 2027), catalogue(inner, facts, accounts))
    calibration = initial.calibrate(with_sites(validation, sites, 2027))
    model = fitted(with_sites(train, sites, 2027), groups)
    model.calibration = calibration
    rows = score(model, with_sites(hidden, sites, 2027))
    results["retrospective"] = dict(summary=summary(rows), calibration=calibration, rows=rows)
    print("retrospective", summary(rows), flush=True)
    temporal = []
    previous = temporal_model(pairs, sites, 2023)
    for year in (2024, 2025, 2026):
        validation = [Link(p, n) for p, n in pairs if p.year == year - 1]
        model = temporal_model(pairs, sites, year)
        model.calibration = previous.calibrate(with_sites(validation, sites, year - 1))
        # Canonical roots and the personal-repository rule are for grading only.
        # Do not use even later test years to determine eligibility.
        labels, _ = true_links([(p, n) for p, n in pairs if p.year <= year], roots)
        hidden = [x for x in labels if x.project.year == year]
        rows = score(model, with_sites(hidden, sites, year))
        results[str(year)] = dict(summary=summary(rows), calibration=model.calibration, rows=rows)
        print(year, summary(rows), flush=True)
        temporal.extend(rows)
        previous = model
    results["prospective"] = summary(temporal)
    print("prospective", results["prospective"])
    (OUT / "report.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
