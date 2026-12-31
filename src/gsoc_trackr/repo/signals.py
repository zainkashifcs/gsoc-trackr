"""Notice when a project starts treating newcomers differently.

Open pull requests make a raw rate useless: the newest ones have had no time to be answered. So the
recent group is compared with what the earlier group's hazard predicts for the time each recent pull
request has actually waited. The earlier hazard is itself uncertain, so the count expected by chance
follows a negative binomial distribution, not a Poisson one.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from gsoc_trackr.repo.model import PullRequest, hours_between
from gsoc_trackr.repo.newcomers import newcomer_group
from gsoc_trackr.timeutil import FORMAT, parse_utc, to_utc

RECENT_DAYS = 28
BASELINE_DAYS = 180
# Chosen on simulated repositories (benchmarks/simulate_signals.py) before any real one was measured:
# 0.05 to 0.22 false alarms per half-year. Answers that stop were found within 30 days in 57% to 100% of
# the runs, a project that turns everyone away in 0% (1.5 newcomers a week) to 92% (6 a week).
ALERT_LEVEL = 0.003
WATCH_LEVEL = 0.01
MIN_EXPECTED = 2.0
MIN_BASELINE_EVENTS = 3


@dataclass(frozen=True, slots=True)
class Signal:
    """A one-sided tail chance per comparison, not a probability of a policy change.

    Counts and PR numbers describe the eligible samples. For rapid closures only PRs
    with a full day's follow-up enter either sample.
    """

    measure: str  # answered, merged or closed_unmerged_24h
    direction: str  # fell or rose
    seen_at: str
    recent_from: str
    observed: int
    expected: float
    chance: float
    recent: int
    baseline: int
    baseline_events: int
    pulls: tuple[int, ...]
    severity: Literal["alert", "watch"] = "alert"
    kind: Literal["inferred_behavioural"] = "inferred_behavioural"


def _shift(moment: str, days: float) -> str:
    return (parse_utc(moment) + timedelta(days=days)).strftime(FORMAT)


def _wait(pull: PullRequest, measure: str, moment: str) -> tuple[float, bool]:
    """Hours until the event, or until the wait ended without it.

    A pull request that was closed without a merge keeps waiting for one. Its wait must not end at the
    closing, or a project that turns everybody away within the hour would look as if nobody had waited.
    """
    ended = pull.merged_at or pull.closed_at
    if measure == "merged":
        return hours_between(pull.created_at, pull.merged_at or moment), pull.merged_at is not None
    answer = pull.first_response(maintainer_only=True)
    if answer:
        return hours_between(pull.created_at, answer.at), True
    return hours_between(pull.created_at, ended or moment), False


def cumulative_hazard(waits: Sequence[tuple[float, bool]]) -> list[tuple[float, float]]:
    """Nelson-Aalen steps as ``(time, hazard so far)``."""
    ordered = sorted(waits)
    steps, total, at_risk, i = [], 0.0, len(ordered), 0
    while i < len(ordered):
        time, events, leaving = ordered[i][0], 0, 0
        while i < len(ordered) and ordered[i][0] == time:
            events += ordered[i][1]
            leaving += 1
            i += 1
        if events:
            total += events / at_risk
            steps.append((time, total))
        at_risk -= leaving
    return steps


def _hazard_at(steps: Sequence[tuple[float, float]], time: float) -> float:
    value = 0.0
    for moment, total in steps:
        if moment > time:
            break
        value = total
    return value


def chance_of(observed: int, expected: float, baseline_events: int) -> tuple[float, float]:
    """Chance of at most, and of at least, ``observed`` events if nothing had changed."""
    shape = baseline_events + 0.5
    p = shape / (shape + expected)

    def mass(k: int) -> float:
        log = math.lgamma(k + shape) - math.lgamma(shape) - math.lgamma(k + 1)
        return math.exp(log + shape * math.log(p) + k * math.log1p(-p))

    below = sum(mass(k) for k in range(observed))
    return min(below + mass(observed), 1.0), max(1.0 - below, 0.0)


def _rapid_closures(
    baseline: list[PullRequest], recent: list[PullRequest], cut: str, now: str
) -> Signal | None:
    """One-sided Fisher exact test. A maintainer closing a PR can itself count as an answer."""
    old_end, new_end = _shift(cut, -1), _shift(now, -1)
    past = [p for p in baseline if p.created_at <= old_end]
    eligible = [p for p in recent if p.created_at <= new_end]

    def rapid(p: PullRequest) -> bool:
        return p.outcome == "closed" and hours_between(p.created_at, p.closed_at) <= 24

    n, m = len(eligible), len(past)
    observed = sum(map(rapid, eligible))
    if observed < 3 or m < 10:
        return None
    events = sum(map(rapid, past))
    total = observed + events
    chance = sum(
        math.comb(n, k) * math.comb(m, total - k) for k in range(observed, min(total, n) + 1)
    ) / math.comb(n + m, total)
    return Signal(
        "closed_unmerged_24h",
        "rose",
        now,
        cut,
        observed,
        n * events / m,
        chance,
        n,
        m,
        events,
        tuple(sorted(p.number for p in eligible)),
        "alert" if chance < ALERT_LEVEL else "watch",
    )


def compare(pulls: Iterable[PullRequest], moment: str, *, include_watch: bool = False) -> list[Signal]:
    """Compare the last four weeks of newcomers with the six months before, as known at ``moment``."""
    now = to_utc(moment)
    recent_from, baseline_from = _shift(now, -RECENT_DAYS), _shift(now, -RECENT_DAYS - BASELINE_DAYS)
    near = newcomer_group(pulls, baseline_from, now)
    recent = [q for p in near if p.created_at >= recent_from and (q := p.as_seen(now)) is not None]
    # The baseline is frozen where the recent window opens, so a change cannot rewrite its own past.
    baseline = [q for p in near if p.created_at < recent_from and (q := p.as_seen(recent_from)) is not None]
    threshold = WATCH_LEVEL if include_watch else ALERT_LEVEL
    signals = []
    for measure in ("answered", "merged"):
        past = [_wait(p, measure, recent_from) for p in baseline]
        steps = cumulative_hazard(past)
        # Only events as fast as the recent window is long say how well the expected count is known.
        events = sum(happened for hours, happened in past if hours <= RECENT_DAYS * 24)
        waits = [_wait(p, measure, now) for p in recent]
        observed = sum(happened for _, happened in waits)
        expected = sum(_hazard_at(steps, time) for time, _ in waits)
        if events < MIN_BASELINE_EVENTS or expected < MIN_EXPECTED:
            continue
        fewer, more = chance_of(observed, expected, events)
        for direction, chance in (("fell", fewer), ("rose", more)):
            if chance < threshold:
                signals.append(
                    Signal(measure, direction, now, recent_from, observed, expected, chance, len(recent),
                           len(baseline), events, tuple(sorted(p.number for p in recent)),
                           "alert" if chance < ALERT_LEVEL else "watch")
                )  # fmt: skip
    closure = _rapid_closures(baseline, recent, recent_from, now)
    if closure and closure.chance < threshold:
        signals.append(closure)
    return signals


def replay(
    pulls: Sequence[PullRequest], start: str, end: str, *, step_days: int = 7, include_watch: bool = False
) -> list[Signal]:
    """The first alert of each kind when the comparison is run every ``step_days``.

    An alert stays silent while the same change is still showing, and can fire again after a quiet run.
    """
    if step_days <= 0:
        raise ValueError("step_days must be positive")
    alerts: list[Signal] = []
    active: dict[tuple[str, str], str] = {}
    moment, last = to_utc(start), to_utc(end)
    while moment <= last:
        now = compare(pulls, moment, include_watch=include_watch)
        for signal in now:
            previous = active.get((signal.measure, signal.direction))
            if previous is None or (previous == "watch" and signal.severity == "alert"):
                alerts.append(signal)
        active = {(s.measure, s.direction): s.severity for s in now}
        moment = _shift(moment, step_days)
    return alerts
