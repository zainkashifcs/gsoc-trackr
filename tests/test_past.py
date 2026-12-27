"""Identities must not carry news from later years into a forecast. Invented organisations only."""

from __future__ import annotations

from collections import Counter

from gsoc_trackr.forecast.history import read_history
from gsoc_trackr.forecast.past import past_before
from gsoc_trackr.forecast.themes import ThemeHistory, outcome_in
from gsoc_trackr.sources.archive import ArchiveYear, Organisation, RawPage

NOW = "2026-12-25T00:00:00Z"


def year(number, *orgs):
    """``orgs`` are (name, website). Keys are random numbers, as in the real archive before 2022."""
    listed = tuple(
        Organisation(number, f"{number}{i}", name, site, None, None, (), (), ())
        for i, (name, site) in enumerate(orgs)
    )
    page = RawPage(f"https://archive.test/{number}", str(number).encode(), NOW)
    return ArchiveYear(number, listed, (), page, page)


OTHER = ("Steady", "https://steady.test")
# In 2019 one organisation has the name of the first and the website of the second.
YEARS = [
    year(2016, ("Alpha", "https://alpha.test"), OTHER),
    year(2017, ("Beta", "https://beta.test"), OTHER),
    year(2018, OTHER),
    year(2019, ("Alpha", "https://beta.test"), OTHER, ("Newcomer", "https://new.test")),
]


def rows(past):
    return [(r.subject, r.predicate, dict(r.value), r.valid_at) for p in ("participated", "project_count")
            for r in past.view.select(p)]  # fmt: skip


def took_part(past, year):
    return {past.name_here(r.subject) for r in past.truth.select("participated") if r.value["year"] == year}


def test_a_later_record_does_not_join_two_earlier_ones():
    past = past_before(2019, YEARS, {})
    assert len(read_history(past.view).orgs) == 3
    # The 2019 record joins two of them. The return is credited to the one that took part last.
    called = {r.value["name"]: r.subject for r in past.view.select("participated")}
    came = took_part(past, 2019)
    assert called["Beta"] in came and called["Steady"] in came
    assert called["Alpha"] not in came


def test_years_after_the_target_change_neither_the_forecast_nor_the_score():
    """In 2022 a record joins Alpha and Beta. In 2019 only Alpha was back, and that must stay so."""
    before = [YEARS[0], YEARS[1], year(2018, OTHER), year(2019, ("Alpha", "https://alpha.test"), OTHER)]
    later = [*before, year(2022, ("Alpha", "https://beta.test"), OTHER)]
    short, whole = past_before(2019, before, {}), past_before(2019, later, {})
    assert rows(short) == rows(whole)
    assert took_part(short, 2019) == took_part(whole, 2019)
    called = {r.value["name"]: r.subject for r in whole.view.select("participated")}
    assert called["Alpha"] in took_part(whole, 2019)
    assert called["Beta"] not in took_part(whole, 2019)


def test_the_truth_can_keep_hand_made_links_that_the_forecast_did_without():
    years = [year(2017, ("Old Name", None)), year(2018, ("New Name", None))]
    links = {"link": [{"names": ["Old Name", "New Name"], "reason": "invented"}]}
    without = past_before(2018, years, {})
    assert all(name.startswith("first-time:") for name in took_part(without, 2018))
    scored = past_before(2018, years, {}, links)
    assert took_part(scored, 2018) == set(scored.view.subjects("participated"))


def test_first_timers_get_a_name_no_forecast_holds():
    past = past_before(2019, YEARS, {})
    [name] = [n for n in took_part(past, 2019) if n not in past.view.subjects("participated")]
    assert name.startswith("first-time:")


def test_theme_outcomes_follow_the_same_names():
    done = ThemeHistory(
        NOW, {2019: {"a": Counter(x=1), "b": Counter(x=2, y=1)}}, {2019: {"a": 1, "b": 3}}, {}
    )
    found = outcome_in(done, 2019, {"a": "one", "b": "one"}.get)
    assert found.projects == {2019: {"one": 4}}
    assert found.counts[2019]["one"] == Counter(x=3, y=1)
