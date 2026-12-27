"""Error rates of the change detector on simulated repositories. Used to pick its alert level.

    uv run python benchmarks/simulate_signals.py

Newcomers arrive at random. 80% are answered after an exponential wait with a mean of three days. Of the
answered ones 60% are merged and 25% are closed without a merge, both after another wait with a mean of
six days. On day 250 the changed runs do one of two things: in the first only 5% are answered from then
on, in the second everyone is turned away, a few hours after opening. Real repositories have holidays and
bursts, so real false alarm rates will be higher than these.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

from gsoc_trackr.repo import signals
from gsoc_trackr.repo.model import PullRequest, Response
from gsoc_trackr.timeutil import FORMAT

START = datetime(2026, 1, 1, tzinfo=UTC)
RUNS = 60
LEVELS = (0.01, 0.003, 0.001)
CHANGE_AT = 250
CHANGES = ("answers stop", "everyone turned away")


def stamp(days: float) -> str:
    return (START + timedelta(days=days)).strftime(FORMAT)


def simulate(seed: int, per_week: float, change: str | None) -> list[PullRequest]:
    rng = random.Random(seed)
    pulls: list[PullRequest] = []
    day = 0.0
    while (day := day + rng.expovariate(per_week / 7)) < 360:
        now = change if day >= CHANGE_AT else None
        answered = merged = closed = None
        if now == "everyone turned away":
            answered = closed = day + rng.expovariate(8)
        elif rng.random() < (0.05 if now == "answers stop" else 0.8):
            answered = day + rng.expovariate(1 / 3)
            done, kind = answered + rng.expovariate(1 / 6), rng.random()
            merged = done if kind < 0.6 else None
            closed = done if kind < 0.85 else None
        number = len(pulls) + 1
        pulls.append(
            PullRequest(
                number=number,
                author=f"u{number}",
                author_is_bot=False,
                created_at=stamp(day),
                merged_at=stamp(merged) if merged else None,
                closed_at=stamp(closed) if closed else None,
                draft=False,
                association_when_read="NONE",
                merged_by=None,
                responses=(Response(stamp(answered), "m", "comment", True),) if answered else (),
                first_by_author=True,
            )
        )
    return pulls


def weekly(pulls: list[PullRequest], first: int, last: int) -> list[tuple[str, dict]]:
    """Chance of every comparison, week by week."""
    return [
        (stamp(day), {(s.measure, s.direction): s.chance for s in signals.compare(pulls, stamp(day))})
        for day in range(first, last + 1, 7)
    ]


def alerts(weeks: list[tuple[str, dict]], level: float) -> list[tuple[str, tuple[str, str]]]:
    active: set = set()
    found = []
    for moment, chances in weeks:
        now = {kind for kind, chance in chances.items() if chance < level}
        found += [(moment, kind) for kind in now - active]
        active = now
    return found


def main() -> None:
    signals.ALERT_LEVEL = 1.01  # report every comparison, apply the levels here
    print("newcomers/week  level  false alarms per half-year  found in 30 days: " + ", ".join(CHANGES))
    for per_week in (1.5, 2.5, 6):
        steady = [weekly(simulate(seed, per_week, None), 180, 355) for seed in range(RUNS)]
        changed = {
            change: [weekly(simulate(seed, per_week, change), 180, 340) for seed in range(RUNS)]
            for change in CHANGES
        }
        for level in LEVELS:
            false_alarms = sum(len(alerts(w, level)) for w in steady) / RUNS
            found = [
                sum(
                    any(
                        k[1] == "fell" and stamp(CHANGE_AT) <= m <= stamp(CHANGE_AT + 30)
                        for m, k in alerts(w, level)
                    )
                    for w in weeks
                )
                for weeks in changed.values()
            ]
            shares = "".join(f"{count / RUNS:>22.0%}" for count in found)
            print(f"{per_week:>14}  {level:<6} {false_alarms:>10.2f} {shares}")


if __name__ == "__main__":
    main()
