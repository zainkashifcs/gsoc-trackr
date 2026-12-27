"""What an organisation's own pages say about the coming year, and which repositories they name.

Nothing here changes a chance. The sentences are shown beside it, because an announcement can be newer
than any record in the archive.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from gsoc_trackr.net import Client, FetchError
from gsoc_trackr.net.together import side_by_side
from gsoc_trackr.repo.facts import repo_in_link
from gsoc_trackr.repo.links import Place, links, own_places
from gsoc_trackr.repo.names import is_paperwork
from gsoc_trackr.repo.pages import DAY, Document, is_listing, page
from gsoc_trackr.repo.passages import Passage, passages_of

METHOD = "coming-year/3"
MAX_LINKS, MAX_SINGLE = 2, 12
MEANINGS = ("refusal", "limit", "takes part", "mention")
_GSOC = re.compile(r"gsoc|summer[-_ ]?of[-_ ]?code", re.I)
_YEARS = re.compile(r"20[12]\d")
# The pages of GitHub that can describe one idea.
_ON_GITHUB = re.compile(r"/(?:blob|wiki)/|/(?:issues|discussions)/\d")
_SUBJECT = re.compile(
    r"gsoc|summer[-_ ]?of[-_ ]?code|\bideas?\b|\bmentor|\bproposals?\b|\bapplications?\b", re.I
)
_WORK = r"(?:participat|tak(?:e|ing) part|apply|join|host)\w*"
_THIS_YEAR = re.compile(r"gsoc|summer[-_ ]?of[-_ ]?code|20[2-9]\d|\bthis year\b|\bprogram(?:me)?\b", re.I)
_WE_DO_NOT = re.compile(
    r"\bno (?:gsoc|google summer|summer of code)\b"
    r"|\b(?:will not|won['’]t|are not|is not|aren['’]t|isn['’]t|not planning to|not going to|decided not to"
    rf"|decided against|no longer|cannot|unable to|not able to)\b[^.]{{0,30}}?\b{_WORK}",
    re.I,
)
_LIMIT = re.compile(
    r"\binvit(?:e|ation)[- ]only\b|\bby invitation\b|\bclosed process\b"
    r"|\bunsolicited\b[^.]{0,30}\b(?:proposals?|applications?|applicants?)\b"
    r"|\b(?:only|exclusively)\b[^.]{0,60}\b(?:existing|returning|former|past|previous|current)\b[^.]{0,30}"
    r"\b(?:contributors?|participants?|applicants?|students?)\b"
    r"|\bnot (?:accept|consider|tak)\w*\b[^.]{0,30}\b(?:new|external|outside)\b[^.]{0,20}"
    r"\b(?:contributors?|applicants?|proposals?|students?|mentees?)\b",
    re.I,
)
_TAKES_PART = re.compile(
    r"\bmentor(?:ing)? organi[sz]ation\b"
    rf"|\b(?:will|plans? to|planning to|intends? to|going to)\b[^.]{{0,20}}?\b{_WORK}"
    r"|\b(?:is|are) (?:participating|applying|taking part)\b",
    re.I,
)
# A sentence about them is a rule for applicants and says nothing about the organisation.
_APPLICANTS = re.compile(
    r"\b(?:you|your|students?|contributors?|applicants?|candidates|participants?|mentees?|those|who)\b", re.I
)
_PROJECT_PEOPLE = frozenset(["MEMBER", "OWNER", "COLLABORATOR"])
_TITLES = """query($q: String!) { rateLimit { remaining resetAt cost }
  issues: search(query: $q, type: ISSUE, first: 15) { nodes {
    ... on Issue { title url createdAt authorAssociation }
    ... on PullRequest { title url createdAt authorAssociation } } }
  talks: search(query: $q, type: DISCUSSION, first: 15) { nodes {
    ... on Discussion { title url createdAt authorAssociation } } } }"""


@dataclass(frozen=True, slots=True)
class Said:
    about: str  # one of MEANINGS
    quote: str
    url: str
    at: str  # when it was written if that is known, otherwise when it was read


@dataclass(frozen=True, slots=True)
class Reading:
    documents: tuple[Document, ...] = ()
    pages: tuple[str, ...] = ()  # those written for the coming year
    said: tuple[Said, ...] = ()
    repositories: Mapping[str, int] = field(default_factory=dict)  # links to each, by name in small letters


def next_year_addresses(address: str, year: int) -> list[str]:
    """The same address with the coming year in place of an earlier one."""
    found = address
    for past in range(year - 4, year):
        found = re.sub(rf"(?<!\d){past}(?!\d)", str(year), found)
        found = re.sub(rf"(?i)((?:gsoc|soc|ideas)[-_]?){past % 100}(?!\d)", rf"\g<1>{year % 100}", found)
    return [] if found == address else [found]


def meaning(text: str) -> str:
    """What a sentence about the coming year says of the organisation. A reading aid, so always quote it."""
    for name, pattern in (("refusal", _WE_DO_NOT), ("limit", _LIMIT), ("takes part", _TAKES_PART)):
        found = pattern.search(text)
        if found and name == "limit":
            return name
        if found and _THIS_YEAR.search(text) and not _APPLICANTS.search(text[: found.start()]):
            return name
    return "mention"


def _names(year: int, text: str) -> bool:
    return bool(re.search(rf"(?<!\d){year}(?!\d)|gsoc[-_ ]?{year % 100}(?!\d)", text, re.I))


def _is_about(document: Document, passages: list[Passage], year: int) -> bool:
    """Whether the whole page is about GSoC in that year, by its address or its first heading."""
    heading = next((p.text for p in passages if p.text == p.heading), "")
    return any(_names(year, t) and _GSOC.search(t) for t in (document.url, heading))


def _statements(document: Document, year: int) -> list[Said]:
    passages = [
        p for p in passages_of(document.body, document.content_type, document.path or "") if not p.hidden
    ]
    whole = _is_about(document, passages, year)
    found = []
    for p in passages:
        about = meaning(p.text)
        named = _names(year, p.text) and _SUBJECT.search(f"{p.heading} {p.text}")
        if _YEARS.search(p.text) and not _names(year, p.text):
            continue  # what was decided for another year
        if (whole and about in ("refusal", "limit")) or (named and (about != "mention" or _is_sentence(p))):
            found.append(Said(about, p.text, document.url, document.fetched_at))
    return found


def _is_sentence(passage: Passage) -> bool:
    """Titles, dates, menus, tables and lists of links name the year without saying anything."""
    text = passage.text
    aside = re.search(r"\]\(|\||&nbsp;|\[\[|\blast modified\b", text)
    ends = re.search(r"[.!?…][\"'”’)\]*_\s]*$", text)
    return text != passage.heading and len(text.split()) > 4 and bool(ends) and not aside


def _visible(document: Document) -> set[str]:
    return {
        p.text for p in passages_of(document.body, document.content_type, document.path or "") if not p.hidden
    }


def _written_for(document: Document, year: int, before: Document | None) -> bool:
    """False if a server answered with another page, because the one for the year does not exist.

    GitHub's wikis show their front page then, and some systems find a page by its number and ignore the rest.
    """
    # A plain file on GitHub is there or not. So is a repository named after the year.
    repo = repo_in_link(document.url)
    if repo and ("html" not in document.content_type or _names(year, repo)):
        return True
    text = _visible(document)
    if before and len(text & (old := _visible(before))) > 0.95 * len(text | old):
        return False
    return any(_names(year, t) for t in text)


def _announcements(documents: Iterable[Document], year: int, place: Place) -> list[str]:
    """Pages of the organisation that a link names for GSoC in that year."""
    documents = tuple(documents)
    known = {d.url.partition("#")[0] for d in documents}
    found = [
        address.partition("#")[0]
        for d in documents
        for text, address, _ in links(d.url, d.body)
        if any(_names(year, t) and _GSOC.search(t) for t in (text, address.rstrip("/").rsplit("/", 1)[-1]))
        and place.owns(address)
        and not is_listing(address)
    ]
    return [a for a in dict.fromkeys(found) if a not in known][:MAX_LINKS]


def _repositories(documents: Iterable[Document]) -> Counter[str]:
    """How often each repository is linked."""
    found = (repo_in_link(address) for d in documents for _, address, _ in links(d.url, d.body))
    return Counter(name.lower() for name in found if name)


def _single_ideas(documents: Iterable[Document]) -> list[str]:
    """Pages of single ideas, for each ideas page that lists them and names no repository with code itself.

    An ideas page that names one is taken to describe its ideas itself.
    """
    found = [
        address.partition("#")[0]
        for d in documents
        if all(is_paperwork(name) for name in _repositories([d]))
        for _, address, _ in links(d.url, d.body)
        if _is_below(address, d.url)
    ]
    return list(dict.fromkeys(found))[:MAX_SINGLE]


def _is_below(address: str, ideas: str) -> bool:
    """In the folder of the ideas page, or on its site with GSoC and the same year in the address."""
    here, there = urlsplit(ideas), urlsplit(address)
    if (
        here.hostname != there.hostname
        or here.path.rstrip("/") == there.path.rstrip("/")
        or is_listing(address)
    ):
        return False
    if here.hostname == "github.com" and not _ON_GITHUB.search(there.path):
        return False
    years = _YEARS.findall(there.path)
    year = max(_YEARS.findall(here.path), default="")
    if year and years and year not in years:
        return False
    folder = here.path.rstrip("/").rpartition("/")[0] + "/"
    inside = folder != "/" and there.path.startswith(folder)
    return inside or (year in years and bool(_GSOC.search(there.path)))


def _titles(client: Client, owner: str, year: int, max_age: float) -> list[Said]:
    """Issues, pull requests and discussions about the year that people of the project opened."""
    asked = f"user:{owner} GSoC {year} in:title created:>={year - 1}-07-01"
    data = client.graphql(_TITLES, {"q": asked}, max_age=max_age).json()["data"]
    return [
        Said(meaning(n["title"]), n["title"], n["url"], n["createdAt"])
        for n in [*data["issues"]["nodes"], *data["talks"]["nodes"]]
        if n
        and n["authorAssociation"] in _PROJECT_PEOPLE
        and _names(year, n["title"])
        and _GSOC.search(n["title"])
    ]


def read_coming(
    client: Client,
    ideas: str | None,
    year: int,
    *,
    own: Iterable[str | None] = (),
    owner: str | None = None,
    max_age: float = DAY,
) -> Reading:
    """Read the ideas page, its successor for the year and up to two announcements they link to.

    Of an ideas page that is only a list, the pages of single ideas are read for the repositories they name.
    """
    addresses = [ideas, *next_year_addresses(ideas, year)] if ideas else []

    def read(address: str) -> Document | None:
        try:
            return page(client, address, max_age=max_age)
        except FetchError:
            return None

    before, *after = [*side_by_side(read, addresses), None][: max(len(addresses), 1)]
    documents = [*(d for d in after if d and _written_for(d, year, before)), *([before] if before else [])]
    owners, sites = own_places([*own, ideas])
    place = Place(frozenset(owners), frozenset(), frozenset(sites))
    documents += [d for d in side_by_side(read, _announcements(documents, year, place)) if d]
    said = [s for d in documents for s in _statements(d, year)]
    if owner and client.authenticated:
        with suppress(FetchError):  # the pages still count
            said += _titles(client, owner, year, max_age)
    said = list({s.quote: s for s in reversed(said)}.values())[::-1]
    single = [d for d in side_by_side(read, _single_ideas(documents)) if d]
    return Reading(
        documents=(*documents, *single),
        pages=tuple(d.url for d in documents if d.url != ideas),
        said=tuple(sorted(said, key=lambda s: MEANINGS.index(s.about))),
        repositories=dict(_repositories([*documents, *single]).most_common()),
    )
