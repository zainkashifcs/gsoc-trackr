"""A made-up archive with known behaviour. Forecast tests must never use the real one."""

from __future__ import annotations

import random

from gsoc_trackr.sources.calendar import dates_for


def fill(store, *, years=range(2009, 2023), pool=60, seed=1, keep=None, skip_year=None, counts_from=0):
    """Write a synthetic history. Organisations with many projects tend to stay.

    As in the real archive, project counts can be missing before ``counts_from``.
    """
    rng = random.Random(seed)
    source = store.add_source(url="https://synthetic.test", kind="test", observed_at="2026-12-25", body=b"s")
    size = {i: rng.choice([1, 2, 8, 12]) for i in range(pool)}
    present = {i for i in range(pool) if rng.random() < 0.6}
    for year in years:
        if year != skip_year:
            for i in sorted(present):
                add_year(store, source, f"org:o{i:03d}", year, size[i] if year >= counts_from else None)
        stay = {i for i in present if rng.random() < (keep or (0.9 if size[i] > 4 else 0.55))}
        present = stay | {i for i in range(pool) if i not in present and rng.random() < 0.25}
    return source


def add_year(store, source, org, year, projects, valid_at=None):
    dates = dates_for(year) if valid_at is None else None
    common = {
        "subject": org,
        "observed_at": "2026-12-25",
        "source": source,
        "dated_by": "official_archive",
        "method": "synthetic/1",
        "confidence": 1.0,
    }
    store.add_evidence(
        predicate="participated",
        value={"year": year},
        valid_at=valid_at or dates.organisations_public,
        **common,
    )
    if projects is not None:
        store.add_evidence(
            predicate="project_count",
            value={"year": year, "count": projects},
            valid_at=valid_at or dates.projects_public,
            **common,
        )
