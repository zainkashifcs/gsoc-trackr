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

FEATURES = (
    "link_share",
    "linked",
    "name_in_title",
    "name_in_summary",
    "description",
    "past_projects",
    "language",
    "log_stars",
    "recent_links",
    "alias",
    "topic_overlap",
    "tag_match",
    "mentioned",
    "site_match",
    "owner_match",
    "nearest_project",
    "alias_in_title",
    "title_prefix_match",
    "hist_tag_overlap",
    "subproject_share",
)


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
class Subproject:
    """Verified subproject cluster beneath an umbrella organisation (never populated from guesses)."""

    slug: str
    org: str
    owners: tuple[str, ...]
    repositories: tuple[str, ...]
    aliases: tuple[str, ...]
    tags: tuple[str, ...]
    verified_projects: int = 0


@dataclass(frozen=True, slots=True)
class OrgHierarchy:
    """Organisation -> Subproject -> Repository -> Project mapping derived strictly from verified inputs."""

    org: str
    aliases: tuple[str, ...]
    subprojects: tuple[Subproject, ...]
    repo_to_subproject: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class Guess:
    repo: str
    probability: float
    reasons: tuple[str, ...]
    confidence: float = 0.0  # held-out top-1 accuracy, distinct from conditional softmax probability
    status: Literal["confident", "uncertain", "experimental"] = "experimental"
    subproject: str | None = None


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
_GH_PAGES = re.compile(r"https?://([a-z0-9][a-z0-9-]{0,38})\.github\.io(?:/([a-z0-9_.-]+))?", re.I)
_GH_OWNER = re.compile(r"https?://(?:www\.)?github\.com/([a-z0-9][a-z0-9-]{0,38})(?:/|\b)", re.I)
_TITLE_PREFIX = re.compile(
    r"^\s*(?:\[([^\[\]]{2,40})\]|([A-Za-z0-9][A-Za-z0-9._+-]{1,35})\s*(?::|\s[-–—]\s))"
)
_PKG_URL = re.compile(
    r"https?://(?:www\.)?(?:pypi\.org/project|crates\.io/crates|npmjs\.com/package)/([a-z0-9_.-]+)",
    re.I,
)
_COMMON_REPO_SUFFIX = re.compile(
    r"[-_](?:core|rs|py|js|ts|go|cpp|cxx|dev|docs?|website|web|cli|ui|gui|sdk|api|app|server|client|lib|plugin|examples?)$",
    re.I,
)


def canonical_repo(repo: str, repo_aliases: Mapping[str, str] | None = None) -> str:
    """Resolve a repository name through known rename/migration aliases, guarding against cycles."""
    current = repo.strip().lower().removesuffix(".git")
    if not repo_aliases:
        return current
    seen: set[str] = set()
    for _ in range(8):
        if current in seen:
            break
        seen.add(current)
        nxt = repo_aliases.get(current)
        if not nxt:
            break
        nxt_norm = nxt.strip().lower().removesuffix(".git")
        if nxt_norm == current:
            break
        current = nxt_norm
    return current


def _subproject_slug(org: str, repo: str) -> str:
    """Infer the subproject slug beneath an organisation from owner and repository name."""
    owner, name = repo.lower().split("/", 1)
    org_slug = _slug(org.removeprefix("org:"))
    owner_slug = _slug(owner)
    base = _COMMON_REPO_SUFFIX.sub("", name)
    name_slug = _slug(base) or _slug(name)
    if owner_slug and owner_slug != org_slug and not org_slug.startswith(owner_slug):
        return owner_slug
    return name_slug or owner_slug


def extract_subproject_hints(project: Project) -> frozenset[str]:
    """Structured subproject hints from project title prefixes and package/docs URLs (never code_url)."""
    hints: set[str] = set()
    if match := _TITLE_PREFIX.match(project.title):
        raw = match[1] or match[2] or ""
        hints.update(_aliases(raw))
        for token in re.findall(r"[A-Za-z0-9]+", raw):
            if len(token) >= 3:
                hints.update(_aliases(token))
    text = f"{project.title} {project.summary}"
    for match in _PKG_URL.finditer(text):
        hints.update(_aliases(match[1]))
    for match in _GH_PAGES.finditer(text):
        owner = _slug(match[1])
        if len(owner) >= 3:
            hints.add(owner)
        if match[2]:
            hints.update(_aliases(match[2]))
    return frozenset(h for h in hints if len(h) >= 3)


def build_hierarchy(
    org: str,
    links: Sequence[Link],
    candidates: Sequence[RepoFacts] = (),
    *,
    repo_aliases: Mapping[str, str] | None = None,
    org_aliases: Sequence[str] = (),
) -> OrgHierarchy:
    """Build Organisation -> Subproject -> Repository -> Project strictly from verified links and candidates."""
    counts: Counter[str] = Counter()
    tags_by_sub: dict[str, set[str]] = {}
    repos_by_sub: dict[str, set[str]] = {}
    owners_by_sub: dict[str, set[str]] = {}
    repo_to_sub: dict[str, str] = {}

    for link in links:
        canon = canonical_repo(link.repo, repo_aliases)
        sub = _subproject_slug(org, canon)
        repo_to_sub[canon] = sub
        counts[sub] += 1
        repos_by_sub.setdefault(sub, set()).add(canon)
        owners_by_sub.setdefault(sub, set()).add(canon.split("/", 1)[0])
        tags_by_sub.setdefault(sub, set()).update(t.lower() for t in link.project.tags if t)

    for facts in candidates:
        canon = canonical_repo(facts.name, repo_aliases)
        sub = repo_to_sub.get(canon) or _subproject_slug(org, canon)
        repo_to_sub[canon] = sub
        repos_by_sub.setdefault(sub, set()).add(canon)
        owners_by_sub.setdefault(sub, set()).add(canon.split("/", 1)[0])
        tags_by_sub.setdefault(sub, set())

    subprojects: list[Subproject] = []
    for slug in sorted(repos_by_sub, key=lambda s: (-counts[s], s)):
        repos = tuple(sorted(repos_by_sub[slug]))
        owners = tuple(sorted(owners_by_sub[slug]))
        alias_set: set[str] = set(_aliases(slug))
        for r in repos:
            alias_set.update(_aliases(r.split("/", 1)[1]))
        for o in owners:
            alias_set.update(_aliases(o))
        subprojects.append(
            Subproject(
                slug=slug,
                org=org,
                owners=owners,
                repositories=repos,
                aliases=tuple(sorted(alias_set)),
                tags=tuple(sorted(tags_by_sub.get(slug, ()))),
                verified_projects=counts[slug],
            )
        )
    all_org_aliases = tuple(sorted({_slug(org.removeprefix("org:")), *(_slug(a) for a in org_aliases)} - {""}))
    return OrgHierarchy(org=org, aliases=all_org_aliases, subprojects=tuple(subprojects), repo_to_subproject=repo_to_sub)


def _clues(
    project: Project,
    *,
    repo_aliases: Mapping[str, str] | None = None,
    org_aliases: Sequence[str] = (),
) -> tuple[set[str], set[str], set[str]]:
    """Explicit mentions, site repositories, and possible owner slugs. Never inspect code_url."""
    mentioned: set[str] = set()
    sites: set[str] = set()
    owners: set[str] = {_slug(project.org.removeprefix("org:")), *(_slug(a) for a in org_aliases)}
    body = project.title + " " + project.summary
    for match in _MENTION.finditer(body):
        name = match[1].lower().rstrip(".").removesuffix(".git")
        # Avoid interpreting I/O, CI/CD and similar prose as new repositories.
        if ("github.com/" in match[0].lower() or min(map(len, name.split("/"))) >= 3) and repo_in_link(
            "https://github.com/" + name
        ):
            mentioned.add(canonical_repo(name, repo_aliases))
    for match in _GH_PAGES.finditer(body):
        owner = match[1].lower()
        owners.add(_slug(owner))
        if match[2]:
            candidate = f"{owner}/{match[2].lower().rstrip('.')}"
            if repo_in_link("https://github.com/" + candidate):
                mentioned.add(canonical_repo(candidate, repo_aliases))
    for match in _GH_OWNER.finditer(body):
        owners.add(_slug(match[1]))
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
            sites.add(canonical_repo(repo, repo_aliases))
        if host == "github.com":
            owners.add(_slug(parts.path.strip("/").split("/")[0]))
        elif host.endswith(".github.io"):
            owner = host.removesuffix(".github.io")
            owners.add(_slug(owner))
            first_seg = parts.path.strip("/").split("/")[0] if parts.path.strip("/") else ""
            if first_seg and repo_in_link(f"https://github.com/{owner}/{first_seg}"):
                sites.add(canonical_repo(f"{owner}/{first_seg}", repo_aliases))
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
    repo_aliases: Mapping[str, str] = field(default_factory=dict)
    org_aliases: Mapping[str, Sequence[str]] = field(default_factory=dict)
    _corpus: Corpus = field(init=False)
    _repo_vectors: dict[str, dict[str, float]] = field(init=False)
    _link_vectors: dict[str, dict[str, float]] = field(init=False)
    _repos: dict[str, RepoFacts] = field(init=False)
    _index: dict[str, set[str]] = field(init=False)
    _norm_repo_aliases: dict[str, str] = field(init=False)
    _hierarchies: dict[str, OrgHierarchy] = field(init=False)

    def __post_init__(self) -> None:
        self._norm_repo_aliases = {
            k.strip().lower().removesuffix(".git"): v.strip().lower().removesuffix(".git")
            for k, v in self.repo_aliases.items()
        }
        repos: dict[str, RepoFacts] = {}
        for group in self.candidates.values():
            for f in group:
                canon = canonical_repo(f.name, self._norm_repo_aliases)
                existing = repos.get(canon)
                if existing is None or (f.stars, len(f.description)) > (existing.stars, len(existing.description)):
                    repos[canon] = replace(f, name=canon) if canon != f.name.lower() else f
        self._repos = repos
        self._index = {}
        for name in repos:
            owner, own = name.split("/")
            for key in (*_aliases(own), _slug(owner)):
                self._index.setdefault(key, set()).add(name)
        for old, new in self._norm_repo_aliases.items():
            canon = canonical_repo(new, self._norm_repo_aliases)
            if canon in repos and "/" in old:
                old_owner, old_own = old.split("/", 1)
                for key in (*_aliases(old_own), _slug(old_owner)):
                    self._index.setdefault(key, set()).add(canon)
        projects = {link.project.id: link.project for group in self.links.values() for link in group}
        self._corpus = Corpus([f.document for f in repos.values()] + [p.text for p in projects.values()])
        self._repo_vectors = {name: self._corpus.vector(f.document) for name, f in repos.items()}
        self._link_vectors = {key: self._corpus.vector(p.text) for key, p in projects.items()}
        orgs = set(self.links) | set(self.candidates)
        self._hierarchies = {
            org: build_hierarchy(
                org,
                self.links.get(org, ()),
                self.candidates.get(org, ()),
                repo_aliases=self._norm_repo_aliases,
                org_aliases=self.org_aliases.get(org, ()),
            )
            for org in orgs
        }

    def hierarchy(self, org: str) -> OrgHierarchy:
        """Return the Organisation -> Subproject -> Repository -> Project hierarchy for an organisation."""
        return self._hierarchies.get(
            org,
            build_hierarchy(
                org,
                self.links.get(org, ()),
                self.candidates.get(org, ()),
                repo_aliases=self._norm_repo_aliases,
                org_aliases=self.org_aliases.get(org, ()),
            ),
        )

    def _canonical(self, repo: str) -> str:
        return canonical_repo(repo, self._norm_repo_aliases)

    def _related_orgs(self, org: str) -> tuple[str, ...]:
        seen = [org]
        for alias in self.org_aliases.get(org, ()):
            if (alias in self.links or alias in self.candidates) and alias not in seen:
                seen.append(alias)
        return tuple(seen)

    # Baselines

    def most_linked(self, project: Project) -> list[str]:
        counts = Counter(self._canonical(link.repo) for link in self._other_links(project))
        return sorted(counts, key=lambda r: (-counts[r], r))

    def named_in_title(self, project: Project) -> list[str]:
        title = f" {' '.join(words(project.title))} "
        named = [
            self._canonical(f.name)
            for org in self._related_orgs(project.org)
            for f in self.candidates.get(org, ())
            if (own := " ".join(words(self._canonical(f.name).split("/")[1]))) and f" {own} " in title
        ]
        named = list(dict.fromkeys(named))
        named.sort(key=lambda n: (-len(n.split("/")[1]), n))
        return list(dict.fromkeys([*named[:1], *self.most_linked(project)]))

    # Trackr's model

    def candidate_repos(self, project: Project) -> list[RepoFacts]:
        """Expand from the training catalogue only, plus repository names supplied by the query."""
        found: dict[str, RepoFacts] = {}
        for org in self._related_orgs(project.org):
            for f in self.candidates.get(org, ()):
                canon = self._canonical(f.name)
                found.setdefault(canon, self._repos.get(canon) or f)
        aliases = self.org_aliases.get(project.org, ())
        mentioned, sites, owners = _clues(project, repo_aliases=self._norm_repo_aliases, org_aliases=aliases)
        for name in mentioned | sites:
            if name in mentioned or not is_paperwork(name):
                found.setdefault(name, self._repos.get(name) or name_only(name))
        prefix_hints = extract_subproject_hints(project)
        # A rare name or structured subproject prefix can identify a subproject outside previous owners.
        for token in _terms(project.title + " " + project.summary) | prefix_hints | owners:
            matches = self._index.get(token, ())
            if token in owners or (token in prefix_hints and len(matches) <= 6) or (len(token) >= 5 and len(matches) <= 3):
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
        guesses = [
            Guess(
                repos[i].name.lower(),
                chances[i],
                self._reasons(rows[i]),
                subproject=_subproject_slug(project.org, repos[i].name.lower()),
            )
            for i in order
        ]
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
            target = self._canonical(link.repo)
            if guesses:
                bucket = _bucket(guesses[0].probability)
                counts[bucket] += 1
                hits[bucket] += guesses[0].repo == target
        return {b: (hits[b] + 1) / (n + 2) for b, n in counts.items()}

    def fit(self, *, penalty: float = 1.0) -> Mapper:
        """Conditional logit on the known links, each scored as if its own link were unknown."""
        cases = []
        for group in self.links.values():
            for link in group:
                repos = self.candidate_repos(link.project)
                names = [f.name.lower() for f in repos]
                target = self._canonical(link.repo)
                if target in names and len(names) > 1:
                    cases.append((self._rows(link.project, repos), names.index(target)))
        weights, _ = climb(lambda point: _slope(cases, point, penalty), [0.0] * len(FEATURES))
        return replace(self, weights=tuple(weights))

    def _other_links(self, project: Project) -> list[Link]:
        return [
            link
            for org in self._related_orgs(project.org)
            for link in self.links.get(org, ())
            if link.project.id != project.id
        ]

    def _rows(self, project: Project, repos: Sequence[RepoFacts]) -> list[tuple[float, ...]]:
        others = self._other_links(project)
        counts: Counter[str] = Counter()
        sub_counts: Counter[str] = Counter()
        recent: Counter[str] = Counter()
        by_repo: dict[str, list[dict[str, float]]] = {}
        hist_tags: dict[str, set[str]] = {}
        for link in others:
            canon = self._canonical(link.repo)
            counts[canon] += 1
            sub_counts[_subproject_slug(project.org, canon)] += 1
            recent[canon] += 0.5 ** (abs(project.year - link.project.year) / 2)
            by_repo.setdefault(canon, []).append(self._link_vectors[link.project.id])
            if link.project.tags:
                hist_tags.setdefault(canon, set()).update(
                    {t.lower() for t in link.project.tags} | set(words(" ".join(link.project.tags)))
                )
        total = sum(recent.values()) or 1
        vector = self._corpus.vector(project.text)
        title, summary = f" {' '.join(words(project.title))} ", f" {' '.join(words(project.summary))} "
        tags = {t.lower() for t in project.tags} | set(words(" ".join(project.tags)))
        terms = _terms(project.text)
        title_terms = _terms(project.title)
        tag_terms = _terms(" ".join(project.tags))
        prefix_hints = extract_subproject_hints(project)
        mentioned, sites, owners = _clues(
            project,
            repo_aliases=self._norm_repo_aliases,
            org_aliases=self.org_aliases.get(project.org, ()),
        )
        rows = []
        for facts in repos:
            name = self._canonical(facts.name)
            owner, repo = name.split("/")
            sub = _subproject_slug(project.org, name)
            aliases = _aliases(repo) | _aliases(sub)
            own = words(repo)
            phrase = f" {' '.join(own)} "
            rarity = max((self._corpus.idf(w) for w in own), default=0.0) / 8
            language = (facts.language or "").lower()
            past_tag_set = hist_tags.get(name, set())
            hist_tag_sim = (
                len(tags & past_tag_set) / math.sqrt(len(tags) * len(past_tag_set))
                if tags and past_tag_set
                else 0.0
            )
            prefix_hit = float(bool(prefix_hints & (aliases | {_slug(owner), sub})))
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
                    float(bool(aliases & title_terms)),
                    prefix_hit,
                    hist_tag_sim,
                    sub_counts[sub] / len(others) if others else 0.0,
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
            "alias_in_title": "the project title names this subproject",
            "title_prefix_match": "the project title prefix identifies this subproject",
            "hist_tag_overlap": "its past projects share the same technology and topic tags",
            "subproject_share": "this subproject hosts earlier projects in the organisation",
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
        mean = [0.0] * size
        for p, row in zip(chances, rows, strict=True):
            if p == 0.0:
                continue
            nz = [(i, row[i]) for i in range(size) if row[i]]
            for idx, (i, xi) in enumerate(nz):
                pxi = p * xi
                mean[i] += pxi
                hi = hessian[i]
                for j, xj in nz[idx:]:
                    hi[j] += pxi * xj
        chosen_row = rows[chosen]
        for i in range(size):
            mi = mean[i]
            gradient[i] += chosen_row[i] - mi
            if mi:
                hi = hessian[i]
                for j in range(i, size):
                    hi[j] -= mi * mean[j]
    for i in range(size):
        for j in range(i):
            hessian[i][j] = hessian[j][i]
    return value, gradient, hessian
