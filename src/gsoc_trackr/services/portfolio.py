"""Your own public contributions: where each target stands and what is waiting."""

from __future__ import annotations

import re
from contextlib import closing
from datetime import timedelta
from typing import Any

from gsoc_trackr.repo.names import elsewhere, repo_subject
from gsoc_trackr.services import repositories
from gsoc_trackr.services.context import Trackr, TrackrError, notes_of
from gsoc_trackr.services.matching import profile_of
from gsoc_trackr.timeutil import parse_utc

NEXT_STEP = {
    "not started": "Set the project up, then open one small pull request.",
    "opened": "Wait for the usual answer time before you ask, then ask once.",
    "answered": "Finish this review before you open anything else.",
    "merged": "Take one issue that changes behaviour and needs a test.",
    "substantial": "Discuss the proposal with the people who reviewed you.",
}
NOT_READ = "not read"
STAGES = (NOT_READ, *NEXT_STEP)
_STAFF = ("OWNER", "MEMBER", "COLLABORATOR")
_LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
_QUERY = """query($q: String!, $cursor: String) { rateLimit { remaining resetAt cost }
  search(query: $q, type: ISSUE, first: 50, after: $cursor) { pageInfo { hasNextPage endCursor } nodes {
    ... on PullRequest { number title url state createdAt mergedAt additions deletions isDraft
      repository { nameWithOwner }
      reviews(first: 10) { nodes { author { login } authorAssociation submittedAt } }
      comments(first: 20) { nodes { author { login } authorAssociation createdAt } } } } } }"""


def _answered(pull: dict[str, Any], login: str) -> str | None:
    """When a maintainer first reacted, or None."""
    notes = [(r["submittedAt"], r) for r in pull["reviews"]["nodes"]]
    notes += [(c["createdAt"], c) for c in pull["comments"]["nodes"]]
    times = [
        at
        for at, note in notes
        if at
        and (note["author"] or {}).get("login", "").lower() != login.lower()
        and note["authorAssociation"] in _STAFF
    ]
    if pull["mergedAt"]:
        times.append(pull["mergedAt"])
    return min(times, default=None)


def _stage(pulls: list[dict[str, Any]], login: str) -> str:
    merged = [p for p in pulls if p["mergedAt"]]
    if len(merged) >= 3 or any(p["additions"] + p["deletions"] >= 100 for p in merged):
        return "substantial"
    if merged:
        return "merged"
    if any(_answered(p, login) for p in pulls):
        return "answered"
    return "opened" if pulls else "not started"


def _own_pulls(trackr: Trackr, login: str, since: str) -> list[dict[str, Any]]:
    pulls: list[dict[str, Any]] = []
    cursor = None
    while True:
        asked = {"q": f"is:pr is:public author:{login} created:>={since}", "cursor": cursor}
        page = trackr.client.graphql(_QUERY, asked, max_age=600).json()["data"]["search"]
        pulls += [p for p in page["nodes"] if p]
        if not page["pageInfo"]["hasNextPage"]:
            return pulls
        cursor = page["pageInfo"]["endCursor"]


def _unanswered(
    trackr: Trackr, pulls: list[dict[str, Any]], login: str
) -> list[tuple[dict[str, Any], float]]:
    """Open pull requests that no maintainer has reacted to, with the days they have waited."""
    now = parse_utc(trackr.now)
    return [
        (p, (now - parse_utc(p["createdAt"])).total_seconds() / 86400)
        for p in pulls
        if p["state"] == "OPEN" and not p["isDraft"] and not _answered(p, login)
    ]


def _login(name: str) -> str:
    if not _LOGIN.fullmatch(name):
        raise TrackrError(
            "Set `github` in your profile to your account name. It is only used for this search."
        )
    return name


def longest_waits(trackr: Trackr, login: str, *, days: int = 90) -> dict[str, float]:
    """For each repository, the longest time one of your open pull requests has waited for a first answer."""
    since = (parse_utc(trackr.now) - timedelta(days=days)).date().isoformat()
    waits: dict[str, float] = {}
    for pull, waited in _unanswered(trackr, _own_pulls(trackr, _login(login), since), login):
        name = pull["repository"]["nameWithOwner"].lower()
        waits[name] = max(waited, waits.get(name, 0.0))
    return waits


def portfolio(trackr: Trackr, *, profile: str | None = None, days: int = 365) -> dict[str, Any]:
    """Pull requests of the account in your profile, per repository, with progress and what waits too long."""
    login = _login(profile_of(trackr, profile).github)
    trackr.need_token("Reading your pull requests")
    since = (parse_utc(trackr.now) - timedelta(days=days)).date().isoformat()
    pulls = _own_pulls(trackr, login, since)
    with closing(notes_of(trackr)) as notes:
        targets, hours = {t.repo.lower(): t for t in notes.targets() if t.repo}, notes.hours()
    names = {key: t.repo for key, t in targets.items()}
    names |= {p["repository"]["nameWithOwner"].lower(): p["repository"]["nameWithOwner"] for p in pulls}
    rows = []
    for key, name in names.items():
        own = [p for p in pulls if p["repository"]["nameWithOwner"].lower() == key]
        target = targets[key].name if key in targets else None
        logged = round(hours.get(target, 0), 1) if target else None
        rows.append({**_row(trackr, name, own, login), "target": target, "hours_logged": logged})
    rows.sort(key=lambda r: (r["target"] is None, -STAGES.index(r["stage"]), -r["merged"], r["repository"]))
    return {"since": since, "repositories": rows, "merged_total": sum(r["merged"] for r in rows)}


def _row(trackr: Trackr, repo: str, pulls: list[dict[str, Any]], login: str) -> dict[str, Any]:
    health = trackr.view.select("health", repo_subject(repositories.present_name(trackr, repo)))
    usual = health[-1].value["median_days_to_answer"] if health else None
    waiting = [
        {"number": p["number"], "title": p["title"], "url": p["url"], "days": round(days, 1),
         "longer_than_usual": usual is not None and days > usual}
        for p, days in _unanswered(trackr, pulls, login)
    ]  # fmt: skip
    stage = _stage(pulls, login)
    server = elsewhere(repo)
    return {
        "repository": repo,
        "stage": NOT_READ if server else stage,
        "opened": len(pulls),
        "merged": sum(bool(p["mergedAt"]) for p in pulls),
        "closed_unmerged": sum(p["state"] == "CLOSED" for p in pulls),
        "waiting": waiting,
        "usual_days_to_answer": usual,
        "links": [p["url"] for p in pulls if p["mergedAt"]][:10],
        "next": f"Look at {server[0]} yourself. Only GitHub pull requests are read."
        if server
        else NEXT_STEP[stage],
    }
