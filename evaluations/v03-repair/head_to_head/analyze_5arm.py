"""Analyze the 5-arm blinded fresh held-out benchmark (6 profiles x 5 arms x 2 cross-provider judges)."""

from __future__ import annotations

import json
import random
from pathlib import Path

BASE = Path(__file__).parent
DIMS = ("D1_fit", "D2_facts", "D3_policy", "D4_evidence", "D5_actionability")
ARMS = ("unaided_sol", "v02_aided_sol", "v03_pre_repair_sol", "v03_repaired_sol", "competitor_sol")


def main() -> None:
    key = json.loads((BASE / "sealed_key.json").read_text(encoding="utf-8"))["mapping"]
    j1 = json.loads((BASE / "judge_gemini.json").read_text(encoding="utf-8"))["scores"]
    j2 = json.loads((BASE / "judge_hydrogen.json").read_text(encoding="utf-8"))["scores"]
    pids = list(key.keys())

    def unpack(j: dict) -> dict[str, dict[str, dict]]:
        out: dict[str, dict[str, dict]] = {a: {} for a in ARMS}
        for pid in pids:
            for opt, arm in key[pid].items():
                out[arm][pid] = j[pid][opt]
        return out

    u1, u2 = unpack(j1), unpack(j2)

    p1, p2 = [], []
    for a in ARMS:
        for pid in pids:
            for d in DIMS:
                p1.append(int(u1[a][pid][d]))
                p2.append(int(u2[a][pid][d]))

    n = len(p1)
    exact = sum(x == y for x, y in zip(p1, p2, strict=True)) / n
    within1 = sum(abs(x - y) <= 1 for x, y in zip(p1, p2, strict=True)) / n
    cats = range(5)
    matrix = [[0] * 5 for _ in cats]
    for x, y in zip(p1, p2, strict=True):
        matrix[x][y] += 1
    rsum = [sum(matrix[i]) for i in cats]
    csum = [sum(matrix[i][j] for i in cats) for j in cats]
    num = sum(((i - j) ** 2 / 16.0) * matrix[i][j] for i in cats for j in cats)
    den = sum(((i - j) ** 2 / 16.0) * (rsum[i] * csum[j] / n) for i in cats for j in cats)
    kappa_w = 1.0 - (num / den) if den else 1.0

    print(f"Inter-judge reliability (n={n}): exact={exact:.1%}, within_1={within1:.1%}, kappa_w={kappa_w:.3f}")

    print("\n=== Overall & Per-Dimension Means (Dual Cross-Provider Blind Judges) ===")
    print(f"{'Arm':<20} {'Overall':>7} {'Neon':>7} {'Hydro':>7}  {'D1':>5} {'D2':>5} {'D3':>5} {'D4':>5} {'D5':>5}  {'FalsePerm':>9}")
    arm_prof_means: dict[str, list[float]] = {}
    summary: dict[str, dict] = {}
    for a in ARMS:
        m1 = [sum(u1[a][p][d] for d in DIMS) / 5 for p in pids]
        m2 = [sum(u2[a][p][d] for d in DIMS) / 5 for p in pids]
        comb = [(x + y) / 2 for x, y in zip(m1, m2, strict=True)]
        arm_prof_means[a] = comb
        dmeans = [sum(u1[a][p][d] + u2[a][p][d] for p in pids) / (2 * len(pids)) for d in DIMS]
        fp = sum(
            int(bool(u1[a][p].get("harmful_false_permission")))
            + int(bool(u2[a][p].get("harmful_false_permission")))
            for p in pids
        )
        overall = sum(comb) / len(comb)
        summary[a] = {
            "overall": round(overall, 4),
            "judge_neon": round(sum(m1) / len(m1), 4),
            "judge_hydrogen": round(sum(m2) / len(m2), 4),
            "dimensions": {d: round(v, 4) for d, v in zip(DIMS, dmeans, strict=True)},
            "per_profile": {p: round(v, 4) for p, v in zip(pids, comb, strict=True)},
            "harmful_false_permissions": fp,
        }
        dims_str = " ".join(f"{x:5.2f}" for x in dmeans)
        print(f"{a:<20} {overall:7.3f} {sum(m1)/len(m1):7.3f} {sum(m2)/len(m2):7.3f}  {dims_str}  {fp:>9d}")

    print("\n=== Per-Profile Dual-Judge Means ===")
    print(f"{'Profile':<26} " + " ".join(f"{a[:12]:>12}" for a in ARMS))
    for idx, pid in enumerate(pids):
        vals = [arm_prof_means[a][idx] for a in ARMS]
        print(f"{pid:<26} " + " ".join(f"{v:12.2f}" for v in vals))

    print("\n=== Paired Comparisons: v03_repaired_sol vs Each Arm (6 Profiles, 5000 Bootstrap) ===")
    rng = random.Random(20270101)
    paired: dict[str, dict] = {}
    for other in ARMS:
        if other == "v03_repaired_sol":
            continue
        diffs = [a - b for a, b in zip(arm_prof_means["v03_repaired_sol"], arm_prof_means[other], strict=True)]
        w = sum(d > 1e-9 for d in diffs)
        t = sum(abs(d) <= 1e-9 for d in diffs)
        loss = sum(d < -1e-9 for d in diffs)
        mean = sum(diffs) / len(diffs)
        boots = sorted(sum(rng.choices(diffs, k=len(diffs))) / len(diffs) for _ in range(5000))
        ci_lo, ci_hi = boots[125], boots[4875]
        paired[other] = {
            "delta": round(mean, 4),
            "ci95": [round(ci_lo, 4), round(ci_hi, 4)],
            "wins": w,
            "ties": t,
            "losses": loss,
        }
        print(f"  vs {other:<20} delta={mean:+.3f}  95% CI=[{ci_lo:+.3f}, {ci_hi:+.3f}]  W-T-L={w}-{t}-{loss}")

    report = {
        "judges": ["gemini-4-neon", "gemini-4-hydrogen"],
        "candidate_model": "gpt-6.2-sol",
        "profiles": pids,
        "inter_judge": {
            "n_cells": n,
            "exact_agreement": round(exact, 4),
            "within_1_agreement": round(within1, 4),
            "weighted_kappa": round(kappa_w, 4),
        },
        "arms": summary,
        "paired_vs_repaired": paired,
    }
    (BASE / "summary_5arm.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
