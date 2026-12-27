"""Turn an AsOfView into attendance histories and feature rows.

Rows for the transition ``t`` to ``t + 1`` are computed from years up to ``t`` only, for training rows
and forecast rows alike, so a training row never knows more than a forecast would have known.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from gsoc_trackr.store import AsOfView

INCUMBENT, DORMANT = "incumbent", "dormant"


@dataclass(frozen=True, slots=True)
class OrgHistory:
    org: str
    years: tuple[int, ...]
    projects: Mapping[int, int]
    evidence_ids: tuple[int, ...]

    def until(self, year: int) -> tuple[int, ...]:
        return tuple(y for y in self.years if y <= year)


@dataclass(frozen=True, slots=True)
class History:
    as_of: str
    last_year: int
    first_year: int
    orgs: tuple[OrgHistory, ...]

    def attended(self, year: int) -> frozenset[str]:
        return frozenset(o.org for o in self.orgs if year in o.years)


def read_history(view: AsOfView) -> History:
    years: dict[str, set[int]] = {}
    projects: dict[str, dict[int, int]] = {}
    evidence: dict[str, list[int]] = {}
    for row in view.select("participated"):
        years.setdefault(row.subject, set()).add(row.value["year"])
        evidence.setdefault(row.subject, []).append(row.id)
    for row in view.select("project_count"):
        projects.setdefault(row.subject, {})[row.value["year"]] = row.value["count"]
        evidence.setdefault(row.subject, []).append(row.id)
    if not years:
        raise ValueError(f"no participation evidence is knowable at {view.as_of}")
    every = set().union(*years.values())
    orgs = tuple(
        OrgHistory(org, tuple(sorted(seen)), projects.get(org, {}), tuple(sorted(evidence[org])))
        for org, seen in sorted(years.items())
    )
    return History(view.as_of, max(every), min(every), orgs)


def streak(years: tuple[int, ...], at: int) -> int:
    """Consecutive years attended, ending at ``at``."""
    seen, length = set(years), 0
    while at - length in seen:
        length += 1
    return length


def longest_streak(years: tuple[int, ...]) -> int:
    return max((streak(years, y) for y in years), default=0)


def retention(history: History, origin: int) -> float | None:
    """Share of year ``origin`` that came back the year after."""
    before = history.attended(origin)
    if not before or origin + 1 > history.last_year:
        return None
    return len(before & history.attended(origin + 1)) / len(before)


def retention_shift(history: History, origin: int) -> float:
    """Latest retention knowable at ``origin`` minus the mean of all known rates, the latest included."""
    rates = [
        rate for year in range(history.first_year, origin) if (rate := retention(history, year)) is not None
    ]
    return rates[-1] - sum(rates) / len(rates) if len(rates) > 1 else 0.0


INCUMBENT_FEATURES = (
    "log_streak",
    "log_total_years",
    "first_year",
    "share_last_five",
    "log_projects",
    "zero_projects",
    "log_project_change",
    "gap_share",
    "retention_shift",
)
DORMANT_FEATURES = (
    "log_years_absent",
    "log_total_years",
    "longest_streak",
    "log_last_projects",
    "returned_before",
    "span_share",
)


@dataclass(frozen=True, slots=True)
class Row:
    org: str
    origin: int
    stratum: str
    features: tuple[float | None, ...]
    streak: int
    total_years: int
    years_absent: int


def rows_at(history: History, origin: int) -> list[Row]:
    """One row per organisation seen by ``origin``, using years up to ``origin`` only."""
    shift = retention_shift(history, origin)
    rows = []
    for org in history.orgs:
        years = org.until(origin)
        if years:
            absent = origin - years[-1]
            features = (
                _incumbent(org, years, origin, history.first_year, shift)
                if absent == 0
                else _dormant(org, years, origin)
            )
            stratum = INCUMBENT if absent == 0 else DORMANT
            rows.append(Row(org.org, origin, stratum, features, streak(years, origin), len(years), absent))
    return rows


def _log_count(org: OrgHistory, year: int) -> float | None:
    count = org.projects.get(year)
    return None if count is None else math.log1p(count)


def _incumbent(
    org: OrgHistory, years: tuple[int, ...], origin: int, first: int, shift: float
) -> tuple[float | None, ...]:
    now, before = _log_count(org, origin), _log_count(org, origin - 1)
    if now is None:
        change = None
    elif origin - 1 not in years:
        change = 0.0
    else:
        change = None if before is None else now - before
    window = range(max(first, origin - 4), origin + 1)
    span = origin - years[0] + 1
    return (
        math.log1p(streak(years, origin)),
        math.log1p(len(years)),
        float(len(years) == 1),
        sum(y in years for y in window) / len(window),
        now,
        None if now is None else float(now == 0.0),
        change,
        1 - len(years) / span,
        shift,
    )


def _dormant(org: OrgHistory, years: tuple[int, ...], origin: int) -> tuple[float | None, ...]:
    span = years[-1] - years[0] + 1
    return (
        math.log(origin - years[-1]),
        math.log1p(len(years)),
        float(longest_streak(years)),
        _log_count(org, years[-1]),
        float(len(years) < span),
        len(years) / span,
    )
