"""Tests for SQLite optimization, 6-state opportunity availability, and 3 adaptive research depths."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from gsoc_trackr.net import Client
from gsoc_trackr.repo.issues import Comment, Issue, LinkedPull, availability
from gsoc_trackr.repo.opportunities import classify
from gsoc_trackr.repo.thread import opportunity_kind, stale_assignment, thread_status
from gsoc_trackr.services.context import Trackr, TrackrError
from gsoc_trackr.services.matching import recommend
from gsoc_trackr.store import EvidenceStore


def _issue(
    *,
    number: int = 1,
    title: str = "Fix bug",
    body: str = "Details",
    labels: tuple[str, ...] = (),
    assignees: tuple[str, ...] = (),
    pulls: tuple[LinkedPull, ...] = (),
    comments: tuple[Comment, ...] = (),
    locked: bool = False,
    updated_at: str = "2026-12-20T00:00:00Z",
    by_maintainer: bool = False,
    comment_count: int | None = None,
) -> Issue:
    return Issue(
        repo="acme/widget",
        number=number,
        title=title,
        body=body,
        author="alice",
        by_maintainer=by_maintainer,
        created_at="2026-11-01T00:00:00Z",
        updated_at=updated_at,
        labels=labels,
        assignees=assignees,
        milestone=None,
        reactions=2,
        comments=comments,
        pulls=pulls,
        locked=locked,
        comment_count=len(comments) if comment_count is None else comment_count,
    )


def test_sqlite_covering_index_migrates_existing_store(tmp_path: Path) -> None:
    db_path = tmp_path / "trackr.sqlite"
    store = EvidenceStore.open(db_path)
    store.connection.close()
    conn = sqlite3.connect(db_path)
    indexes = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    conn.close()
    assert "evidence_lookup" in indexes
    assert any("evidence" in idx for idx in indexes)


def test_six_state_opportunity_availability_and_kind() -> None:
    now = "2026-12-31T00:00:00Z"

    # 1. evidence_suggests_available + confirmed_bug
    avail_issue = _issue(
        title="Crash in parser",
        comments=(Comment(by="maint", maintainer=True, at="2026-12-10T00:00:00Z", text="I can reproduce this bug, confirmed."),),
    )
    leg = availability(avail_issue, now).state
    status, kind = classify(avail_issue, now, leg)
    assert status == "evidence_suggests_available"
    assert kind == "confirmed_bug"

    # 2. active_implementation (open linked PR)
    pr_issue = _issue(pulls=(LinkedPull(repo="acme/widget", number=10, state="OPEN", updated_at="2026-12-15T00:00:00Z", author="dev"),))
    assert thread_status(pr_issue, now, availability(pr_issue, now).state) == "active_implementation"

    # 3. unavailable (merged PR or locked or duplicate)
    merged_issue = _issue(pulls=(LinkedPull(repo="acme/widget", number=11, state="MERGED", updated_at="2026-12-15T00:00:00Z", author="dev"),))
    assert thread_status(merged_issue, now, availability(merged_issue, now).state) == "unavailable"
    dup_issue = _issue(
        comments=(Comment(by="maint", maintainer=True, at="2026-12-12T00:00:00Z", text="Duplicate of #99, closing soon."),)
    )
    assert thread_status(dup_issue, now, availability(dup_issue, now).state) == "unavailable"

    # 4. requires_confirmation (stale >90d assignment, or contact-before-PR)
    stale = _issue(assignees=("bob",), updated_at="2026-08-01T00:00:00Z")
    assert stale_assignment(stale, now) is True
    assert thread_status(stale, now, availability(stale, now).state) == "requires_confirmation"
    contact_first = _issue(
        comments=(Comment(by="maint", maintainer=True, at="2026-12-18T00:00:00Z", text="Please discuss with maintainers first before opening a PR."),)
    )
    assert thread_status(contact_first, now, availability(contact_first, now).state) == "requires_confirmation"

    # 5. claimed (recent non-stale assignee / claim)
    claimed_issue = _issue(assignees=("carol",), updated_at="2026-12-25T00:00:00Z")
    assert thread_status(claimed_issue, now, availability(claimed_issue, now).state) == "claimed"

    # 6. opportunity kinds
    assert opportunity_kind("GSoC 2027 SIMD kernel", ()) == "gsoc_continuation"
    assert opportunity_kind("Improve README tutorial", ("documentation",)) == "docs_requested"
    assert opportunity_kind("Refactor allocator cleanup", ("tech-debt",)) == "technical_debt"
    assert opportunity_kind("Add support for AVX-512", ("enhancement",)) == "feature_request"
    assert opportunity_kind("Investigate slow loop", ()) == "speculative"


def test_instant_depth_makes_zero_network_calls_and_reports_freshness(tmp_path: Path) -> None:
    calls: list[str] = []

    def fail_net(*args, **kwargs):
        calls.append(str(args))
        raise AssertionError("instant depth must not hit the network")

    trackr = Trackr(tmp_path, client=Client(transport=fail_net), auto_update=False, now="2026-12-31T00:00:00Z")
    try:
        with trackr.store.transaction():
            src = trackr.store.add_source(
                url="https://summerofcode.withgoogle.com/api/program/2026/organizations/",
                kind="official_archive",
                observed_at="2026-12-30T00:00:00Z",
                body=b"{}",
            )
            trackr.store.add_evidence(
                subject="org:hpx",
                predicate="participated",
                value={"year": 2026, "name": "Ste||ar group", "archive_key": "stear-group", "categories": ["Science"],
                       "tech_tags": ["c++"], "topic_tags": ["hpc", "parallel"], "ideas_url": "https://hpx.test/ideas",
                       "website": "https://hpx.test"},
                valid_at="2026-02-20T00:00:00Z",
                observed_at="2026-12-30T00:00:00Z",
                source=src,
                dated_by="official_archive",
                method="archive/1",
                confidence=1.0,
            )
            trackr.store.add_evidence(
                subject="org:hpx",
                predicate="project_count",
                value={"year": 2026, "count": 5},
                valid_at="2026-11-01T00:00:00Z",
                observed_at="2026-12-30T00:00:00Z",
                source=src,
                dated_by="official_archive",
                method="archive/1",
                confidence=1.0,
            )
            trackr.store.add_evidence(
                subject="org:hpx",
                predicate="project",
                value={"id": "p1", "year": 2026, "title": "HPX C++ parallel algorithms", "summary": "HPC",
                       "tech_tags": ["c++"], "topic_tags": ["hpc"], "code_url": "https://github.com/STEllAR-GROUP/hpx"},
                valid_at="2026-11-01T00:00:00Z",
                observed_at="2026-12-30T00:00:00Z",
                source=src,
                dated_by="official_archive",
                method="archive/1",
                confidence=1.0,
            )
        res = recommend(trackr, interests="C++, HPC", depth="instant", limit=1)
        assert calls == []
        assert res["depth"] == "instant"
        assert res["freshness"]["cached_only"] is True
        assert res["freshness"]["archive_observed_at"] == "2026-12-30T00:00:00Z"
        assert res["recommended"][0]["name"] == "Ste||ar group"
        # Invalid depth and conflicting flags rejected cleanly
        with pytest.raises(TrackrError):
            recommend(trackr, interests="C++", depth="turbo")
        with pytest.raises(TrackrError):
            recommend(trackr, interests="C++", fast=True, depth="deep")
    finally:
        trackr.close()
    assert json.dumps(res)
