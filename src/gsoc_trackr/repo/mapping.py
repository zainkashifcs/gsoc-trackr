"""Which repository did an archived project work on, and where does an umbrella's GSoC work happen.

Method registered in benchmarks/PROTOCOL.md section 6. Every method picks from the same candidates.
"""

from __future__ import annotations

import hashlib
import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from gsoc_trackr.forecast.linear import Slope, climb
from gsoc_trackr.repo.facts import RepoFacts
from gsoc_trackr.text import Corpus, cosine, mean_vector, words

FEATURES = ("link_share", "linked", "name_in_title", "name_in_summary", "description", "past_projects",
            "language", "log_stars")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Project:
    id: str
    org: str
    year: int
    title: str
    summary: str
    tags: tuple[str, ...]
    evidence_id: int | None = None

    @property
    def text(self) -> str:
        return " ".join([self.title, self.summary, *self.tags])


@dataclass(frozen=True, slots=True)
class Link:
    project: Project
    repo: str  # lower-case owner/name after following forks


@dataclass(frozen=True, slots=True)
class Guess:
    repo: str
    probability: float
    reasons: tuple[str, ...]


def in_test_set(project_id: str) -> bool:
    return hashlib.sha256(project_id.encode()).hexdigest()[0] in "0123"


def true_links(
    pairs: Iterable[tuple[Project, str]], roots: Mapping[str, RepoFacts | None]
) -> tuple[list[Link], Counter[str]]:
    """Clean ``(project, linked repository)`` pairs. Also returns how many were left out, by reason."""
    dropped: Counter[str] = Counter()
    kept = []
    for project, name in pairs:
        facts = roots.get(name.lower())
        if facts is None:
            dropped["repository no longer public"] += 1
        else:
            kept.append((project, facts))
    uses = Counter(facts.name.lower() for _, facts in kept)
    links = []
    for project, facts in kept:
        if facts.owner_kind == "User" and uses[facts.name.lower()] < 2:
            dropped["personal repository linked once"] += 1
        else:
            links.append(Link(project, facts.name.lower()))
    return links, dropped


@dataclass(slots=True)
class Mapper:
    """Known links and candidate repositories per organisation, with a fitted choice model."""

    links: Mapping[str, Sequence[Link]]
    candidates: Mapping[str, Sequence[RepoFacts]]
    weights: tuple[float, ...] = ()
    _corpus: Corpus = field(init=False)
    _repo_vectors: dict[str, dict[str, float]] = field(init=False)
    _link_vectors: dict[str, dict[str, float]] = field(init=False)

    def __post_init__(self) -> None:
        repos = {f.name.lower(): f for group in self.candidates.values() for f in group}
        projects = {link.project.id: link.project for group in self.links.values() for link in group}
        self._corpus = Corpus([f.document for f in repos.values()] + [p.text for p in projects.values()])
        self._repo_vectors = {name: self._corpus.vector(f.document) for name, f in repos.items()}
        self._link_vectors = {key: self._corpus.vector(p.text) for key, p in projects.items()}

    # Baselines

    def most_linked(self, project: Project) -> list[str]:
        counts = Counter(link.repo for link in self._other_links(project))
        return sorted(counts, key=lambda r: (-counts[r], r))

    def named_in_title(self, project: Project) -> list[str]:
        title = f" {' '.join(words(project.title))} "
        named = [
            name
            for name in (f.name.lower() for f in self.candidates.get(project.org, ()))
            if (own := " ".join(words(name.split("/")[1]))) and f" {own} " in title
        ]
        named.sort(key=lambda n: (-len(n.split("/")[1]), n))
        return list(dict.fromkeys([*named[:1], *self.most_linked(project)]))

    # Trackr's model

    def rank(self, project: Project) -> list[Guess]:
        if not self.weights:
            raise ValueError("fit the mapper first")
        repos = self.candidates.get(project.org, ())
        rows = self._rows(project)
        chances = _softmax([sum(w * x for w, x in zip(self.weights, row, strict=True)) for row in rows])
        order = sorted(range(len(rows)), key=lambda i: (-chances[i], repos[i].name.lower()))
        return [Guess(repos[i].name.lower(), chances[i], self._reasons(rows[i])) for i in order]

    def fit(self, *, penalty: float = 1.0) -> Mapper:
        """Conditional logit on the known links, each scored as if its own link were unknown."""
        cases = []
        for group in self.links.values():
            for link in group:
                names = [f.name.lower() for f in self.candidates.get(link.project.org, ())]
                if link.repo in names and len(names) > 1:
                    cases.append((self._rows(link.project), names.index(link.repo)))
        weights, _ = climb(lambda point: _slope(cases, point, penalty), [0.0] * len(FEATURES))
        return Mapper(self.links, self.candidates, tuple(weights))

    def _other_links(self, project: Project) -> list[Link]:
        return [link for link in self.links.get(project.org, ()) if link.project.id != project.id]

    def _rows(self, project: Project) -> list[tuple[float, ...]]:
        others = self._other_links(project)
        counts = Counter(link.repo for link in others)
        by_repo: dict[str, list[dict[str, float]]] = {}
        for link in others:
            by_repo.setdefault(link.repo, []).append(self._link_vectors[link.project.id])
        vector = self._corpus.vector(project.text)
        title, summary = f" {' '.join(words(project.title))} ", f" {' '.join(words(project.summary))} "
        tags = set(words(" ".join(project.tags)))
        rows = []
        for facts in self.candidates.get(project.org, ()):
            name = facts.name.lower()
            own = words(facts.name.split("/")[1])
            phrase = f" {' '.join(own)} "
            rarity = max((self._corpus.idf(w) for w in own), default=0.0) / 8
            language = (facts.language or "").lower()
            rows.append(
                (
                    counts[name] / len(others) if others else 0.0,
                    float(counts[name] > 0),
                    rarity * (bool(own) and phrase in title),
                    rarity * (bool(own) and phrase in summary),
                    cosine(vector, self._repo_vectors[name]),
                    cosine(vector, mean_vector(by_repo[name])) if name in by_repo else 0.0,
                    float(language in tags),
                    math.log1p(facts.stars) / 10,
                )
            )
        return rows

    def _reasons(self, row: Sequence[float]) -> tuple[str, ...]:
        texts = {
            "linked": "earlier projects of this organisation link to it",
            "name_in_title": "its name is in the project title",
            "name_in_summary": "its name is in the project summary",
            "past_projects": "similar past projects worked there",
            "description": "its description resembles the project",
            "language": "its main language is among the project's tags",
        }
        pushes = {n: w * x for n, w, x in zip(FEATURES, self.weights, row, strict=True)}
        strong = sorted((n for n in texts if pushes[n] > 0.1), key=lambda n: -pushes[n])
        return tuple(texts[n] for n in strong[:3])


def _softmax(scores: Sequence[float]) -> list[float]:
    if not scores:
        return []
    top = max(scores)
    raw = [math.exp(s - top) for s in scores]
    total = sum(raw)
    return [r / total for r in raw]


def _slope(
    cases: Sequence[tuple[Sequence[Sequence[float]], int]], weights: Sequence[float], penalty: float
) -> Slope:
    size = len(weights)
    value = -penalty * sum(w * w for w in weights) / 2
    gradient = [-penalty * w for w in weights]
    hessian = [[penalty if i == j else 0.0 for j in range(size)] for i in range(size)]
    for rows, chosen in cases:
        chances = _softmax([sum(w * x for w, x in zip(weights, row, strict=True)) for row in rows])
        value += math.log(max(chances[chosen], 1e-300))
        mean = [sum(p * row[i] for p, row in zip(chances, rows, strict=True)) for i in range(size)]
        for i in range(size):
            gradient[i] += rows[chosen][i] - mean[i]
            for j in range(i, size):
                spread = sum(p * row[i] * row[j] for p, row in zip(chances, rows, strict=True))
                hessian[i][j] += spread - mean[i] * mean[j]
    for i in range(size):
        for j in range(i):
            hessian[i][j] = hessian[j][i]
    return value, gradient, hessian
