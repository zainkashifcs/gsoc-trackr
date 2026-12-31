"""Match a contributor to organisations, and build one evidence-backed recommendation."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Mapping
from contextlib import closing
from typing import Any

from gsoc_trackr.forecast.history import read_history
from gsoc_trackr.forecast.record import alike
from gsoc_trackr.net import FetchError
from gsoc_trackr.net.client import OutOfTimeError
from gsoc_trackr.net.together import as_they_finish, side_by_side
from gsoc_trackr.repo.facts import repo_in_link
from gsoc_trackr.repo.github import PAGE_SIZE, TooManyPullsError
from gsoc_trackr.repo.gitlab import facts_of
from gsoc_trackr.repo.names import is_paperwork
from gsoc_trackr.repo.passages import markdown_passages
from gsoc_trackr.repo.policy import TOPICS as POLICY_TOPICS
from gsoc_trackr.repo.policy import read_policy, settle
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
from gsoc_trackr.strategy.choosing import Choice, Option, choose
from gsoc_trackr.strategy.matching import Candidate, Match, PastProject, match, recent, weighted_mean
from gsoc_trackr.strategy.profile import Profile, load_profile, profile_from_inline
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
_RAW_POLICY_PATHS = ("AI_POLICY.md", "AI-GUIDELINES.md", "CONTRIBUTING.md", ".github/CONTRIBUTING.md")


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
) -> Profile:
    inline = (interests, languages, experience, hours, hours_now, size, country, uses_ai)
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


def _all_past_projects(trackr: Trackr) -> dict[str, list[PastProject]]:
    """Load all archived projects in one bulk query grouped by organisation subject."""
    by_org: dict[str, list[PastProject]] = {}
    for r in trackr.view.select("project", prefix="org:"):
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


def ranked(
    trackr: Trackr, profile: Profile, *, measured: bool = True
) -> tuple[list[Match], dict[str, OrgCard]]:
    """Organisations by fit. ``measured`` says whether stored measurements of their repositories count."""
    cards = cards_of(trackr)
    chances = forecast_run(trackr)["chances"]
    projects_by_org = _all_past_projects(trackr)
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
                projects=recent(projects_by_org.get(org, ()), LAST_ARCHIVED_YEAR),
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
    )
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


def _prerequisites_of(card: OrgCard, row: Mapping[str, Any]) -> list[str]:
    """Key technical prerequisites derived from the organisation's tags and repository language."""
    items: list[str] = []
    for tag in (*row.get("shared_languages", ()), *card.tech_tags[:6]):
        cleaned = str(tag).strip()
        if cleaned and cleaned.lower() not in {x.lower() for x in items}:
            items.append(cleaned)
    return items[:6]


def _next_step_of(row: Mapping[str, Any], *, fast: bool) -> str:
    if policy := row.get("policy"):
        for quote in policy.get("topics", {}).get("early_contact", {}).get("quotes", ()):
            if window := quote.get("window"):
                if window.get("from") and window.get("to"):
                    return f"Contact mentors between {window['from']} and {window['to']} (see policy URL)"
                if window.get("from"):
                    return f"Wait until {window['from']} before first contact with mentors"
    if repo := row.get("repository"):
        if fast:
            return f"Read {row.get('ideas_url') or 'the ideas page'}, then run `gsoc-trackr policy {repo}`"
        return f"Read the issue thread and ideas page, then run `gsoc-trackr path {repo}`"
    return f"Review past projects with `gsoc-trackr org {row['id']}`"


def _fast_github_repo(trackr: Trackr, card: OrgCard) -> tuple[str | None, list[str]]:
    """Pick the strongest official GitHub repository from archived URLs without GraphQL.

    Prefers repositories under the organisation's own GitHub account (from ideas/website URLs or the
    dominant owner across archived projects) and avoids paperwork repos and one-off personal forks.
    """
    counts: Counter[str] = Counter()
    owners: Counter[str] = Counter()
    for project in past_projects(trackr, card):
        if repo := repo_in_link(project.code_url):
            low = repo.lower()
            if is_paperwork(low):
                continue
            counts[low] += 1
            owners[low.split("/", 1)[0]] += 1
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
    ranked_repos = sorted(
        counts,
        key=lambda r: (
            r.split("/", 1)[0] not in known_owners,
            r.split("/", 1)[0] not in dominant,
            -counts[r],
            r,
        ),
    )
    # Do not present a single-use personal fork as the official repository if no org owner is known.
    best = ranked_repos[0]
    if best.split("/", 1)[0] not in dominant and counts[best] < 2:
        return None, []
    return best, ranked_repos[1:4]


def _fast_policy(trackr: Trackr, repo: str, until: float) -> dict[str, Any] | None:
    """Zero-API-quota parallel raw GitHub read of top policy documents (CONTRIBUTING / AI_POLICY)."""
    base = f"https://raw.githubusercontent.com/{repo}/HEAD"
    blob = f"https://github.com/{repo}/blob/HEAD"
    pages_read: list[str] = []
    rows: list[dict[str, Any]] = []
    client = trackr.client.until(until)

    def fetch_one(path: str) -> tuple[str, Any | None]:
        try:
            reply = client.get(f"{base}/{path}", max_age=86400, ok=(200, 404))
            return path, reply if reply.status == 200 and reply.body else None
        except _FAILURES:
            return path, None

    for path, reply in side_by_side(fetch_one, _RAW_POLICY_PATHS, workers=4):
        if reply is None:
            continue
        url = f"{blob}/{path}"
        pages_read.append(url)
        for f in read_policy(markdown_passages(reply.text)):
            if (
                f.topic in ("early_contact", "entry_task")
                and "gsoc" not in path.lower()
                and not any(
                    word in f"{f.heading} {f.quote}".lower()
                    for word in ("gsoc", "summer of code", "mentor", "proposal", "applicant")
                )
            ):
                continue
            rows.append(
                {
                    "topic": f.topic,
                    "stance": f.stance,
                    "quote": f.quote,
                    "url": url,
                    "permalink": f"{url}#L{f.line}",
                    "under": f.heading,
                    "since": reply.fetched_at[:10],
                    "retrieved_at": reply.fetched_at,
                }
            )
    if not pages_read:
        return None
    settled = settle(rows)
    topics: dict[str, dict[str, Any]] = {}
    for t in POLICY_TOPICS:
        stance = settled[t]
        experimental = t == "early_contact"
        if experimental and stance in {"allowed", "optional", "recommended", "mentioned", "uncertain"}:
            stance = "not judged"
        topics[t] = {
            "stance": stance,
            "experimental": experimental,
            "quotes": [
                {k: r[k] for k in ("quote", "url", "permalink", "under", "since", "retrieved_at")}
                for r in rows
                if r["topic"] == t
            ][:2],
        }
    return {"topics": topics, "pages_read": pages_read}


def _fast_issues(trackr: Trackr, repo: str, profile: Profile, until: float) -> tuple[dict[str, Any] | None, str | None]:
    """Lightweight unauthenticated GitHub REST issue list; explicitly marked unverified for comment claims."""
    url = f"https://api.github.com/repos/{repo}/issues?state=open&per_page=12&sort=updated"
    try:
        reply = trackr.client.until(until).get(
            url, accept="application/vnd.github+json", max_age=3600, ok=(200, 403, 404, 429)
        )
    except _FAILURES as error:
        return None, str(error)
    if reply.status in (403, 429):
        return None, "GitHub anonymous API limit reached; retry later or set a read-only GSOC_TRACKR_GITHUB_TOKEN"
    if reply.status != 200:
        return None, None
    payload = reply.json()
    if not isinstance(payload, list):
        return None, None
    items = [
        item for item in payload
        if isinstance(item, dict) and "pull_request" not in item and item.get("number") is not None
    ]
    wanted = set(words(profile.interests))
    scored = []
    for item in items:
        if item.get("assignee") or item.get("assignees") or item.get("locked"):
            continue
        title = str(item.get("title") or "")
        labels = [str(lbl.get("name", "")) for lbl in item.get("labels") or [] if isinstance(lbl, dict)]
        overlap = len(wanted & set(words(f"{title} {' '.join(labels)}"))) if wanted else 0
        scored.append((overlap, str(item.get("updated_at") or ""), item, labels))
    scored.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
    issues = []
    for _, _, item, labels in scored[:2]:
        try:
            number = int(item["number"])
        except (TypeError, ValueError):
            continue
        issues.append(
            {
                "number": number,
                "title": str(item.get("title") or ""),
                "url": str(item.get("html_url") or f"https://github.com/{repo}/issues/{number}"),
                "availability": "unverified",
                "availability_verified": False,
                "reasons": [
                    "open and unassigned on GitHub REST; comment thread not scanned (add a read-only token for --deep verification)"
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
            "assigned": sum(bool(item.get("assignee") or item.get("assignees")) for item in items),
            "availability_verified": False,
            "issues": issues,
        },
        None,
    )


def _fast_investigate(trackr: Trackr, m: Match, card: OrgCard, profile: Profile, until: float) -> dict[str, Any]:
    """Fast tokenless investigation (<15s total) with explicit uncertainty and unverified issue markers."""
    row = _before_measuring(m, card)
    row["prerequisites"] = _prerequisites_of(card, row)
    repo, others = _fast_github_repo(trackr, card)
    if not repo:
        row["problems"] = [
            "No GitHub repository linked in archived projects. Check the organisation's ideas page."
        ]
        return row
    row |= {
        "repository": repo,
        "repository_why": ["most linked in archived GSoC projects"],
        "repository_against": [],
        "repository_alive": 1.0,
        "other_repositories": others[:3],
    }
    # Leave a small safety margin before the outer deadline so the populated row always returns cleanly.
    inner_until = max(time.monotonic() + 0.5, until - 1.5)
    try:
        if pol := _fast_policy(trackr, repo, inner_until):
            row["policy"] = pol
    except _FAILURES as error:
        row["problems"].append(f"policy: {error}")
    try:
        iss, issue_warn = _fast_issues(trackr, repo, profile, inner_until)
        if iss:
            row["issues"] = iss
        elif issue_warn:
            row["problems"].append(f"issues: {issue_warn}")
    except _FAILURES as error:
        row["problems"].append(f"issues: {error}")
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
    fast: bool = False,
    deep: bool = False,
    limit: int = 3,
    look_at: int = 5,
    seconds: float = SECONDS,
) -> dict[str, Any]:
    """Recommend suitable GSoC organisations with evidence, policy rules, prerequisites and next steps.

    Works out of the box without a GitHub token in fast mode (<15s target), or runs full GitHub GraphQL
    newcomer-cohort and issue-thread verification when a read-only token is configured (or with ``deep=True``).
    """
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
    )
    if fast and deep:
        raise TrackrError("Choose either --fast or --deep, not both.")
    # Inline --interests quickstart defaults to fast mode even if a token is exported;
    # deep GraphQL investigation is explicitly opt-in via --deep (or legacy profile-file runs with a token).
    use_deep = bool(deep) or (not fast and profile is not None and trackr.has_token)
    if deep and not trackr.has_token:
        trackr.need_token("Deep repository measurement")
    budget = seconds if use_deep else (FAST_SECONDS if seconds == SECONDS else seconds)
    if budget < 0:
        raise TrackrError("--seconds must not be negative.")
    # Without earlier measurements. A second run would otherwise leave out what the first one measured.
    found, cards = ranked(trackr, who, measured=False)
    record = alike(read_history(trackr.view))
    # Start the network budget after local ranking so slow cold SQLite scans do not starve network checks.
    until = time.monotonic() + budget
    if use_deep:
        rows, not_finished = _measured_in_time(
            trackr, found[: max(look_at, limit)], cards, who, title_uses(trackr), budget, until
        )
    else:
        rows, not_finished = _fast_in_time(trackr, found[: max(limit, 3)], cards, who, budget, until)
    rows = [
        {
            **row,
            "basis": basis_of(record.get(f"org:{row['id']}")),
            "prerequisites": row.get("prerequisites") or _prerequisites_of(cards[f"org:{row['id']}"], row),
        }
        for row in rows
    ]
    judged = [(row, *_final(row, who)) for row in rows]
    enriched = []
    for row, score, against in judged:
        uncertainty = list(against)
        if not use_deep:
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
                "availability_verified": use_deep and "issues" in row,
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
    coverage_note = (
        ""
        if use_deep
        else "Fast tokenless mode: skipped GraphQL newcomer cohort metrics and comment-thread claim checks."
        " Set GSOC_TRACKR_GITHUB_TOKEN (no scopes) and run with --deep for full verification."
    )
    return {
        "mode": "deep" if use_deep else "fast",
        "availability_verified": use_deep,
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
