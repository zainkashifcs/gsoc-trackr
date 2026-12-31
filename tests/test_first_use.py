from __future__ import annotations

import json

import pytest

from gsoc_trackr.cli.main import main
from gsoc_trackr.forecast import models
from gsoc_trackr.net import Client
from gsoc_trackr.net.client import RawResponse
from gsoc_trackr.render_strategy import recommend as render_recommend
from gsoc_trackr.services.context import NeedsTokenError, Trackr
from gsoc_trackr.services.matching import match_organisations, recommend
from gsoc_trackr.strategy.profile import infer_languages_from_interests, profile_from_inline
from synthetic import fill


@pytest.fixture
def trackr(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "PENALTIES", (3.0,))
    monkeypatch.setattr(models, "HALF_LIVES", (6.0,))
    for name in ("GSOC_TRACKR_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    made = Trackr(tmp_path / "home", now="2026-12-26")
    store = made.store
    original = store.add_evidence

    def complete(**row):
        if row["predicate"] == "participated":
            org = row["subject"]
            base = {
                "name": f"Org {org}",
                "archive_key": org,
                "website": None,
                "ideas_url": None,
                "categories": [],
                "tech_tags": ["python", "c++"] if org.endswith("1") else ["rust"],
                "topic_tags": ["compilers", "hpc", "systems"] if org.endswith("1") else ["web"],
            }
            row["value"] = {**base, **row["value"]}
        return original(**row)

    monkeypatch.setattr(store, "add_evidence", complete)
    fill(store, years=range(2016, 2027), pool=20)
    yield made
    made.close()


def test_infer_languages_is_profile_neutral_and_not_cpp_biased() -> None:
    assert "python" in infer_languages_from_interests("Python, machine learning, NLP")
    assert "c++" not in infer_languages_from_interests("Python, machine learning, NLP")
    assert "rust" in infer_languages_from_interests("Rust, systems, compilers")
    assert "java" in infer_languages_from_interests("Java, backend, distributed systems")
    assert "typescript" in infer_languages_from_interests("TypeScript, full-stack web")
    assert "c++" in infer_languages_from_interests("C++, HPC, systems")
    p = profile_from_inline(interests="Rust, compilers", experience="intermediate", hours=20)
    assert p.languages == {"rust": 2}
    assert p.experience == "intermediate"
    assert p.hours_per_week_summer == 20.0


def test_tokenless_inline_recommend_works_without_profile_or_token(tmp_path, trackr) -> None:
    # Seed a tokenless client returning public raw CONTRIBUTING.md and REST open issues
    def transport(method: str, url: str, headers, body, timeout: float) -> RawResponse:
        if "raw.githubusercontent.com" in url and url.endswith("CONTRIBUTING.md"):
            return RawResponse(
                200,
                {"content-type": "text/plain"},
                b"# AI Policy\n\nYou must disclose AI usage in every pull request.\n",
            )
        if "api.github.com/repos/" in url and "/issues?" in url:
            payload = [
                {
                    "number": 42,
                    "title": "Improve SIMD performance benchmark",
                    "html_url": "https://github.com/example/repo/issues/42",
                    "assignee": None,
                    "assignees": [],
                    "locked": False,
                    "labels": [{"name": "enhancement"}],
                    "updated_at": "2026-12-20T00:00:00Z",
                },
                {
                    "number": 43,
                    "title": "Assigned task",
                    "html_url": "https://github.com/example/repo/issues/43",
                    "assignee": {"login": "dev"},
                    "assignees": [{"login": "dev"}],
                    "locked": False,
                    "labels": [],
                    "updated_at": "2026-12-21T00:00:00Z",
                },
            ]
            return RawResponse(200, {"content-type": "application/json"}, json.dumps(payload).encode())
        return RawResponse(404, {}, b"not found")

    # Use trackr fixture's populated SQLite store, with a tokenless client (token=None and _given_client not treated as token)
    client = Client(transport=transport)
    tokenless = Trackr(trackr.home, client=client, auto_update=False)
    # Explicitly test fast=True tokenless mode
    try:
        res = recommend(tokenless, interests="C++, HPC, systems", fast=True, limit=2)
        assert res["mode"] == "fast"
        assert res["availability_verified"] is False
        assert res["coverage_note"]
        assert len(res["recommended"]) == 2
        for card in res["recommended"]:
            assert "prerequisites" in card
            assert "next_step" in card and card["next_step"]
            assert "uncertainty" in card and card["uncertainty"]
            assert card["availability_verified"] is False
        text = render_recommend(res, detail="summary")
        assert "Forecasts are for organisations, not personal acceptance" in text
        assert "[verified free]" not in text
    finally:
        tokenless.close()


def test_deep_mode_without_token_raises_needs_token_error(trackr, monkeypatch) -> None:
    for var in ("GSOC_TRACKR_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    tokenless = Trackr(trackr.home, auto_update=False)
    try:
        with pytest.raises(NeedsTokenError):
            recommend(tokenless, interests="Python, ML", deep=True)
    finally:
        tokenless.close()


def test_match_supports_inline_interests_without_profile_file(trackr) -> None:
    res = match_organisations(trackr, interests="Python, science", languages="python:3", limit=3)
    assert res["organisations"]
    assert "python 3" in res["profile"]


def test_cli_recommend_inline_interests_json(trackr, monkeypatch, capsys) -> None:
    for var in ("GSOC_TRACKR_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    rc = main(
        [
            "--home",
            str(trackr.home),
            "recommend",
            "--interests",
            "Python, compilers",
            "--fast",
            "--seconds",
            "1",
            "--limit",
            "2",
            "--json",
        ]
    )
    out = capsys.readouterr().out
    assert rc == 0
    parsed = json.loads(out)
    assert parsed["mode"] == "fast"
    assert len(parsed["recommended"]) == 2
