"""Which repository did an archived project work on, and where does an umbrella's GSoC work happen.

Experimental identification. Candidate evidence must be available at the prediction cutoff.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from gsoc_trackr.forecast.linear import Slope, climb
from gsoc_trackr.repo.facts import RepoFacts, repo_in_link
from gsoc_trackr.repo.names import is_paperwork
from gsoc_trackr.text import Corpus, cosine, mean_vector, stem, words

FEATURES = ("link_share", "linked", "name_in_title", "name_in_summary", "description", "past_projects",
            "language", "log_stars", "recent_links", "alias", "topic_overlap",
            "tag_match", "mentioned", "site_match", "owner_match", "nearest_project")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Project:
    id: str
    org: str
    year: int
    title: str
    summary: str
    tags: tuple[str, ...]
    evidence_id: int | None = None
    website: str | None = None
    ideas_url: str | None = None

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
    confidence: float = 0.0  # held-out top-1 accuracy, distinct from conditional softmax probability
    status: Literal["confident", "uncertain", "experimental"] = "experimental"


def _slug(text: str) -> str:
    return re.sub("[^a-z0-9]", "", text.lower())


@lru_cache(maxsize=65536)
def _aliases(name: str) -> frozenset[str]:
    slug = _slug(name)
    short = re.sub(r"^(?:lib|py|go[-_]|rust[-_])", "", name.lower())
    aliases = {slug, stem(slug)}
    if len(_slug(short)) >= 4:
        aliases.update((_slug(short), stem(_slug(short))))
    return frozenset(a for a in aliases if len(a) >= 3)


def _terms(text: str) -> set[str]:
    tokens = re.findall(r"[a-zA-Z0-9]+(?:[-_][a-zA-Z0-9]+)*", text)
    return {term for token in tokens for term in _aliases(token)}


_MENTION = re.compile(
    r"(?<![\w./-])(?:https?://(?:www\.)?github\.com/)?([a-z0-9][a-z0-9-]{0,38}/[a-z0-9_.-]+)",
    re.I,
)


def _clues(project: Project) -> tuple[set[str], set[str], set[str]]:
    """Explicit mentions, site repositories, and possible owner slugs. Never inspect code_url."""
    mentioned, sites, owners = set(), set(), {_slug(project.org.removeprefix("org:"))}
    for match in _MENTION.finditer(project.title + " " + project.summary):
        name = match[1].lower().rstrip(".").removesuffix(".git")
        # Avoid interpreting I/O, CI/CD and similar prose as new repositories.
        if ("github.com/" in match[0].lower() or min(map(len, name.split("/"))) >= 3) and repo_in_link(
            "https://github.com/" + name
        ):
            mentioned.add(name)
    for url in (project.website, project.ideas_url):
        if not url:
            continue
        try:
            parts = urlsplit(url)
            host = (parts.hostname or "").removeprefix("www.")
            repo = repo_in_link(url)
        except ValueError:
            continue
        if repo:
            sites.add(repo.lower())
        if host == "github.com":
            owners.add(_slug(parts.path.strip("/").split("/")[0]))
        elif host:
            owners.add(_slug(host.split(".")[0]))
    return mentioned, sites, owners - {""}


def name_only(repo: str) -> RepoFacts:
    """An unverified name from text or a dated link, with no present-day GitHub metadata."""
    return RepoFacts(repo.lower(), "Unknown", None, "", (), None, {}, 0, 0, "", None, False, None)


def _bucket(probability: float) -> int:
    return sum(probability >= cut for cut in (0.35, 0.55, 0.8, 0.95))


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
    calibration: Mapping[int, float] = field(default_factory=dict)
    _corpus: Corpus = field(init=False)
    _repo_vectors: dict[str, dict[str, float]] = field(init=False)
    _link_vectors: dict[str, dict[str, float]] = field(init=False)
    _repos: dict[str, RepoFacts] = field(init=False)
    _index: dict[str, set[str]] = field(init=False)

    def __post_init__(self) -> None:
        repos = {f.name.lower(): f for group in self.candidates.values() for f in group}
        self._repos = repos
        self._index = {}
        for name in repos:
            owner, own = name.split("/")
            for key in (*_aliases(own), _slug(owner)):
                self._index.setdefault(key, set()).add(name)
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

    def candidate_repos(self, project: Project) -> list[RepoFacts]:
        """Expand from the training catalogue only, plus repository names supplied by the query."""
        found = {f.name.lower(): f for f in self.candidates.get(project.org, ())}
        mentioned, sites, owners = _clues(project)
        for name in mentioned | sites:
            if name in mentioned or not is_paperwork(name):
                found.setdefault(name, self._repos.get(name) or name_only(name))
        # A rare name can identify a subproject outside an umbrella's previous owners.
        for token in _terms(project.title + " " + project.summary) | owners:
            matches = self._index.get(token, ())
            if token in owners or (len(token) >= 5 and len(matches) <= 3):
                for name in matches:
                    found.setdefault(name, self._repos[name])
        return [found[name] for name in sorted(found)]

    def rank(self, project: Project) -> list[Guess]:
        if not self.weights:
            raise ValueError("fit the mapper first")
        repos = self.candidate_repos(project)
        rows = self._rows(project, repos)
        chances = _softmax([sum(w * x for w, x in zip(self.weights, row, strict=True)) for row in rows])
        order = sorted(range(len(rows)), key=lambda i: (-chances[i], repos[i].name.lower()))
        guesses = [Guess(repos[i].name.lower(), chances[i], self._reasons(rows[i])) for i in order]
        if guesses:
            first = guesses[0]
            margin = first.probability - (guesses[1].probability if len(guesses) > 1 else 0)
            confidence = self.calibration.get(_bucket(first.probability), 0.0)
            strong = confidence >= 0.75 and first.probability >= 0.55 and margin >= 0.2 and len(guesses) > 1
            guesses[0] = replace(
                first,
                confidence=confidence,
                status=("confident" if strong else "uncertain" if self.calibration else "experimental"),
            )
        return guesses

    def calibrate(self, held_out: Sequence[Link]) -> dict[int, float]:
        """Estimate top-choice accuracy on disjoint validation projects, including absent targets."""
        counts: Counter[int] = Counter()
        hits: Counter[int] = Counter()
        for link in held_out:
            if link.project.id in self._link_vectors:
                raise ValueError("calibration projects must be held out of training")
            guesses = self.rank(link.project)
            if guesses:
                bucket = _bucket(guesses[0].probability)
                counts[bucket] += 1
                hits[bucket] += guesses[0].repo == link.repo
        return {b: (hits[b] + 1) / (n + 2) for b, n in counts.items()}

    def fit(self, *, penalty: float = 1.0) -> Mapper:
        """Conditional logit on the known links, each scored as if its own link were unknown."""
        cases = []
        for group in self.links.values():
            for link in group:
                repos = self.candidate_repos(link.project)
                names = [f.name.lower() for f in repos]
                if link.repo in names and len(names) > 1:
                    cases.append((self._rows(link.project, repos), names.index(link.repo)))
        weights, _ = climb(lambda point: _slope(cases, point, penalty), [0.0] * len(FEATURES))
        return replace(self, weights=tuple(weights))

    def _other_links(self, project: Project) -> list[Link]:
        return [link for link in self.links.get(project.org, ()) if link.project.id != project.id]

    def _rows(self, project: Project, repos: Sequence[RepoFacts]) -> list[tuple[float, ...]]:
        others = self._other_links(project)
        counts = Counter(link.repo for link in others)
        recent: Counter[str] = Counter()
        for link in others:
            recent[link.repo] += 0.5 ** (abs(project.year - link.project.year) / 2)
        total = sum(recent.values()) or 1
        by_repo: dict[str, list[dict[str, float]]] = {}
        for link in others:
            by_repo.setdefault(link.repo, []).append(self._link_vectors[link.project.id])
        vector = self._corpus.vector(project.text)
        title, summary = f" {' '.join(words(project.title))} ", f" {' '.join(words(project.summary))} "
        tags = {t.lower() for t in project.tags} | set(words(" ".join(project.tags)))
        terms = _terms(project.text)
        tag_terms = _terms(" ".join(project.tags))
        mentioned, sites, owners = _clues(project)
        rows = []
        for facts in repos:
            name = facts.name.lower()
            owner, repo = name.split("/")
            aliases = _aliases(repo)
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
                    cosine(vector, self._repo_vectors.get(name) or self._corpus.vector(facts.document)),
                    cosine(vector, mean_vector(by_repo[name])) if name in by_repo else 0.0,
                    float(
                        bool(tags & {language, *(lang.lower() for lang in facts.languages)})
                        and bool(language or facts.languages)
                    ),
                    math.log1p(facts.stars) / 10,
                    recent[name] / total,
                    float(bool(aliases & terms)),
                    len(terms.intersection(_terms(" ".join(facts.topics)))) / max(len(facts.topics), 1),
                    float(bool(aliases & tag_terms)),
                    float(name in mentioned),
                    float(name in sites or _slug(owner) in owners),
                    float(_slug(owner) in terms),
                    max((cosine(vector, v) for v in by_repo.get(name, ())), default=0.0),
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
            "alias": "the project mentions a variant of its name",
            "mentioned": "the project explicitly names this repository",
            "site_match": "its repository or owner matches an organisation clue",
            "topic_overlap": "its topics match the project",
            "tag_match": "a project tag matches its name",
            "nearest_project": "a similar project linked to it",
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
