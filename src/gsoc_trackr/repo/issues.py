"""Read open issues and decide, with reasons, whether anybody already has them."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from gsoc_trackr.net import Client
from gsoc_trackr.repo.claims import Claims
from gsoc_trackr.repo.github import is_bot
from gsoc_trackr.repo.model import MAINTAINER_ASSOCIATIONS
from gsoc_trackr.repo.names import repo_subject, split_name
from gsoc_trackr.repo.thread import (
    ASK,
    GIVEN,
    TAKE,
    plain,
    says_done,
    says_no,
    shorten,
    still_open,
    waits_for,
)
from gsoc_trackr.store import AsOfView, EvidenceStore
from gsoc_trackr.timeutil import FORMAT, parse_utc, to_utc

METHOD = "github-issues/2"
CLAIM_DAYS = 60
LATELY_DAYS = 30
BODY_LIMIT = 6000
_MISSING_LABEL = re.compile(r'without the label "([^"]+)"', re.I)

_PARTS = """
fragment Parts on Issue {
  number title body createdAt updatedAt locked authorAssociation
  author { __typename login }
  assignees(first: 5) { nodes { login } }
  labels(first: 15) { nodes { name } }
  reactions { totalCount }
  milestone { title }
  comments(last: 25) { totalCount nodes { createdAt body authorAssociation author { __typename login } } }
  timelineItems(last: 25, itemTypes: [CROSS_REFERENCED_EVENT, CONNECTED_EVENT]) { filteredCount nodes {
    ... on CrossReferencedEvent { createdAt willCloseTarget source { __typename
      ... on PullRequest { number state createdAt updatedAt repository { nameWithOwner } author { login } } } }
    ... on ConnectedEvent { createdAt subject { __typename
      ... on PullRequest { number state createdAt updatedAt repository { nameWithOwner } author { login } } } }
  } }
}
"""
ISSUES_QUERY = f"""
query($owner: String!, $name: String!, $cursor: String, $labels: [String!]) {{
  rateLimit {{ remaining resetAt cost }}
  repository(owner: $owner, name: $name) {{
    issues(first: 40, after: $cursor, states: OPEN, labels: $labels,
           orderBy: {{field: UPDATED_AT, direction: DESC}}) {{
      totalCount
      pageInfo {{ hasNextPage endCursor }}
      nodes {{ ...Parts }}
    }}
  }}
}}
{_PARTS}"""
ISSUE_QUERY = f"""
query($owner: String!, $name: String!, $number: Int!) {{
  rateLimit {{ remaining resetAt cost }}
  repository(owner: $owner, name: $name) {{ issue(number: $number) {{ state ...Parts }} }}
}}
{_PARTS}"""


@dataclass(frozen=True, slots=True)
class Comment:
    at: str
    by: str
    maintainer: bool
    text: str


@dataclass(frozen=True, slots=True)
class LinkedPull:
    repo: str
    number: int
    state: str
    updated_at: str
    author: str


@dataclass(frozen=True, slots=True)
class Issue:
    repo: str
    number: int
    title: str
    body: str
    created_at: str
    updated_at: str
    author: str
    by_maintainer: bool
    locked: bool
    labels: tuple[str, ...]
    assignees: tuple[str, ...]
    reactions: int
    milestone: str | None
    comment_count: int
    comments: tuple[Comment, ...]
    pulls: tuple[LinkedPull, ...]
    # Only the newest comments and links of a long thread are read. Unset if nothing is missing.
    comments_from: str | None = None
    links_missing: int = 0

    @property
    def url(self) -> str:
        return f"https://github.com/{self.repo}/issues/{self.number}"

    def as_value(self) -> dict[str, Any]:
        plain = {f: getattr(self, f) for f in self.__slots__}
        return {
            **plain,
            "comments": [[c.at, c.by, c.maintainer, c.text] for c in self.comments],
            "pulls": [[p.repo, p.number, p.state, p.updated_at, p.author] for p in self.pulls],
        }

    @classmethod
    def from_value(cls, value: Mapping[str, Any]) -> Issue:
        return cls(
            **{
                **value,
                "labels": tuple(value["labels"]),
                "assignees": tuple(value["assignees"]),
                "comments": tuple(Comment(*c) for c in value["comments"]),
                "pulls": tuple(LinkedPull(*p) for p in value["pulls"]),
            }
        )


@dataclass(frozen=True, slots=True)
class Availability:
    state: str  # free, doubtful, asked, taken
    reasons: tuple[str, ...]
    notes: tuple[str, ...] = ()  # worth knowing, whatever the state


def availability(issue: Issue, now: str) -> Availability:
    """Whether anybody has the issue, and whether there is work left.

    ``taken`` has a person or an open pull request on it. ``asked`` means somebody asked and got no answer.
    ``doubtful`` means that a comment says it may be done, that a maintainer sees no fault, does not want it or
    does not offer it, or that a part of the thread was not read in which somebody may have taken it.
    """
    since = (parse_utc(to_utc(now)) - timedelta(days=CLAIM_DAYS)).strftime(FORMAT)
    claims = Claims()
    old, done, no = "", "", ""
    for comment in issue.comments:
        text, day = plain(comment.text), comment.at[:10]
        if still_open(text):
            done = ""
        elif sentence := says_done(text):
            done = f'a comment of {day} says that it may be done: "{shorten(sentence)}"'
        if comment.maintainer and (GIVEN.search(text) or still_open(text)):
            no = ""
        if comment.maintainer and (sentence := says_no(text)) and not _label_given(sentence, issue.labels):
            no = f'a maintainer wrote on {day}: "{shorten(sentence)}"'
        if comment.at >= since:
            claims.read(comment.by, comment.maintainer, text, day)
        elif not comment.maintainer and (TAKE.search(text) or ASK.search(text)):
            old = (
                f"{'claimed' if TAKE.search(text) else 'asked for'} on {day}, nothing followed in this thread"
            )
    notes = tuple(n for n in (old, _attempts(issue), _waiting(issue), _lately(issue, now)) if n)
    if taken := [*_held(issue), *claims.held.values()]:
        return Availability("taken", tuple(dict.fromkeys(taken)), notes)
    if doubts := [d for d in (no, done, *_unread(issue, since)) if d]:
        return Availability("doubtful", tuple(doubts), notes)
    if claims.asked:
        return Availability("asked", tuple(dict.fromkeys(claims.asked.values())), notes)
    return Availability(
        "free", (f"open, unassigned, no open pull request, no claim in {CLAIM_DAYS} days",), notes
    )


def _label_given(sentence: str, labels: Iterable[str]) -> bool:
    """Whether the label for want of which a claim was refused is there now."""
    missing = _MISSING_LABEL.search(sentence)
    return bool(missing) and missing[1].lower() in (label.lower() for label in labels)


def _unread(issue: Issue, since: str) -> list[str]:
    """What of a long thread is missing and could change the answer."""
    missing = []
    if issue.comments_from and issue.comments_from > since:
        missing.append(
            f"it has {issue.comment_count} comments, of which only the newest were read, back to"
            f" {issue.comments_from[:10]}, so an earlier claim may be missing here"
        )
    if issue.links_missing:
        missing.append(
            f"{issue.links_missing} earlier links to it were not read, and one may be an open pull request"
        )
    return missing


def _held(issue: Issue) -> list[str]:
    """Reasons outside the thread to think that somebody has it or that it is done."""
    held = []
    if issue.assignees:
        held.append(f"assigned to {len(issue.assignees)} person" + "s" * (len(issue.assignees) > 1))
    for pull in issue.pulls:
        if pull.state == "OPEN":
            held.append(f"open pull request {pull.repo}#{pull.number}")
        elif pull.state == "MERGED" and pull.repo.lower() == issue.repo.lower():
            held.append(f"pull request #{pull.number} was merged for it, may be done")
    if issue.locked:
        held.append("locked")
    return held


def _attempts(issue: Issue) -> str:
    closed = [p for p in issue.pulls if p.state == "CLOSED" and p.repo.lower() == issue.repo.lower()]
    listed = ", ".join(f"#{p.number}" for p in closed)
    if not closed:
        return ""
    if len(closed) == 1:
        return f"an earlier pull request for it was closed without a merge: {listed}"
    return f"earlier pull requests for it were closed without a merge: {listed}"


def _lately(issue: Issue, now: str) -> str:
    """Somebody other than its author and the maintainers wrote in it. They often start without saying so."""
    since = (parse_utc(to_utc(now)) - timedelta(days=LATELY_DAYS)).strftime(FORMAT)
    days = [c.at[:10] for c in issue.comments if c.at >= since and not c.maintainer and c.by != issue.author]
    return f"somebody who may be working on it wrote in it on {days[-1]}" if days else ""


def _waiting(issue: Issue) -> str:
    sentence = waits_for(issue.title, issue.body, [(c.maintainer, c.text) for c in issue.comments])
    return f'may wait for other work: "{shorten(sentence)}"' if sentence else ""


def last_comment(issue: Issue) -> dict[str, Any] | None:
    """The newest one with words in it. Commands to a bot say nothing to a reader."""
    for comment in reversed(issue.comments):
        text = shorten(comment.text)
        if text and not text.startswith("/"):
            return {"at": comment.at[:10], "by_maintainer": comment.maintainer, "text": text}
    return None


def parse_issue(repo: str, node: Mapping[str, Any]) -> Issue:
    comments, links = node["comments"]["nodes"], node["timelineItems"]["nodes"]
    pulls = []
    for event in links:
        source = event.get("source") or event.get("subject") or {}
        if source.get("__typename") == "PullRequest":
            pulls.append(
                LinkedPull(
                    source["repository"]["nameWithOwner"],
                    source["number"],
                    source["state"],
                    to_utc(source["updatedAt"]),
                    (source["author"] or {}).get("login", "ghost"),
                )
            )
    return Issue(
        repo=repo,
        number=node["number"],
        title=node["title"],
        body=(node["body"] or "")[:BODY_LIMIT],
        created_at=to_utc(node["createdAt"]),
        updated_at=to_utc(node["updatedAt"]),
        author=(node["author"] or {}).get("login", "ghost"),
        by_maintainer=node["authorAssociation"] in MAINTAINER_ASSOCIATIONS,
        locked=node["locked"],
        labels=tuple(n["name"] for n in node["labels"]["nodes"]),
        assignees=tuple(n["login"] for n in node["assignees"]["nodes"]),
        reactions=node["reactions"]["totalCount"],
        milestone=(node["milestone"] or {}).get("title"),
        comment_count=node["comments"]["totalCount"],
        comments=tuple(
            Comment(to_utc(c["createdAt"]), (c["author"] or {}).get("login", "ghost"),
                    c["authorAssociation"] in MAINTAINER_ASSOCIATIONS, c["body"][:BODY_LIMIT])
            for c in comments
            if not is_bot(c["author"])
        ),
        pulls=tuple(dict.fromkeys(pulls)),
        comments_from=to_utc(comments[0]["createdAt"]) if node["comments"]["totalCount"] > len(comments) else None,
        links_missing=max(0, node["timelineItems"].get("filteredCount", 0) - len(links)),
    )  # fmt: skip


def iterate_issues(
    client: Client, repo: str, *, labels: Iterable[str] = (), limit: int = 200, max_age: float = 1800
) -> Iterator[tuple[str, list[Issue]]]:
    owner, name = split_name(repo)
    cursor, count = None, 0
    while True:
        variables = {"owner": owner, "name": name, "cursor": cursor, "labels": sorted(labels) or None}
        reply = client.graphql(ISSUES_QUERY, variables, max_age=max_age)
        repository = reply.json()["data"]["repository"]
        if repository is None:
            raise ValueError(f"{repo} is not a public repository")
        page = repository["issues"]
        yield reply.fetched_at, [parse_issue(repo, n) for n in page["nodes"]]
        count += len(page["nodes"])
        if not page["pageInfo"]["hasNextPage"] or count >= limit:
            return
        cursor = page["pageInfo"]["endCursor"]


def issue_subject(repo: str, number: int) -> str:
    return f"issue:github.com/{repo.lower()}#{number}"


Known = tuple[Issue, int, str]  # with its evidence id and the time it was read


def _store(
    store: EvidenceStore, repo: str, issues: Iterable[Issue], observed_at: str
) -> tuple[int, list[Known]]:
    """The id of the source, and each issue with its evidence."""
    issues = list(issues)
    seen = {"valid_at": observed_at, "observed_at": observed_at, "dated_by": "observation"}
    source = store.add_source(
        url=f"https://github.com/{repo}/issues", kind="github_graphql", observed_at=observed_at,
        body=repr([(i.number, i.updated_at) for i in issues]).encode(),
    )  # fmt: skip
    rows = [
        store.add_evidence(
            subject=issue_subject(repo, issue.number), predicate="issue", value=issue.as_value(),
            source=source, method=METHOD, confidence=1.0, **seen,
        )
        for issue in issues
    ]  # fmt: skip
    return source, [(issue, row, observed_at) for issue, row in zip(issues, rows, strict=True)]


def collect_issues(client: Client, store: EvidenceStore, repo: str, **options: Any) -> list[Known]:
    """Read the open issues that changed last, and note which ones they were.

    An issue that is closed later is missing in the next reading. Nothing else tells that it is gone.
    """
    found: dict[int, Known] = {}
    pages = list(iterate_issues(client, repo, **options))
    last = max(observed_at for observed_at, _ in pages)
    with store.transaction():
        for observed_at, issues in pages:
            source, rows = _store(store, repo, issues, observed_at)
            found |= {row[0].number: row for row in rows}
        store.add_evidence(
            subject=repo_subject(repo), predicate="issues_read", value={"issues": [i for _, i, _ in found.values()]},
            valid_at=last, observed_at=last, source=source, dated_by="observation", method=METHOD, confidence=1.0,
        )  # fmt: skip
    return list(found.values())


def collect_issue(
    client: Client, store: EvidenceStore, repo: str, number: int, *, max_age: float = 600
) -> Known | None:
    """Read one issue, whenever it was last active. None if no open issue has this number."""
    owner, name = split_name(repo)
    reply = client.graphql(
        ISSUE_QUERY, {"owner": owner, "name": name, "number": number}, max_age=max_age, missing_ok=True
    )
    node = (reply.json()["data"]["repository"] or {}).get("issue")
    if not node or node["state"] != "OPEN":
        return None
    with store.transaction():
        return _store(store, repo, [parse_issue(repo, node)], reply.fetched_at)[1][0]


def load_issues(view: AsOfView, repo: str) -> list[Known]:
    """The open issues of the last reading, upgraded with any newer thread-completion snapshot."""
    readings = view.select("issues_read", repo_subject(repo))
    if not readings:
        return []
    last = set(max(readings, key=lambda r: (r.observed_at, r.id)).value["issues"])
    rows = view.select("issue", prefix=f"issue:github.com/{repo.lower()}#")
    in_snapshot = {r.subject: r for r in rows if r.id in last}
    if not in_snapshot:
        return []
    latest_by_subject = dict(in_snapshot)
    for r in rows:
        prev = latest_by_subject.get(r.subject)
        if prev is not None and (r.observed_at, r.id) > (prev.observed_at, prev.id):
            latest_by_subject[r.subject] = r
    return [(Issue.from_value(r.value), r.id, r.observed_at) for r in latest_by_subject.values()]
