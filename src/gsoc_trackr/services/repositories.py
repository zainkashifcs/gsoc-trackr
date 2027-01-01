"""Repositories: how newcomers fare, who reviews, what is open to take, and what the rules say."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import timedelta
from math import inf
from typing import Any

from gsoc_trackr.repo.capacity import AUTOMATION, Capacity, HeatCell, capacity, heat_row
from gsoc_trackr.repo.contact import contact_window
from gsoc_trackr.repo.facts import fetch_repositories, load_facts, store_facts
from gsoc_trackr.repo.github import Coverage, TooManyPullsError, collect_pulls, load_pulls, pulls_coverage
from gsoc_trackr.repo.gitlab import about, collect_requests
from gsoc_trackr.repo.issues import collect_issues, last_comment
from gsoc_trackr.repo.model import PullRequest
from gsoc_trackr.repo.names import elsewhere, repo_subject, split_name
from gsoc_trackr.repo.newcomers import NewcomerReport, as_merged, newcomer_report, put_in_by_hand
from gsoc_trackr.repo.opportunities import BEGINNER_WEIGHTS, DEFAULT_WEIGHTS, points, rank
from gsoc_trackr.repo.policy import NOT_JUDGED, TOPICS, conflicting_evidence, settle
from gsoc_trackr.repo.policy_sources import METHOD as POLICY_METHOD
from gsoc_trackr.repo.policy_sources import collect_policy, load_policy, policy_evidence
from gsoc_trackr.repo.signals import BASELINE_DAYS, RECENT_DAYS, Signal, compare
from gsoc_trackr.repo.window import IN_FULL, collect_window
from gsoc_trackr.services.belonging import Belonging, organisation_of, pages_about_gsoc
from gsoc_trackr.services.context import Trackr, TrackrError
from gsoc_trackr.services.organisations import NEXT_YEAR, OrgCard
from gsoc_trackr.sources.programme import milestones
from gsoc_trackr.timeutil import FORMAT, parse_utc

HOUR = 3600
_REASONS = re.compile(r"\b(?:motivation|background|introduction|rationale|preamble|why)\b", re.I)
WINDOW_DAYS = 180
CAPACITY_DAYS = 90
# Pull requests looked through in one repository. Few have more in the window, and those take about two minutes.
AT_MOST = 5000
# The heat map needs to know who merged and answered over the whole half-year, not only lately.
DEEP = 2000
_ON_MERGES = ("merged", "closed_unmerged", "people_merging", "effective_people_merging", "share_of_top_merger",
              "merged_by_automation")  # fmt: skip
# An update that changed more than this is not cheaper than reading the window again.
UPDATE_PAGES = 20


def _days_before(moment: str, days: float) -> str:
    return (parse_utc(moment) - timedelta(days=days)).strftime(FORMAT)


def _age_hours(trackr: Trackr, moment: str) -> float:
    return (parse_utc(trackr.now) - parse_utc(moment)).total_seconds() / 3600


def refresh_facts(trackr: Trackr, repos: Iterable[str], *, max_age_hours: float = 24) -> None:
    stale = [
        r for r in repos
        if (known := load_facts(trackr.view, r)) is None or _age_hours(trackr, known[2]) > max_age_hours
    ]  # fmt: skip
    if stale:
        trackr.need_token("Reading repositories")
        found = fetch_repositories(trackr.client, stale, max_age=max_age_hours * HOUR)
        gone = sorted(name for name, facts in found.items() if facts is None)
        if gone:
            raise TrackrError(f"GitHub shows no public repository called {', '.join(gone)}.")
        store_facts(trackr.store, found.values(), observed_at=trackr.now, asked=found)


def present_name(trackr: Trackr, repo: str) -> str:
    """The name of today, if the repository was read under an earlier one. Measurements are stored under it."""
    known = None if elsewhere(repo) else load_facts(trackr.view, repo)
    return known[0].name if known else repo


def refresh_pulls(
    trackr: Trackr,
    repo: str,
    *,
    since: str,
    label: str | None = None,
    max_age_hours: float = 6,
    at_most: int | None = None,
    in_full: int = IN_FULL,
) -> None:
    """Read the window once. Later only what changed since the last reading.

    With ``at_most`` only the newest ``in_full`` pull requests and newcomers' first ones are read in full, and
    the window begins later than ``since`` if there are more than ``at_most``. Without it, everything is.
    """
    covered = pulls_coverage(trackr.view, repo, label)
    if elsewhere(repo):
        # Read without a login, and always the whole window, because old requests change too.
        if not covered or covered.since > since or _age_hours(trackr, covered.read_at) > max_age_hours:
            collect_requests(trackr.client, trackr.store, repo, since=since, label=label, max_age=0)
        return
    split_name(repo)
    reaches = covered is not None and covered.since <= since
    enough = reaches or (covered is not None and at_most and (covered.looked_through or 0) >= at_most)
    deep = covered is not None and (
        covered.in_full is None or covered.in_full >= (in_full if at_most else inf)
    )
    if enough and deep and _age_hours(trackr, covered.read_at) <= max_age_hours:
        return
    trackr.need_token("Reading pull requests")
    if reaches and deep and _updated(trackr, repo, covered, label, UPDATE_PAGES if at_most else None):
        return
    options = {"since": since, "label": label, "max_age": max_age_hours * HOUR}
    if at_most:
        collect_window(trackr.client, trackr.store, repo, at_most=at_most, in_full=in_full, **options)
    else:
        collect_pulls(trackr.client, trackr.store, repo, **options)


def _updated(trackr: Trackr, repo: str, covered: Coverage, label: str | None, pages: int | None) -> bool:
    """Read what changed since the last reading. False if that is more than ``pages``."""
    options = {"since": _days_before(covered.read_at, 1 / 24), "label": label, "max_age": 0}
    try:
        # The second pass finds nothing new. It records that the window itself is as fresh as the update.
        for order in ("UPDATED_AT", "CREATED_AT"):
            limit = {"max_pages": pages} if pages else {}
            collect_pulls(trackr.client, trackr.store, repo, order=order, update=True, **options, **limit)
    except TooManyPullsError:
        if pages is None:
            raise
        return False
    return True


def _known_pulls(
    trackr: Trackr, repo: str, label: str | None = None
) -> tuple[Coverage, list[PullRequest], list[PullRequest], dict[int, int]]:
    """The window, the pull requests in it, those from the part read in full, and the evidence for each."""
    covered = pulls_coverage(trackr.view, repo, label)
    pulls, rows = load_pulls(trackr.view, repo, label=label)
    # Earlier readings may have left others, in the state they had then.
    window = [p for p in pulls if p.created_at >= covered.since]
    return covered, window, [p for p in window if p.created_at >= covered.in_full_since], rows


def _curve(report: NewcomerReport, name: str, hours: float) -> dict[str, float] | None:
    found = getattr(report, name).by(hours)
    return (
        None
        if found is None
        else dict(zip(("estimate", "low", "high"), (round(x, 3) for x in found), strict=True))
    )


def _newcomers(report: NewcomerReport) -> dict[str, Any]:
    answered, merged = report.answer_curve.median(), report.merge_curve.median()
    return {
        "first_pull_requests": report.opened,
        "merged": report.merged,
        "closed_unmerged": report.closed_unmerged,
        "still_open": report.still_open,
        "answered_by_maintainer": report.answered_by_maintainer,
        "now_staff": report.now_staff,
        "bots_left_out": report.excluded_bots,
        "not_checked": report.unchecked,
        "answered_within_7_days": _curve(report, "answer_curve", 7 * 24),
        "merged_within_30_days": _curve(report, "merge_curve", 30 * 24),
        "median_days_to_answer": None if answered is None else round(answered / 24, 1),
        "median_days_to_merge": None if merged is None else round(merged / 24, 1),
    }


def _identity(trackr: Trackr, repo: str) -> tuple[str, str | None, str, int, list[int]]:
    """Name, default branch, address of the pull request list, number open now, and the evidence for it."""
    if server := elsewhere(repo):
        facts = about(trackr.client, repo)
        name = f"{server[0]}/{facts['fullPath']}"
        return name, None, f"https://{name}/-/merge_requests", facts["openMergeRequestsCount"], []
    refresh_facts(trackr, [repo])
    facts, facts_id, _ = load_facts(trackr.view, repo)
    return facts.name, facts.branch, f"https://github.com/{facts.name}/pulls", facts.open_pulls, [facts_id]


_SIGNAL_NAMES = {
    "answered": "newcomers answered",
    "merged": "newcomers merged",
    "closed_unmerged_24h": "newcomers rapid unmerged closures",
}


def changes(signals: Iterable[Signal]) -> list[dict[str, Any]]:
    """Alerts as plain rows. ``worse`` is what later decisions rest on, never the wording."""
    return [
        {
            "what": f"{_SIGNAL_NAMES.get(s.measure, f'newcomers {s.measure}')} {s.direction}",
            "worse": (s.direction == "rose") if s.measure == "closed_unmerged_24h" else (s.direction == "fell"),
            "severity": s.severity,
            "kind": s.kind,
            "since": s.recent_from[:10],
            "seen": s.observed,
            "expected": round(s.expected, 1),
            "chance": round(s.chance, 5),
            "recent": s.recent,
        }
        for s in signals
    ]


def _short_note(repo: str, covered: Coverage, compared: bool) -> str:
    reach = (parse_utc(covered.read_at) - parse_utc(covered.since)).days
    return (
        f"This repository is very busy. Its newest {covered.looked_through} pull requests were looked through,"
        f" which reach back {reach} days"
        + ("" if compared else f". A check for changes needs {RECENT_DAYS + BASELINE_DAYS}")
        + f". `gsoc-trackr repo {repo} --at-most NUMBER` goes further back, `--label NAME` reads one part."
    )


def _by_hand_note(by_hand: int) -> str:
    return (
        f"Changes are put in by hand here and hardly ever merged on GitHub. {by_hand} first pull requests were closed"
        " although their authors have commits in the project today, so they count as merged. Who puts changes in"
        " cannot be read from pull requests."
    )


def health(
    trackr: Trackr,
    repo: str,
    *,
    days: int = WINDOW_DAYS,
    label: str | None = None,
    at_most: int = AT_MOST,
    in_full: int = IN_FULL,
) -> dict[str, Any]:
    """Newcomer outcomes, review capacity and recent changes for one repository."""
    needed = RECENT_DAYS + BASELINE_DAYS
    # GitHub's search knows a repository by its present name only.
    repo, branch, address, open_now, inputs = _identity(trackr, repo)
    start = _days_before(trackr.now, max(days, needed))
    refresh_pulls(trackr, repo, since=start, label=label, at_most=at_most, in_full=in_full)
    covered, pulls, in_full, rows = _known_pulls(trackr, repo, label)
    read_at = covered.read_at
    since = max(_days_before(read_at, days), covered.since)
    compared = covered.looked_through is None or covered.since <= _days_before(read_at, needed)
    by_hand = put_in_by_hand(pulls)
    pulls = as_merged(pulls, by_hand)
    report = newcomer_report(pulls, since=since, until=read_at, seen_at=read_at)
    busy_since = max(_days_before(read_at, CAPACITY_DAYS), covered.in_full_since)
    load = capacity(in_full, since=busy_since, until=read_at)
    inputs = [*inputs, *covered.evidence, *(rows[n] for n in report.numbers)]
    # Bots are only listed in the older part, so their number is known if everything was read in full.
    newcomers = _newcomers(report) | ({} if covered.in_full_since <= since else {"bots_left_out": None})
    newcomers["merged_by_hand"] = (taken := len(by_hand & set(report.numbers)))
    notes = [_by_hand_note(taken)] if taken else []
    if covered.looked_through is not None:
        notes.append(_short_note(repo, covered, compared))
    if label is None and days == WINDOW_DAYS:
        # A dated snapshot, so later readings can be compared with it.
        trackr.store.add_derived(
            subject=repo_subject(repo),
            predicate="health",
            value={"since": since[:10], **newcomers},
            inputs=inputs,
            method="newcomers/1",
        )
    return {
        "repository": repo,
        "default_branch": branch,
        "label": label,
        "window": [since[:10], read_at[:10]],
        "read_at": read_at,
        "newcomers": newcomers,
        "capacity": _capacity(load, open_now if label is None else load.open_now, by_hand=bool(by_hand)),
        "changes": changes(compare(pulls, read_at)) if compared else [],
        "changes_checked": compared,
        "note": " ".join(notes) or None,
        "source": address,
        "evidence": inputs,
    }


def _capacity(load: Capacity, open_now: int, *, by_hand: bool) -> dict[str, Any]:
    """Load and people. What rests on merges is not known where changes are put in by hand."""
    found = {
        "since": load.since[:10],
        "opened": load.opened,
        "merged": load.merged,
        "closed_unmerged": load.closed_unmerged,
        "open_now": open_now,
        "people_merging": sum(name != AUTOMATION for name, _ in load.mergers),
        "effective_people_merging": _round(load.effective_mergers),
        "share_of_top_merger": _round(load.top_merger_share, 2),
        "people_answering": len(load.responders),
        "newcomers_per_person_answering": _round(load.newcomers_per_responder),
        "merged_by_automation": dict(load.mergers).get(AUTOMATION, 0),
    }
    return found | dict.fromkeys(_ON_MERGES) if by_hand else found


def _round(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


def policy(
    trackr: Trackr,
    repo: str,
    *,
    pages: Iterable[str] = (),
    card: OrgCard | None = None,
    refresh: bool = False,
) -> dict[str, Any]:
    """What a project says about AI use and early contact, in its own words.

    The pages about GSoC of the organisation behind it are read as well. It is looked up unless ``card`` names it.
    """
    if not elsewhere(repo):
        split_name(repo)
    behind = Belonging(card, "") if card else organisation_of(trackr, repo)
    pages = tuple(dict.fromkeys([*pages, *(pages_about_gsoc(trackr, behind.card) if behind else ())]))
    known = trackr.view.select("policy_read", repo_subject(repo))
    fresh = (
        known
        and known[-1].method == POLICY_METHOD
        and _age_hours(trackr, known[-1].observed_at) < 24
        and set(pages) <= {*known[-1].value["urls"], *known[-1].value["asked"]}
    )
    if refresh or not fresh:
        home = behind.card.website if behind else None
        collect_policy(
            trackr.client, trackr.store, repo, pages=pages, home=home,
            organisation=behind.card.name if behind else None, max_age=0,
        )
    rows = _rules_before_reasons(load_policy(trackr.view, repo))
    readings = trackr.view.select("policy_read", repo_subject(repo))
    reading = readings[-1].value if readings else {}
    stale_set = set(reading.get("stale_urls") or reading.get("silent") or ())
    order = ("banned", "restricted", "required", "recommended", "allowed", "optional", "uncertain", "mentioned")
    labels = settle(rows)
    conflicts = conflicting_evidence(rows)
    topics = {}
    organisation = behind.card.name if behind else None
    top_uncertainties: list[str] = []
    if stale_set:
        top_uncertainties.append("One or more cached policy sources could not be revalidated.")
    for topic in TOPICS:
        # Evidence is stored in the order of reading: the project's own files first, then newer threads before older.
        about = sorted((r for r in rows if r["topic"] == topic), key=lambda r: r["evidence"])
        chosen = _varied(sorted(about, key=lambda r: (order.index(r["stance"]), _is_fragment(r["quote"]))))
        quotes = [_policy_quote(r, organisation) for r in chosen[:4]]
        if topic == "early_contact":
            quotes = [{**q, "window": _window(trackr, q["quote"], q["programme_year"])} for q in quotes]
        disputed = conflicts.get(topic, [])
        stance = labels[topic]
        has_stale_quote = any(
            q["url"] in stale_set or "could not be revalidated" in str(q.get("uncertainty") or "").lower()
            for q in quotes
        )
        if has_stale_quote and stance in {"allowed", "optional", "recommended"}:
            stance = "uncertain"
        score = max((q["confidence"] for q in quotes if q["stance"] == stance), default=0.0)
        if disputed or has_stale_quote:
            score = min(score, 0.65) if score else 0.65
        uncertainty = None
        experimental = topic == "early_contact"
        if experimental and stance in {"allowed", "optional", "recommended", "mentioned", "uncertain"}:
            # Never emit actionable permission from experimental early-contact extraction.
            stance = NOT_JUDGED
            score = min(score, 0.5) if score else 0.0
            uncertainty = (
                "Experimental topic: do not treat as permission to contact mentors; "
                "read the exact quotation and source link directly."
            )
        elif has_stale_quote:
            uncertainty = "The source could not be revalidated."
        elif disputed:
            uncertainty = "The quoted rules give different directions on this topic."
        elif score < 0.8:
            uncertainty = next((q["uncertainty"] for q in quotes if q["uncertainty"]), "No direct rule was found.")
        if has_stale_quote and uncertainty and uncertainty not in top_uncertainties:
            top_uncertainties.append(uncertainty)
        topics[topic] = {
            "stance": stance,
            "experimental": experimental,
            "quotes": quotes,
            "confidence": "high" if score >= 0.8 else "medium" if score >= 0.6 else "low",
            "confidence_score": score,
            "uncertainty": uncertainty,
            "conflicting_evidence": [_policy_quote(r, organisation) for r in disputed],
        }
    return {
        "repository": repo,
        "organisation": behind and {"id": behind.card.id, "name": behind.card.name, "why": behind.why},
        "topics": topics,
        "uncertainty": " ".join(top_uncertainties) if top_uncertainties else None,
        "text_aimed_at_ai_agents": [
            {**_policy_quote(r, organisation), "hidden": r["hidden"]}
            for r in rows
            if r["topic"] == "agent_trap"
        ],
        "pages_read": reading.get("urls", []),
        "without_an_answer": reading.get("silent", []),
        "freshness": reading.get("freshness"),
        "changed_urls": reading.get("changed_urls", []),
        "unchanged_urls": reading.get("unchanged_urls", []),
        "added_urls": reading.get("added_urls", []),
        "removed_urls": reading.get("removed_urls", []),
        "stale_urls": reading.get("stale_urls", []),
        "explicit_policy_changes": reading.get("explicit_policy_changes", []),
        "programme_wide": programme_rules(trackr),
        "note": "'Not stated' means the reader found no rule on that topic in the documents it could read.",
    }


def _rules_before_reasons(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Without what a page says under a heading such as "Motivation", if it has a rule on the topic elsewhere."""
    rows = list(rows)
    settled = {(r["topic"], r["url"]) for r in rows if not _REASONS.search(r["heading"])}
    return [r for r in rows if (r["topic"], r["url"]) not in settled or not _REASONS.search(r["heading"])]


def _window(trackr: Trackr, quote: str, programme_year: int | None = None) -> dict[str, str | None] | None:
    """The first and the last day on which the organisation may be written to, if the sentence gives them."""
    year = programme_year or NEXT_YEAR
    official = {m["at"][:10] for m in milestones(trackr.view, year)}
    found = contact_window(quote, year, official, known_year=programme_year is not None)
    return found and {
        "from": found.start and found.start.isoformat(),
        "to": found.end and found.end.isoformat(),
    }


def _is_fragment(quote: str) -> bool:
    """Whether it says little by itself, such as "Not allowed:" above a list. Such ones are shown last."""
    return quote.rstrip("*_ ").endswith(":") or len(quote.split()) < 5


def _heading(text: str) -> str:
    """A heading without its markup. It shows whether a sentence belongs to one project of a long page."""
    return re.sub(r"\[([^\]]*)\]\([^)]*\)|[\uf0c1¶*`]", r"\1", text).strip(" :#_")


def _policy_quote(row: Mapping[str, Any], organisation: str | None = None) -> dict[str, Any]:
    keys = (
        "stance", "quote", "url", "permalink", "retrieved_at", "repository", "programme_year",
        "confidence", "uncertainty", "conflicts", "dated_by", "evidence",
    )
    return {
        **{key: row[key] for key in keys},
        "organisation": organisation or row["organisation"],
        "under": _heading(row.get("heading", "")),
        "since": row["since"][:10],
    }


def _varied(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each quotation once, and the first of every stance before the second of any."""
    first = {row["quote"]: row for row in reversed(rows)}
    turn: Counter[str] = Counter()
    placed = []
    for row in rows:
        if first[row["quote"]] is row:
            placed.append((turn[row["stance"]], row))
            turn[row["stance"]] += 1
    return [row for _, row in sorted(placed, key=lambda p: p[0])]


def programme_rules(trackr: Trackr) -> list[dict[str, Any]]:
    """What Google itself says about AI, which applies on top of each organisation's rules."""
    rows = trackr.view.select("policy", "programme:gsoc")
    # Each page is read at its own moment, so "newest" is decided page by page.
    newest: dict[str, str] = {}
    for r in rows:
        newest[r.value["url"]] = max(r.observed_at, newest.get(r.value["url"], ""))
    return [
        {"topic": r.value["topic"], **_policy_quote(policy_evidence(r))}
        for r in rows
        if r.observed_at == newest[r.value["url"]]
    ]


def opportunities(
    trackr: Trackr,
    repo: str,
    *,
    interests: str = "",
    limit: int = 10,
    kind: str = "any",
    experience: str | None = None,
    scan: int = 200,
    weights: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Open issues that nobody has, ranked by engineering substance, or for a beginner by how clear they are."""
    weights = weights or (BEGINNER_WEIGHTS if experience == "beginner" else DEFAULT_WEIGHTS)
    if server := elsewhere(repo):
        raise TrackrError(
            f"Issues are ranked for GitHub only. Try `gsoc-trackr talk https://{'/'.join(server)}`."
        )
    trackr.need_token("Reading issues")
    current = collect_issues(trackr.client, trackr.store, repo, limit=scan)
    newest = max((read for _, _, read in current), default=trackr.now)
    ranked = rank(current, trackr.now, interests=interests, weights=weights)
    states = Counter(o.availability.state for o in rank(current, trackr.now, include_taken=True))
    chosen = [o for o in ranked if kind in ("any", o.kind)]
    return {
        "repository": repo,
        "read_at": newest,
        "scanned": len(current),
        "older_left_out": len(current) >= scan,
        "assigned": sum(bool(issue.assignees) for issue, _, _ in current),
        "availability": dict(states),
        "issues": [
            {
                "number": o.issue.number,
                "title": o.issue.title,
                "url": o.issue.url,
                "score": round(o.score, 2),
                "kind": o.kind,
                "availability": o.availability.state,
                "reasons": list(o.availability.reasons),
                "notes": list(o.availability.notes),
                "last_comment": last_comment(o.issue),
                **dict(zip(("strong_points", "weak_points"), points(o.parts, weights), strict=True)),
                "labels": list(o.issue.labels[:6]),
                "updated": o.issue.updated_at[:10],
                "evidence": o.evidence_id,
            }
            for o in chosen[:limit]
        ],
        "note": "Read the whole thread before you start, and look whether the problem still exists. What was said on a"
        " mailing list or in a chat is not visible here.",
    }


def heatmap(trackr: Trackr, repos: Iterable[str], *, periods: int = 6) -> dict[str, Any]:
    """Newcomers per active maintainer, four weeks at a time, for several repositories."""
    rows = []
    for repo in repos:
        start = _days_before(trackr.now, 28 * periods + 60)
        refresh_pulls(trackr, repo, since=start, at_most=AT_MOST, in_full=DEEP)
        covered, pulls, _, _ = _known_pulls(trackr, repo)
        cells = heat_row(pulls, until=covered.read_at, periods=periods)
        rows.append({"repository": repo, "periods": [_period(c, covered) for c in cells]})
    note = "Pressure is newcomers per maintainer who merged or answered in that period."
    if any(p["maintainers"] is None for r in rows for p in r["periods"]):
        note += (
            " A question mark means not known: in a busy repository only the newest pull requests and those of"
            " newcomers are read in full. A dash means that the reading did not go back that far."
        )
    return {"rows": rows, "note": note}


def _period(cell: HeatCell, covered: Coverage) -> dict[str, Any]:
    newcomers = {"newcomers": cell.newcomers, "waiting": cell.waiting}
    people = {"maintainers": cell.maintainers_active, "pressure": _round(cell.pressure)}
    return {
        "from": cell.start[:10],
        **(newcomers if cell.start >= covered.since else dict.fromkeys(newcomers)),
        **(people if cell.start >= covered.in_full_since else dict.fromkeys(people)),
    }
