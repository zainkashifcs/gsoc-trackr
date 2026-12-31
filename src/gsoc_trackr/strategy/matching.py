"""How well each organisation fits a contributor. Every part is computed from archived projects or measurements."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from gsoc_trackr.strategy.profile import Profile, languages_of
from gsoc_trackr.text import Corpus, cosine

RECENT_YEARS = 3
# So many of the closest texts count. A long tail of others does not dilute them.
CLOSEST = 3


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


@dataclass(frozen=True, slots=True)
class Match:
    org: str
    score: float
    chance: float
    fit: float
    parts: Mapping[str, float | None]
    shared_languages: tuple[str, ...]
    similar: tuple[PastProject, ...]


class Topics:
    """What organisations work on, by their recent projects and by what they say of themselves."""

    def __init__(self, candidates: Iterable[Candidate]) -> None:
        candidates = tuple(candidates)
        self._corpus = Corpus((), stems=True)
        tokenized: dict[str, list[tuple[PastProject, Counter[str]]]] = {}
        for c in candidates:
            items = []
            for p in c.projects:
                counts = Counter(self._corpus._words(p.text))
                self._corpus._seen.update(counts.keys())
                self._corpus._size += 1
                items.append((p, counts))
            tokenized[c.org] = items
        self._projects = {
            org: [(p, self._corpus.vector_from_counts(counts)) for p, counts in items]
            for org, items in tokenized.items()
        }
        self._own = {c.org: self._corpus.vector(c.description) for c in candidates}

    def near(self, interests: str) -> dict[str, tuple[float, tuple[PastProject, ...]]]:
        """How close each organisation is to the interests, and its closest projects.

        Its own words count like one more project. Not every organisation had a project on each of its topics.
        """
        wanted = self._corpus.vector(interests)
        found = {}
        for org, projects in self._projects.items():
            rows = [(cosine(wanted, vector), p) for p, vector in projects]
            rows.sort(key=lambda r: (-r[0], -r[1].year, r[1].title))
            scores = sorted([*(s for s, _ in rows[:CLOSEST]), cosine(wanted, self._own[org])], reverse=True)
            similar = tuple(p for s, p in rows[:CLOSEST] if s > 0)
            found[org] = (sum(scores[:CLOSEST]) / CLOSEST, similar)
        return found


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


def match(candidates: Sequence[Candidate], profile: Profile) -> list[Match]:
    """Best first. Score = chance of taking part x weighted mean of the parts that are known."""
    near = Topics(candidates).near(profile.interests)
    best = max((closeness for closeness, _ in near.values()), default=0.0)
    found = []
    for c in candidates:
        languages, shared = _language_part(c, profile)
        closeness, similar = near[c.org]
        parts: dict[str, float | None] = {
            "languages": languages,
            "interests": closeness / best if best else None,
            "room": 1 - math.exp(-c.projects_last_year / 5),
            "newcomers": c.newcomers,
            "review": c.review,
        }
        fit = weighted_mean(parts, profile.weights)
        found.append(Match(c.org, c.chance * fit, c.chance, fit, parts, shared, similar))
    return sorted(found, key=lambda m: (-m.score, m.org))


def weighted_mean(parts: Mapping[str, float | None], weights: Mapping[str, float]) -> float:
    known = {n: v for n, v in parts.items() if v is not None and weights.get(n, 0) > 0}
    total = sum(weights[n] for n in known)
    return sum(weights[n] * v for n, v in known.items()) / total if total else 0.0


def recent(projects: Iterable[PastProject], last_year: int) -> tuple[PastProject, ...]:
    return tuple(p for p in projects if p.year > last_year - RECENT_YEARS)
