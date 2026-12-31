"""Change detection on simulated repositories."""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

import pytest

from gsoc_trackr.repo.model import PullRequest, Response
from gsoc_trackr.repo.signals import chance_of, compare, cumulative_hazard, replay
from gsoc_trackr.timeutil import FORMAT

START = datetime(2026, 1, 1, tzinfo=UTC)


def stamp(days):
    return (START + timedelta(days=days)).strftime(FORMAT)


def simulate(seed, *, days=360, per_week=2.5, change_at=None, before=0.8, after=0.05):
    """Newcomers arrive at random. A share is answered, after an exponential wait of three days."""
    rng = random.Random(seed)
    pulls, day, number = [], 0.0, 0
    while (day := day + rng.expovariate(per_week / 7)) < days:
        number += 1
        share = before if change_at is None or day < change_at else after
        answered = day + rng.expovariate(1 / 3) if rng.random() < share else None
        merged = answered + rng.expovariate(1 / 6) if answered and rng.random() < 0.6 else None
        pulls.append(
            PullRequest(number, f"u{number}", False, stamp(day), stamp(merged) if merged else None,
                        stamp(merged) if merged else None, False, "NONE", "m" if merged else None,
                        (Response(stamp(answered), "m", "comment", True),) if answered else (), True)
        )  # fmt: skip
    return pulls


def test_hazard_matches_hand_calculation():
    # Four at risk at time 1, two left at time 3.
    steps = cumulative_hazard([(1, True), (2, False), (3, True), (5, False)])
    assert steps == [(1, 0.25), (3, pytest.approx(0.75))]


def test_chances_are_complementary_and_wider_than_poisson():
    fewer, more = chance_of(0, 5.0, 4)
    assert more == 1.0
    assert fewer == pytest.approx((4.5 / 9.5) ** 4.5)
    assert fewer > 0.0067  # Poisson would be more certain than four past events allow
    low, high = chance_of(3, 5.0, 40)
    assert low + high > 1  # both include the observed count


def test_an_abrupt_change_is_found_within_a_month():
    found = 0
    for seed in range(10):
        alerts = replay(simulate(seed, change_at=250), stamp(180), stamp(340))
        dates = [a.seen_at for a in alerts if a.measure == "answered" and a.direction == "fell"]
        found += any(stamp(250) <= d <= stamp(280) for d in dates)
    assert found >= 7


def test_turning_everyone_away_within_the_hour_is_a_change():
    def pull(number, day, merged=None, closed=None):
        answer = (Response(stamp(merged or closed), "m", "close", True),) if merged or closed else ()
        return PullRequest(
            number, f"u{number}", False, stamp(day), stamp(merged) if merged else None,
            stamp(merged or closed) if merged or closed else None, False, "NONE", None, answer, True,
        )  # fmt: skip

    before = [pull(i, i, merged=i + 4 if i % 4 else None) for i in range(180)]
    after = [pull(i, i, closed=i + 0.04) for i in range(180, 208)]
    found = {(s.measure, s.direction): s for s in compare([*before, *after], stamp(208))}
    assert found["merged", "fell"].observed == 0
    assert found["merged", "fell"].expected > 10
    # The same people simply waiting for their merge are no change.
    waiting = [pull(i, i, merged=i + 4 if i % 4 and i + 4 < 208 else None) for i in range(180, 208)]
    assert not compare([*before, *waiting], stamp(208))


def test_slow_past_merges_do_not_make_the_expected_count_look_certain():
    slow = [
        PullRequest(i, f"u{i}", False, stamp(i), stamp(i + wait), stamp(i + wait), False, "NONE", None, (), True)
        for i in range(150)
        for wait in [5 if i % 5 == 0 else 45]
    ]  # fmt: skip
    recent = [
        PullRequest(i, f"u{i}", False, stamp(i), None, None, False, "NONE", None, (), True)
        for i in range(182, 208)
    ]
    signals = compare([*slow, *recent], stamp(208))
    assert all(s.baseline_events == 30 for s in signals if s.measure == "merged")


def test_steady_projects_rarely_raise_alerts():
    alerts = sum(len(replay(simulate(seed), stamp(180), stamp(355))) for seed in range(12))
    assert alerts <= 3  # twelve half-years


def test_open_pull_requests_alone_do_not_raise_an_alert():
    pulls = simulate(3)
    burst = [
        PullRequest(
            9000 + i, f"n{i}", False, stamp(300 - 0.01 * i), None, None, False, "NONE", None, (), True
        )
        for i in range(30)
    ]
    # Thirty pull requests opened hours ago and not answered yet are not evidence of anything.
    assert not [s for s in compare([*pulls, *burst], stamp(300.2)) if s.direction == "fell"]


def test_quiet_repositories_give_no_verdict():
    assert compare(simulate(1, per_week=0.2), stamp(300)) == []


def test_replay_cannot_see_later_events():
    pulls = simulate(4, change_at=250)
    early = [p for p in pulls if p.created_at <= stamp(260)]
    assert compare(pulls, stamp(260)) == compare(early, stamp(260))


def test_rapid_closure_watch_escalates_without_counting_immature_pulls():
    def pull(i, day, closes=False):
        closed = stamp(day + 0.1) if closes else None
        return PullRequest(i, str(i), False, stamp(day), None, closed, False, "NONE", None, (), True)

    past = [pull(i, 170) for i in range(20)]
    recent = [pull(i, 190, i < 23) for i in range(20, 26)]
    pulls = [*past, *recent, pull(26, 207.5, True)]
    assert not compare(pulls, stamp(208))
    (watch,) = compare(pulls, stamp(208), include_watch=True)
    assert (watch.kind, watch.severity) == ("inferred_behavioural", "watch")
    assert (watch.recent, watch.baseline, watch.baseline_events) == (6, 20, 0)
    assert (watch.measure, watch.direction) == ("closed_unmerged_24h", "rose")
    assert watch.chance == pytest.approx(20 / 2600)
    assert 26 not in watch.pulls
    warnings = replay(pulls, stamp(208), stamp(217), step_days=1, include_watch=True)
    assert [s.severity for s in warnings] == ["watch", "alert"]
    assert replay(pulls, stamp(208), stamp(217), step_days=1) == warnings[1:]


def test_replay_requires_forward_progress():
    with pytest.raises(ValueError, match="step_days"):
        replay([], stamp(0), stamp(2), step_days=0)


def test_watch_stream_preserves_default_alerts():
    pulls = simulate(7, per_week=6, change_at=250)
    stream = replay(pulls, stamp(210), stamp(320), include_watch=True)
    assert [s for s in stream if s.severity == "alert"] == replay(pulls, stamp(210), stamp(320))
