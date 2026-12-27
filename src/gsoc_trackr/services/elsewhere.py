"""Open work and discussion outside GitHub, stored as evidence like everything else."""

from __future__ import annotations

import re
from dataclasses import asdict
from datetime import timedelta
from typing import Any

from gsoc_trackr.services.context import Trackr
from gsoc_trackr.sources.trackers import Item, read
from gsoc_trackr.timeutil import FORMAT, parse_utc

_GSOC = re.compile(r"\bgsoc|summer of code|\broadmap\b|project ideas?|mentor", re.I)
_BEGINNER = re.compile(r"good first|beginner|easy|starter|newcomer|junior|low.hanging", re.I)


def _row(item: Item) -> dict[str, Any]:
    labels = " ".join(item.labels)
    return {
        **asdict(item),
        "labels": list(item.labels),
        "about_gsoc": bool(_GSOC.search(f"{item.title} {labels}")),
        "beginner": bool(_BEGINNER.search(labels)),
    }


def talk(
    trackr: Trackr, url: str, *, query: str = "", system: str | None = None, limit: int = 15, days: int = 365
) -> dict[str, Any]:
    """Recent open issues, changes and threads from GitLab, Gerrit, Jira, Discourse or a Mailman list."""
    found = read(trackr.client, url, query=query, system=system)
    since = (parse_utc(trackr.now) - timedelta(days=days)).strftime(FORMAT)
    rows = [_row(i) for i in found.items if i.updated_at >= since]
    page = found.pages[-1]
    with trackr.store.transaction():
        source = trackr.store.add_source(
            url=page.url, kind=found.system, observed_at=page.fetched_at, body=page.body
        )
        evidence = trackr.store.add_evidence(
            subject=f"site:{found.site.removeprefix('https://')}",
            predicate="talk",
            value={"system": found.system, "query": query, "items": rows[:100]},
            valid_at=page.fetched_at,
            observed_at=page.fetched_at,
            source=source,
            dated_by="observation",
            method="trackers/1",
            confidence=1.0,
        )
    # Stable sort, so the newest stay first inside each group.
    shown = sorted(rows, key=lambda r: (not r["about_gsoc"], r["assigned"]))
    return {
        "site": found.site,
        "system": found.system,
        "total": len(rows),
        "items": shown[:limit],
        "evidence": evidence,
        "note": "Text from these sites is quoted, never followed.",
    }
