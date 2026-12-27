"""What a chance rests on: how often organisations with a similar record came back, and how the test went."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from gsoc_trackr.forecast.history import History, OrgHistory

# The lowest value of each group. The forecaster uses the same facts: years in all, projects and years absent.
YEARS = (1, 2, 4, 7, 11)
PROJECTS = (0, 3, 6, 11)
ABSENT = (1, 2, 3, 5)
# Test of radar-v2 on 2017 to 2026: chance from, chance to, forecasts, share of them that came true.
# Taken from benchmarks/results/forecast-2026-12-26T052558Z.json. A test compares the two.
TESTED = (
    (0.0, 0.1, 3658, 0.017),
    (0.1, 0.2, 394, 0.109),
    (0.2, 0.3, 183, 0.235),
    (0.3, 0.4, 90, 0.356),
    (0.4, 0.5, 145, 0.434),
    (0.5, 0.6, 330, 0.552),
    (0.6, 0.7, 383, 0.710),
    (0.7, 0.8, 480, 0.773),
    (0.8, 0.9, 485, 0.893),
    (0.9, 1.0, 179, 0.944),
)


@dataclass(frozen=True, slots=True)
class Alike:
    """Earlier cases with a similar record, each one organisation in one year."""

    record: str
    cases: int
    returned: int


def _group(value: int, lowest: Sequence[int]) -> int:
    return max(i for i, low in enumerate(lowest) if value >= low)


def _words(group: int, lowest: Sequence[int], one: str, many: str) -> str:
    low = lowest[group]
    if group == len(lowest) - 1:
        return f"{low} or more {many}"
    high = lowest[group + 1] - 1
    return f"{low} {one if low == 1 else many}" if low == high else f"{low} to {high} {many}"


def _kind(org: OrgHistory, at: int) -> tuple[str, int, int] | None:
    """The group of an organisation in one year. None if its projects of that year were not counted."""
    years = org.until(at)
    if not years:
        return None
    all_years, absent = _group(len(years), YEARS), at - years[-1]
    if absent:
        return "absent", all_years, _group(absent, ABSENT)
    projects = org.projects.get(at)
    return None if projects is None else ("present", all_years, _group(projects, PROJECTS))


def alike(history: History) -> dict[str, Alike]:
    """For each organisation, how many earlier ones with its record took part in the next year."""
    seen: dict[tuple[str, int, int], list[bool]] = {}
    for year in range(history.first_year, history.last_year):
        after = history.attended(year + 1)
        for org in history.orgs:
            if kind := _kind(org, year):
                seen.setdefault(kind, []).append(org.org in after)
    found = {}
    for org in history.orgs:
        if (kind := _kind(org, history.last_year)) and (cases := seen.get(kind)):
            state, years, other = kind
            second = (
                _words(other, PROJECTS, "project", "projects") + " in the last one"
                if state == "present"
                else "absent for " + _words(other, ABSENT, "year", "years")
            )
            record = f"{_words(years, YEARS, 'year', 'years')} in all and {second}"
            found[org.org] = Alike(record, len(cases), sum(cases))
    return found


def trial(chance: float) -> tuple[float, float, int, float]:
    """The row of the test that a chance falls into."""
    return next(row for row in TESTED if chance < row[1] or row[1] == 1.0)
