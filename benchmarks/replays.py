"""Competitors' participation forecasts, replayed for past years on the same frozen history as Trackr.

C1  anandkaranubc/git-into-gsoc 0.30.0 (MIT): order of last year's organisations from its published formula
C2a ChetanDevv06/gsoc-2027-org-predictor 1b3e8f3 (MIT): its model with its own window, history from 2016
    and training targets from 2020. Possible for targets from 2021
C2b the same model given everything Trackr has: history from 2009 and every earlier target. Categories and
    technologies do not exist before 2016 and are passed as missing, not as "none"
C3  starDust1703/Orglytics b20139b (no licence): balanced logistic regression on four yearly flags
C4  hemant-rgb/gsoc-2027-radar f018732 (MIT): order from its point rule, without the part that scores the
    author's own technology stack, for the organisations it lists: at least three of the last five years, and
    one of the last two. C4x is the same order for every organisation of last year
C5  AmrendraTheCoder/orgscout 9fb11be (MIT): order from its "reliability" part, the only part about returning,
    for every organisation of the last five years
C6  bhanu2006-24/GSOC-planner c249c4b (no licence file): the four percentages it shows, with its three
    hard-coded years moved to the three years before the target

Written from the audits and from reading the methods. C2 follows the feature definitions of the MIT-licensed
build_features.py and train_model.py by ChetanDevv06. Two changes keep it honest and can only help it:
technology, topic and category features come from the latest record known at the time instead of today's,
and organisations are linked by Trackr's identity map.

C2 needs scikit-learn: uv run --with scikit-learn==1.10.0 python benchmarks/run_forecast.py
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from gsoc_trackr.forecast.history import History, read_history, rows_at
from gsoc_trackr.forecast.linear import fit_logistic, sigmoid
from gsoc_trackr.forecast.models import Forecast, YearForecast
from gsoc_trackr.store import AsOfView

READINESS = 0.5
FIRST_YEAR = 2009
FIRST_YEAR_WITH_PROJECTS = 2016  # project counts, categories and technologies are missing before
WINDOW = 5


@dataclass(frozen=True, slots=True)
class Record:
    """What a view knows about one organisation in one year."""

    category: str
    tech: frozenset[str]
    topics: frozenset[str]


@dataclass(frozen=True, slots=True)
class Known:
    history: History
    records: Mapping[str, Mapping[int, Record]]


def read(view: AsOfView) -> Known:
    records: dict[str, dict[int, Record]] = {}
    for row in view.select("participated"):
        value = row.value
        records.setdefault(row.subject, {})[value["year"]] = Record(
            (value.get("categories") or ["Unknown"])[0],
            frozenset(t.lower().strip() for t in value.get("tech_tags", ())),
            frozenset(t.lower().strip() for t in value.get("topic_tags", ())),
        )
    return Known(read_history(view), records)


# C1, C4 and C5 give an order. The order is what they are judged by. A logistic fit on earlier transitions
# turns it into a probability as well, so that a Brier score can be shown next to it.

Years = tuple[int, ...]
Score = Callable[[Years, Mapping[int, int], int], float]
Listed = Callable[[Years, int], bool]


def _window(origin: int) -> range:
    return range(max(FIRST_YEAR, origin - WINDOW + 1), origin + 1)


def c1_score(years: Years, projects: Mapping[int, int], origin: int) -> float:
    window = _window(origin)
    continuity = sum(year in years for year in window) / len(window)
    capacity = min(1.0, math.log2(1 + projects.get(origin, 0)) / math.log2(26))
    return 0.4 * continuity + 0.3 * capacity + 0.3 * READINESS


def c4_score(years: Years, projects: Mapping[int, int], origin: int) -> float:
    past = [y for y in years if y <= origin]
    recency = (
        20 * (origin in past) + 15 * (origin - 1 in past) + 10 * (origin - 2 in past) + 5 * (len(past) >= 5)
    )
    counts = [n for y, n in projects.items() if y <= origin]
    intake = min(sum(counts) / len(counts) / 10 * 35, 35) if counts else 0.0
    return min(recency, 45) + intake


def c5_score(years: Years, projects: Mapping[int, int], origin: int) -> float:
    window = _window(origin)
    weights = range(1, len(window) + 1)
    return sum(w for w, year in zip(weights, window, strict=True) if year in years) / sum(weights)


def _took_part_last(years: Years, origin: int) -> bool:
    return origin in years


def _c4_lists(years: Years, origin: int) -> bool:
    return sum(year in years for year in _window(origin)) >= 3 and bool({origin, origin - 1} & set(years))


def _in_window(years: Years, origin: int) -> bool:
    return bool(set(_window(origin)) & set(years))


def _ordered(name: str, score: Score, listed: Listed, first_origin: int):
    """``first_origin`` is the first year with every input of the score. Earlier years teach nothing."""

    def scores(history: History, origin: int) -> dict[str, float]:
        return {
            o.org: score(o.years, o.projects, origin) for o in history.orgs if listed(o.until(origin), origin)
        }

    def forecast(known: Known, target: int) -> YearForecast:
        history, origin = known.history, target - 1
        rows, outcomes = [], []
        for past in range(first_origin, origin):
            came_back = history.attended(past + 1)
            for org, value in scores(history, past).items():
                rows.append((value,))
                outcomes.append(int(org in came_back))
        now = scores(history, origin)
        fit = fit_logistic(rows, outcomes, penalty=1.0) if rows else None
        chances = {org: sigmoid(fit.linear((v,))[0]) if fit else 0.5 for org, v in now.items()}
        settings = {"order": now, "has_probabilities": fit is not None}
        return _result(name, target, history, chances, settings)

    return forecast


def _result(
    name: str,
    target: int,
    history: History,
    chances: Mapping[str, float],
    settings: Mapping[str, object] | None = None,
) -> YearForecast:
    stratum = {r.org: r.stratum for r in rows_at(history, target - 1)}
    made = tuple(Forecast(org, stratum[org], p, p, p) for org, p in sorted(chances.items()))
    return YearForecast(name, target, history.as_of, made, settings or {})


# C3


def c3(known: Known, target: int) -> YearForecast:
    """Fitted on the one transition before the target. The universe is every organisation of the last five
    years, which includes those known only from taking part in the year being predicted. That is its method."""
    attended = {o.org: set(o.years) for o in known.history.orgs}

    def flags(org: str, newest: int) -> tuple[float, ...]:
        return tuple(float(newest - back in attended[org]) for back in range(4))

    window = range(target - 5, target)
    universe = [org for org, years in attended.items() if years & set(window)]
    outcomes = [int(target - 1 in attended[org]) for org in universe]
    positives = sum(outcomes)
    share = {1: len(outcomes) / (2 * positives), 0: len(outcomes) / (2 * (len(outcomes) - positives))}
    fit = fit_logistic(
        [flags(org, target - 2) for org in universe],
        outcomes,
        penalty=1.0,
        weights=[share[y] for y in outcomes],
        weighted_scale=False,  # its scaler does not know the class weights
    )
    chances = {org: sigmoid(fit.linear(flags(org, target - 1))[0]) for org in universe}
    return _result("C3", target, known.history, chances)


# C6


def c6(known: Known, target: int) -> YearForecast:
    shown = {0: 0.25, 1: 0.50, 2: 0.75, 3: 0.95}
    chances = {
        org.org: shown[len(set(org.years) & {target - 1, target - 2, target - 3})]
        for org in known.history.orgs
    }
    return _result("C6", target, known.history, chances)


# C2


def _snapshot(known: Known, target: int, first: int) -> dict[str, list[float | str]]:
    rows: dict[str, list[float | str]] = {}
    for org in known.history.orgs:
        years = {y for y in org.years if first <= y < target}
        if not years:
            continue
        last = max(years)
        streak = 0
        while last - streak in years:
            streak += 1
        previous = int(last == target - 1)
        record = known.records[org.org][last]
        words = record.tech | record.topics
        described: list[float | str] = [
            record.category,
            len(record.tech),
            len(record.topics),
            int("python" in record.tech),
            int(bool(record.tech & {"javascript", "typescript"})),
            int(bool(record.tech & {"c", "c++"})),
            int(any(k in w for w in words for k in ("machine learning", "deep learning", "ai"))),
        ]
        rows[org.org] = [
            *(described if last >= FIRST_YEAR_WITH_PROJECTS else [math.nan] * len(described)),
            len(years),
            len(years) / (target - first),
            previous,
            target - 1 - last,
            streak,
            streak if previous else 0,
            len(years & {target - 1, target - 2}),
            len(years & {target - 1, target - 2, target - 3}),
        ]
    return rows


def _c2(name: str, first_history: int, first_target: int):
    def forecast(known: Known, target: int) -> YearForecast:
        import numpy as np
        from sklearn.ensemble import HistGradientBoostingClassifier

        if target <= first_target:
            raise ValueError(f"{name} has no training target before {target}")
        rows, outcomes = [], []
        for past in range(first_target, target):
            came = known.history.attended(past)
            for org, features in _snapshot(known, past, first_history).items():
                rows.append(features)
                outcomes.append(int(org in came))
        ahead = _snapshot(known, target, first_history)
        named = {r[0] for r in [*rows, *ahead.values()] if isinstance(r[0], str)}
        codes = {c: float(i) for i, c in enumerate(sorted(named))}

        def coded(row: list[float | str]) -> list[float]:
            return [codes[row[0]] if isinstance(row[0], str) else math.nan, *map(float, row[1:])]

        model = HistGradientBoostingClassifier(
            max_iter=200, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=20, random_state=42,
            categorical_features=[0],
        )  # fmt: skip
        model.fit(np.array([coded(r) for r in rows]), np.array(outcomes))
        chances = model.predict_proba(np.array([coded(r) for r in ahead.values()]))[:, 1]
        return _result(name, target, known.history, dict(zip(ahead, map(float, chances), strict=True)))

    return forecast


REPLAYS: dict[str, tuple[Callable[[Known, int], YearForecast], int]] = {
    # name -> (forecaster, first target year it can be run for)
    "C1": (_ordered("C1", c1_score, _took_part_last, FIRST_YEAR_WITH_PROJECTS), 2017),
    "C2a": (_c2("C2a", 2016, 2020), 2021),
    "C2b": (_c2("C2b", FIRST_YEAR, 2010), 2017),
    "C3": (c3, 2017),
    "C4": (_ordered("C4", c4_score, _c4_lists, FIRST_YEAR_WITH_PROJECTS), 2017),
    "C4x": (_ordered("C4x", c4_score, _took_part_last, FIRST_YEAR_WITH_PROJECTS), 2017),
    "C5": (_ordered("C5", c5_score, _in_window, FIRST_YEAR), 2017),
    "C6": (c6, 2017),
}
