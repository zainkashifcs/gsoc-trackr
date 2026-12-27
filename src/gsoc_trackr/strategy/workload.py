"""Project size, stipend and weekly hours, from the official stipend table and the official dates."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from gsoc_trackr.sources.programme import HOURS

# Time that passes without progress in almost every project: review, illness, exams.
SPARE_WEEKS = 1


@dataclass(frozen=True, slots=True)
class Window:
    start: date
    standard_end: date
    last_end: date


@dataclass(frozen=True, slots=True)
class Option:
    size: str
    hours: int
    stipend: int
    per_hour: float
    hours_per_week_needed: float  # to finish by the standard end
    finished_by: str | None  # at the contributor's own pace, None if it never fits
    verdict: str  # fits, needs an extension, does not fit


def windows(milestones: Sequence[Mapping[str, Any]]) -> dict[str, Window]:
    """Start, standard end and last possible end of each project size."""

    def day(name: str, size: str | None) -> date | None:
        found = [m["at"][:10] for m in milestones if m["name"] == name and m["size"] in (size, None)]
        return date.fromisoformat(found[-1]) if found else None

    result = {}
    for size in HOURS:
        start = day("project_work_start", size)
        standard, last = day("final_submission_deadline", size), day("project_completion", size)
        if start and standard and last:
            result[size] = Window(start, standard, last)
    return result


def options(
    stipend: Mapping[str, Any],
    dates: Mapping[str, Window],
    *,
    hours_per_week: float,
    available_from: date | None = None,
) -> list[Option]:
    rows = []
    for size, window in dates.items():
        start = max(window.start, available_from or window.start)
        weeks = (window.standard_end - start).days / 7 - SPARE_WEEKS
        needed = HOURS[size] / weeks if weeks > 0 else math.inf
        finished = None
        if hours_per_week > 0:
            finished = start + timedelta(days=math.ceil(7 * (HOURS[size] / hours_per_week + SPARE_WEEKS)))
        if finished and finished <= window.standard_end:
            verdict = "fits"
        elif finished and finished <= window.last_end:
            verdict = "needs an extension"
        else:
            verdict, finished = "does not fit", None
        rows.append(
            Option(
                size,
                HOURS[size],
                stipend[size],
                round(stipend[size] / HOURS[size], 2),
                round(needed, 1) if math.isfinite(needed) else math.inf,
                finished.isoformat() if finished else None,
                verdict,
            )
        )
    return rows


def best(rows: Sequence[Option], wanted: str = "any") -> Option | None:
    """The wanted size if it can be done, else the largest that fits, else the largest with an extension."""
    chosen = [r for r in rows if r.size == wanted and r.verdict != "does not fit"]
    for verdict in ("fits", "needs an extension"):
        chosen = chosen or [r for r in rows if r.verdict == verdict]
    return max(chosen, key=lambda r: r.hours, default=None)
