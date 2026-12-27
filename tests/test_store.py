from __future__ import annotations

import sqlite3

import pytest

from gsoc_trackr.store import EvidenceStore, UnsupportedValueError
from gsoc_trackr.timeutil import to_utc

ARCHIVE = {"dated_by": "official_archive", "method": "test/1", "confidence": 1.0}


def add(store, source_id, **overrides):
    row = {
        "subject": "org:a",
        "predicate": "participated",
        "value": {"year": 2020},
        "valid_at": "2020-02-20",
        "observed_at": "2026-01-01T00:00:00Z",
        "source": source_id,
        **ARCHIVE,
        **overrides,
    }
    return store.add_evidence(**row)


def test_evidence_round_trips_with_its_source(store, source):
    row_id = add(store, source, quote="listed")
    row = store.evidence(row_id)
    assert row.value == {"year": 2020}
    assert row.valid_at == "2020-02-20T00:00:00Z"
    assert row.quote == "listed"
    assert store.source(row.source_id).url == "https://example.org/a"


def test_same_evidence_is_stored_once(store, source):
    assert add(store, source) == add(store, source)
    assert store.count("evidence") == 1


def test_same_source_body_is_stored_once(store):
    first = store.add_source(url="https://e.org", kind="t", observed_at="2026-01-01", body=b"x")
    again = store.add_source(url="https://e.org", kind="t", observed_at="2026-01-01", body=b"x")
    changed = store.add_source(url="https://e.org", kind="t", observed_at="2026-01-01", body=b"y")
    assert first == again != changed


def test_evidence_cannot_be_edited_or_deleted(store, source):
    add(store, source)
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        store.connection.execute("UPDATE evidence SET value = '1'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        store.connection.execute("DELETE FROM evidence")


@pytest.mark.parametrize(
    "bad",
    [
        {"confidence": 1.2},
        {"dated_by": "guess"},
        {"subject": "no-prefix"},
        {"source": 999},
        # A live observation cannot claim to have been true earlier than it was read.
        {"dated_by": "observation"},
    ],
)
def test_malformed_evidence_is_refused(store, source, bad):
    with pytest.raises((sqlite3.IntegrityError, ValueError)):
        add(store, source, **bad)


def test_naive_timestamps_are_refused():
    with pytest.raises(ValueError, match="time zone"):
        to_utc("2026-01-01T10:00:00")


def test_offsets_are_converted_to_utc():
    assert to_utc("2026-01-01T01:30:00+02:00") == "2025-12-31T23:30:00Z"


def test_retracted_evidence_disappears_from_views_but_is_kept(store, source):
    row_id = add(store, source)
    store.retract(row_id, reason="parser bug", at="2026-02-01")
    assert store.as_of("2026-03-01").select("participated") == []
    assert store.evidence(row_id).value == {"year": 2020}


def test_score_without_evidence_cannot_be_saved(store):
    with pytest.raises(UnsupportedValueError):
        store.add_score(
            subject="org:a", name="fit", as_of="2026-01-01", config={}, components=[("x", 1.0, 5.0, [])]
        )
    assert store.count("score") == 0


def test_score_written_around_the_api_is_not_readable(store):
    store.connection.execute(
        "INSERT INTO score (id, subject, name, as_of, computed_at, config_sha256, value)"
        " VALUES (1, 'org:a', 'fit', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z', 'x', 99)"
    )
    store.connection.execute("INSERT INTO score_component VALUES (1, 'typed_in', 1, 99)")
    assert store.scores("fit") == []


def test_score_is_the_weighted_sum_of_its_components(store, source):
    a = add(store, source)
    b = add(store, source, predicate="project_count", value=4)
    store.add_score(
        subject="org:a",
        name="fit",
        as_of="2026-01-01",
        config={"w": 1},
        components=[("history", 0.25, 0.8, [a]), ("size", 0.75, 0.4, [a, b])],
    )
    [score] = store.scores("fit")
    assert score.value == pytest.approx(0.5)
    assert score.components["size"].evidence_ids == (a, b)


def test_retracting_an_input_withdraws_the_score(store, source):
    a = add(store, source)
    store.add_score(
        subject="org:a", name="fit", as_of="2026-01-01", config={}, components=[("h", 1.0, 1.0, [a])]
    )
    store.retract(a, reason="wrong", at="2026-02-01")
    assert store.scores("fit") == []


def test_score_cannot_use_evidence_from_after_its_as_of(store, source):
    future = add(store, source, valid_at="2025-06-01", value={"year": 2025})
    with pytest.raises(UnsupportedValueError, match="as_of"):
        store.add_score(
            subject="org:a", name="fit", as_of="2025-01-01", config={}, components=[("h", 1.0, 1.0, [future])]
        )


def test_derived_evidence_records_its_inputs(store, source):
    a = add(store, source)
    b = add(store, source, value={"year": 2021}, valid_at="2021-03-09")
    derived = store.add_derived(
        subject="org:a", predicate="years", value=[2020, 2021], inputs=[a, b], method="test/1"
    )
    assert store.inputs_of(derived) == (a, b)
    # Knowable only once its latest input was.
    assert store.evidence(derived).valid_at == "2021-03-09T00:00:00Z"


def test_derived_evidence_needs_inputs(store):
    with pytest.raises(UnsupportedValueError):
        store.add_derived(subject="org:a", predicate="years", value=1, inputs=[], method="test/1")


def test_file_store_survives_reopening(tmp_path):
    path = tmp_path / "trackr.sqlite"
    with EvidenceStore.open(path) as first:
        src = first.add_source(url="https://e.org", kind="t", observed_at="2026-01-01", body=b"x")
        add(first, src)
    with EvidenceStore.open(path) as second:
        assert second.count("evidence") == 1
