"""Decide which yearly organisation records are the same organisation.

The archive changed identifiers twice: Melange link ids to 2015, one random number per year from 2016
to 2021, and stable slugs since 2022. Counting participation by raw id or raw name would invent
departures that never happened, so records are linked by slug, cleaned name and website, plus a small
reviewed override file. Every link keeps the rule that made it.

Two records from the same year are never the same organisation. That constraint blocks most false links.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from typing import Any
from urllib.parse import urlsplit

_FILLER = {
    "the", "project", "projects", "foundation", "organization", "organisation", "org", "inc", "llc", "ev",
    "gmbh", "community", "team", "association", "com", "initiative",
}  # fmt: skip
_SHARED_HOSTS = {
    "github.com", "gitlab.com", "sites.google.com", "bitbucket.org", "code.google.com", "sourceforge.net",
    "launchpad.net", "facebook.com", "twitter.com", "linkedin.com", "medium.com", "docs.google.com",
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class OrgRecord:
    year: int
    key: str
    name: str
    slug: str | None = None
    website: str | None = None


@dataclass(frozen=True, slots=True)
class Link:
    left: tuple[int, str]
    right: tuple[int, str]
    rule: str
    detail: str


@dataclass(frozen=True, slots=True)
class Resolution:
    org_ids: dict[tuple[int, str], str]
    links: tuple[Link, ...]
    blocked: tuple[Link, ...]


def _plain(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return folded.lower().replace("++", "plusplus").replace("e.v.", "ev")


@cache
def canonical_name(name: str) -> str:
    """Name without case, accents, punctuation, bracketed text and legal or generic words."""
    plain = _plain(name)
    outside = re.sub(r"\([^)]*\)", " ", plain)
    words = re.findall(r"[a-z0-9]+", outside if re.search(r"[a-z0-9]", outside) else plain)
    kept = [w for w in words if w not in _FILLER]
    return "".join(kept or words)


def website_key(url: str | None) -> str | None:
    parts = urlsplit((url or "").strip())
    host = (parts.hostname or "").removeprefix("www.")
    if "." not in host:
        return None
    if host not in _SHARED_HOSTS:
        return host
    first = next((p for p in parts.path.split("/") if p), "")
    return f"{host}/{first.lower()}" if first else None


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _plain(name)).strip("-") or "unnamed"


class _Clusters:
    """Union-find that refuses to join two clusters holding records from the same year."""

    def __init__(self, records: Iterable[OrgRecord]) -> None:
        self._parent = {(r.year, r.key): (r.year, r.key) for r in records}
        self._years = {node: {node[0]} for node in self._parent}
        self.links: list[Link] = []
        self.blocked: list[Link] = []

    def find(self, node: tuple[int, str]) -> tuple[int, str]:
        while self._parent[node] != node:
            node = self._parent[node]
        return node

    def join(self, left: tuple[int, str], right: tuple[int, str], rule: str, detail: str) -> None:
        a, b = sorted((self.find(left), self.find(right)))
        if a == b:
            return
        link = Link(left, right, rule, detail)
        if self._years[a] & self._years[b]:
            self.blocked.append(link)
            return
        self._parent[b] = a
        self._years[a] = self._years[a] | self._years.pop(b)
        self.links.append(link)


def _separations(overrides: Mapping[str, Any]) -> dict[str, list[tuple[int, int]]]:
    return {
        canonical_name(name): [(low, high) for low, high in entry["years"]]
        for entry in overrides.get("separate", ())
        for name in entry["names"]
    }


def _groups(records: list[OrgRecord], key_of) -> list[tuple[str, list[OrgRecord]]]:
    groups: dict[str, list[OrgRecord]] = defaultdict(list)
    for record in records:
        key = key_of(record)
        if key:
            groups[key].append(record)
    return sorted((k, g) for k, g in groups.items() if len(g) > 1)


def resolve(records: Iterable[OrgRecord], overrides: Mapping[str, Any] | None = None) -> Resolution:
    rules = overrides or {}
    ordered = sorted(set(records), key=lambda r: (r.year, r.key))
    split = _separations(rules)

    def name_key(record: OrgRecord) -> str:
        name = canonical_name(record.name)
        for index, (low, high) in enumerate(split.get(name, ())):
            if low <= record.year <= high:
                return f"{name}#{index}"
        return name

    clusters = _Clusters(ordered)
    shared = {
        key
        for key, group in _groups(ordered, lambda r: website_key(r.website))
        if len({r.year for r in group}) < len(group)
    } | set(rules.get("ignore_websites", ()))
    stages = [
        ("slug", lambda r: r.slug),
        ("name", name_key),
        ("website", lambda r: None if (key := website_key(r.website)) in shared else key),
    ]
    for rule, key_of in stages:
        for key, group in _groups(ordered, key_of):
            for left, right in zip(group, group[1:], strict=False):
                if name_key(left).partition("#")[0] == name_key(right).partition("#")[0] and name_key(
                    left
                ) != name_key(right):
                    continue
                clusters.join((left.year, left.key), (right.year, right.key), rule, key)
    for entry in rules.get("link", ()):
        wanted = {canonical_name(n) for n in entry["names"]}
        matching = [r for r in ordered if canonical_name(r.name) in wanted]
        for left, right in zip(matching, matching[1:], strict=False):
            clusters.join((left.year, left.key), (right.year, right.key), "override", entry["reason"])
    return Resolution(_name_clusters(ordered, clusters), tuple(clusters.links), tuple(clusters.blocked))


def _name_clusters(ordered: list[OrgRecord], clusters: _Clusters) -> dict[tuple[int, str], str]:
    members: dict[tuple[int, str], list[OrgRecord]] = defaultdict(list)
    for record in ordered:
        members[clusters.find((record.year, record.key))].append(record)
    taken: set[str] = set()
    ids: dict[tuple[int, str], str] = {}
    # Clusters with a modern slug claim their name first, so ids match the live site.
    for group in sorted(members.values(), key=lambda g: (g[-1].slug is None, -g[-1].year, g[-1].key)):
        latest = group[-1]
        base = latest.slug or slugify(latest.name)
        unique = base if base not in taken else f"{base}-{group[0].year}"
        taken.add(unique)
        ids.update({(r.year, r.key): f"org:{unique}" for r in group})
    return ids
