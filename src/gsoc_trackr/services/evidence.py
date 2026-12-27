"""Show where a stored value came from."""

from __future__ import annotations

from typing import Any

from gsoc_trackr.services.context import Trackr, TrackrError
from gsoc_trackr.services.organisations import project_page


def lookup(trackr: Trackr, evidence_id: int) -> dict[str, Any]:
    """One evidence row with its source. Numbers in square brackets elsewhere are these ids."""
    try:
        row = trackr.store.evidence(evidence_id)
    except KeyError as error:
        raise TrackrError(f"There is no evidence row {evidence_id}.") from error
    source = trackr.store.source(row.source_id)
    inputs = trackr.store.inputs_of(evidence_id)
    value = str(row.value)
    return {
        "id": row.id,
        "subject": row.subject,
        "predicate": row.predicate,
        "value": value if len(value) <= 1500 else value[:1500] + " ...",
        "quote": row.quote,
        "public_since": row.valid_at,
        "read_at": row.observed_at,
        "dated_by": row.dated_by,
        "status": row.status,
        "confidence": row.confidence,
        "method": row.method,
        "source": source.url,
        # The archive is read as data. This is the page that shows the same project to people.
        "page": project_page(row.value["year"], row.value["id"]) if row.predicate == "project" else None,
        "source_sha256": source.sha256,
        "computed_from": f"{len(inputs)} rows, first {list(inputs[:10])}" if inputs else None,
    }
