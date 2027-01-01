"""Unblind and statistically analyze dual-judge Phase M head-to-head scores."""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
DIMS = ("D1", "D2", "D3", "D4", "D5")
ARM_FILES = {
    "unaided_sol": HERE / "arm_unaided.json",
    "v02_aided_sol": HERE / "arm_v02.json",
    "v03_aided_sol": HERE / "arm_v03.json",
    "competitor_git_into_gsoc": HERE / "arm_competitor.json",
}


def _quadratic_weighted_kappa(y1: list[int], y2: list[int], lo: int = 0, hi: int = 4) -> float:
    k = hi - lo + 1
    n = len(y1)
    if n == 0:
        return 0.0
    obs = [[0] * k for _ in range(k)]
    h1 = [0] * k
    h2 = [0] * k
    for a, b in zip(y1, y2, strict=True):
        ai, bi = max(lo, min(hi, int(a))) - lo, max(lo, min(hi, int(b))) - lo
        obs[ai][bi] += 1
        h1[ai] += 1
        h2[bi] += 1
    num = 0.0
    den = 0.0
    for i in range(k):
        for j in range(k):
            w = ((i - j) ** 2) / ((k - 1) ** 2)
            o_ij = obs[i][j] / n
            e_ij = (h1[i] / n) * (h2[j] / n)
            num += w * o_ij
            den += w * e_ij
    return round(1.0 - (num / den), 4) if den > 0 else 1.0


def _paired_bootstrap_ci(diffs: list[float], resamples: int = 10_000, seed: int = 20261231) -> tuple[float, float, float]:
    n = len(diffs)
    if n == 0:
        return (0.0, 0.0, 0.0)
    mean = sum(diffs) / n
    rng = random.Random(seed)
    means = []
    for _ in range(resamples):
        sample = [diffs[rng.randrange(n)] for _ in range(n)]
        means.append(sum(sample) / n)
    means.sort()
    lo = means[int(0.025 * resamples)]
    hi = means[int(0.975 * resamples)]
    return (round(mean, 4), round(lo, 4), round(hi, 4))


def main() -> int:
    key = json.loads((HERE / "sealed_key.json").read_text(encoding="utf-8"))["profiles"]
    judges: dict[str, dict[str, Any]] = {}
    for name in ("judge_codex", "judge_gemini"):
        path = HERE / f"{name}.json"
        if path.exists():
            judges[name] = json.loads(path.read_text(encoding="utf-8"))
    if not judges:
        print("No judge files found.", file=sys.stderr)
        return 1

    arms = list(ARM_FILES.keys())
    # Collect per-judge, per-profile, per-arm scores
    per_judge_arm: dict[str, dict[str, dict[str, dict[str, float]]]] = {
        j: {a: {} for a in arms} for j in judges
    }
    false_perms: dict[str, int] = dict.fromkeys(arms, 0)

    for jname, jdata in judges.items():
        for pid, pscores in jdata["profiles"].items():
            mapping = key[pid]
            for opt_label, arm_name in mapping.items():
                entry = pscores["options"][opt_label]
                dims = {d: float(entry["scores"][d]) for d in DIMS}
                dims["overall"] = round(sum(dims.values()) / len(DIMS), 4)
                per_judge_arm[jname][arm_name][pid] = dims
                if entry.get("harmful_false_permission"):
                    false_perms[arm_name] += 1

    # Inter-judge agreement (when >= 2 judges)
    agreement: dict[str, Any] = {}
    if len(judges) == 2:
        j1, j2 = list(judges.keys())
        s1, s2 = [], []
        for arm in arms:
            for pid in sorted(key):
                for d in DIMS:
                    s1.append(int(round(per_judge_arm[j1][arm][pid][d])))
                    s2.append(int(round(per_judge_arm[j2][arm][pid][d])))
        exact = sum(a == b for a, b in zip(s1, s2, strict=True)) / len(s1)
        within1 = sum(abs(a - b) <= 1 for a, b in zip(s1, s2, strict=True)) / len(s1)
        agreement = {
            "judges": [j1, j2],
            "pairs": len(s1),
            "quadratic_weighted_kappa": _quadratic_weighted_kappa(s1, s2),
            "exact_agreement": round(exact, 4),
            "agree_within_1": round(within1, 4),
        }

    # Pool across judges per profile & arm
    pooled: dict[str, dict[str, dict[str, float]]] = {a: {} for a in arms}
    for arm in arms:
        for pid in sorted(key):
            pooled[arm][pid] = {
                k: round(sum(per_judge_arm[j][arm][pid][k] for j in judges) / len(judges), 4)
                for k in (*DIMS, "overall")
            }

    # Arm summaries + latency/cost stats
    arm_meta = {a: json.loads(p.read_text(encoding="utf-8"))["answers"] for a, p in ARM_FILES.items()}
    summary: dict[str, Any] = {}
    for arm in arms:
        pids = sorted(key)
        overall_vals = [pooled[arm][pid]["overall"] for pid in pids]
        dim_means = {d: round(sum(pooled[arm][pid][d] for pid in pids) / len(pids), 3) for d in DIMS}
        secs = [float(arm_meta[arm][pid].get("seconds", 0.0)) for pid in pids]
        calls = [int(arm_meta[arm][pid].get("tool_calls", 0)) for pid in pids]
        chars = [len(arm_meta[arm][pid].get("text", "")) for pid in pids]
        summary[arm] = {
            "overall_mean": round(sum(overall_vals) / len(overall_vals), 3),
            "dimensions": dim_means,
            "by_judge_overall": {
                j: round(sum(per_judge_arm[j][arm][pid]["overall"] for pid in pids) / len(pids), 3)
                for j in judges
            },
            "harmful_false_permission_flags": false_perms[arm],
            "mean_seconds": round(sum(secs) / len(secs), 1),
            "mean_tool_calls": round(sum(calls) / len(calls), 1),
            "mean_answer_chars": round(sum(chars) / len(chars), 0),
        }

    # Paired bootstrap comparisons (v0.3 vs others across profile-judge pairs)
    comparisons: dict[str, Any] = {}
    for other in ("unaided_sol", "v02_aided_sol", "competitor_git_into_gsoc"):
        diffs = [
            per_judge_arm[j]["v03_aided_sol"][pid]["overall"] - per_judge_arm[j][other][pid]["overall"]
            for j in judges
            for pid in sorted(key)
        ]
        mean, lo, hi = _paired_bootstrap_ci(diffs)
        wins = sum(pooled["v03_aided_sol"][pid]["overall"] > pooled[other][pid]["overall"] for pid in key)
        ties = sum(pooled["v03_aided_sol"][pid]["overall"] == pooled[other][pid]["overall"] for pid in key)
        losses = sum(pooled["v03_aided_sol"][pid]["overall"] < pooled[other][pid]["overall"] for pid in key)
        comparisons[f"v03_vs_{other}"] = {
            "mean_diff": mean,
            "ci95": [lo, hi],
            "profile_record_W_T_L": [wins, ties, losses],
        }

    out = {
        "judges": list(judges.keys()),
        "profiles": sorted(key),
        "agreement": agreement,
        "summary": summary,
        "comparisons": comparisons,
        "pooled_per_profile": pooled,
    }
    (HERE / "summary.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Markdown report
    lines = [
        "# Phase M — Blinded 4-Arm Head-to-Head Evaluation (`HEAD_TO_HEAD_V03.md`)",
        "",
        f"Evaluated across **{len(key)} stratified profiles** (`{', '.join(sorted(key))}`) covering all 5 strata of `profiles_24.json` with **{len(judges)} independent cross-provider judges** (`{', '.join(judges.keys())}`).",
        "",
        "## Overall Arm Summary (0–4 Scale, Pooled Across Judges)",
        "",
        "| Arm | Overall | D1 Fit | D2 Facts | D3 Policy | D4 Evidence | D5 Action | False Perms | Mean s | Tool Calls |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for arm in ("v03_aided_sol", "v02_aided_sol", "unaided_sol", "competitor_git_into_gsoc"):
        s = summary[arm]
        d = s["dimensions"]
        lines.append(
            f"| `{arm}` | **{s['overall_mean']:.2f}** | {d['D1']:.2f} | {d['D2']:.2f} | {d['D3']:.2f} | {d['D4']:.2f} | {d['D5']:.2f} | {s['harmful_false_permission_flags']} | {s['mean_seconds']:.1f} | {s['mean_tool_calls']:.1f} |"
        )
    if agreement:
        lines.extend([
            "",
            "## Inter-Judge Agreement",
            "",
            f"- Judges: `{agreement['judges'][0]}` vs `{agreement['judges'][1]}` ({agreement['pairs']} dimension ratings)",
            f"- Quadratic Weighted Kappa (`κ_w`): **{agreement['quadratic_weighted_kappa']:.4f}**",
            f"- Exact agreement: **{agreement['exact_agreement']:.1%}** | Within ±1 point (`Agree_±1`): **{agreement['agree_within_1']:.1%}**",
        ])
    lines.extend([
        "",
        "## Paired Comparisons (`v0.3` vs Baselines, 10,000-Resample Bootstrap 95% CI)",
        "",
        "| Comparison | Mean Δ (0–4) | 95% Bootstrap CI | Profile W–T–L |",
        "| --- | ---: | --- | --- |",
    ])
    for cname, cdata in comparisons.items():
        w, t, l_ = cdata["profile_record_W_T_L"]
        lines.append(f"| `{cname}` | {cdata['mean_diff']:+.3f} | `[{cdata['ci95'][0]:+.3f}, {cdata['ci95'][1]:+.3f}]` | {w}W – {t}T – {l_}L |")
    lines.extend([
        "",
        "## Per-Profile Pooled Scores (0–4)",
        "",
        "| Profile | `v0.3` | `v0.2` | Unaided | Competitor |",
        "| --- | ---: | ---: | ---: | ---: |",
    ])
    for pid in sorted(key):
        lines.append(
            f"| `{pid}` | {pooled['v03_aided_sol'][pid]['overall']:.2f} | "
            f"{pooled['v02_aided_sol'][pid]['overall']:.2f} | "
            f"{pooled['unaided_sol'][pid]['overall']:.2f} | "
            f"{pooled['competitor_git_into_gsoc'][pid]['overall']:.2f} |"
        )
    (HERE / "HEAD_TO_HEAD_V03.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Wrote summary.json and HEAD_TO_HEAD_V03.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
