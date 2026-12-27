"""Find and read the documents where a project states its rules, and store what they say."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from urllib.parse import quote

from gsoc_trackr.net import Client, FetchError
from gsoc_trackr.net.together import side_by_side
from gsoc_trackr.repo.forums import categories, guidance
from gsoc_trackr.repo.gitlab import read_files
from gsoc_trackr.repo.links import (
    MAX_ADVICE,
    MAX_FROM_FRONT,
    MAX_GUIDES,
    MAX_POLICIES,
    Place,
    advice_links,
    front_links,
    guide_links,
    place_of,
    policy_links,
    written_for,
)
from gsoc_trackr.repo.names import elsewhere, repo_subject, repo_url, split_name
from gsoc_trackr.repo.pages import DAY, Document, is_listing, is_silent, read
from gsoc_trackr.repo.passages import Passage, passages_of
from gsoc_trackr.repo.policy import Finding, is_agent_trap, read_policy
from gsoc_trackr.store import AsOfView, Evidence, EvidenceStore

# Raised whenever the same page may give other rows than before. Older readings are then done again.
METHOD = "policy-rules/7"
FOREVER = "9999-12-31T00:00:00Z"
MAX_FILES = 24
MAX_PER_KIND = 8
_TEXT = r"(?:\.(?:md|markdown|rst|txt|adoc|html?))?"
# Best first. A document that is about AI use outranks a general one.
_WANTED = (
    re.compile(
        r"(?:^|/)[^/]*(?:(?<![a-z])ai|llm|generative|genai)(?![a-z])[^/]*"
        r"(?:polic|guidelines|guidance|usage|use\b|using|tools\b|contribut|rules|disclos)[^/]*$",
        re.I,
    ),
    re.compile(rf"(?:^|/)(?:agents|claude|gemini|copilot-instructions){_TEXT}$", re.I),
    re.compile(
        rf"(?:^|/)contribut(?:e|ing|ion)s?(?:[-_ .][^/]*)?{_TEXT}$|(?:^|/)submitting[-_ ]?patches{_TEXT}$"
        rf"|(?:^|/)contribut(?:e|ing|ion)s?/(?:index|readme|general[^/]*|guid[^/]*|polic[^/]*){_TEXT}$",
        re.I,
    ),
    re.compile(r"(?:^|/)[^/]*(?:gsoc|summer[-_ ]?of[-_ ]?code)[^/]*$", re.I),
    re.compile(r"(?:^|/)pull_request_template[^/]*(?:/[^/]+)?$", re.I),
    re.compile(
        rf"(?:^|/)(?:developer[-_ ]?polic(?:y|ies)|code[-_ ]?review|hacking|developing){_TEXT}$", re.I
    ),
)
_READABLE = re.compile(r"\.(?:md|markdown|rst|txt|adoc|html?)$|/[^./]+$|^[^./]+$", re.I)
_SKIP = re.compile(
    r"(?:^|/)(?:node_modules|vendor|(?:third|3rd)[-_]?party|externals?|deps|test|tests|testdata|templates?"
    # Translations repeat the English page.
    r"|(?:ar|bn|cs|de|es|fa|fr|hi|id|it|ja|ko|nl|pl|pt|ru|tr|uk|vi|zh)(?:[-_]\w+)?)/",
    re.I,
)
_YEAR = re.compile(r"20\d\d|(?<=[_-])\d\d(?=\.\w+$)")
_PAPERS = re.compile(
    r"^(?:\.\w+|docs?|documentation|book|guides?|wiki|website|site|web|community|contrib\w*|develop\w*)$",
    re.I,
)
_REPORTS = re.compile(r"wrap-?ups?|reports?/|/blog/|/news/|/posts?/", re.I)
_ABOUT_GSOC = re.compile(r"gsoc|summer[-_ ]?of[-_ ]?code|outreach", re.I)
_APPLYING = re.compile(r"\bGSoC\b|Summer of Code|\bmentors?\b|\bproposals?\b", re.I)


@dataclass(frozen=True, slots=True)
class Statement:
    document: Document
    finding: Finding


def _belongs_to_a_part(path: str) -> bool:
    """A guide deep inside the source tree is about that part, and often comes with a bundled project."""
    folders = path.split("/")[:-1]
    depth = next((i for i, folder in enumerate(folders) if _PAPERS.match(folder)), len(folders))
    return depth > 1


def candidate_paths(paths: Iterable[str]) -> list[str]:
    """Files that may state rules, best first: rules on AI, then guides, then pages about GSoC."""
    ranked = []
    for path in paths:
        if _SKIP.search(path) or not _READABLE.search(path) or _belongs_to_a_part(path):
            continue
        if _REPORTS.search(path):
            continue
        rank = next((i for i, wanted in enumerate(_WANTED) if wanted.search(path)), None)
        if rank is not None:
            years = [int(y) % 100 for y in _YEAR.findall(path.rsplit("/", 1)[-1])]
            ranked.append((rank, path.count("/"), -max(years, default=99), path))
    chosen: list[str] = []
    for kind in range(len(_WANTED)):
        chosen += [path for rank, *_, path in sorted(ranked) if rank == kind][:MAX_PER_KIND]
    return chosen[:MAX_FILES]


def repository_documents(client: Client, repo: str, *, max_age: float = DAY) -> list[Document]:
    if elsewhere(repo):
        return [
            Document(url, path, reply.text, "", reply.fetched_at, changed)
            for path, url, reply, changed in read_files(client, repo, candidate_paths, max_age=max_age)
        ]
    owner, name = split_name(repo)
    api = f"https://api.github.com/repos/{owner}/{name}"
    reply = client.get(f"{api}/git/trees/HEAD?recursive=1", max_age=max_age, ok=(200, 404, 409))
    if reply.status != 200:
        return []
    paths = candidate_paths(e["path"] for e in reply.json()["tree"] if e["type"] == "blob")
    plain = f"https://raw.githubusercontent.com/{owner}/{name}/HEAD"
    files = side_by_side(lambda p: client.get(f"{plain}/{quote(p)}", max_age=max_age, ok=(200, 404)), paths)
    shown = f"https://github.com/{owner}/{name}/blob/HEAD"
    return [
        Document(f"{shown}/{quote(path)}", path, raw.text, "", raw.fetched_at)
        for path, raw in zip(paths, files, strict=True)
        if raw.status == 200
    ]


def _passages(document: Document) -> list[Passage]:
    passages = passages_of(document.body, document.content_type, document.path or "")
    if not re.search(r"pull_request_template", document.path or "", re.I):
        return passages
    # Whoever opens a pull request sees the comments of its template. That is where the instructions are.
    return [replace(p, hidden=False) if not is_agent_trap(p) else p for p in passages]


def read_statements(documents: Iterable[Document]) -> list[Statement]:
    statements = []
    for document in documents:
        seen: set[tuple[str, str, str]] = set()
        for finding in read_policy(_passages(document)):
            if (
                finding.topic in ("early_contact", "entry_task")
                and not _ABOUT_GSOC.search(document.url)
                and not _APPLYING.search(f"{finding.heading} {finding.quote}")
            ):
                continue  # advice on talking to maintainers in general
            key = (finding.topic, finding.stance, finding.quote)
            if key not in seen:
                seen.add(key)
                statements.append(Statement(document, finding))
    return statements


def _dated(client: Client, repo: str, document: Document) -> Document:
    if document.path is None or not document.url.startswith("https://github.com/"):
        return document
    if elsewhere(repo):
        return document
    url = f"https://api.github.com/repos/{repo}/commits?path={quote(document.path)}&per_page=1"
    commits = client.get(url, max_age=DAY, ok=(200, 404, 409))
    if commits.status != 200 or not commits.json():
        return document
    return replace(document, written_at=commits.json()[0]["commit"]["committer"]["date"])


def _follow(
    client: Client,
    place: Place,
    kinds: Iterable[tuple[Callable[[str, str, Place], list[str]], int, list[Document]]],
    max_age: float,
) -> list[Document]:
    """Pages that documents point to and that were not read yet, up to a number for each kind of link."""
    kinds = tuple(kinds)
    known = {d.url for _, _, documents in kinds for d in documents}
    chosen: dict[str, None] = {}
    for links, limit, documents in kinds:
        wanted = dict.fromkeys(a for d in documents for a in links(d.url, d.body, place))
        new = [a for a in wanted if a not in known and a not in chosen and not is_listing(a)]
        chosen |= dict.fromkeys(new[:limit])
    return _pages(client, chosen, max_age)


def _pages(client: Client, addresses: Iterable[str], max_age: float) -> list[Document]:
    """Those that can be read, in the order given."""
    return [d for found in side_by_side(lambda a: read(client, a, max_age=max_age), addresses) for d in found]


def _from_the_forum(
    client: Client, documents: Iterable[Document], place: Place, max_age: float
) -> list[Document]:
    lists = side_by_side(lambda c: guidance(client, c, max_age=max_age), categories(documents, place))
    return _pages(client, dict.fromkeys(a for threads in lists for a in threads), max_age)


def _about(client: Client, repo: str, max_age: float) -> dict | None:
    """What GitHub says about a repository, or None if it has no such public one."""
    if elsewhere(repo):
        return {}
    reply = client.get(f"https://api.github.com/repos/{repo}", max_age=max_age, ok=(200, 404, 451))
    return reply.json() if reply.status == 200 else None


def _site_of(about: dict | None) -> str | None:
    """The home page that a repository names. Many leave out the scheme."""
    home = ((about or {}).get("homepage") or "").strip()
    return home if not home or "://" in home else f"https://{home}"


def project_documents(
    client: Client, repo: str, *, pages: Iterable[str] = (), home: str | None = None, max_age: float = DAY
) -> tuple[list[Document], list[Document], list[Document]]:
    """A repository's rules, those its owner shares, and the pages both lead to or the caller names.

    ``pages`` are the organisation's pages about GSoC. ``home`` is its site, used if the repository names none.
    The front pages of the repository and of the site are read for their links alone.
    """
    pages = tuple(pages)
    owner = "" if elsewhere(repo) else split_name(repo)[0]
    common = f"{owner}/.github" if owner and not repo.lower().endswith("/.github") else None

    def about_and_front() -> tuple[dict | None, str | None, list[Document]]:
        about = _about(client, repo, max_age)
        site = _site_of(about) or home
        return about, site, _pages(client, dict.fromkeys(filter(None, (repo_url(repo), site))), max_age)

    own, (about, site, front), shared, extra = side_by_side(
        lambda read: read(),
        (
            lambda: repository_documents(client, repo, max_age=max_age),
            about_and_front,
            lambda: repository_documents(client, common, max_age=max_age) if common else [],
            lambda: _pages(client, pages, max_age),
        ),
    )
    if about is None and not own:
        raise FetchError(f"GitHub has no public repository {repo}. Check the name.", 404)
    place = place_of(repo, [site], gsoc=pages)
    known = [*own, *shared, *extra]
    kinds = [
        (advice_links, MAX_ADVICE, known),
        (guide_links, MAX_GUIDES, known),
        (front_links, MAX_FROM_FRONT, front),
    ]
    extra += _follow(client, place, kinds, max_age)
    extra += _from_the_forum(client, extra, place, max_age)
    extra += _follow(client, place, [(policy_links, MAX_POLICIES, [*own, *shared, *extra, *front])], max_age)
    return own, shared, list({d.url: d for d in extra}.values())


def collect_policy(
    client: Client,
    store: EvidenceStore,
    repo: str,
    *,
    pages: Iterable[str] = (),
    home: str | None = None,
    max_age: float = DAY,
) -> list[int]:
    """Read a repository's rules, its owner's shared ones and the given pages. Returns evidence ids.

    A page with rules at the last reading is read again even if nothing leads to it any more. If it does not
    answer, its rules stay, because a forum that is down for a day does not lift a ban.
    """
    pages = tuple(pages)
    own, shared, extra = project_documents(client, repo, pages=pages, home=home, max_age=max_age)
    known = {d.url for d in (*own, *shared, *extra)}
    before = _addresses_with_rules(store.as_of(FOREVER), repo)
    missing = [url for url in before if url not in known]
    extra += [d for d in _pages(client, missing, max_age) if d.url not in known]
    known |= {d.url for d in extra}
    silent = {u: before[u] for u in missing if u not in known and is_silent(client, u, max_age=max_age)}
    documents = [*own, *shared, *extra]
    statements = read_statements(documents)
    used = {s.document.url: s.document for s in statements}

    def with_date(d: Document) -> Document:
        if d in shared:
            return _dated(client, f"{split_name(repo)[0]}/.github", d)
        return _dated(client, repo, d) if d in own else d

    dated = dict(zip(used, side_by_side(with_date, used.values()), strict=True))
    found = [(dated[s.document.url], s.finding) for s in statements]
    return _store(store, repo, documents, found, pages, silent, client.now)


def _addresses_with_rules(view: AsOfView, repo: str) -> dict[str, list[int]]:
    """Those of the last reading and their evidence. What an older version of the reader made of them is left out."""
    found: dict[str, list[int]] = defaultdict(list)
    for row in _last_reading(view, repo):
        if row.method == METHOD:
            found[row.value["url"]].append(row.id)
    return dict(found)


def _store(
    store: EvidenceStore,
    repo: str,
    documents: list[Document],
    found: list[tuple[Document, Finding]],
    asked: Iterable[str],
    silent: Mapping[str, list[int]],
    now: str,
) -> list[int]:
    ids = []
    with store.transaction():
        sources = {
            d.url: store.add_source(
                url=d.url, kind="policy_document", observed_at=d.fetched_at, body=d.body.encode()
            )
            for d in documents
        }
        for document, finding in found:
            ids.append(
                store.add_evidence(
                    subject=repo_subject(repo),
                    predicate="policy",
                    value={
                        "topic": finding.topic,
                        "stance": finding.stance,
                        "heading": finding.heading,
                        "line": finding.line,
                        "hidden": finding.hidden,
                        "url": document.url,
                    },
                    valid_at=document.written_at or document.fetched_at,
                    observed_at=document.fetched_at,
                    source=sources[document.url],
                    dated_by=document.dated_by if document.written_at else "observation",
                    method=METHOD,
                    confidence=0.8,
                    quote=finding.quote,
                )
            )
        # Also if nothing was found, because then the rules of an earlier reading are gone.
        newest = max((d.fetched_at for d in documents), default=now)
        first = next(iter(sources.values()), None) or store.add_source(
            url=repo_url(repo), kind="policy_document", observed_at=newest, body=b""
        )
        ids += [row for rows in silent.values() for row in rows]
        store.add_evidence(
            subject=repo_subject(repo),
            predicate="policy_read",
            value={"urls": sorted(sources), "asked": sorted(asked), "found": ids, "silent": sorted(silent)},
            valid_at=newest,
            observed_at=newest,
            source=first,
            dated_by="observation",
            method=METHOD,
            confidence=1.0,
        )
    return ids


def _last_reading(view: AsOfView, repo: str) -> list[Evidence]:
    """The rows for the rules that were found the last time."""
    readings = view.select("policy_read", repo_subject(repo))
    if not readings:
        return []
    found = set(max(readings, key=lambda r: (r.observed_at, r.id)).value.get("found", ()))
    return [r for r in view.select("policy", repo_subject(repo)) if r.id in found]


def load_policy(view: AsOfView, repo: str) -> list[dict]:
    """The rules found at the last reading, each with its quotation, address and evidence id.

    Pages about GSoC are often written anew for each year. An earlier one counts for a topic only as long as no
    later one speaks on it.
    """
    rows = [
        {**r.value, "quote": r.quote, "since": r.valid_at, "dated_by": r.dated_by, "evidence": r.id}
        for r in _last_reading(view, repo)
    ]
    newest: dict[str, str] = {}
    for row in rows:
        newest[row["topic"]] = max(newest.get(row["topic"], ""), written_for(row["url"]))
    return [row for row in rows if written_for(row["url"]) in ("", newest[row["topic"]])]
