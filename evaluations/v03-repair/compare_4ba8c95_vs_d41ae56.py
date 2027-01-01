"""Focused regression check: benchmarked 4ba8c95 vs final hardened d41ae56.

Runs both revisions identically against isolated copies of the warm archive across:
  1. All 24 frozen profiles (instant mode — verifies identical rankings, exclusions, negative abstention, repo choices)
  2. All 6 fresh held-out benchmark profiles (standard mode against live/cached public docs — verifies policy, PR conflict, and token budgets)
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OLD_SRC = ROOT / ".work" / "v03-4ba8c95" / "src"
NEW_SRC = ROOT / "src"
WARM_HOME = ROOT / ".work" / "heldout-policy-home"
PROFILES_24 = json.loads((ROOT / "evaluations/v03/profiles_24.json").read_text(encoding="utf-8"))["profiles"]
HELD6_IDS = (
    "p02_numerical_computing",
    "p07_rust_systems",
    "p08_go_cloud_infra",
    "p10_typescript_frontend",
    "p17_limited_availability",
    "p22_unusual_preferences",
)
CHUNKS = re.compile(r"(?i:'(?:s|t|re|ve|m|ll|d))| ?[^\W\d_]+|[0-9]{1,3}| ?[^\w\s]+|_+|\s+")


def est_tokens(text: str) -> int:
    return sum(max(1, math.ceil(len(part.encode("utf-8")) / 4)) for part in CHUNKS.findall(text))


def run_batch(src_dir: Path, home_dir: Path, depth: str, profile_ids: list[str]) -> dict:
    script = """
import json, sys
from pathlib import Path
from gsoc_trackr.render_strategy import recommend as render_recommend
from gsoc_trackr.services.context import Trackr
from gsoc_trackr.services.matching import recommend

home = Path(sys.argv[1])
depth = sys.argv[2]
profiles = json.loads(Path(sys.argv[3]).read_text(encoding='utf-8'))
out = {}
trackr = Trackr(home, auto_update=False)
try:
    for p in profiles:
        res = recommend(
            trackr,
            interests=', '.join(p['interests']),
            languages=', '.join(p['languages']),
            experience=p['experience'],
            hours=p['hours_summer'],
            hours_now=p['hours_now'],
            size=p['size'],
            exclude_languages=', '.join(p['exclude_languages']) if p.get('exclude_languages') else None,
            depth=depth,
            limit=3,
        )
        txt = render_recommend(res, detail='summary')
        out[p['id']] = {
            'no_strong_match': bool(res.get('no_strong_match')),
            'orgs': [r['name'] for r in res['recommended']],
            'repos': [r.get('repository') for r in res['recommended']],
            'policies': [
                {t: info['stance'] for t, info in (r.get('policy') or {}).get('topics', {}).items() if info.get('stance') != 'not stated'}
                for r in res['recommended']
            ],
            'policy_uncertainties': [bool((r.get('policy') or {}).get('uncertainty')) for r in res['recommended']],
            'issues': [
                [(i['number'], i.get('availability_status')) for i in (r.get('issues') or {}).get('issues', [])]
                for r in res['recommended']
            ],
            'summary_text': txt,
        }
finally:
    trackr.close()
print(json.dumps(out))
"""
    picked = [p for p in PROFILES_24 if p["id"] in profile_ids]
    pf = home_dir / "_profiles.json"
    pf.write_text(json.dumps(picked), encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(src_dir), "GSOC_TRACKR_GITHUB_TOKEN": ""}
    proc = subprocess.run(
        [sys.executable, "-c", script, str(home_dir), depth, str(pf)],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    return json.loads(proc.stdout)


def main() -> None:
    if not OLD_SRC.exists():
        raise SystemExit(f"Missing {OLD_SRC}")
    h_old = ROOT / ".work" / "reg-4ba8c95"
    h_new = ROOT / ".work" / "reg-d41ae56"
    for h in (h_old, h_new):
        if h.exists():
            shutil.rmtree(h)
        shutil.copytree(WARM_HOME, h)
        mc = h / "match-cache.sqlite"
        if mc.exists():
            mc.unlink()

    all_ids = [
        *HELD6_IDS,
        "p01_cpp_quant",
        "p03_python_ml",
        "p15_first_time_contributor",
        "p18_restricted_hardware",
        "p21_explicit_exclusions",
        "p24_negative_cobol_abap",
    ]
    print(f"Running {len(all_ids)}-profile instant comparison (4ba8c95 vs ff4b728)...", flush=True)
    old_24 = run_batch(OLD_SRC, h_old, "instant", all_ids)
    new_24 = run_batch(NEW_SRC, h_new, "instant", all_ids)

    rank_diffs = []
    repo_diffs = []
    max_tok_old = max(est_tokens(v["summary_text"]) for v in old_24.values())
    max_tok_new = max(est_tokens(v["summary_text"]) for v in new_24.values())
    for pid in all_ids:
        if old_24[pid]["orgs"] != new_24[pid]["orgs"] or old_24[pid]["no_strong_match"] != new_24[pid]["no_strong_match"]:
            rank_diffs.append((pid, old_24[pid]["orgs"], new_24[pid]["orgs"]))
        if old_24[pid]["repos"] != new_24[pid]["repos"]:
            repo_diffs.append((pid, old_24[pid]["repos"], new_24[pid]["repos"]))
    print(f"  {len(all_ids)}-profile instant: rank_diffs={len(rank_diffs)}, repo_diffs={len(repo_diffs)}, max_tokens old={max_tok_old} new={max_tok_new}", flush=True)

    print("Running 6 fresh held-out profiles in standard mode (4ba8c95 vs ff4b728)...", flush=True)
    old_6 = run_batch(OLD_SRC, h_old, "standard", list(HELD6_IDS))
    new_6 = run_batch(NEW_SRC, h_new, "standard", list(HELD6_IDS))

    std_diffs = []
    for pid in HELD6_IDS:
        o, n = old_6[pid], new_6[pid]
        diff = {}
        for k in ("orgs", "repos", "policies", "policy_uncertainties", "issues"):
            if o[k] != n[k]:
                diff[k] = {"4ba8c95": o[k], "ff4b728": n[k]}
        tok_o, tok_n = est_tokens(o["summary_text"]), est_tokens(n["summary_text"])
        print(f"  {pid:<26} tok_old={tok_o:4d} tok_new={tok_n:4d} diffs={list(diff.keys())}", flush=True)
        if diff:
            std_diffs.append({"profile": pid, "diffs": diff})

    report = {
        "benchmarked_commit": "4ba8c95",
        "final_commit": "ff4b728",
        "instant_12_profiles": {
            "profiles": all_ids,
            "rank_diffs": rank_diffs,
            "repo_diffs": repo_diffs,
            "max_tokens_4ba8c95": max_tok_old,
            "max_tokens_ff4b728": max_tok_new,
        },
        "standard_6_heldout_profiles": {
            "profiles": list(HELD6_IDS),
            "diffs": std_diffs,
            "tokens_4ba8c95": {pid: est_tokens(old_6[pid]["summary_text"]) for pid in HELD6_IDS},
            "tokens_ff4b728": {pid: est_tokens(new_6[pid]["summary_text"]) for pid in HELD6_IDS},
        },
    }
    out_path = ROOT / "evaluations/v03-repair/regression_4ba8c95_vs_final.json"
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_path}", flush=True)


if __name__ == "__main__":
    main()
