"""Organisations: who they are, their record, and what the forecast says about next year."""

from __future__ import annotations

import hashlib
import json
import math
import time
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from gsoc_trackr.forecast import models
from gsoc_trackr.forecast.history import INCUMBENT, History, read_history, rows_at, streak
from gsoc_trackr.forecast.linear import sigmoid
from gsoc_trackr.forecast.models import MODELS, TRACKR, first_timer_count, retention_interval
from gsoc_trackr.forecast.record import Alike, alike, trial
from gsoc_trackr.forecast.themes import THEME_MODELS, read_themes
from gsoc_trackr.identity import canonical_name, slugify
from gsoc_trackr.net import FetchError
from gsoc_trackr.net.client import OutOfTimeError
from gsoc_trackr.net.together import side_by_side
from gsoc_trackr.services.coming import coming, coming_for
from gsoc_trackr.services.context import Trackr, TrackrError
from gsoc_trackr.sources.announcement import collect_announcement
from gsoc_trackr.sources.archive import ArchiveYear, archived_years, fetch_year, import_years, modern_years
from gsoc_trackr.sources.calendar import FIRST_API_YEAR, FIRST_YEAR, LAST_ARCHIVED_YEAR
from gsoc_trackr.sources.programme import collect_programme
from gsoc_trackr.text import count, words

NEXT_YEAR = LAST_ARCHIVED_YEAR + 1
DEFAULT_MODEL = TRACKR
THEME_MODEL = "themes-v1"
ARCHIVE = "https://summerofcode.withgoogle.com/archive"
ARCHIVE_URL = ARCHIVE + "/{year}/organizations/{key}"
PROJECT_URL = ARCHIVE + "/{year}/projects/{key}"
FIRST_PAGES = FIRST_API_YEAR  # older years have no pages of their own on Google's site
ARCHIVE_TIMEOUT = 25.0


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


def _coverage(years: set[int]) -> str:
    if years.issuperset(archived_years()):
        return "full"
    if years == set(modern_years()):
        return "modern"
    return "partial"


def _update_archive(trackr: Trackr, full_history: bool) -> dict[str, Any]:
    client = trackr.client
    years: list[ArchiveYear] = []
    failures: dict[int, str] = {}

    def read(year: int) -> ArchiveYear | str:
        try:
            return fetch_year(client.until(time.monotonic() + ARCHIVE_TIMEOUT), year)
        except OutOfTimeError:
            return f"request exceeded the {ARCHIVE_TIMEOUT:g}s archive budget"
        except (FetchError, TimeoutError, ValueError) as error:
            return str(error) or type(error).__name__

    def collect(requested: range, source: str, workers: int) -> None:
        trackr.say(f"Reading {source} for {requested[0]}–{requested[-1]}…")
        for year, result in zip(requested, side_by_side(read, requested, workers=workers), strict=True):
            if isinstance(result, str):
                failures[year] = f"{source} {year} unavailable ({result})"
            else:
                years.append(result)

    collect(modern_years(), "GSoC archive", 6)
    if full_history:
        collect(range(FIRST_YEAR, FIRST_API_YEAR), "Wayback archive", 2)
    if not years:
        raise FetchError(
            f"No archive years downloaded. {next(iter(failures.values()))}. Retry with gsoc-trackr update."
        )
    if failures:
        trackr.say(f"Skipped {len(failures)} archive years. {next(iter(failures.values()))}")
    trackr.say(f"Importing {len(years)} archive years…")
    before = trackr.store.count("evidence")
    import_years(trackr.store, years)
    cards = cards_of(trackr, auto_update=False)
    loaded = sorted(year.year for year in years)
    return {
        "years": [loaded[0], loaded[-1]],
        "years_loaded": loaded,
        "years_failed": sorted(failures),
        "failed_years": sorted(failures),
        "coverage": "partial" if failures else _coverage(set(loaded)),
        "warnings": [failures[y] for y in sorted(failures)],
        "organisations": len(cards),
        "projects": sum(sum(c.projects.values()) for c in cards.values()),
        "new_rows": trackr.store.count("evidence") - before,
    }


def update(
    trackr: Trackr, *, archive: bool = True, programme: bool = True, full_history: bool = False
) -> dict[str, Any]:
    """Fetch what is missing. Pages already read are answered from the cache or revalidated."""
    result: dict[str, Any] = {}
    if archive:
        result["archive"] = _update_archive(trackr, full_history)
    if programme:
        trackr.say("Checking programme dates, rules and announcements…")
        client = trackr.client.until(time.monotonic() + ARCHIVE_TIMEOUT)
        try:
            result["programme"] = collect_programme(client, trackr.store)
            listed = collect_announcement(client, trackr.store, NEXT_YEAR)
            result["published_list"] = listed or f"not published yet for {NEXT_YEAR}"
        except (FetchError, OutOfTimeError, TimeoutError, ValueError) as error:
            if not archive:
                raise FetchError(f"Programme update incomplete ({error})") from error
            warning = f"Programme update incomplete ({error}). Archive data is available."
            result["warnings"] = [warning]
            trackr.say(warning)
    return result


def ensure_archive(trackr: Trackr, *, allow_auto_update: bool = True) -> None:
    """Bootstrap only an empty store. Explicit updates resume any missing years."""
    if trackr.has_archive:
        return
    if not allow_auto_update:
        raise NoArchiveError
    trackr.say("Setting up the local GSoC archive…")
    update(trackr, archive=True, programme=True, full_history=False)


def cards_of(trackr: Trackr, *, auto_update: bool | None = None) -> dict[str, OrgCard]:
    if auto_update is None:
        auto_update = trackr.auto_update
    if auto_update:
        ensure_archive(trackr)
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


def _recent_forecast(history: History, target: int) -> models.YearForecast:
    """Fit radar-v2 when its fixed 2013 calibration start predates the first training examples.

    Fit and score with the registered settings. Estimate each stratum's year effect only on
    transitions with earlier training data. Never change the model's process-wide benchmark dates.
    """
    origin = history.last_year
    key = models._Key(history)
    forecasts = []
    settings = {}
    for stratum, setting in models.V2_SETTINGS.items():
        rows = [row for row in rows_at(history, origin) if row.stratum == stratum]
        if not rows:
            continue
        first = next(
            (
                year
                for year in range(history.first_year, origin)
                if any(r.stratum == stratum for r in rows_at(history, year))
            ),
            None,
        )
        if first is None:
            # A newly observed stratum has no outcomes from which to fit a regression.
            return MODELS["B2"](history, target)
        shifts = []
        for year in range(max(first + 1, models.FIRST_SELECTION_YEAR - 1), origin):
            etas, _, outcomes = models._one_step(key, stratum, year, setting)
            if outcomes:
                shifts.append(models._year_shift(etas, outcomes))
        sd = models.DEFAULT_YEAR_SD
        if len(shifts) >= 3:
            surplus = sum(s * s - 4 * k * (1 - k) for s, k in shifts)
            sd = math.sqrt(max(surplus / sum(k * k for _, k in shifts), 0.0))
        fit = models._fit(history, stratum, origin, setting)
        for row in rows:
            eta, variance = fit.linear(models._used(row, setting))
            spread = models.Z80 * math.sqrt(variance + sd**2)
            forecasts.append(
                models.Forecast(
                    row.org,
                    stratum,
                    models._damped(eta, variance),
                    sigmoid(eta - spread),
                    sigmoid(eta + spread),
                )
            )
        settings[stratum] = {
            "penalty": setting.penalty,
            "half_life": None if math.isinf(setting.half_life) else setting.half_life,
            "features": setting.features,
            "year_sd": sd,
        }
    return models.YearForecast(DEFAULT_MODEL, target, history.as_of, tuple(forecasts), settings)


def forecast_run(trackr: Trackr, target: int = NEXT_YEAR, model: str = DEFAULT_MODEL) -> dict[str, Any]:
    """The forecast for every known organisation. Computed once for each state of the archive."""
    if target != NEXT_YEAR:
        raise TrackrError(f"The archive ends in {LAST_ARCHIVED_YEAR}, so only {NEXT_YEAR} can be forecast.")
    ensure_archive(trackr, allow_auto_update=trackr.auto_update)
    history = read_history(trackr.view)
    available = {year for org in history.orgs for year in org.years}
    if LAST_ARCHIVED_YEAR not in available:
        raise TrackrError(f"The forecast needs {LAST_ARCHIVED_YEAR}. Run gsoc-trackr update to resume.")
    coverage = _coverage(available)
    note = ""
    if coverage == "modern":
        note = (
            f"Forecast uses {FIRST_API_YEAR}–{LAST_ARCHIVED_YEAR}. "
            f"Earlier participation in {FIRST_YEAR}–{FIRST_API_YEAR - 1} is unavailable."
        )
    elif coverage == "partial":
        missing = sorted(set(archived_years()) - available)
        note = f"Partial archive. Missing years include {', '.join(map(str, missing))}. Estimates may change."
    digest = _digest(history, target, model)
    subject = f"forecast:{model}:{target}"
    for row in trackr.view.select("forecast", subject):
        if row.value["history_sha256"] == digest:
            return {
                **row.value,
                "coverage": coverage,
                "coverage_note": row.value.get("coverage_note", note),
                "evidence": row.id,
            }
    if model == DEFAULT_MODEL and coverage != "full":
        made = _recent_forecast(history, target)
    else:
        made = MODELS[model](history, target)
    if made.model != model:
        note += f" Using {made.model} because there are too few transitions to fit {model}."
    value = {
        "model": made.model,
        "coverage": coverage,
        "coverage_note": note,
        "target_year": target,
        "history_sha256": digest,
        "chances": {
            f.org: [round(f.probability, 4), round(f.low, 4), round(f.high, 4), f.stratum]
            for f in made.forecasts
        },
        "first_timers": [round(x, 1) for x in first_timer_count(history)],
        "retention": [round(x, 3) for x in retention_interval(history, made)]
        if made.model == DEFAULT_MODEL
        else None,
    }
    inputs = [i for o in history.orgs for i in o.evidence_ids]
    evidence = trackr.store.add_derived(
        subject=subject, predicate="forecast", value=value, inputs=inputs, method=f"{made.model}/1"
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
    cards = cards_of(trackr, auto_update=trackr.auto_update is not False)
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
        "coverage": run["coverage"],
        "coverage_note": run["coverage_note"],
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
        " Ranges are 10th to 90th percentile. First-time organisations cannot be named in advance."
        + (f" {run['coverage_note']}" if run["coverage_note"] else ""),
    }


def organisations(
    trackr: Trackr, query: str = "", *, year: int | None = None, limit: int = 20, offset: int = 0
) -> dict[str, Any]:
    """Search names, tags and categories."""
    wanted = [w for w in query.lower().split() if w]
    found = []
    for card in cards_of(trackr, auto_update=trackr.auto_update is not False).values():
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
    ensure_archive(trackr, allow_auto_update=trackr.auto_update is not False)
    card = find(trackr, name)
    history = read_themes(trackr.view)
    missing = sorted(set(modern_years()) - history.projects.keys())
    if missing:
        raise TrackrError(
            f"Theme estimates need the missing project years {', '.join(map(str, missing))}. "
            "Run gsoc-trackr update to resume."
        )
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
    ensure_archive(trackr, allow_auto_update=trackr.auto_update is not False)
    card = find(trackr, name)
    run = forecast_run(trackr)
    entry = _entry(card, run["chances"], alike(read_history(trackr.view)))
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
        "coverage": run["coverage"],
        "coverage_note": run["coverage_note"],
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
