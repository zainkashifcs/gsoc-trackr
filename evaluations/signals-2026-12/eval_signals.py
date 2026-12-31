"""Independent offline paired simulation and replay. Pass --home pointing to bench-home."""

from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median

from reproduce_lfortran import CHANGE, END, START, TARGET, reproduce, stored

from gsoc_trackr.repo.model import PullRequest, Response
from gsoc_trackr.repo.signals import replay
from gsoc_trackr.timeutil import FORMAT, parse_utc

OUT = Path(__file__).parent
EPOCH = datetime(2025, 1, 1, tzinfo=UTC)
SHIFT = 250
SCENARIOS = ("steady", "steady_fast_closes", "answer_stop", "merge_stop", "rejection_spike")
TIERS = ("original", "alert", "watch_or_alert")


def stamp(day):
    return (EPOCH + timedelta(days=day)).strftime(FORMAT)


def simulate(seed, rate, scenario):
    rng = random.Random(seed)
    pulls, day = [], 0.0
    while (day := day + rng.expovariate(rate / 7)) < 391:
        # Always draw all variables so arrivals and pre-change histories are paired.
        answer, decision, quick = rng.random(), rng.random(), rng.random()
        reply = day + rng.expovariate(1 / 3)
        done, fast = reply + rng.expovariate(1 / 6), day + rng.random()
        changed = day >= SHIFT
        answered = answer < 0.8 and not (changed and scenario == "answer_stop")
        merged = closed = None
        kind = "comment"
        if quick < (
            0.8
            if changed and scenario == "rejection_spike"
            else 0.15
            if scenario == "steady_fast_closes"
            else 0.03
        ):
            if not (changed and scenario == "answer_stop"):
                answered, reply, closed, kind = True, fast, fast, "close"
        elif answered:
            if decision < 0.6 and not (changed and scenario == "merge_stop"):
                merged = closed = done
            elif 0.6 <= decision < 0.85:
                closed = done
        number = len(pulls) + 1
        pulls.append(
            PullRequest(
                number,
                str(number),
                False,
                stamp(day),
                stamp(merged) if merged else None,
                stamp(closed) if closed else None,
                False,
                "NONE",
                None,
                (Response(stamp(reply), "m", kind, True),) if answered else (),
                True,
            )
        )
    return pulls


def variants(pulls, start, end):
    # A watch never suppresses an escalation. Filtering the stream therefore
    # recovers exactly the original two measures and their episode boundaries.
    all_signals = replay(pulls, start, end, include_watch=True)
    alerts = [s for s in all_signals if s.severity == "alert"]
    return {
        "original": [s for s in alerts if s.measure in ("answered", "merged")],
        "alert": alerts,
        "watch_or_alert": all_signals,
    }


def latency(signals, scenario):
    targets = {
        "answer_stop": {("answered", "fell")},
        "merge_stop": {("merged", "fell")},
        "rejection_spike": {("merged", "fell"), ("closed_unmerged_24h", "rose")},
    }
    for signal in signals:
        day = (parse_utc(signal.seen_at) - EPOCH).days
        if day >= SHIFT and (signal.measure, signal.direction) in targets[scenario]:
            return day - SHIFT
    return None


def simulate_runs(runs):
    rows = []
    for rate in (1.5, 3, 6):
        for scenario in SCENARIOS:
            null = scenario.startswith("steady")
            scores = defaultdict(list)
            for i in range(runs):
                # Vary the weekday of onset relative to a weekly check.
                first = (208 if null else SHIFT - 14) + i % 7
                end = first + 175 if null else SHIFT + 60
                pulls = simulate(173000 + i, rate, scenario)
                for tier, signals in variants(pulls, stamp(first), stamp(end)).items():
                    scores[tier].append(len(signals) if null else latency(signals, scenario))
            for tier, values in scores.items():
                if null:
                    result = dict(
                        false_positive_rate=sum(bool(x) for x in values) / runs,
                        episodes_per_half_year=sum(values) / runs,
                    )
                else:
                    hits = [x for x in values if x is not None]
                    result = dict(
                        within_30=sum(x <= 30 for x in hits) / runs,
                        within_60=len(hits) / runs,
                        median_days_if_detected=median(hits) if hits else None,
                    )
                rows.append(dict(rate=rate, scenario=scenario, tier=tier, **result))
    return rows


def real_replay(home):
    repos = stored(home)
    result = {}
    for name, pulls in repos.items():
        tiers = variants(pulls, START, END)
        result[name] = dict(
            pulls=len(pulls),
            newcomers=sum(bool(p.first_by_author and not p.author_is_bot) for p in pulls),
            episodes={key: len(signals) for key, signals in tiers.items()},
            signals=[asdict(s) for s in tiers["watch_or_alert"]],
        )
    diagnosis = reproduce(repos[TARGET])
    for tier, signals in variants(repos[TARGET], START, END).items():
        diagnosis[tier] = next(
            (
                (parse_utc(s.seen_at) - parse_utc(CHANGE)).days
                for s in signals
                if s.direction == "fell" and s.seen_at >= CHANGE
            ),
            None,
        )
    return result, diagnosis


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--runs", type=int, default=200)
    args = parser.parse_args()
    real, diagnosis = real_replay(args.home)
    result = dict(runs=args.runs, synthetic=simulate_runs(args.runs), real=real, lfortran=diagnosis)
    (OUT / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
