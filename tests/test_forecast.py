"""Model behaviour and the four leakage tests the protocol requires. Synthetic data only."""

from __future__ import annotations

import random
from dataclasses import replace

import pytest

from gsoc_trackr.forecast import models
from gsoc_trackr.forecast.backtest import compare_years, outcomes_for, run_models, score_year, summarise
from gsoc_trackr.forecast.history import DORMANT, INCUMBENT, longest_streak, read_history, rows_at, streak
from gsoc_trackr.forecast.models import MODELS, first_timer_count, retention_interval, trackr_v1
from gsoc_trackr.sources.calendar import forecast_as_of
from gsoc_trackr.store import EvidenceStore
from synthetic import add_year, fill

TARGET = 2018


@pytest.fixture(scope="module")
def small_grid():
    patch = pytest.MonkeyPatch()
    patch.setattr(models, "PENALTIES", (1.0, 10.0))
    patch.setattr(models, "HALF_LIVES", (6.0,))
    yield
    patch.undo()


@pytest.fixture
def filled(store):
    fill(store)
    return store


def forecast(store, name, target=TARGET):
    return MODELS[name](read_history(store.as_of(forecast_as_of(target))), target)


def test_streaks():
    assert streak((2015, 2016, 2018), 2016) == 2
    assert streak((2015, 2016, 2018), 2017) == 0
    assert longest_streak((2010, 2012, 2013, 2014, 2020)) == 3


def test_rows_use_only_years_up_to_their_origin(filled):
    full = read_history(filled.as_of("2022-12-25"))
    early = read_history(filled.as_of(forecast_as_of(2016)))
    assert rows_at(full, 2015) == rows_at(early, 2015)


# The four leakage tests of PROTOCOL.md section 3


@pytest.mark.parametrize("name", sorted(MODELS))
def test_planted_future_rows_do_not_change_a_forecast(filled, small_grid, name):
    before = forecast(filled, name)
    source = filled.add_source(url="https://future.test", kind="t", observed_at="2026-12-25", body=b"f")
    for i in range(60):
        add_year(filled, source, f"org:o{i:03d}", TARGET, 99)
        add_year(filled, source, f"org:new{i}", TARGET, 99)
    assert forecast(filled, name) == before


@pytest.mark.parametrize("name", sorted(MODELS))
def test_deleting_the_future_does_not_change_a_forecast(filled, small_grid, name):
    with EvidenceStore.open(":memory:") as past:
        fill(past, years=range(2009, TARGET))
        a, b = forecast(filled, name), forecast(past, name)
    assert a == b


@pytest.mark.parametrize("name", sorted(MODELS))
def test_shuffled_outcomes_do_not_change_a_forecast(filled, small_grid, name):
    with EvidenceStore.open(":memory:") as other:
        fill(other, skip_year=TARGET)
        source = other.add_source(url="https://s.test", kind="t", observed_at="2026-12-25", body=b"s")
        for i in range(0, 60, 2):
            add_year(other, source, f"org:o{i:03d}", TARGET, 1)
        assert forecast(other, name) == forecast(filled, name)


def test_forecasters_receive_no_store(filled):
    history = read_history(filled.as_of(forecast_as_of(TARGET)))
    assert max(max(o.years) for o in history.orgs) == TARGET - 1
    assert not hasattr(history, "store")
    with pytest.raises(ValueError, match="needs"):
        trackr_v1(history, TARGET + 1)
    with pytest.raises(ValueError, match="needs"):
        MODELS["B1"](history, TARGET - 1)


# Behaviour


both_versions = pytest.mark.parametrize("name", [models.TRACKR_V1, models.TRACKR_V2])


@both_versions
def test_model_learns_that_large_organisations_stay(filled, small_grid, name):
    result = forecast(filled, name, 2022)
    sizes = {r.subject: r.value["count"] for r in filled.as_of("2021-12-25").select("project_count")}
    p = {True: [], False: []}
    for f in result.forecasts:
        if f.stratum == INCUMBENT:
            p[sizes[f.org] > 4].append(f.probability)
    assert min(sum(p[True]) / len(p[True]), 0.99) > sum(p[False]) / len(p[False]) + 0.15


@both_versions
def test_probabilities_lie_inside_their_ranges(filled, small_grid, name):
    for f in forecast(filled, name).forecasts:
        assert 0 < f.low <= f.probability <= f.high < 1
        assert f.stratum in (INCUMBENT, DORMANT)


@both_versions
def test_same_input_gives_identical_output(filled, small_grid, name):
    assert forecast(filled, name) == forecast(filled, name)


def test_v2_uses_the_registered_features_only(filled):
    made = forecast(filled, models.TRACKR_V2)
    assert made.settings[INCUMBENT]["features"] == ("log_total_years", "log_projects")
    assert made.settings["dormant"]["features"] == (
        "log_years_absent",
        "log_total_years",
        "log_last_projects",
    )
    for stratum, columns in ((INCUMBENT, 2), ("dormant", 3)):
        assert len(made.settings[stratum]["beta"]) == columns + 1
    assert (made.settings[INCUMBENT]["penalty"], made.settings[INCUMBENT]["half_life"]) == (10.0, None)
    assert (made.settings["dormant"]["penalty"], made.settings["dormant"]["half_life"]) == (10.0, 3.0)


def test_persistence_repeats_last_year(filled):
    last = outcomes_for(filled.as_of("2026-01-01"), TARGET - 1)
    for f in forecast(filled, "B0").forecasts:
        assert f.probability == (0.99 if f.org in last else 0.01)


def test_base_rate_matches_a_hand_count(store):
    source = store.add_source(url="https://h.test", kind="t", observed_at="2026-12-25", body=b"h")
    for org, years in {"org:a": (2009, 2010, 2011), "org:b": (2009, 2011), "org:c": (2009, 2010)}.items():
        for year in years:
            add_year(store, source, org, year, 1)
    # Incumbent transitions known by December 2011: 2009 kept 2 of 3, 2010 kept 1 of 2.
    # Dormant: b was away in 2010 and returned, 1 of 1.
    rates = forecast(store, "B1", 2012).settings["rates"]
    assert rates[INCUMBENT] == pytest.approx((3 + 1) / (5 + 2))
    assert rates[DORMANT] == pytest.approx((1 + 1) / (1 + 2))


def retention(store, target=TARGET, name=models.TRACKR_V1):
    history = read_history(store.as_of(forecast_as_of(target)))
    return retention_interval(history, MODELS[name](history, target), draws=1000)


@both_versions
def test_retention_interval_brackets_the_mean(filled, small_grid, name):
    mean, low, high = retention(filled, name=name)
    assert 0 < low < mean < high < 1
    assert retention(filled, name=name) == (mean, low, high)


def test_project_counts_that_start_late_do_not_widen_the_retention_range(store, small_grid):
    """Until 2016 the archive has no project counts. A column without information in training must not
    turn into an unbounded error in the first year that has it."""
    fill(store, counts_from=2016, pool=200)
    for target in (2017, 2018):
        mean, low, high = retention(store, target)
        assert low < mean < high
        assert high - low < 0.25


def test_a_year_effect_widens_the_retention_range(filled, small_grid):
    history = read_history(filled.as_of(forecast_as_of(TARGET)))
    made = trackr_v1(history, TARGET)

    def width(sd):
        settings = {**made.settings, INCUMBENT: {**made.settings[INCUMBENT], "year_sd": sd}}
        _, low, high = retention_interval(history, replace(made, settings=settings), draws=1000)
        return high - low

    assert width(0.0) < width(0.5) < width(1.0)


def test_the_year_effect_is_found_without_bias(monkeypatch):
    """Simulated years with a known spread, seen through 150 organisations each."""
    rng = random.Random(3)
    etas = [rng.gauss(1.0, 1.0) for _ in range(150)]

    def one_step(*_):
        shift = rng.gauss(0, 0.6)
        return etas, [0.0] * len(etas), [int(rng.random() < models.sigmoid(e + shift)) for e in etas]

    monkeypatch.setattr(models, "_one_step", one_step)
    found = [models._year_sd(None, INCUMBENT, 2025, None) ** 2 for _ in range(150)]
    assert sum(found) / len(found) == pytest.approx(0.36, abs=0.05)


def test_summary_compares_models_year_by_year(filled, small_grid):
    targets = (2017, 2018, 2019)
    runs = run_models({y: filled.as_of(forecast_as_of(y)) for y in targets})
    later = filled.as_of("2026-01-01")
    outcomes = {y: outcomes_for(later, y) for y in targets}
    summary = summarise(runs, outcomes, models.TRACKR, ("B0", "B1", "B2", "B3"))
    incumbents = summary["strata"][INCUMBENT]
    assert incumbents["comparisons"]["brier"]["B0"]["years"] == 3
    versus = incumbents["comparisons"]["brier"]["B1"]
    gap = incumbents["models"][models.TRACKR]["brier"] - incumbents["models"]["B1"]["brier"]
    assert versus["mean"] == pytest.approx(gap)
    part = compare_years(incumbents["models"], models.TRACKR, (2018, 2019))
    assert part["comparisons"]["B1"]["years"] == 2
    assert part["brier"]["B1"] == pytest.approx(
        sum(r["brier"] for r in incumbents["models"]["B1"]["yearly"][1:]) / 2
    )
    assert summary["coverage"][2017]["accepted"] == len(outcomes[2017])
    [first, *_] = score_year(runs[("B0", 2017)], outcomes[2017])
    assert first.stratum == INCUMBENT and first.n > 0


def test_first_timer_count_uses_the_last_five_years(store):
    source = store.add_source(url="https://s.test", kind="t", observed_at="2026-12-25", body=b"x")
    for year, count in zip(range(2012, 2018), (50, 4, 6, 8, 10, 12), strict=True):
        for i in range(count):
            add_year(store, source, f"org:y{year}n{i}", year, 1)
    centre, low, high = first_timer_count(read_history(store.as_of(forecast_as_of(2018))))
    assert centre == 8
    assert high - centre == pytest.approx(1.533 * 10**0.5 * 1.2**0.5)
    assert low == pytest.approx(16 - high)


@pytest.mark.parametrize(
    ("etas", "returned"),
    [
        ([6.0] * 160 + [-1.0] * 12, 121),  # Newton's method alone runs away here, as it did for 2014
        ([4.0] * 134, 83),
        ([5.0] * 200, 0),
        ([-5.0] * 200, 200),
        ([0.3, -0.2, 1.0], 2),
    ],
)
def test_the_year_shift_solves_its_equation(etas, returned):
    outcomes = [1] * returned + [0] * (len(etas) - returned)
    shift, k = models._year_shift(etas, outcomes)
    ps = [models.sigmoid(e + shift) for e in etas]
    assert returned - sum(ps) - shift / 4 == pytest.approx(0, abs=1e-6)
    information = sum(p * (1 - p) for p in ps)
    assert k == pytest.approx(information / (information + 0.25), rel=1e-6)


def test_one_bad_year_does_not_drown_the_forecast(monkeypatch):
    """Years in which nearly every sure thing failed must give a year effect of a sensible size."""
    sure = ([5.0] * 170, [0.0] * 170, [1] * 120 + [0] * 50)
    usual = ([1.0] * 170, [0.0] * 170, [1] * 124 + [0] * 46)
    monkeypatch.setattr(
        models, "_one_step", lambda key, stratum, origin, setting: sure if origin < 2015 else usual
    )
    assert models._year_sd(None, INCUMBENT, 2025, None) < 3
