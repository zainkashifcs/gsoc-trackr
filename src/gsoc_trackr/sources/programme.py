"""Official facts about the running programme: dates, stipends, project sizes and rules."""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import get_close_matches
from html import unescape

from gsoc_trackr.net import Client
from gsoc_trackr.repo.passages import html_passages, squash
from gsoc_trackr.repo.policy import read_policy
from gsoc_trackr.sources.countries import names_of, plain
from gsoc_trackr.store import AsOfView, EvidenceStore

METHOD = "programme/2"
PROGRAMMES_URL = "https://summerofcode.withgoogle.com/api/program/?format=json"
STIPENDS_URL = "https://developers.google.com/open-source/gsoc/help/student-stipends"
FAQ_URL = "https://developers.google.com/open-source/gsoc/faq"
ADVICE_URL = "https://developers.google.com/open-source/gsoc/help/student-advice"
SUBJECT = "programme:gsoc"
HOURS = {"small": 90, "medium": 175, "large": 350}
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S | re.I)
_RULES = {
    "eligibility": re.compile(r"18\+ years|student or open source beginner|are not beginners", re.I),
    "proposal_limit": re.compile(
        r"\b(?:maximum of|up to|at most|no more than|limit of)\s+(one|two|three|four|five|\d)\b[^.]*\bproposals?\b",
        re.I,
    ),
    "contact_first": re.compile(
        r"\bbefore opening any PRs?\b|\bnever submit a pull request without first contacting\b", re.I
    ),
    "project_hours": re.compile(r"~?90 hours.*175 hours.*350 hours", re.I),
}


_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


@dataclass(frozen=True, slots=True)
class Stipend:
    country: str
    small: int
    medium: int
    large: int


def parse_stipends(document: str) -> tuple[int, list[Stipend]]:
    """Year in the page title and one row per country."""
    year = re.search(r"Contributor Stipends for (20\d\d)", document)
    if not year:
        raise ValueError("the stipend page has no year in its title")
    rows = []
    for row in _ROW.findall(document):
        cells = [squash(unescape(re.sub(r"<[^>]+>", " ", c))) for c in _CELL.findall(row)]
        if len(cells) == 4 and all(re.fullmatch(r"\$[\d,]+", c) for c in cells[1:]):
            rows.append(Stipend(cells[0], *(int(c[1:].replace(",", "")) for c in cells[1:])))
    if len(rows) < 100:
        raise ValueError(f"expected a full stipend table, found {len(rows)} rows")
    return int(year[1]), rows


def collect_programme(client: Client, store: EvidenceStore, *, max_age: float = 86400) -> dict[str, int]:
    """Read the official pages. Returns how many facts of each kind were stored."""
    programmes = client.get(PROGRAMMES_URL, max_age=max_age)
    stipends = client.get(STIPENDS_URL, max_age=max_age)
    texts = [client.get(url, max_age=max_age) for url in (FAQ_URL, ADVICE_URL)]
    counts = {"milestone": 0, "stipend": 0, "rule": 0, "policy": 0}

    def add(source: int, at: str, predicate: str, value: dict, quote: str | None = None) -> None:
        store.add_evidence(
            subject=SUBJECT, predicate=predicate, value=value, valid_at=at, observed_at=at, source=source,
            dated_by="observation", method=METHOD, confidence=1.0 if quote is None else 0.9, quote=quote,
        )  # fmt: skip
        counts[predicate] += 1

    def source(reply) -> int:
        return store.add_source(
            url=reply.url, kind="official_page", observed_at=reply.fetched_at, body=reply.body
        )

    with store.transaction():
        origin = source(programmes)
        for programme in programmes.json():
            for item in programme["milestones"]:
                value = {
                    "year": int(programme["slug"]),
                    "name": item["name"],
                    "label": item["label"],
                    "at": item["datetime"],
                    "size": item.get("project_size"),
                }
                add(origin, programmes.fetched_at, "milestone", value)
        origin = source(stipends)
        year, rows = parse_stipends(stipends.text)
        for row in rows:
            value = {
                "year": year,
                "country": row.country,
                "small": row.small,
                "medium": row.medium,
                "large": row.large,
            }
            add(origin, stipends.fetched_at, "stipend", value)
        for reply in texts:
            origin = source(reply)
            passages = html_passages(reply.text)
            for passage in passages:
                for name, pattern in _RULES.items():
                    if (found := pattern.search(passage.text)) and not passage.hidden:
                        value = {"name": name, "url": reply.url}
                        if name == "proposal_limit":
                            word = found[1].lower()
                            value["count"] = _NUMBERS.get(word) or int(word)
                        add(origin, reply.fetched_at, "rule", value, passage.text)
            for finding in read_policy(passages):
                value = {"topic": finding.topic, "stance": finding.stance, "url": reply.url}
                add(origin, reply.fetched_at, "policy", value, finding.quote)
    return counts


def milestones(view: AsOfView, year: int) -> list[dict]:
    """The latest reading of the year's dates, in time order."""
    rows = [r for r in view.select("milestone", SUBJECT) if r.value["year"] == year]
    newest = max((r.observed_at for r in rows), default="")
    return sorted(
        ({**r.value, "evidence": r.id} for r in rows if r.observed_at == newest),
        key=lambda m: (m["at"], m["label"]),
    )


def proposal_limit(view: AsOfView) -> dict | None:
    """How many proposals Google allows, in its own words, with the page and the evidence."""
    rows = [r for r in view.select("rule", SUBJECT) if r.value["name"] == "proposal_limit"]
    if not rows:
        return None
    newest = max(rows, key=lambda r: (r.observed_at, r.id))
    value = newest.value
    return {"count": value["count"], "quote": newest.quote, "url": value["url"], "evidence": newest.id}


def contact_first(view: AsOfView) -> dict | None:
    """Google's sentence on talking to a project before the first pull request."""
    rows = [r for r in view.select("rule", SUBJECT) if r.value["name"] == "contact_first"]
    if not rows:
        return None
    # Both pages are read together. The FAQ says "most projects", the other one says it without exception.
    day = max(r.observed_at for r in rows)[:10]
    newest = max(rows, key=lambda r: (r.observed_at[:10] == day, r.value["url"] == FAQ_URL, r.id))
    return {"quote": newest.quote, "url": newest.value["url"], "evidence": newest.id}


def stipend_for(view: AsOfView, country: str) -> dict | None:
    """The newest stipend row for a country, or None if the official table does not list it."""
    wanted = names_of(country)
    rows = [r for r in view.select("stipend", SUBJECT) if plain(r.value["country"]) in wanted]
    if not rows:
        return None
    newest = max(rows, key=lambda r: (r.value["year"], r.observed_at, r.id))
    return {**newest.value, "country": newest.value["country"].strip("* "), "evidence": newest.id}


def near_countries(view: AsOfView, country: str) -> list[str]:
    """Names in the table that look like a name it does not have."""
    listed = {
        plain(r.value["country"]): r.value["country"].strip("* ") for r in view.select("stipend", SUBJECT)
    }
    return [listed[name] for name in get_close_matches(plain(country), listed, n=3)]
