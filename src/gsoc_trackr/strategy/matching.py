"""How well each organisation fits a contributor. Every part is computed from archived projects or measurements."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from typing import Any

from gsoc_trackr.retrieval import CLOSEST as CLOSEST
from gsoc_trackr.retrieval import Retrieval, tokens
from gsoc_trackr.strategy.profile import Profile, ProfileError, language_names, languages_of, parse_profile

RECENT_YEARS = 3


@dataclass(frozen=True, slots=True)
class PastProject:
    id: str
    year: int
    title: str
    summary: str
    tags: tuple[str, ...]
    evidence: int
    code_url: str | None = None

    @property
    def text(self) -> str:
        # The title says what the project is about, so its words count twice.
        return f"{self.title} {self.title} {self.summary} {' '.join(self.tags)}"


@dataclass(frozen=True, slots=True)
class Candidate:
    org: str
    chance: float  # of the organisation taking part
    tags: tuple[str, ...]
    description: str  # the organisation's name and the topics it names itself
    projects: tuple[PastProject, ...]
    projects_last_year: int
    # Measured on the organisation's repository, or None if nobody has measured it yet.
    newcomers: float | None = None
    review: float | None = None
    name: str = ""


@dataclass(frozen=True, slots=True)
class Match:
    org: str
    score: float
    chance: float
    fit: float
    parts: Mapping[str, float | None]
    shared_languages: tuple[str, ...]
    similar: tuple[PastProject, ...]

    known_languages: tuple[str, ...] = ()
    preferences: tuple[str, ...] = ()


class Topics:
    """The original near(interests) interface, backed by the design-selected index."""

    def __init__(self, candidates: Iterable[Candidate]) -> None:
        self._index = Retrieval(candidates)

    def near(self, interests: str) -> dict[str, tuple[float, tuple[PastProject, ...]]]:
        return self._index.near(interests)


def _language_part(candidate: Candidate, profile: Profile) -> tuple[float | None, tuple[str, ...]]:
    """Mean over recent projects of the best level the contributor has in any of the project's languages.

    Levels count relative to the contributor's best one, so that a beginner's only language still counts fully.
    """
    tagged = [languages_of(p.tags) for p in candidate.projects]
    tagged = [t for t in tagged if t] or [t for t in [languages_of(candidate.tags)] if t]
    if not tagged or not profile.languages:
        return None, ()
    best = max(profile.languages.values())
    levels = [max((profile.languages.get(x, 0) for x in t), default=0) / best for t in tagged]
    shared = sorted(
        {x for t in tagged for x in t} & set(profile.languages), key=lambda x: (-profile.languages[x], x)
    )
    return sum(levels) / len(levels), tuple(shared)


def _slug(org: str) -> str:
    return org.strip().casefold().removeprefix("org:")


def _eligible(candidates: Sequence[Candidate], profile: Profile) -> Iterable[tuple[Candidate, set[str]]]:
    """Apply hard filters before normalisation. Unknown tags never prove a known requirement."""
    required = language_names(profile.required_languages)
    excluded = language_names(profile.exclude_languages)
    blocked = {_slug(org) for org in profile.exclude_orgs}
    for candidate in candidates:
        if _slug(candidate.org) in blocked or (candidate.name and _slug(candidate.name) in blocked):
            continue
        tags = [*candidate.tags, *(tag for p in candidate.projects for tag in p.tags)]
        known = languages_of(tags)
        # Allow literal matches for languages newer than the bundled skills table.
        known.update({tag.strip().casefold() for tag in tags} & (required | excluded))
        allowed = known - excluded
        if not required <= allowed or (known and not allowed):
            continue
        if excluded:
            projects = tuple(
                p for p in candidate.projects if not ((langs := languages_of(p.tags)) and langs <= excluded)
            )
            candidate = replace(candidate, projects=projects)
        yield candidate, allowed


def _preferences(c: Candidate, profile: Profile) -> tuple[str, ...]:
    """Treat explicit mentions as weak evidence only. Absence does not imply incompatibility."""
    requested = [v for v in (profile.os_name, profile.hardware, profile.difficulty) if v]
    if not requested:
        return ()
    text = " ".join((c.description, *c.tags, *(p.text for p in c.projects)))
    vocabulary = " " + " ".join(tokens(text)) + " "
    return tuple(v for v in requested if (terms := tokens(v)) and f" {' '.join(terms)} " in vocabulary)


def _diversify(ranked: list[Match], features: Mapping[str, set[str]]) -> list[Match]:
    """Greedy MMR on the first ten selections. Keep the raw score for explanations."""
    remaining = ranked.copy()
    chosen = []
    overlap = dict.fromkeys(features, 0.0)
    scale = ranked[0].score if ranked else 0
    while remaining and len(chosen) < 10:
        # Light tie-breaking diversity (lambda=0.93): splits near-duplicates without displacing stronger language fits.
        best = max(remaining, key=lambda m: 0.93 * m.score - 0.07 * scale * overlap[m.org])
        chosen.append(best)
        remaining.remove(best)
        seen = features[best.org]
        for m in remaining:
            other = features[m.org]
            similarity = len(seen & other) / max(1, len(seen | other))
            overlap[m.org] = max(overlap[m.org], similarity)
    return chosen + remaining


def match(candidates: Sequence[Candidate], profile: Profile, *, diverse: bool = True) -> list[Match]:
    """Rank eligible organisations. A shortlist can trade a small score gap for different topics."""
    eligible = list(_eligible(candidates, profile))
    excluded = language_names(profile.exclude_languages)
    if excluded:
        profile = replace(
            profile, languages={k: v for k, v in profile.languages.items() if k not in excluded}
        )
    query = " ".join((profile.interests, *profile.domains, profile.career_goal)).strip()
    near = Topics(c for c, _ in eligible).near(query) if query else {}
    best = max((score for score, _ in near.values()), default=0)
    unknown_only = bool(profile.unknown_languages and not profile.languages)
    unknown_matched_any = False
    found = []
    features = {}
    scored = []
    for c, known in eligible:
        languages, shared = _language_part(c, profile)
        if unknown_only:
            tag_tokens = {tag.strip().casefold() for tag in (*c.tags, *(t for p in c.projects for t in p.tags))}
            matched_unknown = tuple(sorted(u for u in profile.unknown_languages if u in tag_tokens))
            if matched_unknown:
                unknown_matched_any = True
                languages = len(matched_unknown) / len(profile.unknown_languages)
                shared = matched_unknown
            else:
                languages = 0.0
        closeness, similar = near.get(c.org, (0, ()))
        if unknown_only and not shared:
            closeness, similar = 0.0, ()
        preferences = _preferences(c, profile)
        parts: dict[str, float | None] = {
            "languages": languages,
            "interests": closeness / best if best else None,
            # Once an organisation runs five projects further volume conveys little about fit.
            "room": 1 - math.exp(-min(c.projects_last_year, 5) / 3),
            "newcomers": c.newcomers,
            "review": c.review,
        }
        relevance = weighted_mean({k: parts[k] for k in ("interests", "languages")}, profile.weights)
        if profile.required_languages and not (query or profile.languages):
            relevance = 1.0
        scored.append((c, known, shared, similar, preferences, parts, relevance))
    any_relevant = any(relevance > 0 for *_, relevance in scored)
    if unknown_only and not unknown_matched_any:
        any_relevant = False
    for c, known, shared, similar, preferences, parts, relevance in scored:
        fit = weighted_mean(parts, profile.weights)
        # Volume and health can refine a positive match, never manufacture one when nothing matches.
        if not any_relevant:
            fit = 0.0
        elif relevance > 0:
            fit *= 0.25 + 0.75 * relevance
        else:
            # Keep active fallback organisations distinguishable from 0-project orgs without outranking real matches.
            fit *= 0.15
        if preferences and any_relevant:
            fit += (1 - fit) * 0.04 * len(preferences)
        found.append(
            Match(
                c.org,
                c.chance * fit,
                c.chance,
                fit,
                parts,
                shared,
                similar,
                tuple(sorted(known)),
                preferences,
            )
        )
        if diverse:
            features[c.org] = set(tokens(" ".join((c.description, *c.tags, *(p.title for p in similar)))))
    ranked = sorted(found, key=lambda m: (-m.score, m.org))
    return _diversify(ranked, features) if diverse else ranked


def explain_match(match: Match, all_matches: Sequence[Match], profile: Profile) -> dict[str, Any]:
    """Nine serialisable answers about evidence, limits and the next alternative."""
    rank = next(i for i, item in enumerate(all_matches) if item.org == match.org)
    other = all_matches[rank + 1] if rank + 1 < len(all_matches) else None
    comparison = None
    if other:
        advantages = [
            key
            for key, value in match.parts.items()
            if value is not None
            and other.parts.get(key) is not None
            and value > other.parts[key]
            and profile.weights.get(key, 0) > 0
        ]
        if match.chance > other.chance:
            advantages.append("participation forecast")
        if match.score < other.score:
            advantages = ["shortlist diversity"]
        elif match.score == other.score:
            advantages = ["tied scores"]
        comparison = {"org": other.org, "score_gap": match.score - other.score, "advantages": advantages}
    missing = sorted(set(match.known_languages) - set(profile.languages))
    return {
        "rank": rank + 1,
        "why": (
            "no strong recommendation"
            if not match.score
            else f"Shared skills or topics for {match.org} give a fit of {match.fit:.0%}."
        ),
        "constraints": {
            "required_languages": profile.required_languages,
            "exclude_languages": profile.exclude_languages,
            "exclude_orgs": profile.exclude_orgs,
            "preferences_seen": match.preferences,
        },
        "shared_languages": match.shared_languages,
        "missing_skills": missing,
        "evidence": [{"title": p.title, "year": p.year, "evidence": p.evidence} for p in match.similar],
        "unknown": [k for k, v in match.parts.items() if v is None],
        "next_alternative": comparison,
        "what_would_change": (
            f"Try adding {missing[0]} to your skills."
            if missing
            else f"Exclude {match.org} to see the next shortlist."
        ),
    }


def what_if(candidates: Sequence[Candidate], profile: Profile, **overrides: Any) -> dict[str, Any]:
    """Recompute ranks from a new profile without mutating either input. Hours alone have no fit signal."""
    data = {
        f.name: getattr(profile, f.name)
        for f in fields(profile)
        if f.name not in ("not_used", "unknown_languages")
    }
    if language := overrides.pop("add_language", None):
        data["languages"] = {**profile.languages, language: max(profile.languages.get(language, 0), 2)}
    if "extra_hours" in overrides:
        data["hours_per_week_summer"] += overrides.pop("extra_hours")
    if "domain" in overrides:
        overrides["domains"] = overrides.pop("domain")
    before = match(candidates, profile)
    merged_exclude_orgs = list(profile.exclude_orgs)
    if overrides.pop("drop_top", False) and before:
        merged_exclude_orgs.append(before[0].org)
    if extra_orgs := overrides.pop("exclude_orgs", None):
        extra_list = [p.strip() for p in extra_orgs.split(",") if p.strip()] if isinstance(extra_orgs, str) else list(extra_orgs)
        merged_exclude_orgs.extend(extra_list)
    data["exclude_orgs"] = tuple(dict.fromkeys(merged_exclude_orgs))
    if extra_langs := overrides.pop("exclude_languages", None):
        extra_list = [p.strip() for p in extra_langs.split(",") if p.strip()] if isinstance(extra_langs, str) else list(extra_langs)
        data["exclude_languages"] = tuple(dict.fromkeys([*profile.exclude_languages, *extra_list]))
    if unknown := set(overrides) - data.keys():
        raise ProfileError(f"Unknown overrides: {', '.join(sorted(unknown))}")
    changed = parse_profile(data | overrides)
    after = match(candidates, changed)
    old = {m.org: i for i, m in enumerate(before, 1)}
    new = {m.org: i for i, m in enumerate(after, 1)}
    return {
        "before": list(old),
        "after": list(new),
        "changes": [
            {"org": org, "before": old.get(org), "after": new.get(org)}
            for org in dict.fromkeys([*old, *new])
            if old.get(org) != new.get(org)
        ],
        "hours_per_week_summer": changed.hours_per_week_summer,
        "note": "Hours affect workload planning. Archived projects have no weekly hours for ranking.",
    }


def weighted_mean(parts: Mapping[str, float | None], weights: Mapping[str, float]) -> float:
    known = {n: v for n, v in parts.items() if v is not None and weights.get(n, 0) > 0}
    total = sum(weights[n] for n in known)
    return sum(weights[n] * v for n, v in known.items()) / total if total else 0.0


def recent(projects: Iterable[PastProject], last_year: int) -> tuple[PastProject, ...]:
    return tuple(p for p in projects if p.year > last_year - RECENT_YEARS)
