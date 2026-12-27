"""Who does the reviewing, how much of it there is, and how many newcomers compete for it."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import timedelta

from gsoc_trackr.repo.model import PullRequest
from gsoc_trackr.repo.newcomers import newcomer_group
from gsoc_trackr.timeutil import FORMAT, parse_utc, to_utc

AUTOMATION = "(automation)"


@dataclass(frozen=True, slots=True)
class Capacity:
    since: str
    until: str
    opened: int
    merged: int
    closed_unmerged: int
    open_now: int
    # People who merged, or gave the first maintainer answer, and how often.
    mergers: tuple[tuple[str, int], ...]
    responders: tuple[tuple[str, int], ...]
    effective_mergers: float | None
    top_merger_share: float | None
    self_merged: int
    newcomers: int
    newcomers_waiting: int

    @property
    def weeks(self) -> float:
        return (parse_utc(self.until) - parse_utc(self.since)).days / 7

    @property
    def backlog_weeks(self) -> float | None:
        """How long the open queue would last at the current pace of closing."""
        pace = (self.merged + self.closed_unmerged) / self.weeks if self.weeks else 0
        return self.open_now / pace if pace else None

    @property
    def newcomers_per_responder(self) -> float | None:
        return self.newcomers / len(self.responders) if self.responders else None


def effective_number(counts: Iterable[int]) -> float | None:
    """Inverse Simpson index: 4.0 means the work is spread as if four people shared it equally."""
    counts = list(counts)
    total = sum(counts)
    return total * total / sum(c * c for c in counts) if total else None


def capacity(
    pulls: Iterable[PullRequest], *, since: str, until: str, bots: frozenset[str] = frozenset()
) -> Capacity:
    """Load and people in ``[since, until)``. Pull requests opened earlier count when they closed inside."""
    start, end = to_utc(since), to_utc(until)
    seen = [q for p in pulls if (q := p.as_seen(end)) is not None]
    merged = [p for p in seen if p.merged_at and p.merged_at >= start]
    closed = [p for p in seen if p.closed_at and not p.merged_at and p.closed_at >= start]
    merges = Counter(
        AUTOMATION if p.merged_by is None or p.merged_by in bots else p.merged_by
        for p in merged
        if not p.author_is_bot
    )
    people = {name: n for name, n in merges.items() if name != AUTOMATION}
    answers = Counter(
        r.by
        for p in seen
        if not p.author_is_bot and (r := p.first_response(maintainer_only=True)) is not None and r.at >= start
    )
    group = newcomer_group(seen, start, end)
    return Capacity(
        since=start,
        until=end,
        opened=sum(p.created_at >= start for p in seen),
        merged=len(merged),
        closed_unmerged=len(closed),
        open_now=sum(p.outcome == "open" for p in seen),
        mergers=tuple(sorted(merges.items(), key=lambda x: (-x[1], x[0]))),
        responders=tuple(sorted(answers.items(), key=lambda x: (-x[1], x[0]))),
        effective_mergers=effective_number(people.values()),
        top_merger_share=max(people.values()) / sum(people.values()) if people else None,
        self_merged=sum(p.merged_by == p.author for p in merged),
        newcomers=len(group),
        newcomers_waiting=sum(
            p.outcome == "open" and p.first_response(maintainer_only=True) is None for p in group
        ),
    )


@dataclass(frozen=True, slots=True)
class HeatCell:
    start: str
    newcomers: int
    waiting: int
    maintainers_active: int

    @property
    def pressure(self) -> float | None:
        """Newcomers per maintainer who answered or merged something in the same period."""
        return self.newcomers / self.maintainers_active if self.maintainers_active else None


def heat_row(pulls: Sequence[PullRequest], *, until: str, periods: int = 6, days: int = 28) -> list[HeatCell]:
    """One repository's row in the competition map, oldest period first."""
    end = parse_utc(to_utc(until))
    cells = []
    for back in range(periods, 0, -1):
        start = (end - timedelta(days=days * back)).strftime(FORMAT)
        stop = (end - timedelta(days=days * (back - 1))).strftime(FORMAT)
        load = capacity(pulls, since=start, until=stop)
        active = {n for n, _ in (*load.mergers, *load.responders)} - {AUTOMATION}
        cells.append(HeatCell(start, load.newcomers, load.newcomers_waiting, len(active)))
    return cells
