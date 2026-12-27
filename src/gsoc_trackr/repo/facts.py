"""Basic facts about GitHub repositories, read in batches and stored as evidence."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote, urlsplit

from gsoc_trackr.net import Client
from gsoc_trackr.net.together import side_by_side
from gsoc_trackr.repo.names import repo_subject
from gsoc_trackr.store import AsOfView, EvidenceStore

METHOD = "github-repository/1"
BATCH = 40
OWNER_LIMIT = 300
_NOT_OWNERS = frozenset(
    [
        "orgs",
        "users",
        "features",
        "sponsors",
        "pulls",
        "issues",
        "search",
        "marketplace",
        "topics",
        "settings",
        "notifications",
        "about",
        "apps",
        "login",
        "explore",
        "collections",
        "enterprise",
        "stars",
        "solutions",
        "security",
        "resources",
        "open-source",
        "customer-stories",
        "platform",
        "trending",
        "readme",
        "site",
        "contact",
        "events",
        "partners",
    ]
)
_PART = re.compile(r"[A-Za-z0-9._-]+")
_FIELDS = """nameWithOwner isFork isArchived description homepageUrl stargazerCount diskUsage createdAt pushedAt
  primaryLanguage { name } licenseInfo { spdxId } defaultBranchRef { name } hasPullRequestsEnabled
  owner { __typename login } parent { nameWithOwner }
  pullRequests(states: OPEN) { totalCount } issues(states: OPEN) { totalCount }
  languages(first: 6, orderBy: {field: SIZE, direction: DESC}) { edges { size node { name } } }
  repositoryTopics(first: 12) { nodes { topic { name } } }"""


@dataclass(frozen=True, slots=True)
class RepoFacts:
    name: str
    owner_kind: str  # Organization or User
    parent: str | None
    description: str
    topics: tuple[str, ...]
    language: str | None
    languages: Mapping[str, int]
    stars: int
    disk_kb: int
    created_at: str
    pushed_at: str | None
    archived: bool
    licence: str | None
    open_pulls: int = 0
    open_issues: int = 0
    branch: str | None = None  # the default one
    takes_pulls: bool = True

    @property
    def document(self) -> str:
        return " ".join([self.name.split("/")[1], self.description, *self.topics])

    def as_value(self) -> dict[str, Any]:
        return {f: getattr(self, f) for f in self.__slots__} | {
            "topics": list(self.topics),
            "languages": dict(self.languages),
        }

    @classmethod
    def from_value(cls, value: Mapping[str, Any]) -> RepoFacts:
        return cls(**{**value, "topics": tuple(value["topics"])})


def repo_in_link(url: str | None) -> str | None:
    """``owner/name`` from any github.com address below a repository."""
    parts = urlsplit((url or "").strip())
    if (parts.hostname or "").removeprefix("www.") != "github.com":
        return None
    path = [p for p in unquote(parts.path).split("/") if p]
    if len(path) < 2 or path[0].lower() in _NOT_OWNERS:
        return None
    name = path[1].removesuffix(".git")
    return f"{path[0]}/{name}" if _PART.fullmatch(path[0]) and _PART.fullmatch(name) else None


def _facts(node: Mapping[str, Any]) -> RepoFacts:
    return RepoFacts(
        name=node["nameWithOwner"],
        owner_kind=node["owner"]["__typename"],
        parent=node["parent"]["nameWithOwner"] if node["parent"] else None,
        description=node["description"] or "",
        topics=tuple(t["topic"]["name"] for t in node["repositoryTopics"]["nodes"]),
        language=node["primaryLanguage"]["name"] if node["primaryLanguage"] else None,
        languages={e["node"]["name"]: e["size"] for e in node["languages"]["edges"]},
        stars=node["stargazerCount"],
        disk_kb=node["diskUsage"] or 0,
        created_at=node["createdAt"],
        pushed_at=node["pushedAt"],
        archived=node["isArchived"],
        licence=node["licenseInfo"]["spdxId"] if node["licenseInfo"] else None,
        open_pulls=node["pullRequests"]["totalCount"],
        open_issues=node["issues"]["totalCount"],
        branch=(node.get("defaultBranchRef") or {}).get("name"),
        takes_pulls=node.get("hasPullRequestsEnabled", True),
    )


def fetch_repositories(
    client: Client, names: Iterable[str], *, max_age: float = 7 * 86400
) -> dict[str, RepoFacts | None]:
    """Facts by lower-case requested name. ``None`` means GitHub shows no such public repository."""
    wanted = sorted({n.lower() for n in names})

    def read(batch: list[str]) -> dict[str, RepoFacts | None]:
        variables = {
            f"{k}{i}": v for i, n in enumerate(batch) for k, v in zip("on", n.split("/"), strict=True)
        }
        declared = ", ".join(f"${key}: String!" for key in variables)
        body = "\n".join(
            f"r{i}: repository(owner: $o{i}, name: $n{i}) {{ {_FIELDS} }}" for i in range(len(batch))
        )
        query = f"query({declared}) {{ rateLimit {{ remaining resetAt cost }}\n{body}\n}}"
        data = client.graphql(query, variables, max_age=max_age, missing_ok=True).json()["data"]
        return {n: _facts(data[f"r{i}"]) if data.get(f"r{i}") else None for i, n in enumerate(batch)}

    batches = [wanted[start : start + BATCH] for start in range(0, len(wanted), BATCH)]
    return {name: facts for found in side_by_side(read, batches) for name, facts in found.items()}


def with_roots(
    client: Client, names: Iterable[str], *, max_age: float = 7 * 86400
) -> dict[str, RepoFacts | None]:
    """Facts for each name after following forks to the root parent."""
    known = fetch_repositories(client, names, max_age=max_age)
    where = {name: name for name in known}
    for _ in range(5):
        parents = {f.parent.lower() for n in where.values() if (f := known[n]) and f.parent}
        missing = parents - known.keys()
        known |= fetch_repositories(client, missing, max_age=max_age)
        moved = {
            n: known[at].parent.lower() if known[at] and known[at].parent else at for n, at in where.items()
        }
        if moved == where:
            break
        where = moved
    return {name: known[at] for name, at in where.items()}


def fetch_owner(
    client: Client, owner: str, *, max_age: float = 7 * 86400, limit: int = OWNER_LIMIT
) -> list[RepoFacts]:
    """An organisation account's public non-fork repositories, most starred first."""
    query = f"""query($owner: String!, $cursor: String) {{ rateLimit {{ remaining resetAt cost }}
      repositoryOwner(login: $owner) {{ repositories(first: 50, after: $cursor, privacy: PUBLIC, isFork: false,
        ownerAffiliations: OWNER, orderBy: {{field: STARGAZERS, direction: DESC}}) {{
        pageInfo {{ hasNextPage endCursor }} nodes {{ {_FIELDS} }} }} }} }}"""
    repos: list[RepoFacts] = []
    cursor = None
    while len(repos) < limit:
        reply = client.graphql(query, {"owner": owner, "cursor": cursor}, max_age=max_age)
        account = reply.json()["data"]["repositoryOwner"]
        if account is None:
            break
        page = account["repositories"]
        repos += [_facts(n) for n in page["nodes"]]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    return repos[:limit]


def store_facts(
    store: EvidenceStore,
    facts: Iterable[RepoFacts],
    *,
    observed_at: str,
    asked: Mapping[str, RepoFacts] | None = None,
) -> list[int]:
    """One row for each repository. Those in ``asked`` are found under the name that was asked for as well.

    GitHub answers to an earlier name of a repository with the present one.
    """
    chosen = sorted(facts, key=lambda f: f.name.lower())
    named = [(f.name, f) for f in chosen]
    named += [(name, f) for name, f in (asked or {}).items() if name.lower() != f.name.lower()]
    body = json.dumps([f.as_value() for f in chosen], sort_keys=True).encode()
    with store.transaction():
        source = store.add_source(
            url="https://api.github.com/graphql", kind="github_graphql", observed_at=observed_at, body=body
        )
        return [
            store.add_evidence(
                subject=repo_subject(name),
                predicate="repository",
                value=f.as_value(),
                valid_at=observed_at,
                observed_at=observed_at,
                source=source,
                dated_by="observation",
                method=METHOD,
                confidence=1.0,
            )
            for name, f in named
        ]


def load_facts(view: AsOfView, name: str) -> tuple[RepoFacts, int, str] | None:
    """Latest stored facts, their evidence id and when they were read."""
    rows = view.select("repository", repo_subject(name))
    if not rows:
        return None
    newest = max(rows, key=lambda r: (r.observed_at, r.id))
    return RepoFacts.from_value(newest.value), newest.id, newest.observed_at
