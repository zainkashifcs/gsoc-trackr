"""Rank open issues by how much real engineering they offer, or for a beginner by how clear and small they are.

Every part of the score is a fact about the issue and is reported with it. The weights are choices, not
measurements. A caller can give others.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass

from gsoc_trackr.repo.issues import Availability, Issue, availability
from gsoc_trackr.repo.thread import waits_for
from gsoc_trackr.text import Corpus, cosine
from gsoc_trackr.timeutil import parse_utc

DEFAULT_WEIGHTS = {
    "maintainer_interest": 2.0,
    "clear_problem": 1.5,
    "code_pointers": 1.0,
    "demand": 1.0,
    "substance": 1.5,
    "still_alive": 1.0,
    "fits_you": 2.0,
    "dormant": -1.5,
    "undecided": -2.0,
    "beginner_crowd": -1.0,
}
BEGINNER_WEIGHTS = DEFAULT_WEIGHTS | {
    "clear_problem": 2.0,
    "code_pointers": 1.5,
    "demand": 0.5,
    "substance": 0.5,
    "undecided": -2.5,
    "beginner_crowd": 1.5,
}
DORMANT_DAYS = 730  # nobody has written in it for so long that it may no longer apply
MEANING = {
    "maintainer_interest": "maintainers take part",
    "clear_problem": "clear problem",
    "code_pointers": "names the files",
    "demand": "others want it",
    "substance": "real engineering work",
    "still_alive": "active lately",
    "fits_you": "near your interests",
    "dormant": "nobody wrote in it for two years",
    "undecided": "waits for a decision or for other work",
    "beginner_crowd": "has a beginner label",
}
NO_WORK = "nothing in it shows that it is work on the code"
# An issue without any of these may be a question or a notice, such as "The invitation to our chat has expired".
_SHOWS_WORK = {
    "maintainer_interest",
    "clear_problem",
    "code_pointers",
    "demand",
    "substance",
    "beginner_crowd",
}
# A comment says that it may be done, or somebody asked for it.
_LESS = {"doubtful": 2.0, "asked": 1.0}
_BEGINNER = re.compile(
    r"good[ -]first|beginner|easy|starter|newcomer|first[ -]timer|low[ -]hanging|hacktober", re.I
)
_UNDECIDED = re.compile(
    r"needs?[ -](?:decision|discussion|design|triage|info|feedback|repro)|question|wontfix|won't fix|duplicate|blocked"
    r"|on[ -]hold|stale|invalid|rfc|proposal|awaiting|waiting", re.I
)  # fmt: skip
_ASKS = re.compile(
    r"^\W*(?:rfc|meta|epic|discussion|question|proposal|umbrella)\b(?=\W*[\]:)])"
    r"|\btracking issue\b|\btracker\W*$|\?\W*$", re.I
)  # fmt: skip
_SUBSTANCE = re.compile(
    r"performance|optimi[sz]|refactor|architecture|enhancement|feature|regression|bug|test|coverage|compat|port"
    r"|api|parser|codegen|memory|thread|concurren|benchmark", re.I
)  # fmt: skip
_STEPS = re.compile(
    r"steps to reproduce|to reproduce|how to reproduce|minimal (?:example|repro)|expected (?:behaviou?r|result|output)"
    r"|actual (?:behaviou?r|result|output)|stack ?trace|traceback|\breproducer\b", re.I
)  # fmt: skip
_CODE = re.compile(r"```|^ {4}\S", re.M)
_PATH = re.compile(
    r"\b[\w./-]+/[\w.-]+\.(?:c|cc|cpp|cxx|h|hpp|py|rs|go|java|kt|js|ts|rb|cmake|td|s|php|scala|jl|r)\b", re.I
)


@dataclass(frozen=True, slots=True)
class Opportunity:
    issue: Issue
    score: float
    parts: Mapping[str, float]
    availability: Availability
    kind: str  # beginner or engineering
    evidence_id: int
    read_at: str


def parts_of(issue: Issue, now: str, interest: float = 0.0) -> dict[str, float]:
    """Facts about one issue, each between 0 and 1."""
    labels = " ".join(issue.labels)
    voices = [c for c in issue.comments if c.maintainer]
    age = _days(issue.updated_at, now)
    # A bot or a label moves the date of the last change. People write or open an issue.
    silent = _days(max([issue.created_at, *(c.at for c in issue.comments)]), now)
    paths = set(_PATH.findall(issue.body)) | {p for c in voices for p in _PATH.findall(c.text)}
    return {
        "maintainer_interest": min((issue.by_maintainer + len(voices) + 2 * bool(issue.milestone)) / 3, 1.0),
        "clear_problem": 0.6 * bool(_STEPS.search(issue.body)) + 0.4 * bool(_CODE.search(issue.body)),
        "code_pointers": min(len(paths) / 2, 1.0),
        "demand": min(math.log1p(issue.reactions + 0.5 * issue.comment_count) / math.log(20), 1.0),
        "substance": 0.5 * bool(_SUBSTANCE.search(labels)) + 0.5 * min(len(issue.body) / 1200, 1.0),
        "still_alive": math.exp(-age / 180),
        "fits_you": interest,
        "dormant": float(silent > DORMANT_DAYS),
        "undecided": _undecided(issue, labels),
        "beginner_crowd": float(bool(_BEGINNER.search(labels))),
    }


def points(parts: Mapping[str, float], weights: Mapping[str, float]) -> tuple[list[str], list[str]]:
    """What speaks for an issue and what against it, in words, the heaviest first."""
    weighed = {n: weights.get(n, 0.0) * v for n, v in parts.items() if v >= 0.5}
    heavy = sorted(weighed, key=lambda n: -abs(weighed[n]))
    against = [MEANING[n] for n in heavy if weighed[n] < 0]
    if not _SHOWS_WORK & set(weighed):
        against = [NO_WORK, *against]
    return [MEANING[n] for n in heavy if weighed[n] > 0][:4], against


def _days(since: str, now: str) -> int:
    return (parse_utc(now) - parse_utc(since)).days


def _undecided(issue: Issue, labels: str) -> float:
    """1 if a label or the title says that something is still to be decided, half if it names other work first."""
    if _UNDECIDED.search(labels) or _ASKS.search(issue.title):
        return 1.0
    waits = waits_for(issue.title, issue.body, [(c.maintainer, c.text) for c in issue.comments])
    return 0.5 if waits else 0.0


def rank(
    issues: list[tuple[Issue, int, str]],
    now: str,
    *,
    interests: str = "",
    weights: Mapping[str, float] = DEFAULT_WEIGHTS,
    include_taken: bool = False,
) -> list[Opportunity]:
    unknown = set(weights) - set(DEFAULT_WEIGHTS)
    if unknown:
        raise ValueError(f"unknown score parts: {', '.join(sorted(unknown))}")
    corpus = Corpus((f"{i.title} {i.body}" for i, _, _ in issues), stems=True)
    wanted = corpus.vector(interests)
    ranked = []
    for issue, evidence_id, read_at in issues:
        state = availability(issue, now)
        if state.state == "taken" and not include_taken:
            continue
        near = (
            cosine(wanted, corpus.vector(f"{issue.title} {' '.join(issue.labels)} {issue.body}"))
            if wanted
            else 0.0
        )
        parts = parts_of(issue, now, min(3 * near, 1.0))
        score = sum(weights.get(name, 0.0) * value for name, value in parts.items())
        score -= _LESS.get(state.state, 0.0)
        kind = "beginner" if parts["beginner_crowd"] else "engineering"
        ranked.append(Opportunity(issue, score, parts, state, kind, evidence_id, read_at))
    return sorted(
        ranked,
        key=lambda o: (o.availability.state != "free", _has_doubts(o, weights), -o.score, o.issue.number),
    )


def _has_doubts(found: Opportunity, weights: Mapping[str, float]) -> bool:
    """Whether something should be cleared up before anybody starts on it."""
    return bool(found.availability.notes or points(found.parts, weights)[1])
