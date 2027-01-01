"""Unit tests for v0.3 Policy Intelligence v3 (policy-rules/9) and Repository Mapping v2."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.repo.facts import RepoFacts
from gsoc_trackr.repo.mapping import (
    Link,
    Mapper,
    Project,
    build_hierarchy,
    canonical_repo,
    extract_subproject_hints,
    name_only,
)
from gsoc_trackr.repo.passages import markdown_passages
from gsoc_trackr.repo.policy import (
    classify_ai_mode,
    conflicting_evidence,
    read_policy,
    settle,
    source_authority,
    summarise,
)
from gsoc_trackr.repo.policy_sources import METHOD, candidate_paths, collect_policy, load_policy
from gsoc_trackr.services import subprojects


def _stances(markdown: str, url: str = "https://github.com/o/r/blob/HEAD/AI_POLICY.md") -> dict[str, str]:
    findings = read_policy(markdown_passages(markdown))
    return {topic: info["stance"] for topic, info in summarise(findings, url).items()}


def _facts(name: str, description: str = "", language: str = "Python", stars: int = 10) -> RepoFacts:
    return RepoFacts(
        name,
        "Organization",
        None,
        description,
        (),
        language,
        {},
        stars,
        1,
        "2020-01-01",
        None,
        False,
        "MIT",
    )


# ---------------------------------------------------------------------------
# Phase E: Policy Intelligence v3 (policy-rules/9)
# ---------------------------------------------------------------------------


def test_policy_method_version_bumped_to_v9() -> None:
    assert METHOD == "policy-rules/10"


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        (
            "AI-generated code is not allowed unless you fully understand, test, and disclose it.",
            {"code": "restricted", "disclosure": "required"},
        ),
        (
            "Do not submit unreviewed or purely AI-generated PRs.",
            {"code": "restricted"},
        ),
        (
            "Slop and fully automated PRs are prohibited; AI assistance is acceptable if you take responsibility.",
            {"code": "restricted"},
        ),
        (
            "AI-generated code that is not thoroughly reviewed and tested will be rejected.",
            {"code": "restricted"},
        ),
        (
            "Never submit copy-pasted or unedited LLM output directly into PRs.",
            {"code": "restricted"},
        ),
        (
            "Do not submit AI-generated PR descriptions that have not been verified and edited.",
            {"pull_request_text": "restricted"},
        ),
        (
            "AI-generated PR descriptions are prohibited; AI assistance is acceptable if you review every sentence.",
            {"pull_request_text": "restricted"},
        ),
        (
            "AI-generated code is not allowed unless you disclose it.",
            {"code": "restricted", "disclosure": "required"},
        ),
        (
            "AI-assisted coding is allowed provided you disclose it and test every line.",
            {"code": "restricted", "disclosure": "required"},
        ),
    ],
)
def test_conditional_restrictions_are_not_falsely_escalated_to_banned(
    sentence: str, expected: dict[str, str]
) -> None:
    found = _stances(sentence)
    for topic, stance in expected.items():
        assert found[topic] == stance


@pytest.mark.parametrize(
    ("sentence", "topic"),
    [
        ("AI-generated code is strictly prohibited.", "code"),
        ("AI-generated code is not accepted.", "code"),
        ("Using AI tools to write code is forbidden.", "code"),
        (
            "# AI Policy\n\nPull request descriptions must be written by humans (grammar checking is fine).",
            "pull_request_text",
        ),
        ("GSoC proposals must be written without AI.", "proposal"),
        ("Applications using AI will be rejected.", "proposal"),
        ("Issues intended for newcomers must be solved without AI assistance.", "newcomer_issues"),
        ("Your first pull request must be written without the use of LLMs.", "newcomer_issues"),
    ],
)
def test_unconditional_bans_remain_banned_with_zero_false_permissions(sentence: str, topic: str) -> None:
    found = _stances(sentence)
    assert found[topic] == "banned"
    assert found[topic] != "allowed"


def test_cross_page_ban_is_never_loosened_to_allowed() -> None:
    rows = [
        {
            "topic": "code",
            "stance": "banned",
            "quote": "AI-generated code is strictly prohibited.",
            "url": "https://github.com/o/r/blob/HEAD/CONTRIBUTING.md",
        },
        {
            "topic": "code",
            "stance": "allowed",
            "quote": "AI tools are welcome.",
            "url": "https://github.com/o/r/blob/HEAD/AI_POLICY.md",
        },
    ]
    assert settle(rows)["code"] == "banned"
    assert "code" in conflicting_evidence(rows)


def test_heading_aware_proposal_newcomer_and_ai_learning_recall() -> None:
    doc = """# GSoC 2026 Contributor Guide

## GSoC Proposal Guidelines
AI-generated submissions will be disqualified.

## Good First Issues
Using AI tools here is forbidden.

## Learning the Codebase
You may use AI to brainstorm, research concepts, and understand the codebase, not for writing code.
"""
    found = _stances(doc, "https://github.com/o/r/blob/HEAD/docs/gsoc-2026.md")
    assert found["proposal"] == "banned"
    assert found["newcomer_issues"] == "banned"
    assert found["ai_learning"] == "allowed"
    assert found["code"] == "banned"


def test_classify_ai_mode_distinguishes_four_categories() -> None:
    assert classify_ai_mode("ai_learning", "allowed", "Use AI to learn the codebase.") == "ai_learning"
    assert (
        classify_ai_mode("pull_request_text", "banned", "PR messages must be written by a human.")
        == "human_written_requirement"
    )
    assert (
        classify_ai_mode("code", "restricted", "AI-assisted coding is fine if you test every line.")
        == "ai_assisted_coding"
    )
    assert (
        classify_ai_mode("code", "banned", "AI-generated code is strictly prohibited.")
        == "ai_generated_code"
    )


def test_source_authority_hierarchy_and_expanded_candidate_paths() -> None:
    ai_tier, ai_weight = source_authority("https://github.com/o/r/blob/HEAD/.github/AI_POLICY.md")
    gsoc_tier, gsoc_weight = source_authority("https://github.com/o/r/blob/HEAD/GSOC.md")
    contrib_tier, contrib_weight = source_authority("https://github.com/o/r/blob/HEAD/CONTRIBUTING.md")
    generic_tier, generic_weight = source_authority("https://example.org/about")
    assert (ai_tier, gsoc_tier, contrib_tier, generic_tier) == (
        "official_ai_policy",
        "official_gsoc_guide",
        "official_contributing",
        "generic_mention",
    )
    assert ai_weight > gsoc_weight > contrib_weight > generic_weight

    # Official clear policy is not downgraded by a generic uncertain mention.
    rows = [
        {
            "topic": "code",
            "stance": "allowed",
            "quote": "AI tools are welcome.",
            "url": "https://github.com/o/r/blob/HEAD/AI_POLICY.md",
        },
        {
            "topic": "code",
            "stance": "uncertain",
            "quote": "AI use might be allowed depending on the mentor.",
            "url": "https://example.org/notes",
        },
    ]
    assert settle(rows)["code"] == "allowed"

    discovered = candidate_paths(
        [
            ".github/AI_POLICY.md",
            "AI_USAGE.md",
            "GENERATIVE_AI.md",
            "GSOC.md",
            "docs/gsoc/proposals.md",
            ".gitlab/merge_request_templates/Default.md",
            "src/ai_player.cpp",
            "lib/AI-Debugger-widget-guide.md",
        ]
    )
    assert ".github/AI_POLICY.md" in discovered
    assert "AI_USAGE.md" in discovered
    assert "GENERATIVE_AI.md" in discovered
    assert "GSOC.md" in discovered
    assert "docs/gsoc/proposals.md" in discovered
    assert ".gitlab/merge_request_templates/Default.md" in discovered
    assert "src/ai_player.cpp" not in discovered
    assert "lib/AI-Debugger-widget-guide.md" not in discovered


def test_collect_policy_discovers_gsoc_page_from_readme_and_records_provenance(store) -> None:
    files = {
        "README.md": "# Project\n\nSee our [GSoC 2026 Guide](docs/gsoc-2026.md).\n",
        "docs/gsoc-2026.md": (
            "# GSoC 2026\n\n"
            "AI-generated proposals will be rejected.\n"
            "You may use AI to learn the codebase.\n"
        ),
        "GENERATIVE_AI.md": (
            "# Generative AI Policy\n\n"
            "AI-generated code is not allowed unless you fully understand, test, and disclose it.\n"
        ),
    }

    def transport(method, url, headers, body, timeout):
        if url == "https://api.github.com/repos/org/proj":
            return RawResponse(200, {}, b'{"homepage": ""}')
        if "/git/trees/HEAD" in url:
            tree = [{"path": p, "type": "blob"} for p in files]
            return RawResponse(200, {}, json.dumps({"tree": tree}).encode())
        if "/commits?path=" in url:
            commits = [{"sha": "a" * 40, "commit": {"committer": {"date": "2026-04-01T00:00:00Z"}}}]
            return RawResponse(200, {}, json.dumps(commits).encode())
        for path, content in files.items():
            if url.endswith(f"/HEAD/{path}"):
                return RawResponse(200, {}, content.encode())
        return RawResponse(404, {}, b"")

    collect_policy(Client(transport=transport), store, "org/proj", max_age=0)
    rows = load_policy(store.as_of("2100-01-01"), "org/proj")
    by_topic = {r["topic"]: r for r in rows}
    assert by_topic["code"]["stance"] == "restricted"
    assert by_topic["disclosure"]["stance"] == "required"
    assert by_topic["proposal"]["stance"] == "banned"
    assert by_topic["proposal"]["programme_year"] == 2026
    assert by_topic["ai_learning"]["stance"] == "allowed"
    assert by_topic["code"]["source_tier"] == "official_ai_policy"
    assert by_topic["code"]["permalink"] and "#L" in by_topic["code"]["permalink"]


# ---------------------------------------------------------------------------
# Phase F: Repository Mapping v2 (Org -> Subproject -> Repo -> Project)
# ---------------------------------------------------------------------------


def test_canonical_repo_handles_rename_chains_and_cycles() -> None:
    aliases = {
        "old-org/legacy": "mid-org/renamed",
        "mid-org/renamed": "new-org/modern",
        "cycle/a": "cycle/b",
        "cycle/b": "cycle/a",
    }
    assert canonical_repo("Old-Org/Legacy.git", aliases) == "new-org/modern"
    assert canonical_repo("cycle/a", aliases) in {"cycle/a", "cycle/b"}


def test_org_subproject_repo_hierarchy_and_rename_alias_handling() -> None:
    p1 = Project("p1", "org:osgeo", 2023, "PostGIS raster", "spatial index", ("c", "gis", "sql"))
    p2 = Project("p2", "org:osgeo", 2024, "PostGIS topology", "routing", ("c", "gis"))
    p3 = Project("p3", "org:osgeo", 2024, "QGIS styling", "vector rendering", ("c++", "qt"))
    links = [
        Link(p1, "postgis/old-postgis"),
        Link(p2, "postgis/postgis"),
        Link(p3, "qgis/qgis"),
    ]
    aliases = {"postgis/old-postgis": "postgis/postgis"}
    hierarchy = build_hierarchy(
        "org:osgeo",
        links,
        [_facts("postgis/postgis"), _facts("qgis/qgis")],
        repo_aliases=aliases,
        org_aliases=("OSGeo",),
    )
    assert hierarchy.org == "org:osgeo"
    assert hierarchy.repo_to_subproject["postgis/postgis"] == "postgis"
    assert hierarchy.repo_to_subproject["qgis/qgis"] == "qgis"
    counts = {sp.slug: sp.verified_projects for sp in hierarchy.subprojects}
    assert counts == {"postgis": 2, "qgis": 1}

    mapper = Mapper(
        {"org:osgeo": links},
        {"org:osgeo": [name_only("postgis/old-postgis"), name_only("postgis/postgis"), name_only("qgis/qgis")]},
        repo_aliases=aliases,
        org_aliases={"org:osgeo": ("OSGeo",)},
    ).fit()
    # Query referencing the old repo name or structured prefix resolves to the canonical repo.
    q = Project(
        "q1",
        "org:osgeo",
        2025,
        "[PostGIS] Faster raster tiles",
        "Builds on postgis/old-postgis with spatial SQL.",
        ("c", "gis", "sql"),
    )
    guesses = mapper.rank(q)
    assert guesses[0].repo == "postgis/postgis"
    assert guesses[0].subproject == "postgis"


def test_multiple_repo_urls_title_prefixes_and_historical_tag_overlap() -> None:
    hints = extract_subproject_hints(
        Project(
            "q",
            "org:psf",
            2025,
            "[SymPy] Symbolic integration",
            "Uses https://sympy.github.io/sympy and https://pypi.org/project/mpmath",
            ("python", "math"),
        )
    )
    assert "sympy" in hints
    assert "mpmath" in hints

    # Train purely with name_only stubs (no GitHub stars/descriptions/topics -> prospective setting).
    train_links = [
        Link(Project(f"a{i}", "org:umbrella", 2023, "Compiler pass", "ir", ("llvm", "c++", "compiler")), "u/comp")
        for i in range(6)
    ] + [
        Link(Project(f"b{i}", "org:umbrella", 2023, "Web dashboard", "ui", ("typescript", "react", "css")), "u/web")
        for i in range(6)
    ]
    mapper = Mapper(
        {"org:umbrella": train_links},
        {"org:umbrella": [name_only("u/comp"), name_only("u/web")]},
    ).fit()
    # Ambiguous title/summary, distinguished cleanly by historical tech/topic tag overlap alone.
    query = Project("q2", "org:umbrella", 2024, "Next milestone", "General overhaul", ("typescript", "react", "css"))
    guesses = mapper.rank(query)
    assert guesses[0].repo == "u/web"


def test_zero_temporal_leakage_with_aliases_and_subprojects() -> None:
    history = [
        Link(Project("p1", "org:x", 2022, "Alpha parser", "fast parser", ("rust", "parser")), "x/alpha"),
        Link(Project("p2", "org:x", 2023, "Beta server", "http server", ("go", "http")), "x/beta"),
        Link(Project("p3", "org:x", 2023, "Alpha lexer", "lexer speed", ("rust", "parser")), "x/alpha"),
    ]
    query = Project("q2024", "org:x", 2024, "[Alpha] New syntax", "rust parser work", ("rust", "parser"))

    def train_before(all_links: list[Link], all_org_aliases: dict[str, list[tuple[int, str]]], cutoff: int) -> Mapper:
        past = [link for link in all_links if link.project.year < cutoff]
        by_org = {"org:x": past}
        cands = {"org:x": [name_only(r) for r in sorted({link.repo for link in past})]}
        aliases = {
            org: tuple(sorted({name for yr, name in entries if yr < cutoff}))
            for org, entries in all_org_aliases.items()
        }
        return Mapper(by_org, cands, org_aliases=aliases).fit()

    base_aliases = {"org:x": [(2022, "Org X")]}
    clean = train_before(history, base_aliases, 2024)
    poisoned = train_before(
        [
            *history,
            Link(query, "x/future-secret"),
            Link(Project("p5", "org:x", 2025, "Gamma", "secret", ("rust",)), "x/gamma"),
        ],
        {"org:x": [(2022, "Org X"), (2024, "Secret Future Alias")]},
        2024,
    )
    assert clean.weights == poisoned.weights
    assert clean.rank(query) == poisoned.rank(query)
    assert {g.repo for g in poisoned.rank(query)} == {"x/alpha", "x/beta"}


def test_subprojects_service_keeps_verified_counts_strictly_separate_from_guesses(monkeypatch) -> None:
    card = SimpleNamespace(id="umbrella", name="Umbrella Org", website=None, ideas_url=None)
    unlinked_proj = SimpleNamespace(
        id="u1",
        title="[Widget] Add feature",
        summary="Work on umbrella/widget",
        tags=("python",),
        evidence=42,
        year=2026,
        code_url=None,
    )
    monkeypatch.setattr(subprojects, "find", lambda *_: card)
    monkeypatch.setattr(subprojects, "archive_page", lambda _: "https://archive.test/umbrella")
    monkeypatch.setattr(
        subprojects,
        "linked_repositories",
        lambda *_: {
            "projects": 1,
            "linked": 0,
            "left_out": {},
            "other_hosts": {},
            "repo_aliases": {},
            "subprojects": [],
            "repositories": [],
        },
    )
    monkeypatch.setattr(subprojects, "past_projects", lambda *_: [unlinked_proj])
    out = subprojects.subprojects(None, "umbrella")
    assert out["linked"] == 0
    assert out["total"] == 0
    assert out["subprojects"] == []
    assert out["experimental"] is True
    assert out["unlinked"][0]["status"] == "experimental"
    assert out["unlinked"][0]["candidates"][0]["repo"] == "umbrella/widget"
