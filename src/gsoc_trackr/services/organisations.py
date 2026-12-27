"""Organisations: who they are, their record, and what the forecast says about next year."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from gsoc_trackr.forecast.history import INCUMBENT, History, read_history, streak
from gsoc_trackr.forecast.models import MODELS, TRACKR, first_timer_count, retention_interval
from gsoc_trackr.forecast.record import Alike, alike, trial
from gsoc_trackr.forecast.themes import THEME_MODELS, read_themes
from gsoc_trackr.identity import canonical_name, slugify
from gsoc_trackr.services.coming import coming, coming_for
from gsoc_trackr.services.context import Trackr, TrackrError
from gsoc_trackr.sources.announcement import collect_announcement
from gsoc_trackr.sources.archive import archived_years, fetch_year, import_years, load_overrides
from gsoc_trackr.sources.calendar import LAST_ARCHIVED_YEAR
from gsoc_trackr.sources.programme import collect_programme
from gsoc_trackr.text import count, words

NEXT_YEAR = LAST_ARCHIVED_YEAR + 1
DEFAULT_MODEL = TRACKR
THEME_MODEL = "themes-v1"
ARCHIVE = "https://summerofcode.withgoogle.com/archive"
ARCHIVE_URL = ARCHIVE + "/{year}/organizations/{key}"
PROJECT_URL = ARCHIVE + "/{year}/projects/{key}"
FIRST_PAGES = 2016  # older years have no pages of their own on Google's site


class NoArchiveError(TrackrError):
    def __init__(self) -> None:
        super().__init__(
            "No programme data yet. Run `gsoc-trackr update` first (about one minute, no token)."
        )


@dataclass(frozen=True, slots=True)
class OrgCard:
    id: str
    name: str
    names: tuple[str, ...]
    years: tuple[int, ...]
    projects: dict[int, int]
    keys: dict[int, str]
    website: str | None
    ideas_url: str | None
    tech_tags: tuple[str, ...]
    topic_tags: tuple[str, ...]
    categories: tuple[str, ...]
    evidence: tuple[int, ...]


def update(trackr: Trackr, *, archive: bool = True, programme: bool = True) -> dict[str, Any]:
    """Fetch what is missing. Pages already read are answered from the cache or revalidated."""
    result: dict[str, Any] = {}
    if archive:
        before = trackr.store.count("evidence")
        years = [fetch_year(trackr.client, year) for year in archived_years()]
        import_years(trackr.store, years, load_overrides())
        cards = cards_of(trackr)
        result["archive"] = {
            "years": [years[0].year, years[-1].year],
            "organisations": len(cards),
            "projects": sum(sum(c.projects.values()) for c in cards.values()),
            "new_rows": trackr.store.count("evidence") - before,
        }
    if programme:
        result["programme"] = collect_programme(trackr.client, trackr.store)
        listed = collect_announcement(trackr.client, trackr.store, NEXT_YEAR)
        result["published_list"] = listed or f"not published yet for {NEXT_YEAR}"
    return result


def cards_of(trackr: Trackr) -> dict[str, OrgCard]:
    rows: dict[str, list] = {}
    for row in trackr.view.select("participated"):
        rows.setdefault(row.subject, []).append(row)
    if not rows:
        raise NoArchiveError
    counts: dict[str, dict[int, tuple[int, int]]] = {}
    for row in trackr.view.select("project_count"):
        counts.setdefault(row.subject, {})[row.value["year"]] = (row.value["count"], row.id)
    cards = {}
    for org, seen in rows.items():
        seen.sort(key=lambda r: r.value["year"])
        last = seen[-1].value
        projects = {year: n for year, (n, _) in sorted(counts.get(org, {}).items())}
        cards[org] = OrgCard(
            id=org.removeprefix("org:"),
            name=last["name"],
            names=tuple(dict.fromkeys(r.value["name"] for r in reversed(seen))),
            years=tuple(r.value["year"] for r in seen),
            projects=projects,
            keys={r.value["year"]: r.value["archive_key"] for r in seen},
            website=last["website"],
            ideas_url=last["ideas_url"],
            tech_tags=tuple(last["tech_tags"]),
            topic_tags=tuple(last["topic_tags"]),
            categories=tuple(last["categories"]),
            evidence=tuple(r.id for r in seen) + tuple(i for _, i in counts.get(org, {}).values()),
        )
    return cards


def find(trackr: Trackr, text: str) -> OrgCard:
    """One organisation by slug or by any name it has used. Says what is close if it is not clear."""
    cards = cards_of(trackr)
    wanted = text.strip().removeprefix("org:")
    if card := cards.get(f"org:{wanted.lower()}"):
        return card
    name = canonical_name(wanted)
    exact = [
        c for c in cards.values() if name in {canonical_name(n) for n in c.names} or wanted in c.keys.values()
    ]
    if len(exact) == 1:
        return exact[0]
    near = (
        exact
        or [c for c in cards.values() if any(f"-{slugify(wanted)}-" in f"-{slugify(n)}-" for n in c.names)]
        # "R project" is a single letter without the common words, and that stands in nearly every name.
        or [c for c in cards.values() if name and any(name in canonical_name(n) for n in c.names)]
    )
    if len(near) == 1:
        return near[0]
    near.sort(key=lambda c: (-c.years[-1], -len(c.years), c.name))
    if near:
        listed = "; ".join(f"{c.name} ({c.id})" for c in near[:8])
        raise TrackrError(f"{text!r} matches {len(near)} organisations: {listed}. Use the id in brackets.")
    raise TrackrError(
        f"No organisation called {text!r} took part between 2009 and {LAST_ARCHIVED_YEAR}."
        + _in_whose_titles(trackr, wanted, cards)
    )


def _in_whose_titles(trackr: Trackr, text: str, cards: Mapping[str, OrgCard]) -> str:
    """People say "HPX" and mean the organisation that runs it, whose name is another."""
    phrase = " ".join(words(text))
    titles = (
        (r.subject, " ".join(words(r.value["title"]))) for r in trackr.view.select("project", prefix="org:")
    )
    uses = Counter(org for org, title in titles if phrase and f" {phrase} " in f" {title} ")
    [(org, number)] = uses.most_common(1) or [("", 0)]
    if number < 3 or 2 * number <= uses.total():
        return ""
    return f" It stands in {number} project titles of {cards[org].name}. Use {cards[org].id}."


def archive_page(card: OrgCard) -> str | None:
    """The public page of an organisation's latest year in Google's archive."""
    last = card.years[-1]
    return ARCHIVE_URL.format(year=last, key=card.keys[last]) if last >= FIRST_PAGES else None


def project_page(year: int, key: str) -> str | None:
    return PROJECT_URL.format(year=year, key=key) if year >= FIRST_PAGES else None


def _digest(history: History, target: int, model: str) -> str:
    body = [[o.org, list(o.years), sorted(o.projects.items())] for o in history.orgs]
    return hashlib.sha256(json.dumps([model, target, body]).encode()).hexdigest()


def forecast_run(trackr: Trackr, target: int = NEXT_YEAR, model: str = DEFAULT_MODEL) -> dict[str, Any]:
    """The forecast for every known organisation. Computed once for each state of the archive."""
    if target != NEXT_YEAR:
        raise TrackrError(f"The archive ends in {LAST_ARCHIVED_YEAR}, so only {NEXT_YEAR} can be forecast.")
    if not trackr.view.subjects("participated"):
        raise NoArchiveError
    history = read_history(trackr.view)
    digest = _digest(history, target, model)
    subject = f"forecast:{model}:{target}"
    for row in trackr.view.select("forecast", subject):
        if row.value["history_sha256"] == digest:
            return {**row.value, "evidence": row.id}
    made = MODELS[model](history, target)
    value = {
        "model": model,
        "target_year": target,
        "history_sha256": digest,
        "chances": {
            f.org: [round(f.probability, 4), round(f.low, 4), round(f.high, 4), f.stratum]
            for f in made.forecasts
        },
        "first_timers": [round(x, 1) for x in first_timer_count(history)],
        "retention": [round(x, 3) for x in retention_interval(history, made)]
        if model == DEFAULT_MODEL
        else None,
    }
    inputs = [i for o in history.orgs for i in o.evidence_ids]
    evidence = trackr.store.add_derived(
        subject=subject, predicate="forecast", value=value, inputs=inputs, method=f"{model}/1"
    )
    return {**json.loads(json.dumps(value)), "evidence": evidence}


def _why(card: OrgCard) -> str:
    run = streak(card.years, card.years[-1])
    last = card.years[-1]
    parts = [f"{count(len(card.years), 'year')} since {card.years[0]}"]
    if last == LAST_ARCHIVED_YEAR:
        parts.append(
            f"{run} in a row"
            if run > 1
            else "not in the year before"
            if len(card.years) > 1
            else "first year"
        )
    else:
        parts.append(f"last in {last}")
    if last in card.projects:
        parts.append(f"{count(card.projects[last], 'project')} in {last}")
    return ", ".join(parts)


def basis_of(cases: Alike | None) -> dict[str, Any] | None:
    """How many organisations with a similar record came back, as plain fields."""
    return cases and {
        "record": cases.record,
        "cases": cases.cases,
        "returned": cases.returned,
        "share": round(cases.returned / cases.cases, 3),
    }


def trial_of(chances: Iterable[float]) -> list[dict[str, Any]]:
    """How forecasts like these did in the backtest, highest first."""
    rows = sorted({trial(p) for p in chances}, reverse=True)
    return [{"from": a, "to": b, "forecasts": n, "came_true": share} for a, b, n, share in rows]


def _entry(card: OrgCard, chances: dict[str, list], record: dict[str, Alike]) -> dict[str, Any]:
    p, low, high, stratum = chances[f"org:{card.id}"]
    return {
        "id": card.id,
        "name": card.name,
        "probability": p,
        "low": low,
        "high": high,
        "state": "took part last year" if stratum == INCUMBENT else "returning after a gap",
        "why": _why(card),
        "basis": basis_of(record.get(f"org:{card.id}")),
        "archive_url": archive_page(card),
    }


def forecast(
    trackr: Trackr, names: tuple[str, ...] = (), *, limit: int = 20, offset: int = 0, order: str = "high"
) -> dict[str, Any]:
    """Chance of taking part next year, for the named organisations or as a list."""
    cards = cards_of(trackr)
    run = forecast_run(trackr)
    record = alike(read_history(trackr.view))
    if names:
        named = [find(trackr, name) for name in names]
        news = coming_for(trackr, named, NEXT_YEAR)
        rows = [
            {**_entry(card, run["chances"], record), "coming": said}
            for card, said in zip(named, news, strict=True)
        ]
    else:
        rows = [_entry(c, run["chances"], record) for c in cards.values()]
        rows.sort(
            key=lambda r: (-r["probability"], r["name"]) if order == "high" else (r["probability"], r["name"])
        )
    page = rows if names else rows[offset : offset + limit]
    return {
        "target_year": run["target_year"],
        "model": run["model"],
        "total": len(rows),
        "offset": offset,
        "named": bool(names),
        "archive": ARCHIVE,
        "organisations": page,
        "test": trial_of(r["probability"] for r in page),
        "retention": run["retention"],
        "first_timers": run["first_timers"],
        "evidence": run["evidence"],
        "note": "Chances are about the organisation taking part, not about a contributor being accepted. They come"
        " from its record alone. What it says about the year itself stands beside them and can outweigh them."
        " Ranges are 10th to 90th percentile. First-time organisations cannot be named in advance.",
    }


def organisations(
    trackr: Trackr, query: str = "", *, year: int | None = None, limit: int = 20, offset: int = 0
) -> dict[str, Any]:
    """Search names, tags and categories."""
    wanted = [w for w in query.lower().split() if w]
    found = []
    for card in cards_of(trackr).values():
        text = " ".join([*card.names, *card.tech_tags, *card.topic_tags, *card.categories]).lower()
        if (year is None or year in card.years) and all(w in text for w in wanted):
            found.append(card)
    found.sort(key=lambda c: (-c.years[-1], -len(c.years), c.name.lower()))
    return {
        "total": len(found),
        "offset": offset,
        "organisations": [
            {"id": c.id, "name": c.name, "last_year": c.years[-1], "years": len(c.years),
             "projects_last_year": c.projects.get(c.years[-1]), "tech": list(c.tech_tags[:5])}
            for c in found[offset : offset + limit]
        ],
    }  # fmt: skip


def themes(trackr: Trackr, name: str, *, size: int = 8) -> dict[str, Any]:
    """Themes of past projects and the chance of each next year."""
    card = find(trackr, name)
    history = read_themes(trackr.view)
    org = f"org:{card.id}"
    past = {
        year: [t for t, _ in counts[org].most_common(size)]
        for year, counts in sorted(history.counts.items())
        if org in counts
    }
    model = THEME_MODELS[THEME_MODEL](history, NEXT_YEAR)
    chances = model.chances.get(org, {})
    top = model.top(org, size) if chances else []
    return {
        "id": card.id,
        "name": card.name,
        "model": model.model,
        "next_year": [{"theme": t, "probability": round(chances[t], 3)} for t in top],
        "past": past,
        "archive_url": archive_page(card),
        "evidence": list(history.evidence.get(org, ())[:20]),
    }


def organisation(trackr: Trackr, name: str) -> dict[str, Any]:
    """One organisation's record, forecast and latest project titles."""
    card = find(trackr, name)
    entry = _entry(card, forecast_run(trackr)["chances"], alike(read_history(trackr.view)))
    last = card.years[-1]
    titles = [
        {"title": r.value["title"], "year": r.value["year"], "url": project_page(last, r.value["id"]),
         "code": r.value["code_url"], "evidence": r.id}
        for r in trackr.view.select("project", f"org:{card.id}")
        if r.value["year"] == last
    ]  # fmt: skip
    tags = Counter(card.tech_tags)
    return {
        **entry,
        "coming": coming(trackr, card, NEXT_YEAR),
        "test": trial_of([entry["probability"]]),
        "also_known_as": list(card.names[1:]),
        "years": list(card.years),
        "projects": {str(y): n for y, n in card.projects.items()},
        "website": card.website,
        "ideas_url": card.ideas_url,
        "categories": list(card.categories),
        "tech": list(tags),
        "topics": list(card.topic_tags),
        "projects_last_year": titles,
        "evidence": list(card.evidence),
    }
