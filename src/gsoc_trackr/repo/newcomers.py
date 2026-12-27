"""What happens to a person's first pull request.

The group is built from each author's earliest pull request in the repository. GitHub's
``author_association`` field looks like a shortcut and is a trap: it is worked out when read, so an
author whose first pull request was merged no longer counts as new. rabbive/contrib-scout documents
the same trap.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from gsoc_trackr.repo.model import MAINTAINER_ASSOCIATIONS, PullRequest, hours_between
from gsoc_trackr.repo.survival import Curve, cumulative_incidence
from gsoc_trackr.timeutil import to_utc

# In a project that merges on GitHub, the closed ones by contributors are of people whose later work was merged.
# So there must be some, and many more of them than merged ones, before they count as taken.
MIN_BY_HAND, TIMES_MERGED = 5, 5


@dataclass(frozen=True, slots=True)
class NewcomerReport:
    since: str
    until: str
    seen_at: str
    opened: int
    merged: int
    closed_unmerged: int
    still_open: int
    answered_by_anyone: int
    answered_by_maintainer: int
    excluded_bots: int
    # First pull requests by people GitHub now lists as staff. A newcomer who was later given write
    # access also lands here, so they are reported next to the group and never removed silently.
    now_staff: int
    unchecked: int
    merge_curve: Curve
    answer_curve: Curve
    numbers: tuple[int, ...]

    @property
    def resolved(self) -> int:
        return self.merged + self.closed_unmerged


def newcomer_group(
    pulls: Iterable[PullRequest], since: str, until: str, *, include_staff: bool = True
) -> list[PullRequest]:
    start, end = to_utc(since), to_utc(until)
    return [
        p
        for p in pulls
        if start <= p.created_at < end
        and p.first_by_author
        and not p.author_is_bot
        and (include_staff or p.association_when_read not in MAINTAINER_ASSOCIATIONS)
    ]


def put_in_by_hand(pulls: Iterable[PullRequest]) -> frozenset[int]:
    """First pull requests that were closed and most likely taken all the same.

    Some projects, such as FreeBSD, put a change in with their own tools and close the pull request. GitHub shows
    no merge then, but lists the author as a contributor. It does so at the time of reading, so this holds for
    today and not for an earlier day.
    """
    first = [p for p in pulls if p.first_by_author and not p.author_is_bot]
    merged = sum(p.outcome == "merged" for p in first)
    taken = [p.number for p in first if p.outcome == "closed" and p.association_when_read == "CONTRIBUTOR"]
    return frozenset(taken if len(taken) >= MIN_BY_HAND and len(taken) > TIMES_MERGED * merged else ())


def as_merged(pulls: Iterable[PullRequest], numbers: frozenset[int]) -> list[PullRequest]:
    """The same pull requests, with the given ones merged on the day they were closed."""
    return [replace(p, merged_at=p.closed_at) if p.number in numbers else p for p in pulls]


def newcomer_report(
    pulls: Iterable[PullRequest], *, since: str, until: str, seen_at: str, include_staff: bool = True
) -> NewcomerReport:
    """Describe first pull requests opened in ``[since, until)`` as they stood at ``seen_at``."""
    start, end, moment = to_utc(since), to_utc(until), to_utc(seen_at)
    seen = [q for p in pulls if (q := p.as_seen(moment)) is not None]
    window = [p for p in seen if start <= p.created_at < end]
    group = newcomer_group(window, start, end, include_staff=include_staff)
    outcomes = [p.outcome for p in group]
    answers = [p.first_response(maintainer_only=True) for p in group]
    return NewcomerReport(
        since=start,
        until=end,
        seen_at=moment,
        opened=len(group),
        merged=outcomes.count("merged"),
        closed_unmerged=outcomes.count("closed"),
        still_open=outcomes.count("open"),
        answered_by_anyone=sum(p.first_response(maintainer_only=False) is not None for p in group),
        answered_by_maintainer=sum(a is not None for a in answers),
        excluded_bots=sum(p.author_is_bot for p in window),
        now_staff=sum(p.association_when_read in MAINTAINER_ASSOCIATIONS for p in group),
        unchecked=sum(p.first_by_author is None and not p.author_is_bot for p in window),
        merge_curve=cumulative_incidence(
            [hours_between(p.created_at, p.merged_at or p.closed_at or moment) for p in group],
            [None if o == "open" else o for o in outcomes],
            "merged",
        ),
        answer_curve=_answer_curve(group, answers, moment),
        numbers=tuple(sorted(p.number for p in group)),
    )


def _answer_curve(group: list[PullRequest], answers: list, moment: str) -> Curve:
    durations, kinds = [], []
    for pull, answer in zip(group, answers, strict=True):
        ended = pull.merged_at or pull.closed_at
        if answer is not None:
            durations.append(hours_between(pull.created_at, answer.at))
            kinds.append("answered")
        else:
            # The author closing it unanswered ends the wait without an answer.
            durations.append(hours_between(pull.created_at, ended or moment))
            kinds.append("withdrawn" if ended else None)
    return cumulative_incidence(durations, kinds, "answered")
