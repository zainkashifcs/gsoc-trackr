"""Which repository of an organisation one person should look at first.

Four questions decide: does the organisation want work there now, is it near the person's interests, does the
person know the language, and is the repository alive. The numbers below are choices, not measurements.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from gsoc_trackr.repo.facts import RepoFacts
from gsoc_trackr.repo.names import is_paperwork
from gsoc_trackr.sources.calendar import LAST_ARCHIVED_YEAR
from gsoc_trackr.strategy.matching import RECENT_YEARS
from gsoc_trackr.strategy.profile import Profile, language_names, languages_of
from gsoc_trackr.text import Corpus, cosine, count
from gsoc_trackr.timeutil import parse_utc

# How much doubt is left that work is wanted there: for any repository of the account, after each past project and
# after each link on the ideas pages. Past projects of earlier years count for a part of one.
DOUBT, AFTER_PROJECT, AFTER_LINK = 0.9, 0.4, 0.6
EARLIER = 0.35
# What the interests add at most, as a share of the rest.
TOPIC = 0.5
# What is left of the worth if the person knows nothing of the languages, and how much a side language counts.
WITHOUT_LANGUAGE, SIDE_LANGUAGE = 0.15, 0.4
# For a repository outside the organisation's account in which no past project worked. It may be a library it uses.
ONLY_LINKED = 0.5
# For a copy whose pull requests go elsewhere. Neither the way newcomers fare nor the issues can be read there.
ONLY_A_COPY = 0.5
# A personal repository below this many stars that the pages only link is most often an applicant's exercise.
KNOWN_STARS = 10
# A language counts from this share of the code. A few scripts do not make a project a Python project.
SHARE = 0.15
# What a repository still counts if nothing changed in it for so many days.
QUIET_DAYS, ASLEEP_DAYS = 90, 365
QUIET, ASLEEP = 0.6, 0.2
# Real work only if past projects were done there.
_PAGES = re.compile(r"^(?:www|web-?site|home-?page|blog|docs?|documentation|wiki)$", re.I)


@dataclass(frozen=True, slots=True)
class Option:
    """One repository and how the organisation used it."""

    facts: RepoFacts
    used: int = 0  # past projects that worked on it
    latest: int = 0  # year of the last of them
    named: int = 0  # links to it on the ideas pages
    titles: tuple[str, ...] = ()  # of those past projects
    similar: bool = False  # one of them is among the past projects closest to the person's interests


@dataclass(frozen=True, slots=True)
class Choice:
    repo: str
    worth: float
    language: float | None  # how well the person knows it, as a share of the person's best level
    reasons: tuple[str, ...]
    against: tuple[str, ...]
    alive: float = 1.0  # less if nothing changed for months


def _own(option: Option, account: str | None) -> bool:
    return account is not None and option.facts.name.split("/")[0].lower() == account.lower()


def _has_code(option: Option) -> bool:
    """False for archived ones, paperwork and pages, unless past projects worked on the pages."""
    name = option.facts.name
    if option.facts.archived or is_paperwork(name) or not option.facts.language:
        return False
    return option.used > 0 or not _PAGES.search(name.split("/")[-1])


def usable(options: Sequence[Option], account: str | None) -> list[Option]:
    """Repositories to choose from. Those of other people need a past project or more than one link.

    One link is enough if the account holds no code itself, as with organisations that stand for many projects.
    """
    code = [o for o in options if _has_code(o)]
    links = 1 if not any(_own(o, account) for o in code) else 2

    def is_place_to_work(o: Option) -> bool:
        exercise = o.facts.owner_kind == "User" and o.facts.stars < KNOWN_STARS
        return bool(o.used) or _own(o, account) or (o.named >= links and not exercise)

    return [o for o in code if is_place_to_work(o)]


def main_languages(facts: RepoFacts) -> set[str]:
    """Languages with a real share of the code, by the names profiles use."""
    total = sum(facts.languages.values())
    names = [n for n, size in facts.languages.items() if size >= SHARE * total] if total else []
    return languages_of([*names, *([facts.language] if facts.language else [])])


def _fluency(facts: RepoFacts, profile: Profile) -> float | None:
    """The person's level in the main language, or half of it in a side language, relative to the best level."""
    if not profile.languages:
        return None
    best = max(profile.languages.values())
    first = languages_of([facts.language or ""])
    main = max((profile.languages.get(name, 0) for name in first), default=0)
    side = max((profile.languages.get(name, 0) for name in main_languages(facts) - first), default=0)
    return round(max(main, SIDE_LANGUAGE * side) / best, 3)


def _days_quiet(facts: RepoFacts, now: str) -> float:
    return (parse_utc(now) - parse_utc(facts.pushed_at or facts.created_at)).total_seconds() / 86400


def _alive(facts: RepoFacts, now: str) -> float:
    quiet = _days_quiet(facts, now)
    return 1.0 if quiet <= QUIET_DAYS else QUIET if quiet <= ASLEEP_DAYS else ASLEEP


def _matches_constraints(facts: RepoFacts, profile: Profile) -> bool:
    excluded = language_names(profile.exclude_languages)
    required = language_names(profile.required_languages)
    if not excluded and not required:
        return True
    primary = languages_of([facts.language or ""])
    langs = main_languages(facts)
    if excluded:
        if primary and primary <= excluded:
            return False
        if langs and langs <= excluded:
            return False
    return not (required and not (required <= langs))


def choose(
    options: Sequence[Option], profile: Profile, now: str, *, account: str | None = None
) -> list[Choice]:
    """Usable repositories, the one to look at first in front. Those that sleep come after all others."""
    fit = [o for o in usable(options, account) if _matches_constraints(o.facts, profile)]
    texts = [" ".join([o.facts.document, *o.titles]) for o in fit]
    corpus = Corpus(texts, stems=True)
    wanted = corpus.vector(profile.interests)
    near = [cosine(wanted, corpus.vector(text)) for text in texts]
    nearest = max(near, default=0)
    has_own = any(_own(o, account) for o in fit)
    found = []
    for o, close in zip(fit, near, strict=True):
        topic = 1.0 if o.similar else close / nearest if nearest else 0.0
        fluent = _fluency(o.facts, profile)
        alive = _alive(o.facts, now)
        worth = _wanted(o) * (1 + TOPIC * topic) / (1 + TOPIC) * alive
        if has_own and not o.used and not _own(o, account):
            worth *= ONLY_LINKED
        if not o.facts.takes_pulls:
            worth *= ONLY_A_COPY
        if fluent is not None:
            worth *= WITHOUT_LANGUAGE + (1 - WITHOUT_LANGUAGE) * fluent
        reasons = _reasons(o, profile, bool(close) and close > 0.5 * nearest)
        choice = Choice(o.facts.name, round(worth, 3), fluent, reasons, _against(o, profile, now), alive)
        found.append((alive == ASLEEP, -choice.worth, -o.facts.stars, choice.repo, choice))
    return [choice for *_, choice in sorted(found, key=lambda row: row[:4])]


def _is_recent(o: Option) -> bool:
    return o.latest > LAST_ARCHIVED_YEAR - RECENT_YEARS


def _wanted(o: Option) -> float:
    """How sure it is, from 0 to 1, that the organisation wants work there. The first signs say most."""
    projects = o.used if _is_recent(o) else o.used * EARLIER
    return 1 - DOUBT * AFTER_PROJECT**projects * AFTER_LINK**o.named


def _last_use(o: Option) -> str:
    return "" if _is_recent(o) else f", the last in {o.latest}"


def _shown(language: str | None) -> str:
    """GitHub counts notebooks and compiler tests as languages of their own. People do not."""
    meant = languages_of([language or ""])
    return (
        next(iter(meant)).capitalize()
        if len(meant) == 1 and (language or "").lower() not in meant
        else str(language)
    )


def _reasons(o: Option, profile: Profile, close: bool) -> tuple[str, ...]:
    known = set(profile.languages)
    language = (
        f"mostly {_shown(o.facts.language)}, which you know"
        if languages_of([o.facts.language or ""]) & known
        else "partly in a language you know"
        if main_languages(o.facts) & known
        else ""
    )
    said = (
        f"{count(o.used, 'past project')} worked on it{_last_use(o)}" if o.used else "",
        f"linked {count(o.named, 'time')} on its ideas page" if o.named else "",
        "a past project like your interests worked on it" if o.similar else "close to your interests" * close,
        language,
    )
    return tuple(s for s in said if s)


def _against(o: Option, profile: Profile, now: str) -> tuple[str, ...]:
    said = []
    if profile.languages and not languages_of([o.facts.language or ""]) & set(profile.languages):
        said.append(f"mostly {_shown(o.facts.language)}, which your profile does not list")
    if _days_quiet(o.facts, now) > QUIET_DAYS:
        said.append(f"no change since {(o.facts.pushed_at or o.facts.created_at)[:10]}")
    if not o.facts.takes_pulls:
        about = f'. It says: "{o.facts.description[:200]}"' if o.facts.description else ""
        said.append(f"it takes no pull requests on GitHub, so read in its guide where changes go{about}")
    return tuple(said)
