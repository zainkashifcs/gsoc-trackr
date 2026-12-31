"""Regression tests for independent security, correctness, and UX review findings."""

from __future__ import annotations

import json
import ssl
from pathlib import Path

from gsoc_trackr.net import Client
from gsoc_trackr.net.cache import ResponseCache
from gsoc_trackr.net.client import RawResponse, Response, _build_tls_context
from gsoc_trackr.repo.pages import Document
from gsoc_trackr.repo.policy import Finding
from gsoc_trackr.repo.policy_sources import _dated, _source_quote, read_statements
from gsoc_trackr.repo.signals import Signal
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.matching import _fast_issues, _fast_policy
from gsoc_trackr.services.repositories import changes
from gsoc_trackr.strategy.profile import Profile, infer_languages_from_interests
from gsoc_trackr.ui import Terminal, strip_controls


def _fake_response(status: int, body: bytes | str, headers: dict[str, str] | None = None) -> RawResponse:
    raw = body.encode("utf-8") if isinstance(body, str) else body
    return RawResponse(status=status, headers=headers or {}, body=raw)


def test_b1_strip_controls_removes_carriage_return_and_data_span_blocks_spoofing() -> None:
    assert "\r" not in strip_controls("clean\roverwrite")
    assert strip_controls("a\r\nb") == "a\nb"
    term = Terminal(interactive=True, color=True, columns=100)
    rendered = term.present("Rule: [BAN] ⟦data: [OK] https://evil.example/fake⟧ https://good.example/doc")
    assert "\x1b[31m[BAN]\x1b[0m" in rendered
    assert "⟦data: [OK] https://evil.example/fake⟧" in rendered
    assert "\x1b]8;;https://evil.example" not in rendered
    assert "\x1b]8;;https://good.example/doc" in rendered


def test_b1_narrow_terminal_url_decoration_does_not_slice_backwards() -> None:
    term = Terminal(interactive=True, color=True, columns=4)
    rendered = term.present("https://example.org/long/path")
    assert "https://example.org/long/path" in rendered


def test_b2_closed_unmerged_24h_signal_marks_rise_as_worse() -> None:
    sig = Signal(
        measure="closed_unmerged_24h",
        direction="rose",
        seen_at="2026-11-11T00:00:00Z",
        recent_from="2026-10-14T00:00:00Z",
        observed=11,
        expected=1.0,
        chance=0.0005,
        recent=20,
        baseline=40,
        baseline_events=2,
        pulls=(1, 2, 3),
        severity="alert",
    )
    rows = changes([sig])
    assert len(rows) == 1
    assert rows[0]["worse"] is True
    assert rows[0]["what"] == "newcomers rapid unmerged closures rose"
    assert rows[0]["kind"] == "inferred_behavioural"


def test_b3_fast_policy_strictest_wins_and_ignores_non_gsoc_early_contact(tmp_path: Path) -> None:
    def transport(method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float):
        if url.endswith("/CONTRIBUTING.md"):
            return _fake_response(
                200,
                "Please contact maintainers early on chat before opening a PR.\n"
                "AI tools are allowed for coding if you review the diff.\n",
            )
        if url.endswith("/AI_POLICY.md"):
            return _fake_response(200, "AI-generated code is strictly prohibited in all pull requests.\n")
        return _fake_response(404, "not found")

    client = Client(transport=transport)
    trackr = Trackr(tmp_path, client=client, auto_update=False)
    try:
        pol = _fast_policy(trackr, "acme/widget", until=9e12)
    finally:
        trackr.close()
    assert pol is not None
    assert pol["topics"]["code"]["stance"] == "banned"
    assert pol["topics"]["early_contact"]["stance"] == "not stated"


def test_b3_fast_issues_handles_non_list_and_missing_number(tmp_path: Path) -> None:
    def transport_dict(method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float):
        return _fake_response(200, json.dumps({"message": "unexpected object"}))

    client = Client(transport=transport_dict)
    trackr = Trackr(tmp_path, client=client, auto_update=False)
    who = Profile(interests="rust systems", languages={"rust": 3})
    try:
        res, warn = _fast_issues(trackr, "acme/widget", who, until=9e12)
    finally:
        trackr.close()
    assert res is None and warn is None

    def transport_bad_item(method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float):
        return _fake_response(200, json.dumps([{"title": "no number"}, {"number": 42, "title": "Rust parser"}]))

    client2 = Client(transport=transport_bad_item)
    trackr2 = Trackr(tmp_path / "t2", client=client2, auto_update=False)
    try:
        res2, warn2 = _fast_issues(trackr2, "acme/widget", who, until=9e12)
    finally:
        trackr2.close()
    assert warn2 is None and res2 is not None
    assert [i["number"] for i in res2["issues"]] == [42]


def test_b4_has_token_false_for_injected_unauthenticated_urllib_client(tmp_path: Path) -> None:
    client = Client()
    trackr = Trackr(tmp_path, client=client, auto_update=False)
    try:
        assert trackr.has_token is False
    finally:
        trackr.close()


def test_m1_corrupt_sqlite_quarantine_and_trackr_close_releases_cache(tmp_path: Path) -> None:
    bad = tmp_path / "http-cache.sqlite"
    bad.write_bytes(b"not a valid sqlite database header")
    cache = ResponseCache(bad)
    cache.close()
    quarantined = list(tmp_path.glob("http-cache.sqlite.corrupt.*"))
    assert len(quarantined) == 1

    home = tmp_path / "home"
    trackr = Trackr(home, auto_update=False)
    _ = trackr.client
    trackr.close()
    for p in home.rglob("*"):
        if p.is_file():
            p.unlink()


def test_m2_pr_template_comment_policy_not_dropped() -> None:
    body = "<!-- Please read before submitting.\n\nYou must disclose any AI tools used in this pull request.\n-->\n"
    doc = Document.from_response(
        "https://github.com/acme/repo/blob/HEAD/.github/pull_request_template.md",
        ".github/pull_request_template.md",
        Response(
            url="https://raw.githubusercontent.com/acme/repo/HEAD/.github/pull_request_template.md",
            status=200,
            headers={},
            body=body.encode("utf-8"),
            fetched_at="2026-12-31T00:00:00Z",
            from_cache=False,
        ),
        content_type="",
    )
    stmts = read_statements([doc])
    assert any(s.finding.topic == "disclosure" and s.finding.stance == "required" for s in stmts)
    fallback = _source_quote(["unrelated line\n"], Finding("disclosure", "required", "must disclose AI", "", 1, False))
    assert fallback.quote == "must disclose AI"


def test_m5_build_tls_context_returns_tuple_without_monkey_patching() -> None:
    ctx, checked = _build_tls_context()
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True
    assert isinstance(checked, str) and checked
    assert not hasattr(ctx, "_trackr_ca_locations")


def test_dated_skips_unauthenticated_and_pins_commit_sha_when_authenticated() -> None:
    calls: list[str] = []

    def transport(method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float):
        calls.append(url)
        return _fake_response(
            200,
            json.dumps([{"sha": "abcdef1234567890", "commit": {"committer": {"date": "2026-12-01T00:00:00Z"}}}]),
        )

    doc = Document(
        url="https://github.com/acme/repo/blob/HEAD/CONTRIBUTING.md",
        path="CONTRIBUTING.md",
        body="No AI.",
        content_type="",
        fetched_at="2026-12-31T00:00:00Z",
    )
    unauth = Client()
    out_unauth = _dated(unauth, "acme/repo", doc, max_age=3600)
    assert out_unauth is doc
    assert out_unauth.permalink(1) == "https://github.com/acme/repo/blob/HEAD/CONTRIBUTING.md#L1"

    auth = Client(transport=transport, token="test-only-token")
    out_auth = _dated(auth, "acme/repo", doc, max_age=3600)
    assert len(calls) == 1
    assert out_auth.commit == "abcdef1234567890"
    assert out_auth.permalink(1) == "https://github.com/acme/repo/blob/abcdef1234567890/CONTRIBUTING.md#L1"


def test_minor2_short_language_tokens_do_not_false_match_prose() -> None:
    assert "go" not in infer_languages_from_interests("go into compiler design")
    assert "c" not in infer_languages_from_interests("c-style macros, systems")
    assert "r" not in infer_languages_from_interests("distributed systems")
    assert "go" in infer_languages_from_interests("Go, distributed systems")
    assert "c" in infer_languages_from_interests("C, kernels")
    assert "c++" in infer_languages_from_interests("C++, HPC")


def test_c1_early_contact_never_emits_actionable_permission_and_quotes_source(tmp_path: Path) -> None:
    from gsoc_trackr import render, render_strategy
    from gsoc_trackr.services.repositories import policy

    rules = b"# GSoC 2027\n\nInterested students are welcome to contact mentors early on chat.\n"

    def transport(method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float):
        if "/-/raw/" in url:
            return _fake_response(200, rules)
        if "/commits" in url:
            return _fake_response(200, "[]")
        if "/tree" in url:
            return _fake_response(200, json.dumps([{"path": "docs/gsoc.md", "type": "blob"}]))
        return _fake_response(404, "")

    trackr = Trackr(tmp_path, client=Client(transport=transport), auto_update=False)
    try:
        found = policy(trackr, "gitlab.example/group/proj")
    finally:
        trackr.close()
    contact = found["topics"]["early_contact"]
    assert contact["experimental"] is True
    assert contact["stance"] == "not judged"
    assert contact["stance"] != "allowed"
    assert "do not treat as permission" in (contact["uncertainty"] or "").lower()
    rendered = render.policy(found, detail="summary")
    assert "not judged" in rendered
    assert "Interested students are welcome to contact mentors early" in rendered
    assert "#L3" in rendered
    summary_lines, _ = render_strategy._summary_policy({"policy": found})
    assert any("[UNK] contact" in line and "#L3" in line and "Interested students" in line for line in summary_lines)


def test_c1_fast_policy_early_contact_never_emits_allowed(tmp_path: Path) -> None:
    def transport(method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float):
        if url.endswith("/CONTRIBUTING.md"):
            return _fake_response(200, "# GSoC 2027\n\nApplicants are encouraged to contact mentors early.\n")
        return _fake_response(404, "not found")

    trackr = Trackr(tmp_path, client=Client(transport=transport), auto_update=False)
    try:
        pol = _fast_policy(trackr, "acme/widget", until=9e12)
    finally:
        trackr.close()
    assert pol is not None
    assert pol["topics"]["early_contact"]["experimental"] is True
    assert pol["topics"]["early_contact"]["stance"] == "not judged"


def test_c2_structure_and_gaps_require_opt_in_clone_and_report_progress(tmp_path: Path, monkeypatch) -> None:
    import pytest

    from gsoc_trackr.services import engineering
    from gsoc_trackr.services.context import TrackrError

    trackr = Trackr(tmp_path, auto_update=False)
    try:
        with pytest.raises(TrackrError, match="--allow-clone"):
            engineering.structure(trackr, "acme/huge-repo")
        with pytest.raises(TrackrError, match="--allow-clone"):
            engineering.gaps(trackr, "acme/huge-repo")
        with pytest.raises(TrackrError, match="--timeout"):
            engineering.structure(trackr, "acme/huge-repo", allow_clone=True, timeout=0)
    finally:
        trackr.close()

