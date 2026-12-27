"""Follow a project's own links to its rules, and leave everybody else's rules alone.

Projects link to policies that are not theirs: the one they were inspired by, an encyclopedia article,
a tool's terms. A page counts as the project's own if it is on the project's site, in its owner's
repositories, or if the sentence with the link says that the project follows it.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlsplit

from gsoc_trackr.repo.names import elsewhere, split_name
from gsoc_trackr.repo.passages import squash
from gsoc_trackr.repo.policy import mentions_ai

MAX_POLICIES = 6
MAX_GUIDES = 8
MAX_FROM_FRONT = 4
MAX_ADVICE = 6
# An ideas page that links to more pages beside each other than this lists its ideas there.
MANY = 3
_FORGES = ("github.com", "raw.githubusercontent.com", "gitlab.com", "codeberg.org", "bitbucket.org")
# Hosts whose names belong to a different owner at every subdomain.
_SHARED = frozenset(
    ("github.io", "gitlab.io", "readthedocs.io", "readthedocs.org", "pages.dev", "netlify.app", "vercel.app")
    + ("google.com", "notion.site", "wordpress.com", "blogspot.com", "medium.com", "wikidot.com")
    + ("sourceforge.net", "sourceforge.io", "discourse.group", "zulipchat.com", "atlassian.net")
    + ("co.uk", "org.uk", "ac.uk")
)
_MARKDOWN = re.compile(r"\[([^\]]{0,200})\]\(\s*<?([^)\s>]+)")
_REFERENCE = re.compile(r"^\s{0,3}\[([^\]]{1,200})\]:\s*<?(\S+?)>?\s*$", re.M)
_HTML = re.compile(r"<a\b[^>]*?href=[\"']([^\"']+)[^>]*>(.*?)</a>", re.I | re.S)
_RST = re.compile(r"`([^`<]{0,200}?)\s*<([^>\s]+)>`_|^\s*\.\. _([^:]+):\s*(\S+)", re.M)
_BARE = re.compile(r"(?<![(\"'<=\w])<?(https?://[^\s<>\"')\]]+[^\s<>\"')\].,;:])")
_AI_ADDRESS = re.compile(r"(?:^|[#/_.-])(?:ai|llms?|genai|generative)(?:[#/_.-]|$)", re.I)
_GUIDE_ADDRESS = re.compile(r"contribut(?!ors?\b)|developer[-_]?(?:guide|polic)|hacking", re.I)
# Pages that lead to the rules more often than they state them.
_LEADS_ON = re.compile(
    r"^(?:governance|policies|(?:get[-_]?)?involved|participate|develop(?:ers?|ment)?)$", re.I
)
# An index of a site made for programs.
_FOR_PROGRAMS = re.compile(r"/llms[^/]*\.txt$", re.I)
_GSOC_ADDRESS = re.compile(r"gsoc|summer[-_ ]?of[-_ ]?code", re.I)
_GSOC_WIKI = re.compile(r"/[^/]*(?:gsoc|summer[-_ ]?of[-_ ]?code)[^/]*/wiki/?$", re.I)
_PROGRAMME_HOSTS = frozenset(
    ("developers.google.com", "google.github.io", "summerofcode.withgoogle.com", "opensource.googleblog.com")
)
_YEARLY = re.compile(r"gsoc|summer[-_ ]?of[-_ ]?code|(?:^|[/_-])soc(?=[/_-])|ideas", re.I)
# Many projects have a repository with such a name, so a site of that name says nothing.
_COMMON = frozenset(
    (
        "android",
        "api",
        "app",
        "apps",
        "backend",
        "client",
        "code",
        "common",
        "community",
        "compiler",
        "core",
        "desktop",
    )
    + (
        "docs",
        "documentation",
        "engine",
        "examples",
        "framework",
        "frontend",
        "gsoc",
        "kernel",
        "library",
        "main",
    )
    + (
        "mobile",
        "platform",
        "plugins",
        "project",
        "projects",
        "runtime",
        "sdk",
        "server",
        "service",
        "site",
        "source",
    )
    + ("src", "tools", "web", "website", "wiki")
)
_ADVICE_NAME = re.compile(
    r"\b(?:apply(?:ing)?|faq|rules|guid\w*|templates?|advice|polic\w*|requirements?|how[- ]to|getting[- ]started"
    r"|information|participat\w*)\b",
    re.I,
)
_GSOC_GUIDE = re.compile(
    r"\b(?:student|contributor|applicant|candidate|participant)s?\W+(?:\w+\W+){0,2}?"
    r"(?:guid\w*|advice|info\w*|instructions?|rules|faq|manual)\b"
    r"|\bhow to (?:apply|participate|get started)\b|\b(?:application|proposal)s?\W+(?:\w+\W+)?"
    r"(?:template|guid\w*|instructions?|process|requirements?|format|form)\b"
    r"|\b(?:gsoc|summer of code)\W+(?:\w+\W+)?(?:guid\w*|rules|faq|instructions?|application)\b"
    r"|\b(?:template|instructions?|guid\w*|advice|rules) for (?:\w+ )?"
    r"(?:students|contributors|applicants|proposals?)\b",
    re.I,
)
_RULES = re.compile(
    r"polic|guidelines|guidance|usage|using|\buse\b|rules|disclos|contribut|gsoc|(?:^|[#/])(?:ai|llms?)(?:\.\w+)?/?$",
    re.I,
)
_ON_AI = re.compile(r"polic|guidelines|rules|disclos", re.I)
_REPORT = re.compile(r"/blog/|/news/|/posts?/|wrap-?up", re.I)
_YEAR = re.compile(r"20[012]\d")
_NOT_TEXT = re.compile(r"\.(?:png|jpe?g|svg|gif|pdf|zip|gz|mp4|webm)$", re.I)
_ADOPTED = re.compile(
    r"\b(?:follow|compl(?:y|ies|iance)|adher|abide|subject to|governed by|adopt|bound by)\w*", re.I
)
_CREDITED = re.compile(
    r"\b(?:inspir|based on|thank|similar|adapted|derived|borrow|see also|more on|example)\w*", re.I
)


def _site(host: str) -> str:
    """The registered part of a host name, near enough: book.servo.org and servo.org agree."""
    parts = host.lower().removeprefix("www.").split(".")
    keep = 3 if ".".join(parts[-2:]) in _SHARED else 2
    return ".".join(parts[-keep:])


@dataclass(frozen=True, slots=True)
class Place:
    """Where a project's own words can stand."""

    owners: frozenset[str] = frozenset()  # server and account, as in github.com/servo
    names: frozenset[str] = frozenset()  # account and repository names, small letters and digits only
    sites: frozenset[str] = frozenset()
    gsoc: frozenset[str] = frozenset()  # pages known to be about GSoC, whatever their address says

    def owns(self, address: str) -> bool:
        where = urlsplit(address)
        host = (where.hostname or "").lower().removeprefix("www.")
        account = where.path.strip("/").split("/")[0].lower()
        if host in _FORGES:
            host = "github.com" if host == "raw.githubusercontent.com" else host
            return f"{host}/{account}" in self.owners
        site = _site(host)
        if site in self.sites:
            return True
        # Of docs.servo.org the parts are docs and servo. A site can also be called djangoproject after django.
        *_, registered = parts = _letters(host.removesuffix(site) + site.split(".")[0]).split(".")
        return any(name in parts or (len(name) > 3 and registered.startswith(name)) for name in self.names)

    def about_gsoc(self, address: str) -> bool:
        return address.partition("#")[0] in self.gsoc or bool(_GSOC_ADDRESS.search(address))


def _letters(name: str) -> str:
    """Small letters, digits and dots."""
    return re.sub(r"[^a-z0-9.]", "", name.lower())


def own_places(addresses: Iterable[str | None]) -> tuple[set[str], set[str]]:
    """Accounts on code hosts and sites that pages known to be the project's own stand on."""
    owners, sites = set(), set()
    for address in addresses:
        where = urlsplit(address or "")
        known = (where.hostname or "").lower().removeprefix("www.")
        if known in _FORGES:
            owners.add(f"{known}/{where.path.strip('/').split('/')[0]}".lower())
        elif known:
            sites.add(_site(known))
    return owners, sites


def place_of(repo: str, addresses: Iterable[str | None] = (), gsoc: Iterable[str] = ()) -> Place:
    """The project behind a repository.

    ``addresses`` are pages known to be its own, such as its home page. ``gsoc`` are those about GSoC.
    """
    gsoc = tuple(gsoc)
    server = elsewhere(repo)
    host, path = server or ("github.com", "/".join(split_name(repo)))
    owners, sites = own_places([*addresses, *gsoc])
    owners.add(f"{host}/{path.split('/')[0]}".lower())
    if server and host not in _FORGES:
        sites.add(_site(host))
    account, *below = (_letters(part).replace(".", "") for part in path.split("/"))
    return Place(
        owners=frozenset(owners),
        names=frozenset(w for w in (account, *(set(below) - _COMMON)) if len(w) > 2),
        sites=frozenset(sites),
        gsoc=frozenset(a.partition("#")[0] for a in gsoc),
    )


def links(url: str, body: str) -> Iterator[tuple[str, str, str]]:
    """Text, full address and the words just before every link in a document."""
    found = [(m.start(), m[1], m[2]) for m in _MARKDOWN.finditer(body)]
    found += [(m.start(), m[1], m[2]) for m in _REFERENCE.finditer(body)]
    found += [(m.start(), re.sub(r"<[^>]+>", "", m[2]), m[1]) for m in _HTML.finditer(body)]
    found += [(m.start(), m[1] or m[3], m[2] or m[4]) for m in _RST.finditer(body)]
    found += [(m.start(), "", m[1]) for m in _BARE.finditer(body)]
    for at, text, target in sorted(found):
        try:
            address = quote(urljoin(url, target.strip()), safe="%/:=&?~#+!$,;'@()*[]")
            scheme = urlsplit(address).scheme
        except ValueError:  # an address no browser would open either
            continue
        if scheme in {"http", "https"}:
            before = re.sub(r"<[^>]*>", " ", body[max(0, at - 300) : at])
            yield text, address, re.split(r"(?<=[.!?])\s|\n\s*\n", before)[-1]


def _others(url: str, addresses: Iterable[str], limit: int) -> list[str]:
    here = url.partition("#")[0]
    return [a for a in dict.fromkeys(a.partition("#")[0] for a in addresses) if a != here][:limit]


def _is_file(address: str) -> bool:
    """False for the pages of a code host that are not documents, such as issues and front pages."""
    where = urlsplit(address)
    return where.hostname not in _FORGES or bool(re.search(r"/(?:blob|wikis?)(?:/|$)", where.path))


def _last_part(address: str) -> str:
    return urlsplit(address).path.rstrip("/").rpartition("/")[2]


def _folder(address: str) -> str:
    where = urlsplit(address)
    # A forum gives every thread a folder of its own.
    path = "/t" if where.path.startswith("/t/") else where.path.rstrip("/").rpartition("/")[0]
    return f"{where.netloc}{path}"


def _single_ideas(url: str, found: Iterable[tuple[str, str, str]], place: Place) -> set[str]:
    """Pages of single ideas. Their rules, if they have any, hold for one idea and not for the project."""
    if not place.about_gsoc(url):
        return set()
    pages = {a.partition("#")[0]: text for text, a, _ in found if _GSOC_ADDRESS.search(urlsplit(a).path)}
    newest = max((_year(a) for a in pages), default="")
    beside = defaultdict(set)
    for address, text in pages.items():
        name = re.sub(r"[-_.]", " ", _last_part(address))
        # The title of an idea may hold one of these words too, but it is longer.
        title = text if len(text.split()) < 5 else ""
        if _year(address) in ("", newest) and not _ADVICE_NAME.search(f"{title} {name}"):
            beside[_folder(address)].add(address)
    # In a wiki of its own for GSoC every page is about GSoC, so there one page is enough.
    return {
        a for folder, group in beside.items() if len(group) > MANY or _GSOC_WIKI.search(folder) for a in group
    }


def application_guides(url: str, body: str) -> list[tuple[str, str]]:
    """What a page about GSoC links as the organisation's proposal template or guide for applicants.

    Text and address, templates first. Google's own guides are for everybody and are left out.
    """
    found: dict[str, str] = {}
    for text, address, _ in links(url, body):
        if _GSOC_GUIDE.search(text) and urlsplit(address).hostname not in _PROGRAMME_HOSTS:
            found.setdefault(address, squash(text)[:120])
    return sorted(((t, a) for a, t in found.items()), key=lambda f: "template" not in f[0].lower())[:3]


def policy_links(url: str, body: str, place: Place) -> list[str]:
    """Addresses the document links to as its rules on AI."""
    found = list(links(url, body))
    ideas = _single_ideas(url, found, place)
    wanted = []
    for text, address, before in found:
        inside = address.split("://", 1)[1].partition("/")[2]
        path = urlsplit(address).path
        if not (mentions_ai(text) or _AI_ADDRESS.search(inside)) or _NOT_TEXT.search(path):
            continue
        if _FOR_PROGRAMS.search(path):
            continue
        if address.partition("#")[0] in ideas and not _ON_AI.search(text):
            continue
        if not _RULES.search(f"{text} {inside}") or _REPORT.search(f"/{inside}") or not _is_file(address):
            continue
        adopted = _ADOPTED.search(before) and not _CREDITED.search(before)
        if place.owns(address) or adopted:
            wanted.append(address)
    return _others(url, wanted, MAX_POLICIES)


def _own_pages(found: Iterable[tuple[str, str, str]], place: Place) -> Iterator[tuple[str, str, str]]:
    """Text, address and path of links to pages of the project that can hold rules."""
    for text, address, _ in found:
        path = urlsplit(address).path
        if (
            place.owns(address)
            and _is_file(address)
            and not _NOT_TEXT.search(path)
            and not _REPORT.search(path)
        ):
            yield text, address, path


def _of_the_newest_year(url: str, wanted: list[str]) -> list[str]:
    """Of the pages written for one year, only those of the newest year still hold."""
    newest = max((year for a in (url, *wanted) if (year := _year(a))), default="")
    return [a for a in wanted if _year(a) in ("", newest)]


def guide_links(url: str, body: str, place: Place) -> list[str]:
    """The project's contribution guides, first those that are one by their own name and not by their folder's."""
    guides = [a for _, a, path in _own_pages(links(url, body), place) if _GUIDE_ADDRESS.search(path)]
    guides.sort(key=lambda a: not _GUIDE_ADDRESS.search(_last_part(a)))
    return _others(url, _of_the_newest_year(url, guides), MAX_GUIDES)


def front_links(url: str, body: str, place: Place) -> list[str]:
    """From a front page, the guides and the pages that lead to rules, such as the one on governance."""
    leads = [a for _, a, _ in _own_pages(links(url, body), place) if _LEADS_ON.search(_last_part(a))]
    return _others(url, [*guide_links(url, body, place), *leads], MAX_FROM_FRONT)


def advice_links(url: str, body: str, place: Place) -> list[str]:
    """From a page about GSoC, the project's advice for applicants. Pages of single ideas are left out."""
    if not place.about_gsoc(url):
        return []
    found = list(links(url, body))
    own = [(text, a, path) for text, a, path in _own_pages(found, place) if not _GUIDE_ADDRESS.search(path)]
    named = {a for text, a, _ in own if _GSOC_GUIDE.search(text)}
    about = [a for _, a, path in own if a in named or _GSOC_ADDRESS.search(path)]
    ideas = _single_ideas(url, found, place)
    wanted = [a for a in _of_the_newest_year(url, about) if a in named or a.partition("#")[0] not in ideas]
    return _others(url, wanted, MAX_ADVICE)


def _year(address: str) -> str:
    return max(_YEAR.findall(address), default="")


def written_for(address: str) -> str:
    """The year that a page about GSoC is written for. Empty if its address names none."""
    return _year(address) if _YEARLY.search(address) else ""
