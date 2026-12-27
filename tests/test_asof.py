"""The forecaster must not be able to see past its as_of date."""

from __future__ import annotations

import sqlite3

import pytest

OFFICIAL = {"dated_by": "official_archive", "method": "test/1", "confidence": 1.0}


@pytest.fixture
def planted(store, source):
    def plant(year, valid_at, **extra):
        return store.add_evidence(
            **{
                "subject": "org:a",
                "predicate": "participated",
                "value": {"year": year},
                "valid_at": valid_at,
                "observed_at": "2026-01-01T00:00:00Z",
                "source": source,
                **OFFICIAL,
                **extra,
            }
        )

    plant(2020, "2020-02-20")
    plant(2021, "2021-03-09")
    return plant


def years(view):
    return [row.value["year"] for row in view.select("participated")]


def test_view_hides_rows_that_became_true_later(store, planted):
    assert years(store.as_of("2020-12-25")) == [2020]
    assert years(store.as_of("2021-12-25")) == [2020, 2021]


def test_boundary_instant_is_visible(store, planted):
    assert years(store.as_of("2021-03-09T00:00:00Z")) == [2020, 2021]
    assert years(store.as_of("2021-03-08T23:59:59Z")) == [2020]


def test_live_observation_is_not_evidence_about_the_past(store, planted, source):
    store.add_evidence(
        subject="org:a",
        predicate="ideas_page",
        value="2027 ideas",
        valid_at="2026-01-01",
        observed_at="2026-01-01",
        source=source,
        dated_by="observation",
        method="test/1",
        confidence=1.0,
    )
    assert store.as_of("2025-12-25").select("ideas_page") == []
    assert len(store.as_of("2026-01-01").select("ideas_page")) == 1


def test_derived_row_inherits_the_latest_date_of_its_inputs(store, planted):
    late = planted(2025, "2025-02-27")
    early = planted(2019, "2019-02-26")
    store.add_derived(subject="org:a", predicate="n", value=2, inputs=[early, late], method="t/1")
    assert store.as_of("2024-12-25").select("n") == []


def test_view_has_no_route_to_the_raw_connection(store, planted):
    view = store.as_of("2020-12-25")
    exposed = [name for name in dir(view) if not name.startswith("_")]
    assert exposed == ["as_of", "select", "subjects"]


def test_view_cannot_be_moved_forward(store, planted):
    view = store.as_of("2020-12-25")
    with pytest.raises(AttributeError):
        view.as_of = "2030-01-01T00:00:00Z"


def test_unverified_rows_are_excluded_unless_asked_for(store, planted):
    planted(2018, "2018-02-12", status="unverified")
    view = store.as_of("2020-12-25")
    assert years(view) == [2020]
    assert [r.value["year"] for r in view.select("participated", include_unverified=True)] == [2018, 2020]


def test_select_orders_by_subject_then_time(store, planted):
    planted(2017, "2017-02-27", subject="org:0")
    rows = store.as_of("2021-12-25").select("participated")
    assert [(r.subject, r.value["year"]) for r in rows] == [("org:0", 2017), ("org:a", 2020), ("org:a", 2021)]


def test_schema_blocks_backdating_a_live_observation(store, source):
    with pytest.raises(sqlite3.IntegrityError):
        store.connection.execute(
            "INSERT INTO evidence (subject, predicate, value, valid_at, observed_at, dated_by, source_id,"
            " method, confidence, status, digest) VALUES ('org:a','p','1','2020-01-01T00:00:00Z',"
            "'2026-01-01T00:00:00Z','observation',1,'t',1,'verified','d')"
        )


def test_prefix_selects_related_subjects_only(store, planted):
    planted(2019, "2019-02-26", subject="org:ab")
    planted(2019, "2019-02-26", subject="org:b")
    rows = store.as_of("2021-12-25").select("participated", prefix="org:a")
    assert {r.subject for r in rows} == {"org:a", "org:ab"}
