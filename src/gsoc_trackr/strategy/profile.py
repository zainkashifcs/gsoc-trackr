"""The contributor's own description. It stays in a local file and is never sent anywhere."""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Any

SIZES = ("any", "small", "medium", "large")
AI_USE = ("none", "helper", "writes_code")
EXPERIENCE = ("beginner", "intermediate", "advanced")
# Other words for the three levels, for a language as well as for the whole person.
LEVELS = {
    "beginner": 1, "learning": 1, "new": 1, "basic": 1, "1": 1,
    "intermediate": 2, "comfortable": 2, "medium": 2, "2": 2,
    "advanced": 3, "strong": 3, "expert": 3, "experienced": 3, "3": 3,
}  # fmt: skip
_HOURS = {90: "small", 175: "medium", 350: "large"}
MATCH_WEIGHTS = {"languages": 2.0, "interests": 3.0, "room": 1.0, "newcomers": 2.0, "review": 1.0}

TEMPLATE = """\
# Your contributor profile. This file stays on your computer.

# 1 = learning, 2 = comfortable, 3 = strong
[languages]
python = 2
"c++" = 1

[about]
interests = "compilers, numerical methods, parallel runtimes"
experience = "intermediate" # beginner, intermediate or advanced, in open-source work
country = "Germany"
hours_per_week_now = 10
hours_per_week_summer = 30
project_size = "any"        # any, small, medium or large
uses_ai = "helper"          # none, helper (search, review) or writes_code
github = ""                 # only needed for `gsoc-trackr portfolio`
from_date = ""              # first day you can work on the project, such as 2027-06-15

# How much each part counts in `gsoc-trackr match`. Leave out to keep the defaults.
[weights]
languages = 2.0
interests = 3.0
room = 1.0
newcomers = 2.0
review = 1.0
"""


class ProfileError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Profile:
    languages: Mapping[str, int] = field(default_factory=dict)
    interests: str = ""
    experience: str = "beginner"
    country: str = ""
    hours_per_week_now: float = 10
    hours_per_week_summer: float = 30
    project_size: str = "any"
    uses_ai: str = "helper"
    github: str = ""
    from_date: str = ""
    weights: Mapping[str, float] = field(default_factory=lambda: dict(MATCH_WEIGHTS))
    not_used: tuple[str, ...] = ()

    @property
    def read_back(self) -> str:
        """How the profile was understood, in one line. A misspelt field would mislead if nobody saw it."""
        levels = ", ".join(f"{name} {level}" for name, level in self.languages.items())
        parts = [
            f"{self.experience}, {levels or 'no languages'}",
            f"interests: {self.interests or 'none given'}",
            *([self.country] if self.country else []),
            f"{self.hours_per_week_now:g} h a week now, {self.hours_per_week_summer:g} in summer",
            f"project size {self.project_size}",
            f"AI: {self.uses_ai.replace('_', ' ')}",
        ]
        unused = f". Not used: {', '.join(self.not_used)}" if self.not_used else ""
        return "; ".join(parts) + unused


@cache
def _tag_languages() -> dict[str, tuple[str, ...]]:
    table = json.loads(
        resources.files("gsoc_trackr.data").joinpath("skills.json").read_text(encoding="utf-8")
    )
    tags: dict[str, tuple[str, ...]] = {}
    for language, names in table["languages"].items():
        for name in names:
            tags[name] = (*tags.get(name, ()), language)
    return tags


def languages_of(tags: Iterable[str]) -> set[str]:
    """Programming languages that a list of technology tags names or implies."""
    known = _tag_languages()
    return {language for tag in tags for language in known.get(tag.strip().lower(), ())}


_SHORT_AMBIGUOUS_LANGS = frozenset({"c", "r", "go"})


def infer_languages_from_interests(interests: str) -> dict[str, int]:
    """Detect programming languages explicitly named in a free-text interests string."""
    known = _tag_languages()
    found: dict[str, int] = {}
    for chunk in re.split(r"[,;/]+", interests):
        cleaned = chunk.strip().lower()
        if not cleaned:
            continue
        # Exact chunk match allows short language names like "C", "R", or "Go" safely.
        if cleaned in known:
            for lang in known[cleaned]:
                found.setdefault(lang, 2)
            continue
        for token in re.findall(r"[a-z0-9+#.-]+", cleaned):
            if token in _SHORT_AMBIGUOUS_LANGS:
                continue
            for lang in known.get(token, ()):
                found.setdefault(lang, 2)
    return found


def profile_from_inline(
    *,
    interests: str | None = None,
    languages: str | None = None,
    experience: str | None = None,
    hours: float | None = None,
    hours_now: float | None = None,
    size: str | None = None,
    country: str | None = None,
    uses_ai: str | None = None,
    base: Profile | None = None,
) -> Profile:
    """Build or override a Profile from inline CLI/MCP arguments without needing a file."""
    data: dict[str, Any] = {}
    if base is not None:
        data = {
            "languages": dict(base.languages),
            "about": {
                "interests": base.interests,
                "experience": base.experience,
                "country": base.country,
                "hours_per_week_now": base.hours_per_week_now,
                "hours_per_week_summer": base.hours_per_week_summer,
                "project_size": base.project_size,
                "uses_ai": base.uses_ai,
                "github": base.github,
                "from_date": base.from_date,
            },
            "weights": dict(base.weights),
        }
    about = dict(data.get("about") or {})
    if interests is not None:
        about["interests"] = interests
    if experience is not None:
        about["experience"] = experience
    if hours is not None:
        about["hours_per_week_summer"] = hours
    if hours_now is not None:
        about["hours_per_week_now"] = hours_now
    if size is not None:
        about["project_size"] = size
    if country is not None:
        about["country"] = country
    if uses_ai is not None:
        about["uses_ai"] = uses_ai
    data["about"] = about
    if languages is not None:
        parsed_langs: dict[str, Any] = {}
        for part in languages.split(","):
            item = part.strip()
            if not item:
                continue
            if ":" in item:
                name, lvl = item.split(":", 1)
                parsed_langs[name.strip()] = lvl.strip()
            else:
                parsed_langs[item] = 2
        data["languages"] = parsed_langs
    elif not data.get("languages") and interests:
        inferred = infer_languages_from_interests(interests)
        if inferred:
            data["languages"] = inferred
    return parse_profile(data)


def _number(table: Mapping[str, Any], name: str, low: float, high: float, default: float) -> float:
    value = table.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int | float) or not low <= value <= high:
        raise ProfileError(f"{name} must be a number from {low:g} to {high:g}, not {value!r}.")
    return float(value)


def _choice(table: Mapping[str, Any], name: str, allowed: tuple[str, ...], default: str) -> str:
    value = table.get(name, default)
    if str(value).lower() not in allowed:
        raise ProfileError(f"{name} must be one of {', '.join(allowed)}, not {value!r}.")
    return str(value).lower()


def _table(data: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    found = data.get(name) or {}
    if not isinstance(found, Mapping):
        raise ProfileError(f"{name} must be a table of fields, not {found!r}.")
    return found


def _size_named(value: Any) -> Any:
    """``medium`` for 175, "175" and "175 hours". Anything else comes back as it was."""
    hours = re.fullmatch(r"~?(\d+)\s*(?:h|hours?)?", str(value).strip().lower())
    return _HOURS.get(int(hours[1]), value) if hours else value


def _in_known_words(about: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The fields under Trackr's own names, and those that contradict one that was given."""
    fields, doubtful = dict(about), []
    if "project_size" in fields:
        fields["project_size"] = _size_named(fields["project_size"])
    for other in ("project_size_hours", "project_hours"):
        if other in fields:
            size = _size_named(fields.pop(other))
            if fields.setdefault("project_size", size) != size:
                doubtful.append(other)
    if "hours_per_week" in fields:
        both = fields.pop("hours_per_week")
        fields = {"hours_per_week_now": both, "hours_per_week_summer": both, **fields}
    return fields, doubtful


def _languages(given: Any, usual: int) -> tuple[dict[str, int], list[str]]:
    """The level of each language, and the names Trackr does not know. A plain list has the usual level."""
    if isinstance(given, str):
        given = [part.strip() for part in given.split(",") if part.strip()]
    if isinstance(given, list | tuple):
        given = dict.fromkeys(map(str, given), usual)
    if not isinstance(given, Mapping):
        raise ProfileError(f'languages must be a table such as {{"python": 2}}, not {given!r}.')
    levels: dict[str, int] = {}
    unknown = []
    for name, said in given.items():
        level = LEVELS.get(said.strip().lower(), said) if isinstance(said, str) else said
        if isinstance(level, bool) or level not in (1, 2, 3):
            raise ProfileError(f"The level of {name} must be 1, 2 or 3, not {said!r}.")
        meant = languages_of([name])
        if not meant:
            unknown.append(name)
        levels |= {language: max(level, levels.get(language, 0)) for language in meant}
    return levels, unknown


def parse_profile(data: Mapping[str, Any]) -> Profile:
    """Read what is there. Entries without a use are kept by name, so that every answer can list them."""
    tables = ("languages", "about", "weights")
    about, not_used = _in_known_words(
        {**{k: v for k, v in data.items() if k not in tables}, **_table(data, "about")}
    )
    weights = _table(data, "weights")
    fields = set(Profile.__dataclass_fields__) - {"languages", "weights", "not_used"}
    not_used += [*(set(about) - fields), *(set(weights) - set(MATCH_WEIGHTS))]
    said = LEVELS.get(str(about.get("experience", "")).strip().lower())
    if said is None and about.get("experience"):
        raise ProfileError(f"experience must be one of {', '.join(EXPERIENCE)}, not {about['experience']!r}.")
    languages, unknown = _languages(data.get("languages") or {}, said or 2)
    interests = about.get("interests", "")
    return Profile(
        languages=languages,
        interests=", ".join(map(str, interests)) if isinstance(interests, list) else str(interests),
        experience=EXPERIENCE[(said or max(languages.values(), default=1)) - 1],
        country=str(about.get("country", "")),
        hours_per_week_now=_number(about, "hours_per_week_now", 0, 80, 10),
        hours_per_week_summer=_number(about, "hours_per_week_summer", 0, 80, 30),
        project_size=_choice(about, "project_size", SIZES, "any"),
        uses_ai=_choice(about, "uses_ai", AI_USE, "helper"),
        github=str(about.get("github", "")),
        from_date=str(about.get("from_date", "")),
        weights={n: _number(weights, n, 0, 100, d) for n, d in MATCH_WEIGHTS.items()},
        not_used=tuple(sorted([*not_used, *unknown])),
    )


def load_profile(source: str | Path) -> Profile:
    """From a TOML or JSON file, or from the same fields as JSON text."""
    text = str(source)
    try:
        if not text.lstrip().startswith("{"):
            text = Path(source).read_text(encoding="utf-8-sig")
        data = json.loads(text) if text.lstrip().startswith("{") else tomllib.loads(text)
    except FileNotFoundError:
        raise ProfileError(
            f"No profile at {source}. Run `gsoc-trackr profile` to create one, or give it as JSON:"
            ' --profile \'{"languages": {"python": 2}, "interests": "web, education"}\''
        ) from None
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, json.JSONDecodeError) as error:
        raise ProfileError(f"The profile cannot be read: {error}") from None
    if not isinstance(data, dict):
        raise ProfileError("The profile must be a table of fields.")
    return parse_profile(data)
