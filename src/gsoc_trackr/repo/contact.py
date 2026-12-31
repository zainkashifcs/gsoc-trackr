"""Dates in an organisation's sentences on contact: from when it may be written to, and until when."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from datetime import date

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = (
    r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?"
    r"|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
)
_DAY = r"(?P<day>\d{1,2})(?:st|nd|rd|th)?"
_YEAR = r"(?:,?\s+(?P<year>20\d\d))?"
_DATES = tuple(
    re.compile(form, re.I)
    for form in (
        rf"\b{_MONTH}\s+{_DAY}\b{_YEAR}",
        rf"\b{_DAY}\s+(?:of\s+)?{_MONTH}{_YEAR}",
        r"\b(?P<year>20\d\d)-(?P<number>\d\d)-(?P<day>\d\d)\b",
    )
)
_REFUSED = re.compile(
    r"\b(?:avoid|refrain|do(?:es)? not|don['’]t|(?:must|should|may|will) not|can(?: |)not|can['’]t|no contact"
    r"|not (?:allowed|permitted|appropriate|possible))\b(?!\s+(?:hesitate|be afraid|be shy))",
    re.I,
)
_WAITS = re.compile(r"\b(?:wait|hold off|only|not)\b", re.I)
_BEFORE = re.compile(r"\b(?:before|until|till|prior to|by)\b", re.I)
_AFTER = re.compile(r"\b(?:after|from|since|starting|as of|between|on)\b", re.I)


@dataclass(frozen=True, slots=True)
class Window:
    start: date | None
    end: date | None


def _dates(sentence: str, year: int) -> Iterator[tuple[int, int, date, bool]]:
    """Every date with its place in the sentence, and whether its year is written there."""
    for form in _DATES:
        for m in form.finditer(sentence):
            parts = m.groupdict()
            month = (
                int(parts["number"]) if parts.get("number") else _MONTHS.index(parts["month"][:3].lower()) + 1
            )
            try:
                day = date(int(parts["year"] or year), month, int(parts["day"]))
            except ValueError:
                continue
            yield m.start(), m.end(), day, bool(parts["year"])


def contact_window(
    sentence: str, year: int, official: Collection[str], *, known_year: bool = False
) -> Window | None:
    """When the organisation may be written to, if the sentence gives dates for ``year``.

    A date without a year counts if the document names its programme year or one date matches the official schedule.
    The days given are part of the window.
    """
    found = sorted(_dates(sentence, year))
    if not found or any(day.year != year for *_, day, _ in found):
        return None
    if not known_year and not all(written for *_, written in found) and not any(
        d.isoformat() in official for *_, d, _ in found
    ):
        return None
    refused, start, end, last = bool(_REFUSED.search(sentence)), None, None, 0
    for begins, ends, day, _ in found:
        words = sentence[last:begins]
        last = ends
        before = next(iter(reversed(list(_BEFORE.finditer(words)))), None)
        after = next(iter(reversed(list(_AFTER.finditer(words)))), None)
        if before and after:  # the word next to the date decides
            before, after = (None, after) if after.start() > before.start() else (before, None)
        if before and (refused or _WAITS.search(words)):
            start = day
        elif after and refused:
            end = day
        elif after:
            start = day
        elif before or start:  # "from February 18 to March 15"
            end = day
    if not (start or end) or (start and end and end <= start):
        return None
    return Window(start, end)


def when_to_write(window: Mapping[str, str | None]) -> str:
    """The window in words."""
    if window["from"] and window["to"]:
        return f"Write to the mentors only from {window['from']} to {window['to']}"
    if window["from"]:
        return f"Do not write to the mentors before {window['from']}"
    return f"Do not write to the mentors after {window['to']}"
