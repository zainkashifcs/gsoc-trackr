"""Rolling-origin backtest. Forecasts see an AsOfView; only the scorer sees outcomes."""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from statistics import fmean

from gsoc_trackr.forecast.history import DORMANT, INCUMBENT, History, read_history
from gsoc_trackr.forecast.metrics import (
    auc,
    brier,
    calibration_line,
    expected_calibration_error,
    log_loss,
    paired_difference,
    reliability,
)
from gsoc_trackr.forecast.models import MODELS, YearForecast
from gsoc_trackr.store import AsOfView

TARGET_YEARS = tuple(range(2017, 2027))
HOLD_OUT = tuple(range(2022, 2027))


@dataclass(frozen=True, slots=True)
class ScoredYear:
    model: str
    target_year: int
    stratum: str
    n: int
    positives: int
    brier: float
    log_loss: float
    auc: float | None


def outcomes_for(view: AsOfView, year: int) -> frozenset[str]:
    """Who took part in ``year``. Call this with a view dated after that year's announcement."""
    found = frozenset(r.subject for r in view.select("participated") if r.value["year"] == year)
    if not found:
        raise ValueError(f"no outcomes for {year} at {view.as_of}")
    return found


def _forecast(job: tuple[str, int, History]) -> YearForecast:
    name, target, history = job
    return MODELS[name](history, target)


def run_models(
    views: Mapping[int, AsOfView], names: Iterable[str] = tuple(MODELS), spread: Callable = map
) -> dict[tuple[str, int], YearForecast]:
    """``views`` holds one view per target year, each ending before that year.

    ``spread`` is ``map`` or the ``map`` of a process pool.
    """
    histories = {target: read_history(view) for target, view in views.items()}
    jobs = [(name, target, history) for target, history in histories.items() for name in names]
    return {job[:2]: made for job, made in zip(jobs, spread(_forecast, jobs), strict=True)}


def compare_years(models: Mapping[str, Mapping], model: str, years: Collection[int]) -> dict:
    """Mean yearly Brier scores and paired differences over some of the years in a summary."""
    scores = {
        name: [row["brier"] for row in found["yearly"] if row["year"] in years]
        for name, found in models.items()
    }
    return {
        "years": list(years),
        "brier": {name: fmean(values) for name, values in scores.items()},
        "comparisons": {
            name: paired_difference(scores[model], values) for name, values in scores.items() if name != model
        },
    }


def score_year(forecast: YearForecast, took_part: frozenset[str]) -> list[ScoredYear]:
    scored = []
    for stratum in (INCUMBENT, DORMANT, "all"):
        chosen = [f for f in forecast.forecasts if stratum in (f.stratum, "all")]
        if not chosen:
            continue
        p = [f.probability for f in chosen]
        y = [int(f.org in took_part) for f in chosen]
        scored.append(
            ScoredYear(
                forecast.model,
                forecast.target_year,
                stratum,
                len(y),
                sum(y),
                brier(p, y),
                log_loss(p, y),
                auc(p, y),
            )
        )
    return scored


def summarise(
    forecasts: Mapping[tuple[str, int], YearForecast],
    outcomes: Mapping[int, frozenset[str]],
    model: str,
    baselines: Iterable[str],
) -> dict:
    """Every number the report needs, as plain data."""
    names = [*baselines, model]
    years = sorted({year for _, year in forecasts})
    scored = {
        (name, s.stratum, year): s
        for name in names
        for year in years
        for s in score_year(forecasts[(name, year)], outcomes[year])
    }
    summary: dict = {"years": years, "strata": {}, "coverage": {}}
    for stratum in (INCUMBENT, DORMANT, "all"):
        table = {}
        for name in names:
            rows = [scored[(name, stratum, year)] for year in years]
            p, y = _pooled(forecasts, outcomes, name, stratum, years)
            bins = reliability(p, y)
            intercept, slope = calibration_line(p, y) if len(set(p)) > 2 else (None, None)
            aucs = [r.auc for r in rows if r.auc is not None]
            table[name] = {
                "brier": fmean(r.brier for r in rows),
                "log_loss": fmean(r.log_loss for r in rows),
                "auc": fmean(aucs) if aucs else None,
                "ece": expected_calibration_error(bins),
                "calibration_intercept": intercept,
                "calibration_slope": slope,
                "reliability": bins,
                "yearly": [
                    {"year": r.target_year, "n": r.n, "positives": r.positives, "brier": r.brier,
                     "log_loss": r.log_loss, "auc": r.auc}
                    for r in rows
                ],
            }  # fmt: skip
        comparisons = {
            metric: {
                name: paired_difference(
                    [getattr(scored[(model, stratum, year)], metric) for year in years],
                    [getattr(scored[(name, stratum, year)], metric) for year in years],
                )
                for name in names
                if name != model
            }
            for metric in ("brier", "log_loss")
        }
        summary["strata"][stratum] = {"models": table, "comparisons": comparisons}
    for year in years:
        candidates = {f.org for f in forecasts[(model, year)].forecasts}
        known = len(outcomes[year] & candidates)
        summary["coverage"][year] = {
            "accepted": len(outcomes[year]),
            "were_candidates": known,
            "first_timers": len(outcomes[year]) - known,
        }
    return summary


def _pooled(forecasts, outcomes, name, stratum, years) -> tuple[list[float], list[int]]:
    pairs = [
        (f.probability, int(f.org in outcomes[year]))
        for year in years
        for f in forecasts[(name, year)].forecasts
        if stratum in (f.stratum, "all")
    ]
    return [p for p, _ in pairs], [y for _, y in pairs]
