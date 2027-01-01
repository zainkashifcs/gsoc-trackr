"""Match a contributor to organisations, and build one evidence-backed recommendation."""

from __future__ import annotations

import json
import math
import re
import sqlite3
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing, suppress
from dataclasses import fields, replace
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urldefrag, urlsplit

from gsoc_trackr.forecast.history import read_history
from gsoc_trackr.forecast.record import alike
from gsoc_trackr.net import FetchError
from gsoc_trackr.net.cache import CachedResponse, ResponseCache
from gsoc_trackr.net.client import OutOfTimeError, Response
from gsoc_trackr.net.together import as_they_finish, side_by_side
from gsoc_trackr.repo.facts import repo_in_link
from gsoc_trackr.repo.github import PAGE_SIZE, TooManyPullsError
from gsoc_trackr.repo.gitlab import facts_of
from gsoc_trackr.repo.issues import Issue, availability, last_comment, load_issues
from gsoc_trackr.repo.links import advice_links, place_of, policy_links
from gsoc_trackr.repo.names import is_paperwork, repo_subject
from gsoc_trackr.repo.opportunities import classify, complete_thread, issue_report
from gsoc_trackr.repo.pages import is_listing, source_address
from gsoc_trackr.repo.passages import passages_of
from gsoc_trackr.repo.policy import TOPICS as POLICY_TOPICS
from gsoc_trackr.repo.policy import is_agent_trap, read_policy, settle
from gsoc_trackr.repo.policy_sources import _for_current_year, _programme_year, load_policy
from gsoc_trackr.repo.thread import opportunity_kind
from gsoc_trackr.services import repositories
from gsoc_trackr.services.choosing import Elsewhere, on_a_gitlab, repositories_for, title_uses
from gsoc_trackr.services.coming import AGAINST, coming
from gsoc_trackr.services.context import Trackr, TrackrError
from gsoc_trackr.services.organisations import (
    NEXT_YEAR,
    OrgCard,
    archive_page,
    basis_of,
    cards_of,
    ensure_archive,
    forecast_run,
    trial_of,
)
from gsoc_trackr.services.subprojects import PREDICATE, linked_repositories, past_projects
from gsoc_trackr.sources.calendar import LAST_ARCHIVED_YEAR
from gsoc_trackr.sources.programme import contact_first, proposal_limit
from gsoc_trackr.store.asof import VISIBLE_SQL
from gsoc_trackr.store.database import canonical_json, sha256_hex
from gsoc_trackr.strategy.choosing import Choice, Option, choose
from gsoc_trackr.strategy.matching import (
    RECENT_YEARS,
    Candidate,
    Match,
    PastProject,
    explain_match,
    match,
    weighted_mean,
    what_if,
)
from gsoc_trackr.strategy.profile import (
    Profile,
    language_names,
    languages_of,
    load_profile,
    profile_from_inline,
)
from gsoc_trackr.text import words

LOWEST_CHANCE = 0.2
# Half a year in nearly every repository, and under a minute in the busiest.
LOOK_THROUGH = 2500
# Many agents stop a command after two minutes.
SECONDS = 100
FAST_SECONDS = 12.0
CHANCE_NOTE = (
    "Chances are about the organisation taking part, not about your application, and past project counts are"
    " not allocated seats. Of 15,245 applicants in 2026, 1,141 were accepted (https://opensource.googleblog.com/"
    "2026/04/the-journey-begins-meet-the-2026-gsoc-contributors.html). Nothing published says how your own chance differs."
)
# A few first pull requests say little, so ten more with an average result are added in thought. The averages are
# those of the 26 repositories with at least ten that were measured while Trackr was built, in December 2026.
IMAGINED = 10
AVERAGE = {"newcomers": 0.38, "review": 0.59}
FEW = 5
_FAILURES = (FetchError, OutOfTimeError, TooManyPullsError, TrackrError, ValueError)
_RAW_POLICY_PATHS = (
    "AI_POLICY.md",
    "AI.md",
    "AI-GUIDELINES.md",
    "CONTRIBUTING.md",
    ".github/CONTRIBUTING.md",
    ".github/AI_POLICY.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
)
_ORG_DOT_GITHUB_PATHS = ("AI_POLICY.md", "CONTRIBUTING.md")
_PR_TITLE_REF = re.compile(r"(?<![\w/-])#(\d+)\b")
_GSOC_URL = re.compile(r"gsoc|summer[-_ ]?of[-_ ]?code|ideas", re.I)
_FENCED_CODE = re.compile(r"```.*?```|~~~.*?~~~", re.S)
_HTML_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.S)


def profile_of(
    trackr: Trackr,
    given: str | None = None,
    *,
    interests: str | None = None,
    languages: str | None = None,
    experience: str | None = None,
    hours: float | None = None,
    hours_now: float | None = None,
    size: str | None = None,
    country: str | None = None,
    uses_ai: str | None = None,
    required_languages: str | tuple[str, ...] | None = None,
    exclude_languages: str | tuple[str, ...] | None = None,
    exclude_orgs: str | tuple[str, ...] | None = None,
    domains: str | tuple[str, ...] | None = None,
    os_name: str | None = None,
    hardware: str | None = None,
    career_goal: str | None = None,
    difficulty: str | None = None,
) -> Profile:
    inline = (
        interests, languages, experience, hours, hours_now, size, country, uses_ai,
        required_languages, exclude_languages, exclude_orgs, domains, os_name, hardware,
        career_goal, difficulty,
    )
    if any(value is not None for value in inline):
        base = load_profile(given) if given else None
        return profile_from_inline(
            interests=interests,
            languages=languages,
            experience=experience,
            hours=hours,
            hours_now=hours_now,
            size=size,
            country=country,
            uses_ai=uses_ai,
            required_languages=required_languages,
            exclude_languages=exclude_languages,
            exclude_orgs=exclude_orgs,
            domains=domains,
            os_name=os_name,
            hardware=hardware,
            career_goal=career_goal,
            difficulty=difficulty,
            base=base,
        )
    return load_profile(given or trackr.home / "profile.toml")


def _measured(trackr: Trackr, card: OrgCard) -> tuple[float | None, float | None]:
    """Newcomer and review measurements of the organisation's main repository, if somebody took them."""
    known = trackr.view.select(PREDICATE, f"org:{card.id}")
    names = [r["repo"] for r in known[-1].value["repositories"][:3]] if known else []
    for name in names:
        rows = trackr.view.select("health", f"repo:github.com/{name.lower()}")
        if rows:
            parts = _towards_average(rows[-1].value)
            return parts["newcomers"], parts["review"]
    return None, None


def _towards_average(new: Mapping[str, Any]) -> dict[str, float]:
    """How newcomers fare. The fewer of them tried, the closer to the average."""
    tried = new["first_pull_requests"]
    found = {"newcomers": new["merged_within_30_days"], "review": new["answered_within_7_days"]}
    return {
        part: (tried * rate["estimate"] + IMAGINED * AVERAGE[part]) / (tried + IMAGINED)
        if rate
        else AVERAGE[part]
        for part, rate in found.items()
    }


def _against_newcomers(health: Mapping[str, Any]) -> list[str]:
    new, since = health["newcomers"], health["window"][0]
    tried, merged, unknown = (
        new["first_pull_requests"],
        new["merged_within_30_days"],
        new.get("not_checked", 0),
    )
    whose = "the author of one pull request" if unknown == 1 else f"the authors of {unknown} pull requests"
    if not tried and unknown:
        return [
            f"no first pull request was found there since {since}, but {whose} could not be checked,"
            " so it is not known how newcomers fare"
        ]
    if not tried:
        return [
            f"nobody opened a first pull request there since {since}, so it is not known how newcomers fare"
        ]
    if tried < FEW:
        few = "one first pull request" if tried == 1 else f"{tried} first pull requests"
        besides = f", and {whose} could not be checked" if unknown else ""
        return [f"only {few} since {since}{besides}, which says little about how newcomers fare"]
    if merged and merged["estimate"] < 0.25:
        some = f"only {merged['estimate']:.0%}" if merged["estimate"] >= 0.005 else "under 1%"
        share = some if merged["estimate"] else "none"
        return [f"{share} of newcomers' first pull requests were merged in 30 days"]
    return []


def own_words(card: OrgCard) -> str:
    """The name of an organisation and the topics it gives on Google's site."""
    return " ".join([card.name, *card.topic_tags])


def _all_past_projects(trackr: Trackr, *, year_from: int | None = None) -> dict[str, list[PastProject]]:
    """Load all archived projects in one bulk query grouped by organisation subject."""
    by_org: dict[str, list[PastProject]] = {}
    for r in trackr.view.select("project", prefix="org:", year_from=year_from):
        v = r.value
        by_org.setdefault(r.subject, []).append(
            PastProject(
                id=v["id"],
                year=v["year"],
                title=v["title"],
                summary=v["summary"] or "",
                tags=tuple(v["tech_tags"]) + tuple(v["topic_tags"]),
                evidence=r.id,
                code_url=v["code_url"],
            )
        )
    return by_org


def _ranking_inputs(trackr: Trackr, measured: bool) -> tuple[str, str]:
    """Fingerprint the visible immutable rows, including their IDs for evidence links."""
    predicates = ["participated", "project_count", "project", "forecast"]
    if measured:
        predicates.extend((PREDICATE, "health"))
    params = {f"p{i}": p for i, p in enumerate(predicates)} | {"as_of": trackr.now}
    marks = ",".join(f":p{i}" for i in range(len(predicates)))
    signature, observed = trackr.store.connection.execute(
        "SELECT group_concat(e.digest || ':' || e.id), "
        "max(CASE WHEN e.predicate IN ('participated','project_count','project') THEN e.observed_at END)"
        f" FROM evidence e WHERE e.predicate IN ({marks}) AND e.status = 'verified' AND {VISIBLE_SQL}",
        params,
    ).fetchone()
    return sha256_hex(signature or ""), observed


def _restore(body: bytes) -> tuple[list[Match], dict[str, OrgCard], dict]:
    rows, cards, record = json.loads(body)
    results = []
    for row in rows:
        row["shared_languages"] = tuple(row["shared_languages"])
        row["similar"] = tuple(PastProject(**{**p, "tags": tuple(p["tags"])}) for p in row["similar"])
        if "known_languages" in row:
            row["known_languages"] = tuple(row["known_languages"])
        if "preferences" in row:
            row["preferences"] = tuple(row["preferences"])
        results.append(Match(**row))
    for name, card in cards.items():
        for field in ("projects", "keys"):
            card[field] = {int(k): v for k, v in card[field].items()}
        for field, value in card.items():
            if isinstance(value, list):
                card[field] = tuple(value)
        cards[name] = OrgCard(**card)
    return results, cards, record


def _ranking(trackr: Trackr, profile: Profile, measured: bool) -> tuple[list[Match], dict[str, OrgCard], dict, str]:
    """Cache local ranking separately from shareable evidence. Always recheck row visibility."""
    key = "match/5/" + sha256_hex(
        canonical_json([
            measured,
            dict(profile.languages),
            profile.interests,
            list(profile.required_languages),
            list(profile.exclude_languages),
            list(profile.exclude_orgs),
            list(profile.domains),
            profile.os_name,
            profile.hardware,
            profile.career_goal,
            profile.difficulty,
            dict(profile.weights),
            list(profile.unknown_languages),
        ])
    )
    cache_path = trackr.home / "match-cache.sqlite"
    digest, observed = _ranking_inputs(trackr, measured)
    if cache_path.exists():
        with suppress(sqlite3.Error, OSError, ValueError, TypeError, KeyError):
            with closing(ResponseCache(cache_path, read_only=True)) as cache:
                saved = cache.get(key)
            if saved and saved.headers.get("inputs") == digest:
                return (*_restore(saved.body), observed)
    with trackr.store.reuse_archive_reads():
        results, cards = _rank_uncached(trackr, profile, measured)
        record = {} if measured else {k: basis_of(v) for k, v in alike(read_history(trackr.view)).items()}
    # A concurrent update or a newly computed forecast changes the visible input set.
    if digest == _ranking_inputs(trackr, measured)[0]:
        def encode(obj):
            return {f.name: getattr(obj, f.name) for f in fields(obj)}

        body = json.dumps((results, cards, record), default=encode).encode()
        with suppress(sqlite3.Error, OSError), closing(ResponseCache(cache_path)) as cache:
            cache.put(key, CachedResponse(200, {"inputs": digest}, body, trackr.now))
            cache.prune(max_entries=16)
    return results, cards, record, observed


def ranked(
    trackr: Trackr, profile: Profile, *, measured: bool = True
) -> tuple[list[Match], dict[str, OrgCard]]:
    """Organisations by fit. ``measured`` says whether stored measurements of their repositories count."""
    results, cards, _, _ = _ranking(trackr, profile, measured)
    return results, cards


def _rank_uncached(trackr: Trackr, profile: Profile, measured: bool) -> tuple[list[Match], dict[str, OrgCard]]:
    with trackr.store.reuse_archive_reads():
        cards = cards_of(trackr)
        chances = forecast_run(trackr)["chances"]
    projects_by_org = _all_past_projects(trackr, year_from=LAST_ARCHIVED_YEAR - RECENT_YEARS + 1)
    candidates = []
    for org, card in cards.items():
        if chances[org][0] < LOWEST_CHANCE:
            continue
        newcomers, review = _measured(trackr, card) if measured else (None, None)
        candidates.append(
            Candidate(
                org=org,
                chance=chances[org][0],
                tags=card.tech_tags,
                description=own_words(card),
                projects=tuple(projects_by_org.get(org, ())),
                projects_last_year=card.projects.get(LAST_ARCHIVED_YEAR, 0),
                newcomers=newcomers,
                review=review,
                name=card.name,
            )
        )
    return match(candidates, profile), cards


def _row(m: Match, card: OrgCard) -> dict[str, Any]:
    return {
        "id": card.id,
        "name": card.name,
        "score": round(m.score, 3),
        "chance": m.chance,
        "fit": round(m.fit, 3),
        "parts": {n: None if v is None else round(v, 2) for n, v in m.parts.items()},
        "not_measured": [n for n, v in m.parts.items() if v is None],
        "shared_languages": list(m.shared_languages),
        "similar_projects": [[p.title, p.year, p.evidence] for p in m.similar],
        "topics": list(card.topic_tags),
        "ideas_url": card.ideas_url,
    }


def match_organisations(
    trackr: Trackr,
    *,
    profile: str | None = None,
    interests: str | None = None,
    languages: str | None = None,
    experience: str | None = None,
    hours: float | None = None,
    hours_now: float | None = None,
    size: str | None = None,
    country: str | None = None,
    uses_ai: str | None = None,
    required_languages: str | None = None,
    exclude_languages: str | None = None,
    exclude_orgs: str | None = None,
    domains: str | None = None,
    os_name: str | None = None,
    hardware: str | None = None,
    career_goal: str | None = None,
    difficulty: str | None = None,
    limit: int = 10,
    offset: int = 0,
) -> dict[str, Any]:
    """Organisations ranked for one contributor: chance of taking part times fit."""
    ensure_archive(trackr, allow_auto_update=trackr.auto_update is not False)
    who = profile_of(
        trackr,
        profile,
        interests=interests,
        languages=languages,
        experience=experience,
        hours=hours,
        hours_now=hours_now,
        size=size,
        country=country,
        uses_ai=uses_ai,
        required_languages=required_languages,
        exclude_languages=exclude_languages,
        exclude_orgs=exclude_orgs,
        domains=domains,
        os_name=os_name,
        hardware=hardware,
        career_goal=career_goal,
        difficulty=difficulty,
    )
    found, cards = ranked(trackr, who)
    no_strong = not found or found[0].score == 0
    return {
        "total": len(found),
        "offset": offset,
        "profile": who.read_back,
        "weights": dict(who.weights),
        "no_strong_match": no_strong,
        "organisations": [_row(m, cards[m.org]) for m in found[offset : offset + limit]],
        "note": (
            "No strong organisation match was found in the archive for these interests and constraints."
            if no_strong
            else "Score is the chance of taking part times fit. Fit is the weighted mean of the parts that are known."
            " Measure a repository with `repo` to fill in newcomers and review."
        ),
    }


def counterfactual(
    trackr: Trackr,
    *,
    profile: str | None = None,
    interests: str | None = None,
    languages: str | None = None,
    experience: str | None = None,
    hours: float | None = None,
    hours_now: float | None = None,
    size: str | None = None,
    country: str | None = None,
    uses_ai: str | None = None,
    required_languages: str | None = None,
    exclude_languages: str | None = None,
    exclude_orgs: str | None = None,
    domains: str | None = None,
    add_language: str | None = None,
    extra_hours: float | None = None,
    domain: str | None = None,
    drop_top: bool = False,
    limit: int = 5,
) -> dict[str, Any]:
    """Compare how organisation rankings change under a hypothetical profile change."""
    ensure_archive(trackr, allow_auto_update=trackr.auto_update is not False)
    who = profile_of(
        trackr,
        profile,
        interests=interests,
        languages=languages,
        experience=experience,
        hours=hours,
        hours_now=hours_now,
        size=size,
        country=country,
        uses_ai=uses_ai,
        required_languages=required_languages,
        domains=domains,
    )
    with trackr.store.reuse_archive_reads():
        cards = cards_of(trackr)
        chances = forecast_run(trackr)["chances"]
    projects_by_org = _all_past_projects(trackr, year_from=LAST_ARCHIVED_YEAR - RECENT_YEARS + 1)
    candidates = [
        Candidate(
            org=org,
            chance=chances[org][0],
            tags=card.tech_tags,
            description=own_words(card),
            projects=tuple(projects_by_org.get(org, ())),
            projects_last_year=card.projects.get(LAST_ARCHIVED_YEAR, 0),
            name=card.name,
        )
        for org, card in cards.items()
        if chances[org][0] >= LOWEST_CHANCE
    ]
    overrides: dict[str, Any] = {}
    if add_language:
        overrides["add_language"] = add_language
    if extra_hours is not None:
        overrides["extra_hours"] = extra_hours
    if domain:
        overrides["domain"] = domain
    if drop_top:
        overrides["drop_top"] = True
    if exclude_languages:
        extra = [part.strip() for part in exclude_languages.split(",") if part.strip()]
        overrides["exclude_languages"] = (*who.exclude_languages, *extra)
    if exclude_orgs:
        extra = [part.strip() for part in exclude_orgs.split(",") if part.strip()]
        overrides["exclude_orgs"] = (*who.exclude_orgs, *extra)
    diff = what_if(candidates, who, **overrides)
    return {
        "profile": who.read_back,
        "overrides": overrides,
        "before": [cards[org].name for org in diff["before"][:limit]],
        "after": [cards[org].name for org in diff["after"][:limit]],
        "changes": [
            {"name": cards[c["org"]].name, "id": cards[c["org"]].id, "before": c["before"], "after": c["after"]}
            for c in diff["changes"]
            if (c["before"] or 999) <= limit or (c["after"] or 999) <= limit
        ][:10],
        "hours_per_week_summer": diff["hours_per_week_summer"],
        "note": diff["note"],
    }


def _before_measuring(m: Match, card: OrgCard) -> dict[str, Any]:
    return {**_row(m, card), "archive_url": archive_page(card), "problems": []}


def _on_gitlab(trackr: Trackr, place: Elsewhere, profile: Profile) -> list[Choice]:
    if not place.repo:
        return []
    facts = facts_of(trackr.client, place.repo)
    return choose([Option(facts, used=place.worked_on, latest=place.latest)], profile, trackr.now)


def _no_repository(place: Elsewhere | None, linked: dict[str, Any]) -> str:
    if place:
        return (
            f"Its latest projects link to {place.server} and not to GitHub, and no single repository there stands"
            f" out. Measure one with `gsoc-trackr repo {place.server}/GROUP/NAME`."
        )
    elsewhere = ", ".join(linked["other_hosts"])
    return (
        "No public GitHub repository with code was found in its archived projects, on its ideas page or in its"
        " account." + (f" Its projects link to {elsewhere}." if elsewhere else "")
    )


def opportunities(
    trackr: Trackr, repo: str, *, interests: str = "", limit: int = 10, kind: str = "any",
    experience: str | None = None, full_threads: bool = False,
) -> dict[str, Any]:
    """Attach structured assessments to the evidence selected by the issues service."""
    report = repositories.opportunities(
        trackr, repo, interests=interests, limit=limit, kind=kind, experience=experience
    )
    for row in report["issues"]:
        if "evidence" not in row:
            continue
        issue = Issue.from_value(trackr.store.evidence(row["evidence"]).value)
        if full_threads and issue.comments_from:
            try:
                issue, evidence = complete_thread(trackr.client, trackr.store, issue)
            except _FAILURES as error:
                row["notes"].append(f"Partial thread: {error}")
            else:
                if issue is None:
                    row.update(availability_status="unavailable", availability_verified=False,
                               opportunity_kind=opportunity_kind(row["title"], row["labels"]))
                    row["notes"].append("Issue closed or no longer visible.")
                    continue
                decision = availability(issue, trackr.now)
                row.update(availability=decision.state, reasons=list(decision.reasons),
                           notes=list(decision.notes), evidence=evidence, last_comment=last_comment(issue))
        status, category = classify(issue, trackr.now, row["availability"])
        row.update(availability_status=status, opportunity_kind=category,
                   availability_verified=not (issue.comments_from or issue.links_missing))
    if full_threads:
        report["issues"] = [r for r in report["issues"]
                            if r.get("availability_status") not in {"claimed", "active_implementation", "unavailable"}]
    report["availability_verified"] = all(i.get("availability_verified", True) for i in report["issues"])
    return report


def _investigate(
    trackr: Trackr, m: Match, card: OrgCard, profile: Profile, uses: Mapping[str, int]
) -> dict[str, Any]:
    """Everything needed to judge one candidate. A part that fails is reported and the rest goes on."""
    row = _before_measuring(m, card)
    try:
        linked = linked_repositories(trackr, card)
        row |= {"coming": (news := coming(trackr, card, NEXT_YEAR))}
        projects = past_projects(trackr, card)
        if place := on_a_gitlab(projects, linked):
            choices = _on_gitlab(trackr, place, profile)
        else:
            choices = repositories_for(
                trackr, card, profile, linked=linked, named=news["repositories"], projects=projects,
                similar=m.similar, uses=uses,
            )  # fmt: skip
    except _FAILURES as error:
        cut_off = isinstance(error, OutOfTimeError)
        return {**row, "problems": [f"linked repositories: {error}"], "cut_off": cut_off}
    if not choices:
        return {**row, "problems": [_no_repository(place, linked)]}
    best, *others = choices
    repo = best.repo
    row |= {
        "repository": repo,
        "repository_why": list(best.reasons),
        "repository_against": list(best.against),
        "repository_language": best.language,
        "repository_alive": best.alive,
        "other_repositories": [c.repo for c in others[:3]],
    }
    steps: dict[str, Callable[[Trackr], dict[str, Any]]] = {
        # Only newcomers count here, so one page read in full is enough.
        "health": lambda own: repositories.health(own, repo, at_most=LOOK_THROUGH, in_full=PAGE_SIZE),
        "policy": lambda own: repositories.policy(own, repo, card=card),
        "issues": lambda own: opportunities(
            own, repo, interests=profile.interests, experience=profile.experience, limit=3, full_threads=True
        ),
    }

    def take(name: str) -> tuple[dict[str, Any], list[str]]:
        with closing(trackr.twin()) as own:
            try:
                return {name: steps[name](own)}, []
            except _FAILURES as error:
                return {}, [f"{name}: {error}"]

    for found, problems in side_by_side(take, steps):
        row = {**row, **found, "problems": [*row["problems"], *problems]}
    return row


def _warnings(row: dict[str, Any]) -> list[dict[str, Any]]:
    """Its own sentences that the coming year is off or not open to everybody."""
    return [s for s in row.get("coming", {}).get("said", ()) if s["about"] in AGAINST]


def _final(row: dict[str, Any], profile: Profile) -> tuple[float, list[str]]:
    """Score again with what was measured, and say what counts against the candidate."""
    parts, against, alive = dict(row["parts"]), [], row.get("repository_alive", 1.0)
    # The person would work in this repository, so its language counts and not that of all past projects.
    if row.get("repository_language") is not None:
        parts["languages"] = row["repository_language"]
    against += row.get("repository_against", [])
    against += [f'it says about {NEXT_YEAR}: "{s["quote"]}" {s["url"]}' for s in _warnings(row)[:2]]
    if health := row.get("health"):
        parts |= _towards_average(health["newcomers"])
        against += _against_newcomers(health)
        against += [f"{c['what']} since {c['since']}" for c in health["changes"] if c["worse"]]
    # A repository without a change for months may have nobody who could answer, however well it fits.
    fit = weighted_mean(parts, profile.weights) * alive
    relevance = weighted_mean({k: parts.get(k) for k in ("interests", "languages")}, profile.weights)
    if relevance > 0:
        fit *= 0.25 + 0.75 * relevance
    elif (profile.interests or profile.languages) and not profile.required_languages:
        # Unknown/zero relevance must never outrank even a modest explicit language or interest match.
        penalized = {
            **parts,
            **({"languages": 0.0} if profile.languages and parts.get("languages") is None else {}),
            **({"interests": 0.0} if profile.interests and parts.get("interests") is None else {}),
        }
        fit = weighted_mean(penalized, profile.weights) * alive * 0.15
    if policy := row.get("policy"):
        stance = policy["topics"]["code"]["stance"] if "code" in policy["topics"] else "not stated"
        if stance == "banned" and profile.uses_ai == "writes_code":
            fit *= 0.2
            against.append("it bans AI-made code")
        elif stance == "banned" and profile.uses_ai == "helper":
            against.append("it bans AI-made code, so check what counts as help")
    if issues := row.get("issues"):
        against += _against_issues(issues)
    return row["chance"] * fit, against


def without_doubts(issue: Mapping[str, Any]) -> bool:
    """Free, and nothing in its thread has to be cleared up first."""
    return (
        issue["availability"] == "free"
        and issue.get("availability_status", "evidence_suggests_available") == "evidence_suggests_available"
        and issue.get("availability_verified", True)
        and not issue["weak_points"] and not issue["notes"]
    )


def _against_issues(issues: Mapping[str, Any]) -> list[str]:
    read, held = issues["scanned"], issues["assigned"]
    if not read:
        return ["no open issues"]
    if issues.get("availability_verified") is False:
        if not issues["issues"]:
            taken = f", {held} have an assignee" if held else ""
            return [f"no unassigned open issues among the {read} read{taken}"]
        return []
    if not any(i["availability"] == "free" for i in issues["issues"]):
        taken = f", {held} have an assignee" if held else ""
        return [f"none of the {read} open issues that were read is free{taken}"]
    if not any(map(without_doubts, issues["issues"])):
        return [f"each free issue among the {read} that were read has something to clear up first"]
    return []


def _measured_in_time(
    trackr: Trackr,
    chosen: list[Match],
    cards: dict[str, OrgCard],
    profile: Profile,
    uses: Mapping[str, int],
    seconds: float,
    until: float,
) -> tuple[list[dict[str, Any]], list[str]]:
    """One row for each candidate, and the names of those that were not measured before the time was up."""
    names = [cards[m.org].name for m in chosen]
    trackr.say(f"measuring {len(chosen)} organisations, for up to {seconds:g} seconds: {', '.join(names)}")

    def measure(m: Match) -> dict[str, Any]:
        with closing(trackr.twin(until)) as own:
            return _investigate(own, m, cards[m.org], profile, uses)

    done: dict[int, dict[str, Any]] = {}
    for place, row in as_they_finish(measure, chosen, until=until):
        done[place] = row
        trackr.say(f"{len(done)} of {len(chosen)} measured: {names[place]}")
    late = [place for place in range(len(chosen)) if place not in done or done[place].get("cut_off")]
    rows = [
        done.get(place) or {**_before_measuring(m, cards[m.org]), "problems": ["not measured yet"]}
        for place, m in enumerate(chosen)
    ]
    return rows, [names[place] for place in late]


def _prerequisites_of(card: OrgCard, row: Mapping[str, Any], profile: Profile | None = None) -> list[str]:
    """Key technical prerequisites derived from the organisation's tags and repository language."""
    excluded = language_names(profile.exclude_languages) if profile else set()
    items: list[str] = []
    for tag in (*row.get("shared_languages", ()), *card.tech_tags[:8]):
        cleaned = str(tag).strip()
        if not cleaned:
            continue
        if excluded and ((langs := languages_of([cleaned])) and langs <= excluded or cleaned.casefold() in excluded):
            continue
        if cleaned.lower() not in {x.lower() for x in items}:
            items.append(cleaned)
    return items[:6]


def _next_step_of(row: Mapping[str, Any], *, fast: bool) -> str:
    if policy := row.get("policy"):
        contact = policy.get("topics", {}).get("early_contact", {})
        stance = contact.get("stance")
        quotes = contact.get("quotes", ())
        if quotes and (contact.get("experimental") or stance in ("not judged", "uncertain")):
            return "Check the quoted contact page before writing to mentors (see policy URL)"
        if stance not in ("not judged", "uncertain", "not stated") and not contact.get("experimental"):
            for quote in quotes:
                if window := quote.get("window"):
                    if window.get("from") and window.get("to"):
                        return f"Contact mentors between {window['from']} and {window['to']} (see policy URL)"
                    if window.get("from"):
                        return f"Wait until {window['from']} before first contact with mentors"
    if repo := row.get("repository"):
        if fast:
            pol = row.get("policy") or {}
            if pol.get("rules_found"):
                return f"Verify {row.get('ideas_url') or 'the ideas page'} and inspect the top issue thread before starting"
            return f"Read {row.get('ideas_url') or 'the ideas page'} and check AI/contact policy (`gsoc-trackr policy {repo}`)"
        return f"Read the issue thread and ideas page, then run `gsoc-trackr path {repo}`"
    return f"Review past projects with `gsoc-trackr org {row['id']}`"


def _fast_github_repo(trackr: Trackr, card: OrgCard, profile: Profile) -> tuple[str | None, list[str]]:
    """Pick the strongest official GitHub repository from archived URLs without GraphQL.

    Prefers repositories under the organisation's own GitHub account (from ideas/website URLs or the
    dominant owner across archived projects) and avoids paperwork repos and one-off personal forks.
    """
    counts: Counter[str] = Counter()
    owners: Counter[str] = Counter()
    languages: Counter[str] = Counter()
    interests: Counter[str] = Counter()
    wanted = set(words(profile.interests))
    excluded = language_names(profile.exclude_languages)
    required = language_names(profile.required_languages)
    blocked_repos: set[str] = set()
    repo_langs: dict[str, set[str]] = {}

    def _allowed_tags(tags: tuple[str, ...]) -> bool:
        known = languages_of(tags)
        return not (excluded and known and known <= excluded)

    def consider(name: str, tags: tuple[str, ...], description: str) -> None:
        known = languages_of(tags)
        repo_langs.setdefault(name, set()).update(known)
        level = max((profile.languages.get(tag, 0) for tag in known - excluded), default=0)
        languages[name] = max(languages[name], level)
        interests[name] = max(interests[name], len(wanted.intersection(words(description))))

    projects = past_projects(trackr, card)
    input_digest = sha256_hex(canonical_json(sorted(p.evidence for p in projects)))
    for project in projects:
        if repo := repo_in_link(project.code_url):
            low = repo.lower()
            if is_paperwork(low) or not _allowed_tags(project.tags):
                continue
            counts[low] += 1
            owners[low.split("/", 1)[0]] += 1
            consider(low, project.tags, project.text)
    verified = set()
    mappings = trackr.view.select(PREDICATE, f"org:{card.id}")
    if (
        mappings
        and mappings[-1].method == "links/2"
        and mappings[-1].value.get("projects") == len(projects)
        and mappings[-1].value.get("input_digest") == input_digest
    ):
        for item in mappings[-1].value["repositories"]:
            low = item["repo"].lower()
            primary = languages_of([item.get("language") or ""])
            if item.get("archived") or is_paperwork(low) or (excluded and primary and primary <= excluded):
                counts.pop(low, None)
                blocked_repos.add(low)
                continue
            verified.add(low)
            counts[low] = max(counts[low], item.get("projects", 1))
            consider(low, (item.get("language") or "",), item.get("description") or "")
    known_owners: set[str] = set()
    for url in (card.ideas_url, card.website):
        if repo := repo_in_link(url):
            known_owners.add(repo.lower().split("/", 1)[0])
        elif url and "github.com/" in url.lower():
            part = url.lower().split("github.com/", 1)[1].strip("/").split("/")[0]
            if part:
                known_owners.add(part)
    if not counts:
        return None, []
    # Dominant owner across archived projects (needs >= 2 projects so a single personal fork does not win).
    dominant = {owner for owner, n in owners.items() if n >= 2} | known_owners
    # A namesake upstream (e.g. taskflow/taskflow) can be the only project of an umbrella.
    eligible = [
        r for r in counts
        if r not in blocked_repos
        and not (excluded and repo_langs.get(r) and repo_langs[r] <= excluded)
        and not (required and not (required <= repo_langs.get(r, set())))
        and (r in verified or r.split("/")[0] in dominant or r.split("/")[0] == r.split("/")[1])
    ]
    if not eligible:
        return None, []
    ranked_repos = sorted(
        eligible,
        key=lambda r: (
            -languages[r],
            -interests[r],
            r not in verified,
            r.split("/", 1)[0] not in known_owners,
            -counts[r],
            r,
        ),
    )
    return ranked_repos[0], ranked_repos[1:4]


def _public_page(
    trackr: Trackr,
    url: str,
    until: float | None,
    *,
    accept: str | None = None,
    anonymous: bool = False,
    redirect_check: Callable[[str], bool] | None = None,
) -> Response | None:
    """A missing deadline means strictly cache-only. Never issue a request on a miss."""
    prefix = "ANON " if anonymous else ""
    if until is None:
        saved = trackr.client._cache.get(f"{prefix}GET {accept or ''} {url}")
        if not saved or saved.fetched_at > trackr.now:
            return None
        return Response(url, saved.status, saved.headers, saved.body, saved.fetched_at, True)
    client = trackr.client.anonymous(redirect_check=redirect_check) if anonymous else trackr.client
    return client.until(until).get(
        url, accept=accept, max_age=3600 if accept else 86400, ok=(200, 403, 404, 429)
    )


def _policy_applicability(
    url: str, *, path: str, source_kind: str, is_umbrella: bool
) -> str:
    if source_kind == "ideas":
        return "gsoc_ideas_page"
    if source_kind == "org_github":
        return "organisation_wide"
    # Check only the file path (not the repository name) so e.g. acme/gsoc-tools AI.md stays repository-scoped.
    check_path = path or urlsplit(url).path
    if source_kind == "linked" and _GSOC_URL.search(check_path):
        return "gsoc_ideas_page"
    if source_kind == "repo" and path and _GSOC_URL.search(path):
        return "gsoc_ideas_page"
    if is_umbrella:
        return "umbrella_subproject"
    return "repository"


_HIDDEN_STYLE = re.compile(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)", re.I)


class _VisibleHTMLText(HTMLParser):
    """Strip nested hidden HTML elements (display:none, visibility:hidden, hidden) and comments safely."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._parts: list[str] = []
        self._hidden_depth = 0
        self._void = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._hidden_depth > 0:
            if tag.lower() not in self._void:
                self._hidden_depth += 1
            return
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if "hidden" in attr_map or _HIDDEN_STYLE.search(attr_map.get("style", "")) or tag.lower() in {"script", "style", "template"}:
            if tag.lower() not in self._void:
                self._hidden_depth = 1
            return
        self._parts.append(self.get_starttag_text() or "")

    def handle_endtag(self, tag: str) -> None:
        if self._hidden_depth > 0:
            self._hidden_depth -= 1
            return
        self._parts.append(f"</{tag}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._hidden_depth > 0:
            return
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if "hidden" in attr_map or _HIDDEN_STYLE.search(attr_map.get("style", "")):
            return
        self._parts.append(self.get_starttag_text() or "")

    def handle_data(self, data: str) -> None:
        if self._hidden_depth == 0:
            self._parts.append(data)

    def handle_comment(self, data: str) -> None:
        pass

    @classmethod
    def strip(cls, text: str) -> str:
        # Remove closed and unclosed HTML comments first, then drop nested hidden elements via HTMLParser.
        clean = _HTML_COMMENT.sub(" ", text)
        if "<" not in clean:
            return clean
        parser = cls()
        parser.feed(clean)
        parser.close()
        return "".join(parser._parts)


def _allowed_policy_link(url: str, *, repo: str | None, card: OrgCard | None) -> bool:
    """Restrict 1-hop policy follow-ups strictly to verified exact origins on default HTTPS port."""
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        return False
    if parts.scheme != "https" or not parts.hostname or port not in (None, 443):
        return False
    host = parts.hostname.lower()
    if host == "api.github.com":
        return False
    owner = repo.split("/", 1)[0].lower() if repo and "/" in repo else ""
    if owner and host in {"github.com", "raw.githubusercontent.com"}:
        segs = [s.lower() for s in parts.path.strip("/").split("/") if s]
        if host == "raw.githubusercontent.com" and segs[:1] == ["wiki"]:
            return len(segs) >= 2 and segs[1] == owner
        return bool(segs) and segs[0] == owner
    trusted_hosts: set[str] = set()
    for raw in ((card.website if card else None), (card.ideas_url if card else None)):
        if raw and raw.startswith(("https://", "http://")):
            raw_parts = urlsplit(raw)
            try:
                raw_port = raw_parts.port
            except ValueError:
                raw_port = None
            h = (raw_parts.hostname or "").lower()
            if h and raw_port in (None, 443, 80) and h not in {"github.com", "raw.githubusercontent.com", "summerofcode.withgoogle.com"}:
                trusted_hosts.add(h)
    return host in trusted_hosts


def _is_readable_document(reply: Response) -> bool:
    ctype = (reply.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    if ctype and not (ctype.startswith("text/") or ctype == "application/xhtml+xml"):
        return False
    return bool(reply.body)


def _fast_policy_passages(body: str, content_type: str, path: str) -> list[Any]:
    passages = passages_of(body, content_type, path)
    if not re.search(r"(?:pull|merge)_request_template", path, re.I):
        return passages
    return [replace(p, hidden=False) if not is_agent_trap(p) else p for p in passages]


def _fast_policy(
    trackr: Trackr,
    repo: str | None,
    until: float | None,
    *,
    card: OrgCard | None = None,
    other_repos: Sequence[str] = (),
) -> dict[str, Any] | None:
    """Tokenless, anonymous, deterministic policy check across repo docs, org .github, ideas page, and 1-hop links."""
    targets: list[tuple[str, str, str, str]] = []  # (fetch_url, display_url, path, source_kind)
    seen_fetch: set[str] = set()

    def add_target(fetch_url: str, display_url: str, path: str, kind: str) -> None:
        clean = urldefrag(fetch_url).url
        if clean and clean not in seen_fetch and not is_listing(clean):
            seen_fetch.add(clean)
            targets.append((clean, urldefrag(display_url).url, path, kind))

    if repo:
        base = f"https://raw.githubusercontent.com/{repo}/HEAD"
        blob = f"https://github.com/{repo}/blob/HEAD"
        for path in _RAW_POLICY_PATHS:
            add_target(f"{base}/{path}", f"{blob}/{path}", path, "repo")
        owner = repo.split("/", 1)[0]
        if owner and not repo.lower().endswith("/.github"):
            org_base = f"https://raw.githubusercontent.com/{owner}/.github/HEAD"
            org_blob = f"https://github.com/{owner}/.github/blob/HEAD"
            for path in _ORG_DOT_GITHUB_PATHS:
                add_target(f"{org_base}/{path}", f"{org_blob}/{path}", path, "org_github")

    ideas_url = (card.ideas_url or "").strip() if card else ""
    if ideas_url.startswith(("https://", "http://")):
        fetch_u, raw_path = source_address(ideas_url)
        add_target(fetch_u, ideas_url, raw_path or "", "ideas")

    if not targets:
        return None

    is_umbrella = bool(len(other_repos) >= 2)
    pages_read: list[str] = []
    rows: list[dict[str, Any]] = []
    times: list[str] = []
    fetched_docs: list[tuple[int, str, str, str]] = []  # (order, display_url, text, source_kind)
    timed_out_count = 0

    def _redirect_ok(dest: str) -> bool:
        return _allowed_policy_link(dest, repo=repo, card=card)

    def fetch_one(target: tuple[str, str, str, str]) -> tuple[tuple[str, str, str, str], Response | None, bool]:
        fetch_u = target[0]
        try:
            reply = _public_page(trackr, fetch_u, until, anonymous=True, redirect_check=_redirect_ok)
            if reply is None:
                return target, None, False
            if reply.status in (429, 500, 502, 503, 504):
                return target, None, True
            return target, reply if reply.status == 200 and _is_readable_document(reply) else None, False
        except (*_FAILURES, TimeoutError, OSError):
            return target, None, True

    def extract_doc(order: int, display_url: str, path: str, kind: str, reply: Response) -> None:
        text = reply.text
        if not text.strip():
            return
        pages_read.append(display_url)
        times.append(reply.fetched_at)
        fetched_docs.append((order, display_url, text, kind))
        ctype = reply.headers.get("content-type", "")
        if display_url.startswith("https://github.com/") and "/blob/" in display_url and path:
            ctype = ""
        applicability = _policy_applicability(display_url, path=path, source_kind=kind, is_umbrella=is_umbrella)
        about_gsoc = applicability == "gsoc_ideas_page"
        for f in read_policy(_fast_policy_passages(text, ctype, path)):
            if (
                f.topic in ("early_contact", "entry_task")
                and not about_gsoc
                and not any(
                    word in f"{f.heading} {f.quote}".lower()
                    for word in ("gsoc", "summer of code", "mentor", "proposal", "applicant")
                )
            ):
                continue
            permalink = (
                f"{display_url}#L{f.line}"
                if display_url.startswith("https://github.com/") and "/blob/" in display_url and "html" not in ctype.lower()
                else None
            )
            rows.append(
                {
                    "topic": f.topic,
                    "stance": f.stance,
                    "quote": f.quote,
                    "url": display_url,
                    "permalink": permalink or display_url,
                    "under": f.heading,
                    "since": reply.fetched_at[:10],
                    "retrieved_at": reply.fetched_at,
                    "applicability": applicability,
                    "programme_year": _programme_year(display_url, f.heading),
                }
            )

    if until is None:
        primary_results = list(enumerate(side_by_side(fetch_one, targets, workers=min(10, len(targets)))))
    else:
        completed: dict[int, tuple[tuple[str, str, str, str], Response | None, bool]] = {}
        for idx, res in as_they_finish(fetch_one, targets, until=until, workers=min(10, len(targets))):
            completed[idx] = res
        timed_out_count += len(targets) - len(completed)
        primary_results = [(idx, completed[idx]) for idx in sorted(completed)]

    for idx, (target, reply, failed) in primary_results:
        if failed:
            timed_out_count += 1
        elif reply is not None:
            extract_doc(idx, target[1], target[2], target[3], reply)

    # Bounded deterministic 1-hop discovery: strip hidden HTML comments/elements, restrict to verified origins, sort links.
    if repo and fetched_docs and (until is None or until - time.monotonic() > 2.0):
        extra_targets: list[tuple[str, str, str, str]] = []
        place = place_of(
            repo,
            [card.website] if card and card.website else (),
            gsoc=[ideas_url] if ideas_url else (),
        )
        known_display = set(pages_read)
        candidates: list[tuple[int, int, str]] = []  # (finder_priority, doc_order, clean_url)
        seen_cand: set[str] = set()
        for doc_order, d_url, d_text, _ in sorted(fetched_docs, key=lambda item: item[0]):
            visible_text = _VisibleHTMLText.strip(d_text)
            for prio, finder in enumerate((policy_links, advice_links)):
                for link in finder(d_url, visible_text, place):
                    clean = urldefrag(link).url
                    if (
                        clean in known_display
                        or clean in seen_cand
                        or is_listing(clean)
                        or not _allowed_policy_link(clean, repo=repo, card=card)
                    ):
                        continue
                    seen_cand.add(clean)
                    candidates.append((prio, doc_order, clean))
        candidates.sort()
        for _, _, clean in candidates:
            fetch_u, raw_path = source_address(clean)
            if fetch_u in seen_fetch or not _allowed_policy_link(fetch_u, repo=repo, card=card):
                continue
            seen_fetch.add(fetch_u)
            extra_targets.append((fetch_u, clean, raw_path or "", "linked"))
            if len(extra_targets) >= 2:
                break
        if extra_targets:
            if until is None:
                extra_results = list(enumerate(side_by_side(fetch_one, extra_targets, workers=2)))
            else:
                completed_extra: dict[int, tuple[tuple[str, str, str, str], Response | None, bool]] = {}
                for idx, res in as_they_finish(fetch_one, extra_targets, until=until, workers=2):
                    completed_extra[idx] = res
                timed_out_count += len(extra_targets) - len(completed_extra)
                extra_results = [(idx, completed_extra[idx]) for idx in sorted(completed_extra)]
            for idx, (target, reply, failed) in extra_results:
                if failed:
                    timed_out_count += 1
                elif reply is not None:
                    extract_doc(len(targets) + idx, target[1], target[2], target[3], reply)

    if not pages_read:
        return None
    active_rows = _for_current_year(rows)
    return _policy_summary(active_rows, pages_read, max(times), timed_out=timed_out_count)


_TOC_LINK_ONLY = re.compile(r"^\W*\[[^\]]+\]\([^)]+\)\W*$")
_STANCE_RANK = {
    "banned": 0,
    "required": 1,
    "restricted": 2,
    "recommended": 3,
    "allowed": 4,
    "optional": 5,
    "uncertain": 6,
    "mentioned": 7,
}


def _policy_summary(
    rows: list[dict],
    pages_read: list[str],
    read_at: str,
    *,
    timed_out: int = 0,
    stale_urls: Sequence[str] = (),
) -> dict[str, Any]:
    settled = settle(rows)
    stale_set = set(stale_urls)
    topics: dict[str, dict[str, Any]] = {}
    row_uncertainties: list[str] = []
    for t in POLICY_TOPICS:
        stance = settled[t]
        experimental = t == "early_contact"
        if experimental and stance in {"allowed", "optional", "recommended", "mentioned", "uncertain"}:
            stance = "not judged"
        matching_rows = sorted(
            (r for r in rows if r["topic"] == t),
            key=lambda r: (
                _STANCE_RANK.get(str(r.get("stance") or ""), 9),
                bool(_TOC_LINK_ONLY.match(str(r.get("quote") or "").strip())),
                len(str(r.get("quote") or "")) < 28,
            ),
        )
        # Never present stale/unrevalidated cached permissions as confirmed allowed.
        has_stale_row = any(
            r.get("url") in stale_set or "could not be revalidated" in str(r.get("uncertainty") or "").lower()
            for r in matching_rows
        )
        if has_stale_row and stance in {"allowed", "optional", "recommended"}:
            stance = "uncertain"
        for r in matching_rows:
            if (u := r.get("uncertainty")) and str(u) not in row_uncertainties:
                row_uncertainties.append(str(u))
        topics[t] = {
            "stance": stance,
            "experimental": experimental,
            "quotes": [
                {
                    k: r.get(k)
                    for k in ("quote", "url", "permalink", "under", "since", "retrieved_at", "evidence", "applicability")
                    if r.get(k) is not None or k in ("quote", "url", "permalink", "under", "since", "retrieved_at", "evidence")
                }
                for r in matching_rows
            ][:2],
        }
    rules_found = any(info["quotes"] for info in topics.values())
    uncertainty_parts: list[str] = []
    if timed_out > 0:
        uncertainty_parts.append(
            f"{timed_out} policy source(s) timed out before checking; verify AI and contact rules directly."
        )
    if stale_set:
        uncertainty_parts.append("One or more cached policy sources could not be revalidated.")
    for u in row_uncertainties[:2]:
        if u not in uncertainty_parts:
            uncertainty_parts.append(u)
    if not rules_found and not uncertainty_parts:
        if pages_read:
            sample = ", ".join(pages_read[:2])
            uncertainty_parts.append(
                f"No AI or GSoC contributor policy found in {len(pages_read)} checked page(s) ({sample});"
                " absence does not imply permission — check the ideas page and contributing guide directly."
            )
        else:
            uncertainty_parts.append("No policy pages were reachable; verify AI and contact rules before contributing.")
    return {
        "topics": topics,
        "pages_read": pages_read,
        "checked_urls": pages_read,
        "rules_found": rules_found,
        "timed_out": timed_out,
        "uncertainty": " ".join(uncertainty_parts) if uncertainty_parts else None,
        "read_at": read_at,
    }


def _open_pr_references(payload: Sequence[dict[str, Any]], repo: str) -> dict[int, list[int]]:
    """Map local issue numbers to open PR numbers referencing them in the same /issues REST page."""
    repo_esc = re.escape(repo)
    same_repo_ref = re.compile(
        rf"(?:(?<![\w/.-])(?:fix(?:e[sd])?|close[sd]?|resolve[sd]?|address(?:e[sd])?|for|issue|refs?)\s*:?\s*"
        rf"(?:{repo_esc}#(\d+)\b|#(\d+)\b)"
        rf"|https?://github\.com/{repo_esc}/issues/(\d+)\b"
        rf"|(?<![\w/.-]){repo_esc}#(\d+)\b)",
        re.I,
    )
    refs: dict[int, list[int]] = {}
    for item in payload:
        if not isinstance(item, dict) or "pull_request" not in item:
            continue
        try:
            pr_num = int(item["number"])
        except (KeyError, TypeError, ValueError):
            continue
        title = str(item.get("title") or "")
        # Strip HTML comments BEFORE fenced code blocks so a backtick inside a template comment never swallows real text.
        raw_body = str(item.get("body") or "")[:12000]
        body = _FENCED_CODE.sub(" ", _HTML_COMMENT.sub(" ", raw_body))
        matched: set[int] = set()
        for m in _PR_TITLE_REF.finditer(title):
            matched.add(int(m.group(1)))
        for m in same_repo_ref.finditer(f"{title}\n{body}"):
            matched.add(int(m.group(1) or m.group(2) or m.group(3) or m.group(4)))
        matched.discard(pr_num)
        for issue_num in matched:
            refs.setdefault(issue_num, []).append(pr_num)
    return refs


def _fast_issues(trackr: Trackr, repo: str, profile: Profile, until: float | None) -> tuple[dict[str, Any] | None, str | None]:
    """Lightweight unauthenticated GitHub REST issue list with zero-extra-call open-PR conflict checks."""
    url = f"https://api.github.com/repos/{repo}/issues?state=open&per_page=40&sort=updated"
    try:
        reply = _public_page(trackr, url, until, accept="application/vnd.github+json")
    except _FAILURES as error:
        return None, str(error)
    if not reply:
        return None, None
    if reply.status in (403, 429):
        return None, "GitHub anonymous API limit reached; retry later or set a read-only GSOC_TRACKR_GITHUB_TOKEN"
    if reply.status != 200:
        return None, None
    payload = reply.json()
    if not isinstance(payload, list):
        return None, None
    pr_refs = _open_pr_references(payload, repo)
    items = [
        item for item in payload
        if isinstance(item, dict) and "pull_request" not in item and item.get("number") is not None
    ]
    wanted = set(words(profile.interests))
    scored = []
    for item in items:
        if item.get("state", "open") != "open" or item.get("assignee") or item.get("assignees") or item.get("locked"):
            continue
        try:
            number = int(item["number"])
        except (TypeError, ValueError):
            continue
        title = str(item.get("title") or "")
        labels = [str(lbl.get("name", "")) for lbl in item.get("labels") or [] if isinstance(lbl, dict)]
        overlap = len(wanted & set(words(f"{title} {' '.join(labels)}"))) if wanted else 0
        conflicting_prs = sorted(pr_refs.get(number, ()))
        # Strongly prefer issues without a visible conflicting open PR in the recent REST window.
        scored.append((0 if conflicting_prs else 1, overlap, str(item.get("updated_at") or ""), number, item, labels, conflicting_prs))
    scored.sort(key=lambda entry: (entry[0], entry[1], entry[2]), reverse=True)
    issues = []
    for _, _, _, number, item, labels, conflicting_prs in scored[:2]:
        if conflicting_prs:
            pr_list = ", ".join(f"#{n}" for n in conflicting_prs[:3])
            issues.append(
                {
                    "number": number,
                    "title": str(item.get("title") or ""),
                    "url": str(item.get("html_url") or f"https://github.com/{repo}/issues/{number}"),
                    "availability": "taken",
                    "availability_status": "active_implementation",
                    "opportunity_kind": opportunity_kind(str(item.get("title") or ""), labels),
                    "read_at": reply.fetched_at,
                    "availability_verified": False,
                    "reasons": [
                        f"open PR {pr_list} references this issue (comment thread not fully scanned)"
                    ],
                    "weak_points": [],
                    "notes": [],
                    "labels": labels[:5],
                    "last_comment": None,
                }
            )
        else:
            issues.append(
                {
                    "number": number,
                    "title": str(item.get("title") or ""),
                    "url": str(item.get("html_url") or f"https://github.com/{repo}/issues/{number}"),
                    "availability": "unverified",
                    "availability_status": "unknown",
                    "opportunity_kind": opportunity_kind(str(item.get("title") or ""), labels),
                    "read_at": reply.fetched_at,
                    "availability_verified": False,
                    "reasons": [
                        "open, unassigned, and no recent open PR reference seen; comment thread not scanned (add a read-only token for --deep verification)"
                    ],
                    "weak_points": [],
                    "notes": [],
                    "labels": labels[:5],
                    "last_comment": None,
                }
            )
    return (
        {
            "scanned": len(items),
            "read_at": reply.fetched_at,
            "assigned": sum(bool(item.get("assignee") or item.get("assignees")) for item in items),
            "availability_verified": False,
            "issues": issues,
        },
        None,
    )


def _cached_research(trackr: Trackr, repo: str, profile: Profile) -> dict[str, Any]:
    view, subject = trackr.view, repo_subject(repo)
    found = {}
    if health := view.select("health", subject):
        last = health[-1]
        found["health"] = {
            "newcomers": last.value, "read_at": last.observed_at,
            "window": [last.value.get("since", "unknown"), last.observed_at[:10]],
            "source": trackr.store.source(last.source_id).url, "changes": [],
            "evidence": [last.id], "note": "Cached newcomer snapshot.",
        }
    if policy := view.select("policy_read", subject):
        reading = policy[-1]
        stale = list(reading.value.get("stale_urls") or reading.value.get("silent") or ())
        found["policy"] = _policy_summary(
            load_policy(view, repo), reading.value.get("urls", []), reading.observed_at, stale_urls=stale
        )
    if readings := view.select("issues_read", subject):
        found["issues"] = issue_report(load_issues(view, repo), trackr.now, profile.interests, profile.experience)
        found["issues"]["read_at"] = readings[-1].observed_at
    return found


def _fast_investigate(trackr: Trackr, m: Match, card: OrgCard, profile: Profile, until: float | None) -> dict[str, Any]:
    """Fast tokenless investigation (<15s total) with explicit uncertainty and unverified issue markers."""
    row = _before_measuring(m, card)
    row["prerequisites"] = _prerequisites_of(card, row, profile)
    repo, others = _fast_github_repo(trackr, card, profile)
    inner_until = None if until is None else until - 0.2
    if not repo:
        row["problems"] = [
            "No GitHub repository linked in archived projects. Check the organisation's ideas page."
        ]
        try:
            if pol := _fast_policy(trackr, None, inner_until, card=card):
                row["policy"] = pol
        except _FAILURES as error:
            row["problems"].append(f"policy: {error}")
        return row
    row |= {
        "repository": repo,
        "repository_why": ["selected by language, interests and archived project links"],
        "repository_against": [],
        "repository_alive": 1.0,
        "other_repositories": others[:3],
    }
    # Leave a small safety margin before the outer deadline so the populated row always returns cleanly.
    if until is None:
        row.update(_cached_research(trackr, repo, profile))
    need_policy = "policy" not in row
    need_issues = "issues" not in row
    if not need_policy and not need_issues:
        return row
    policy_until = None if inner_until is None else min(inner_until, time.monotonic() + 6.5)
    issues_until = None if inner_until is None else min(inner_until, time.monotonic() + 6.5)

    def run_policy() -> tuple[str, Any, str | None]:
        try:
            return "policy", _fast_policy(trackr, repo, policy_until, card=card, other_repos=others), None
        except _FAILURES as error:
            return "policy", None, f"policy: {error}"

    def run_issues() -> tuple[str, Any, str | None]:
        try:
            iss, warn = _fast_issues(trackr, repo, profile, issues_until)
            return "issues", iss, f"issues: {warn}" if warn else None
        except _FAILURES as error:
            return "issues", None, f"issues: {error}"

    tasks: list[Callable[[], tuple[str, Any, str | None]]] = []
    if need_policy:
        tasks.append(run_policy)
    if need_issues:
        tasks.append(run_issues)
    for key, value, problem in side_by_side(lambda fn: fn(), tasks, workers=len(tasks)):
        if value is not None:
            row[key] = value
        elif problem:
            row["problems"].append(problem)
    return row


def _fast_in_time(
    trackr: Trackr,
    chosen: list[Match],
    cards: dict[str, OrgCard],
    profile: Profile,
    seconds: float,
    until: float,
) -> tuple[list[dict[str, Any]], list[str]]:
    names = [cards[m.org].name for m in chosen]
    trackr.say(f"Fast check ({seconds:g}s budget, no token) for {len(chosen)} organisations: {', '.join(names)}")

    def inspect_one(m: Match) -> dict[str, Any]:
        with closing(trackr.twin(until)) as own:
            return _fast_investigate(own, m, cards[m.org], profile, until)

    done: dict[int, dict[str, Any]] = {}
    for place, row in as_they_finish(inspect_one, chosen, until=until):
        done[place] = row
    late = [place for place in range(len(chosen)) if place not in done]
    rows = [
        done.get(place)
        or {
            **_before_measuring(m, cards[m.org]),
            "prerequisites": _prerequisites_of(cards[m.org], _before_measuring(m, cards[m.org])),
            "problems": ["timed out during fast check"],
        }
        for place, m in enumerate(chosen)
    ]
    return rows, [names[place] for place in late]


def recommend(
    trackr: Trackr,
    *,
    profile: str | None = None,
    interests: str | None = None,
    languages: str | None = None,
    experience: str | None = None,
    hours: float | None = None,
    hours_now: float | None = None,
    size: str | None = None,
    country: str | None = None,
    uses_ai: str | None = None,
    required_languages: str | None = None,
    exclude_languages: str | None = None,
    exclude_orgs: str | None = None,
    domains: str | None = None,
    os_name: str | None = None,
    hardware: str | None = None,
    career_goal: str | None = None,
    difficulty: str | None = None,
    fast: bool = False,
    deep: bool = False,
    depth: str | None = None,
    limit: int = 3,
    look_at: int = 5,
    seconds: float = SECONDS,
) -> dict[str, Any]:
    """Recommend suitable GSoC organisations with evidence, policy rules, prerequisites and next steps.

    Instant stays local. Standard reads public pages. Deep checks newcomer cohorts and issue threads.
    """
    if depth is not None and depth not in {"instant", "standard", "deep"}:
        raise TrackrError("--depth must be instant, standard or deep.")
    if fast and deep or fast and depth not in (None, "standard") or deep and depth not in (None, "deep"):
        raise TrackrError("Choose one research depth. --fast means standard and --deep means deep.")
    depth = depth or ("deep" if (deep or (not fast and profile is not None and trackr.has_token)) else "standard")
    use_deep = depth == "deep"
    instant = depth == "instant"
    if not math.isfinite(seconds) or seconds < 0:
        raise TrackrError("--seconds must be finite and non-negative.")
    if use_deep:
        trackr.need_token("Deep repository measurement")
    budget = 0 if instant else seconds if use_deep else min(FAST_SECONDS, seconds)
    until = time.monotonic() + budget
    if instant or not budget or trackr.auto_update is False:
        ensure_archive(trackr, allow_auto_update=False)
    elif not trackr.has_archive:
        with closing(trackr.twin(until)) as bounded:
            bounded.say = trackr.say
            ensure_archive(bounded)
    who = profile_of(
        trackr,
        profile,
        interests=interests,
        languages=languages,
        experience=experience,
        hours=hours,
        hours_now=hours_now,
        size=size,
        country=country,
        uses_ai=uses_ai,
        required_languages=required_languages,
        exclude_languages=exclude_languages,
        exclude_orgs=exclude_orgs,
        domains=domains,
        os_name=os_name,
        hardware=hardware,
        career_goal=career_goal,
        difficulty=difficulty,
    )
    # Without earlier measurements. A second run would otherwise leave out what the first one measured.
    found, cards, record, archive_at = _ranking(trackr, who, measured=False)
    no_strong = not found or found[0].score == 0
    if not instant and not use_deep:
        # Start the bounded standard network budget after local archive ranking completes.
        until = time.monotonic() + budget
    if no_strong:
        return {
            "mode": "fast" if depth == "standard" else depth,
            "depth": depth,
            "freshness": {"archive_observed_at": archive_at, "cached_only": instant},
            "availability_verified": False,
            "no_strong_match": True,
            "coverage_note": "No strong GSoC organisation match was found in the archive for these interests and constraints.",
            "recommended": [],
            "also_checked": [],
            "of": len(found),
            "profile": who.read_back,
            "test": trial_of(()),
            "proposal_rule": proposal_limit(trackr.view),
            "contact_first": contact_first(trackr.view),
            "not_finished": [],
            "seconds": budget,
            "note": CHANCE_NOTE,
        }
    match_by_id = {cards[m.org].id: m for m in found}
    if use_deep:
        rows, not_finished = _measured_in_time(
            trackr, found[: max(look_at, limit)], cards, who,
            title_uses(trackr) if time.monotonic() < until else {}, budget, until
        )
    elif instant:
        rows = [_fast_investigate(trackr, m, cards[m.org], who, None) for m in found[:max(limit, 3)]]
        not_finished = []
    else:
        rows, not_finished = _fast_in_time(trackr, found[: max(limit, 3)], cards, who, budget, until)
    rows = [
        {
            **row,
            "basis": record.get(f"org:{row['id']}"),
            "prerequisites": row.get("prerequisites") or _prerequisites_of(cards[f"org:{row['id']}"], row, who),
        }
        for row in rows
    ]
    judged = [(row, *_final(row, who)) for row in rows]
    enriched = []
    for row, score, against in judged:
        uncertainty = list(against)
        if instant:
            uncertainty.append("Cached observations only. Recheck policy and issue threads before acting.")
        elif not use_deep:
            uncertainty.append(
                "Fast tokenless mode: newcomer merge rates and issue comment claims not verified"
            )
        enriched.append(
            {
                **row,
                "final_score": round(score, 3),
                "against": against,
                "uncertainty": uncertainty,
                "next_step": _next_step_of(row, fast=not use_deep),
                "availability_verified": use_deep and row.get("issues", {}).get("availability_verified", False),
                "freshness": {name + "_observed_at": row[name].get("read_at")
                              for name in ("health", "policy", "issues") if name in row},
            }
        )
    # Nothing without a measured repository (in deep mode), and nothing that turns applicants away, comes first.
    enriched.sort(
        key=lambda r: (
            ("health" not in r) if use_deep else ("repository" not in r),
            bool(_warnings(r)),
            -r["final_score"],
            r["name"],
        )
    )
    ordered_matches = [match_by_id[r["id"]] for r in enriched if r["id"] in match_by_id]
    for r in enriched:
        if r["id"] in match_by_id:
            r["explanation"] = explain_match(match_by_id[r["id"]], ordered_matches, who)
        else:
            r["explanation"] = None
    coverage_note = (
        ""
        if use_deep
        else f"Local cache only. Archive observed {archive_at}. Issue availability may have changed."
        if instant
        else "Fast tokenless mode: skipped GraphQL newcomer cohort metrics and comment-thread claim checks."
        " Set GSOC_TRACKR_GITHUB_TOKEN (no scopes) and run with --deep for full verification."
    )
    return {
        "mode": "fast" if depth == "standard" else depth,
        "depth": depth,
        "freshness": {"archive_observed_at": archive_at, "cached_only": instant},
        "availability_verified": use_deep and bool(enriched[:limit]) and all(r["availability_verified"] for r in enriched[:limit]),
        "coverage_note": coverage_note,
        "recommended": enriched[:limit],
        "also_checked": [
            {
                "name": r["name"],
                "id": r["id"],
                "score": r["final_score"],
                "why_not": r["against"] or r["problems"] or ["scored lower"],
            }
            for r in enriched[limit:]
        ],
        "of": len(found),
        "profile": who.read_back,
        "test": trial_of(r["chance"] for r in enriched[:limit]),
        "proposal_rule": proposal_limit(trackr.view),
        "contact_first": contact_first(trackr.view),
        "not_finished": not_finished,
        "seconds": budget,
        "note": CHANCE_NOTE,
    }
