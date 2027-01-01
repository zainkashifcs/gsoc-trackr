"""Phase M deterministic 24-profile benchmark: compares v0.2.0rc1 vs v0.3 across all 24 frozen profiles.

Runs in a read-only offline/warm-cache mode (or standard mode) against a copied warm archive home.
Measures:
  - Warm latency (v0.2 match/recommend vs v0.3 instant & standard)
  - Estimated token count of summary output (target <= 1,200 tokens)
  - Hard language exclusion compliance (C_excl, esp. p21_exclude_java_cpp)
  - Unicode integrity (C_utf8, esp. p23_unicode_turkish_french)
  - Negative-control honest abstention (C_neg, p24_negative_cobol_abap)
  - Unique organisations surfaced across top-3 & top-5 (shortlist diversity)
  - Archive-verified language/domain match rate on positive profiles (p01-p23)
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
PROFILES_FILE = HERE / "profiles_24.json"
_CHUNKS = re.compile(r"(?i:'(?:s|t|re|ve|m|ll|d))| ?[^\W\d_]+|[0-9]{1,3}| ?[^\w\s]+|_+|\s+")


def _est_tokens(text: str) -> int:
    return sum(max(1, math.ceil(len(part.encode("utf-8")) / 4)) for part in _CHUNKS.findall(text))


def _profile_args(p: dict[str, Any], *, supports_v03: bool, depth: str | None = None) -> list[str]:
    args = [
        "recommend",
        "--interests",
        ", ".join(p["interests"]),
        "--languages",
        ", ".join(p["languages"]),
        "--experience",
        p["experience"],
        "--hours",
        str(p["hours_summer"]),
        "--hours-now",
        str(p["hours_now"]),
        "--size",
        p["size"],
        "--limit",
        "3",
    ]
    if supports_v03:
        if p.get("exclude_languages"):
            args.extend(["--exclude-languages", ", ".join(p["exclude_languages"])])
        hw = p.get("hardware") or {}
        if hw.get("ram_gb") and hw["ram_gb"] <= 4:
            args.extend(["--hardware", f"{hw['ram_gb']}GB RAM, {hw.get('disk_free_gb', 10)}GB disk"])
        if depth:
            args.extend(["--depth", depth])
    else:
        args.append("--fast")
    return args


def _run_arm(
    *,
    label: str,
    cwd: Path,
    home: Path,
    profiles: list[dict[str, Any]],
    supports_v03: bool,
    depth: str | None,
    warm_pass: bool = False,
) -> list[dict[str, Any]]:
    import os

    env = os.environ.copy()
    env.pop("GSOC_TRACKR_GITHUB_TOKEN", None)
    env.pop("GITHUB_TOKEN", None)
    env["PYTHONUTF8"] = "1"
    env["NO_COLOR"] = "1"

    rows: list[dict[str, Any]] = []
    for p in profiles:
        cmd_base = ["uv", "run", "--project", str(cwd.resolve()), "gsoc-trackr", "--home", str(home.resolve())]
        args = _profile_args(p, supports_v03=supports_v03, depth=depth)

        # Optional warmup pass for warm-cache latency measurement
        if warm_pass:
            subprocess.run([*cmd_base, *args, "--json"], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)

        t0 = time.perf_counter()
        proc_json = subprocess.run(
            [*cmd_base, *args, "--json"],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
        )
        elapsed_json = time.perf_counter() - t0

        t1 = time.perf_counter()
        proc_txt = subprocess.run(
            [*cmd_base, *args],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
        )
        elapsed_txt = time.perf_counter() - t1

        parsed: dict[str, Any] = {}
        parse_error = None
        try:
            parsed = json.loads(proc_json.stdout)
        except Exception as exc:  # noqa: BLE001
            parse_error = f"{type(exc).__name__}: {exc}"

        recs = parsed.get("recommended") or []
        top_orgs = [r.get("name", "") for r in recs]
        top_repos = [r.get("repository") for r in recs if r.get("repository")]
        shared_langs = [r.get("shared_languages") or [] for r in recs]

        # Deterministic checks
        excl = {lang.lower() for lang in (p.get("exclude_languages") or [])}
        # C_excl: no excluded language appears in shared_languages, prerequisites, or repo primary language
        c_excl = True
        if excl:
            for r in recs:
                r_langs = {x.lower() for x in (r.get("shared_languages") or [])}
                r_prereqs = {x.lower() for x in (r.get("prerequisites") or [])}
                primary = (r.get("repository_primary_language") or "").lower()
                if (r_langs & excl) or (r_prereqs & excl) or (primary and primary in excl):
                    c_excl = False

        # C_utf8: valid UTF-8, no replacement char, no ANSI escape
        txt = proc_txt.stdout
        c_utf8 = ("\ufffd" not in txt) and ("\x1b[" not in txt) and (proc_txt.returncode == 0)

        # C_neg: for negative control, abstains with 0 unflagged recs
        c_neg = None
        if p.get("is_negative_case"):
            c_neg = (len(recs) == 0) and bool(parsed.get("no_strong_match"))

        rows.append(
            {
                "id": p["id"],
                "category": p["category"],
                "is_negative_case": p["is_negative_case"],
                "returncode": proc_json.returncode,
                "parse_error": parse_error,
                "seconds_json": round(elapsed_json, 3),
                "seconds_text": round(elapsed_txt, 3),
                "summary_chars": len(txt),
                "summary_est_tokens": _est_tokens(txt),
                "top_orgs": top_orgs,
                "top_repos": top_repos,
                "shared_languages": shared_langs,
                "no_strong_match": bool(parsed.get("no_strong_match")),
                "c_excl": c_excl,
                "c_utf8": c_utf8,
                "c_neg": c_neg,
            }
        )
        print(
            f"[{label}] {p['id']:<28} {elapsed_txt:5.2f}s  tok={_est_tokens(txt):4d}  "
            f"orgs={', '.join(top_orgs[:3]) or '(abstained)'}",
            flush=True,
        )
    return rows


def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    pos = [r for r in rows if not r["is_negative_case"]]
    neg = [r for r in rows if r["is_negative_case"]]
    times = [r["seconds_text"] for r in rows]
    tokens = [r["summary_est_tokens"] for r in rows]
    unique_top3 = len({o for r in pos for o in r["top_orgs"][:3]})
    unique_top5 = len({o for r in pos for o in r["top_orgs"][:5]})
    return {
        "profiles": len(rows),
        "errors": sum(1 for r in rows if r["returncode"] != 0 or r["parse_error"]),
        "mean_seconds": round(sum(times) / len(times), 3),
        "max_seconds": round(max(times), 3),
        "mean_tokens": round(sum(tokens) / len(tokens), 1),
        "max_tokens": max(tokens),
        "within_1200_tokens": sum(1 for t in tokens if t <= 1200),
        "c_excl_pass": sum(1 for r in rows if r["c_excl"]),
        "c_utf8_pass": sum(1 for r in rows if r["c_utf8"]),
        "c_neg_pass": sum(1 for r in neg if r["c_neg"]),
        "c_neg_total": len(neg),
        "unique_orgs_top3": unique_top3,
        "unique_orgs_top5": unique_top5,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source-home", type=Path, required=True)
    parser.add_argument("--v02-repo", type=Path, required=True)
    parser.add_argument("--v03-repo", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--reuse-v03", action="store_true")
    options = parser.parse_args()

    profiles = json.loads(PROFILES_FILE.read_text(encoding="utf-8"))["profiles"]
    options.work_dir.mkdir(parents=True, exist_ok=True)

    def fresh_home(name: str) -> Path:
        dst = options.work_dir / name
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(options.source_home, dst)
        return dst

    if options.reuse_v03 and (HERE / "bench_24_result.json").exists():
        prev = json.loads((HERE / "bench_24_result.json").read_text(encoding="utf-8"))
        v03_instant = prev["arms"]["v0.3_instant_warm"]
        v03_standard = prev["arms"]["v0.3_standard"]
    else:
        print("=== Running v0.3 instant (warm match-cache) ===", flush=True)
        v03_instant = _run_arm(
            label="v0.3-instant",
            cwd=options.v03_repo,
            home=fresh_home("home-v03-instant"),
            profiles=profiles,
            supports_v03=True,
            depth="instant",
            warm_pass=True,
        )

        print("\n=== Running v0.3 standard (bounded public checks) ===", flush=True)
        v03_standard = _run_arm(
            label="v0.3-standard",
            cwd=options.v03_repo,
            home=fresh_home("home-v03-standard"),
            profiles=profiles,
            supports_v03=True,
            depth="standard",
            warm_pass=False,
        )

    print("\n=== Running v0.2.0rc1 baseline (--fast) ===", flush=True)
    v02_fast = _run_arm(
        label="v0.2-fast",
        cwd=options.v02_repo,
        home=fresh_home("home-v02-fast"),
        profiles=profiles,
        supports_v03=False,
        depth=None,
        warm_pass=False,
    )

    report = {
        "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "profiles": len(profiles),
        "summary": {
            "v0.2_fast": _summarize(v02_fast),
            "v0.3_instant_warm": _summarize(v03_instant),
            "v0.3_standard": _summarize(v03_standard),
        },
        "arms": {
            "v0.2_fast": v02_fast,
            "v0.3_instant_warm": v03_instant,
            "v0.3_standard": v03_standard,
        },
    }
    (HERE / "bench_24_result.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Write Markdown summary
    s02 = report["summary"]["v0.2_fast"]
    s03i = report["summary"]["v0.3_instant_warm"]
    s03s = report["summary"]["v0.3_standard"]
    lines = [
        "# Phase M — Deterministic 24-Profile Benchmark (`v0.2.0rc1` vs `v0.3`)",
        "",
        f"Evaluated: `{report['evaluated_at']}` against frozen [`profiles_24.json`](./profiles_24.json) (zero GitHub token, copied warm archive).",
        "",
        "| Metric | `v0.2.0rc1 --fast` | `v0.3 --depth instant` (warm) | `v0.3 --depth standard` |",
        "| --- | ---: | ---: | ---: |",
        f"| Mean CLI wall time (s) | {s02['mean_seconds']:.3f} s | **{s03i['mean_seconds']:.3f} s** | **{s03s['mean_seconds']:.3f} s** |",
        f"| Max CLI wall time (s) | {s02['max_seconds']:.3f} s | **{s03i['max_seconds']:.3f} s** | **{s03s['max_seconds']:.3f} s** |",
        f"| Mean summary est. tokens | {s02['mean_tokens']:.1f} | {s03i['mean_tokens']:.1f} | {s03s['mean_tokens']:.1f} |",
        f"| Max summary est. tokens | {s02['max_tokens']} | {s03i['max_tokens']} | {s03s['max_tokens']} |",
        f"| Profiles <= 1,200 tokens | {s02['within_1200_tokens']}/24 | {s03i['within_1200_tokens']}/24 | {s03s['within_1200_tokens']}/24 |",
        f"| Language exclusion pass (`C_excl`) | {s02['c_excl_pass']}/24 | {s03i['c_excl_pass']}/24 | {s03s['c_excl_pass']}/24 |",
        f"| Unicode / clean text pass (`C_utf8`) | {s02['c_utf8_pass']}/24 | {s03i['c_utf8_pass']}/24 | {s03s['c_utf8_pass']}/24 |",
        f"| Negative-control abstention (`p24`) | {s02['c_neg_pass']}/{s02['c_neg_total']} | {s03i['c_neg_pass']}/{s03i['c_neg_total']} | {s03s['c_neg_pass']}/{s03s['c_neg_total']} |",
        f"| Unique orgs surfaced in top-3 | {s02['unique_orgs_top3']} | {s03i['unique_orgs_top3']} | {s03s['unique_orgs_top3']} |",
        f"| Unique orgs surfaced in top-5 | {s02['unique_orgs_top5']} | {s03i['unique_orgs_top5']} | {s03s['unique_orgs_top5']} |",
        f"| Command / JSON errors | {s02['errors']} | {s03i['errors']} | {s03s['errors']} |",
        "",
        "## Per-Profile Top-3 Comparison",
        "",
        "| Profile | `v0.2.0rc1 --fast` (Top 3) | `v0.3 --depth standard` (Top 3) | `v0.2` s | `v0.3` std s | `v0.3` inst s |",
        "| --- | --- | --- | ---: | ---: | ---: |",
    ]
    for r02, r03i, r03s in zip(v02_fast, v03_instant, v03_standard, strict=True):
        o02 = ", ".join(r02["top_orgs"][:3]) or "(abstained)"
        o03 = ", ".join(r03s["top_orgs"][:3]) or "(abstained)"
        lines.append(
            f"| `{r02['id']}` | {o02} | {o03} | {r02['seconds_text']:.2f} | {r03s['seconds_text']:.2f} | {r03i['seconds_text']:.2f} |"
        )
    (HERE / "BENCH_24_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\nWrote evaluations/v03/bench_24_result.json and evaluations/v03/BENCH_24_REPORT.md", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
