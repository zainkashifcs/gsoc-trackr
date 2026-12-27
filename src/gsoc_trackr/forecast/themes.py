"""Which themes an organisation's projects will carry next year. Registered in PROTOCOL.md section 5."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from statistics import fmean

from gsoc_trackr.forecast.linear import fit_logistic, sigmoid
from gsoc_trackr.store import AsOfView

FIRST_THEME_TARGET = 2018


def _plain_part(pattern: str) -> str:
    """The longest plain text that every match contains, or nothing if the pattern is not simple enough."""
    if re.search(r"\\[^b.]|[|()\[\]{}*+^$]", pattern):
        return ""
    certain = re.sub(r"\\b|.\?", "\0", pattern)
    return max(re.findall(r"[a-z0-9 ]+", certain), key=len, default="")


@lru_cache(maxsize=1)
def vocabulary() -> dict[str, tuple[tuple[str, re.Pattern[str]], ...]]:
    """The patterns of each theme. Looking for the plain part first makes the archive eight times faster."""
    raw = json.loads(resources.files("gsoc_trackr.data").joinpath("themes.json").read_text(encoding="utf-8"))
    return {
        name: tuple((_plain_part(p), re.compile(p)) for p in patterns)
        for name, patterns in sorted(raw["themes"].items())
    }


@lru_cache(maxsize=65536)
def themes_of(text: str) -> frozenset[str]:
    text = text.lower()
    return frozenset(
        name
        for name, patterns in vocabulary().items()
        if any(plain in text and pattern.search(text) for plain, pattern in patterns)
    )


@dataclass(frozen=True, slots=True)
class ThemeHistory:
    as_of: str
    # year -> organisation -> theme -> number of projects
    counts: Mapping[int, Mapping[str, Counter]]
    projects: Mapping[int, Mapping[str, int]]
    evidence: Mapping[str, tuple[int, ...]]

    @property
    def last_year(self) -> int:
        return max(self.projects)


def read_themes(view: AsOfView) -> ThemeHistory:
    counts: dict[int, dict[str, Counter]] = {}
    projects: dict[int, dict[str, int]] = {}
    evidence: dict[str, list[int]] = {}
    for row in view.select("project"):
        value, year = row.value, row.value["year"]
        text = " ".join([value["title"], value["summary"] or "", *value["tech_tags"], *value["topic_tags"]])
        counts.setdefault(year, {}).setdefault(row.subject, Counter()).update(themes_of(text))
        totals = projects.setdefault(year, {})
        totals[row.subject] = totals.get(row.subject, 0) + 1
        evidence.setdefault(row.subject, []).append(row.id)
    if not projects:
        raise ValueError(f"no project evidence is knowable at {view.as_of}")
    return ThemeHistory(view.as_of, counts, projects, {k: tuple(v) for k, v in evidence.items()})


@dataclass(frozen=True, slots=True)
class ThemeForecast:
    model: str
    target_year: int
    as_of: str
    chances: Mapping[str, Mapping[str, float]]  # organisation -> theme -> probability

    def top(self, org: str, size: int = 5) -> list[str]:
        return sorted(self.chances[org], key=lambda t: (-self.chances[org][t], t))[:size]


ThemeModel = Callable[[ThemeHistory, int], ThemeForecast]


def global_rate(history: ThemeHistory, year: int) -> dict[str, float]:
    """Share of the year's organisations that had at least one project with the theme."""
    present = Counter(t for themes in history.counts[year].values() for t, n in themes.items() if n)
    return {theme: present[theme] / len(history.projects[year]) for theme in vocabulary()}


def _features(history: ThemeHistory, origin: int) -> dict[str, dict[str, tuple[float, ...]]]:
    now = global_rate(history, origin)
    before = global_rate(history, origin - 1) if origin - 1 in history.projects else now
    rows = {}
    for org, total in history.projects[origin].items():
        years = [y for y in history.projects if y <= origin and org in history.projects[y]]
        last = history.counts[origin][org]
        rows[org] = {
            theme: (
                float(last[theme] > 0),
                (sum(history.counts[y][org][theme] > 0 for y in years) + 2 * now[theme]) / (len(years) + 2),
                now[theme],
                now[theme] - before[theme],
                last[theme] / total,
                math.log1p(total),
            )
            for theme in vocabulary()
        }
    return rows


def _check(history: ThemeHistory, target: int) -> int:
    if history.last_year != target - 1:
        raise ValueError(f"projects end in {history.last_year}; a {target} forecast needs {target - 1}")
    return target - 1


def _from_features(name: str, pick: Callable[[tuple[float, ...]], float]) -> ThemeModel:
    def forecast(history: ThemeHistory, target: int) -> ThemeForecast:
        rows = _features(history, _check(history, target))
        chances = {org: {t: pick(f) for t, f in themes.items()} for org, themes in rows.items()}
        return ThemeForecast(name, target, history.as_of, chances)

    return forecast


def themes_v1(history: ThemeHistory, target: int) -> ThemeForecast:
    origin = _check(history, target)
    rows, outcomes = [], []
    for past in range(min(history.projects), origin):
        for org, themes in _features(history, past).items():
            if org in history.projects[past + 1]:
                after = history.counts[past + 1][org]
                rows += themes.values()
                outcomes += [int(after[theme] > 0) for theme in themes]
    fit = fit_logistic(rows, outcomes, penalty=1.0)
    chances = {
        org: {theme: sigmoid(fit.linear(f)[0]) for theme, f in themes.items()}
        for org, themes in _features(history, origin).items()
    }
    return ThemeForecast("themes-v1", target, history.as_of, chances)


THEME_MODELS: dict[str, ThemeModel] = {
    "T0": _from_features("T0", lambda f: 0.95 if f[0] else 0.05),
    "T1": _from_features("T1", lambda f: f[1]),
    "themes-v1": themes_v1,
}


def outcome_in(history: ThemeHistory, year: int, name: Callable[[str], str]) -> ThemeHistory:
    """One finished year under the organisation names that a forecast used."""
    counts: dict[str, Counter] = {}
    projects: dict[str, int] = {}
    for org, total in history.projects[year].items():
        counts.setdefault(name(org), Counter()).update(history.counts[year][org])
        projects[name(org)] = projects.get(name(org), 0) + total
    return ThemeHistory(history.as_of, {year: counts}, {year: projects}, {})


def score_themes(forecast: ThemeForecast, outcome: ThemeHistory) -> dict:
    """Score organisations that had projects again. ``outcome`` comes from a later view."""
    year = forecast.target_year
    returned = [org for org in forecast.chances if org in outcome.projects[year]]
    errors, recalls = [], []
    for org in returned:
        true = {t for t, n in outcome.counts[year][org].items() if n}
        errors += [(p - (t in true)) ** 2 for t, p in forecast.chances[org].items()]
        if true:
            recalls.append(len(true & set(forecast.top(org))) / len(true))
    return {
        "model": forecast.model,
        "year": year,
        "organisations": len(returned),
        "brier": fmean(errors),
        "recall_top5": fmean(recalls),
    }
