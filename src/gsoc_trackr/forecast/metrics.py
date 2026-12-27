"""Scores for probability forecasts, with uncertainty taken over years."""

from __future__ import annotations

import math
from collections.abc import Sequence
from itertools import product
from statistics import fmean, stdev

from gsoc_trackr.forecast.linear import fit_logistic, logit

CLIP = 0.01
# Two-sided 95% Student t quantiles by degrees of freedom.
_T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262,
        10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120}  # fmt: skip


def brier(p: Sequence[float], y: Sequence[int]) -> float:
    return fmean((a - b) ** 2 for a, b in zip(p, y, strict=True))


def log_loss(p: Sequence[float], y: Sequence[int], clip: float = CLIP) -> float:
    total = 0.0
    for a, b in zip(p, y, strict=True):
        q = min(max(a, clip), 1 - clip)
        total -= math.log(q if b else 1 - q)
    return total / len(p)


def auc(p: Sequence[float], y: Sequence[int]) -> float | None:
    """Chance that a random positive outranks a random negative. Ties count half."""
    positives, negatives = sum(y), len(y) - sum(y)
    if not positives or not negatives:
        return None
    order = sorted(range(len(p)), key=lambda i: p[i])
    rank_sum, i = 0.0, 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and p[order[j + 1]] == p[order[i]]:
            j += 1
        rank_sum += sum(y[order[k]] for k in range(i, j + 1)) * ((i + j) / 2 + 1)
        i = j + 1
    return (rank_sum - positives * (positives + 1) / 2) / (positives * negatives)


def reliability(p: Sequence[float], y: Sequence[int], bins: int = 10) -> list[dict]:
    groups: dict[int, list[tuple[float, int]]] = {}
    for a, b in zip(p, y, strict=True):
        groups.setdefault(min(int(a * bins), bins - 1), []).append((a, b))
    return [
        {
            "bin": f"{k / bins:.1f}-{(k + 1) / bins:.1f}",
            "n": len(g),
            "forecast": fmean(a for a, _ in g),
            "observed": fmean(b for _, b in g),
        }
        for k, g in sorted(groups.items())
    ]


def expected_calibration_error(table: Sequence[dict]) -> float:
    total = sum(row["n"] for row in table)
    return sum(row["n"] * abs(row["forecast"] - row["observed"]) for row in table) / total


def calibration_line(p: Sequence[float], y: Sequence[int]) -> tuple[float, float]:
    """Intercept and slope of outcome on forecast log-odds. Perfect calibration is 0 and 1."""
    rows = [(logit(min(max(a, 1e-4), 1 - 1e-4)),) for a in p]
    fit = fit_logistic(rows, y, penalty=1e-6)
    slope = fit.beta[1] / fit.scales[0]
    return fit.beta[0] - slope * fit.means[0], slope


def paired_difference(a: Sequence[float], b: Sequence[float]) -> dict:
    """Compare two yearly score lists. Negative means ``a`` scored lower, which is better."""
    differences = [x - z for x, z in zip(a, b, strict=True)]
    n, mean, base = len(differences), fmean(differences), fmean(b)
    half = _T95[n - 1] * stdev(differences) / math.sqrt(n) if n > 1 else math.inf
    extreme = sum(
        abs(fmean(s * d for s, d in zip(signs, differences, strict=True))) >= abs(mean) - 1e-15
        for signs in product((1, -1), repeat=n)
    )
    return {
        "years": n,
        "mean": mean,
        "low": mean - half,
        "high": mean + half,
        "years_better": sum(d < 0 for d in differences),
        "relative": mean / base if base else 0.0,
        "sign_flip_p": extreme / 2**n,
    }


def meets_claim_rule(difference: dict, minimum_gain: float = 0.02) -> bool:
    return difference["high"] < 0 and difference["relative"] <= -minimum_gain
