"""Benchmark cold vs warm latency across instant and standard depths on a copied warm archive."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.matching import recommend

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent

PROFILES = [
    ("cpp_quant", "C++, low-latency systems, numerical methods, HPC"),
    ("python_ml", "Python, machine learning, deep learning, scientific computing"),
    ("rust_systems", "Rust, compilers, operating systems"),
    ("java_backend", "Java, backend services, databases, static analysis"),
    ("ts_fullstack", "TypeScript, web applications, education, React"),
    ("first_timer", "Python, JavaScript, beginner-friendly tools"),
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--home", type=Path, default=ROOT / ".work" / "heldout-policy-home")
    args = parser.parse_args()
    src_home = args.home
    for var in ("GSOC_TRACKR_GITHUB_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"):
        os.environ.pop(var, None)
    if not (src_home / "trackr.sqlite").is_file():
        raise SystemExit(f"Warm archive not found at {src_home}")
    with tempfile.TemporaryDirectory() as td:
        home = Path(td)
        shutil.copy2(src_home / "trackr.sqlite", home / "trackr.sqlite")
        if (src_home / "http-cache.sqlite").is_file():
            shutil.copy2(src_home / "http-cache.sqlite", home / "http-cache.sqlite")

        rows = []
        trackr = Trackr(home, auto_update=False)
        try:
            for pid, interests in PROFILES:
                # Cold match-cache instant
                t0 = time.monotonic()
                r_cold = recommend(trackr, interests=interests, depth="instant", limit=3)
                cold_instant = round(time.monotonic() - t0, 3)

                # Warm match-cache instant
                t1 = time.monotonic()
                r_warm = recommend(trackr, interests=interests, depth="instant", limit=3)
                warm_instant = round(time.monotonic() - t1, 3)

                # Standard depth (with bounded live check / cached HTTP)
                t2 = time.monotonic()
                r_std = recommend(trackr, interests=interests, depth="standard", limit=3)
                std_s = round(time.monotonic() - t2, 3)

                rows.append({
                    "id": pid,
                    "cold_instant_s": cold_instant,
                    "warm_instant_s": warm_instant,
                    "standard_s": std_s,
                    "top_orgs": [o["name"] for o in r_warm["recommended"]],
                    "top_repos": [o.get("repository") for o in r_std["recommended"]],
                    "freshness": r_cold.get("freshness"),
                })
                print(
                    f"{pid:<14} instant_cold={cold_instant:5.3f}s  instant_warm={warm_instant:5.3f}s  "
                    f"standard={std_s:5.3f}s  orgs={[o['name'] for o in r_warm['recommended']]}",
                    flush=True,
                )
        finally:
            trackr.close()

    summary = {
        "mean_cold_instant_s": round(sum(r["cold_instant_s"] for r in rows) / len(rows), 3),
        "mean_warm_instant_s": round(sum(r["warm_instant_s"] for r in rows) / len(rows), 3),
        "mean_standard_s": round(sum(r["standard_s"] for r in rows) / len(rows), 3),
        "max_warm_instant_s": max(r["warm_instant_s"] for r in rows),
        "max_standard_s": max(r["standard_s"] for r in rows),
        "profiles": rows,
    }
    (OUT_DIR / "report.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# Adaptive Depth & SQLite Performance Benchmark (v0.3)",
        "",
        f"- Mean cold `instant` (empty match-cache, warm SQLite): **{summary['mean_cold_instant_s']:.3f} s**",
        f"- Mean warm `instant` (warm match-cache, zero network): **{summary['mean_warm_instant_s']:.3f} s** (max {summary['max_warm_instant_s']:.3f} s, target <5 s)",
        f"- Mean `standard` (bounded live checks): **{summary['mean_standard_s']:.3f} s** (max {summary['max_standard_s']:.3f} s, target <20 s)",
        "",
        "| Profile | Cold instant | Warm instant | Standard | Top organisations |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for r in rows:
        lines.append(
            f"| `{r['id']}` | {r['cold_instant_s']:.3f} s | {r['warm_instant_s']:.3f} s | "
            f"{r['standard_s']:.3f} s | {', '.join(r['top_orgs'])} |"
        )
    (OUT_DIR / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("SUMMARY:", {k: v for k, v in summary.items() if k != "profiles"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
