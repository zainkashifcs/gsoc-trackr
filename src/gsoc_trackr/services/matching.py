"""Match a contributor to organisations, and build one evidence-backed recommendation."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from contextlib import closing
from typing import Any

from gsoc_trackr.forecast.history import read_history
from gsoc_trackr.forecast.record import alike
from gsoc_trackr.net import FetchError
from gsoc_trackr.net.client import OutOfTimeError
from gsoc_trackr.net.together import as_they_finish, side_by_side
from gsoc_trackr.repo.github import PAGE_SIZE, TooManyPullsError
from gsoc_trackr.repo.gitlab import facts_of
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
    forecast_run,
    trial_of,
)
from gsoc_trackr.services.subprojects import PREDICATE, linked_repositories, past_projects
from gsoc_trackr.sources.calendar import LAST_ARCHIVED_YEAR
from gsoc_trackr.sources.programme import contact_first, proposal_limit
from gsoc_trackr.strategy.choosing import Choice, Option, choose
from gsoc_trackr.strategy.matching import Candidate, Match, match, recent, weighted_mean
from gsoc_trackr.strategy.profile import Profile, load_profile

LOWEST_CHANCE = 0.2
# Half a year in nearly every repository, and under a minute in the busiest.
LOOK_THROUGH = 2500
# Many agents stop a command after two minutes.
SECONDS = 100
CHANCE_NOTE = (
    "Chances are about the organisation taking part, not about your application. Of 15,245 applicants in 2026, 1,141"
    " were accepted (https://opensource.googleblog.com/2026/04/"
    "the-journey-begins-meet-the-2026-gsoc-contributors.html). Nothing published says how your own chance differs."
)
# A few first pull requests say little, so ten more with an average result are added in thought. The averages are
# those of the 26 repositories with at least ten that were measured while Trackr was built, in December 2026.
IMAGINED = 10
AVERAGE = {"newcomers": 0.38, "review": 0.59}
FEW = 5
_FAILURES = (FetchError, OutOfTimeError, TooManyPullsError, TrackrError, ValueError)


def profile_of(trackr: Trackr, given: str | None = None) -> Profile:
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


def ranked(
    trackr: Trackr, profile: Profile, *, measured: bool = True
) -> tuple[list[Match], dict[str, OrgCard]]:
    """Organisations by fit. ``measured`` says whether stored measurements of their repositories count."""
    cards = cards_of(trackr)
    chances = forecast_run(trackr)["chances"]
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
                projects=recent(past_projects(trackr, card), LAST_ARCHIVED_YEAR),
                projects_last_year=card.projects.get(LAST_ARCHIVED_YEAR, 0),
                newcomers=newcomers,
                review=review,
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
    trackr: Trackr, *, profile: str | None = None, limit: int = 10, offset: int = 0
) -> dict[str, Any]:
    """Organisations ranked for one contributor: chance of taking part times fit."""
    who = profile_of(trackr, profile)
    found, cards = ranked(trackr, who)
    return {
        "total": len(found),
        "offset": offset,
        "profile": who.read_back,
        "weights": dict(who.weights),
        "organisations": [_row(m, cards[m.org]) for m in found[offset : offset + limit]],
        "note": "Score is the chance of taking part times fit. Fit is the weighted mean of the parts that are known."
        " Measure a repository with `repo` to fill in newcomers and review.",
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
        "issues": lambda own: repositories.opportunities(
            own, repo, interests=profile.interests, experience=profile.experience, limit=3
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
    return issue["availability"] == "free" and not issue["weak_points"] and not issue["notes"]


def _against_issues(issues: Mapping[str, Any]) -> list[str]:
    read, held = issues["scanned"], issues["assigned"]
    if not read:
        return ["no open issues"]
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


def recommend(
    trackr: Trackr, *, profile: str | None = None, limit: int = 3, look_at: int = 5, seconds: float = SECONDS
) -> dict[str, Any]:
    """Measure the best matches and keep the strongest. Slower than ``match``, but every claim has a source.

    After ``seconds`` it answers with what was measured until then. What was read is kept for the next time.
    """
    until = time.monotonic() + seconds
    who = profile_of(trackr, profile)
    trackr.need_token("Measuring repositories")
    # Without earlier measurements. A second run would otherwise leave out what the first one measured.
    found, cards = ranked(trackr, who, measured=False)
    record = alike(read_history(trackr.view))
    rows, not_finished = _measured_in_time(
        trackr, found[: max(look_at, limit)], cards, who, title_uses(trackr), seconds, until
    )
    rows = [{**row, "basis": basis_of(record.get(f"org:{row['id']}"))} for row in rows]
    judged = [(row, *_final(row, who)) for row in rows]
    rows = [{**row, "final_score": round(score, 3), "against": against} for row, score, against in judged]
    # Nothing without a measured repository, and nothing that turns applicants away, comes before the others.
    rows.sort(key=lambda r: ("health" not in r, bool(_warnings(r)), -r["final_score"], r["name"]))
    return {
        "recommended": rows[:limit],
        "also_checked": [
            {"name": r["name"], "id": r["id"], "score": r["final_score"], "why_not": r["against"] or r["problems"] or
             ["scored lower"]}
            for r in rows[limit:]
        ],
        "of": len(found),
        "profile": who.read_back,
        "test": trial_of(r["chance"] for r in rows[:limit]),
        "proposal_rule": proposal_limit(trackr.view),
        "contact_first": contact_first(trackr.view),
        "not_finished": not_finished,
        "seconds": seconds,
        "note": CHANCE_NOTE,
    }  # fmt: skip
