"""Import the official GSoC archive: Melange pages for 2009 to 2015, the JSON API from 2016.

Contributor and mentor names are dropped on read. Nothing in Trackr needs them.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from importlib import resources
from typing import Any

from gsoc_trackr.identity import OrgRecord, Resolution, resolve
from gsoc_trackr.net import Client
from gsoc_trackr.sources.calendar import FIRST_API_YEAR, FIRST_YEAR, LAST_ARCHIVED_YEAR, dates_for
from gsoc_trackr.store import EvidenceStore

API = "https://summerofcode.withgoogle.com/api/archive/programs/{year}/{kind}/"
MELANGE = "https://web.archive.org/web/20160623061530id_/https://www.google-melange.com/archive/gsoc/{year}"
METHOD = "archive-import/1"
FIRST_STABLE_SLUG_YEAR = 2022


@dataclass(frozen=True, slots=True)
class RawPage:
    url: str
    body: bytes
    observed_at: str


@dataclass(frozen=True, slots=True)
class Organisation:
    year: int
    key: str
    name: str
    website: str | None
    ideas_url: str | None
    tagline: str | None
    categories: tuple[str, ...]
    tech_tags: tuple[str, ...]
    topic_tags: tuple[str, ...]

    def record(self) -> OrgRecord:
        slug = self.key if self.year >= FIRST_STABLE_SLUG_YEAR else None
        return OrgRecord(self.year, self.key, self.name, slug, self.website)


@dataclass(frozen=True, slots=True)
class Project:
    year: int
    id: str
    org_key: str
    title: str
    summary: str
    code_url: str | None
    tech_tags: tuple[str, ...]
    topic_tags: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ArchiveYear:
    year: int
    organisations: tuple[Organisation, ...]
    projects: tuple[Project, ...]
    org_page: RawPage
    project_page: RawPage | None


def plain_text(fragment: str | None) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", fragment or ""))
    return re.sub(r"\s+", " ", text).strip()


def parse_organisations(year: int, body: bytes) -> tuple[Organisation, ...]:
    return tuple(
        Organisation(
            year=year,
            key=str(item["slug"]),
            name=item["name"].strip(),
            website=item.get("website_url") or None,
            ideas_url=item.get("ideas_list_url") or None,
            tagline=item.get("tagline") or None,
            categories=tuple(item.get("categories") or ()),
            tech_tags=tuple(item.get("tech_tags") or ()),
            topic_tags=tuple(item.get("topic_tags") or ()),
        )
        for item in _list_of(body, {"slug", "name", "website_url"})
    )


def parse_projects(year: int, body: bytes) -> tuple[Project, ...]:
    return tuple(
        Project(
            year=year,
            id=str(item["id"]),
            org_key=str(item["organization_slug"]),
            title=item["title"].strip(),
            summary=plain_text(item.get("abstract_html") or item.get("abstract_short")),
            code_url=(item.get("project_code_url") or "").strip() or None,
            tech_tags=tuple(item.get("tech_tags") or ()),
            topic_tags=tuple(item.get("topic_tags") or ()),
        )
        for item in _list_of(body, {"id", "organization_slug", "title"})
    )


def _list_of(body: bytes, required: set[str]) -> list[Mapping[str, Any]]:
    data = json.loads(body)
    if not isinstance(data, list) or not data:
        raise ValueError("archive response is not a non-empty list")
    missing = [sorted(required - set(item)) for item in data if required - set(item)]
    if missing:
        raise ValueError(f"archive schema changed: {len(missing)} records lack {missing[0]}")
    return data


def parse_melange(year: int, body: bytes) -> tuple[Organisation, ...]:
    text = body.decode("utf-8", "replace")
    links = re.findall(rf'<a[^>]*href="/archive/gsoc/{year}/orgs/([^"/]+)"[^>]*>(.*?)</a>', text, re.S)
    names: dict[str, str] = {}
    for key, inner in links:
        names = {**names, key: plain_text(inner) or names.get(key, "")}
    if not names or not all(names.values()):
        raise ValueError(f"Melange page for {year} did not parse")
    return tuple(
        Organisation(year, key, name, None, None, None, (), (), ()) for key, name in sorted(names.items())
    )


def fetch_year(client: Client, year: int, *, max_age: float = 30 * 86400) -> ArchiveYear:
    """Read one finished year. Finished years do not change, so a month-old copy is fine."""
    dates_for(year)
    if year < FIRST_API_YEAR:
        page = _page(client, MELANGE.format(year=year), max_age)
        return ArchiveYear(year, parse_melange(year, page.body), (), page, None)
    orgs = _page(client, API.format(year=year, kind="organizations"), max_age)
    projects = _page(client, API.format(year=year, kind="projects"), max_age)
    return build_year(year, orgs, projects)


def build_year(year: int, orgs: RawPage, projects: RawPage) -> ArchiveYear:
    parsed = ArchiveYear(
        year, parse_organisations(year, orgs.body), parse_projects(year, projects.body), orgs, projects
    )
    unknown = {p.org_key for p in parsed.projects} - {o.key for o in parsed.organisations}
    if unknown:
        raise ValueError(f"{year}: projects name organisations that are not listed: {sorted(unknown)[:5]}")
    return parsed


def _page(client: Client, url: str, max_age: float) -> RawPage:
    response = client.get(url, max_age=max_age)
    return RawPage(url, response.body, response.fetched_at)


def load_overrides() -> dict[str, Any]:
    return json.loads(
        resources.files("gsoc_trackr.data").joinpath("identity_overrides.json").read_text("utf-8")
    )


def import_years(
    store: EvidenceStore, years: Iterable[ArchiveYear], overrides: Mapping[str, Any] | None = None
) -> Resolution:
    """Write participation, project and profile evidence under stable organisation ids."""
    ordered = sorted(years, key=lambda y: y.year)
    identity = resolve(
        (org.record() for year in ordered for org in year.organisations),
        load_overrides() if overrides is None else overrides,
    )
    with store.transaction():
        for year in ordered:
            _import_year(store, year, identity)
    return identity


def _import_year(store: EvidenceStore, year: ArchiveYear, identity: Resolution) -> None:
    dates = dates_for(year.year)
    org_source = _source(store, year.org_page, dates.source)
    counts: dict[str, int] = {}
    for project in year.projects:
        counts[project.org_key] = counts.get(project.org_key, 0) + 1
    common = {"dated_by": "official_archive", "method": METHOD, "confidence": 1.0}
    for org in year.organisations:
        subject = identity.org_ids[(year.year, org.key)]
        store.add_evidence(
            subject=subject,
            predicate="participated",
            value={
                "year": year.year,
                "name": org.name,
                "archive_key": org.key,
                "website": org.website,
                "ideas_url": org.ideas_url,
                "categories": org.categories,
                "tech_tags": org.tech_tags,
                "topic_tags": org.topic_tags,
            },
            valid_at=dates.organisations_public,
            observed_at=year.org_page.observed_at,
            source=org_source,
            **common,
        )
    if year.project_page is None:
        return
    project_source = _source(store, year.project_page, dates.source)
    for org in year.organisations:
        store.add_evidence(
            subject=identity.org_ids[(year.year, org.key)],
            predicate="project_count",
            value={"year": year.year, "count": counts.get(org.key, 0)},
            valid_at=dates.projects_public,
            observed_at=year.project_page.observed_at,
            source=project_source,
            **common,
        )
    for project in year.projects:
        store.add_evidence(
            subject=identity.org_ids[(year.year, project.org_key)],
            predicate="project",
            value={
                "year": year.year,
                "id": project.id,
                "title": project.title,
                "summary": project.summary,
                "code_url": project.code_url,
                "tech_tags": project.tech_tags,
                "topic_tags": project.topic_tags,
            },
            valid_at=dates.projects_public,
            observed_at=year.project_page.observed_at,
            source=project_source,
            **common,
        )


def _source(store: EvidenceStore, page: RawPage, dated_from: str) -> int:
    return store.add_source(
        url=page.url,
        kind="official_archive",
        observed_at=page.observed_at,
        body=page.body,
        http_status=200,
        note=f"public dates from {dated_from}",
    )


def archived_years() -> range:
    return range(FIRST_YEAR, LAST_ARCHIVED_YEAR + 1)


def modern_years() -> range:
    """Years available directly from Google's JSON archive."""
    return range(FIRST_API_YEAR, LAST_ARCHIVED_YEAR + 1)
