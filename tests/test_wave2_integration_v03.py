from __future__ import annotations

import json
import math
import re
from pathlib import Path

from gsoc_trackr.mcp.server import Server
from gsoc_trackr.net import Client
from gsoc_trackr.render import render_result
from gsoc_trackr.services.catalogue import by_name
from gsoc_trackr.services.context import Trackr

_CHUNKS = re.compile(r"(?i:'(?:s|t|re|ve|m|ll|d))| ?[^\W\d_]+|[0-9]{1,3}| ?[^\w\s]+|_+|\s+")


def _est_tokens(text: str) -> int:
    return sum(max(1, math.ceil(len(part.encode("utf-8")) / 4)) for part in _CHUNKS.findall(text))


def _offline_trackr(home: Path) -> Trackr:
    def fail_net(*args, **kwargs):
        raise AssertionError(f"unexpected network call: {args}")

    trackr = Trackr(home, client=Client(transport=fail_net), auto_update=False, now="2026-12-31T00:00:00Z")
    with trackr.store.transaction():
        src = trackr.store.add_source(
            url="https://summerofcode.withgoogle.com/api/program/2026/organizations/",
            kind="official_archive",
            observed_at="2026-12-30T00:00:00Z",
            body=b"{}",
        )
        orgs = [
            ("cpp-hpc", "HPX Parallel", "High performance C++ concurrency runtime", ["c++", "cmake"], ["hpc", "concurrency", "compilers"]),
            ("java-web", "JavaWeb", "Enterprise Java web framework", ["java"], ["web", "enterprise", "backend"]),
            ("rust-os", "RustOS", "Systems kernel in Rust", ["rust", "c"], ["systems", "kernel", "virtualization"]),
            ("py-ml", "PyScience", "Scientific machine learning in Python", ["python", "c++"], ["machine learning", "science"]),
        ]
        for oid, name, tagline, langs, topics in orgs:
            for year in (2024, 2025, 2026):
                trackr.store.add_evidence(
                    subject=f"org:{oid}",
                    predicate="participated",
                    value={
                        "year": year,
                        "name": name,
                        "archive_key": oid,
                        "categories": ["Science"] if oid in ("cpp-hpc", "py-ml") else ["Programming languages"],
                        "tagline": tagline,
                        "tech_tags": langs,
                        "topic_tags": topics,
                        "ideas_url": f"https://example.org/{oid}/ideas",
                        "website": f"https://example.org/{oid}",
                    },
                    valid_at=f"{year}-02-20T00:00:00Z",
                    observed_at="2026-12-30T00:00:00Z",
                    source=src,
                    dated_by="official_archive",
                    method="archive/1",
                    confidence=1.0,
                )
                trackr.store.add_evidence(
                    subject=f"org:{oid}",
                    predicate="project_count",
                    value={"year": year, "count": 4},
                    valid_at=f"{year}-11-01T00:00:00Z",
                    observed_at="2026-12-30T00:00:00Z",
                    source=src,
                    dated_by="official_archive",
                    method="archive/1",
                    confidence=1.0,
                )
                for idx in range(3):
                    trackr.store.add_evidence(
                        subject=f"org:{oid}",
                        predicate="project",
                        value={
                            "id": f"{oid}-{year}-{idx}",
                            "year": year,
                            "title": f"{name} {topics[0]} project {idx}",
                            "summary": f"Work on {topics[0]} and {langs[0]} performance",
                            "tech_tags": langs,
                            "topic_tags": topics,
                            "code_url": f"https://github.com/{oid}/{oid}",
                        },
                        valid_at=f"{year}-11-01T00:00:00Z",
                        observed_at="2026-12-30T00:00:00Z",
                        source=src,
                        dated_by="official_archive",
                        method="archive/1",
                        confidence=1.0,
                    )
    return trackr


def test_recommend_excludes_languages_and_orgs_and_renders_clean_summary(tmp_path: Path) -> None:
    trackr = _offline_trackr(tmp_path)
    try:
        cmd = by_name("recommend")
        data = cmd.run(
            trackr,
            {
                "interests": "web enterprise backend systems",
                "languages": "java, rust",
                "exclude_languages": "java",
                "depth": "instant",
                "limit": 3,
            },
        )
        names = [item["name"] for item in data["recommended"]]
        assert "JavaWeb" not in names
        assert "RustOS" in names
        assert data["depth"] == "instant"
        assert data["recommended"][0]["explanation"]["shared_languages"] or data["recommended"][0]["explanation"]["evidence"]

        summary = render_result(cmd, data, detail="summary")
        assert _est_tokens(summary) <= 1200
        assert summary.count("Fast tokenless mode:") <= 1
        assert "JavaWeb" not in summary
    finally:
        trackr.close()


def test_recommend_no_strong_match_returns_clean_abstention(tmp_path: Path) -> None:
    trackr = _offline_trackr(tmp_path)
    try:
        cmd = by_name("recommend")
        data = cmd.run(
            trackr,
            {
                "interests": "cobol sap abap mainframe payroll",
                "languages": "cobol",
                "depth": "instant",
            },
        )
        assert data["recommended"] == []
        assert data["no_strong_match"] is True
        summary = render_result(cmd, data, detail="summary")
        assert "No strong GSoC organisation" in summary
    finally:
        trackr.close()


def test_whatif_cli_and_mcp_tool_are_compact_and_show_rank_shifts(tmp_path: Path) -> None:
    trackr = _offline_trackr(tmp_path)
    try:
        server = Server(trackr)
        listed = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        tools = {t["name"]: t for t in listed["result"]["tools"]}
        assert "gsoc_whatif" in tools
        assert "depth" in tools["gsoc_recommend"]["inputSchema"]["properties"]
        assert "exclude_languages" in tools["gsoc_recommend"]["inputSchema"]["properties"]

        res = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "gsoc_whatif",
                    "arguments": {
                        "interests": "concurrency compilers",
                        "languages": "c++",
                        "add_language": "rust",
                        "exclude_languages": "java",
                    },
                },
            }
        )
        assert not res["result"]["isError"]
        text = res["result"]["content"][0]["text"]
        assert "What-if" in text or "rank" in text.lower() or "HPX Parallel" in text
        assert _est_tokens(text) <= 1200

        res_json = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "gsoc_whatif",
                    "arguments": {
                        "interests": "concurrency compilers",
                        "languages": "c++",
                        "exclude_orgs": "HPX Parallel",
                        "format": "json",
                    },
                },
            }
        )
        parsed = json.loads(res_json["result"]["content"][0]["text"])
        assert "HPX Parallel" in parsed["before"]
        assert "HPX Parallel" not in parsed["after"]
        assert any(c["name"] == "HPX Parallel" and c["after"] is None for c in parsed["changes"])
    finally:
        trackr.close()
