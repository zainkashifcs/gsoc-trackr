from __future__ import annotations

import pytest

from gsoc_trackr.repo.survival import cumulative_incidence


def test_without_waiting_cases_it_is_the_plain_share():
    curve = cumulative_incidence([1, 2, 3, 4], ["m", "m", "c", "m"], "m")
    assert curve.by(4)[0] == pytest.approx(0.75)
    assert curve.median() == 2


def test_open_cases_are_not_failures():
    # Two merged quickly, two opened an hour ago. Counting the open ones as failures would say 50%.
    curve = cumulative_incidence([0.5, 0.8, 1.0, 1.0], ["m", "m", None, None], "m")
    assert curve.by(1.0)[0] == pytest.approx(0.5)
    late = cumulative_incidence([1, 2, 1.5, 30], ["m", "m", None, None], "m")
    # 1/4 at t=1, then 2 at risk at t=2: 3/4 * 1/2 more.
    assert late.by(2)[0] == pytest.approx(0.25 + 0.75 * 0.5)


def test_textbook_kaplan_meier():
    # Freireich 6-MP arm: survival at 6 weeks 0.857, at 10 weeks 0.753, at 22 weeks 0.538.
    times = [6, 6, 6, 6, 7, 9, 10, 10, 11, 13, 16, 17, 19, 20, 22, 23, 25, 32, 32, 34, 35]
    event = [1, 1, 1, 0, 1, 0, 1, 0, 0, 1, 1, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0]
    curve = cumulative_incidence(times, ["r" if e else None for e in event], "r")
    for week, survival, error in [(6, 0.857, 0.0764), (10, 0.753, 0.0963), (22, 0.538, 0.1282)]:
        p, _, _ = curve.by(week)
        assert 1 - p == pytest.approx(survival, abs=0.001)
        step = [s for s in curve.steps if s.time <= week][-1]
        assert step.variance**0.5 == pytest.approx(error, abs=0.001)


def test_competing_events_share_the_whole():
    times = [1, 2, 3, 4, 5]
    kinds = ["m", "c", "m", None, "c"]
    merged = cumulative_incidence(times, kinds, "m").by(5)[0]
    closed = cumulative_incidence(times, kinds, "c").by(5)[0]
    assert merged + closed == pytest.approx(1.0)
    assert merged == pytest.approx(0.4)


def test_no_estimate_beyond_what_was_watched():
    curve = cumulative_incidence([5, 6], [None, None], "m")
    assert curve.by(100) is None
    assert curve.by(5)[:2] == (0.0, 0.0)


def test_a_curve_stays_known_once_nobody_waits():
    quick = cumulative_incidence([5, 20, 30], ["m"] * 3, "m")
    assert quick.by(168) == (1.0, pytest.approx(0.05 ** (1 / 3)), 1.0)
    assert cumulative_incidence([5, 20], ["m", "c"], "m").by(168)[0] == pytest.approx(0.5)
    refused = cumulative_incidence([5, 20], ["c", "c"], "m")
    assert refused.by(168) == (0.0, 0.0, pytest.approx(1 - 0.05 ** (1 / 2)))
    assert cumulative_incidence([5, 20], ["m", None], "m").by(168) is None


def test_zero_events_still_have_an_upper_bound():
    curve = cumulative_incidence([10] * 27, [None] * 27, "m")
    p, low, high = curve.by(10)
    assert (p, low) == (0.0, 0.0)
    assert high == pytest.approx(0.105, abs=0.001)


def test_empty_and_invalid_input():
    assert cumulative_incidence([], [], "m").median() is None
    assert cumulative_incidence([], [], "m").by(1) is None
    with pytest.raises(ValueError):
        cumulative_incidence([-1], ["m"], "m")
