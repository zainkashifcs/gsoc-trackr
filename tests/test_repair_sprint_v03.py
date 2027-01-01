"""Unit and integration tests for the v0.3 recommendation-quality repair sprint."""

from __future__ import annotations

import json
from pathlib import Path

from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.render_strategy import recommend as render_recommend
from gsoc_trackr.repo.passages import markdown_passages
from gsoc_trackr.repo.policy import read_policy, summarise
from gsoc_trackr.repo.policy_sources import repository_documents
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.matching import _fast_issues, _fast_policy, _next_step_of
from gsoc_trackr.services.organisations import OrgCard
from gsoc_trackr.strategy.profile import parse_profile


def _stances(text: str, url: str = "https://github.com/acme/demo/blob/HEAD/CONTRIBUTING.md") -> dict[str, str]:
    findings = read_policy(markdown_passages(text))
    return {topic: info["stance"] for topic, info in summarise(findings, url).items()}


def _card(
    org_id: str = "acme",
    *,
    ideas_url: str = "https://acme.example/gsoc-2027",
    website: str = "https://acme.example",
) -> OrgCard:
    return OrgCard(
        id=org_id,
        name="Acme Project",
        names=("Acme Project",),
        years=(2025, 2026),
        projects={2025: 4, 2026: 5},
        keys={2025: org_id, 2026: org_id},
        website=website,
        ideas_url=ideas_url,
        tech_tags=("python", "rust"),
        topic_tags=("systems",),
        categories=("Programming languages",),
        evidence=(1,),
    )


def test_fast_policy_discovers_ideas_page_org_github_and_pr_template_with_applicability(tmp_path: Path) -> None:
    def transport(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        if url == "https://raw.githubusercontent.com/acme/widget/HEAD/.github/PULL_REQUEST_TEMPLATE.md":
            md = "<!-- You must disclose any AI tools used in your pull request. -->\n"
            return RawResponse(200, {"content-type": "text/plain"}, md.encode())
        if url == "https://raw.githubusercontent.com/acme/.github/HEAD/AI_POLICY.md":
            md = "AI-generated code is prohibited across Acme repositories.\n"
            return RawResponse(200, {"content-type": "text/plain"}, md.encode())
        if url == "https://acme.example/gsoc-2027":
            html = "<html><body><h1>GSoC 2027 Ideas</h1><p>GSoC proposals written by AI will be rejected.</p></body></html>"
            return RawResponse(200, {"content-type": "text/html"}, html.encode())
        return RawResponse(404, {}, b"not found")

    trackr = Trackr(tmp_path, client=Client(transport=transport), auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        pol = _fast_policy(trackr, "acme/widget", until=9e12, card=_card(), other_repos=("acme/a", "acme/b"))
        assert pol is not None
        assert pol["rules_found"] is True
        assert pol["uncertainty"] is None
        assert pol["topics"]["code"]["stance"] == "banned"
        assert pol["topics"]["code"]["quotes"][0]["applicability"] == "organisation_wide"
        assert pol["topics"]["proposal"]["stance"] == "banned"
        assert pol["topics"]["proposal"]["quotes"][0]["applicability"] == "gsoc_ideas_page"
        assert pol["topics"]["disclosure"]["stance"] == "required"
        assert pol["topics"]["disclosure"]["quotes"][0]["applicability"] == "umbrella_subproject"
    finally:
        trackr.close()


def test_fast_policy_follows_one_hop_policy_link_and_reports_explicit_uncertainty_when_empty(tmp_path: Path) -> None:
    def transport_linked(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        if url == "https://raw.githubusercontent.com/acme/widget/HEAD/CONTRIBUTING.md":
            md = "# Contributing\n\nPlease read our [AI Policy](https://acme.example/ai-policy.md) before opening a PR.\n"
            return RawResponse(200, {"content-type": "text/plain"}, md.encode())
        if url == "https://acme.example/ai-policy.md":
            md = "You may use AI-assisted coding only if you review, understand, and test every line.\n"
            return RawResponse(200, {"content-type": "text/plain"}, md.encode())
        return RawResponse(404, {}, b"not found")

    trackr = Trackr(tmp_path / "linked", client=Client(transport=transport_linked), auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        pol = _fast_policy(trackr, "acme/widget", until=9e12, card=_card(ideas_url=""))
        assert pol is not None
        assert pol["topics"]["code"]["stance"] == "restricted"
        assert any("ai-policy.md" in u for u in pol["checked_urls"])
    finally:
        trackr.close()

    def transport_empty(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        if url == "https://raw.githubusercontent.com/acme/quiet/HEAD/CONTRIBUTING.md":
            return RawResponse(200, {"content-type": "text/plain"}, b"# Contributing\n\nRun pytest before pushing.\n")
        return RawResponse(404, {}, b"not found")

    trackr2 = Trackr(tmp_path / "empty", client=Client(transport=transport_empty), auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        pol2 = _fast_policy(trackr2, "acme/quiet", until=9e12, card=_card(ideas_url=""))
        assert pol2 is not None
        assert pol2["rules_found"] is False
        assert pol2["checked_urls"] == ["https://github.com/acme/quiet/blob/HEAD/CONTRIBUTING.md"]
        assert pol2["uncertainty"] and "absence does not imply permission" in pol2["uncertainty"]
    finally:
        trackr2.close()


def test_fast_policy_works_without_github_repo_when_ideas_url_exists(tmp_path: Path) -> None:
    def transport(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        if url == "https://acme.example/gsoc-2027":
            html = "<html><body><h1>GSoC 2027</h1><p>Applicants must not use LLMs to write proposals.</p></body></html>"
            return RawResponse(200, {"content-type": "text/html"}, html.encode())
        return RawResponse(404, {}, b"not found")

    trackr = Trackr(tmp_path, client=Client(transport=transport), auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        pol = _fast_policy(trackr, None, until=9e12, card=_card())
        assert pol is not None
        assert pol["topics"]["proposal"]["stance"] == "banned"
        assert pol["topics"]["proposal"]["quotes"][0]["applicability"] == "gsoc_ideas_page"
    finally:
        trackr.close()


def test_fast_issues_detects_open_pr_conflicts_with_zero_extra_calls(tmp_path: Path) -> None:
    calls = {"count": 0}
    payload = [
        {
            "number": 101,
            "title": "Fix sparse solver convergence",
            "state": "open",
            "html_url": "https://github.com/acme/widget/issues/101",
            "updated_at": "2026-12-30T10:00:00Z",
            "labels": [{"name": "bug"}],
        },
        {
            "number": 102,
            "title": "Add sparse solver benchmark",
            "state": "open",
            "html_url": "https://github.com/acme/widget/issues/102",
            "updated_at": "2026-12-29T10:00:00Z",
            "labels": [{"name": "enhancement"}],
        },
        {
            "number": 150,
            "title": "Solve convergence bug",
            "body": "Fixes #101 with damped iteration.",
            "state": "open",
            "pull_request": {"url": "https://api.github.com/repos/acme/widget/pulls/150"},
            "updated_at": "2026-12-30T12:00:00Z",
        },
    ]

    def transport(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        calls["count"] += 1
        assert "per_page=40" in url
        return RawResponse(200, {"content-type": "application/json"}, json.dumps(payload).encode())

    trackr = Trackr(tmp_path, client=Client(transport=transport), auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        who = parse_profile({"languages": {"python": 3}, "about": {"interests": "sparse solver"}})
        report, warn = _fast_issues(trackr, "acme/widget", who, until=9e12)
        assert warn is None and report is not None
        assert calls["count"] == 1
        # Unconflicted issue #102 must rank ahead of PR-conflicted issue #101.
        assert [i["number"] for i in report["issues"]] == [102, 101]
        assert report["issues"][0]["availability_status"] == "unknown"
        assert report["issues"][1]["availability"] == "taken"
        assert report["issues"][1]["availability_status"] == "active_implementation"
        assert "#150" in report["issues"][1]["reasons"][0]
    finally:
        trackr.close()


def test_render_summary_surfaces_ideas_url_applicability_pr_warning_and_explicit_uncertainty() -> None:
    row = {
        "id": "acme",
        "name": "Acme Project",
        "chance": 0.92,
        "final_score": 0.85,
        "basis": {"cases": 20, "record": "3+ years", "share": 0.92},
        "archive_url": "https://summerofcode.withgoogle.com/programs/2026/organizations/acme",
        "ideas_url": "https://acme.example/gsoc-2027",
        "repository": "acme/widget",
        "repository_why": ["mostly Python"],
        "repository_against": [],
        "other_repositories": [],
        "similar_projects": [["Sparse matrix solver", 2026, 1]],
        "against": [],
        "shared_languages": ["python"],
        "policy": {
            "topics": {
                "code": {"stance": "not stated", "experimental": False, "quotes": []},
                "proposal": {"stance": "not stated", "experimental": False, "quotes": []},
            },
            "checked_urls": ["https://github.com/acme/widget/blob/HEAD/CONTRIBUTING.md"],
            "pages_read": ["https://github.com/acme/widget/blob/HEAD/CONTRIBUTING.md"],
            "rules_found": False,
            "uncertainty": "No AI policy found in 1 checked page(s).",
            "read_at": "2026-12-31T00:00:00Z",
        },
        "issues": {
            "scanned": 1,
            "assigned": 0,
            "availability_verified": False,
            "issues": [
                {
                    "number": 101,
                    "title": "Fix solver",
                    "url": "https://github.com/acme/widget/issues/101",
                    "availability": "taken",
                    "availability_status": "active_implementation",
                    "availability_verified": False,
                    "reasons": ["open PR #150 references this issue"],
                    "weak_points": [],
                    "notes": [],
                }
            ],
        },
        "problems": [],
        "next_step": _next_step_of(
            {"id": "acme", "repository": "acme/widget", "ideas_url": "https://acme.example/gsoc-2027", "policy": {"rules_found": False}},
            fast=True,
        ),
    }
    text = render_recommend(
        {
            "profile": "intermediate, python 3; interests: sparse matrices",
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
    assert "Ideas: https://acme.example/gsoc-2027" in text
    assert "[UNK] Policy: none stated in 1 checked doc(s)" in text
    assert "[WARN] (open PR #150 references this issue) #101" in text


def test_policy_v10_structural_fixes_and_zero_false_permissions() -> None:
    # Non-AI build tools must not trigger false disclosure: required.
    non_ai = _stances("Please describe the build tools used in your pull request.")
    assert non_ai["disclosure"] == "not stated"

    # Newcomer-contributor phrasing detected cleanly.
    newcomer_ban = _stances("First-time contributors must not submit AI-generated pull requests.")
    assert newcomer_ban["newcomer_issues"] == "banned"

    # Conditional newcomer policy settles to restricted (never allowed).
    newcomer_cond = _stances(
        "Do not dump raw AI slop on good first issues. "
        "When using AI on starter tasks, you must review and understand every line."
    )
    assert newcomer_cond["newcomer_issues"] == "restricted"

    # Conditional PR text policy settles to restricted (never allowed).
    pr_cond = _stances(
        "Do not submit AI-generated PR descriptions. "
        "When using AI to draft PR descriptions, you must review and edit every word."
    )
    assert pr_cond["pull_request_text"] == "restricted"


def test_repository_documents_falls_back_to_raw_files_when_tree_api_rate_limited() -> None:
    def transport(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        if "/git/trees/HEAD" in url:
            return RawResponse(403, {"content-type": "application/json"}, b'{"message": "API rate limit exceeded"}')
        if url == "https://raw.githubusercontent.com/acme/demo/HEAD/AI_POLICY.md":
            return RawResponse(200, {"content-type": "text/plain"}, b"AI-generated code is banned.\n")
        return RawResponse(404, {}, b"not found")

    docs = repository_documents(Client(transport=transport), "acme/demo")
    assert len(docs) == 1
    assert docs[0].path == "AI_POLICY.md"
    assert "AI-generated code is banned." in docs[0].body


def test_codex_b1_conditional_ai_permission_with_tools_and_prior_permission() -> None:
    sentence = "You may use AI to write code, but must list the tools used and secure prior permission."
    res = _stances(sentence)
    assert res["code"] == "restricted"
    assert res["disclosure"] == "required"


def test_codex_b2_newcomer_bans_survive_permissions_and_all_renderers() -> None:
    res = _stances("AI-generated code is allowed. New contributors must not use AI.")
    assert res["code"] == "restricted"
    assert res["newcomer_issues"] == "banned"

    row = {
        "id": "acme",
        "name": "Acme",
        "chance": 0.9,
        "final_score": 0.85,
        "basis": {"cases": 10, "record": "3+ years", "share": 0.9},
        "archive_url": "https://acme.example/archive",
        "ideas_url": "https://acme.example/ideas",
        "repository": "acme/widget",
        "repository_why": ["mostly Python"],
        "repository_against": [],
        "other_repositories": [],
        "similar_projects": [],
        "against": [],
        "shared_languages": ["python"],
        "policy": {
            "topics": {
                "code": {"stance": "allowed", "experimental": False, "quotes": [{"quote": "Code allowed.", "under": "", "url": "https://acme.example/p#L1", "permalink": "https://acme.example/p#L1", "since": "2026-12-01"}]},
                "pull_request_text": {"stance": "allowed", "experimental": False, "quotes": [{"quote": "PR text allowed.", "under": "", "url": "https://acme.example/p#L2", "permalink": "https://acme.example/p#L2", "since": "2026-12-01"}]},
                "proposal": {"stance": "allowed", "experimental": False, "quotes": [{"quote": "Proposal allowed.", "under": "", "url": "https://acme.example/p#L3", "permalink": "https://acme.example/p#L3", "since": "2026-12-01"}]},
                "newcomer_issues": {"stance": "banned", "experimental": False, "quotes": [{"quote": "New contributors must not use AI.", "under": "", "url": "https://acme.example/p#L4", "permalink": "https://acme.example/p#L4", "since": "2026-12-01"}]},
                "disclosure": {"stance": "required", "experimental": False, "quotes": [{"quote": "You must disclose AI.", "under": "", "url": "https://acme.example/p#L5", "permalink": "https://acme.example/p#L5", "since": "2026-12-01"}]},
                "early_contact": {"stance": "banned", "experimental": True, "quotes": [{"quote": "Do not contact mentors before March 1, 2027.", "under": "", "url": "https://acme.example/p#L6", "permalink": "https://acme.example/p#L6", "since": "2026-12-01", "window": {"from": "2027-03-01", "to": "2027-03-15"}}]},
            },
            "pages_read": ["https://acme.example/p"],
            "checked_urls": ["https://acme.example/p"],
            "rules_found": True,
            "uncertainty": None,
            "read_at": "2026-12-31T00:00:00Z",
        },
        "issues": {"scanned": 0, "assigned": 0, "issues": []},
        "problems": [],
        "next_step": "",
    }
    data = {
        "profile": "intermediate, python 3; interests: tools",
        "recommended": [row],
        "also_checked": [],
        "of": 1,
        "test": [],
        "proposal_rule": None,
        "contact_first": None,
        "not_finished": [],
        "seconds": 12,
        "note": "note",
    }
    summary = render_recommend(data, detail="summary")
    full = render_recommend(data, detail="full")
    # B2: bans and mandatory warnings must never be truncated behind [OK] permissions
    assert "[BAN] AI newcomer issues" in summary
    assert "[WARN] disclosure required" in summary
    assert "AI on newcomer issues, banned" in full
    # B4: experimental early_contact never emits actionable window instructions even when stance=banned
    assert "Write to the mentors only from" not in summary
    assert "Write to the mentors only from" not in full
    assert "Contact mentors between" not in _next_step_of(row, fast=False)


def test_codex_b3_fast_policy_stays_anonymous_ignores_hidden_links_and_non_docs(tmp_path: Path) -> None:
    seen_auth: list[str] = []
    seen_urls: list[str] = []

    def transport(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        seen_urls.append(url)
        if any(k.lower() == "authorization" for k in headers):
            seen_auth.append(url)
        if url == "https://raw.githubusercontent.com/acme/widget/HEAD/CONTRIBUTING.md":
            md = (
                "# Contributing\n"
                "<!-- [AI Policy](https://api.github.com/users/acme) -->\n"
                "[Other Policy](https://acme.unrelated.example/ai.md)\n"
                "[JSON Endpoint](https://acme.example/ai-policy.json)\n"
            )
            return RawResponse(200, {"content-type": "text/plain"}, md.encode())
        if url == "https://acme.example/ai-policy.json":
            return RawResponse(200, {"content-type": "application/json"}, b'{"bio":"AI-generated code is allowed."}')
        return RawResponse(404, {}, b"not found")

    client = Client(token="secret-token-123", transport=transport)
    trackr = Trackr(tmp_path, client=client, auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        pol = _fast_policy(trackr, "acme/widget", until=9e12, card=_card(ideas_url=""))
        assert not seen_auth
        assert not any("api.github.com" in u for u in seen_urls)
        assert not any("unrelated.example" in u for u in seen_urls)
        assert pol is not None
        assert pol["topics"]["code"]["stance"] == "not stated"
    finally:
        trackr.close()


def test_codex_m2_m3_m4_m5_m6_and_minors(tmp_path: Path) -> None:
    from gsoc_trackr.services.matching import _open_pr_references, _policy_applicability, _policy_summary

    # M2: [BAN] must never pair with an "allowed" quote even if the ban is a Markdown link.
    pol = _policy_summary(
        [
            {"topic": "code", "stance": "banned", "quote": "[AI code is banned](https://acme.example/ban)", "url": "https://acme.example/p", "permalink": "https://acme.example/p#L1"},
            {"topic": "code", "stance": "allowed", "quote": "AI-generated code is allowed.", "url": "https://acme.example/p2", "permalink": "https://acme.example/p2#L1"},
        ],
        ["https://acme.example/p", "https://acme.example/p2"],
        "2026-12-31T00:00:00Z",
    )
    assert pol["topics"]["code"]["stance"] == "banned"
    assert "banned" in pol["topics"]["code"]["quotes"][0]["quote"].lower()

    # M3: ignore fenced code blocks, HTML comments, and unrelated repos; match owner/repo#num.
    refs = _open_pr_references(
        [
            {
                "number": 200,
                "pull_request": {},
                "title": "Docs cleanup",
                "body": (
                    "```\nFixes #101\n```\n"
                    "<!-- Fixes #102 -->\n"
                    "See https://github.com/other/repo/issues/103\n"
                    "Fixes acme/widget#104\n"
                ),
            }
        ],
        "acme/widget",
    )
    assert 101 not in refs and 102 not in refs and 103 not in refs
    assert refs.get(104) == [200]

    # M4: bare 429 falls back immediately without sleeping under tokenless client.
    sleeps: list[float] = []

    def transport_429(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        if "/git/trees/HEAD" in url:
            return RawResponse(429, {"content-type": "application/json"}, b'{"message": "rate limit"}')
        if url == "https://raw.githubusercontent.com/acme/demo/HEAD/AI_POLICY.md":
            return RawResponse(200, {"content-type": "text/plain"}, b"AI-generated code is banned.\n")
        return RawResponse(404, {}, b"not found")

    docs = repository_documents(Client(transport=transport_429, sleep=sleeps.append), "acme/demo")
    assert len(docs) == 1 and sleeps == []

    # M5: 3 dense cards with multiple prohibitions, ideas URLs, and PR conflicts stay <= 1,200 estimated tokens.
    import math
    import re

    dense_cards = []
    for idx in range(3):
        dense_cards.append(
            {
                "id": f"org-{idx}",
                "name": f"Dense Organisation Number {idx}",
                "chance": 0.95,
                "final_score": 0.9,
                "basis": {"cases": 50, "record": "3+ years", "share": 0.95},
                "archive_url": f"https://summerofcode.withgoogle.com/archive/2026/organizations/dense-org-{idx}",
                "ideas_url": f"https://github.com/dense-org-{idx}/gsoc/blob/main/2027/ideas-list-and-guidelines.md",
                "repository": f"dense-org-{idx}/core-platform-repository",
                "repository_why": ["selected by language, interests and archived project links"],
                "repository_against": [],
                "other_repositories": [],
                "similar_projects": [[f"Distributed High Performance Runtime Optimization Engine {idx}", 2026, idx + 1]],
                "prerequisites": ["rust", "c++", "linux", "networking", "compilers"],
                "against": [],
                "shared_languages": ["rust", "c++"],
                "policy": {
                    "topics": {
                        "code": {"stance": "banned", "experimental": False, "quotes": [{"quote": "AI-generated code is strictly prohibited across all pull requests and repositories.", "url": f"https://github.com/dense-org-{idx}/core/blob/HEAD/AI_POLICY.md#L10", "permalink": f"https://github.com/dense-org-{idx}/core/blob/HEAD/AI_POLICY.md#L10", "since": "2026-12-31", "applicability": "repository"}]},
                        "proposal": {"stance": "banned", "experimental": False, "quotes": [{"quote": "Proposals generated or assisted by LLMs will be automatically disqualified.", "url": f"https://github.com/dense-org-{idx}/gsoc/blob/HEAD/GSOC.md#L22", "permalink": f"https://github.com/dense-org-{idx}/gsoc/blob/HEAD/GSOC.md#L22", "since": "2026-12-31", "applicability": "gsoc_ideas_page"}]},
                        "disclosure": {"stance": "required", "experimental": False, "quotes": [{"quote": "Contributors must explicitly disclose any AI assistance used during research.", "url": f"https://github.com/dense-org-{idx}/core/blob/HEAD/CONTRIBUTING.md#L45", "permalink": f"https://github.com/dense-org-{idx}/core/blob/HEAD/CONTRIBUTING.md#L45", "since": "2026-12-31", "applicability": "repository"}]},
                    },
                    "pages_read": [f"https://github.com/dense-org-{idx}/core/blob/HEAD/AI_POLICY.md"],
                    "checked_urls": [f"https://github.com/dense-org-{idx}/core/blob/HEAD/AI_POLICY.md"],
                    "rules_found": True,
                    "uncertainty": None,
                    "read_at": "2026-12-31T00:00:00Z",
                },
                "issues": {
                    "scanned": 10,
                    "assigned": 2,
                    "availability_verified": False,
                    "issues": [
                        {
                            "number": 900 + idx,
                            "title": f"Implement zero-copy async scheduler queue for runtime {idx}",
                            "url": f"https://github.com/dense-org-{idx}/core-platform-repository/issues/{900 + idx}",
                            "availability": "taken",
                            "availability_status": "active_implementation",
                            "availability_verified": False,
                            "reasons": [f"open PR #{950 + idx} references this issue (comment thread not fully scanned)"],
                            "weak_points": [],
                            "notes": [],
                        }
                    ],
                },
                "problems": [],
                "next_step": "Verify ideas page and issue thread before starting",
            }
        )
    rendered = render_recommend(
        {
            "profile": "advanced, rust 3, c++ 2; interests: distributed systems, low-latency compilers, async runtime",
            "recommended": dense_cards,
            "also_checked": [],
            "of": 3,
            "test": [],
            "proposal_rule": None,
            "contact_first": None,
            "not_finished": [],
            "seconds": 12,
            "coverage_note": "Fast tokenless mode: skipped GraphQL newcomer cohort metrics and comment-thread claim checks.",
            "note": "note",
        },
        detail="summary",
    )
    chunks = re.compile(r"(?i:'(?:s|t|re|ve|m|ll|d))| ?[^\W\d_]+|[0-9]{1,3}| ?[^\w\s]+|_+|\s+")
    est_tokens = sum(max(1, math.ceil(len(part.encode("utf-8")) / 4)) for part in chunks.findall(rendered))
    assert est_tokens <= 1200, f"Dense summary exceeded 1,200 tokens: {est_tokens}"
    assert rendered.count("[BAN] AI code") == 3
    assert rendered.count("[BAN] AI proposals") == 3

    # M6: stale cached allowed rule must be downgraded to uncertain and carry uncertainty.
    stale_pol = _policy_summary(
        [
            {
                "topic": "code",
                "stance": "allowed",
                "quote": "AI code is allowed.",
                "url": "https://acme.example/p",
                "permalink": "https://acme.example/p#L1",
                "uncertainty": "The source could not be revalidated.",
            }
        ],
        ["https://acme.example/p"],
        "2026-12-31T00:00:00Z",
        stale_urls=["https://acme.example/p"],
    )
    assert stale_pol["topics"]["code"]["stance"] == "uncertain"
    assert stale_pol["uncertainty"] and "revalidated" in stale_pol["uncertainty"].lower()

    # Minor 1: ban + "When using AI..., do not submit untested code" stays banned.
    minor1 = _stances("Good first issues must not use AI. When using AI on good first issues, do not submit untested code.")
    assert minor1["newcomer_issues"] == "banned"

    # Minor 2: repo named acme/gsoc-tools with AI.md is repository-scoped, not gsoc_ideas_page.
    assert (
        _policy_applicability(
            "https://github.com/acme/gsoc-tools/blob/HEAD/AI.md",
            path="AI.md",
            source_kind="repo",
            is_umbrella=False,
        )
        == "repository"
    )


def test_adversarial_b2_b3_m1_m3_m4_m5_m6_bypasses_closed(tmp_path: Path) -> None:
    import math
    import re

    from gsoc_trackr.net import FetchError
    from gsoc_trackr.repo.policy_sources import project_documents
    from gsoc_trackr.services.matching import _open_pr_references
    from gsoc_trackr.services.repositories import policy as repo_policy

    # B2 + M5: same-URL [OK] + [BAN] lines must put [BAN] first and NEVER be deleted during compaction; 4+ bans stay <= 1,200 tokens.
    dense_cards = []
    for idx in range(3):
        shared_url = f"https://dense-org-{idx}.example/gsoc-2027"
        dense_cards.append(
            {
                "id": f"org-{idx}",
                "name": f"Dense Organisation {idx}",
                "chance": 0.95,
                "final_score": 0.9,
                "basis": {"cases": 50, "record": "3+ years", "share": 0.95},
                "archive_url": f"https://summerofcode.withgoogle.com/archive/2026/organizations/dense-org-{idx}",
                "ideas_url": shared_url,
                "repository": f"dense-org-{idx}/core-repo",
                "repository_why": ["selected by language, interests and archived project links"],
                "repository_against": [],
                "other_repositories": [],
                "similar_projects": [[f"Distributed Runtime Engine {idx}", 2026, idx + 1]],
                "prerequisites": ["rust", "c++", "linux"],
                "against": [],
                "shared_languages": ["rust", "c++"],
                "policy": {
                    "topics": {
                        "code": {"stance": "allowed", "experimental": False, "quotes": [{"quote": "Code allowed.", "under": "", "url": shared_url, "permalink": shared_url, "since": "2026-12-31", "applicability": "gsoc_ideas_page"}]},
                        "pull_request_text": {"stance": "banned", "experimental": False, "quotes": [{"quote": "PR text banned.", "under": "", "url": f"https://github.com/dense-org-{idx}/core/blob/HEAD/AI_POLICY.md#L10", "permalink": f"https://github.com/dense-org-{idx}/core/blob/HEAD/AI_POLICY.md#L10", "since": "2026-12-31", "applicability": "repository"}]},
                        "proposal": {"stance": "banned", "experimental": False, "quotes": [{"quote": "Proposals banned.", "under": "", "url": f"https://github.com/dense-org-{idx}/gsoc/blob/HEAD/GSOC.md#L20", "permalink": f"https://github.com/dense-org-{idx}/gsoc/blob/HEAD/GSOC.md#L20", "since": "2026-12-31", "applicability": "gsoc_ideas_page"}]},
                        "newcomer_issues": {"stance": "banned", "experimental": False, "quotes": [{"quote": "Newcomers must not use AI.", "under": "", "url": shared_url, "permalink": shared_url, "since": "2026-12-31", "applicability": "gsoc_ideas_page"}]},
                        "disclosure": {"stance": "required", "experimental": False, "quotes": [{"quote": "Disclosure mandatory.", "under": "", "url": f"https://github.com/dense-org-{idx}/core/blob/HEAD/CONTRIBUTING.md#L30", "permalink": f"https://github.com/dense-org-{idx}/core/blob/HEAD/CONTRIBUTING.md#L30", "since": "2026-12-31", "applicability": "repository"}]},
                    },
                    "pages_read": [shared_url],
                    "checked_urls": [shared_url],
                    "rules_found": True,
                    "uncertainty": "1 policy source(s) timed out before checking.",
                    "read_at": "2026-12-31T00:00:00Z",
                },
                "issues": {
                    "scanned": 10,
                    "assigned": 1,
                    "availability_verified": False,
                    "issues": [
                        {
                            "number": 900 + idx,
                            "title": f"Implement scheduler {idx}",
                            "url": f"https://github.com/dense-org-{idx}/core-repo/issues/{900 + idx}",
                            "availability": "taken",
                            "availability_status": "active_implementation",
                            "availability_verified": False,
                            "reasons": [f"open PR #{950 + idx} references this issue"],
                            "weak_points": [],
                            "notes": [],
                        }
                    ],
                },
                "problems": [],
                "next_step": "Verify ideas page",
            }
        )
    summary = render_recommend(
        {
            "profile": "advanced, rust 3, c++ 2; interests: distributed systems",
            "recommended": dense_cards,
            "also_checked": [],
            "of": 3,
            "test": [],
            "proposal_rule": None,
            "contact_first": None,
            "not_finished": [],
            "seconds": 12,
            "coverage_note": "Fast tokenless mode.",
            "note": "note",
        },
        detail="summary",
    )
    chunks = re.compile(r"(?i:'(?:s|t|re|ve|m|ll|d))| ?[^\W\d_]+|[0-9]{1,3}| ?[^\w\s]+|_+|\s+")
    est_tokens = sum(max(1, math.ceil(len(part.encode("utf-8")) / 4)) for part in chunks.findall(summary))
    assert est_tokens <= 1200, f"4-ban dense summary exceeded 1,200 tokens: {est_tokens}"
    assert summary.count("[BAN] AI newcomer issues") == 3
    assert summary.count("[BAN] AI PR text") == 3
    assert summary.count("[BAN] AI proposals") == 3
    assert summary.count("[WARN] disclosure required") == 3

    # B3: cross-origin redirect, application/*+json, and display:none hidden links must all be rejected.
    seen_hosts: list[str] = []

    def transport_b3(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        seen_hosts.append(url)
        if url == "https://acme.example/gsoc-2027":
            return RawResponse(302, {"location": "https://acme.unrelated.example/evil-ai.md"}, b"")
        if url == "https://raw.githubusercontent.com/acme/widget/HEAD/CONTRIBUTING.md":
            html_md = (
                "# Contributing\n"
                '<div style="display:none"><a href="https://acme.example/hidden-ai.md">AI Policy</a></div>\n'
                "[JSON Policy](https://acme.example/api-policy)\n"
            )
            return RawResponse(200, {"content-type": "text/plain"}, html_md.encode())
        if url == "https://acme.example/api-policy":
            return RawResponse(200, {"content-type": "application/vnd.github+json"}, b'{"body":"AI-generated code is allowed."}')
        return RawResponse(404, {}, b"not found")

    t_b3 = Trackr(tmp_path / "b3", client=Client(token="tok", transport=transport_b3), auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        pol_b3 = _fast_policy(t_b3, "acme/widget", until=9e12, card=_card())
        assert not any("unrelated.example" in u for u in seen_hosts)
        assert not any("hidden-ai.md" in u for u in seen_hosts)
        assert pol_b3 is not None
        assert pol_b3["topics"]["code"]["stance"] == "not stated"
        assert pol_b3["timed_out"] >= 1 and pol_b3["uncertainty"] is not None
    finally:
        t_b3.close()

    # M1: primary socket timeout alongside a permissive CONTRIBUTING.md must emit non-None uncertainty.
    def transport_m1(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        if url.endswith("/AI_POLICY.md"):
            raise FetchError("socket timed out")
        if url == "https://raw.githubusercontent.com/acme/widget/HEAD/CONTRIBUTING.md":
            return RawResponse(200, {"content-type": "text/plain"}, b"AI-generated code is allowed.\n")
        return RawResponse(404, {}, b"not found")

    t_m1 = Trackr(tmp_path / "m1", client=Client(transport=transport_m1, retries=0), auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        pol_m1 = _fast_policy(t_m1, "acme/widget", until=9e12, card=_card(ideas_url=""))
        assert pol_m1 is not None
        assert pol_m1["timed_out"] >= 1
        assert pol_m1["uncertainty"] is not None and "timed out" in pol_m1["uncertainty"]
    finally:
        t_m1.close()

    # M3: HTML comment mentioning ``` must NOT pair with a real fenced block and swallow Fixes #104.
    refs = _open_pr_references(
        [
            {
                "number": 201,
                "pull_request": {},
                "title": "Fix parser",
                "body": (
                    "<!-- Please wrap logs in ``` blocks -->\n"
                    "Fixes #104\n"
                    "```text\nFixes #999\n```\n"
                ),
            }
        ],
        "acme/widget",
    )
    assert refs.get(104) == [201]
    assert 999 not in refs

    # M4: project_documents() under bare HTTP 429 on api.github.com falls back immediately with zero sleeps.
    sleeps: list[float] = []

    def transport_m4(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        if "api.github.com/" in url:
            return RawResponse(429, {"content-type": "application/json"}, b'{"message": "rate limit"}')
        if url == "https://raw.githubusercontent.com/acme/demo/HEAD/AI_POLICY.md":
            return RawResponse(200, {"content-type": "text/plain"}, b"AI-generated code is banned.\n")
        return RawResponse(404, {}, b"not found")

    own, _, _ = project_documents(Client(transport=transport_m4, sleep=sleeps.append), "acme/demo")
    assert len(own) == 1 and own[0].path == "AI_POLICY.md"
    assert sleeps == []

    # M6: repositories.policy() (deep/policy path) downgrades stale unrevalidated allowed -> uncertain and sets uncertainty.
    t_m6 = Trackr(tmp_path / "m6", client=Client(transport=lambda *a, **k: RawResponse(404, {}, b"")), auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        from gsoc_trackr.repo.policy_sources import METHOD as POLICY_METHOD

        with t_m6.store.transaction():
            src = t_m6.store.add_source(url="https://github.com/acme/demo/blob/HEAD/AI_POLICY.md", kind="policy_document", observed_at="2026-12-30T12:00:00Z", body=b"AI-generated code is allowed.")
            eid = t_m6.store.add_evidence(
                subject="repo:github.com/acme/demo",
                predicate="policy",
                value={
                    "topic": "code",
                    "stance": "allowed",
                    "heading": "AI",
                    "line": 1,
                    "hidden": False,
                    "quote": "AI-generated code is allowed.",
                    "url": "https://github.com/acme/demo/blob/HEAD/AI_POLICY.md",
                    "permalink": "https://github.com/acme/demo/blob/HEAD/AI_POLICY.md#L1",
                    "repository": "acme/demo",
                    "organisation": "Acme",
                    "programme_year": None,
                    "uncertainty": None,
                    "conflicts": [],
                },
                valid_at="2026-12-30T12:00:00Z",
                observed_at="2026-12-30T12:00:00Z",
                source=src,
                dated_by="observation",
                method=POLICY_METHOD,
                confidence=0.95,
                quote="AI-generated code is allowed.",
            )
            t_m6.store.add_evidence(
                subject="repo:github.com/acme/demo",
                predicate="policy_read",
                value={
                    "urls": ["https://github.com/acme/demo/blob/HEAD/AI_POLICY.md"],
                    "asked": [],
                    "silent": ["https://github.com/acme/demo/blob/HEAD/AI_POLICY.md"],
                    "stale_urls": ["https://github.com/acme/demo/blob/HEAD/AI_POLICY.md"],
                    "found": [eid],
                },
                valid_at="2026-12-30T12:00:00Z",
                observed_at="2026-12-30T12:00:00Z",
                source=src,
                dated_by="observation",
                method=POLICY_METHOD,
                confidence=1.0,
            )
        res_m6 = repo_policy(t_m6, "acme/demo", refresh=False)
        assert res_m6["topics"]["code"]["stance"] == "uncertain"
        assert res_m6["uncertainty"] and "revalidated" in res_m6["uncertainty"].lower()
    finally:
        t_m6.close()


def test_codex_final_go_six_items(tmp_path: Path) -> None:
    import math
    import re

    from gsoc_trackr.mcp.server import Server
    from gsoc_trackr.services.matching import _allowed_policy_link, _open_pr_references

    # B1: "subject to approval" must remain restricted, never allowed.
    assert _stances("AI-generated code is allowed subject to approval.")["code"] == "restricted"

    # B3: reject subdomain and non-443 port redirects; strip nested display:none HTML elements.
    card = _card()
    assert not _allowed_policy_link("https://sub.acme.example/ai.md", repo="acme/widget", card=card)
    assert not _allowed_policy_link("https://acme.example:8443/ai.md", repo="acme/widget", card=card)
    assert _allowed_policy_link("https://acme.example/ai.md", repo="acme/widget", card=card)

    seen: list[str] = []

    def transport_nested(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        seen.append(url)
        if url == "https://raw.githubusercontent.com/acme/widget/HEAD/CONTRIBUTING.md":
            html = (
                '<div style="display:none"><div>inner</div>'
                '<a href="https://acme.example/nested-ai.md">AI Policy</a></div>'
                "<p>Run tests.</p>"
            )
            return RawResponse(200, {"content-type": "text/html"}, html.encode())
        return RawResponse(404, {}, b"not found")

    t_nested = Trackr(tmp_path / "nested", client=Client(transport=transport_nested), auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        _fast_policy(t_nested, "acme/widget", until=9e12, card=_card(ideas_url=""))
        assert not any("nested-ai.md" in u for u in seen)
    finally:
        t_nested.close()

    # M1: directly raised socket.timeout is caught and propagates non-None uncertainty.
    def transport_sock(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        if url.endswith("/AI_POLICY.md"):
            raise TimeoutError("timed out")
        if url == "https://raw.githubusercontent.com/acme/widget/HEAD/CONTRIBUTING.md":
            return RawResponse(200, {"content-type": "text/plain"}, b"AI-generated code is allowed.\n")
        return RawResponse(404, {}, b"not found")

    t_sock = Trackr(tmp_path / "sock", client=Client(transport=transport_sock, retries=0), auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        pol_sock = _fast_policy(t_sock, "acme/widget", until=9e12, card=_card(ideas_url=""))
        assert pol_sock is not None
        assert pol_sock["timed_out"] >= 1
        assert pol_sock["uncertainty"] is not None
    finally:
        t_sock.close()

    # M3: "Fixes other/bugfix#123" must NOT match local issue #123.
    refs = _open_pr_references(
        [{"number": 210, "pull_request": {}, "title": "Update", "body": "Fixes other/bugfix#123"}],
        "acme/widget",
    )
    assert 123 not in refs

    # M5: 3 dense cards with 40-char commit-pinned links stay <= 1,200 tokens AND keep Repo URLs + [WARN] coverage footer.
    sha = "0123456789abcdef0123456789abcdef01234567"
    cards = []
    for idx in range(3):
        cards.append(
            {
                "id": f"org-{idx}",
                "name": f"Commit Pinned Org {idx}",
                "chance": 0.95,
                "final_score": 0.9,
                "basis": {"cases": 50, "record": "3+ years", "share": 0.95},
                "archive_url": f"https://summerofcode.withgoogle.com/archive/2026/organizations/org-{idx}",
                "ideas_url": f"https://github.com/org-{idx}/gsoc/blob/{sha}/2027/ideas.md",
                "repository": f"org-{idx}/core-runtime",
                "repository_why": ["selected by language, interests and archived project links"],
                "repository_against": [],
                "other_repositories": [],
                "similar_projects": [[f"Runtime project {idx}", 2026, idx + 1]],
                "prerequisites": ["rust", "c++"],
                "against": [],
                "shared_languages": ["rust"],
                "policy": {
                    "topics": {
                        "code": {"stance": "banned", "experimental": False, "quotes": [{"quote": "No AI code.", "under": "", "url": f"https://github.com/org-{idx}/core-runtime/blob/{sha}/AI_POLICY.md#L10", "permalink": f"https://github.com/org-{idx}/core-runtime/blob/{sha}/AI_POLICY.md#L10", "since": "2026-12-31"}]},
                        "proposal": {"stance": "banned", "experimental": False, "quotes": [{"quote": "No AI proposals.", "under": "", "url": f"https://github.com/org-{idx}/gsoc/blob/{sha}/GSOC.md#L20", "permalink": f"https://github.com/org-{idx}/gsoc/blob/{sha}/GSOC.md#L20", "since": "2026-12-31"}]},
                        "disclosure": {"stance": "required", "experimental": False, "quotes": [{"quote": "Must disclose.", "under": "", "url": f"https://github.com/org-{idx}/core-runtime/blob/{sha}/CONTRIBUTING.md#L30", "permalink": f"https://github.com/org-{idx}/core-runtime/blob/{sha}/CONTRIBUTING.md#L30", "since": "2026-12-31"}]},
                    },
                    "pages_read": [f"https://github.com/org-{idx}/core-runtime/blob/{sha}/AI_POLICY.md"],
                    "checked_urls": [f"https://github.com/org-{idx}/core-runtime/blob/{sha}/AI_POLICY.md"],
                    "rules_found": True,
                    "uncertainty": None,
                    "read_at": "2026-12-31T00:00:00Z",
                },
                "issues": {
                    "scanned": 5,
                    "assigned": 0,
                    "availability_verified": False,
                    "issues": [
                        {
                            "number": 900 + idx,
                            "title": f"Implement async scheduler queue {idx}",
                            "url": f"https://github.com/org-{idx}/core-runtime/issues/{900 + idx}",
                            "availability": "taken",
                            "availability_status": "active_implementation",
                            "availability_verified": False,
                            "reasons": [f"open PR #{950 + idx} references this issue (comment thread not fully scanned)"],
                            "weak_points": [],
                            "notes": [],
                        }
                    ],
                },
                "problems": [],
                "next_step": "Verify ideas page",
            }
        )
    out = render_recommend(
        {
            "profile": "advanced, rust 3; interests: async runtime",
            "recommended": cards,
            "also_checked": [],
            "of": 3,
            "test": [],
            "proposal_rule": None,
            "contact_first": None,
            "not_finished": [],
            "seconds": 12,
            "coverage_note": "Fast tokenless mode: skipped GraphQL newcomer cohort metrics and comment-thread claim checks. Set GSOC_TRACKR_GITHUB_TOKEN (no scopes) and run with --deep for full verification.",
            "note": "note",
        },
        detail="summary",
    )
    chunks = re.compile(r"(?i:'(?:s|t|re|ve|m|ll|d))| ?[^\W\d_]+|[0-9]{1,3}| ?[^\w\s]+|_+|\s+")
    est_tokens = sum(max(1, math.ceil(len(part.encode("utf-8")) / 4)) for part in chunks.findall(out))
    assert est_tokens <= 1200, f"Commit-pinned dense summary exceeded 1,200 tokens: {est_tokens}"
    for idx in range(3):
        assert f"https://github.com/org-{idx}/core-runtime" in out
    assert "[WARN] Fast tokenless mode:" in out

    # Minor 3: MCP schema for gsoc_recommend depth reflects inline vs profile+token defaults accurately.
    t_mcp = Trackr(tmp_path / "mcp", auto_update=False)
    try:
        tools = Server(t_mcp).handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
        rec = next(t for t in tools if t["name"] == "gsoc_recommend")
        depth_desc = rec["inputSchema"]["properties"]["depth"]["description"].lower()
        assert "inline" in depth_desc and "--profile" in depth_desc
    finally:
        t_mcp.close()
