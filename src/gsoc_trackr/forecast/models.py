"""Forecasters. Each takes a History, which was read from an AsOfView, and a target year."""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from itertools import product
from operator import mul
from statistics import fmean, stdev

from gsoc_trackr.forecast.history import (
    DORMANT,
    DORMANT_FEATURES,
    INCUMBENT,
    INCUMBENT_FEATURES,
    History,
    Row,
    rows_at,
)
from gsoc_trackr.forecast.linear import LogisticFit, fit_logistic, shake, sigmoid
from gsoc_trackr.forecast.metrics import log_loss

Z80 = 1.2815515655446004
T80_FOUR_DF = 1.533
FIRST_SELECTION_YEAR = 2013
PENALTIES = (0.3, 1.0, 3.0, 10.0, 30.0)
HALF_LIVES = (3.0, 6.0, 12.0, math.inf)
# Used until there are enough earlier forecasts to estimate the year effect.
DEFAULT_YEAR_SD = 0.3


@dataclass(frozen=True, slots=True)
class Forecast:
    org: str
    stratum: str
    probability: float
    low: float
    high: float


@dataclass(frozen=True, slots=True)
class YearForecast:
    model: str
    target_year: int
    as_of: str
    forecasts: tuple[Forecast, ...]
    settings: Mapping[str, object]


Model = Callable[[History, int], YearForecast]


def _check(history: History, target: int) -> int:
    if history.last_year != target - 1:
        raise ValueError(f"history ends in {history.last_year}; a {target} forecast needs {target - 1}")
    return target - 1


def _training(history: History, stratum: str, before: int) -> tuple[list[Row], list[int]]:
    """Rows and outcomes for every transition whose outcome year is at most ``before``."""
    rows, outcomes = [], []
    for origin in range(history.first_year, before):
        came_back = history.attended(origin + 1)
        for row in rows_at(history, origin):
            if row.stratum == stratum:
                rows.append(row)
                outcomes.append(int(row.org in came_back))
    return rows, outcomes


def _point(row: Row, p: float) -> Forecast:
    return Forecast(row.org, row.stratum, p, p, p)


# Baselines


def persistence(history: History, target: int) -> YearForecast:
    origin = _check(history, target)
    forecasts = tuple(_point(r, 0.99 if r.stratum == INCUMBENT else 0.01) for r in rows_at(history, origin))
    return YearForecast("B0", target, history.as_of, forecasts, {})


def _base_rates(history: History, origin: int) -> dict[str, float]:
    rates = {}
    for stratum in (INCUMBENT, DORMANT):
        _, outcomes = _training(history, stratum, origin)
        rates[stratum] = (sum(outcomes) + 1) / (len(outcomes) + 2)
    return rates


def state_base_rate(history: History, target: int) -> YearForecast:
    origin = _check(history, target)
    rates = _base_rates(history, origin)
    forecasts = tuple(_point(r, rates[r.stratum]) for r in rows_at(history, origin))
    return YearForecast("B1", target, history.as_of, forecasts, {"rates": rates})


def _bucket(row: Row) -> tuple[str, int]:
    if row.stratum == INCUMBENT:
        return INCUMBENT, min(row.streak, 6)
    return DORMANT, min(row.years_absent, 5)


def smoothed_streak(history: History, target: int, strength: float = 10.0) -> YearForecast:
    origin = _check(history, target)
    prior = _base_rates(history, origin)
    counts: dict[tuple[str, int], list[int]] = {}
    for stratum in (INCUMBENT, DORMANT):
        for row, outcome in zip(*_training(history, stratum, origin), strict=True):
            counts.setdefault(_bucket(row), []).append(outcome)

    def rate(row: Row) -> float:
        seen = counts.get(_bucket(row), [])
        return (sum(seen) + strength * prior[row.stratum]) / (len(seen) + strength)

    forecasts = tuple(_point(r, rate(r)) for r in rows_at(history, origin))
    return YearForecast("B2", target, history.as_of, forecasts, {"strength": strength})


def small_logistic(history: History, target: int) -> YearForecast:
    origin = _check(history, target)

    def features(row: Row) -> tuple[float, ...]:
        return float(row.stratum == INCUMBENT), math.log1p(row.streak), math.log1p(row.total_years)

    rows, outcomes = [], []
    for stratum in (INCUMBENT, DORMANT):
        more_rows, more_outcomes = _training(history, stratum, origin)
        rows, outcomes = [*rows, *map(features, more_rows)], [*outcomes, *more_outcomes]
    fit = fit_logistic(rows, outcomes, penalty=1.0)
    forecasts = tuple(_point(r, sigmoid(fit.linear(features(r))[0])) for r in rows_at(history, origin))
    return YearForecast("B3", target, history.as_of, forecasts, {"beta": fit.beta})


# Trackr v1, as registered in benchmarks/PROTOCOL.md section 3. The label is v1.1 since the first run, whose
# year effect was computed by a method that could run away. See benchmarks/AMENDMENTS.md.
TRACKR_V1 = "radar-v1.1"
# Fewer features and fixed settings, designed on target years up to 2021 only. Registered in amendment 2.
TRACKR_V2 = "radar-v2"
TRACKR = TRACKR_V2
FEATURES = {INCUMBENT: INCUMBENT_FEATURES, DORMANT: DORMANT_FEATURES}


@dataclass(frozen=True, slots=True)
class _Setting:
    penalty: float
    half_life: float
    features: tuple[str, ...] = ()  # none named means all


V2_SETTINGS = {
    INCUMBENT: _Setting(10.0, math.inf, ("log_total_years", "log_projects")),
    DORMANT: _Setting(10.0, 3.0, ("log_years_absent", "log_total_years", "log_last_projects")),
}


def _used(row: Row, setting: _Setting) -> tuple[float | None, ...]:
    if not setting.features:
        return row.features
    known = dict(zip(FEATURES[row.stratum], row.features, strict=True))
    return tuple(known[name] for name in setting.features)


def _fit(history: History, stratum: str, origin: int, setting: _Setting) -> LogisticFit:
    rows, outcomes = _training(history, stratum, origin)
    weights = [
        1.0 if math.isinf(setting.half_life) else 0.5 ** ((origin - 1 - r.origin) / setting.half_life)
        for r in rows
    ]
    return fit_logistic([_used(r, setting) for r in rows], outcomes, penalty=setting.penalty, weights=weights)


def _damped(eta: float, variance: float) -> float:
    """Mean of a logistic-normal, by the usual probit approximation."""
    return sigmoid(eta / math.sqrt(1 + math.pi * variance / 8))


@lru_cache(maxsize=4096)
def _one_step(
    history_key: _Key, stratum: str, origin: int, setting: _Setting
) -> tuple[tuple[float, ...], tuple[float, ...], tuple[int, ...]]:
    """Forecast ``origin + 1`` as it would have been made then: log-odds, variances, outcomes."""
    history = history_key.history
    fit = _fit(history, stratum, origin, setting)
    rows = [r for r in rows_at(history, origin) if r.stratum == stratum]
    came_back = history.attended(origin + 1)
    pairs = [fit.linear(_used(r, setting)) for r in rows]
    return (
        tuple(e for e, _ in pairs),
        tuple(v for _, v in pairs),
        tuple(int(r.org in came_back) for r in rows),
    )


class _Key:
    """Hash a history by content and cut-off, so cached work is shared only when it is identical."""

    __slots__ = ("_digest", "history")

    def __init__(self, history: History) -> None:
        self.history = history
        self._digest = (
            history.last_year,
            tuple((o.org, o.years, tuple(sorted(o.projects.items()))) for o in history.orgs),
        )

    def __hash__(self) -> int:
        return hash(self._digest)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Key) and self._digest == other._digest


def _choose(key: _Key, stratum: str, origin: int) -> tuple[_Setting, dict[_Setting, float]]:
    """Pick the setting with the best one-step-ahead record on years already finished."""
    settings = [_Setting(p, h) for p, h in product(PENALTIES, HALF_LIVES)]
    losses = {}
    for setting in settings:
        yearly = []
        for target in range(FIRST_SELECTION_YEAR, origin + 1):
            etas, variances, outcomes = _one_step(key, stratum, target - 1, setting)
            yearly.append(log_loss([_damped(e, v) for e, v in zip(etas, variances, strict=True)], outcomes))
        losses[setting] = fmean(yearly)
    # Ties go to the stronger penalty and the longer memory.
    best = min(settings, key=lambda s: (losses[s], -s.penalty, -s.half_life))
    return best, losses


def _year_shift(etas: Sequence[float], outcomes: Sequence[int]) -> tuple[float, float]:
    """Log-odds shift that would have made one year's total right, and how far the prior shrank it.

    The shift solves ``returned - expected(shift) - shift / 4 = 0``, where the last term is a weak
    N(0, 2^2) prior. The left side falls as the shift grows, so halving a bracket always finds the one
    solution. Newton's method does not: it ran away in years whose forecasts were nearly all certain.
    """
    returned = sum(outcomes)
    low, high = -4.0 * len(etas), 4.0 * len(etas)
    for _ in range(80):
        shift = (low + high) / 2
        if returned - sum(sigmoid(e + shift) for e in etas) - shift / 4 > 0:
            low = shift
        else:
            high = shift
    shift = (low + high) / 2
    ps = [sigmoid(e + shift) for e in etas]
    information = sum(p * (1 - p) for p in ps)
    return shift, information / (information + 0.25)


def _year_sd(key: _Key, stratum: str, origin: int, setting: _Setting) -> float:
    """Spread of whole-year surprises beyond what chance in each organisation explains.

    A shift is the true one plus sampling noise of variance 1/information, both multiplied by the shrinkage k.
    Squared, it is expected to be k^2 (sd^2 + 1/information), and k^2/information = k (1 - k) / 0.25.
    """
    shifts, shrinkage = [], []
    for target in range(FIRST_SELECTION_YEAR, origin + 1):
        etas, _, outcomes = _one_step(key, stratum, target - 1, setting)
        shift, k = _year_shift(etas, outcomes)
        shifts.append(shift)
        shrinkage.append(k)
    if len(shifts) < 3:
        return DEFAULT_YEAR_SD
    surplus = sum(s * s - 4 * k * (1 - k) for s, k in zip(shifts, shrinkage, strict=True))
    return math.sqrt(max(surplus / sum(k * k for k in shrinkage), 0.0))


def _two_models(
    name: str, history: History, target: int, choose: Callable[[_Key, str, int], _Setting], *, damp: bool
) -> YearForecast:
    """One regression per stratum. ``damp`` pulls the probability towards one half for the year effect.

    The range always holds the year effect. Without ``damp`` the probability is that of a usual year.
    """
    origin = _check(history, target)
    key = _Key(history)
    forecasts: list[Forecast] = []
    settings: dict[str, object] = {}
    for stratum in (INCUMBENT, DORMANT):
        rows = [r for r in rows_at(history, origin) if r.stratum == stratum]
        if not rows:
            continue
        chosen = choose(key, stratum, origin)
        year_sd = _year_sd(key, stratum, origin, chosen)
        fit = _fit(history, stratum, origin, chosen)
        for row in rows:
            eta, variance = fit.linear(_used(row, chosen))
            total = variance + year_sd**2
            spread = Z80 * math.sqrt(total)
            centre = _damped(eta, total if damp else variance)
            forecasts.append(Forecast(row.org, stratum, centre, sigmoid(eta - spread), sigmoid(eta + spread)))
        settings[stratum] = {
            "penalty": chosen.penalty,
            "half_life": None if math.isinf(chosen.half_life) else chosen.half_life,
            "year_sd": year_sd,
            "beta": fit.beta,
            **({"features": chosen.features} if chosen.features else {}),
        }
    forecasts.sort(key=lambda f: f.org)
    return YearForecast(name, target, history.as_of, tuple(forecasts), settings)


def trackr_v1(history: History, target: int) -> YearForecast:
    def best(key: _Key, stratum: str, origin: int) -> _Setting:
        return _choose(key, stratum, origin)[0]

    return _two_models(TRACKR_V1, history, target, best, damp=True)


def trackr_v2(history: History, target: int) -> YearForecast:
    return _two_models(TRACKR_V2, history, target, lambda _, stratum, __: V2_SETTINGS[stratum], damp=False)


def retention_interval(
    history: History, forecast: YearForecast, draws: int = 4000
) -> tuple[float, float, float]:
    """Expected share of incumbents returning, with an 80% range, from simulated years.

    Each simulated year has one year effect and one draw of the coefficients, both shared by every
    organisation, and then lets each organisation return or not on its own.
    """
    used = forecast.settings[INCUMBENT]
    origin = _check(history, forecast.target_year)
    setting = _Setting(used["penalty"], used["half_life"] or math.inf, tuple(used.get("features", ())))
    fit = _fit(history, INCUMBENT, origin, setting)
    designs = [fit.design(_used(r, setting)) for r in rows_at(history, origin) if r.stratum == INCUMBENT]
    rng = random.Random(20261225)  # noqa: S311
    shares = []
    for _ in range(draws):
        errors = shake(fit.lower, [rng.gauss(0, 1) for _ in fit.beta])
        beta = [b + e for b, e in zip(fit.beta, errors, strict=True)]
        shift = rng.gauss(0, used["year_sd"])
        returned = sum(rng.random() < sigmoid(shift + sum(map(mul, beta, design))) for design in designs)
        shares.append(returned / len(designs))
    shares.sort()
    expected = fmean(f.probability for f in forecast.forecasts if f.stratum == INCUMBENT)
    return expected, shares[int(0.1 * draws)], shares[int(0.9 * draws) - 1]


def first_timer_count(history: History) -> tuple[float, float, float]:
    """Expected number of organisations never seen before, with an 80% range, from the last five years."""
    debut = [o.years[0] for o in history.orgs]
    counts = [debut.count(year) for year in range(history.last_year - 4, history.last_year + 1)]
    centre, half = fmean(counts), T80_FOUR_DF * stdev(counts) * math.sqrt(1 + 1 / len(counts))
    return centre, max(centre - half, 0.0), centre + half


BASELINES: dict[str, Model] = {
    "B0": persistence,
    "B1": state_base_rate,
    "B2": smoothed_streak,
    "B3": small_logistic,
}
MODELS: dict[str, Model] = {**BASELINES, TRACKR_V1: trackr_v1, TRACKR_V2: trackr_v2}
