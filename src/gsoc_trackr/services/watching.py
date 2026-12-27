"""Watch organisations, repositories, issues, pages and dates. Alerts are written to a local file only."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from contextlib import closing
from typing import Any

from gsoc_trackr.net import FetchError
from gsoc_trackr.repo.github import TooManyPullsError
from gsoc_trackr.repo.passages import passages_of
from gsoc_trackr.repo.policy import NOT_JUDGED, QUOTED_ONLY
from gsoc_trackr.services import repositories
from gsoc_trackr.services.context import Trackr, TrackrError, notes_of
from gsoc_trackr.services.organisations import NEXT_YEAR, find, forecast_run
from gsoc_trackr.services.planning import announced
from gsoc_trackr.sources.announcement import collect_announcement
from gsoc_trackr.sources.programme import milestones
from gsoc_trackr.strategy.notes import Notes, Watch
from gsoc_trackr.timeutil import parse_utc

KINDS = ("org", "repo", "issues", "page", "dates")
CHANCE_STEP = 0.10
MIN_SCORE = 3.0
Alert = tuple[str, list[int]]


def watch(
    trackr: Trackr,
    kind: str = "",
    subject: str = "",
    *,
    interests: str = "",
    min_score: float = MIN_SCORE,
    remove: bool = False,
) -> dict[str, Any]:
    """Add, remove or list what is watched."""
    if kind and kind not in KINDS:
        raise TrackrError(f"Watch one of {', '.join(KINDS)}.")
    if kind == "dates":
        subject = "programme"
    if kind and not subject:
        raise TrackrError(f"Say which {kind} to watch.")
    if kind == "org":
        subject = find(trackr, subject).id
    with closing(notes_of(trackr)) as notes:
        if kind and remove:
            if not notes.unwatch(kind, subject):
                raise TrackrError(f"{subject} was not watched.")
        elif kind:
            options = {"interests": interests, "min_score": min_score} if kind == "issues" else {}
            notes.watch(kind, subject, options, trackr.now)
        return {"watching": [{"kind": w.kind, "subject": w.subject, **w.options} for w in notes.watches()]}


def _org(trackr: Trackr, w: Watch) -> tuple[Any, list[Alert]]:
    org = f"org:{w.subject}"
    run = forecast_run(trackr)
    state = {"chance": run["chances"][org][0], "announced": announced(trackr, org)}
    if w.state is None:
        return state, []
    if state["announced"] != w.state["announced"]:
        return state, [
            ("is on the published list" if state["announced"] else "is NOT on the published list", [])
        ]
    before, now = w.state["chance"], state["chance"]
    if abs(now - before) < CHANCE_STEP:
        # Keep the old value, so that several small steps add up to an alert.
        return {**state, "chance": before}, []
    return state, [(f"chance of taking part moved from {before:.0%} to {now:.0%}", [run["evidence"]])]


def _repo(trackr: Trackr, w: Watch) -> tuple[Any, list[Alert]]:
    health = repositories.health(trackr, w.subject)
    rules = repositories.policy(trackr, w.subject, refresh=True)
    stances = {t: v["stance"] for t, v in rules["topics"].items()}
    # One alert per change, not one per day while the change lasts.
    old = (w.state or {}).get("changes", [])
    current = [c["what"] for c in health["changes"]]
    alerts: list[Alert] = [
        (
            f"{c['what']} since {c['since']}: {c['seen']} seen, {c['expected']} expected",
            health["evidence"][:1],
        )
        for c in health["changes"]
        if c["what"] not in old
    ]
    if w.state is None and not health["changes_checked"]:
        alerts.append((f"changes are not watched here. {health['note']}", []))
    for topic, stance in stances.items():
        before = (w.state or {}).get("policy", {}).get(topic, stance)
        if topic in QUOTED_ONLY and before != "not stated":
            before = NOT_JUDGED  # earlier versions stored a label
        if before != stance:
            quotes = rules["topics"][topic]["quotes"][:1]
            said = f': "{quotes[0]["quote"]}"' if quotes else ""
            subject = topic.replace("_", " ")
            text = f"rule on {subject} changed from {before} to {stance}{said}"
            if topic in QUOTED_ONLY:
                text = f"now {'says something' if quotes else 'says nothing'} about {subject}{said}"
            alerts.append((text, [q["evidence"] for q in quotes]))
    return {"policy": stances, "changes": current}, alerts


def _issues(trackr: Trackr, w: Watch) -> tuple[Any, list[Alert]]:
    interests, lowest = w.options.get("interests", ""), w.options.get("min_score", MIN_SCORE)
    found = repositories.opportunities(trackr, w.subject, interests=interests, limit=50)
    good = [i for i in found["issues"] if i["score"] >= lowest and i["availability"] == "free"]
    known = set(w.state or ())
    alerts: list[Alert] = [
        (f"free issue #{i['number']}: {i['title']} {i['url']}", [i["evidence"]])
        for i in good
        if w.state is not None and i["number"] not in known
    ]
    return sorted(known | {i["number"] for i in good}), alerts


def _page(trackr: Trackr, w: Watch) -> tuple[Any, list[Alert]]:
    reply = trackr.client.get(w.subject, max_age=600)
    passages = passages_of(reply.text, reply.headers.get("content-type", ""), w.subject)
    marks = {hashlib.sha256(p.text.encode()).hexdigest()[:16]: p.text for p in passages if not p.hidden}
    if w.state is None:
        return sorted(marks), []
    added = [text for mark, text in marks.items() if mark not in w.state]
    gone = len(set(w.state) - marks.keys())
    if not added and not gone:
        return sorted(marks), []
    shown = "; ".join(t[:120] for t in added[:3])
    return sorted(marks), [(f"page changed: {len(added)} new passages, {gone} gone. {shown}".strip(), [])]


def _dates(trackr: Trackr, w: Watch) -> tuple[Any, list[Alert]]:
    now = parse_utc(trackr.now)
    alerts: list[Alert] = []
    for m in milestones(trackr.view, NEXT_YEAR):
        days = (parse_utc(m["at"]) - now).total_seconds() / 86400
        limit = next((n for n in (3, 14) if 0 <= days <= n), None)
        if limit:
            alerts.append((f"{m['label']} on {m['at'][:10]}, less than {limit} days away", [m["evidence"]]))
    return None, alerts


_CHECKS: dict[str, Callable[[Trackr, Watch], tuple[Any, list[Alert]]]] = {
    "org": _org,
    "repo": _repo,
    "issues": _issues,
    "page": _page,
    "dates": _dates,
}


def check(trackr: Trackr) -> dict[str, Any]:
    """Look at everything that is watched and write down what is new. Run it as often as you like."""
    problems: list[str] = []
    with closing(notes_of(trackr)) as notes:
        rows = notes.watches()
        if not rows:
            raise TrackrError("Nothing is watched yet. Try `gsoc-trackr watch dates`.")
        if any(w.kind == "org" for w in rows):
            try:
                collect_announcement(trackr.client, trackr.store, NEXT_YEAR)
            except (FetchError, ValueError) as error:
                problems.append(f"published list: {error}")
        new = sum(_run(trackr, notes, w, problems) for w in rows)
        return {"checked": len(rows), "new_alerts": new, "alerts": notes.alerts(), "problems": problems}


def _run(trackr: Trackr, notes: Notes, w: Watch, problems: list[str]) -> int:
    try:
        state, alerts = _CHECKS[w.kind](trackr, w)
    except (FetchError, TrackrError, TooManyPullsError, ValueError) as error:
        problems.append(f"{w.kind} {w.subject}: {error}")
        return 0
    new = sum(notes.alert(trackr.now, w.kind, w.subject, text, ids) for text, ids in alerts)
    if state is not None:
        notes.remember(w, state)
    return new


def alerts(trackr: Trackr, *, every: bool = False, done: bool = False) -> dict[str, Any]:
    """Alerts on file, unread ones by default. ``done`` marks them as read."""
    with closing(notes_of(trackr)) as notes:
        rows = notes.alerts(unseen_only=not every)
        if done:
            notes.mark_seen()
        return {"alerts": rows}
