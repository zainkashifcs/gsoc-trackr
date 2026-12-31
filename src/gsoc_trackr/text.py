"""Small text tools shared by project mapping and contributor matching."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from functools import lru_cache

_RAW_TOKEN = re.compile(r"[A-Za-z0-9+#]+")
_WORD = re.compile(r"[a-z][a-z0-9+#]*|\d+[a-z]+")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_PLURAL_ES = re.compile(r"(?:ss|sh|ch|x|zz)es$")
_NO_PLURAL = re.compile(r"(?:ss|is|\w{3}us)$")  # "status" is no plural, "gpus" is one
_BRITISH = re.compile(r"is(?=(?:e|ed|er|ing|ation)$)")
# Endings to cut, longest first, with the least number of letters that must be left.
_ENDINGS = (
    ("ization", 3), ("izing", 3), ("izer", 3), ("ized", 3), ("ize", 3),
    ("ation", 4), ("ating", 4), ("ated", 4), ("ator", 4), ("ate", 4), ("ing", 4), ("ion", 5), ("or", 5),
    ("er", 4), ("ed", 4),
)  # fmt: skip
STOP = frozenset(
    [
        "a",
        "about",
        "after",
        "all",
        "also",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "been",
        "both",
        "but",
        "by",
        "can",
        "could",
        "do",
        "does",
        "done",
        "during",
        "each",
        "etc",
        "for",
        "from",
        "further",
        "had",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "itself",
        "just",
        "like",
        "may",
        "more",
        "most",
        "my",
        "new",
        "no",
        "not",
        "of",
        "on",
        "one",
        "only",
        "or",
        "other",
        "our",
        "out",
        "over",
        "own",
        "project",
        "projects",
        "propose",
        "proposed",
        "proposal",
        "provide",
        "same",
        "should",
        "so",
        "some",
        "such",
        "summer",
        "code",
        "google",
        "gsoc",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "under",
        "up",
        "use",
        "used",
        "user",
        "users",
        "using",
        "very",
        "via",
        "was",
        "we",
        "well",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "will",
        "with",
        "within",
        "without",
        "work",
        "would",
        "you",
        "your",
        "aim",
        "aims",
        "add",
        "adding",
        "support",
        "implement",
        "implementation",
        "improve",
        "improving",
        "existing",
        "current",
        "currently",
        "feature",
        "features",
        "make",
    ]
)


def count(number: int, one: str, many: str | None = None) -> str:
    """A number with its noun: "1 year", "2 years", "1 person", "3 people"."""
    return f"{number} {one if number == 1 else many or f'{one}s'}"


def clip(text: str, most: int) -> str:
    """The text, or as many of its first words as fit with a sign that more follows."""
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + " …"


def words(text: str) -> list[str]:
    """Lower-case words. ``CamelCase`` and ``snake_case`` names give their parts and the whole."""
    found = []
    for raw in _RAW_TOKEN.findall(text):
        low = raw.lower()
        if raw.islower() and raw.isalpha():
            if len(low) > 1 and low not in STOP:
                found.append(low)
            continue
        found += _WORD.findall(low)
        if not raw.islower() and not raw.isupper():
            parts = _CAMEL.sub(" ", raw).lower().split()
            if len(parts) > 1:
                found += [w for part in parts for w in _WORD.findall(part)]
    return [w for w in found if w not in STOP and len(w) > 1]


@lru_cache(maxsize=65536)
def stem(word: str) -> str:
    """The part that forms of one word share: "compiler", "compiling" and "compilation" give "compil".

    The result need not be a word. Now and then two words with different meanings fall together.
    """
    if len(word) < 4 or not word.isalpha():
        return word
    if word.endswith("ies") and len(word) > 4:
        word = f"{word[:-3]}y"
    elif _PLURAL_ES.search(word):
        word = word[:-2]
    elif word.endswith("s") and not _NO_PLURAL.search(word):
        word = word[:-1]
    if len(word) > 6:
        word = _BRITISH.sub("iz", word)
    for ending, left in _ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= left and not word.endswith("eer"):
            word = word[: -len(ending)]
            # "Mapping" doubles a letter that "map" has once. "Calling" does not.
            if len(word) == 4 and word[-1] == word[-2] and word[-1] not in "flsz":
                word = word[:-1]
            break
    if len(word) > 4 and (word[-1] == word[-2] or word[-1] == "e"):
        word = word[:-1]
    return word


class Corpus:
    """TF-IDF vectors against a fixed set of documents. With ``stems`` the forms of a word count as one."""

    def __init__(self, documents: Iterable[str], *, stems: bool = False) -> None:
        self._stems = stems
        self._seen: Counter[str] = Counter()
        self._size = 0
        for document in documents:
            self._seen.update(set(self._words(document)))
            self._size += 1

    def _words(self, text: str) -> list[str]:
        return [stem(w) for w in words(text)] if self._stems else words(text)

    def idf(self, word: str) -> float:
        return math.log((1 + self._size) / (1 + self._seen[word])) + 1

    def vector(self, text: str) -> dict[str, float]:
        return self.vector_from_counts(Counter(self._words(text)))

    def vector_from_counts(self, counts: Mapping[str, int]) -> dict[str, float]:
        weights = {w: (1 + math.log(n)) * self.idf(w) for w, n in counts.items()}
        length = math.sqrt(sum(v * v for v in weights.values()))
        return {w: v / length for w, v in weights.items()} if length else {}


def cosine(a: Mapping[str, float], b: Mapping[str, float]) -> float:
    small, large = (a, b) if len(a) <= len(b) else (b, a)
    return sum(v * large[w] for w, v in small.items() if w in large)


def mean_vector(vectors: Iterable[Mapping[str, float]]) -> dict[str, float]:
    total: Counter[str] = Counter()
    for vector in vectors:
        total.update(vector)
    length = math.sqrt(sum(v * v for v in total.values()))
    return {w: v / length for w, v in total.items()} if length else {}
