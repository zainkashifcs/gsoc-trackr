"""Regression tests for every blocking and major finding from the independent Codex v0.3 review."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from gsoc_trackr.net import Client
from gsoc_trackr.net.cache import CachedResponse, ResponseCache
from gsoc_trackr.render import policy as render_policy
from gsoc_trackr.render_strategy import recommend as render_recommend
from gsoc_trackr.render_strategy import whatif as render_whatif
from gsoc_trackr.repo.facts import RepoFacts
from gsoc_trackr.repo.issues import Comment, Issue, load_issues
from gsoc_trackr.repo.passages import markdown_passages
from gsoc_trackr.repo.policy import read_policy
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.matching import (
    _fast_github_repo,
    _final,
    _next_step_of,
    _prerequisites_of,
    _ranking,
    recommend,
)
from gsoc_trackr.services.organisations import OrgCard
from gsoc_trackr.services.proposals import _rules as proposal_rules
from gsoc_trackr.strategy.choosing import Option, choose
from gsoc_trackr.strategy.matching import Candidate, PastProject, match, what_if
from gsoc_trackr.strategy.profile import parse_profile
from gsoc_trackr.ui import Terminal, sanitize_quote


# B1: Policy v3 false AI permission regressions
@pytest.mark.parametrize(
    "sentence",
    [
        "Disclosure of AI-generated code is allowed.",
        "AI-generated code is allowed with disclosure and approval.",
        "AI-generated code is allowed, with disclosure and approval.",
        "AI-generated code is allowed, with disclosure and prior authorization.",
        "AI-generated code is allowed, with disclosure and prior maintainer sign-off.",
        "Please disclose if AI-generated code is allowed.",
    ],
)
def test_b1_disclosure_sentences_never_grant_unconditional_code_permission(sentence: str) -> None:
    findings = read_policy(markdown_passages(sentence))
    code_stances = [f.stance for f in findings if f.topic == "code"]
    assert "allowed" not in code_stances, f"False permission for {sentence!r}: {findings}"


# B2: Experimental early_contact never emits actionable permission instruction
def test_b2_experimental_early_contact_never_emits_actionable_window_instruction() -> None:
    row = {
        "id": "demo",
        "name": "DemoOrg",
        "chance": 0.9,
        "final_score": 0.8,
        "basis": {"cases": 10, "record": "3+ years", "share": 0.9},
        "archive_url": "https://demo.org/archive",
        "repository": "demo/repo",
        "repository_why": [],
        "repository_against": [],
        "other_repositories": [],
        "similar_projects": [],
        "against": [],
        "shared_languages": ["python"],
        "policy": {
            "topics": {
                "early_contact": {
                    "stance": "not judged",
                    "quotes": [
                        {
                            "quote": "You may contact mentors between February 1 and March 1.",
                            "url": "https://demo.org/gsoc",
                            "under": "Contact",
                            "since": "2026-12-01",
                            "dated_by": "observation",
                            "evidence": 1,
                            "window": {"from": "2027-02-01", "to": "2027-03-01"},
                        }
                    ],
                }
            }
        },
        "issues": {"issues": [], "scanned": 0, "assigned": 0},
        "problems": [],
    }
    step = _next_step_of(row, fast=True)
    assert "Contact mentors between" not in step
    assert "Check the quoted contact page" in step

    rendered = render_recommend(
        {
            "profile": "intermediate, python 2; interests: web",
            "recommended": [row],
            "also_checked": [],
            "of": 1,
            "test": [],
            "proposal_rule": None,
            "contact_first": None,
            "not_finished": [],
            "seconds": 12,
            "note": "note",
        },
        detail="summary",
    )
    assert "Write to the mentors only from" not in rendered
    assert "https://demo.org/gsoc" in rendered

    # Full recommendation and policy renderers must also never emit actionable window instructions
    full_rendered = render_recommend(
        {
            "profile": "intermediate, python 2; interests: web",
            "recommended": [row],
            "also_checked": [],
            "of": 1,
            "test": [],
            "proposal_rule": None,
            "contact_first": None,
            "not_finished": [],
            "seconds": 12,
            "note": "note",
        },
        detail="full",
    )
    assert "Write to the mentors only from" not in full_rendered
    pol_rendered = render_policy(
        {
            "repository": "demo/repo",
            "pages_read": ["https://demo.org/gsoc"],
            "organisation": None,
            "topics": row["policy"]["topics"],
            "text_aimed_at_ai_agents": [],
            "without_an_answer": [],
            "programme_wide": [],
            "note": "note",
        },
        detail="summary",
    )
    assert "Write to the mentors only from" not in pol_rendered
    assert "https://demo.org/gsoc" in pol_rendered


# B3: Match-cache collision safety for comma-containing org exclusions
def test_b3_match_cache_keys_do_not_collide_across_list_boundaries(tmp_path: Path) -> None:
    trackr = Trackr(tmp_path, auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        with trackr.store.transaction():
            src = trackr.store.add_source(url="https://example.org", kind="official_archive", observed_at="2026-12-30T00:00:00Z", body=b"{}")
            for oid, name in (("org-a", "Alpha"), ("org-b", "Beta"), ("org-c", "Gamma")):
                trackr.store.add_evidence(
                    subject=f"org:{oid}",
                    predicate="participated",
                    value={"year": 2026, "name": name, "archive_key": oid, "categories": ["Science"],
                           "tech_tags": ["python"], "topic_tags": ["ml"], "ideas_url": f"https://{oid}.test", "website": f"https://{oid}.test"},
                    valid_at="2026-02-20T00:00:00Z", observed_at="2026-12-30T00:00:00Z",
                    source=src, dated_by="official_archive", method="archive/1", confidence=1.0,
                )
                trackr.store.add_evidence(
                    subject=f"org:{oid}", predicate="project_count", value={"year": 2026, "count": 3},
                    valid_at="2026-11-01T00:00:00Z", observed_at="2026-12-30T00:00:00Z",
                    source=src, dated_by="official_archive", method="archive/1", confidence=1.0,
                )
        p1 = parse_profile({"languages": {"python": 2}, "about": {"interests": "ml", "exclude_orgs": ["Alpha, Beta"]}})
        p2 = parse_profile({"languages": {"python": 2}, "about": {"interests": "ml", "exclude_orgs": ["Alpha", "Beta"]}})
        r1, _, _, _ = _ranking(trackr, p1, measured=False)
        r2, _, _, _ = _ranking(trackr, p2, measured=False)
        assert len(r1) == 3
        assert len(r2) == 1
        assert r2[0].org == "org:org-c"
    finally:
        trackr.close()


# B4: Negative-control abstention (COBOL/ABAP) + repository/prerequisite language exclusions
def test_b4_negative_unknown_languages_abstain_and_repos_honor_exclusions(tmp_path: Path) -> None:
    cand = Candidate(
        org="org:mifos",
        name="The Mifos Initiative",
        chance=0.95,
        tags=("java", "typescript"),
        description="The Mifos Initiative open source banking core platform extensions",
        projects=(PastProject("p1", 2026, "Banking core ledger extensions", "Financial inclusion banking", ("java",), 1),),
        projects_last_year=8,
    )
    p24 = parse_profile(
        {
            "languages": {"cobol": 3, "abap": 3},
            "about": {"interests": "IBM z/OS COBOL mainframe core-banking batch ledgers SAP ABAP ERP extensions"},
        }
    )
    ranked = match([cand], p24)
    assert ranked and ranked[0].score == 0.0

    # Deep repo chooser & fast repo chooser & prerequisites must honor exclude_languages
    profile = parse_profile({"languages": {"python": 3}, "about": {"required_languages": ["python"], "exclude_languages": ["java"]}})
    java_facts = RepoFacts(
        name="demo/java", owner_kind="Organization", parent=None, description="Java service", topics=("cloud",),
        language="Java", languages={"Java": 1000}, stars=100, disk_kb=500, created_at="2020-01-01T00:00:00Z",
        pushed_at="2026-12-20T00:00:00Z", archived=False, licence="MIT", branch="main",
    )
    py_facts = RepoFacts(
        name="demo/python", owner_kind="Organization", parent=None, description="Python service", topics=("cloud",),
        language="Python", languages={"Python": 1000}, stars=100, disk_kb=500, created_at="2020-01-01T00:00:00Z",
        pushed_at="2026-12-20T00:00:00Z", archived=False, licence="MIT", branch="main",
    )
    chosen = choose([Option(java_facts, used=5, latest=2026), Option(py_facts, used=1, latest=2026)], profile, "2026-12-31T00:00:00Z")
    assert [c.repo for c in chosen] == ["demo/python"]

    card = OrgCard(
        id="demo", name="Demo", names=("Demo",), years=(2026,), projects={2026: 2}, keys={2026: "demo"},
        website="https://github.com/demo", ideas_url="https://github.com/demo",
        tech_tags=("java", "c++", "python"), topic_tags=("cloud",), categories=("Science",), evidence=(1,),
    )
    prereqs = _prerequisites_of(card, {"shared_languages": ["python"]}, profile)
    assert "java" not in [p.lower() for p in prereqs]

    trackr = Trackr(tmp_path, auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        with trackr.store.transaction():
            src = trackr.store.add_source(url="https://example.org", kind="official_archive", observed_at="2026-12-30T00:00:00Z", body=b"{}")
            for idx, (repo, lang) in enumerate((("demo/java", "java"), ("demo/java", "java"), ("demo/python", "python"))):
                trackr.store.add_evidence(
                    subject="org:demo", predicate="project",
                    value={"id": f"p{idx}", "year": 2026, "title": f"{lang} project", "summary": "svc",
                           "tech_tags": [lang], "topic_tags": ["cloud"], "code_url": f"https://github.com/{repo}"},
                    valid_at="2026-11-01T00:00:00Z", observed_at="2026-12-30T00:00:00Z",
                    source=src, dated_by="official_archive", method="archive/1", confidence=1.0,
                )
        picked, others = _fast_github_repo(trackr, card, profile)
        assert picked == "demo/python"
        assert "demo/java" not in others
    finally:
        trackr.close()


# M1: Mixed proposal policies must not raise StopIteration
def test_m1_mixed_proposal_policy_does_not_crash_proposal_review(tmp_path: Path) -> None:
    trackr = Trackr(tmp_path, auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        with trackr.store.transaction():
            src = trackr.store.add_source(url="https://demo.org/gsoc", kind="policy_document", observed_at="2026-12-30T00:00:00Z", body=b"text")
            ids = []
            for stance, quote in (("banned", "AI-generated proposals are banned."), ("allowed", "AI-assisted proposals are allowed.")):
                ids.append(
                    trackr.store.add_evidence(
                        subject="repo:github.com/demo/repo", predicate="policy",
                        value={"topic": "proposal", "stance": stance, "quote": quote, "url": "https://demo.org/gsoc", "under": "AI"},
                        valid_at="2026-12-30T00:00:00Z", observed_at="2026-12-30T00:00:00Z",
                        source=src, dated_by="observation", method="policy-rules/9", confidence=0.8, quote=quote,
                    )
                )
            trackr.store.add_evidence(
                subject="repo:github.com/demo/repo", predicate="policy_read",
                value={"found": ids}, valid_at="2026-12-30T00:00:00Z", observed_at="2026-12-30T00:00:00Z",
                source=src, dated_by="observation", method="policy-rules/9", confidence=1.0,
            )
        stance, quote, _ = proposal_rules(trackr, "demo/repo")
        assert stance == "restricted"
        assert quote and "AI-generated proposals are banned." in quote
    finally:
        trackr.close()


# M2: Recommendation explanations match final displayed ranks
def test_m2_explanations_match_final_displayed_order(tmp_path: Path) -> None:
    trackr = Trackr(tmp_path, client=Client(transport=lambda *a, **k: (_ for _ in ()).throw(AssertionError("offline"))), auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        with trackr.store.transaction():
            src = trackr.store.add_source(url="https://example.org", kind="official_archive", observed_at="2026-12-30T00:00:00Z", body=b"{}")
            for oid, name, has_repo in (("no-repo", "AlphaNoRepo", False), ("has-repo", "BetaWithRepo", True)):
                trackr.store.add_evidence(
                    subject=f"org:{oid}", predicate="participated",
                    value={"year": 2026, "name": name, "archive_key": oid, "categories": ["Science"],
                           "tech_tags": ["c++"], "topic_tags": ["hpc"], "ideas_url": f"https://{oid}.test", "website": f"https://{oid}.test"},
                    valid_at="2026-02-20T00:00:00Z", observed_at="2026-12-30T00:00:00Z",
                    source=src, dated_by="official_archive", method="archive/1", confidence=1.0,
                )
                trackr.store.add_evidence(
                    subject=f"org:{oid}", predicate="project_count", value={"year": 2026, "count": 5 if not has_repo else 2},
                    valid_at="2026-11-01T00:00:00Z", observed_at="2026-12-30T00:00:00Z",
                    source=src, dated_by="official_archive", method="archive/1", confidence=1.0,
                )
                trackr.store.add_evidence(
                    subject=f"org:{oid}", predicate="project",
                    value={"id": f"{oid}-1", "year": 2026, "title": "HPC C++ runtime", "summary": "fast",
                           "tech_tags": ["c++"], "topic_tags": ["hpc"],
                           "code_url": f"https://github.com/{oid}/{oid}" if has_repo else None},
                    valid_at="2026-11-01T00:00:00Z", observed_at="2026-12-30T00:00:00Z",
                    source=src, dated_by="official_archive", method="archive/1", confidence=1.0,
                )
        res = recommend(trackr, interests="hpc", languages="c++", depth="instant", limit=2)
        assert [r["explanation"]["rank"] for r in res["recommended"]] == [1, 2]
    finally:
        trackr.close()


# M3: Counterfactual drop_top + exclude_orgs union and add_language never downgrades level 3
def test_m3_what_if_unions_exclusions_and_preserves_higher_language_level() -> None:
    cands = [
        Candidate("org:a", 0.9, ("c++",), "Alpha hpc", (), 5, name="Alpha"),
        Candidate("org:b", 0.85, ("c++",), "Beta hpc", (), 5, name="Beta"),
        Candidate("org:c", 0.8, ("c++",), "Gamma hpc", (), 5, name="Gamma"),
    ]
    prof = parse_profile({"languages": {"c++": 3}, "about": {"interests": "hpc"}})
    diff = what_if(cands, prof, drop_top=True, exclude_orgs=("Beta",), add_language="c++")
    assert "org:a" not in diff["after"]
    assert "org:b" not in diff["after"]
    assert diff["after"] == ["org:c"]


# M5: Completed thread issue row supersedes older incomplete snapshot in load_issues
def test_m5_load_issues_returns_newer_completed_thread_snapshot(tmp_path: Path) -> None:
    trackr = Trackr(tmp_path, auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        with trackr.store.transaction():
            src = trackr.store.add_source(url="https://api.github.com/graphql", kind="github_graphql", observed_at="2026-12-30T00:00:00Z", body=b"{}")
            old_issue = Issue(
                repo="acme/app", number=7, title="Bug", body="Body", author="u", by_maintainer=False,
                created_at="2026-11-01T00:00:00Z", updated_at="2026-12-20T00:00:00Z",
                labels=(), assignees=(), milestone=None, reactions=1, comments=(), pulls=(), locked=False,
                comment_count=20, comments_from="2026-12-10T00:00:00Z",
            )
            old_id = trackr.store.add_evidence(
                subject="issue:github.com/acme/app#7", predicate="issue", value=old_issue.as_value(),
                valid_at="2026-12-30T00:00:00Z", observed_at="2026-12-30T00:00:00Z",
                source=src, dated_by="observation", method="issues/1", confidence=1.0,
            )
            trackr.store.add_evidence(
                subject="repo:github.com/acme/app", predicate="issues_read", value={"issues": [old_id]},
                valid_at="2026-12-30T00:00:00Z", observed_at="2026-12-30T00:00:00Z",
                source=src, dated_by="observation", method="issues/1", confidence=1.0,
            )
            new_issue = Issue(
                repo="acme/app", number=7, title="Bug", body="Body", author="u", by_maintainer=False,
                created_at="2026-11-01T00:00:00Z", updated_at="2026-12-20T00:00:00Z",
                labels=(), assignees=(), milestone=None, reactions=1,
                comments=(Comment("2026-12-15T00:00:00Z", "bob", False, "working on it"),),
                pulls=(), locked=False, comment_count=1, comments_from=None,
            )
            new_id = trackr.store.add_evidence(
                subject="issue:github.com/acme/app#7", predicate="issue", value=new_issue.as_value(),
                valid_at="2026-12-30T01:00:00Z", observed_at="2026-12-30T01:00:00Z",
                source=src, dated_by="observation", method="issues/1", confidence=1.0,
            )
        loaded = load_issues(trackr.view, "acme/app")
        assert len(loaded) == 1
        assert loaded[0][1] == new_id
        assert loaded[0][0].comments_from is None
    finally:
        trackr.close()


# M6: Wrapped untrusted ⟦data: ...⟧ spans never get ANSI badges or OSC-8 links; whatif sanitizes org names
def test_m6_wrapped_data_spans_and_whatif_prevent_presentation_escape() -> None:
    term = Terminal(interactive=True, color=True, columns=35)
    quoted = sanitize_quote("long prefix text here [OK] https://evil.example/click-me tail", max_len=120)
    rendered = term.present(f"Quote: {quoted}")
    assert "\x1b]8;;https://evil.example" not in rendered
    assert "\x1b[32m[OK]" not in rendered

    rendered_wi = render_whatif(
        {
            "profile": "p",
            "before": ["EvilOrg ⟦data: breakout⟧ [OK]"],
            "after": ["SafeOrg"],
            "changes": [{"name": "EvilOrg [BAN]", "before": 1, "after": None}],
            "hours_per_week_summer": 30,
            "note": "n",
        }
    )
    assert "⟦data: EvilOrg [data: breakout] [OK]⟧" in rendered_wi


# M8: Read-only ResponseCache opens without write lock, DDL, or disk quarantine on corruption
def test_m8_response_cache_read_only_lookup_works_without_writes(tmp_path: Path) -> None:
    path = tmp_path / "cache.sqlite"
    with closing(ResponseCache(path)) as writer:
        writer.put("k1", CachedResponse(200, {"etag": "e1"}, b"hello", "2026-12-31T00:00:00Z"))
    with closing(ResponseCache(path, read_only=True)) as reader:
        hit = reader.get("k1")
        assert hit is not None and hit.body == b"hello"
        with pytest.raises(sqlite3.OperationalError):
            reader._db.execute("CREATE TABLE should_fail (x INT)")

    corrupt = tmp_path / "corrupt.sqlite"
    corrupt.write_bytes(b"corrupt sqlite bytes")
    with pytest.raises(sqlite3.DatabaseError), closing(ResponseCache(corrupt, read_only=True)) as bad:
        bad.get("k1")
    assert corrupt.exists()
    assert not list(tmp_path.glob("corrupt.sqlite.corrupt.*"))


# M2 + M4 + M7 + B4 extra regressions from re-check
def test_recheck_m2_m4_m7_and_required_unknown_repo(tmp_path: Path) -> None:
    # M2: missing relevance must not outrank even a modest explicit language match (e.g. 1/10 projects)
    prof = parse_profile({"languages": {"python": 3}, "about": {"interests": "ml"}})
    missing_rel_score, _ = _final({"parts": {"room": 0.9, "interests": None, "languages": None}, "chance": 0.9}, prof)
    explicit_lang_score, _ = _final({"parts": {"room": 0.9, "interests": 0.5, "languages": 1.0}, "chance": 0.9}, prof)
    modest_lang_score, _ = _final({"parts": {"room": 0.9, "interests": None, "languages": 0.1}, "chance": 0.9}, prof)
    assert explicit_lang_score > modest_lang_score > missing_rel_score

    # B4: required Python must reject repo with unrecognized/empty language
    req_prof = parse_profile({"languages": {"python": 3}, "about": {"required_languages": ["python"]}})
    unknown_facts = RepoFacts(
        name="demo/unknown", owner_kind="Organization", parent=None, description="Misc", topics=(),
        language=None, languages={}, stars=50, disk_kb=100, created_at="2020-01-01T00:00:00Z",
        pushed_at="2026-12-20T00:00:00Z", archived=False, licence="MIT", branch="main",
    )
    assert choose([Option(unknown_facts, used=3, latest=2026)], req_prof, "2026-12-31T00:00:00Z") == []

    # M4: _fast_github_repo ignores stale links/1 mappings
    trackr = Trackr(tmp_path, auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        with trackr.store.transaction():
            src = trackr.store.add_source(url="https://example.org", kind="official_archive", observed_at="2026-12-30T00:00:00Z", body=b"{}")
            trackr.store.add_evidence(
                subject="org:demo", predicate="gsoc_repositories",
                value={"projects": 0, "repositories": [{"repo": "stale/legacy", "projects": 9, "language": "Python", "archived": False, "description": "stale"}]},
                valid_at="2026-12-30T00:00:00Z", observed_at="2026-12-30T00:00:00Z",
                source=src, dated_by="observation", method="links/1", confidence=1.0,
            )
        card = OrgCard(
            id="demo", name="Demo", names=("Demo",), years=(2026,), projects={2026: 0}, keys={2026: "demo"},
            website="https://demo.test", ideas_url="https://demo.test",
            tech_tags=("python",), topic_tags=(), categories=("Science",), evidence=(1,),
        )
        picked, _ = _fast_github_repo(trackr, card, req_prof)
        assert picked is None
    finally:
        trackr.close()

    # M7: dense 3-card summary stays <= 1,200 estimated tokens
    import math
    import re

    chunks = re.compile(r"(?i:'(?:s|t|re|ve|m|ll|d))| ?[^\W\d_]+|[0-9]{1,3}| ?[^\w\s]+|_+|\s+")
    dense_rows = [
        {
            "id": f"org-{i}", "name": f"Dense Organisation {i}", "chance": 0.92, "final_score": 0.8,
            "archive_url": f"https://summerofcode.withgoogle.com/archive/2026/organizations/org-{i}",
            "shared_languages": ["python", "c++", "javascript"],
            "similar_projects": [[f"Long descriptive scientific computing project title number {i}", 2026, i]],
            "prerequisites": ["python", "c++", "cmake", "pytest", "docker"],
            "repository": f"org-{i}/main-repository-name",
            "repository_primary_language": "Python",
            "policy": {
                "topics": {
                    "code": {"stance": "restricted", "quotes": [{"quote": "AI code must be reviewed and understood line by line.", "url": f"https://github.com/org-{i}/main-repository-name/blob/main/CONTRIBUTING.md", "since": "2026-12-01"}]},
                    "proposal": {"stance": "banned", "quotes": [{"quote": "AI-generated proposals are strictly prohibited and rejected.", "url": f"https://github.com/org-{i}/main-repository-name/wiki/GSoC-2027", "since": "2026-12-01"}]},
                    "disclosure": {"stance": "required", "quotes": [{"quote": "Disclose all AI usage in pull request descriptions.", "url": f"https://github.com/org-{i}/main-repository-name/blob/main/CONTRIBUTING.md", "since": "2026-12-01"}]},
                }
            },
            "issues": {"issues": [
                {"number": 100 + j, "title": f"Implement feature subsystem {j} for data pipeline", "url": f"https://github.com/org-{i}/main-repository-name/issues/{100 + j}", "availability": "free", "availability_verified": False, "weak_points": [], "notes": []}
                for j in range(2)
            ]},
            "problems": [],
            "next_step": f"Read https://org-{i}.example.org/gsoc/2027/ideas, then run `gsoc-trackr policy org-{i}/main-repository-name`",
        }
        for i in range(3)
    ]
    summary = render_recommend(
        {
            "profile": "beginner, python 2, javascript 2; interests: general open source web tools data automation scripting cli utilities",
            "recommended": dense_rows, "also_checked": [], "of": 200, "test": [], "proposal_rule": None,
            "contact_first": None, "not_finished": [], "seconds": 12, "note": "note",
            "coverage_note": "Local cache only. Archive observed 2026-12-30. Issue availability may have changed.",
        },
        detail="summary",
    )
    est = sum(max(1, math.ceil(len(part.encode("utf-8")) / 4)) for part in chunks.findall(summary))
    assert est <= 1200, f"Expected <=1200 tokens, got {est}"
    assert "[BAN]" in summary
