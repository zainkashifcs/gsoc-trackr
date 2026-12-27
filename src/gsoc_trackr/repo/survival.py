"""Time-to-event estimates that treat unfinished pull requests as unfinished.

An open pull request is not a rejection. It is a wait that has lasted so long already. Dropping it
flatters a slow project and counting it as a failure slanders a busy one.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

Z95 = 1.959963984540054


@dataclass(frozen=True, slots=True)
class Step:
    time: float
    at_risk: int
    probability: float  # chance that the event has happened by ``time``
    variance: float


@dataclass(frozen=True, slots=True)
class Curve:
    n: int
    events: int
    steps: tuple[Step, ...]
    # If nobody waits after the last step, how many waits have ended. The curve stays where it is then.
    settled: int = 0

    def by(self, time: float) -> tuple[float, float, float] | None:
        """Estimate and 95% range by ``time``. None if somebody still waits and nobody waited that long."""
        if not self.steps or (self.last_time < time and not self.settled):
            return None
        reached = [s for s in self.steps if s.time <= time]
        p = reached[-1].probability if reached else 0.0
        # The normal range collapses to nothing at 0 and at 1, which would overstate what is known.
        if p == 0.0:
            watched = next((s.at_risk for s in self.steps if s.time >= time), self.settled)
            return 0.0, 0.0, 1 - 0.05 ** (1 / watched)
        if p > 1 - 1e-9:
            return 1.0, 0.05 ** (1 / self.events), 1.0
        variance = reached[-1].variance
        half = Z95 * math.sqrt(variance)
        return p, max(0.0, p - half), min(1.0, p + half)

    def median(self) -> float | None:
        """Time by which half have had the event. None if the curve never gets there."""
        return next((s.time for s in self.steps if s.probability >= 0.5), None)

    @property
    def last_time(self) -> float:
        return self.steps[-1].time if self.steps else 0.0


def cumulative_incidence(durations: Sequence[float], kinds: Sequence[str | None], event: str) -> Curve:
    """Aalen-Johansen estimate for ``event``. ``None`` means still waiting; other kinds compete.

    With one kind of event this is one minus Kaplan-Meier. Variance follows the delta method.
    """
    if len(durations) != len(kinds):
        raise ValueError("one kind per duration")
    if any(d < 0 for d in durations):
        raise ValueError("negative duration")
    order = sorted(zip(durations, kinds, strict=True), key=lambda x: x[0])
    steps: list[Step] = []
    survival, incidence, at_risk = 1.0, 0.0, len(order)
    history: list[tuple[float, int, int, int, float, float]] = []
    index = 0
    while index < len(order):
        time = order[index][0]
        tied = [k for t, k in order[index:] if t == time]
        wanted, all_events = sum(k == event for k in tied), sum(k is not None for k in tied)
        if all_events:
            before = survival
            incidence += before * wanted / at_risk
            survival *= 1 - all_events / at_risk
            history.append((time, at_risk, wanted, all_events, before, incidence))
        steps.append(Step(time, at_risk, incidence, _variance(history, incidence)))
        at_risk -= len(tied)
        index += len(tied)
    ended = sum(k is not None for k in kinds)
    return Curve(len(order), sum(k == event for k in kinds), tuple(steps), ended if survival == 0.0 else 0)


def _variance(history: Sequence[tuple[float, int, int, int, float, float]], now: float) -> float:
    total = 0.0
    for _, n, d1, d, before, incidence in history:
        gap = now - incidence
        if n > d:
            total += gap**2 * d / (n * (n - d))
        total += before**2 * d1 * (n - d1) / n**3
        total -= 2 * gap * before * d1 / n**2
    return max(total, 0.0)
