"""The published list of organisations for the running year. Empty until Google announces it."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from gsoc_trackr.identity import OrgRecord, resolve
from gsoc_trackr.net import Client
from gsoc_trackr.sources.archive import load_overrides, parse_organisations
from gsoc_trackr.store import AsOfView, EvidenceStore

URL = "https://summerofcode.withgoogle.com/api/program/{year}/organizations/"
METHOD = "announcement/1"


def _archived(view: AsOfView) -> list[tuple[OrgRecord, str]]:
    from gsoc_trackr.sources.archive import FIRST_STABLE_SLUG_YEAR

    rows = []
    for r in view.select("participated"):
        value = r.value
        slug = value["archive_key"] if value["year"] >= FIRST_STABLE_SLUG_YEAR else None
        record = OrgRecord(value["year"], value["archive_key"], value["name"], slug, value["website"])
        rows.append((record, r.subject))
    return rows


def link(
    archived: Iterable[tuple[OrgRecord, str]], published: Iterable[OrgRecord], overrides: Mapping[str, Any]
) -> dict[str, str | None]:
    """Published key -> known organisation id, or None for a first-timer. Ids already in use are kept."""
    archived, published = list(archived), list(published)
    merged = resolve([*(r for r, _ in archived), *published], overrides).org_ids
    known = {merged[(r.year, r.key)]: subject for r, subject in archived}
    return {r.key: known.get(merged[(r.year, r.key)]) for r in published}


def collect_announcement(
    client: Client, store: EvidenceStore, year: int, *, max_age: float = 3600
) -> dict[str, Any] | None:
    """Store the list once it is there. Returns None while it is still empty."""
    reply = client.get(URL.format(year=year), max_age=max_age)
    organisations = parse_organisations(year, reply.body) if reply.json() else ()
    if not organisations:
        return None
    ids = link(
        _archived(store.as_of(reply.fetched_at)), [o.record() for o in organisations], load_overrides()
    )
    value = {
        "year": year,
        "organisations": sorted(i for i in ids.values() if i),
        "first_timers": sorted(o.name for o in organisations if ids[o.key] is None),
        "ideas": {ids[o.key] or f"new:{o.key}": o.ideas_url for o in organisations},
    }
    with store.transaction():
        source = store.add_source(
            url=reply.url, kind="official_page", observed_at=reply.fetched_at, body=reply.body
        )
        evidence = store.add_evidence(
            subject=f"programme:gsoc:{year}", predicate="announced", value=value, valid_at=reply.fetched_at,
            observed_at=reply.fetched_at, source=source, dated_by="observation", method=METHOD, confidence=1.0,
        )  # fmt: skip
    return {
        "organisations": len(organisations),
        "first_timers": len(value["first_timers"]),
        "evidence": evidence,
    }
