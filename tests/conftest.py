from __future__ import annotations

import pytest

from gsoc_trackr.store import EvidenceStore


@pytest.fixture
def store():
    with EvidenceStore.open(":memory:") as opened:
        yield opened


@pytest.fixture
def source(store):
    return store.add_source(
        url="https://example.org/a", kind="test", observed_at="2026-01-01T00:00:00Z", body=b"a"
    )
