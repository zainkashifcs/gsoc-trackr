from __future__ import annotations

import pytest

from gsoc_trackr.repo.capacity import AUTOMATION, capacity, effective_number, heat_row
from gsoc_trackr.repo.model import PullRequest, Response


def pull(n, created, *, merged=None, by=None, closed=None, first=False, answer=None, author=None):
    def at(day):
        return f"{day}T00:00:00Z" if day else None

    return PullRequest(
        n, author or f"u{n}", False, at(created), at(merged), at(merged or closed), False, "NONE", by,
        (Response(at(answer[0]), answer[1], "comment", True),) if answer else (), first,
    )  # fmt: skip


PULLS = [
    pull(1, "2025-11-01", merged="2026-01-10", by="ann"),
    pull(2, "2026-01-05", merged="2026-01-12", by="ann", first=True, answer=("2026-01-06", "bob")),
    pull(3, "2026-01-06", merged="2026-01-13", by="bob", author="bob"),
    pull(4, "2026-01-07", closed="2026-01-20", answer=("2026-01-19", "ann")),
    pull(5, "2026-01-08", first=True),
    pull(6, "2026-01-09", merged="2026-03-01", by="ann", first=True),
    pull(7, "2026-01-09", merged="2026-01-10", by=None),
]


def test_effective_number():
    assert effective_number([5, 5, 5, 5]) == 4
    assert effective_number([100, 1]) == pytest.approx(1.02, abs=0.01)
    assert effective_number([]) is None


def test_capacity_counts_what_was_known_then():
    load = capacity(PULLS, since="2026-01-01", until="2026-01-29")
    assert (load.opened, load.merged, load.closed_unmerged, load.open_now) == (6, 4, 1, 2)
    assert load.mergers == (("ann", 2), (AUTOMATION, 1), ("bob", 1))
    assert load.top_merger_share == pytest.approx(2 / 3)
    assert load.responders == (("ann", 1), ("bob", 1))
    assert load.self_merged == 1
    assert (load.newcomers, load.newcomers_waiting) == (3, 2)
    assert load.backlog_weeks == pytest.approx(2 / (5 / 4))


def test_heat_row_is_oldest_first():
    row = heat_row(PULLS, until="2026-02-26", periods=2)
    assert [c.newcomers for c in row] == [3, 0]
    assert row[0].maintainers_active == 2
    assert row[1].pressure is None
