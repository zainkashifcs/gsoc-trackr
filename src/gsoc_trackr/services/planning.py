"""Targets, time, switching advice, project size and pathways for one contributor."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from contextlib import closing
from dataclasses import asdict
from datetime import date
from typing import Any

from gsoc_trackr.repo.contact import when_to_write
from gsoc_trackr.repo.names import elsewhere, repo_subject, split_name
from gsoc_trackr.repo.policy import settle
from gsoc_trackr.repo.policy_sources import load_policy
from gsoc_trackr.services import engineering, repositories
from gsoc_trackr.services.belonging import application_pages
from gsoc_trackr.services.context import Trackr, TrackrError, notes_of
from gsoc_trackr.services.matching import profile_of, ranked
from gsoc_trackr.services.organisations import NEXT_YEAR, OrgCard, archive_page, find
from gsoc_trackr.services.portfolio import longest_waits
from gsoc_trackr.sources.programme import (
    contact_first,
    milestones,
    near_countries,
    proposal_limit,
    stipend_for,
)
from gsoc_trackr.strategy import workload
from gsoc_trackr.strategy.allocation import (
    ASSUMPTIONS,
    PROPOSAL_LIMIT,
    Target,
    allocate,
    stable_share,
    under_each_assumption,
)
from gsoc_trackr.strategy.notes import ChosenTarget, Notes
from gsoc_trackr.strategy.pathway import SHARES, pathway
from gsoc_trackr.strategy.profile import TEMPLATE, Profile
from gsoc_trackr.strategy.switching import advise
from gsoc_trackr.text import clip
from gsoc_trackr.timeutil import parse_utc


def create_profile(trackr: Trackr) -> dict[str, Any]:
    """Write a profile to fill in, or show the one that is there. Never overwrites."""
    path = trackr.home / "profile.toml"
    if not path.exists():
        trackr.home.mkdir(parents=True, exist_ok=True)
        path.write_text(TEMPLATE, encoding="utf-8")
        return {"file": str(path), "created": True, "next": "Fill it in, then run `gsoc-trackr match`."}
    who = profile_of(trackr)
    return {
        "file": str(path),
        "created": False,
        **{k: v for k, v in _plain(who).items() if v not in ("", {}, None)},
    }


def _plain(profile: Profile) -> dict[str, Any]:
    return {f: getattr(profile, f) for f in Profile.__dataclass_fields__}


def day_of(trackr: Trackr, name: str, year: int = NEXT_YEAR) -> date | None:
    rows = [m for m in milestones(trackr.view, year) if m["name"] == name]
    return date.fromisoformat(rows[0]["at"][:10]) if rows else None


def _need_day(trackr: Trackr, name: str) -> date:
    found = day_of(trackr, name)
    if found is None:
        raise TrackrError("The official dates have not been read yet. Run `gsoc-trackr update`.")
    return found


def announced(trackr: Trackr, org: str) -> bool | None:
    """Whether the organisation is on this year's published list, or None before it is published."""
    rows = trackr.view.select("announced", f"programme:gsoc:{NEXT_YEAR}")
    return None if not rows else org in rows[-1].value["organisations"]


def _known_now(
    trackr: Trackr, target: ChosenTarget, scores: dict[str, Any], profile: Profile
) -> dict[str, Any]:
    card = find(trackr, target.name)
    org = f"org:{card.id}"
    m = scores.get(org)
    known: dict[str, Any] = {
        "announced": announced(trackr, org),
        "chance": m.chance if m else None,
        "score": round(m.score, 4) if m else None,
        "fit": round(m.fit, 4) if m else None,
        "evidence": [],
    }
    if target.repo:
        subject = repo_subject(target.repo)
        rules = load_policy(trackr.view, target.repo)
        label = settle(rules)["code"]
        if label != "not stated":
            behind = [r for r in rules if r["topic"] in ("code", "disclosure")]
            first = next((r for r in behind if r["stance"] == label), behind[0])
            known |= {"ai_code": label, "evidence": [first["evidence"]]}
        facts = trackr.view.select("repository", subject)
        if facts:
            known["archived"] = facts[-1].value["archived"]
        health = trackr.view.select("health", repo_subject(repositories.present_name(trackr, target.repo)))
        if health:
            known |= {"health": health[-1].value, "evidence": [*known["evidence"], health[-1].id]}
    return known


def target(
    trackr: Trackr,
    name: str = "",
    *,
    repo: str | None = None,
    preference: float = 1.0,
    remove: bool = False,
    profile: str | None = None,
) -> dict[str, Any]:
    """Add, change, remove or list the organisations you are working towards."""
    with closing(notes_of(trackr)) as notes:
        if name:
            card = find(trackr, name)
            if remove:
                if not notes.drop(card.id):
                    raise TrackrError(f"{card.name} is not one of your targets.")
            else:
                if repo and not elsewhere(repo):
                    split_name(repo)
                scores = {m.org: m for m in ranked(trackr, profile_of(trackr, profile))[0]}
                chosen = ChosenTarget(card.id, repo, preference, trackr.now, {})
                known = _known_now(trackr, chosen, scores, profile_of(trackr, profile))
                notes.choose(ChosenTarget(card.id, repo, preference, trackr.now, known))
        return {
            "targets": [
                {"id": t.name, "repository": t.repo, "preference": t.preference, "since": t.since[:10]}
                for t in notes.targets()
            ]
        }


def _targets(trackr: Trackr, notes: Notes) -> list[ChosenTarget]:
    rows = notes.targets()
    if not rows:
        raise TrackrError("No targets yet. Add one with `gsoc-trackr target NAME --repo owner/name`.")
    return rows


def plan(trackr: Trackr, *, profile: str | None = None, hours: float | None = None) -> dict[str, Any]:
    """Split the hours left before the proposal deadline over your targets."""
    who = profile_of(trackr, profile)
    today = parse_utc(trackr.now).date()
    deadline, known_on = _need_day(trackr, "proposal_deadline"), _need_day(trackr, "org_announce_public")
    left = max((deadline - today).days, 0) / 7 * who.hours_per_week_now if hours is None else hours
    with closing(notes_of(trackr)) as notes:
        rows, spent = _targets(trackr, notes), notes.hours()
    scores = {m.org: m for m in ranked(trackr, who)[0]}
    targets, facts = [], {}
    for row in rows:
        now = _known_now(trackr, row, scores, who)
        chance = {True: 1.0, False: 0.0, None: now["chance"] or 0.0}[now["announced"]]
        crowd = None
        if row.repo and (health := now.get("health")) and (m := health["answered_within_7_days"]):
            # Without a count of people, slow answers stand in for crowding.
            crowd = 8 * (1 - m["estimate"])
        targets.append(Target(row.name, chance, now["fit"] or 0.0, row.preference, crowd))
        facts[row.name] = now
    rule = proposal_limit(trackr.view)
    limit = rule["count"] if rule else PROPOSAL_LIMIT
    plans = under_each_assumption(targets, left, proposals=limit)
    main = plans["standard"]
    rows_out = []
    for name, own in main.hours:
        low, high = stable_share(plans, name)
        chance = next(t.chance for t in targets if t.name == name)
        rows_out.append({"id": name, "hours": own, "share": round(own / (sum(h for _, h in main.hours) or 1), 2),
                         "share_low": round(low, 2), "share_high": round(high, 2), "chance": round(chance, 3),
                         "already_spent": round(spent.get(name, 0), 1)})  # fmt: skip
    without = {}
    if today < known_on:
        for t in targets:
            others = [
                x if x.name != t.name else Target(x.name, 0.0, x.fit, x.preference, x.crowding)
                for x in targets
            ]
            if t.chance > 0 and len(targets) > 1:
                without[t.name] = [[n, h] for n, h in allocate(others, left, proposals=limit).hours if h]
    return {
        "hours_left": round(left),
        "deadline": deadline.isoformat(),
        "organisations_known_on": known_on.isoformat(),
        "proposal_limit": limit,
        "proposal_rule": rule,
        "evidence": [rule["evidence"]] if rule else [],
        "targets": rows_out,
        "if_not_accepted": without,
        "assumption": {n: [c.top, c.hours] for n, c in ASSUMPTIONS.items()},
        "note": "The chance of taking part is a backtested forecast. How hours turn into an accepted proposal is an"
        " assumption, because only totals are published and no rejected proposals. The share range shows how much the answer moves"
        " when that assumption changes. Use the order, not the exact hours.",
    }


def advice(trackr: Trackr, *, profile: str | None = None) -> dict[str, Any]:
    """Keep, hedge or switch, for each target, from what has changed since you chose it."""
    who = profile_of(trackr, profile)
    with closing(notes_of(trackr)) as notes:
        rows = _targets(trackr, notes)
    scores = {m.org: m for m in ranked(trackr, who)[0]}
    known = {r.name: _known_now(trackr, r, scores, who) for r in rows}
    waits = longest_waits(trackr, who.github) if who.github and trackr.has_token else {}
    results = []
    for row in rows:
        now = known[row.name]
        if row.repo and (trackr.has_token or elsewhere(row.repo)):
            measured = repositories.health(trackr, row.repo)
            now = {**now, "changes": measured["changes"], "evidence": measured["evidence"][:1]}
            now |= {
                "waiting_days": waits.get(row.repo.lower()),
                "usual_days": measured["newcomers"]["median_days_to_answer"],
            }
        others = [(r.name, known[r.name]["score"] or 0.0) for r in rows if r.name != row.name]
        made = advise(row.name, row.known_then, now, uses_ai=who.uses_ai, others=others)
        results.append(
            {
                "id": row.name,
                "repository": row.repo,
                "advice": made.level,
                "reasons": [
                    {"level": r.level, "text": r.text, "evidence": list(r.evidence)} for r in made.reasons
                ],
                "since": row.since[:10],
            }
        )
    order = {"switch": 0, "hedge": 1, "keep": 2}
    return {
        "targets": sorted(results, key=lambda r: (order[r["advice"]], r["id"])),
        "measured_now": trackr.has_token,
    }


def log_hours(trackr: Trackr, name: str, hours: float, *, note: str | None = None) -> dict[str, Any]:
    """Record hours you spent on a target."""
    if not 0 < hours <= 100:
        raise TrackrError("Hours must be more than 0 and at most 100.")
    card = find(trackr, name)
    with closing(notes_of(trackr)) as notes:
        notes.log(trackr.now, card.id, hours, note)
        return {"id": card.id, "total_hours": round(notes.hours()[card.id], 1)}


def size(
    trackr: Trackr, *, country: str | None = None, hours: float | None = None, profile: str | None = None
) -> dict[str, Any]:
    """Stipend and weekly load for each project size, and which ones you can finish."""
    who = profile_of(trackr, profile) if profile or country is None or hours is None else Profile()
    land = country or who.country
    row = stipend_for(trackr.view, land)
    if row is None:
        close = near_countries(trackr.view, land)
        raise TrackrError(
            f"The official stipend table has no row for {land!r}."
            + (f" Close: {', '.join(close)}." if close else " Give a country with `--country`.")
        )
    dates = workload.windows(milestones(trackr.view, NEXT_YEAR))
    if not dates:
        raise TrackrError("The official dates have not been read yet. Run `gsoc-trackr update`.")
    per_week = who.hours_per_week_summer if hours is None else hours
    start = date.fromisoformat(who.from_date) if who.from_date else None
    options = workload.options(row, dates, hours_per_week=per_week, available_from=start)
    chosen = workload.best(options, who.project_size)
    return {
        "country": row["country"],
        "stipend_year": row["year"],
        "hours_per_week": per_week,
        "options": [asdict(o) for o in options],
        "suggested": chosen.size if chosen else None,
        "evidence": [row["evidence"]],
        "source": trackr.store.source(trackr.store.evidence(row["evidence"]).source_id).url,
        "note": "One spare week is counted. An extension needs the mentor's agreement.",
    }


def _first_and_later(
    trackr: Trackr, repo: str, interests: str, first: int = 3
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Clear and small issues to begin with, and the ones with the most engineering in them for later."""

    def free(experience: str | None) -> list[dict[str, Any]]:
        return repositories.opportunities(
            trackr, repo, interests=interests, experience=experience, limit=40
        )["issues"]  # fmt: skip

    clear = free("beginner")
    begin = ([i for i in clear if i["kind"] == "beginner"] or clear)[:first]
    chosen = {i["number"] for i in begin}
    return begin, [i for i in free(None) if i["kind"] == "engineering" and i["number"] not in chosen]


def _limits(topics: Mapping[str, Any], names: Iterable[str]) -> list[str]:
    """The project's limits on AI for these topics, in its own words."""
    said = []
    for name in names:
        found = topics.get(name) or {"stance": None}
        if found["stance"] in ("banned", "restricted", "required"):
            quote = next((q for q in found["quotes"] if q["stance"] == found["stance"]), found["quotes"][0])
            topic = name.replace("_", " ")
            said.append(f'Rule, {topic}: {found["stance"]}: "{clip(quote["quote"], 400)}" {quote["url"]}')
    return said


def _before_contact(trackr: Trackr, topics: Mapping[str, Any], archive: str | None) -> list[str]:
    """When the project may be written to, what it asks for first, and Google's rule on talking before code."""
    steps = []
    early = topics.get("early_contact") or {"quotes": []}
    said = {name: (topics.get(name) or {"quotes": []})["quotes"] for name in ("early_contact", "entry_task")}
    for q in [q for q in said["early_contact"] if q.get("window")][:1]:
        if early.get("experimental"):
            steps.append(f'Read the contact rule before writing to mentors: "{clip(q["quote"], 400)}" {q["url"]}')
        else:
            steps.append(f'{when_to_write(q["window"])}. It says: "{clip(q["quote"], 400)}" {q["url"]}')
    for q in said["entry_task"][:2]:
        steps.append(f'It may ask for something first, so read this: "{clip(q["quote"], 400)}" {q["url"]}')
    if google := contact_first(trackr.view):
        where = f" The organisation's channels are listed on {archive}" if archive else ""
        steps.append(
            f"Talk to the project before your first pull request, unless its own guide says otherwise. Google:"
            f' "{google["quote"]}" {google["url"]}{where}'
        )
    return steps


def _templates(trackr: Trackr, card: OrgCard | None) -> list[str]:
    """The organisation's own form for proposals. Google tells applicants to follow it."""
    return (
        [f"Use the organisation's own page: {p['title']} {p['url']}" for p in application_pages(trackr, card)]
        if card
        else []
    )


def path(trackr: Trackr, repo: str, *, profile: str | None = None) -> dict[str, Any]:
    """Dated stages from setting up to a proposal, for one repository."""
    who = profile_of(trackr, profile)
    today = parse_utc(trackr.now).date()
    structure = engineering.last_reading(trackr, repo)
    health = trackr.view.select("health", repo_subject(repositories.present_name(trackr, repo)))
    issues = trackr.has_token and not elsewhere(repo)
    small, large = _first_and_later(trackr, repo, who.interests) if issues else ([], [])
    found = repositories.policy(trackr, repo)
    rules, behind = found["topics"], found.get("organisation")
    card = find(trackr, behind["id"]) if behind else None
    stages = pathway(
        today=today,
        deadline=_need_day(trackr, "proposal_deadline"),
        proposals_open=day_of(trackr, "contributor_proposals_open"),
        hours_per_week=who.hours_per_week_now,
        known=who.languages,
        structure=structure.value if structure else None,
        first_issues=small,
        real_issues=large,
        days_to_merge=health[-1].value["median_days_to_merge"] if health else None,
        rules={
            "first change": [
                *_before_contact(trackr, rules, archive_page(card) if card else None),
                *_limits(rules, ("code", "newcomer_issues", "pull_request_text", "disclosure")),
            ],
            "proposal": [*_templates(trackr, card), *_limits(rules, ("proposal",))],
        },
    )
    missing = [
        n for n, there in (("structure", structure), ("repo", health), ("issues", issues)) if not there
    ]
    return {
        "repository": repo,
        "stages": [{**asdict(s), "start": s.start.isoformat(), "end": s.end.isoformat()} for s in stages],
        "shares": SHARES,
        "not_read_yet": missing,
        "evidence": [r.id for r in (structure, *health[-1:]) if r],
    }
