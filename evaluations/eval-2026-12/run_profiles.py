"""Evaluate GSoC Trackr v0.2.0rc1 across the 8 diverse Phase J contributor profiles (cold & warm, summary vs full)."""

from __future__ import annotations

import json
import math
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from gsoc_trackr.render_strategy import recommend as render_recommend
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.matching import recommend
from gsoc_trackr.services.organisations import update

HERE = Path(__file__).parent
CHUNKS = re.compile(r"(?i:'(?:s|t|re|ve|m|ll|d))| ?[^\W\d_]+|[0-9]{1,3}| ?[^\w\s]+|_+|\s+")

PROFILES: list[dict[str, Any]] = [
    {
        "id": "cpp_quant",
        "label": "C++ quantitative developer",
        "interests": "C++, low-latency systems, numerical methods, HPC, parallel computing",
        "languages": "c++:3, python:2",
        "experience": "intermediate",
        "hours": 35.0,
        "hours_now": 15.0,
        "size": "large",
    },
    {
        "id": "python_ml",
        "label": "Python machine learning student",
        "interests": "Python, machine learning, deep learning, scientific computing",
        "languages": "python:3",
        "experience": "intermediate",
        "hours": 30.0,
        "hours_now": 12.0,
        "size": "medium",
    },
    {
        "id": "bigtech_infra",
        "label": "Big Tech infrastructure candidate",
        "interests": "distributed systems, cloud infrastructure, Kubernetes, compilers, Go",
        "languages": "go:3, c++:2, python:2",
        "experience": "advanced",
        "hours": 35.0,
        "hours_now": 15.0,
        "size": "large",
    },
    {
        "id": "java_backend",
        "label": "Java backend developer",
        "interests": "Java, backend services, databases, static analysis, APIs",
        "languages": "java:3",
        "experience": "intermediate",
        "hours": 25.0,
        "hours_now": 10.0,
        "size": "medium",
    },
    {
        "id": "rust_systems",
        "label": "Rust systems programmer",
        "interests": "Rust, compilers, operating systems, systems programming",
        "languages": "rust:3, c:2",
        "experience": "intermediate",
        "hours": 30.0,
        "hours_now": 12.0,
        "size": "large",
    },
    {
        "id": "ts_fullstack",
        "label": "TypeScript full-stack developer",
        "interests": "TypeScript, web applications, education, developer tools, React",
        "languages": "typescript:3, javascript:3, python:1",
        "experience": "intermediate",
        "hours": 30.0,
        "hours_now": 10.0,
        "size": "medium",
    },
    {
        "id": "first_timer",
        "label": "First-time open-source contributor",
        "interests": "Python, JavaScript, web, education, beginner-friendly tools",
        "languages": "python:1, javascript:1",
        "experience": "beginner",
        "hours": 20.0,
        "hours_now": 8.0,
        "size": "small",
    },
    {
        "id": "limited_hours",
        "label": "Student with limited weekly availability",
        "interests": "Python, data visualization, scientific plotting, small tools",
        "languages": "python:2, c++:1",
        "experience": "beginner",
        "hours": 12.0,
        "hours_now": 6.0,
        "size": "small",
    },
]


def est_tokens(text: str) -> int:
    return sum(max(1, math.ceil(len(part.encode("utf-8")) / 4)) for part in CHUNKS.findall(text))


def main() -> int:
    for var in ("GSOC_TRACKR_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
        os.environ.pop(var, None)
    with tempfile.TemporaryDirectory() as td:
        home = Path(td)
        trackr = Trackr(home)
        try:
            t0 = time.monotonic()
            upd = update(trackr, archive=True, programme=True, full_history=False)
            cold_update_s = round(time.monotonic() - t0, 2)
            rows = []
            for p in PROFILES:
                start = time.monotonic()
                data = recommend(
                    trackr,
                    interests=p["interests"],
                    languages=p["languages"],
                    experience=p["experience"],
                    hours=p["hours"],
                    hours_now=p["hours_now"],
                    size=p["size"],
                    fast=True,
                    limit=3,
                )
                elapsed = round(time.monotonic() - start, 2)
                summary_txt = render_recommend(data, detail="summary")
                full_txt = render_recommend(data, detail="full")
                recs = data["recommended"]
                row = {
                    "id": p["id"],
                    "label": p["label"],
                    "mode": data["mode"],
                    "seconds": elapsed,
                    "orgs": [r["name"] for r in recs],
                    "repos": [r.get("repository") for r in recs],
                    "has_policy_quotes": sum(
                        1
                        for r in recs
                        if any(t["quotes"] for t in (r.get("policy") or {}).get("topics", {}).values())
                    ),
                    "has_issues": sum(len((r.get("issues") or {}).get("issues", [])) for r in recs),
                    "summary_chars": len(summary_txt),
                    "summary_tokens": est_tokens(summary_txt),
                    "full_chars": len(full_txt),
                    "full_tokens": est_tokens(full_txt),
                    "summary_text": summary_txt,
                }
                rows.append(row)
                print(
                    f"{p['id']:<15} {elapsed:>5.2f}s  orgs={row['orgs']}  repos={row['repos']}  "
                    f"pol={row['has_policy_quotes']}/3  tok={row['summary_tokens']}",
                    flush=True,
                )
        finally:
            trackr.close()
    out = {
        "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "cold_modern_update_seconds": cold_update_s,
        "archive_summary": upd.get("archive", {}),
        "profiles": rows,
        "mean_warm_seconds": round(sum(r["seconds"] for r in rows) / len(rows), 2),
        "mean_summary_chars": round(sum(r["summary_chars"] for r in rows) / len(rows), 1),
        "mean_summary_tokens": round(sum(r["summary_tokens"] for r in rows) / len(rows), 1),
        "mean_full_tokens": round(sum(r["full_tokens"] for r in rows) / len(rows), 1),
    }
    (HERE / "profiles_result.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(
        f"\nCold modern update: {cold_update_s}s | Mean warm recommend: {out['mean_warm_seconds']}s | "
        f"Mean summary: {out['mean_summary_chars']} chars ({out['mean_summary_tokens']} est. tokens)",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
