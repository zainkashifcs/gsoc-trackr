"""Collect pull requests from GitHub through read-only GraphQL queries."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import replace
from functools import cache
from importlib import resources
from typing import Any, NamedTuple

from gsoc_trackr.net import Client
from gsoc_trackr.net.together import side_by_side
from gsoc_trackr.repo.model import MAINTAINER_ASSOCIATIONS, PullRequest, Response
from gsoc_trackr.repo.names import repo_key, repo_subject, split_name
from gsoc_trackr.store import AsOfView, EvidenceStore
from gsoc_trackr.store.database import canonical_json
from gsoc_trackr.timeutil import to_utc, utc_now

METHOD = "github-pulls/2"
FIRST_CHECK_BATCH = 20
# Company-managed accounts end in an underscore and a short code.
_LOGIN = re.compile(r"[A-Za-z0-9-]+(?:_[A-Za-z0-9]+)?(\[bot\])?")
PAGE_SIZE = 50  # as in the query below
FIRST_ANSWERS = 20
MORE_ANSWER_PAGES = 10

PULL_FIELDS = """
        number createdAt updatedAt mergedAt closedAt isDraft authorAssociation
        author { __typename login }
        mergedBy { __typename login }
        labels(first: 20) { nodes { name } }
        comments(first: 20) { totalCount nodes { createdAt authorAssociation author { __typename login } } }
        reviews(first: 20) { totalCount nodes { createdAt authorAssociation author { __typename login } } }
        timelineItems(last: 10, itemTypes: [CLOSED_EVENT]) {
          nodes { ... on ClosedEvent { createdAt actor { __typename login } } }
        }
"""
PULLS_QUERY = (
    """
query($owner: String!, $name: String!, $cursor: String, $order: IssueOrderField!, $labels: [String!]) {
  rateLimit { remaining resetAt cost }
  repository(owner: $owner, name: $name) {
    nameWithOwner
    pullRequests(first: 50, after: $cursor, labels: $labels, orderBy: {field: $order, direction: DESC}) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes {"""
    + PULL_FIELDS
    + """      }
    }
  }
}
"""
)
ANSWERS_QUERY = """
query($owner: String!, $name: String!, $number: Int!, $comments: String, $reviews: String) {
  rateLimit { remaining resetAt cost }
  repository(owner: $owner, name: $name) { pullRequest(number: $number) {
    comments(first: 100, after: $comments) { pageInfo { hasNextPage endCursor }
      nodes { createdAt authorAssociation author { __typename login } } }
    reviews(first: 100, after: $reviews) { pageInfo { hasNextPage endCursor }
      nodes { createdAt authorAssociation author { __typename login } } } } } }
"""


class TooManyPullsError(ValueError):
    """The window is too large to read. Nothing is stored, because a cut-off group would be biased."""

    def __init__(self, message: str, cursor: str | None = None) -> None:
        super().__init__(message)
        self.cursor = cursor  # where the list goes on


class Coverage(NamedTuple):
    """What has been read without a gap: newcomers' first pull requests from ``since`` to ``read_at``."""

    since: str
    read_at: str
    # From here on every pull request was read in full, by newcomers or not. None if that is all of them.
    in_full_since: str
    in_full: int | None = None
    # Set if a limit made the window shorter than asked for: how many pull requests were looked through.
    looked_through: int | None = None
    evidence: tuple[int, ...] = ()  # the reading of the window and the last update of it


def pull_prefix(repo: str) -> str:
    return f"pr:{repo_key(repo)}#"


@cache
def _service_accounts() -> tuple[frozenset[str], tuple[str, ...]]:
    raw = json.loads(
        resources.files("gsoc_trackr.data").joinpath("service_accounts.json").read_text(encoding="utf-8")
    )
    return frozenset(raw["logins"]), tuple(raw["suffixes"])


def is_bot(actor: Mapping[str, Any] | None) -> bool:
    if not actor:
        return False
    login = actor["login"].lower()
    logins, suffixes = _service_accounts()
    return actor.get("__typename") == "Bot" or login.endswith(suffixes) or login in logins


def _by_maintainer(item: Mapping[str, Any], author: str) -> bool:
    who = item["author"]
    return (
        item["authorAssociation"] in MAINTAINER_ASSOCIATIONS
        and bool(who)
        and who["login"] != author
        and not is_bot(who)
    )


def with_all_answers(
    client: Client, repo: str, node: Mapping[str, Any], *, max_age: float = 3600
) -> Mapping[str, Any]:
    """Read on where the first 20 comments or reviews are not all and none of them is a maintainer's."""
    author = node["author"]["login"] if node["author"] else "ghost"
    short = [
        field
        for field in ("comments", "reviews")
        if node[field].get("totalCount", 0) > FIRST_ANSWERS
        and not any(_by_maintainer(item, author) for item in node[field]["nodes"])
    ]
    if not short:
        return node
    owner, name = split_name(repo)
    found: dict[str, list[Any]] = {field: [] for field in short}
    cursors: dict[str, str | None] = {"comments": None, "reviews": None}
    for _ in range(MORE_ANSWER_PAGES):
        variables = {"owner": owner, "name": name, "number": node["number"], **cursors}
        reply = client.graphql(ANSWERS_QUERY, variables, max_age=max_age).json()["data"]["repository"]
        pull = reply["pullRequest"]
        found = {field: [*rows, *pull[field]["nodes"]] for field, rows in found.items()}
        cursors = {f: pull[f]["pageInfo"]["endCursor"] or c for f, c in cursors.items()}
        if not any(
            pull[f]["pageInfo"]["hasNextPage"] and not any(_by_maintainer(i, author) for i in found[f])
            for f in short
        ):
            break
    return {**node, **{field: {**node[field], "nodes": rows} for field, rows in found.items()}}


def parse_pull(node: Mapping[str, Any]) -> PullRequest:
    author = node["author"]
    login = author["login"] if author else "ghost"
    created = to_utc(node["createdAt"])
    merged = to_utc(node["mergedAt"]) if node["mergedAt"] else None
    closed = to_utc(node["closedAt"]) if node["closedAt"] else None
    merger = node["mergedBy"]
    found = [
        Response(
            to_utc(item["createdAt"]),
            item["author"]["login"],
            kind,
            item["authorAssociation"] in MAINTAINER_ASSOCIATIONS,
        )
        for kind, field in (("comment", "comments"), ("review", "reviews"))
        for item in node[field]["nodes"]
        if item["author"] and item["author"]["login"] != login and not is_bot(item["author"])
    ]
    if merged and merger and merger["login"] != login and not is_bot(merger):
        found.append(Response(merged, merger["login"], "merge", True))
    for event in node["timelineItems"]["nodes"]:
        actor = event.get("actor")
        if actor and actor["login"] != login and not is_bot(actor):
            # Only people with write or triage access can close someone else's pull request. It stays an
            # answer if the pull request was opened again later.
            found.append(Response(to_utc(event["createdAt"]), actor["login"], "close", True))
    return PullRequest(
        number=node["number"],
        author=login,
        author_is_bot=is_bot(author),
        created_at=created,
        merged_at=merged,
        closed_at=closed,
        draft=node["isDraft"],
        association_when_read=node["authorAssociation"],
        merged_by=merger["login"] if merger else None,
        responses=earliest(found),
        labels=tuple(label["name"] for label in node["labels"]["nodes"]),
    )


def earliest(found: list[Response]) -> tuple[Response, ...]:
    """Keep the first response by anyone and the first by a maintainer. Reports need no more."""
    ordered = sorted(found, key=lambda r: (r.at, not r.maintainer, r.by))
    if not ordered:
        return ()
    staff = next((r for r in ordered if r.maintainer), None)
    return tuple(dict.fromkeys(r for r in (ordered[0], staff) if r is not None))


def iterate_pulls(
    client: Client,
    repo: str,
    *,
    since: str,
    order: str = "CREATED_AT",
    label: str | None = None,
    max_age: float = 3600,
    max_pages: int = 200,
    cursor: str | None = None,
) -> Iterator[tuple[str, list[PullRequest]]]:
    """Yield pages of pull requests, newest first, until one is older than ``since``."""
    owner, name = split_name(repo)
    start = to_utc(since)
    field = "createdAt" if order == "CREATED_AT" else "updatedAt"
    for _ in range(max_pages):
        labels = [label] if label else None
        variables = {"owner": owner, "name": name, "cursor": cursor, "order": order, "labels": labels}
        reply = client.graphql(PULLS_QUERY, variables, max_age=max_age)
        repository = reply.json()["data"]["repository"]
        if repository is None:
            raise ValueError(f"{repo} is not a public repository")
        page = repository["pullRequests"]
        recent = [n for n in page["nodes"] if to_utc(n[field]) >= start]
        kept = [parse_pull(with_all_answers(client, repo, n, max_age=max_age)) for n in recent]
        yield reply.fetched_at, kept
        if len(kept) < len(page["nodes"]) or not page["pageInfo"]["hasNextPage"]:
            return
        cursor = page["pageInfo"]["endCursor"]
    raise TooManyPullsError(
        f"{repo} has more than {max_pages * PAGE_SIZE} pull requests since {start[:10]}."
        " Use a later start or a label.",
        cursor,
    )


def first_pull_numbers(
    client: Client, repo: str, authors: Iterable[str], *, max_age: float = 86400
) -> dict[str, int | None]:
    """Each author's earliest pull request number in the repository, None if search cannot say."""
    split_name(repo)
    wanted = sorted({a for a in authors if _LOGIN.fullmatch(a) and a != "ghost"})

    def ask(batch: list[str]) -> dict[str, int | None]:
        fields = "\n".join(
            f"a{i}: search(type: ISSUE, first: 1, query: "
            f"{json.dumps(f'repo:{repo} is:pr author:{login} sort:created-asc')})"
            " { nodes { ... on PullRequest { number } } }"
            for i, login in enumerate(batch)
        )
        data = client.graphql(f"query {{ {fields} }}", max_age=max_age).json()["data"]
        found = {login: data[f"a{i}"]["nodes"] for i, login in enumerate(batch)}
        return {login: nodes[0]["number"] if nodes else None for login, nodes in found.items()}

    batches = [wanted[i : i + FIRST_CHECK_BATCH] for i in range(0, len(wanted), FIRST_CHECK_BATCH)]
    return {login: first for part in side_by_side(ask, batches) for login, first in part.items()}


def mark_first(pulls: Iterable[PullRequest], numbers: Mapping[str, int | None]) -> list[PullRequest]:
    """Set ``first_by_author``. An author the search could not find stays unknown.

    GitHub's search now and then leaves out a pull request, so an earlier one among ``pulls`` counts too.
    """
    pulls = list(pulls)
    seen = {p.author: p.number for p in sorted(pulls, key=lambda p: -p.number)}  # the lowest one stays

    def verdict(pull: PullRequest) -> bool | None:
        first = numbers.get(pull.author)
        return None if first is None else pull.number == min(first, seen[pull.author])

    return [replace(p, first_by_author=None if p.author_is_bot else verdict(p)) for p in pulls]


def collect_pulls(
    client: Client,
    store: EvidenceStore,
    repo: str,
    *,
    since: str,
    order: str = "CREATED_AT",
    label: str | None = None,
    max_age: float = 3600,
    max_pages: int = 200,
    update: bool = False,
) -> int:
    """Read pull requests, decide who is new, and store one evidence row for each.

    ``update`` says that everything older is known already, so this extends the last reading.
    """
    options = {"since": since, "order": order, "label": label, "max_age": max_age, "max_pages": max_pages}
    pages = list(iterate_pulls(client, repo, **options))
    pulls = [p for _, page in pages for p in page]
    people = {p.author for p in pulls if not p.author_is_bot}
    marked = mark_first(pulls, first_pull_numbers(client, repo, people))
    observed = max((at for at, _ in pages), default=utc_now())
    return store_pulls(
        store, repo, marked, since=since, label=label, observed=observed, whole=order == "CREATED_AT",
        url=f"https://github.com/{repo}/pulls", kind="github_graphql", method=METHOD,
        window={"update": True} if update else None,
    )  # fmt: skip


def store_pulls(
    store: EvidenceStore,
    repo: str,
    pulls: list[PullRequest],
    *,
    since: str,
    label: str | None,
    observed: str,
    url: str,
    kind: str,
    method: str,
    whole: bool = True,
    window: Mapping[str, Any] | None = None,
) -> int:
    """One evidence row per pull request. ``whole`` says that nothing opened since then is missing.

    ``window`` says what else is to be known about this reading.
    """
    seen = {"valid_at": observed, "observed_at": observed, "dated_by": "observation", "confidence": 1.0}
    with store.transaction():
        source = store.add_source(
            url=url,
            kind=kind,
            observed_at=observed,
            body=canonical_json([p.as_value() for p in pulls]).encode(),
            note=f"{'opened' if whole else 'changed'} since {to_utc(since)}"
            + (f" label {label}" if label else ""),
        )
        if whole:
            store.add_evidence(
                subject=repo_subject(repo),
                predicate="pulls_read",
                value={"since": to_utc(since), "label": label, "count": len(pulls), **(window or {})},
                source=source,
                method=method,
                **seen,
            )
        for pull in pulls:
            store.add_evidence(
                subject=f"{pull_prefix(repo)}{pull.number}",
                predicate="pull_request",
                value=pull.as_value(),
                source=source,
                method=method,
                **seen,
            )
    return len(pulls)


def load_pulls(
    view: AsOfView, repo: str, *, label: str | None = None
) -> tuple[list[PullRequest], dict[int, int]]:
    """Latest known state of each pull request, and the evidence row behind it."""
    latest: dict[int, tuple[PullRequest, int]] = {}
    for row in view.select("pull_request", prefix=pull_prefix(repo)):
        latest[row.value["number"]] = (PullRequest.from_value(row.value), row.id)
    chosen = {n: found for n, found in sorted(latest.items()) if label is None or label in found[0].labels}
    return [pull for pull, _ in chosen.values()], {n: row_id for n, (_, row_id) in chosen.items()}


def pulls_coverage(view: AsOfView, repo: str, label: str | None = None) -> Coverage | None:
    """The window known today, or None."""
    covered = None
    for row in view.select("pulls_read", repo_subject(repo)):
        value, cut = row.value, row.value.get("cut", False)
        if value["label"] != label and (value["label"] is not None or cut):
            continue
        own = Coverage(
            value["since"],
            row.observed_at,
            value.get("in_full_since", value["since"]),
            value.get("in_full"),
            value["looked_through"] if cut else None,
            (row.id,),
        )
        if covered and value.get("update"):
            covered = covered._replace(read_at=own.read_at, evidence=(covered.evidence[0], row.id))
        else:
            # A new reading stands on its own, because states read before it are out of date.
            covered = own
    return covered
