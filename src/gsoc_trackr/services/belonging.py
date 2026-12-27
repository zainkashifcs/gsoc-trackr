"""Which organisation a repository belongs to. Its pages about GSoC can hold rules that the repository does not."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from gsoc_trackr.net import FetchError
from gsoc_trackr.net.together import side_by_side
from gsoc_trackr.repo.facts import fetch_repositories, repo_in_link
from gsoc_trackr.repo.links import application_guides
from gsoc_trackr.repo.names import elsewhere, split_name
from gsoc_trackr.repo.pages import read
from gsoc_trackr.services.coming import READ, coming
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.organisations import (
    LAST_ARCHIVED_YEAR,
    NEXT_YEAR,
    NoArchiveError,
    OrgCard,
    cards_of,
)
from gsoc_trackr.text import count

# Organisations that stopped taking part long ago say nothing about the coming year.
WITHIN_YEARS = 3
# One project in an account can be a contributor's own copy, and one link on an ideas page is often a reference
# to somebody else's work.
ENOUGH = 2
MAX_ASKED = 12
DAY = 86400


@dataclass(frozen=True, slots=True)
class Belonging:
    card: OrgCard
    why: str


@dataclass(frozen=True, slots=True)
class _Wanted:
    """What is looked for. Names are in small letters."""

    repo: str | None  # None if it is not on GitHub
    account: str

    def found_in(self, card: OrgCard, links: Mapping[str, int], named: int) -> tuple[int, str]:
        """How surely an organisation is behind the repository, and why. 0 if nothing says so."""
        if self.repo:
            if used := links.get(self.repo, 0):
                return 100 + used, f"{count(used, 'past project')} worked in it"
            pages = {(repo_in_link(a) or "/").split("/")[0].lower() for a in (card.ideas_url, card.website)}
            if self.account in pages:
                return 90, "its pages stand in the same account"
            beside = sum(n for link, n in links.items() if link.split("/")[0] == self.account)
            if named >= ENOUGH or (named and beside):
                return 60 + min(named, 20), "its ideas page names it"
            if beside >= ENOUGH:
                return 10 + min(beside, 40), f"{count(beside, 'past project')} worked in the same account"
        return (5, "its site has the same name") if _named_after(card.website, self.account) else (0, "")


def _named_after(address: str | None, account: str) -> bool:
    """Whether a site is named after an account, as djangoproject.com is after django."""
    host = (urlsplit(address or "").hostname or "").lower().removeprefix("www.")
    site = host.rpartition(".")[0].rpartition(".")[2]
    letters, wanted = (re.sub(r"[^a-z0-9]", "", x) for x in (site, account))
    return len(wanted) > 3 and letters.startswith(wanted)


def _links(trackr: Trackr) -> dict[str, Counter[str]]:
    """For each organisation, how many past projects link to each repository on GitHub."""
    links: dict[str, Counter[str]] = {}
    for row in trackr.view.select("project"):
        if link := repo_in_link(row.value["code_url"]):
            links.setdefault(row.subject, Counter())[link.lower()] += 1
    return links


def _by_former_name(trackr: Trackr, repo: str, links: Mapping[str, Mapping[str, int]]) -> str | None:
    """The organisation whose projects link to the repository under an earlier name, or to a copy of it."""
    name = repo.split("/")[1]
    alike = [(link, org) for org, found in links.items() for link in found if link.split("/")[1] == name]
    if not alike or not trackr.client.authenticated:
        return None
    try:
        facts = fetch_repositories(trackr.client, [link for link, _ in alike[:MAX_ASKED]])
    except FetchError:
        return None
    meant = Counter(
        org
        for link, org in alike
        if (f := facts.get(link)) and repo in (f.name.lower(), (f.parent or "").lower())
    )
    return max(meant, key=meant.__getitem__, default=None)


def pages_about_gsoc(trackr: Trackr, card: OrgCard) -> list[str]:
    """An organisation's pages for the coming year, if it has any yet, and its ideas page."""
    announced = coming(trackr, card, NEXT_YEAR)["pages"][:2]
    return list(dict.fromkeys([*announced, *filter(None, [card.ideas_url])]))


def application_pages(trackr: Trackr, card: OrgCard) -> list[dict[str, str]]:
    """The organisation's proposal template and guides for applicants, as its pages about GSoC link them."""
    documents = side_by_side(
        lambda url: read(trackr.client, url, max_age=DAY), pages_about_gsoc(trackr, card)
    )
    found = {
        address: text
        for pages in documents
        for d in pages
        for text, address in application_guides(d.url, d.body)
    }
    return [{"title": text, "url": address} for address, text in found.items()][:3]


def organisation_of(trackr: Trackr, repo: str) -> Belonging | None:
    """The organisation whose past projects, pages or site lead to a repository. None if nothing does clearly."""
    try:
        cards = cards_of(trackr)
    except NoArchiveError:
        return None
    cards = {org: c for org, c in cards.items() if c.years[-1] > LAST_ARCHIVED_YEAR - WITHIN_YEARS}
    if server := elsewhere(repo):
        wanted = _Wanted(None, server[1].split("/")[0].lower())
    else:
        wanted = _Wanted(repo.lower(), split_name(repo)[0].lower())
    links = {org: found for org, found in _links(trackr).items() if org in cards}
    named = {r.subject: r.value["repositories"].get(wanted.repo, 0) for r in trackr.view.select(READ)}
    sure, why, org = max(
        (*wanted.found_in(card, links.get(org, {}), named.get(org, 0)), org) for org, card in cards.items()
    )
    if sure:
        return Belonging(cards[org], why)
    former = _by_former_name(trackr, wanted.repo, links) if wanted.repo else None
    return Belonging(cards[former], "past projects worked in it under another name") if former else None
