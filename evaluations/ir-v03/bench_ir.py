"""Run with --home ARCHIVE, first with --design, then once with --held-out."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from gsoc_trackr import retrieval
from gsoc_trackr.retrieval import CHALLENGERS, Retrieval
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.matching import own_words
from gsoc_trackr.services.organisations import cards_of
from gsoc_trackr.services.subprojects import past_projects
from gsoc_trackr.store import EvidenceStore
from gsoc_trackr.strategy.matching import Candidate, recent
from gsoc_trackr.text import Corpus, cosine

HERE = Path(__file__).resolve().parent
REPORT = HERE / "report.json"
CHAMPION = "v0.2_tfidf"
METHODS = (CHAMPION, *CHALLENGERS)
METRICS = ("Top-1", "Top-5", "Top-10", "MRR", "NDCG@5", "NDCG@10")
DRAWS = 5000


def archive(home: Path, now: str | None = None) -> Trackr:
    """Bypass Trackr.store's normal schema creation and WAL setup on this static snapshot."""
    path = (home / "trackr.sqlite").resolve(strict=True)
    wal = path.with_suffix(".sqlite-wal")
    if wal.exists() and wal.stat().st_size:
        raise RuntimeError("Use a closed, checkpointed archive")
    trackr = Trackr(home, now=now, auto_update=False)
    trackr.store = EvidenceStore(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True))
    return trackr


def organisations(home: Path, year: int) -> list[Candidate]:
    with closing(archive(home, f"{year - 1}-12-25T00:00:00Z")) as then:
        return [
            Candidate(org, 1.0, card.tech_tags, own_words(card), projects, 0)
            for org, card in cards_of(then).items()
            if (projects := recent(past_projects(then, card), year - 1))
        ]


def champion(candidates):
    """v0.2 Topics, independent of production dispatch. Own words share the project IDF."""
    corpus = Corpus((p.text for c in candidates for p in c.projects), stems=True)
    projects = {c.org: [corpus.vector(p.text) for p in c.projects] for c in candidates}
    own = {c.org: corpus.vector(c.description) for c in candidates}

    def search(text):
        wanted = corpus.vector(text)
        return {
            org: sum(sorted([cosine(wanted, v) for v in [*rows, own[org]]], reverse=True)[:3]) / 3
            for org, rows in projects.items()
        }

    return search


def metrics(scores, org):
    mine = scores[org]
    ranks = Counter(scores.values())
    rank = 1 + sum(n for value, n in ranks.items() if value > mine) + (ranks[mine] - 1) / 2
    discount = 1 / math.log2(1 + rank)
    return (rank <= 1, rank <= 5, rank <= 10, 1 / rank, discount * (rank <= 5), discount * (rank <= 10))


def evaluate(home, year, groups, timings):
    candidates = organisations(home, year)
    known = {c.org for c in candidates}
    old = champion(candidates)
    index = Retrieval(candidates)
    counts = Counter(organisations=len(known))
    with closing(archive(home)) as now:
        for row in now.view.select("project", prefix="org:"):
            if row.value["year"] != year:
                continue
            query = " ".join(row.value["topic_tags"])
            if row.subject not in known:
                counts["without_history"] += 1
            elif not query.strip():
                counts["without_topics"] += 1
            else:
                counts["queries"] += 1
                for method in METHODS:
                    start = perf_counter_ns()
                    if method == CHAMPION:
                        scores = old(query)
                    else:
                        scores = {o: s for o, (s, _) in index.near(query, method=method).items()}
                    timings[method].append((perf_counter_ns() - start) / 1e6)
                    groups[method].setdefault(row.subject, []).append(metrics(scores, row.subject))
    print(year, counts, flush=True)
    return dict(counts)


def interval(values):
    ordered = sorted(values)
    return [ordered[int(0.025 * DRAWS)], ordered[int(0.975 * DRAWS) - 1]]


def summarise(home, years):
    groups = {m: {} for m in METHODS}
    timings = {m: [] for m in METHODS}
    counts = {str(year): evaluate(home, year, groups, timings) for year in years}
    orgs = sorted(groups[CHAMPION])
    sizes = [len(groups[CHAMPION][org]) for org in orgs]
    rng = random.Random(1)
    samples = [rng.choices(range(len(orgs)), k=len(orgs)) for _ in range(DRAWS)]
    denominators = [sum(map(sizes.__getitem__, sample)) for sample in samples]
    results = {}
    for method, by_org in groups.items():
        times = timings[method]
        stats = {"median_ms": median(times), "p95_ms": sorted(times)[math.ceil(0.95 * len(times)) - 1]}
        for i, metric in enumerate(METRICS):
            totals = [sum(row[i] for row in by_org[o]) for o in orgs]
            draws = [
                sum(map(totals.__getitem__, sample)) / n
                for sample, n in zip(samples, denominators, strict=True)
            ]
            stats[metric] = {"mean": sum(totals) / sum(sizes), "ci95": interval(draws)}
            if metric == "Top-5":
                if method == CHAMPION:
                    baseline = draws
                else:
                    stats["gain_top5"] = {
                        "mean": stats[metric]["mean"] - results[CHAMPION][metric]["mean"],
                        "ci95": interval(a - b for a, b in zip(draws, baseline, strict=True)),
                    }
        results[method] = stats
        print(method, stats["Top-5"], stats.get("gain_top5"), flush=True)
    return {"counts": counts, "organisations": len(orgs), "queries": sum(sizes), "methods": results}


def markdown(report):
    lines = [
        "# Interest retrieval, v0.3",
        "",
        "The design split selects the highest Top-5 rate, breaking ties by MRR. "
        "Promotion requires a positive lower bound for the paired Top-5 gain over v0.2. "
        f"The selected method is **{report['selected']}**.",
        "",
        "Each query joins the accepted project's topic tags. Candidates have projects in the preceding "
        "three years as visible on 25 December of the previous year. Only the true organisation is relevant. "
        "Ties receive the middle rank, including for reciprocal rank and discounted gain. "
        "Intervals are percentile 95% bootstrap intervals from 5,000 paired draws of whole organisations "
        "across both years (seed 1). Latency in milliseconds covers one query against a prebuilt index, "
        "excluding archive access, index construction and metrics.",
        "",
    ]
    for split in ("design", "held_out"):
        if split not in report:
            continue
        data = report[split]
        lines += [
            f"## {split.replace('_', ' ').title()} ({', '.join(data['counts'])})",
            "",
            f"{data['queries']} queries from {data['organisations']} organisations.",
            "",
            "| Method | " + " | ".join(METRICS) + " | Top-5 gain | Median ms | p95 ms |",
            "|---" + "|---:" * 9 + "|",
        ]
        for name, stats in data["methods"].items():
            cells = [name]
            for key in (*METRICS, "gain_top5"):
                if key not in stats:
                    cells.append("—")
                    continue
                low, high = stats[key]["ci95"]
                cells.append(f"{stats[key]['mean']:.4f} [{low:.4f}, {high:.4f}]")
            lines.append("| " + " | ".join(cells) + f" | {stats['median_ms']:.3f} | {stats['p95_ms']:.3f} |")
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--design", action="store_true")
    mode.add_argument("--held-out", action="store_true")
    args = parser.parse_args()
    source = Path(retrieval.__file__)
    digest = hashlib.sha256()
    for path in (source, source.parent / "data" / "ontology.json", Path(__file__)):
        digest.update(path.read_text(encoding="utf8").encode())
    previous = json.loads(REPORT.read_text(encoding="utf8")) if REPORT.exists() else {}
    if "held_out" in previous:
        parser.error("Held-out results already recorded. Preserve them.")
    if args.design:
        design = summarise(args.home, (2023, 2024))
        scores = design["methods"]
        winner = max(CHALLENGERS, key=lambda m: (scores[m]["Top-5"]["mean"], scores[m]["MRR"]["mean"]))
        selected = winner if scores[winner]["gain_top5"]["ci95"][0] > 0 else CHAMPION
        report = {"source_sha256": digest.hexdigest(), "selected": selected, "design": design}
    else:
        if previous.get("source_sha256") != digest.hexdigest() or previous["selected"] != retrieval.WINNER:
            parser.error(
                "Run design and lock the selected production method before evaluating held-out years"
            )
        report = {**previous, "held_out": summarise(args.home, (2025, 2026))}
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    (HERE / "REPORT.md").write_text(markdown(report), encoding="utf8")


if __name__ == "__main__":
    main()
