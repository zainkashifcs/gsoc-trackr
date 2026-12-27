"""Gather the repositories an organisation works in, and order them for one person."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from gsoc_trackr.repo.facts import RepoFacts, fetch_owner, fetch_repositories, repo_in_link, store_facts
from gsoc_trackr.repo.names import elsewhere, is_paperwork
from gsoc_trackr.services.coming import ENOUGH_PROJECTS, account_of
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.organisations import OrgCard
from gsoc_trackr.sources.calendar import LAST_ARCHIVED_YEAR
from gsoc_trackr.strategy.choosing import Choice, Option, choose, main_languages, usable
from gsoc_trackr.strategy.matching import RECENT_YEARS, PastProject
from gsoc_trackr.strategy.profile import Profile
from gsoc_trackr.text import words

# With fewer usable repositories than this from past projects and ideas pages, or fewer in a language the person
# knows, the account itself is read.
ENOUGH, ENOUGH_KNOWN = 4, 2
AT_MOST = 80
ACCOUNT_AT_MOST = 50
# A word that the titles of at most this many organisations use can be the name of a repository.
RARE = 4
# One part of a name can stand for all of it: "banyandb" for "skywalking-banyandb", "listenbrainz" for
# "listenbrainz-server". Shorter parts are rarely names of their own.
NAME_PART = 5
_GENERIC = re.compile(r"server|site|web|app|core|client|api|backend|frontend|engine|main|ui|desktop")
# Links of this many past years show on which server an organisation works.
LINK_YEARS = 6
_GITLAB = re.compile(r"^(?:gitlab\.|invent\.kde\.org$|salsa\.debian\.org$|code\.videolan\.org$)")
_NO_GROUPS = ("groups", "users", "explore")


def title_uses(trackr: Trackr) -> Counter[str]:
    """How many organisations use each word in the titles of their projects. Names are used by few."""
    users = defaultdict(set)
    for row in trackr.view.select("project", prefix="org:"):
        for word in words(row.value["title"]):
            users[word].add(row.subject)
    return Counter({word: len(subjects) for word, subjects in users.items()})


def names_it(title: str, repo: str, uses: Mapping[str, int]) -> int:
    """How clearly a project title names a repository: 2 by its whole name, 1 by the part that is a name, 0 not."""
    owner, _, last = repo.rpartition("/")
    said, name = words(title), words(last)
    if not name:
        return 0
    if f" {' '.join(name)} " in f" {' '.join(said)} ":
        return 2 if len(name) > 1 or uses.get(name[0], 0) <= RARE else 0
    parts = [name[-1]]
    if all(_GENERIC.fullmatch(part) for part in name[1:]):
        parts.append(name[0])
    known = {p for p in parts if len(p) >= NAME_PART and uses.get(p, 0) <= 1} - set(words(owner))
    return int(bool(known & set(said)))


def _links_to(project: PastProject, repo: str) -> bool:
    """Names are compared without the owner, because students link to their own fork."""
    link = repo_in_link(project.code_url)
    return link is not None and link.split("/")[1].lower() == repo.split("/")[1].lower()


def _by_title(
    projects: Iterable[PastProject], facts: Sequence[RepoFacts], uses: Mapping[str, int]
) -> dict[str, list[PastProject]]:
    """Each project under the one repository its title names most clearly."""
    found = defaultdict(list)
    for project in projects:
        rows = [(names_it(project.title, f.name, uses), len(f.name), f.stars, f.name.lower()) for f in facts]
        clear, *_, name = max(rows, default=(0, ""))
        if clear:
            found[name].append(project)
    return dict(found)


@dataclass(frozen=True, slots=True)
class Elsewhere:
    """The GitLab server on which an organisation works."""

    server: str
    links: int  # past projects that link to it
    repo: str | None  # the project there in which at least half of them worked
    worked_on: int = 0  # how many did
    latest: int = 0  # year of the last of them


def on_a_gitlab(projects: Iterable[PastProject], linked: dict[str, Any]) -> Elsewhere | None:
    """Where the work is if more past projects link to a GitLab server than to repositories on GitHub."""
    recent = [p for p in projects if p.year > LAST_ARCHIVED_YEAR - LINK_YEARS]
    known = {r["repo"].split("/")[1].lower() for r in linked["repositories"]}

    def on_github(p: PastProject) -> bool:
        return (name := repo_in_link(p.code_url)) is not None and name.split("/")[1].lower() in known

    def on_gitlab(p: PastProject) -> bool:
        return bool(_GITLAB.search(urlsplit(p.code_url or "").hostname or ""))

    # An organisation can have moved, so the last years decide if they say anything.
    newest = [p for p in recent if p.year > LAST_ARCHIVED_YEAR - RECENT_YEARS]
    asked = newest if any(on_github(p) or on_gitlab(p) for p in newest) else recent
    if sum(map(on_gitlab, asked)) <= sum(map(on_github, asked)):
        return None
    places = [
        (found[0], found[1], p.year)
        for p in filter(on_gitlab, recent)
        if (found := elsewhere(p.code_url)) and found[1].split("/")[0] not in _NO_GROUPS
        and not is_paperwork(found[1])
    ]  # fmt: skip
    if not places:
        servers = Counter(urlsplit(p.code_url or "").hostname or "" for p in filter(on_gitlab, recent))
        [(server, links)] = servers.most_common(1)
        return Elsewhere(server, links, None)
    [(server, links)] = Counter(place[0] for place in places).most_common(1)
    # Students link to their own copy, which has the same name.
    copies = defaultdict(list)
    for host, path, year in places:
        if host == server:
            copies[path.split("/")[-1].lower()].append((path, year))
    most = max(copies.values(), key=len)
    if len(most) < 2 or 2 * len(most) < links:
        return Elsewhere(server, links, None)
    [(path, _)] = Counter(path for path, _ in most).most_common(1)
    return Elsewhere(server, links, f"{server}/{path}", len(most), max(year for _, year in most))


def _account_in(named: Iterable[str]) -> str | None:
    """The account that most of the repositories on the ideas pages belong to."""
    owners = Counter(name.split("/")[0] for name in named)
    [(owner, number)] = owners.most_common(1) or [("", 0)]
    return owner if number >= ENOUGH_PROJECTS and 2 * number > owners.total() else None


def _under_present_names(named: Mapping[str, int], known: Mapping[str, RepoFacts | None]) -> dict[str, int]:
    """Links to a repository by an earlier name count for the name it has now."""
    links: Counter[str] = Counter()
    for name, number in named.items():
        facts = known.get(name)
        links[facts.name.lower() if facts else name] += number
    return dict(links)


def _options(
    facts: Iterable[RepoFacts],
    linked: dict[str, Any],
    named: dict[str, int],
    projects: Sequence[PastProject],
    similar: Sequence[PastProject],
    uses: Mapping[str, int],
) -> list[Option]:
    facts = list(facts)
    rows = {r["repo"].lower(): r for r in linked["repositories"]}
    titled = _by_title(projects, facts, uses)
    near = {p.id for p in similar}
    options = {}
    for f in facts:
        key = f.name.lower()
        row = rows.get(key, {})
        # Many projects end with a link to a blog or a gist. Their titles still say where the work was.
        by_title = [p for p in titled.get(key, ()) if not _links_to(p, key)]
        options[key] = Option(
            facts=f,
            used=row.get("projects", 0) + len(by_title),
            latest=max([row.get("latest", 0), *(p.year for p in by_title)]),
            named=named.get(key, 0),
            titles=(*(e[0] for e in row.get("examples", ())), *(p.title for p in by_title[-3:])),
            similar=any(_links_to(p, key) for p in similar) or any(p.id in near for p in by_title),
        )
    return list(options.values())


def _enough(options: Sequence[Option], account: str, profile: Profile) -> bool:
    fit = usable(options, account)
    known = sum(bool(main_languages(o.facts) & set(profile.languages)) for o in fit)
    worked_on = any(o.used for o in fit)
    return worked_on and len(fit) >= ENOUGH and (known >= ENOUGH_KNOWN or not profile.languages)


def repositories_for(
    trackr: Trackr,
    card: OrgCard,
    profile: Profile,
    *,
    linked: dict[str, Any],
    named: dict[str, int],
    projects: Sequence[PastProject] = (),
    similar: Sequence[PastProject] = (),
    uses: Mapping[str, int],
) -> list[Choice]:
    """From past projects' code links and titles, the ideas pages and, if those give little, the account."""
    account = account_of(trackr, card) or _account_in(named)
    rows = {r["repo"].lower(): r for r in linked["repositories"]}

    def order(name: str) -> tuple[int, int, str]:
        row = rows.get(name, {})
        return -(row.get("projects", 0) + named.get(name, 0)), -row.get("latest", 0), name

    names = sorted({*rows, *named}, key=order)[:AT_MOST]
    known = fetch_repositories(trackr.client, names) if names else {}
    named = _under_present_names(named, known)
    # The ideas page may link to a copy of a repository that is listed itself.
    facts = [f for f in known.values() if f and not f.parent]
    options = _options(facts, linked, named, projects, similar, uses)
    if account and not _enough(options, account, profile):
        listed = {f.name.lower() for f in facts}
        facts += [
            f
            for f in fetch_owner(trackr.client, account, limit=ACCOUNT_AT_MOST)
            if f.name.lower() not in listed
        ]
        options = _options(facts, linked, named, projects, similar, uses)
    if facts:
        store_facts(trackr.store, facts, observed_at=trackr.now)
    return choose(options, profile, trackr.now, account=account)
