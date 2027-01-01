"""Sparse, deterministic retrieval over recent projects and organisation profiles."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from functools import cache
from importlib.resources import files
from typing import TYPE_CHECKING

from gsoc_trackr.text import stem, words

if TYPE_CHECKING:
    from gsoc_trackr.strategy.matching import Candidate, PastProject

CLOSEST = 3
CHALLENGERS = ("bm25", "bm25_bigrams", "bm25_bigrams_ontology", "hybrid_rrf")
WINNER = "hybrid_rrf"


def tokens(text: str) -> list[str]:
    """Preserve Unicode words intact, including accents, and use Trackr's technical stems."""
    text = unicodedata.normalize("NFKC", text)
    result = []
    for part in re.findall(r"[^\W_]+[+#]*", text):
        if part.isascii():
            result.extend(stem(w) for w in words(part))
        elif len(part) > 1:
            result.append(part.casefold())
    return result


def _pairs(terms: Sequence[str]) -> list[str]:
    return [f"{a} {b}" for a, b in zip(terms, terms[1:], strict=False)]


@cache
def _ontology() -> dict[tuple[str, ...], dict[str, float]]:
    data = json.loads(files("gsoc_trackr.data").joinpath("ontology.json").read_text(encoding="utf8"))
    aliases = data["aliases"]
    expansion = defaultdict(dict)

    def add(source: str, target: str, weight: float) -> None:
        entry = expansion[tuple(tokens(source))]
        parts = tokens(target)
        # In a multi-word synonym a shared word such as "high" alone is weak evidence.
        for term in parts + _pairs(parts):
            scale = 1 if len(parts) == 1 or " " in term else 0.2
            entry[term] = max(entry.get(term, 0), weight * scale)

    for name, variants in aliases.items():
        for source in [name, *variants]:
            for target in [name, *variants]:
                if source != target:
                    add(source, target, 0.45)
    for name, related in data["domains"].items():
        for source in [name, *aliases.get(name, [])]:
            for target in related:
                add(source, target, 0.16)
    return dict(expansion)


def expand(terms: Sequence[str]) -> dict[str, float]:
    """One hop only. Several weak paths to a synonym never accumulate."""
    result = {}
    ontology = _ontology()
    for start in range(len(terms)):
        for size in range(1, min(5, len(terms) - start) + 1):
            for term, weight in ontology.get(tuple(terms[start : start + size]), {}).items():
                result[term] = max(result.get(term, 0), weight)
    return result


def _grams(word: str) -> set[str]:
    return {word[i : i + n] for n in (3, 4) for i in range(len(word) - n + 1)}


class BM25:
    """Okapi BM25. Lengths count unigrams only, even with optional phrase postings."""

    def __init__(self, documents: Iterable[str], *, k1: float = 1.2, b: float = 0.75) -> None:
        if not 0 <= b <= 1 or not 0 <= k1 < math.inf:
            raise ValueError("Expected 0 <= b <= 1 and finite k1 >= 0")
        docs = [tokens(text) for text in documents]
        self.size = len(docs)
        avg = sum(map(len, docs)) / max(1, self.size) or 1
        self.postings = defaultdict(list)
        self.norms = []
        df = Counter(term for doc in docs for term in set(doc))
        for i, doc in enumerate(docs):
            length = k1 * (1 - b + b * len(doc) / avg)
            norm = 0
            for term, count in Counter(doc + _pairs(doc)).items():
                tf = (1 + math.log(count)) * self._idf(df[term]) if " " not in term else 0
                norm += tf * tf
                self.postings[term].append((i, (k1 + 1) * count / (count + length), tf))
            self.norms.append(math.sqrt(norm) or 1)

    def _idf(self, frequency: int) -> float:
        return 1 + math.log((1 + self.size) / (1 + frequency))

    def scores(self, weights: Mapping[str, float]) -> Counter[int]:
        scores = Counter()
        for term, weight in weights.items():
            rows = self.postings.get(term)
            if rows:
                factor = weight * math.log((self.size + 1) / (len(rows) + 0.5))
                for i, bm, _ in rows:
                    scores[i] += factor * bm
        return scores

    def cosine(self, terms: Sequence[str]) -> Counter[int]:
        scores = Counter()
        norm = 0
        for term, count in Counter(terms).items():
            rows = self.postings.get(term, ())
            weight = (1 + math.log(count)) * self._idf(len(rows))
            norm += weight * weight
            for i, _, tf in rows:
                scores[i] += tf * weight
        return Counter({i: value / (self.norms[i] * math.sqrt(norm)) for i, value in scores.items()})


def rrf(rankings: Iterable[tuple[float, Mapping[str, float]]], k: int = 10) -> Counter[str]:
    """Weighted reciprocal rank fusion with midranks for ties and no votes for zero."""
    fused = Counter()
    for weight, scores in rankings:
        counts = Counter(s for s in scores.values() if s > 0)
        offset = 0
        votes = {}
        for value, count in sorted(counts.items(), reverse=True):
            votes[value] = weight / (k + offset + (1 + count) / 2)
            offset += count
        for org, score in scores.items():
            fused[org] += votes.get(score, 0)
    return fused


class Retrieval:
    """Build once per candidate pool. All evidence and document frequencies come from that pool."""

    def __init__(self, candidates: Iterable[Candidate], *, k1: float = 1.2, b: float = 0.75):
        candidates = tuple(candidates)
        self.orgs = [c.org for c in candidates]
        self.owner = [c.org for c in candidates for _ in c.projects]
        self.projects = [p for c in candidates for p in c.projects]
        self.docs = BM25((p.text for p in self.projects), k1=k1, b=b)
        self.own = BM25((c.description for c in candidates), k1=k1, b=b)
        self.tags = BM25((" ".join(c.tags) for c in candidates), k1=k1, b=b)
        self.project_tags = BM25((" ".join(p.tags) for p in self.projects), k1=k1, b=b)
        self.grams = defaultdict(list)
        for index in (self.docs, self.own, self.tags):
            for word in index.postings:
                if " " not in word and len(word) >= 4:
                    for gram in _grams(word):
                        self.grams[gram].append(word)

    def _fuzzy(self, terms: Sequence[str]) -> dict[str, float]:
        found = {}
        for term in terms:
            if len(term) < 4 or len(self.docs.postings.get(term, ())) > 2:
                continue
            grams = sorted(_grams(term))
            counts = Counter(word for gram in grams for word in set(self.grams.get(gram, ())))
            for word in sorted(counts):
                if term == word:
                    continue
                dice = 2 * counts[word] / (len(grams) + len(_grams(word)))
                if dice >= 0.64 or (len(term) >= 5 and term in word and dice >= 0.48):
                    found[word] = max(found.get(word, 0), 0.28 * dice)
        return found

    def _top(self, scores: Mapping[int, float]) -> dict[str, list[int]]:
        rows = defaultdict(list)
        for i in scores:
            rows[self.owner[i]].append(i)
        for org, indices in rows.items():
            indices.sort(key=lambda i: (-scores[i], -self.projects[i].year, self.projects[i].title, i))
            rows[org] = indices[:CLOSEST]
        return rows

    def _aggregate(self, scores: Mapping[int, float]) -> dict[str, float]:
        return {org: sum(scores[i] for i in ids) for org, ids in self._top(scores).items()}

    def near(self, query: str, *, method: str = WINNER) -> dict[str, tuple[float, tuple[PastProject, ...]]]:
        if method not in CHALLENGERS:
            raise ValueError(method)
        terms = tokens(query)
        weights = dict.fromkeys(terms, 1.0)
        if method != "bm25":
            # Ablation-tuned tie-breaker: heavy bigram weights (0.65) hurt held-out top-5 and umbrella balance.
            bigram_weight = 0.08 if method == "hybrid_rrf" else 0.65
            weights.update(dict.fromkeys(_pairs(terms), bigram_weight))
        if method in ("bm25_bigrams_ontology", "hybrid_rrf"):
            weights = expand(terms) | weights
        if method == "hybrid_rrf":
            weights = self._fuzzy(terms) | weights
        docs = self.docs.scores(weights)
        own = self.own.scores(weights)
        if method == "hybrid_rrf":
            # A named tag is stronger evidence than an incidental mention in a summary.
            tagged = self.project_tags.scores(weights)
            cosine = self.docs.cosine(terms)
            tech = self.tags.scores(weights)
            profile = {org: own[i] + 0.45 * tech[i] for i, org in enumerate(self.orgs)}
            rankings = [
                (1.0, self._aggregate(docs)),
                (0.75, self._aggregate(cosine)),
                (1.3, self._aggregate(tagged)),
                (0.65, profile),
            ]
            votes = rrf(rankings)
            for i, value in tagged.items():
                docs[i] += 1.6 * value
            for i, value in cosine.items():
                docs[i] += 8 * value
        top = self._top(docs)
        found = {}
        for i, org in enumerate(self.orgs):
            ids = top.get(org, ())
            scores = [docs[j] for j in ids]
            if method == "hybrid_rrf":
                # Keep magnitude so weak expansions cannot win by rank alone.
                score = (sum(scores) + 1.35 * profile[org]) * (1 + 3 * votes[org])
            else:
                score = sum(sorted([*scores, own[i]], reverse=True)[:CLOSEST])
            found[org] = (score, tuple(self.projects[j] for j in ids))
        return found
