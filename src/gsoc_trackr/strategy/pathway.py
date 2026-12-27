"""From an empty machine to a substantial change and a proposal, in dated stages. Every item names its source."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from gsoc_trackr.strategy.profile import languages_of

# Share of the hours before the proposal deadline. A choice, shown with the plan.
SHARES = {"set up": 0.15, "first change": 0.25, "real change": 0.40, "proposal": 0.20}


@dataclass(frozen=True, slots=True)
class Stage:
    name: str
    start: date
    end: date
    hours: int
    items: tuple[str, ...]
    done_when: str


def _set_up(structure: Mapping[str, Any] | None) -> list[str]:
    if structure is None:
        return ["The build steps have not been read yet. `gsoc-trackr structure` finds them in the files."]
    needs = structure.get("prerequisites", {})
    items = [f"Install {n} {d} ({f})" for n, d, f in needs.get("toolchain", ())[:6]]
    if packages := needs.get("system_packages"):
        items.append(f"System packages used by CI: {', '.join(packages[:12])}")
    items += [f"Read {g}" for g in needs.get("guides", ())[:3]]
    items += [f"Build: {c} ({at})" for c, at in needs.get("build", ())[:3]]
    items += [f"Test: {c} ({at})" for c, at in needs.get("test", ())[:2]]
    return items or ["No build instructions were found in the files. Ask where they are."]


def _learn(structure: Mapping[str, Any], known: Mapping[str, int]) -> list[str]:
    lines = structure.get("languages", {})
    total = sum(lines.values()) or 1
    items = []
    for name, count in list(lines.items())[:4]:
        meant = languages_of([name])
        level = max((known.get(x, 0) for x in meant), default=0)
        if meant and count / total >= 0.1 and level < 2:
            items.append(f"Learn {name}: {count / total:.0%} of the code, and your level is {level} of 3")
    libraries = [n for n, _ in structure.get("external", ())[:4]]
    if libraries:
        items.append(f"Look at the libraries it leans on most: {', '.join(libraries)}")
    return items


def _entry_part(structure: Mapping[str, Any]) -> str | None:
    """A part that is small enough to read, tested, and worked on by several people."""
    parts = [c for c in structure.get("components", ()) if 200 <= c["lines"] <= 20_000 and c["authors"] >= 2]
    if not parts:
        return None
    best = max(parts, key=lambda c: (c["test_lines"] > 0, c["used_by"], -c["lines"]))
    return (
        f"Read {best['path']} first: {best['lines']} lines, used by {best['used_by']} other parts,"
        f" {best['authors']} authors in the last year"
    )


def _candidate(issue: Mapping[str, Any]) -> str:
    against = f" (against it: {', '.join(issue['weak_points'])})" if issue.get("weak_points") else ""
    return f"Candidate: #{issue['number']} {issue['title']} {issue['url']}{against}"


def pathway(
    *,
    today: date,
    deadline: date,
    proposals_open: date | None,
    hours_per_week: float,
    known: Mapping[str, int],
    structure: Mapping[str, Any] | None,
    first_issues: Sequence[Mapping[str, Any]],
    real_issues: Sequence[Mapping[str, Any]],
    days_to_merge: float | None,
    rules: Mapping[str, Sequence[str]] | None = None,
) -> list[Stage]:
    """Split the time by ``SHARES``, but open the first pull request early enough to be merged.

    ``rules`` holds the project's own sentences for a stage.
    """
    if deadline <= today:
        raise ValueError(f"The proposal deadline, {deadline}, has passed.")
    days = (deadline - today).days
    total = hours_per_week * days / 7
    ends, used = {}, 0.0
    for name, share in SHARES.items():
        used += share
        ends[name] = today + timedelta(days=round(days * used))
    ends["proposal"] = deadline
    set_up = _set_up(structure)
    structure = structure or {}
    entry = _entry_part(structure)
    wait = [f"Half of the newcomers here waited {days_to_merge:.0f} days or more for a merge, so open yours by"
            f" {deadline - timedelta(days=round(2 * days_to_merge))}"] if days_to_merge else []  # fmt: skip
    rules = rules or {}
    items = {
        "set up": [*set_up, *_learn(structure, known)],
        "first change": [
            *rules.get("first change", ()),
            *([entry] if entry else []),
            *map(_candidate, first_issues[:3]),
            *wait,
        ],
        "real change": [*map(_candidate, real_issues[:3])]
        or ["No free engineering issue was found. Ask a maintainer what blocks them, with one concrete suggestion."],
        "proposal": [
            "Write it yourself. `gsoc-trackr proposal` gives the questions and checks your draft",
            *rules.get("proposal", ()),
            *([f"Proposals open on {proposals_open}"] if proposals_open else []),
            "Ask a mentor for comments at least ten days before the deadline",
        ],
    }  # fmt: skip
    finished = {
        "set up": "The project builds and its tests run on your machine, unchanged.",
        "first change": "One small pull request has a maintainer's answer.",
        "real change": "A change that touches behaviour, with a test, is merged or in active review.",
        "proposal": f"Submitted before {deadline}, after a mentor has read it.",
    }
    stages, start = [], today
    for name, share in SHARES.items():
        stages.append(
            Stage(name, start, ends[name], round(total * share), tuple(items[name]), finished[name])
        )
        start = ends[name]
    return stages
