"""One table of commands, shared by the CLI and the MCP server so they cannot drift apart."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib import import_module
from typing import Any

LEVELS = ("beginner", "intermediate", "advanced")


@dataclass(frozen=True, slots=True)
class Argument:
    name: str
    kind: type
    help: str
    required: bool = False
    many: bool = False
    choices: tuple[str, ...] = ()
    default: Any = None


@dataclass(frozen=True, slots=True)
class Command:
    name: str
    help: str
    target: str  # "module:function" under gsoc_trackr.services, loaded when used
    renderer: str
    arguments: tuple[Argument, ...] = field(default=())
    # Commands that write files outside Trackr's own data are not offered over MCP.
    in_mcp: bool = True
    # False if the command changes Trackr's own notes, such as the portfolio. No command changes anything else.
    reads_only: bool = True

    def run(self, trackr: Any, values: dict[str, Any]) -> dict[str, Any]:
        module, _, name = self.target.partition(":")
        function: Callable = getattr(import_module(f"gsoc_trackr.services.{module}"), name)
        given = {k: v for k, v in values.items() if v is not None}
        known = inspect.signature(function).parameters
        return function(trackr, **{k: v for k, v in given.items() if k in known})

    def render(self, data: dict[str, Any]) -> str:
        module, _, name = self.renderer.rpartition(":")
        return getattr(import_module(f"gsoc_trackr.{module or 'render'}"), name)(data)


SYSTEMS = ("gitlab", "gerrit", "jira", "discourse", "pipermail")
_LIMIT = Argument("limit", int, "how many to show")
_OFFSET = Argument("offset", int, "how many to skip, for the next page")
_REPO = Argument("repo", str, "GitHub repository as owner/name", required=True)
_ANY_REPO = Argument("repo", str, "owner/name on GitHub, or gitlab.com/group/name", required=True)
_PROFILE = Argument(
    "profile", str, "profile file, or the profile as JSON; default: profile.toml in the data folder"
)
_ORG = Argument("name", str, "organisation id or any name it has used", required=True)

COMMANDS: tuple[Command, ...] = (
    Command(
        "update",
        "Fetch the official archive, dates, stipends and rules",
        "organisations:update",
        "plain",
        (
            Argument(
                "full_history",
                bool,
                "also fetch 2009-2015 Melange archive via Wayback Machine (optional; default is 2016-2026 official API)",
            ),
        ),
    ),
    Command(
        "forecast",
        "Chance that organisations take part next year, with ranges",
        "organisations:forecast",
        "forecast",
        (
            Argument("names", str, "organisations; leave out for a ranked list", many=True),
            _LIMIT,
            _OFFSET,
            Argument("order", str, "most or least likely first", choices=("high", "low")),
        ),
    ),
    Command(
        "orgs",
        "Search organisations by name, technology, topic or category",
        "organisations:organisations",
        "organisations",
        (
            Argument("query", str, "words that must all appear"),
            Argument("year", int, "took part in this year"),
            _LIMIT,
            _OFFSET,
        ),
    ),
    Command(
        "org",
        "One organisation: record, forecast, latest projects",
        "organisations:organisation",
        "organisation",
        (_ORG,),
    ),
    Command(
        "themes", "Past project themes and likely ones next year", "organisations:themes", "themes", (_ORG,)
    ),
    Command(
        "repo",
        "How newcomers' first pull requests fare, who reviews, what changed lately",
        "repositories:health",
        "health",
        (
            _ANY_REPO,
            Argument("days", int, "window for newcomers"),
            Argument("label", str, "only pull requests with this label"),
            Argument("at_most", int, "pull requests to look through, newest first; default 5000"),
        ),
    ),
    Command(
        "policy",
        "Quoted rules on AI use, disclosure and early contact",
        "repositories:policy",
        "policy",
        (
            _ANY_REPO,
            Argument("pages", str, "more pages to read, if the organisation's own are not enough", many=True),
        ),
    ),
    Command(
        "issues",
        "Open issues nobody has, ranked by engineering substance",
        "matching:opportunities",
        "opportunities",
        (
            _REPO,
            Argument("interests", str, "words that describe what you like"),
            _LIMIT,
            Argument("kind", str, "which issues", choices=("any", "engineering", "beginner")),
            Argument("experience", str, "beginner puts clear and small issues first", choices=LEVELS),
        ),
    ),
    Command(
        "heatmap",
        "Newcomers per active maintainer over time, for several repositories",
        "repositories:heatmap",
        "heatmap",
        (Argument("repos", str, "GitHub repositories as owner/name", required=True, many=True),),
    ),
    Command(
        "subprojects",
        "Repositories that an organisation's past projects really worked on",
        "subprojects:subprojects",
        "render_strategy:subprojects",
        (_ORG, _LIMIT),
    ),
    Command(
        "talk",
        "Open work and threads on GitLab, Gerrit, Jira, Discourse or a Mailman list",
        "elsewhere:talk",
        "render_strategy:talk",
        (
            Argument("url", str, "address of the project, forum or archive", required=True),
            Argument("query", str, "words to search for"),
            Argument("system", str, "if it is not recognised", choices=SYSTEMS),
            _LIMIT,
        ),
    ),
    Command(
        "match",
        "Organisations ranked for your profile or inline interests, with every part of the score",
        "matching:match_organisations",
        "render_strategy:match",
        (
            _PROFILE,
            Argument("interests", str, "topics or domains you care about, e.g. 'C++, HPC, systems'"),
            Argument("languages", str, "comma-separated languages, e.g. 'python, c++' or 'rust:3, python:2'"),
            Argument("experience", str, "open-source experience level", choices=LEVELS),
            Argument("hours", float, "available hours per week in summer"),
            Argument("hours_now", float, "available hours per week now"),
            Argument("size", str, "preferred project size", choices=("any", "small", "medium", "large")),
            Argument("country", str, "country for stipend lookup"),
            Argument("uses_ai", str, "how you use AI tools", choices=("none", "helper", "writes_code")),
            Argument("required_languages", str, "comma-separated languages that every match must include"),
            Argument("exclude_languages", str, "comma-separated languages to exclude"),
            Argument("exclude_orgs", str, "comma-separated organisation slugs to exclude"),
            Argument("domains", str, "preferred engineering domains"),
            Argument("os_name", str, "operating system preference (e.g. Linux, Windows, macOS)"),
            Argument("hardware", str, "hardware context or constraint (e.g. GPU, 8GB RAM)"),
            Argument("career_goal", str, "career objective (e.g. quant dev, ML systems)"),
            Argument("difficulty", str, "preferred contribution difficulty"),
            _LIMIT,
            _OFFSET,
        ),
    ),
    Command(
        "recommend",
        "Recommend suitable GSoC organisations with evidence, policy rules, prerequisites and actionable next steps",
        "matching:recommend",
        "render_strategy:recommend",
        (
            _PROFILE,
            Argument("interests", str, "topics or domains you care about, e.g. 'C++, HPC, systems'"),
            Argument("languages", str, "comma-separated languages, e.g. 'python, c++' or 'rust:3, python:2'"),
            Argument("experience", str, "open-source experience level", choices=LEVELS),
            Argument("hours", float, "available hours per week in summer"),
            Argument("hours_now", float, "available hours per week now"),
            Argument("size", str, "preferred project size", choices=("any", "small", "medium", "large")),
            Argument("country", str, "country for stipend lookup"),
            Argument("uses_ai", str, "how you use AI tools", choices=("none", "helper", "writes_code")),
            Argument("required_languages", str, "comma-separated languages that every match must include"),
            Argument("exclude_languages", str, "comma-separated languages to exclude"),
            Argument("exclude_orgs", str, "comma-separated organisation slugs to exclude"),
            Argument("domains", str, "preferred engineering domains"),
            Argument("os_name", str, "operating system preference (e.g. Linux, Windows, macOS)"),
            Argument("hardware", str, "hardware context or constraint (e.g. GPU, 8GB RAM)"),
            Argument("career_goal", str, "career objective (e.g. quant dev, ML systems)"),
            Argument("difficulty", str, "preferred contribution difficulty"),
            Argument("depth", str, "instant uses local data only, standard checks public pages (default for inline queries), deep verifies threads and newcomers with a token (default when --profile and a token are both set)", choices=("instant", "standard", "deep")),
            Argument("fast", bool, "alias for --depth standard"),
            Argument("deep", bool, "alias for --depth deep (needs a read-only token)"),
            _LIMIT,
            Argument("look_at", int, "how many matches to measure; default 5"),
            Argument("seconds", float, "research budget in seconds (standard up to 12, deep default 100)"),
        ),
    ),
    Command(
        "whatif",
        "Counterfactual ranking analysis: see what changes if you add a language, hours, domain, or drop the top org",
        "matching:counterfactual",
        "render_strategy:whatif",
        (
            _PROFILE,
            Argument("interests", str, "topics or domains you care about"),
            Argument("languages", str, "current languages"),
            Argument("add_language", str, "hypothetical language to add (e.g. rust)"),
            Argument("extra_hours", float, "additional weekly summer hours to model"),
            Argument("domain", str, "hypothetical domain to explore (e.g. graphics)"),
            Argument("drop_top", bool, "exclude the current top organisation to inspect fallbacks"),
            Argument("exclude_languages", str, "comma-separated languages to exclude"),
            Argument("exclude_orgs", str, "comma-separated organisation slugs to exclude"),
            _LIMIT,
        ),
    ),
    Command(
        "size",
        "Stipend and weekly hours for each project size",
        "planning:size",
        "render_strategy:size",
        (
            Argument("country", str, "as Google writes it"),
            Argument("hours", float, "hours a week in summer"),
            _PROFILE,
        ),
    ),
    Command(
        "target",
        "Add, remove or list the organisations you work towards",
        "planning:target",
        "render_strategy:targets",
        (
            Argument("name", str, "organisation; leave out to list"),
            Argument("repo", str, "repository as owner/name"),
            Argument("preference", float, "what an acceptance there is worth to you, up to 1"),
            Argument("remove", bool, "stop working towards it"),
            _PROFILE,
        ),
        reads_only=False,
    ),
    Command(
        "plan",
        "Split your hours before the deadline over your targets",
        "planning:plan",
        "render_strategy:plan",
        (_PROFILE, Argument("hours", float, "total hours, if not from the profile")),
    ),
    Command(
        "advice",
        "Keep, hedge or switch: what changed since you chose each target",
        "planning:advice",
        "render_strategy:advice",
        (_PROFILE,),
    ),
    Command(
        "path",
        "Dated steps from set-up to proposal for one repository",
        "planning:path",
        "render_strategy:path",
        (_REPO, _PROFILE),
    ),
    Command(
        "portfolio",
        "Your own pull requests: progress per target and what waits too long",
        "portfolio:portfolio",
        "render_strategy:portfolio",
        (_PROFILE,),
    ),
    Command(
        "proposal",
        "Questions, dates and rules for a proposal, or problems in your draft. Never writes the text",
        "proposals:proposal",
        "render_strategy:proposal",
        (
            Argument("name", str, "organisation"),
            Argument("draft", str, "path of your draft"),
            Argument("repo", str, "repository whose rules apply"),
        ),
    ),
    Command(
        "structure",
        "Parts, dependencies, tests and prerequisites of the code (opt-in --clone, bounded --timeout). Nothing is run",
        "engineering:structure",
        "render_strategy:structure",
        (
            _REPO,
            Argument("allow_clone", bool, "opt in to shallow git cloning when not already cached"),
            Argument("timeout", float, "clone timeout in seconds (default 120)"),
            Argument("refresh", bool, "read the newest commit again"),
        ),
    ),
    Command(
        "gaps",
        "Work without a beginner label: disabled tests, untested busy parts, notes in active code (opt-in --clone)",
        "engineering:gaps",
        "render_strategy:gaps",
        (
            _REPO,
            _LIMIT,
            Argument("allow_clone", bool, "opt in to shallow git cloning when not already cached"),
            Argument("timeout", float, "clone timeout in seconds (default 120)"),
        ),
    ),
    Command(
        "feasibility",
        "Can one person do this issue here? Uses the build log, the tests and the code",
        "building:feasibility",
        "render_strategy:feasibility",
        (_REPO, Argument("issue", int, "issue number", required=True)),
    ),
    Command(
        "build",
        "Build and test a repository in a sandbox, and check a bug with your script",
        "building:build",
        "render_strategy:build",
        (
            _REPO,
            Argument("fetch", str, "own command for the step with a network"),
            Argument("build", str, "own build command"),
            Argument("test", str, "own test command"),
            Argument("issue", int, "issue that the script reproduces"),
            Argument(
                "script", str, "shell script that ends with 0 if the bug shows and with 1 if it does not"
            ),
            Argument("minutes", int, "time limit for each step"),
            Argument("memory_mb", int, "memory limit"),
            Argument("size_mb", int, "disk limit"),
        ),
        in_mcp=False,
    ),
    Command(
        "profile",
        "Create or show your profile",
        "planning:create_profile",
        "render:plain",
        in_mcp=False,
        reads_only=False,
    ),
    Command(
        "log",
        "Record hours spent on a target",
        "planning:log_hours",
        "render:plain",
        (
            _ORG,
            Argument("hours", float, "hours", required=True),
            Argument("note", str, "what you did"),
        ),
        in_mcp=False,
        reads_only=False,
    ),
    Command(
        "watch",
        "Watch an org, repo, issues, page or dates",
        "watching:watch",
        "render_strategy:watching",
        (
            Argument("kind", str, "leave out to list", choices=("org", "repo", "issues", "page", "dates")),
            Argument("subject", str, "organisation, repository or address"),
            Argument("interests", str, "for issues: words that describe what you like"),
            Argument("min_score", float, "for issues: lowest score worth an alert"),
            Argument("remove", bool, "stop watching"),
        ),
        in_mcp=False,
        reads_only=False,
    ),
    Command(
        "check",
        "Look at everything you watch and list new alerts",
        "watching:check",
        "render_strategy:alerts",
        reads_only=False,
    ),
    Command(
        "alerts",
        "Unread alerts",
        "watching:alerts",
        "render_strategy:alerts",
        (Argument("every", bool, "also read ones"), Argument("done", bool, "mark as read")),
        in_mcp=False,
        reads_only=False,
    ),
    Command(
        "clean",
        "Delete leftover checkouts",
        "engineering:clean",
        "render:plain",
        in_mcp=False,
        reads_only=False,
    ),
    Command(
        "evidence",
        "Show the source behind a number in square brackets",
        "evidence:lookup",
        "evidence",
        (Argument("evidence_id", int, "evidence id", required=True),),
    ),
)


def by_name(name: str) -> Command:
    return next(c for c in COMMANDS if c.name == name)
