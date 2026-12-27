"""Merge requests on any GitLab server, read through its GraphQL interface with GET requests only.

GitLab shows a project's members and their access levels to everyone. A maintainer here is a member who
can merge or close other people's work: access level 30 (Developer) or higher.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping
from typing import Any
from urllib.parse import quote, urlencode

from gsoc_trackr.net import Client
from gsoc_trackr.repo.facts import RepoFacts
from gsoc_trackr.repo.github import TooManyPullsError, earliest, mark_first, store_pulls
from gsoc_trackr.repo.model import PullRequest, Response
from gsoc_trackr.repo.names import elsewhere
from gsoc_trackr.store import EvidenceStore
from gsoc_trackr.timeutil import to_utc, utc_now

DEVELOPER = 30
AUTHORS_AT_ONCE = 20
# GitLab writes these actions as notes of its own.
_ACTIONS = {"approved this merge request": "review", "closed": "close", "requested changes": "review"}
_BOT = re.compile(r"(?:^(?:project|group)_\d+_bot|[-_.]bot$|^gitlab-bot$|^ghost$)", re.I)
_DOCUMENTS = re.compile(r"\.git(?:lab|hub)|docs?|documentation|contributing", re.I)
REQUESTS = """query($path: ID!, $since: Time!, $cursor: String) { project(fullPath: $path) {
  mergeRequests(first: 50, after: $cursor, sort: CREATED_DESC, createdAfter: $since) {
    pageInfo { hasNextPage endCursor }
    nodes { iid createdAt mergedAt closedAt draft author { username bot } mergeUser { username bot }
      labels(first: 20) { nodes { title } }
      notes(first: 50) { nodes { createdAt system body author { username bot } } } } } } }"""
MEMBERS = """query($path: ID!, $cursor: String) { project(fullPath: $path) {
  projectMembers(first: 100, after: $cursor, relations: [DIRECT, INHERITED, INVITED_GROUPS]) {
    pageInfo { hasNextPage endCursor } nodes { accessLevel { integerValue } user { username } } } } }"""
ABOUT = """query($path: ID!) { project(fullPath: $path) {
  fullPath description starCount archived openMergeRequestsCount openIssuesCount } }"""


def _ask(client: Client, server: str, query: str, variables: Mapping[str, Any], max_age: float) -> Any:
    asked = urlencode({"query": " ".join(query.split()), "variables": json.dumps(variables, sort_keys=True)})
    reply = client.get(f"https://{server}/api/graphql?{asked}", max_age=max_age)
    data = reply.json()
    if data.get("errors"):
        raise ValueError(f"{server} answered: {data['errors'][0].get('message')}")
    if data["data"]["project"] is None:
        raise ValueError(f"{server} shows no public project {variables['path']}")
    return data["data"]["project"], reply.fetched_at


def about(client: Client, repo: str, *, max_age: float = 86400) -> dict[str, Any]:
    server, path = elsewhere(repo)
    return _ask(client, server, ABOUT, {"path": path}, max_age)[0]


def facts_of(client: Client, repo: str, *, max_age: float = 86400) -> RepoFacts:
    """What the server says about a project, or about the one that it was forked from."""
    server, path = elsewhere(repo)

    def ask(path: str, more: str = "") -> Any:
        return client.get(
            f"https://{server}/api/v4/projects/{quote(path, safe='')}{more}", max_age=max_age
        ).json()

    about = ask(path)
    if parent := about.get("forked_from_project"):
        path = parent["path_with_namespace"]
        about = ask(path)
    languages = ask(path, "/languages")
    return RepoFacts(
        name=f"{server}/{path}",
        owner_kind="Organization",
        parent=None,
        description=about["description"] or "",
        topics=tuple(about.get("topics") or ()),
        language=max(languages, key=languages.get, default=None),
        languages=languages,
        stars=about.get("star_count") or 0,
        disk_kb=0,
        created_at=to_utc(about["created_at"]),
        pushed_at=to_utc(about["last_activity_at"]),
        archived=bool(about.get("archived")),
        licence=None,
        open_pulls=0,
        open_issues=about.get("open_issues_count") or 0,
        branch=about.get("default_branch"),
    )


def read_files(
    client: Client, repo: str, choose: Callable[[Iterable[str]], list[str]], *, max_age: float = 86400
) -> list[tuple[str, str, Any, str | None]]:
    """``(path, address, reply, last change)`` of chosen files at the top level and in documentation folders."""
    server, path = elsewhere(repo)
    api = f"https://{server}/api/v4/projects/{quote(path, safe='')}/repository"
    options = {"max_age": max_age, "ok": (200, 404)}
    top = client.get(f"{api}/tree?per_page=100&ref=HEAD", **options)
    entries = top.json() if top.status == 200 else []
    folders = [e["path"] for e in entries if e["type"] == "tree" and _DOCUMENTS.fullmatch(e["path"])]
    for folder in folders:
        address = f"{api}/tree?per_page=100&ref=HEAD&recursive=true&path={quote(folder, safe='')}"
        for page in client.pages(address, limit=10, **options):
            entries += page.json() if page.status == 200 else []
    found = []
    for name in choose(e["path"] for e in entries if e["type"] == "blob"):
        reply = client.get(f"https://{server}/{path}/-/raw/HEAD/{quote(name)}", **options)
        if reply.status == 200:
            log = client.get(f"{api}/commits?path={quote(name, safe='')}&per_page=1", **options)
            changed = log.json()[0]["committed_date"] if log.status == 200 and log.json() else None
            address = f"https://{server}/{path}/-/blob/HEAD/{quote(name)}"
            found.append((name, address, reply, to_utc(changed) if changed else None))
    return found


def maintainers(client: Client, repo: str, *, max_age: float = 86400) -> frozenset[str]:
    server, path = elsewhere(repo)
    names, cursor = set(), None
    while True:
        project, _ = _ask(client, server, MEMBERS, {"path": path, "cursor": cursor}, max_age)
        page = project["projectMembers"]
        names |= {
            m["user"]["username"]
            for m in page["nodes"]
            if m["user"] and m["accessLevel"]["integerValue"] >= DEVELOPER
        }
        if not page["pageInfo"]["hasNextPage"]:
            return frozenset(names)
        cursor = page["pageInfo"]["endCursor"]


def _is_bot(user: Mapping[str, Any] | None) -> bool:
    return bool(user) and (bool(user.get("bot")) or bool(_BOT.search(user["username"])))


def parse_request(node: Mapping[str, Any], staff: frozenset[str]) -> PullRequest:
    author = node["author"]
    login = author["username"] if author else "ghost"
    merger = node["mergeUser"]
    merged = to_utc(node["mergedAt"]) if node["mergedAt"] else None
    found = []
    for note in node["notes"]["nodes"]:
        by = note["author"]
        if not by or by["username"] == login or _is_bot(by):
            continue
        action = next((k for text, k in _ACTIONS.items() if note["body"].startswith(text)), None)
        if note["system"] and action is None:
            continue
        kind = action if note["system"] else "comment"
        # Only a member with rights, or the author, can close a merge request.
        trusted = by["username"] in staff or kind == "close"
        found.append(Response(to_utc(note["createdAt"]), by["username"], kind, trusted))
    if merged and merger and merger["username"] != login and not _is_bot(merger):
        found.append(Response(merged, merger["username"], "merge", True))
    closed = node["closedAt"] or node["mergedAt"]
    return PullRequest(
        number=int(node["iid"]),
        author=login,
        author_is_bot=_is_bot(author),
        created_at=to_utc(node["createdAt"]),
        merged_at=merged,
        closed_at=to_utc(closed) if closed else None,
        draft=node["draft"],
        association_when_read="MEMBER" if login in staff else "NONE",
        merged_by=merger["username"] if merged and merger else None,
        responses=earliest(found),
        labels=tuple(label["title"] for label in node["labels"]["nodes"]),
    )


def first_numbers(
    client: Client, repo: str, authors: Iterable[str], *, max_age: float = 86400
) -> dict[str, int | None]:
    server, path = elsewhere(repo)
    wanted, numbers = sorted({a for a in authors if re.fullmatch(r"[\w.-]+", a)}), {}
    for start in range(0, len(wanted), AUTHORS_AT_ONCE):
        batch = wanted[start : start + AUTHORS_AT_ONCE]
        fields = " ".join(
            f"a{i}: mergeRequests(authorUsername: {json.dumps(name)}, sort: CREATED_ASC, first: 1)"
            " { nodes { iid } }"
            for i, name in enumerate(batch)
        )
        query = f"query($path: ID!) {{ project(fullPath: $path) {{ {fields} }} }}"
        project, _ = _ask(client, server, query, {"path": path}, max_age)
        for i, name in enumerate(batch):
            nodes = project[f"a{i}"]["nodes"]
            numbers[name] = int(nodes[0]["iid"]) if nodes else None
    return numbers


def collect_requests(
    client: Client,
    store: EvidenceStore,
    repo: str,
    *,
    since: str,
    label: str | None = None,
    max_age: float = 3600,
    max_pages: int = 200,
) -> int:
    """Read every merge request opened since a day, decide who is new, and store the rows."""
    server, path = elsewhere(repo)
    staff = maintainers(client, repo)
    pulls, cursor, observed = [], None, utc_now()
    for _ in range(max_pages):
        variables = {"path": path, "since": to_utc(since), "cursor": cursor}
        project, observed = _ask(client, server, REQUESTS, variables, max_age)
        page = project["mergeRequests"]
        pulls += [parse_request(n, staff) for n in page["nodes"]]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    else:
        raise TooManyPullsError(f"{repo} has more than {max_pages * 50} merge requests since {since[:10]}.")
    people = {p.author for p in pulls if not p.author_is_bot}
    marked = mark_first(pulls, first_numbers(client, repo, people))
    chosen = [p for p in marked if label is None or label in p.labels]
    return store_pulls(
        store, repo, chosen, since=since, label=label, observed=observed,
        url=f"https://{server}/{path}/-/merge_requests", kind="gitlab_graphql", method="gitlab-requests/1",
    )  # fmt: skip
