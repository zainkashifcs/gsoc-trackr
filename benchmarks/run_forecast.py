"""Run the participation backtest of PROTOCOL.md section 3 and the theme backtest of section 5.

    uv run --with scikit-learn==1.10.0 python benchmarks/run_forecast.py --cache CACHE.sqlite [--themes]

Reads the official archive through the read-only client, imports it into stores in memory, and writes one
dated result file and one ledger line. It refuses to run if a frozen file has changed without an amendment.
Nothing is ever overwritten. Each run holds three evaluations: the headline one, and two without the
hand-made identity links, scored with and without those links.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from statistics import fmean
from typing import Any

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))

import ledger  # noqa: E402
import replays  # noqa: E402

from gsoc_trackr.forecast.backtest import (  # noqa: E402
    HOLD_OUT,
    TARGET_YEARS,
    ScoredYear,
    compare_years,
    outcomes_for,
    run_models,
    score_year,
    summarise,
)
from gsoc_trackr.forecast.history import DORMANT, INCUMBENT, read_history  # noqa: E402
from gsoc_trackr.forecast.metrics import auc, meets_claim_rule, paired_difference  # noqa: E402
from gsoc_trackr.forecast.models import (  # noqa: E402
    TRACKR,
    TRACKR_V1,
    YearForecast,
    first_timer_count,
    retention_interval,
)
from gsoc_trackr.forecast.past import Past, past_before  # noqa: E402
from gsoc_trackr.forecast.themes import (  # noqa: E402
    FIRST_THEME_TARGET,
    THEME_MODELS,
    outcome_in,
    read_themes,
    score_themes,
)
from gsoc_trackr.net import Client  # noqa: E402
from gsoc_trackr.net.cache import ResponseCache  # noqa: E402
from gsoc_trackr.sources.archive import (  # noqa: E402
    ArchiveYear,
    archived_years,
    fetch_year,
    load_overrides,
)
from gsoc_trackr.store import AsOfView  # noqa: E402

BASELINES = ("B0", "B1", "B2", "B3")
EARLIER = (TRACKR_V1,)  # stays in every report
EVERYBODY = (INCUMBENT, DORMANT, "all")
# Tools that also say something about organisations that were away last year.
STRATA = dict.fromkeys(("C2a", "C2b", "C3", "C4", "C5", "C6"), EVERYBODY)
MINIMUM_AUC_GAIN = 0.01
Archive = Mapping[int, Past]


def real_years(cache: Path) -> list[ArchiveYear]:
    client = Client(ResponseCache(str(cache)))
    return [fetch_year(client, year) for year in archived_years()]


def views(archive: Archive) -> dict[int, AsOfView]:
    return {year: past.view for year, past in archive.items()}


def outcomes_of(archive: Archive) -> dict[int, frozenset[str]]:
    return {
        year: frozenset(map(past.name_here, outcomes_for(past.truth, year))) for year, past in archive.items()
    }


def replay_all(archive: Archive, names: Iterable[str]) -> dict[tuple[str, int], YearForecast]:
    made = {}
    for target, view in views(archive).items():
        known = replays.read(view)
        for name in names:
            forecaster, first = replays.REPLAYS[name]
            if target >= first:
                made[(name, target)] = forecaster(known, target)
    return made


def compare(
    trackr: Mapping[int, YearForecast],
    other: Mapping[int, YearForecast],
    outcomes: Mapping[int, frozenset[str]],
    strata: Iterable[str],
) -> dict[str, Any]:
    """Trackr against one tool on the same organisations, over the years the tool can be run for.

    A tool that states probabilities is judged by Brier score. A tool that only gives an order is judged
    by the area under the ROC curve of that order.
    """
    only_orders = any("order" in f.settings for f in other.values())
    result = {}
    for stratum in strata:
        rows, covered = [], []
        for year in sorted(trackr.keys() & other.keys()):
            orgs = {f.org for f in other[year].forecasts}
            wanted = [f for f in trackr[year].forecasts if stratum in (f.stratum, "all")]
            covered.append(sum(f.org in orgs for f in wanted) / len(wanted))
            ours = _score(trackr[year], orgs, stratum, outcomes[year])
            theirs = _score(other[year], orgs, stratum, outcomes[year])
            if ours and theirs:
                rows.append((year, ours, theirs))
        if not rows:
            result[stratum] = {"share_of_organisations_covered": covered, "years": []}
            continue
        result[stratum] = {
            "years": [year for year, *_ in rows],
            "share_of_organisations_covered": covered,
            "judged_by": "auc" if only_orders else "brier",
            "yearly": [{"year": y, "radar": asdict(a), "other": asdict(b)} for y, a, b in rows],
            **_versus(rows, {y for y, *_ in rows if other[y].settings.get("has_probabilities", True)}),
        }
        found = result[stratum]
        if only_orders:
            gap = found["auc_difference"]
            found["claim_rule_met"] = gap["high"] < 0 and gap["mean"] <= -MINIMUM_AUC_GAIN
            found["worse_by_the_same_rule"] = gap["low"] > 0 and gap["mean"] >= MINIMUM_AUC_GAIN
        else:
            gap = found["brier_difference"]
            found["claim_rule_met"] = meets_claim_rule(gap)
            found["worse_by_the_same_rule"] = gap["low"] > 0 and gap["relative"] >= 0.02
    return result


def _versus(rows: list[tuple[int, ScoredYear, ScoredYear]], with_chances: set[int]) -> dict[str, Any]:
    ranked = [(a, b) for _, a, b in rows if a.auc is not None and b.auc is not None]
    judged = [(a, b) for y, a, b in rows if y in with_chances]
    return {
        # Signs are turned so that, as with Brier, a negative difference favours Trackr.
        "auc": {"radar": fmean(a.auc for a, _ in ranked), "other": fmean(b.auc for _, b in ranked)},
        "auc_difference": paired_difference([-a.auc for a, _ in ranked], [-b.auc for _, b in ranked]),
        **(
            {
                "brier": {
                    "radar": fmean(a.brier for a, _ in judged),
                    "other": fmean(b.brier for _, b in judged),
                },
                "log_loss": {
                    "radar": fmean(a.log_loss for a, _ in judged),
                    "other": fmean(b.log_loss for _, b in judged),
                },
                "brier_difference": paired_difference(
                    [a.brier for a, _ in judged], [b.brier for _, b in judged]
                ),
            }
            if judged
            else {}
        ),
    }


def _score(
    forecast: YearForecast, orgs: set[str], stratum: str, took_part: frozenset[str]
) -> ScoredYear | None:
    kept = replace(forecast, forecasts=tuple(f for f in forecast.forecasts if f.org in orgs))
    scored = next((s for s in score_year(kept, took_part) if s.stratum == stratum), None)
    order = forecast.settings.get("order")
    if scored is None or order is None:
        return scored
    chosen = [f.org for f in kept.forecasts if stratum in (f.stratum, "all")]
    return replace(scored, auc=auc([order[org] for org in chosen], [int(o in took_part) for o in chosen]))


def evaluate(archive: Archive, tools: Iterable[str], spread: Callable = map) -> dict[str, Any]:
    targets, tools = tuple(archive), tuple(tools)
    outcomes = outcomes_of(archive)
    forecasts = run_models(views(archive), (*BASELINES, *EARLIER, TRACKR), spread)
    summary = summarise(forecasts, outcomes, TRACKR, (*BASELINES, *EARLIER))
    for stratum in summary["strata"].values():
        for row in stratum["comparisons"]["brier"].values():
            row["claim_rule_met"] = meets_claim_rule(row)
    held_out = [year for year in targets if year in HOLD_OUT]
    summary["hold_out"] = {
        stratum: compare_years(rows["models"], TRACKR, held_out)
        for stratum, rows in summary["strata"].items()
        if held_out
    }
    trackr = {year: forecasts[(TRACKR, year)] for year in targets}
    replayed = replay_all(archive, tools)
    summary["tools"] = {
        name: compare(
            trackr,
            {y: f for (n, y), f in replayed.items() if n == name},
            outcomes,
            STRATA.get(name, (INCUMBENT,)),
        )
        for name in tools
    }
    summary["settings"] = {year: dict(made.settings) for year, made in trackr.items()}
    histories = {year: read_history(view) for year, view in views(archive).items()}
    summary["retention_range"] = [
        _inside(
            year, _returned(trackr[year], outcomes[year]), retention_interval(histories[year], trackr[year])
        )
        for year in targets
    ]
    summary["first_timers"] = [
        _inside(year, summary["coverage"][year]["first_timers"], first_timer_count(histories[year]))
        for year in targets
    ]
    return summary


def _returned(forecast: YearForecast, took_part: frozenset[str]) -> float:
    return fmean(f.org in took_part for f in forecast.forecasts if f.stratum == INCUMBENT)


def _inside(year: int, truth: float, expected: tuple[float, float, float]) -> dict[str, Any]:
    mean, low, high = expected
    return {
        "year": year,
        "truth": truth,
        "mean": mean,
        "low": low,
        "high": high,
        "inside": low <= truth <= high,
    }


def evaluate_themes(archive: Archive) -> dict[str, Any]:
    targets = tuple(archive)
    known = {t: read_themes(past.view) for t, past in archive.items()}
    outcomes = {t: outcome_in(read_themes(past.truth), t, past.name_here) for t, past in archive.items()}
    scored = {
        name: [score_themes(model(known[t], t), outcomes[t]) for t in targets]
        for name, model in THEME_MODELS.items()
    }
    ours = scored["themes-v1"]
    comparisons = {}
    for name, rows in scored.items():
        if name != "themes-v1":
            difference = paired_difference([r["brier"] for r in ours], [r["brier"] for r in rows])
            recall = paired_difference([-r["recall_top5"] for r in ours], [-r["recall_top5"] for r in rows])
            comparisons[name] = {
                **difference,
                "claim_rule_met": meets_claim_rule(difference),
                "recall_top5_difference": recall,
            }
    means = {
        name: {m: fmean(r[m] for r in rows) for m in ("brier", "recall_top5")}
        for name, rows in scored.items()
    }
    return {"targets": targets, "means": means, "yearly": scored, "comparisons": comparisons}


def three_ways(
    years: list[ArchiveYear], targets: Iterable[int], score: Callable[[Archive, bool], dict[str, Any]]
) -> dict[str, Any]:
    """The headline evaluation, and what is left of it if no link between names had been made by hand."""
    targets, links = tuple(targets), load_overrides()

    def archive(used: Mapping[str, Any], scoring: Mapping[str, Any]) -> Archive:
        return {t: past_before(t, years, used, scoring) for t in targets}

    return {
        **score(archive(links, links), True),
        "without_hand_made_links": {
            "scored_with_them": score(archive({}, links), False),
            "scored_without_them": score(archive({}, {}), False),
        },
    }


def looks_before() -> int:
    """How many forecast runs have already used the hold-out years."""
    return sum(
        r["kind"] == "forecast" and bool(set(r.get("targets", ())) & set(HOLD_OUT))
        for r in ledger.past_runs()
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache", type=Path, required=True, help="response cache with the archive pages")
    parser.add_argument("--themes", action="store_true", help="run section 5 instead of section 3")
    parser.add_argument("--note", default="", help="why this run was made")
    options = parser.parse_args()
    ledger.refuse_unless_frozen()
    started, years = time.monotonic(), real_years(options.cache)
    if options.themes:
        kind, targets = "themes", range(FIRST_THEME_TARGET, TARGET_YEARS[-1] + 1)
        body = three_ways(years, targets, lambda archive, _: evaluate_themes(archive))
    else:
        kind, targets = "forecast", TARGET_YEARS
        with ProcessPoolExecutor() as pool:
            body = three_ways(
                years,
                targets,
                lambda archive, full: evaluate(archive, replays.REPLAYS if full else (), pool.map),
            )
    path = ledger.record(
        kind, body, note=options.note, seconds=time.monotonic() - started,
        targets=list(targets), hold_out_looks_before=looks_before(),
    )  # fmt: skip
    sys.stdout.write(f"{path}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
