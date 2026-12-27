from __future__ import annotations

import pytest

from gsoc_trackr.repo.model import PullRequest, Response
from gsoc_trackr.repo.newcomers import as_merged, newcomer_report, put_in_by_hand

WINDOW = {"since": "2026-01-01", "until": "2026-02-01"}


def pull(number, created, *, merged=None, closed=None, first=True, assoc="NONE", bot=False, answers=()):
    return PullRequest(
        number=number,
        author=f"user{number}",
        author_is_bot=bot,
        created_at=f"{created}T00:00:00Z",
        merged_at=f"{merged}T00:00:00Z" if merged else None,
        closed_at=f"{merged or closed}T00:00:00Z" if merged or closed else None,
        draft=False,
        association_when_read=assoc,
        merged_by="boss" if merged else None,
        responses=tuple(Response(f"{d}T00:00:00Z", "x", "comment", m) for d, m in answers),
        first_by_author=first,
    )


def test_merged_newcomer_counts_even_though_github_now_calls_them_a_contributor():
    pulls = [
        pull(1, "2026-01-05", merged="2026-01-06", assoc="CONTRIBUTOR"),
        pull(2, "2026-01-05", assoc="NONE"),
    ]
    report = newcomer_report(pulls, **WINDOW, seen_at="2026-03-01")
    assert (report.opened, report.merged, report.still_open) == (2, 1, 1)
    # The shortcut this replaces would have said 0 of 1.
    assert sum(p.association_when_read == "NONE" and p.merged_at is not None for p in pulls) == 0


@pytest.mark.parametrize(
    ("closed", "merged", "taken"),
    [(6, 1, True), (5, 0, True), (4, 0, False), (6, 2, False)],  # the last merges on GitHub now and then
)
def test_a_project_that_puts_changes_in_by_hand_closes_what_it_takes(closed, merged, taken):
    pulls = [
        *(pull(n, "2026-01-05", closed="2026-01-07", assoc="CONTRIBUTOR") for n in range(closed)),
        *(pull(n, "2026-01-05", merged="2026-01-06", assoc="CONTRIBUTOR") for n in range(10, 10 + merged)),
        pull(20, "2026-01-05", closed="2026-01-07"),  # turned down
        pull(21, "2026-01-05", closed="2026-01-07", assoc="CONTRIBUTOR", first=False),
        pull(22, "2026-01-05", assoc="CONTRIBUTOR"),
    ]
    found = put_in_by_hand(pulls)
    assert found == (frozenset(range(closed)) if taken else frozenset())
    report = newcomer_report(as_merged(pulls, found), **WINDOW, seen_at="2026-03-01")
    assert report.merged == merged + (closed if taken else 0)
    assert report.closed_unmerged == 1 + (0 if taken else closed)


def test_regulars_and_bots_are_left_out_and_counted():
    pulls = [
        pull(1, "2026-01-05", first=False, assoc="CONTRIBUTOR"),
        pull(2, "2026-01-06", bot=True),
        pull(3, "2026-01-07", first=None),
        pull(4, "2026-01-08"),
    ]
    report = newcomer_report(pulls, **WINDOW, seen_at="2026-03-01")
    assert (report.numbers, report.excluded_bots, report.unchecked) == ((4,), 1, 1)


def test_replay_hides_what_had_not_happened_yet():
    pulls = [pull(1, "2026-01-05", merged="2026-01-20", answers=[("2026-01-10", True)])]
    early = newcomer_report(pulls, **WINDOW, seen_at="2026-01-08")
    middle = newcomer_report(pulls, **WINDOW, seen_at="2026-01-12")
    late = newcomer_report(pulls, **WINDOW, seen_at="2026-02-12")
    assert [(r.answered_by_maintainer, r.merged) for r in (early, middle, late)] == [(0, 0), (1, 0), (1, 1)]
    assert newcomer_report(pulls, **WINDOW, seen_at="2026-01-02").opened == 0


def test_answers_from_other_newcomers_are_not_maintainer_answers():
    pulls = [pull(1, "2026-01-05", answers=[("2026-01-06", False)])]
    report = newcomer_report(pulls, **WINDOW, seen_at="2026-03-01")
    assert (report.answered_by_anyone, report.answered_by_maintainer) == (1, 0)


def test_open_pull_requests_are_open():
    pulls = [pull(1, "2026-01-05", merged="2026-01-06"), pull(2, "2026-01-30"), pull(3, "2026-01-31")]
    report = newcomer_report(pulls, **WINDOW, seen_at="2026-02-01")
    assert (report.resolved, report.closed_unmerged, report.still_open) == (1, 0, 2)
    assert report.merge_curve.by(24)[0] == 1 / 3


def test_window_is_half_open():
    pulls = [pull(1, "2026-01-01"), pull(2, "2026-02-01")]
    assert newcomer_report(pulls, **WINDOW, seen_at="2026-03-01").numbers == (1,)


def test_people_who_are_staff_now_are_shown_and_can_be_left_out():
    pulls = [pull(1, "2026-01-05", assoc="MEMBER"), pull(2, "2026-01-05")]
    assert newcomer_report(pulls, **WINDOW, seen_at="2026-03-01").now_staff == 1
    strict = newcomer_report(pulls, **WINDOW, seen_at="2026-03-01", include_staff=False)
    assert strict.numbers == (2,)


def test_value_round_trip():
    original = pull(7, "2026-01-05", merged="2026-01-20", answers=[("2026-01-10", True)])
    assert PullRequest.from_value(original.as_value()) == original
