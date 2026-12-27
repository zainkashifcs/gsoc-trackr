"""What organisations say about the coming year, read at most once a day and stored with quotations."""

from __future__ import annotations

import json
from collections import Counter
from contextlib import closing
from typing import TYPE_CHECKING, Any

from gsoc_trackr.net.together import side_by_side
from gsoc_trackr.repo.facts import repo_in_link
from gsoc_trackr.sources.coming import METHOD, Reading, read_coming
from gsoc_trackr.timeutil import parse_utc

if TYPE_CHECKING:
    from collections.abc import Iterable

    from gsoc_trackr.services.context import Trackr
    from gsoc_trackr.services.organisations import OrgCard

SAID, READ = "coming_year", "coming_read"
HOURS = 24
# Sentences of these kinds count against an organisation, because an application there may be in vain.
AGAINST = ("refusal", "limit")


# With fewer, the account may be that of a student whose reports two projects link to.
ENOUGH_PROJECTS = 3


def account_of(trackr: Trackr, card: OrgCard) -> str | None:
    """The GitHub account of an organisation: where its ideas are, or where most of its projects worked."""
    for address in (card.ideas_url, card.website):
        if name := repo_in_link(address):
            return name.split("/")[0]
    known = trackr.view.select("gsoc_repositories", f"org:{card.id}")
    counts: Counter[str] = Counter()
    for row in known[-1].value["repositories"] if known else ():
        counts[row["repo"].split("/")[0]] += row["projects"]
    [(name, number)] = counts.most_common(1) or [("", 0)]
    return name if number >= ENOUGH_PROJECTS and 2 * number > counts.total() else None


def _store(trackr: Trackr, card: OrgCard, year: int, owner: str | None, found: Reading) -> None:
    store, subject = trackr.store, f"org:{card.id}"
    now = trackr.now
    common = {"subject": subject, "observed_at": now, "method": METHOD}
    with store.transaction():
        sources = {
            d.url: store.add_source(
                url=d.url, kind="organisation_page", observed_at=d.fetched_at, body=d.body.encode()
            )
            for d in found.documents
        }
        ids = []
        for s in found.said:
            dates = {"valid_at": now, "dated_by": "observation"}
            if s.url not in sources:  # a title found by the search, which has a date of its own
                body = json.dumps([s.quote, s.at]).encode()
                sources[s.url] = store.add_source(
                    url=s.url, kind="github_graphql", observed_at=now, body=body
                )
                dates = {"valid_at": s.at, "dated_by": "server_timestamp"}
            value = {"year": year, "about": s.about, "url": s.url, "at": s.at}
            ids.append(
                store.add_evidence(
                    predicate=SAID, value=value, source=sources[s.url], confidence=0.8, quote=s.quote,
                    **dates, **common,
                )
            )  # fmt: skip
        value = {
            "year": year,
            "owner": owner,
            "read": [d.url for d in found.documents],
            "pages": list(found.pages),
            "repositories": dict(found.repositories),
            "said": ids,
        }
        store.add_evidence(
            predicate=READ, value=value, valid_at=now, dated_by="observation",
            source=next(iter(sources.values())), confidence=1.0, **common,
        )  # fmt: skip


def _known(trackr: Trackr, card: OrgCard, year: int, owner: str | None) -> dict[str, Any] | None:
    """The last reading, if it is from today and looked at least as far as this one would."""
    rows = [r for r in trackr.view.select(READ, f"org:{card.id}") if r.value["year"] == year]
    if not rows or rows[-1].method != METHOD or (owner and rows[-1].value["owner"] != owner):
        return None
    age = parse_utc(trackr.now) - parse_utc(rows[-1].observed_at)
    return {**rows[-1].value, "evidence": rows[-1].id} if age.total_seconds() < HOURS * 3600 else None


def coming(trackr: Trackr, card: OrgCard, year: int) -> dict[str, Any]:
    """Pages for the year, what they say about taking part, and the repositories the ideas pages name."""
    owner = account_of(trackr, card)
    known = _known(trackr, card, year, owner)
    if known is None:
        found = read_coming(trackr.client, card.ideas_url, year, own=[card.website], owner=owner)
        if found.documents or found.said:
            _store(trackr, card, year, owner, found)
            known = _known(trackr, card, year, owner)
    if known is None:
        return {"year": year, "read": [], "pages": [], "said": [], "repositories": {}, "evidence": None}
    rows = [trackr.store.evidence(i) for i in known["said"]]
    said = [
        {"about": r.value["about"], "quote": r.quote, "url": r.value["url"], "at": r.value["at"][:10],
         "evidence": r.id}
        for r in rows
    ]  # fmt: skip
    return {**{k: known[k] for k in ("year", "read", "pages", "repositories", "evidence")}, "said": said}


def coming_for(trackr: Trackr, cards: Iterable[OrgCard], year: int) -> list[dict[str, Any]]:
    """The same for several organisations at once."""

    def one(card: OrgCard) -> dict[str, Any]:
        with closing(trackr.twin()) as own:
            return coming(own, card, year)

    return side_by_side(one, cards)
