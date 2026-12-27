"""Read half a year of a busy repository without reading all of it in full.

The newest pull requests are read in full, because they show who reviews and merges. Older ones are listed
without detail, which GitHub answers about ten times faster, and only those by newcomers are then read in
full. What happened to newcomers' first pull requests is complete for the whole window that way.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta
from math import ceil
from typing import Any

from gsoc_trackr.net import Client
from gsoc_trackr.net.together import side_by_side
from gsoc_trackr.repo.github import (
    METHOD,
    PAGE_SIZE,
    PULL_FIELDS,
    TooManyPullsError,
    first_pull_numbers,
    is_bot,
    iterate_pulls,
    mark_first,
    parse_pull,
    store_pulls,
    with_all_answers,
)
from gsoc_trackr.repo.model import PullRequest
from gsoc_trackr.repo.names import split_name
from gsoc_trackr.store import EvidenceStore
from gsoc_trackr.timeutil import FORMAT, parse_utc, to_utc, utc_now

IN_FULL = 300
DETAILS_BATCH = 40

LIST_QUERY = """
query($owner: String!, $name: String!, $cursor: String, $labels: [String!]) {
  rateLimit { remaining resetAt cost }
  repository(owner: $owner, name: $name) {
    pullRequests(first: 100, after: $cursor, labels: $labels, orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes { number createdAt author { __typename login } }
    }
  }
}
"""


@dataclass(frozen=True, slots=True)
class Listed:
    number: int
    author: str
    is_bot: bool
    created_at: str


def list_older(
    client: Client, repo: str, cursor: str | None, *, since: str, label: str | None, at_most: int, max_age: float
) -> tuple[list[Listed], bool]:  # fmt: skip
    """Pull requests behind ``cursor``, newest first, and whether the limit came before ``since``."""
    owner, name = split_name(repo)
    found: list[Listed] = []
    while len(found) < at_most:
        variables = {"owner": owner, "name": name, "cursor": cursor, "labels": [label] if label else None}
        reply = client.graphql(LIST_QUERY, variables, max_age=max_age)
        page = reply.json()["data"]["repository"]["pullRequests"]
        rows = [
            Listed(n["number"], n["author"]["login"] if n["author"] else "ghost", is_bot(n["author"]),
                   to_utc(n["createdAt"]))
            for n in page["nodes"]
        ]  # fmt: skip
        found += [row for row in rows if row.created_at >= since]
        if not page["pageInfo"]["hasNextPage"] or rows[-1].created_at < since:
            return found, False
        cursor = page["pageInfo"]["endCursor"]
    return found, True


def read_by_number(
    client: Client, repo: str, numbers: Iterable[int], *, max_age: float
) -> tuple[list[PullRequest], list[str]]:
    """The given pull requests in full, and when each batch was read."""
    owner, name = split_name(repo)
    wanted = list(numbers)

    def read(batch: list[int]) -> tuple[list[PullRequest], str]:
        fields = "\n".join(
            f"p{i}: pullRequest(number: {number}) {{ {PULL_FIELDS} }}" for i, number in enumerate(batch)
        )
        query = (
            "query($owner: String!, $name: String!) { rateLimit { remaining resetAt cost }"
            f" repository(owner: $owner, name: $name) {{ {fields} }} }}"
        )
        reply = client.graphql(query, {"owner": owner, "name": name}, max_age=max_age)
        nodes = reply.json()["data"]["repository"].values()
        pulls = [parse_pull(with_all_answers(client, repo, node, max_age=max_age)) for node in nodes]
        return pulls, reply.fetched_at

    parts = side_by_side(read, [wanted[i : i + DETAILS_BATCH] for i in range(0, len(wanted), DETAILS_BATCH)])
    return [pull for pulls, _ in parts for pull in pulls], [at for _, at in parts]


def _in_full(
    client: Client, repo: str, *, cursor: str | None = None, max_pages: int, **options: Any
) -> tuple[list[tuple[str, list[PullRequest]]], str | None]:
    """Pages read in full, and the cursor behind them if the window goes on there."""
    pages: list[tuple[str, list[PullRequest]]] = []
    if max_pages < 1:
        return pages, cursor
    try:
        for page in iterate_pulls(client, repo, cursor=cursor, max_pages=max_pages, **options):
            pages.append(page)
    except TooManyPullsError as stopped:
        return pages, stopped.cursor
    return pages, None


def _just_after(moment: str) -> str:
    """The next page may hold another pull request from the same second, so a window begins one later."""
    return (parse_utc(moment) + timedelta(seconds=1)).strftime(FORMAT)


def collect_window(
    client: Client,
    store: EvidenceStore,
    repo: str,
    *,
    since: str,
    at_most: int,
    in_full: int = IN_FULL,
    label: str | None = None,
    max_age: float = 3600,
) -> int:
    """Look through at most ``at_most`` pull requests, newest first. The first ``in_full`` are read in full.

    If the limit comes before ``since``, the stored window begins later and says so.
    """
    start = to_utc(since)
    options = {"since": start, "label": label, "max_age": max_age}
    more = max(1, ceil(min(in_full, at_most) / PAGE_SIZE)) - 1
    pages, behind = _in_full(client, repo, max_pages=1, **options)
    listed: list[Listed] = []
    cut = False
    if first_page := behind:
        # Everything behind the first page is listed while the next pages are read in full.
        (rest, behind), (listed, cut) = side_by_side(
            lambda read: read(),
            (
                lambda: _in_full(client, repo, cursor=first_page, max_pages=more, **options),
                lambda: list_older(client, repo, first_page, at_most=at_most - PAGE_SIZE, **options),
            ),
        )
        pages += rest
    newest = [pull for _, page in pages for pull in page]
    known = {p.number for p in newest}
    older = [x for x in listed if x.number not in known] if behind else []
    cut = bool(behind) and (cut or len(newest) + len(older) > at_most)
    older = older[: max(at_most - len(newest), 0)]
    full_since = _just_after(newest[-1].created_at) if behind else start
    if cut:
        start = _just_after(older[-1].created_at) if older else full_since
    people = {p.author for p in newest if not p.author_is_bot} | {x.author for x in older if not x.is_bot}
    first = first_pull_numbers(client, repo, people)
    # Without an answer from the search it stays open whether the author is new, and that is reported too.
    wanted = [x.number for x in older if not x.is_bot and x.number <= (first.get(x.author) or x.number)]
    details, times = read_by_number(client, repo, wanted, max_age=max_age)
    return store_pulls(
        store, repo, mark_first([*newest, *details], first), since=start, label=label,
        observed=max([*(at for at, _ in pages), *times], default=utc_now()),
        url=f"https://github.com/{repo}/pulls", kind="github_graphql", method=METHOD,
        window={"looked_through": len(newest) + len(older), "cut": cut, "in_full_since": full_since,
                "in_full": len(newest)},
    )  # fmt: skip
