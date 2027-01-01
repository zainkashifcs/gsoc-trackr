"""Find and read the documents where a project states its rules, and store what they say."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import quote, unquote, urldefrag

from gsoc_trackr.net import Client, FetchError
from gsoc_trackr.net.client import OutOfTimeError, Response, urllib_transport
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
    links,
    place_of,
    policy_links,
    written_for,
)
from gsoc_trackr.repo.names import elsewhere, repo_subject, repo_url, split_name
from gsoc_trackr.repo.pages import DAY, Document, is_listing, is_silent, read
from gsoc_trackr.repo.passages import Passage, passages_of
from gsoc_trackr.repo.policy import (
    Finding,
    classify_ai_mode,
    conflicting_evidence,
    is_agent_trap,
    mentions_ai,
    read_policy,
    settle,
    source_authority,
)
from gsoc_trackr.store import AsOfView, Evidence, EvidenceStore
from gsoc_trackr.timeutil import to_utc

# Raised whenever the same page may give other rows than before. Older readings are then done again.
METHOD = "policy-rules/10"
_RAW_FALLBACK_PATHS = (
    "AI_POLICY.md",
    "AI.md",
    "AI_USAGE.md",
    "AI-GUIDELINES.md",
    "GENERATIVE_AI.md",
    "CONTRIBUTING.md",
    ".github/CONTRIBUTING.md",
    ".github/AI_POLICY.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
    "PULL_REQUEST_TEMPLATE.md",
    "docs/CONTRIBUTING.md",
    "GSOC.md",
)
FOREVER = "9999-12-31T00:00:00Z"
MAX_FILES = 24
MAX_PER_KIND = 8
_TEXT = r"(?:\.(?:md|markdown|rst|txt|adoc|html?))?"
# Best first. A document that is about AI use outranks a general one.
_WANTED = (
    re.compile(
        r"(?:^|/)[^/]*(?:(?<![a-z])ai|llm|generative|genai)(?![a-z])[^/]*"
        rf"(?:polic|guidelines|guidance|usage|use\b|using|tools\b|contribut|rules|disclos|assist|generat|slop|content|ethic|statement|disclaimer)[^/]*$"
        rf"|(?:^|/)(?:gen(?:erative)?[ _-]?ai|llm)[^/]*$|(?:^|/)ai{_TEXT}$"
        r"|(?:^|/)(?:docs|documentation)/.*/ai[^/]*$|(?:^|/)(?:docs|documentation)/ai[^/]*$",
        re.I,
    ),
    re.compile(rf"(?:^|/)(?:agents|claude|gemini|copilot-instructions){_TEXT}$", re.I),
    re.compile(
        rf"(?:^|/)contribut(?:e|ing|ion)s?(?:[-_ .][^/]*)?{_TEXT}$|(?:^|/)submitting[-_ ]?patches{_TEXT}$"
        rf"|(?:^|/)contribut(?:e|ing|ion)s?/(?:index|readme|general[^/]*|guid[^/]*|polic[^/]*){_TEXT}$"
        rf"|(?:^|/)(?:contributor|newcomer)[-_ ]?guid\w*{_TEXT}$",
        re.I,
    ),
    re.compile(
        r"(?:^|/)[^/]*(?:gsoc|summer[-_ ]?of[-_ ]?code)[^/]*$"
        r"|(?:^|/)(?:gsoc|summer[-_ ]?of[-_ ]?code)(?:[-_ ]\d{2,4})?/(?:[^/]+/)?"
        rf"(?:readme|index|guid[^/]*|polic[^/]*|proposal[^/]*|apply[^/]*|applicant[^/]*|contribut[^/]*|faq[^/]*|rules?[^/]*|ideas?[^/]*|newcomer[^/]*){_TEXT}$"
        rf"|(?:^|/)proposal[-_ ]?(?:guid\w*|template|polic\w*){_TEXT}$",
        re.I,
    ),
    re.compile(
        r"(?:^|/)pull_request_template[^/]*(?:/[^/]+)?$|(?:^|/)merge_request_templates?/[^/]+$",
        re.I,
    ),
    re.compile(rf"(?:^|/)code[-_ ]of[-_ ]conduct{_TEXT}$", re.I),
    re.compile(
        rf"(?:^|/)(?:developer[-_ ]?(?:polic(?:y|ies)|guid\w*)|code[-_ ]?review|hacking|developing|development"
        rf"|good[-_ ]?first[-_ ]?issues?|first[-_ ]?contribution){_TEXT}$",
        re.I,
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
_APPLYING = re.compile(r"\bGSoC\b|Summer of Code|\bmentors?\b|\bproposals?\b|\bapplicants?\b|before (?:you )?apply", re.I)
_CONDUCT = _WANTED[-2]
_DISCUSSION = """query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    isPrivate
    pinnedDiscussions(first: 8) {
      nodes { discussion { url title body createdAt lastEditedAt } }
    }
  }
}"""
_DISCUSSION_URL = re.compile(r"https://github\.com/[^/]+/[^/]+/discussions/\d+/?$")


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
        try:
            return [
                Document.from_response(url, path, reply, content_type="", written_at=changed)
                for path, url, reply, changed in read_files(client, repo, candidate_paths, max_age=max_age)
            ]
        except FetchError:
            return []
    owner, name = split_name(repo)
    api = f"https://api.github.com/repos/{owner}/{name}"
    paths: list[str]
    tree_client = client if client.authenticated else client.with_retries(0)
    try:
        reply = tree_client.get(f"{api}/git/trees/HEAD?recursive=1", max_age=max_age, ok=(200, 403, 404, 409, 429))
    except (FetchError, OutOfTimeError):
        paths = list(_RAW_FALLBACK_PATHS)
    else:
        if reply.status == 200:
            paths = candidate_paths(e["path"] for e in reply.json()["tree"] if e["type"] == "blob")
        elif reply.status in (403, 429):
            # Tokenless GitHub REST rate limit: fall back immediately to zero-quota raw.githubusercontent.com probes.
            paths = list(_RAW_FALLBACK_PATHS)
        else:
            return []
    plain = f"https://raw.githubusercontent.com/{owner}/{name}/HEAD"
    shown = f"https://github.com/{owner}/{name}/blob/HEAD"

    def raw_file(path: str) -> Response | None:
        try:
            return client.get(f"{plain}/{quote(path)}", max_age=max_age, ok=(200, 404, 410))
        except FetchError:
            return None

    files = side_by_side(raw_file, paths)
    return [
        Document.from_response(f"{shown}/{quote(path)}", path, raw, content_type="")
        for path, raw in zip(paths, files, strict=True)
        if raw is not None and raw.status == 200
    ]


def _passages(document: Document) -> list[Passage]:
    passages = passages_of(document.body, "text/html" if document.is_html else "", document.path or "")
    if not re.search(r"(?:pull|merge)_request_template", document.path or "", re.I):
        return passages
    # Whoever opens a pull/merge request sees the comments of its template. That is where the instructions are.
    return [replace(p, hidden=False) if not is_agent_trap(p) else p for p in passages]


def read_statements(documents: Iterable[Document]) -> list[Statement]:
    statements = []
    for document in documents:
        if _CONDUCT.search(document.path or "") and not (
            mentions_ai(document.body) or _ABOUT_GSOC.search(document.body)
        ):
            continue
        lines = [] if document.is_html else document.body.splitlines(keepends=True)
        seen: set[tuple[str, str, str]] = set()
        for finding in read_policy(_passages(document)):
            if (
                finding.topic in ("early_contact", "entry_task")
                and not _ABOUT_GSOC.search(document.url)
                and not _APPLYING.search(f"{finding.heading} {finding.quote}")
            ):
                continue  # advice on talking to maintainers in general
            if lines:
                exact = _source_quote(lines, finding)
                if exact is None:
                    continue
                finding = exact
            key = (finding.topic, finding.stance, finding.quote)
            if key not in seen:
                seen.add(key)
                statements.append(Statement(document, finding))
    return statements


def _source_quote(lines: list[str], finding: Finding) -> Finding:
    """Recover source whitespace and the actual sentence's start within its Markdown block.

    Falls back to the parsed finding if stripped comments or inline markup prevent literal block alignment,
    so valid PR-template or commented-line rules are never silently dropped.
    """
    start = max(0, finding.line - 1)
    stop = start
    while stop < len(lines) and (lines[stop].strip() or stop == start):
        stop += 1
    # Also scan up to 20 following lines for multi-paragraph HTML comments (e.g., PR templates).
    scan_end = min(len(lines), max(stop, start + 20))
    text = "".join(lines[start:scan_end])
    literal = r"\s+".join(map(re.escape, finding.quote.split()))
    found = re.search(literal, text)
    if found:
        return replace(finding, quote=found[0], line=finding.line + text.count("\n", 0, found.start()))
    return finding


def _dated(client: Client, repo: str, document: Document, max_age: float) -> Document:
    if document.written_at or document.path is None or not document.url.startswith(f"{repo_url(repo)}/blob/"):
        return document
    if elsewhere(repo) or (not client.authenticated and client._transport is urllib_transport):
        return document
    url = f"https://api.github.com/repos/{repo}/commits?path={quote(document.path)}&per_page=1"
    try:
        commits = client.get(url, max_age=max_age, ok=(200, 404, 409))
    except FetchError:
        return document
    if commits.status != 200 or not commits.json():
        return document
    head = commits.json()[0]
    sha = head.get("sha")
    return replace(
        document,
        written_at=head["commit"]["committer"]["date"],
        commit=sha if isinstance(sha, str) and sha else document.commit,
    )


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
    for find_links, limit, documents in kinds:
        wanted = dict.fromkeys(a for d in documents for a in find_links(d.url, d.body, place))
        new = [a for a in wanted if a not in known and a not in chosen and not is_listing(a)]
        chosen |= dict.fromkeys(new[:limit])
    return _pages(client, chosen, max_age)


def _pages(client: Client, addresses: Iterable[str], max_age: float) -> list[Document]:
    """Those that can be read, in the order given."""
    public = (a for a in addresses if not _DISCUSSION_URL.fullmatch(urldefrag(a).url))
    return [d for found in side_by_side(lambda a: read(client, a, max_age=max_age), public) for d in found]


def _from_the_forum(
    client: Client, documents: Iterable[Document], place: Place, max_age: float
) -> list[Document]:
    lists = side_by_side(lambda c: guidance(client, c, max_age=max_age), categories(documents, place))
    return _pages(client, dict.fromkeys(a for threads in lists for a in threads), max_age)


def _about(client: Client, repo: str, max_age: float) -> dict | None:
    """What GitHub says about a repository, or None if it has no such public one."""
    if elsewhere(repo):
        return {}
    about_client = client if client.authenticated else client.with_retries(0)
    try:
        reply = about_client.get(f"https://api.github.com/repos/{repo}", max_age=max_age, ok=(200, 403, 404, 429, 451))
    except (FetchError, OutOfTimeError):
        return {}
    if reply.status == 200:
        return reply.json()
    if reply.status in (403, 429):
        return {}
    return None


def _site_of(about: dict | None) -> str | None:
    """The home page that a repository names. Many leave out the scheme."""
    home = ((about or {}).get("homepage") or "").strip()
    return home if not home or "://" in home else f"https://{home}"


def _wiki(client: Client, repo: str, max_age: float) -> list[Document]:
    root = f"{repo_url(repo)}/wiki"
    index = f"{root}/_pages"
    try:
        reply = client.get(index, max_age=max_age, ok=(200, 404))
    except FetchError:
        return _pages(client, [root], max_age)
    addresses = {}
    if reply.status == 200:
        for _, url, _ in links(index, reply.text):
            name = unquote(urldefrag(url).url.removeprefix(f"{root}/"))
            if url.startswith(f"{root}/") and "/" not in name and candidate_paths([name]):
                addresses.setdefault(urldefrag(url).url, None)
    return _pages(client, [root, *list(addresses)[:MAX_FILES]], max_age)


def _pinned_discussions(client: Client, repo: str, max_age: float) -> list[Document] | None:
    """Only posts pinned by repository staff. None means the listing could not be checked."""
    if elsewhere(repo):
        return []
    if not client.authenticated:
        return None
    owner, name = split_name(repo)
    try:
        reply = client.graphql(_DISCUSSION, {"owner": owner, "name": name}, max_age=max_age)
        project = reply.json()["data"]["repository"]
        if project is None or project.get("isPrivate"):
            return []
        found = []
        for node in project["pinnedDiscussions"]["nodes"]:
            discussion = node["discussion"]
            if not _DISCUSSION_URL.fullmatch(discussion["url"]) or not discussion["body"]:
                continue
            written = to_utc(discussion.get("lastEditedAt") or discussion["createdAt"])
            found.append(Document(
                discussion["url"], None, f"# {discussion['title']}\n\n{discussion['body']}", "",
                reply.fetched_at, min(written, reply.fetched_at), "server_timestamp",
            ))
        return found
    except (FetchError, KeyError, ValueError, TypeError):
        return None


def _gsoc_links(url: str, body: str, place: Place) -> list[str]:
    """Own-project links to GSoC contributor guides or landing pages from READMEs and homepages."""
    wanted: list[str] = []
    here = url.partition("#")[0]
    for text, address, _ in links(url, body):
        clean = address.partition("#")[0]
        if clean == here or not place.owns(clean) or _REPORTS.search(clean):
            continue
        if re.search(r"\.(?:png|jpe?g|svg|gif|pdf|zip|gz|mp4|webm)$", clean, re.I):
            continue
        if (_ABOUT_GSOC.search(clean) or _ABOUT_GSOC.search(text)) and not re.search(
            r"/(?:issues|pull|pulls|commit|commits|releases|tags|actions)(?:/|$)", clean, re.I
        ):
            wanted.append(clean)
    newest = max((written_for(a) for a in (url, *wanted) if written_for(a)), default="")
    filtered = [a for a in dict.fromkeys(wanted) if written_for(a) in ("", newest)]
    return filtered[:MAX_ADVICE]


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
    if (about or {}).get("has_wiki"):
        extra += _wiki(client, repo, max_age)
    place = place_of(repo, [site], gsoc=pages)
    known = [*own, *shared, *extra]
    kinds = [
        (advice_links, MAX_ADVICE, [*known, *front]),
        (guide_links, MAX_GUIDES, known),
        (front_links, MAX_FROM_FRONT, front),
        (_gsoc_links, MAX_ADVICE, [*own, *shared, *front]),
    ]
    followed = _follow(client, place, kinds, max_age)
    extra += followed
    if followed:
        extra += _follow(client, place, [(advice_links, MAX_ADVICE, followed)], max_age)
    extra += _from_the_forum(client, [*own, *shared, *extra], place, max_age)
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
    organisation: str | None = None,
) -> list[int]:
    """Read a repository's rules, its owner's shared ones and the given pages. Returns evidence ids.

    A page with rules at the last reading is read again even if nothing leads to it any more. If it does not
    answer, its rules stay, because a forum that is down for a day does not lift a ban.
    """
    pages = tuple(pages)
    view = store.as_of(FOREVER)
    previous = _reading(view, repo)
    previous_rows = _last_reading(view, repo, previous)
    before = _document_history(previous, previous_rows)
    (own, shared, extra), pinned = side_by_side(
        lambda fetch: fetch(),
        (
            lambda: project_documents(client, repo, pages=pages, home=home, max_age=max_age),
            lambda: _pinned_discussions(client, repo, max_age),
        ),
    )
    documents = {d.url: d for d in (*own, *shared, *extra, *(pinned or []))}
    missing = before.keys() - documents.keys()
    ordinary = sorted(url for url in missing if not _DISCUSSION_URL.fullmatch(url))
    for document in _pages(client, ordinary, max_age):
        documents.setdefault(document.url, document)
    missing = before.keys() - documents.keys()
    stale = {
        url for url, silent in zip(
            sorted(missing),
            side_by_side(
                lambda url: pinned is None if _DISCUSSION_URL.fullmatch(url) else is_silent(client, url, max_age=max_age),
                sorted(missing),
            ),
            strict=True,
        )
        if silent
    }
    earlier: dict[str, list[Evidence]] = defaultdict(list)
    for row in previous_rows:
        earlier[row.value["url"]].append(row)
    current = {url: _document_metadata(d) for url, d in documents.items()}
    unchanged = {url for url in documents.keys() & before.keys()
                 if current[url]["body_sha256"] == before[url].get("body_sha256")}
    reusable = {
        url for url in unchanged
        if before[url].get("method") == METHOD and before[url].get("is_html") == current[url]["is_html"]
    }
    parsed = [d for url, d in documents.items() if url not in reusable]
    found: dict[str, list[Finding]] = defaultdict(list)
    for url in reusable:
        found[url] = [_previous_finding(row) for row in earlier[url] if row.method == METHOD]
    for statement in read_statements(parsed):
        found[statement.document.url].append(statement.finding)

    def with_date(document: Document) -> Document:
        if document.url in reusable:
            return replace(
                document,
                written_at=before[document.url].get("written_at"),
                commit=before[document.url].get("commit"),
            )
        project = f"{split_name(repo)[0]}/.github" if document in shared else repo
        return _dated(client, project, document, max_age) if found[document.url] else document

    dated = side_by_side(with_date, documents.values())
    current = {d.url: _document_metadata(d) for d in dated}
    now = client.now
    changed = {
        url for url in documents.keys() & before.keys() - unchanged if before[url].get("body_sha256")
    }
    added = documents.keys() - before.keys()
    removed = missing - stale
    history = current | {url: before[url] for url in stale}
    reading = {
        "urls": sorted(current),
        "asked": sorted(pages),
        "silent": sorted(stale),
        "documents": history,
        "organisation": organisation or (previous.value.get("organisation") if previous else None),
        "changed_urls": sorted(changed),
        "unchanged_urls": sorted(unchanged),
        "added_urls": sorted(added),
        "removed_urls": sorted(removed),
        "stale_urls": sorted(stale),
        "freshness": {
            "checked_at": now,
            "oldest_source_at": min((m["observed_at"] for m in history.values()), default=None),
            "revalidated_count": sum(
                current[url]["observed_at"] > before[url]["observed_at"] for url in documents.keys() & before.keys()
            ),
            "re_parsed_count": len(parsed),
        },
    }
    retained = [row for row in previous_rows if row.value["url"] in stale]
    values = [
        (document, _finding_value(document, finding, repo, reading["organisation"]))
        for document in dated
        for finding in found[document.url]
    ]
    active = _for_current_year([*(value for _, value in values), *map(policy_evidence, retained)])
    conflicts = conflicting_evidence(active)
    reading["explicit_policy_changes"] = _explicit_changes(previous, previous_rows, active, before, reading)
    return _store(store, repo, dated, values, retained, reading, conflicts, now)


def _document_metadata(document: Document) -> dict[str, Any]:
    return {
        "body_sha256": document.body_sha256,
        "etag": document.etag,
        "last_modified": document.last_modified,
        "observed_at": to_utc(document.fetched_at),
        "written_at": document.written_at,
        "commit": document.commit,
        "is_html": document.is_html,
        "method": METHOD,
    }


def _document_history(reading: Evidence | None, rows: Iterable[Evidence]) -> dict[str, dict[str, Any]]:
    if not reading:
        return {}
    if "documents" in reading.value:
        return reading.value["documents"]
    history = {url: {"observed_at": reading.observed_at} for url in reading.value.get("urls", ())}
    for row in rows:
        history[row.value["url"]] = {"observed_at": row.observed_at}
    return history


def _previous_finding(row: Evidence) -> Finding:
    value = row.value
    return Finding(value["topic"], value["stance"], row.quote or "", value["heading"], value["line"], value["hidden"])


def _programme_year(url: str, heading: str) -> int | None:
    year = written_for(url)
    if not year and _ABOUT_GSOC.search(heading):
        years = set(re.findall(r"\b20\d\d\b", heading))
        year = next(iter(years)) if len(years) == 1 else ""
    return int(year) if year else None


def _finding_value(document: Document, finding: Finding, repo: str, organisation: str | None) -> dict[str, Any]:
    uncertainty = None
    if finding.stance == "uncertain":
        uncertainty = "The wording leaves the rule undecided."
    elif finding.quote.rstrip("*_ ").endswith(":"):
        uncertainty = "The quote introduces a list and depends on the surrounding text."
    source_tier, source_weight = source_authority(document.url)
    score = 0.65 if uncertainty else source_weight
    return {
        "topic": finding.topic,
        "stance": finding.stance,
        "ai_mode": classify_ai_mode(finding.topic, finding.stance, finding.quote),
        "heading": finding.heading,
        "line": finding.line,
        "hidden": finding.hidden,
        "quote": finding.quote,
        "url": document.url,
        "permalink": document.permalink(finding.line),
        "retrieved_at": to_utc(document.fetched_at),
        "organisation": organisation,
        "repository": repo,
        "programme_year": _programme_year(document.url, finding.heading),
        "source_tier": source_tier,
        "source_weight": source_weight,
        "confidence": score,
        "uncertainty": uncertainty,
        "rule_confidence": score,
        "rule_uncertainty": uncertainty,
        "conflicts": [],
    }


def _store(
    store: EvidenceStore,
    repo: str,
    documents: list[Document],
    found: list[tuple[Document, dict[str, Any]]],
    retained: list[Evidence],
    reading: dict[str, Any],
    conflicts: Mapping[str, list[Mapping[str, Any]]],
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
        for document, value in found:
            value = _with_conflicts(value, conflicts)
            ids.append(
                store.add_evidence(
                    subject=repo_subject(repo),
                    predicate="policy",
                    value=value,
                    valid_at=document.written_at or document.fetched_at,
                    observed_at=document.fetched_at,
                    source=sources[document.url],
                    dated_by=document.dated_by if document.written_at else "observation",
                    method=METHOD,
                    confidence=value["confidence"],
                    quote=value["quote"],
                )
            )
        # Also if nothing was found, because then the rules of an earlier reading are gone.
        first = next(iter(sources.values()), None) or store.add_source(
            url=repo_url(repo), kind="policy_document", observed_at=now, body=b""
        )
        ids += [row.id for row in retained]
        store.add_evidence(
            subject=repo_subject(repo),
            predicate="policy_read",
            value={**reading, "found": ids},
            valid_at=now,
            observed_at=now,
            source=first,
            dated_by="observation",
            method=METHOD,
            confidence=1.0,
        )
    return ids


def _reading(view: AsOfView, repo: str) -> Evidence | None:
    return max(view.select("policy_read", repo_subject(repo)), key=lambda r: (r.observed_at, r.id), default=None)


def _last_reading(view: AsOfView, repo: str, reading: Evidence | None) -> list[Evidence]:
    """The rows for the rules that were found the last time."""
    if reading is None:
        return []
    found = set(reading.value.get("found", ()))
    return [r for r in view.select("policy", repo_subject(repo)) if r.id in found]


def load_policy(view: AsOfView, repo: str) -> list[dict]:
    """The rules found at the last reading, each with its quotation, address and evidence id.

    Pages about GSoC are often written anew for each year. An earlier one counts for a topic only as long as no
    later one speaks on it.
    """
    reading = _reading(view, repo)
    rows = _for_current_year([policy_evidence(r) for r in _last_reading(view, repo, reading)])
    conflicts = conflicting_evidence(rows)
    stale = set(reading.value.get("silent", ())) if reading else set()
    return [
        _with_conflicts(
            row, conflicts, stale=row["url"] in stale, organisation=reading.value.get("organisation")
        )
        for row in rows
    ]


def policy_evidence(row: Evidence) -> dict[str, Any]:
    """Provenance shared by repository and programme-wide rule presentation."""
    value = row.value
    return {
        "permalink": None,
        "organisation": None,
        "repository": None,
        "programme_year": _programme_year(value["url"], value.get("heading", "")),
        "uncertainty": "This reading has low confidence." if row.confidence < 0.8 else None,
        "conflicts": [],
        **value,
        "quote": row.quote,
        "retrieved_at": row.observed_at,
        "confidence": row.confidence,
        "since": row.valid_at,
        "dated_by": row.dated_by,
        "evidence": row.id,
    }


def _for_current_year(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    newest: dict[str, int] = {}
    for row in rows:
        topic, year = row["topic"], row["programme_year"]
        newest[topic] = max(newest.get(topic, 0), year or 0)
    return [r for r in rows if r["programme_year"] in (None, newest[r["topic"]])]


def _with_conflicts(
    row: dict[str, Any], conflicts: Mapping[str, list[Mapping[str, Any]]], *, stale: bool = False,
    organisation: str | None = None,
) -> dict[str, Any]:
    fields = ("stance", "quote", "url", "permalink", "retrieved_at", "organisation", "repository", "programme_year")
    others = [
        {key: other[key] for key in fields}
        for other in conflicts.get(row["topic"], ())
        if _conflict_key(other) != _conflict_key(row) and other["stance"] != row["stance"]
    ]
    uncertainty = row.get("rule_uncertainty", row["uncertainty"])
    score = row.get("rule_confidence", row["confidence"])
    if others:
        uncertainty = "Other rules on this topic give different directions."
    if stale:
        uncertainty = "The source could not be revalidated." + (f" {uncertainty}" if uncertainty else "")
    return {
        **row, "organisation": organisation or row["organisation"], "conflicts": others,
        "uncertainty": uncertainty, "confidence": min(score, 0.65) if uncertainty else score,
    }


def _conflict_key(row: Mapping[str, Any]) -> tuple:
    return row["url"], row["stance"], row["quote"], row.get("line")


def _explicit_changes(
    previous: Evidence | None,
    previous_rows: list[Evidence],
    active: list[dict[str, Any]],
    before: dict[str, dict[str, Any]],
    reading: dict[str, Any],
) -> list[dict[str, Any]]:
    if previous is None:
        return []
    changes = [
        {
            "kind": f"document_{kind}", "url": url, "previous_sha256": before.get(url, {}).get("body_sha256"),
            "body_sha256": reading["documents"].get(url, {}).get("body_sha256"),
        }
        for kind in ("changed", "added", "removed")
        for url in reading[f"{kind}_urls"]
    ]
    if changes and previous.method == METHOD:
        old = settle(_for_current_year([policy_evidence(row) for row in previous_rows]))
        new = settle(active)
        changes += [
            {"kind": "stance_changed", "topic": topic, "previous_stance": old[topic], "stance": stance}
            for topic, stance in new.items() if stance != old[topic]
        ]
    return changes
