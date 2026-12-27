"""Help a contributor prepare their own proposal. Trackr asks, checks and cites. It never writes the text.

Google's rules tell contributors not to have AI write the proposal, and several organisations say the same.
So this module returns questions, facts and problems found, and has no function that returns proposal prose.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

SECTIONS = {
    "problem": (r"problem|motivation|background|synopsis|abstract|summary|introduction|overview", True,
                "What is wrong or missing today, and who notices? Link the issue or discussion."),
    "approach": (r"approach|design|implementation|technical|solution|methodology|architecture|details", True,
                 "Which files and functions will change? What did you reject, and why?"),
    "deliverables": (r"deliverable|goal|objective|outcome|milestone", True,
                     "What can a reviewer run or read at the end of each stage? What is optional?"),
    "timeline": (r"timeline|schedule|plan|week", True,
                 "What is finished in each week? Where are reviews, documentation, exams and spare time?"),
    "testing": (r"test|quality|benchmark|validation|evaluation", True,
                "How will anyone know that it works and stays working?"),
    "risks": (r"risk|challenge|fallback|contingenc|limitation|unknown", False,
              "What could go wrong, and what will you cut first?"),
    "contributions": (r"contribution|pull request|patch|merged|prior work|past work", False,
                      "Which of your changes in this project can the mentor read? Link them."),
    "about": (r"about|bio|experience|who am i|personal|why me|background and", True,
              "What have you built that shows you can do this? Link it."),
    "availability": (r"availab|commitment|hours|exam|holiday|other plans", False,
                     "How many hours each week, and when are you away?"),
}  # fmt: skip
_HEADING = re.compile(r"^(?:#{1,6}\s+(.+?)\s*#*|(.+?)\n(?:=+|-{3,}))\s*$", re.M)
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december")  # fmt: skip
_MONTH = "|".join(f"{m[:3]}(?:{m[3:]})?" if len(m) > 3 else m for m in _MONTHS)
_DATE = re.compile(
    rf"\b(?P<iso>20\d\d-\d\d-\d\d)\b"
    rf"|\b(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m1>{_MONTH})\.?(?:,?\s+(?P<y1>20\d\d))?\b"
    rf"|\b(?P<m2>{_MONTH})\.?\s+(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(?P<y2>20\d\d))?",
    re.I,
)
_YEAR = re.compile(r"\b(?:gsoc|summer of code)\W{0,3}(?:'|20)?(\d\d)\b", re.I)
_HOURS = re.compile(r"~?\b(\d{1,3})\s*(?:-|to)?\s*(?:hours?|hrs?|h)\b(?!\s*(?:per|a|/|each|every))", re.I)
_WEEKLY = re.compile(
    r"\b(\d{1,2})\s*(?:-\s*\d{1,2}\s*)?(?:hours?|hrs?|h)\s*(?:per|a|/|each|every)\s*week", re.I
)
_LINK = re.compile(r"https?://[^\s)>\]]+")
_FILLER = re.compile(
    r"\b(?:passionate|cutting[- ]edge|seamless(?:ly)?|robust solution|leverag\w+|delve|game[- ]chang\w+|state[- ]of[- ]the[- ]art"
    r"|highly motivated|fast learner|hard[- ]?working|dream|synerg\w+|revolutioni\w+)\b", re.I
)  # fmt: skip
_PLACEHOLDER = re.compile(
    r"\b(?:TODO|TBD|FIXME|XXX|lorem ipsum)\b|\[(?:your|insert|name|link)[^\]]*\](?!\()|<(?:your|insert)[^>]*>",
    re.I,
)


@dataclass(frozen=True, slots=True)
class Problem:
    severity: str  # must fix, should fix, check
    text: str
    line: int | None = None


@dataclass(frozen=True, slots=True)
class Facts:
    """What the draft is checked against. Everything here comes from stored evidence."""

    year: int
    work_start: date
    ends: Mapping[str, tuple[date, date]]  # standard and last end, by size
    hours: Mapping[str, int]
    names: tuple[str, ...] = ()  # names of the organisation
    other_names: tuple[str, ...] = ()  # names of all other organisations
    closed_links: Mapping[str, str] | None = None  # link -> why it is no longer open
    ai_proposal: str | None = None  # the organisation's stance on AI-written proposals
    ai_quote: str | None = None
    disclosure: bool = False


def outline() -> list[dict[str, Any]]:
    """Questions for the contributor to answer in their own words."""
    return [{"section": n, "needed": need, "question": ask} for n, (_, need, ask) in SECTIONS.items()]


def _line(text: str, position: int) -> int:
    return text.count("\n", 0, position) + 1


def sections(text: str) -> dict[str, int]:
    """Which parts have a heading, and on which line."""
    found: dict[str, int] = {}
    for heading in _HEADING.finditer(text):
        title = heading[1] or heading[2]
        for name, (pattern, _, _) in SECTIONS.items():
            if name not in found and re.search(pattern, title, re.I):
                found[name] = _line(text, heading.start())
    return found


def _dates(text: str, year: int) -> list[tuple[date, bool, int]]:
    """``(date, year was written, position)``. Dates without a year are read as this year's."""
    found = []
    for m in _DATE.finditer(text):
        try:
            if m["iso"]:
                found.append((date.fromisoformat(m["iso"]), True, m.start()))
                continue
            month, day, given = (m["m1"], m["d1"], m["y1"]) if m["m1"] else (m["m2"], m["d2"], m["y2"])
            number = next(i for i, n in enumerate(_MONTHS, 1) if n.startswith(month.lower()[:3]))
            found.append((date(int(given or year), number, int(day)), bool(given), m.start()))
        except ValueError:
            found.append((date.min, True, m.start()))
    return found


def _timeline(text: str) -> tuple[str, int]:
    """The timeline section, or everything if there is none, with its starting position."""
    headings = list(_HEADING.finditer(text))
    for i, heading in enumerate(headings):
        if re.search(SECTIONS["timeline"][0], heading[1] or heading[2], re.I):
            level = len(re.match(r"#*", heading[0])[0]) or 1
            for later in headings[i + 1 :]:
                if (len(re.match(r"#*", later[0])[0]) or 1) <= level:
                    return text[heading.end() : later.start()], heading.end()
            return text[heading.end() :], heading.end()
    return text, 0


def _check_calendar(text: str, facts: Facts, size: str | None) -> list[Problem]:
    problems = []
    timeline, offset = _timeline(text)
    dated = [(d, w, offset + p) for d, w, p in _dates(timeline, facts.year)]
    for day, _, position in dated:
        if day == date.min:
            problems.append(
                Problem("must fix", "A date in the timeline does not exist.", _line(text, position))
            )
    real = [(d, w, p) for d, w, p in dated if d != date.min]
    for day, written, position in real:
        if written and day.year != facts.year:
            problems.append(Problem("must fix", f"The timeline says {day.year}, but the programme is"
                                                f" {facts.year}.", _line(text, position)))  # fmt: skip
    inside = [(d, p) for d, _, p in real if d.year == facts.year]
    if inside:
        first, last = min(inside), max(inside)
        if first[0] > facts.work_start and (first[0] - facts.work_start).days > 14:
            problems.append(Problem("check", f"The timeline starts on {first[0]}, but project work starts on"
                                             f" {facts.work_start}.", _line(text, first[1])))  # fmt: skip
        ends = [facts.ends[size]] if size in facts.ends else list(facts.ends.values())
        if ends and last[0] > max(e[1] for e in ends):
            problems.append(Problem("must fix", f"The timeline runs to {last[0]}, after the last possible end,"
                                                f" {max(e[1] for e in ends)}.", _line(text, last[1])))  # fmt: skip
        elif ends and last[0] > max(e[0] for e in ends):
            problems.append(Problem("check", f"The timeline runs to {last[0]}. The standard end is"
                                             f" {max(e[0] for e in ends)}, so say that you ask for an extension.",
                                    _line(text, last[1])))  # fmt: skip
    return problems


def _size_of(text: str, facts: Facts) -> tuple[str | None, list[Problem]]:
    named = {int(m[1]): m.start() for m in _HOURS.finditer(text) if int(m[1]) >= 80}
    sizes = [(s, named[h]) for s, h in facts.hours.items() if h in named]
    odd = {h: p for h, p in named.items() if h not in facts.hours.values()}
    allowed = ", ".join(f"{h} ({s})" for s, h in facts.hours.items())
    if len(sizes) == 1:
        size = sizes[0][0]
        word = re.search(
            r"\b(small|medium|large)[- ](?:sized?[- ])?project|\bproject size\W+(small|medium|large)",
            text,
            re.I,
        )
        stated = (word[1] or word[2]).lower() if word else size
        clash = [Problem("must fix", f"It says {stated}, but {facts.hours[size]} hours is a {size} project.",
                         _line(text, word.start()))] if stated != size else []  # fmt: skip
        return size, clash
    if len(sizes) > 1:
        return None, [
            Problem("must fix", "It names more than one project size. Choose one.", _line(text, sizes[1][1]))
        ]
    if odd:
        hours, position = next(iter(odd.items()))
        return None, [
            Problem(
                "must fix",
                f"{hours} hours is not a project size. The sizes are {allowed}.",
                _line(text, position),
            )
        ]
    return None, [Problem("must fix", f"It does not say which project size you ask for: {allowed} hours.")]


def _check_effort(text: str, facts: Facts, size: str | None) -> list[Problem]:
    weekly = _WEEKLY.search(text)
    if not weekly:
        return [Problem("should fix", "It does not say how many hours a week you have.")]
    if size is None or size not in facts.ends:
        return []
    weeks = (facts.ends[size][0] - facts.work_start).days / 7
    total = int(weekly[1]) * weeks
    if total < 0.9 * facts.hours[size]:
        return [Problem("must fix", f"{weekly[1]} hours a week for {weeks:.0f} weeks is {total:.0f} hours, but a {size}"
                                    f" project needs {facts.hours[size]}.", _line(text, weekly.start()))]  # fmt: skip
    return []


def review(text: str, facts: Facts) -> list[Problem]:
    """Problems in a draft that can be shown from the text and stored facts. No rewriting."""
    problems: list[Problem] = []
    there = sections(text)
    for name, (_, needed, ask) in SECTIONS.items():
        if name not in there:
            problems.append(Problem("must fix" if needed else "should fix", f"No section on {name}. {ask}"))
    for m in _YEAR.finditer(text):
        if int(m[1]) != facts.year % 100:
            problems.append(
                Problem(
                    "must fix",
                    f"It names the programme of 20{m[1]}, not {facts.year}.",
                    _line(text, m.start()),
                )
            )
            break
    size, found = _size_of(text, facts)
    problems += [*found, *_check_effort(text, facts, size), *_check_calendar(text, facts, size)]
    for link, why in (facts.closed_links or {}).items():
        problems.append(
            Problem("must fix", f"{link}: {why}.", _line(text, text.find(link)) if link in text else None)
        )
    for name in facts.other_names:
        if len(name) > 3 and (m := re.search(rf"\b{re.escape(name)}\b", text)) and name not in facts.names:
            problems.append(Problem("check", f"It names another organisation, {name}. Is this left over from a different"
                                             " proposal?", _line(text, m.start())))  # fmt: skip
    if facts.names and not any(re.search(rf"\b{re.escape(n)}\b", text, re.I) for n in facts.names):
        problems.append(Problem("should fix", f"It never names {facts.names[0]}."))
    if not _LINK.search(text):
        problems.append(
            Problem("should fix", "It has no links: to the issue, to your changes, to earlier discussion.")
        )
    if not re.search(r"spare|buffer|slack|catch[- ]?up|contingency", text, re.I):
        problems.append(Problem("should fix", "The plan has no spare time."))
    if not re.search(r"\bdoc(?:s|umentation|ument)\b", text, re.I):
        problems.append(
            Problem("should fix", "Nobody is named for documentation, and no time is set aside for it.")
        )
    for m in _PLACEHOLDER.finditer(text):
        problems.append(Problem("must fix", f"Unfinished text: {m[0]!r}.", _line(text, m.start())))
    if len(filler := sorted({m[0].lower() for m in _FILLER.finditer(text)})) >= 2:
        problems.append(
            Problem(
                "should fix", f"Empty words that mentors skip: {', '.join(filler[:6])}. Give facts instead."
            )
        )
    if facts.ai_proposal in ("banned", "restricted"):
        problems.append(
            Problem(
                "check", f'Rule on AI-written proposals: "{facts.ai_quote}" Every sentence must be yours.'
            )
        )
    if facts.disclosure and not re.search(r"\b(?:AI|LLM|assistant|Copilot|ChatGPT|Claude|Gemini)\b", text):
        problems.append(
            Problem(
                "check", "The organisation asks you to say how you used AI tools. The draft says nothing."
            )
        )
    order = ("must fix", "should fix", "check")
    return sorted(problems, key=lambda p: (order.index(p.severity), p.line or 10**6))


def upcoming(milestones: Sequence[Mapping[str, Any]], today: str) -> list[dict[str, Any]]:
    """Dates that matter to a contributor and still lie ahead."""
    names = ("org_announce_public", "contributor_proposals_open", "proposal_deadline", "project_announce_public",
             "project_work_start")  # fmt: skip
    return [
        {"what": m["label"], "at": m["at"], "evidence": m.get("evidence")}
        for m in milestones if m["name"] in names and m["at"] >= today
    ]  # fmt: skip
