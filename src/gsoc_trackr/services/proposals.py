"""Questions, facts and checks for a proposal that the contributor writes."""

from __future__ import annotations

import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from gsoc_trackr.net import FetchError
from gsoc_trackr.repo.policy import settle
from gsoc_trackr.repo.policy_sources import load_policy
from gsoc_trackr.services.belonging import application_pages
from gsoc_trackr.services.context import Trackr, TrackrError
from gsoc_trackr.services.organisations import NEXT_YEAR, OrgCard, cards_of, find
from gsoc_trackr.services.repositories import policy, programme_rules
from gsoc_trackr.sources.programme import HOURS, milestones, proposal_limit
from gsoc_trackr.strategy import workload
from gsoc_trackr.strategy.proposal import Facts, outline, review, upcoming

_ISSUE = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/(?:issues|pull)/(\d+)")
_ACRONYM = re.compile(r"\b[A-Z][A-Za-z0-9+]*[A-Z0-9][A-Za-z0-9+]*\b")
MAX_BYTES = 400_000
MAX_LINKS = 15


def _rules(trackr: Trackr, repo: str | None) -> tuple[str | None, str | None, bool]:
    """The organisation's stance on AI-written proposals, its words, and whether it wants disclosure."""
    rows = load_policy(trackr.view, repo) if repo else []
    labels = settle(rows)
    disclosure, stance = labels["disclosure"] == "required", labels["proposal"]
    if stance not in ("banned", "restricted"):
        return None, None, disclosure
    proposal_rows = [r for r in rows if r["topic"] == "proposal"]
    exact = next((r["quote"] for r in proposal_rows if r["stance"] == stance), None)
    if exact is not None:
        return stance, exact, disclosure
    supporting = [r["quote"] for r in proposal_rows if r["stance"] in ("banned", "restricted", "allowed")]
    quote = " / ".join(dict.fromkeys(supporting[:2])) if supporting else (proposal_rows[0]["quote"] if proposal_rows else None)
    return stance, quote, disclosure


def _read_rules(trackr: Trackr, repo: str, card: OrgCard | None) -> None:
    """Bring the stored rules up to date. Without a connection those read earlier have to do."""
    try:
        policy(trackr, repo, card=card)
    except FetchError as error:
        if error.status == 404 or not load_policy(trackr.view, repo):
            raise


def _closed(trackr: Trackr, text: str) -> tuple[dict[str, str], list[str]]:
    """Issue links that are no longer open, and links that could not be checked."""
    closed: dict[str, str] = {}
    unknown = []
    links = {m[0]: m.groups() for m in _ISSUE.finditer(text)}
    for link, (owner, name, number) in list(links.items())[:MAX_LINKS]:
        try:
            address = f"https://api.github.com/repos/{owner}/{name}/issues/{number}"
            data = trackr.client.get(address, max_age=3600).json()
        except FetchError as error:
            if error.status in (404, 410):
                closed[link] = "this link does not exist"
            else:
                unknown.append(link)
            continue
        if "pull_request" in data:
            continue
        if data["state"] == "closed":
            closed[link] = f"this issue was closed on {data['closed_at'][:10]}"
        elif data.get("assignees"):
            closed[link] = "this issue is assigned to somebody"
    return closed, [*unknown, *list(links)[MAX_LINKS:]]


def _names_of(card: OrgCard) -> tuple[str, ...]:
    """People write "LLVM" for "LLVM Compiler Infrastructure"."""
    return tuple(dict.fromkeys([*card.names, *(w for n in card.names for w in _ACRONYM.findall(n))]))


def _other_names(trackr: Trackr, card: OrgCard) -> tuple[str, ...]:
    """Names of other organisations that nobody could mean as an ordinary word."""
    own = " ".join(card.names).lower()
    names = (c.name for c in cards_of(trackr).values() if c.id != card.id)
    return tuple(n for n in names if n.lower() not in own and (" " in n or any(x.isupper() for x in n[1:])))


def _read_draft(draft: str) -> str:
    path = Path(draft)
    if not path.is_file():
        raise TrackrError(f"There is no file {draft}.")
    if path.stat().st_size > MAX_BYTES:
        raise TrackrError("The draft is too large. Save it as plain text or Markdown.")
    return path.read_text(encoding="utf-8", errors="replace")


def proposal(
    trackr: Trackr, name: str | None = None, *, draft: str | None = None, repo: str | None = None
) -> dict[str, Any]:
    """Without a draft: questions to answer, dates and rules. With one: what must change. Never writes prose."""
    card = find(trackr, name) if name else None
    dates = milestones(trackr.view, NEXT_YEAR)
    windows = workload.windows(dates)
    if not windows:
        raise TrackrError("The official dates have not been read yet. Run `gsoc-trackr update`.")
    if repo:
        _read_rules(trackr, repo, card)
    stance, quote, disclosure = _rules(trackr, repo)
    result: dict[str, Any] = {
        "organisation": card.name if card else None,
        "dates": upcoming(dates, trackr.now),
        "google_rules": [r for r in programme_rules(trackr) if r["topic"] == "proposal"],
        "proposal_rule": proposal_limit(trackr.view),
        "organisation_rule": {"stance": stance, "quote": quote} if stance else None,
        "rules_read_for": repo,
        "ideas_url": card.ideas_url if card else None,
        "own_pages": application_pages(trackr, card) if card else [],
        "note": "Trackr does not write proposal text. Google tells contributors to write it themselves.",
    }
    if draft is None:
        return {**result, "questions": outline()}
    text = _read_draft(draft)
    closed, unknown = _closed(trackr, text)
    facts = Facts(
        year=NEXT_YEAR,
        work_start=next(iter(windows.values())).start,
        ends={s: (w.standard_end, w.last_end) for s, w in windows.items()},
        hours=HOURS,
        names=_names_of(card) if card else (),
        other_names=_other_names(trackr, card) if card else (),
        closed_links=closed,
        ai_proposal=stance,
        ai_quote=quote,
        disclosure=disclosure,
    )
    problems = review(text, facts)
    used = ("proposal_deadline", "project_work_start", "final_submission_deadline", "project_completion")
    return {
        **result,
        "problems": [asdict(p) for p in problems],
        "must_fix": sum(p.severity == "must fix" for p in problems),
        "links_not_checked": unknown,
        "evidence": [m["evidence"] for m in dates if m["name"] in used],
    }
