from __future__ import annotations

import json
from pathlib import Path

import pytest

from gsoc_trackr import render
from gsoc_trackr.forecast.history import History, OrgHistory
from gsoc_trackr.forecast.record import TESTED, alike, trial
from gsoc_trackr.services.organisations import trial_of

RESULT = Path(__file__).parents[1] / "benchmarks" / "results" / "forecast-2026-12-26T052558Z.json"


def org(name, years, projects=5):
    return OrgHistory(name, tuple(years), dict.fromkeys(years, projects), ())


def test_cases_with_the_same_record_are_counted_by_hand():
    # Three organisations took part in 2020 for the first time with five projects. Two came back.
    history = History(
        "2100-01-01",
        2023,
        2020,
        (
            org("a", [2020, 2021]),
            org("b", [2020, 2021]),
            org("c", [2020]),
            org("new", [2023]),
            org("big", [2023], 40),
        ),
    )
    found = alike(history)
    assert (found["new"].cases, found["new"].returned) == (3, 2)
    assert found["new"].record == "1 year in all and 3 to 5 projects in the last one"
    assert "big" not in found  # nobody had that record before
    assert "a" not in found  # nobody had been away for two years before 2023


def test_years_away_are_a_record_of_their_own():
    history = History(
        "2100-01-01", 2022, 2019, (org("back", [2019, 2021]), org("gone", [2019]), org("now", [2020, 2021]))
    )
    # In 2020 two had been away for one year, and one of them came back.
    found = alike(history)
    assert "now" not in found  # two years in all and then one away had not happened before
    history = History("2100-01-01", 2022, 2019, (*history.orgs, org("late", [2021])))
    late = alike(history)["late"]
    assert (late.cases, late.returned) == (2, 1)
    assert late.record == "1 year in all and absent for 1 year"


def test_projects_that_were_not_counted_give_no_case():
    unknown = OrgHistory("x", (2020, 2021), {}, ())
    assert alike(History("2100-01-01", 2021, 2020, (unknown,))) == {}


def test_the_test_figures_are_those_of_the_result_file():
    models = json.loads(RESULT.read_text(encoding="utf-8"))["result"]["strata"]["all"]["models"]
    bins = models["radar-v2"]["reliability"]
    assert [(round(b["n"]), pytest.approx(b["observed"], abs=0.0006)) for b in bins] == [
        (n, share) for _, _, n, share in TESTED
    ]
    assert [b["bin"] for b in bins] == [f"{low}-{high}" for low, high, _, _ in TESTED]


def test_a_chance_finds_its_row():
    assert trial(0.94)[2:] == (179, 0.944)
    assert trial(1.0)[0] == 0.9
    assert trial(0.9)[0] == 0.9
    assert trial(0.0)[1] == 0.1
    assert [r["forecasts"] for r in trial_of([0.95, 0.85, 0.93])] == [179, 485]


def test_basis_and_test_are_said_in_words():
    said = render.basis(
        {"record": "1 year in all and 3 to 5 projects in the last one", "cases": 3, "share": 2 / 3}
    )
    assert (
        said
        == "of 3 earlier cases with 1 year in all and 3 to 5 projects in the last one, 67% took part the next year"
    )
    assert "no earlier organisation" in render.basis(None)
    assert "of 179 forecasts from 90% to 100%, 94% came true" in render.trial(trial_of([0.95]))
