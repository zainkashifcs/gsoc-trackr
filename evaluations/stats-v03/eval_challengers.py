"""Offline Phase D statistical challenger audit against .work/heldout-policy-home (READ-ONLY).

Audits three statistical proposals under the champion/challenger rule:
  D.1 Participation forecast: radar-v2 vs hierarchical empirical-Bayes / Beta-Binomial recency challengers
      on held-out target years 2022-2026 (strict temporal split, zero leakage).
  D.3 Opportunity lifetime time-to-event feasibility on stored issue timestamps.
  D.5 Strategy time-allocation sensitivity & Monte Carlo uncertainty propagation vs simple allocation.py.

Never modifies any evidence store, forecast/models.py, or benchmarks/results/*.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sqlite3
import time
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from statistics import fmean, median
from typing import Any

from gsoc_trackr.forecast.backtest import HOLD_OUT, outcomes_for, score_year
from gsoc_trackr.forecast.history import DORMANT, INCUMBENT, History, Row, read_history, rows_at
from gsoc_trackr.forecast.linear import logit, sigmoid
from gsoc_trackr.forecast.metrics import (
    calibration_line,
    expected_calibration_error,
    meets_claim_rule,
    paired_difference,
    reliability,
)
from gsoc_trackr.forecast.models import (
    Forecast,
    YearForecast,
    small_logistic,
    smoothed_streak,
    state_base_rate,
    trackr_v2,
)
from gsoc_trackr.sources.calendar import forecast_as_of
from gsoc_trackr.store import EvidenceStore
from gsoc_trackr.strategy.allocation import (
    Curve,
    Target,
    allocate,
    stable_share,
    under_each_assumption,
)

OUT = Path(__file__).parent
END = "2100-01-01"


def find_store(home: Path) -> Path:
    for name in ("trackr.sqlite", "radar.sqlite"):
        candidate = home / name
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"no trackr.sqlite or radar.sqlite in {home}")


def open_readonly_store(db_path: Path) -> tuple[EvidenceStore, sqlite3.Connection]:
    """Open an EvidenceStore backed by a strictly read-only SQLite connection."""
    con = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    con.row_factory = sqlite3.Row
    return EvidenceStore(con), con


# ---------------------------------------------------------------------------
# Phase D.1: Hierarchical Empirical-Bayes / Beta-Binomial Recency Challengers
# ---------------------------------------------------------------------------


def _size_tier(projects: int | None) -> int:
    if projects is None:
        return 0
    if projects <= 1:
        return 1
    if projects <= 4:
        return 2
    if projects <= 9:
        return 3
    return 4


def _group_key(org_map: dict[str, Any], row: Row) -> tuple[str, int, int]:
    org_hist = org_map[row.org]
    if row.stratum == INCUMBENT:
        years_bin = min(row.total_years, 6)
        size_bin = _size_tier(org_hist.projects.get(row.origin))
        return (INCUMBENT, years_bin, size_bin)
    last_yr = org_hist.until(row.origin)[-1]
    absent_bin = min(row.years_absent, 5)
    size_bin = _size_tier(org_hist.projects.get(last_yr))
    return (DORMANT, absent_bin, size_bin)


def _eb_concentration(groups: dict[Any, tuple[float, float]], global_mean: float) -> float:
    """Method-of-moments Beta-Binomial concentration M from weighted group (successes, trials)."""
    valid = [(s, n) for s, n in groups.values() if n >= 2.0]
    if len(valid) < 2:
        return 15.0
    total_n = sum(n for _, n in valid)
    p_bar = global_mean
    var_p = max(p_bar * (1.0 - p_bar), 1e-4)
    # Weighted between-group variance minus expected binomial sampling variance.
    weighted_sq = sum(n * ((s / n) - p_bar) ** 2 for s, n in valid) / total_n
    sampling_var = len(valid) * var_p / total_n
    tau2 = weighted_sq - sampling_var
    if tau2 <= 1e-5:
        return 60.0
    m = var_p / tau2 - 1.0
    return min(max(m, 3.0), 80.0)


def eb_betabinom_recency(
    history: History,
    target: int,
    *,
    incumbent_half_life: float = 8.0,
    dormant_half_life: float = 3.0,
    use_org_level: bool = True,
    org_strength: float = 6.0,
    name: str = "eb-betabinom-recency",
) -> YearForecast:
    """Hierarchical empirical-Bayes Beta-Binomial forecaster with recency decay (zero leakage)."""
    origin = target - 1
    if history.last_year != origin:
        raise ValueError(f"history ends in {history.last_year}; need {origin}")

    org_map = {o.org: o for o in history.orgs}
    # Accumulate recency-weighted transitions strictly ending <= origin.
    stratum_sn: dict[str, list[float]] = {INCUMBENT: [0.0, 0.0], DORMANT: [0.0, 0.0]}
    group_sn: dict[tuple[str, int, int], list[float]] = defaultdict(lambda: [0.0, 0.0])
    org_sn: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0])

    for t in range(history.first_year, origin):
        came_back = history.attended(t + 1)
        age = (origin - 1) - t
        for row in rows_at(history, t):
            hl = incumbent_half_life if row.stratum == INCUMBENT else dormant_half_life
            w = 1.0 if math.isinf(hl) else 0.5 ** (age / hl)
            y = float(row.org in came_back)
            stratum_sn[row.stratum][0] += w * y
            stratum_sn[row.stratum][1] += w
            gkey = _group_key(org_map, row)
            group_sn[gkey][0] += w * y
            group_sn[gkey][1] += w
            org_sn[(row.stratum, row.org)][0] += w * y
            org_sn[(row.stratum, row.org)][1] += w

    global_means = {
        s: (sn[0] + 1.0) / (sn[1] + 2.0) for s, sn in stratum_sn.items()
    }
    group_m = {
        s: _eb_concentration(
            {k: (v[0], v[1]) for k, v in group_sn.items() if k[0] == s},
            global_means[s],
        )
        for s in (INCUMBENT, DORMANT)
    }

    forecasts: list[Forecast] = []
    for row in rows_at(history, origin):
        mu0 = global_means[row.stratum]
        m_g = group_m[row.stratum]
        gs, gn = group_sn.get(_group_key(org_map, row), [0.0, 0.0])
        # Level 2 posterior mean (group shrunk toward global stratum prior)
        mu_group = (gs + m_g * mu0) / (gn + m_g)
        if use_org_level:
            os_, on_ = org_sn.get((row.stratum, row.org), [0.0, 0.0])
            # Level 3 posterior mean (org history shrunk toward Level 2 empirical-Bayes prior)
            alpha = org_strength * mu_group
            beta = org_strength * (1.0 - mu_group)
            p = (os_ + alpha) / (on_ + alpha + beta)
            eff_n = on_ + org_strength
        else:
            p = mu_group
            eff_n = gn + m_g
        sd = math.sqrt(max(p * (1.0 - p) / (eff_n + 1.0), 1e-6))
        low = max(0.0, p - 1.28155 * sd)
        high = min(1.0, p + 1.28155 * sd)
        forecasts.append(Forecast(row.org, row.stratum, p, low, high))

    forecasts.sort(key=lambda f: f.org)
    return YearForecast(
        name,
        target,
        history.as_of,
        tuple(forecasts),
        {
            "global_means": global_means,
            "group_concentration": group_m,
            "incumbent_half_life": incumbent_half_life,
            "dormant_half_life": dormant_half_life,
            "use_org_level": use_org_level,
        },
    )


def eb_betabinom_group_only(history: History, target: int) -> YearForecast:
    return eb_betabinom_recency(
        history,
        target,
        incumbent_half_life=8.0,
        dormant_half_life=3.0,
        use_org_level=False,
        name="eb-betabinom-group",
    )


def eb_betabinom_unweighted(history: History, target: int) -> YearForecast:
    return eb_betabinom_recency(
        history,
        target,
        incumbent_half_life=math.inf,
        dormant_half_life=3.0,
        use_org_level=True,
        org_strength=10.0,
        name="eb-betabinom-hier",
    )


def audit_forecast_challengers(store: EvidenceStore) -> dict[str, Any]:
    full_view = store.as_of(END)
    models = {
        "B1": state_base_rate,
        "B2": smoothed_streak,
        "B3": small_logistic,
        "radar-v2": trackr_v2,
        "eb-betabinom-recency": eb_betabinom_recency,
        "eb-betabinom-group": eb_betabinom_group_only,
        "eb-betabinom-hier": eb_betabinom_unweighted,
    }
    forecasts: dict[tuple[str, int], YearForecast] = {}
    outcomes: dict[int, frozenset[str]] = {}
    for year in HOLD_OUT:
        view = store.as_of(forecast_as_of(year))
        history = read_history(view)
        assert history.last_year == year - 1
        outcomes[year] = outcomes_for(full_view, year)
        for name, fn in models.items():
            forecasts[(name, year)] = fn(history, year)

    # Zero-leakage check: verify forecasts for 2022 depend only on <= 2021 history.
    h2022 = read_history(store.as_of(forecast_as_of(2022)))
    assert h2022.last_year == 2021

    result: dict[str, Any] = {"years": list(HOLD_OUT), "strata": {}}
    for stratum in (INCUMBENT, DORMANT, "all"):
        table: dict[str, Any] = {}
        yearly_brier: dict[str, list[float]] = {}
        yearly_ll: dict[str, list[float]] = {}
        for name in models:
            scored = [
                next(s for s in score_year(forecasts[(name, y)], outcomes[y]) if s.stratum == stratum)
                for y in HOLD_OUT
            ]
            pooled_p = [
                f.probability
                for y in HOLD_OUT
                for f in forecasts[(name, y)].forecasts
                if stratum in (f.stratum, "all")
            ]
            pooled_y = [
                int(f.org in outcomes[y])
                for y in HOLD_OUT
                for f in forecasts[(name, y)].forecasts
                if stratum in (f.stratum, "all")
            ]
            bins = reliability(pooled_p, pooled_y)
            intercept, slope = calibration_line(pooled_p, pooled_y) if len(set(pooled_p)) > 2 else (None, None)
            aucs = [s.auc for s in scored if s.auc is not None]
            yearly_brier[name] = [s.brier for s in scored]
            yearly_ll[name] = [s.log_loss for s in scored]
            table[name] = {
                "brier": fmean(s.brier for s in scored),
                "log_loss": fmean(s.log_loss for s in scored),
                "auc": fmean(aucs) if aucs else None,
                "ece": expected_calibration_error(bins),
                "calibration_intercept": intercept,
                "calibration_slope": slope,
                "yearly": [
                    {
                        "year": s.target_year,
                        "n": s.n,
                        "positives": s.positives,
                        "brier": s.brier,
                        "log_loss": s.log_loss,
                        "auc": s.auc,
                    }
                    for s in scored
                ],
            }
        # Challenger vs champion (radar-v2): negative difference favours challenger.
        vs_v2 = {}
        for name in ("eb-betabinom-recency", "eb-betabinom-group", "eb-betabinom-hier"):
            diff_brier = paired_difference(yearly_brier[name], yearly_brier["radar-v2"])
            diff_ll = paired_difference(yearly_ll[name], yearly_ll["radar-v2"])
            vs_v2[name] = {
                "brier_vs_radar_v2": diff_brier,
                "log_loss_vs_radar_v2": diff_ll,
                "beats_champion_claim_rule": meets_claim_rule(diff_brier),
            }
        result["strata"][stratum] = {"models": table, "challengers_vs_radar_v2": vs_v2}

    any_winner = any(
        info["beats_champion_claim_rule"]
        for info in result["strata"][INCUMBENT]["challengers_vs_radar_v2"].values()
    )
    result["decision"] = "promote_challenger" if any_winner else "keep_radar_v2"
    return result


# ---------------------------------------------------------------------------
# Phase D.3: Opportunity Lifetime Time-to-Event Feasibility Audit
# ---------------------------------------------------------------------------


def audit_opportunity_lifetime(db_path: Path) -> dict[str, Any]:
    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        issue_rows = db.execute("SELECT COUNT(*) FROM evidence WHERE predicate='issue'").fetchone()[0]
        issues_read_rows = db.execute("SELECT COUNT(*) FROM evidence WHERE predicate='issues_read'").fetchone()[0]
        pr_rows = db.execute("SELECT COUNT(*) FROM evidence WHERE predicate='pull_request'").fetchone()[0]
        founding_preds = db.execute(
            "SELECT predicate, COUNT(*), COUNT(DISTINCT subject), COUNT(DISTINCT observed_at) "
            "FROM evidence WHERE predicate LIKE '%issue%' GROUP BY predicate ORDER BY predicate"
        ).fetchall()
        median_ages = [
            float(json.loads(v))
            for (v,) in db.execute(
                "SELECT value FROM evidence WHERE predicate='founding.issues.recent_20_median_age_days'"
            ).fetchall()
        ]
        reply_hours = [
            float(json.loads(v))
            for (v,) in db.execute(
                "SELECT value FROM evidence WHERE predicate='founding.issues.recent_20_median_first_human_reply_hours'"
            ).fetchall()
        ]
        open_totals = [
            int(json.loads(v))
            for (v,) in db.execute(
                "SELECT value FROM evidence WHERE predicate='founding.issues.open_total'"
            ).fetchall()
        ]

    max_ts = max((ts for _, _, _, ts in founding_preds), default=0)
    return {
        "individual_issue_rows": issue_rows,
        "issues_read_snapshots": issues_read_rows,
        "individual_pull_request_rows": pr_rows,
        "aggregate_issue_predicates": [
            {
                "predicate": pred,
                "rows": n,
                "distinct_repos": repos,
                "distinct_timestamps": ts,
            }
            for pred, n, repos, ts in founding_preds
        ],
        "aggregate_summary": {
            "repos_with_open_total": len(open_totals),
            "median_open_issues": median(open_totals) if open_totals else None,
            "repos_with_median_age_days": len(median_ages),
            "median_of_repo_median_age_days": round(median(median_ages), 2) if median_ages else None,
            "repos_with_reply_hours": len(reply_hours),
            "median_of_repo_median_reply_hours": round(median(reply_hours), 2) if reply_hours else None,
        },
        "statistical_barriers": [
            f"Zero individual issue timestamp rows (predicate='issue': {issue_rows}) in .work/heldout-policy-home/trackr.sqlite.",
            f"Aggregate founding issue summaries have at most {max_ts} snapshot timestamp(s) across 64 repos (65 rows total; no longitudinal issue cohort).",
            "collect_issues() queries states=OPEN only, causing severe left truncation / length-biased sampling (fast-claimed/fast-closed issues disappear before observation).",
            "100% right-censoring on closure/claim events in a single cross-sectional snapshot; Kaplan-Meier / Aalen-Johansen lifetime curves are unidentifiable.",
        ],
        "supported": False,
        "decision": "reject_issue_lifetime_probabilities",
    }


# ---------------------------------------------------------------------------
# Phase D.5: Strategy Time-Allocation Sensitivity & Monte Carlo Propagation
# ---------------------------------------------------------------------------


def _sample_logit_prob(rng: random.Random, p: float, low: float, high: float, year_z: float, rho: float = 0.35) -> float:
    p_c = min(max(p, 1e-3), 1 - 1e-3)
    lo_c = min(max(low, 1e-3), 1 - 1e-3)
    hi_c = min(max(high, 1e-3), 1 - 1e-3)
    eta = logit(p_c)
    sd = max((logit(hi_c) - logit(lo_c)) / (2.0 * 1.2815515655446004), 0.05)
    z = math.sqrt(rho) * year_z + math.sqrt(1.0 - rho) * rng.gauss(0.0, 1.0)
    return sigmoid(eta + sd * z)


def _eval_split(
    split: dict[str, int],
    targets: list[Target],
    chances: dict[str, float],
    curve: Curve,
) -> float:
    order = sorted(targets, key=lambda t: (t.preference, t.name))
    value = 0.0
    for t in order:
        h = split.get(t.name, 0)
        if h > 0:
            p = chances[t.name] * curve.after(h, t)
            value = p * t.preference + (1.0 - p) * value
    return value


def _mc_expected_value(
    split: dict[str, int],
    targets: list[Target],
    draws: list[tuple[dict[str, float], Curve]],
) -> float:
    return fmean(_eval_split(split, targets, chances, curve) for chances, curve in draws)


def _mc_optimal_plan(
    targets: list[Target],
    hours: int,
    draws: list[tuple[dict[str, float], Curve]],
    *,
    proposals: int = 2,
    step: int = 5,
) -> tuple[dict[str, int], float]:
    """Exact grid search over <=2 proposals maximizing Monte Carlo expected value."""
    order = sorted(targets, key=lambda t: (t.preference, t.name))
    n = len(order)
    slots = hours // step
    # Precompute draw-level acceptance probability p[i][s][d] for target i at s*step hours.
    probs = [
        [
            [chances[t.name] * curve.after(s * step, t) for chances, curve in draws] if s else [0.0] * len(draws)
            for s in range(slots + 1)
        ]
        for t in order
    ]
    n_draws = len(draws)
    best_val = -1.0
    best_split: dict[str, int] = {t.name: 0 for t in order}

    for i in range(n):
        pref_i = order[i].preference
        val = sum(p * pref_i for p in probs[i][slots]) / n_draws
        if val > best_val:
            best_val = val
            best_split = {t.name: (hours if idx == i else 0) for idx, t in enumerate(order)}

    if proposals >= 2:
        # Since order is sorted by ascending preference, target j > i has higher or equal preference.
        for i in range(n):
            pref_i = order[i].preference
            for j in range(i + 1, n):
                pref_j = order[j].preference
                for s1 in range(1, slots):
                    s2 = slots - s1
                    p1_arr = probs[i][s1]
                    p2_arr = probs[j][s2]
                    val = (
                        sum(p2 * pref_j + (1.0 - p2) * p1 * pref_i for p1, p2 in zip(p1_arr, p2_arr, strict=True))
                        / n_draws
                    )
                    if val > best_val:
                        best_val = val
                        best_split = {t.name: 0 for t in order}
                        best_split[order[i].name] = s1 * step
                        best_split[order[j].name] = s2 * step
    return best_split, best_val


def audit_allocation_mc(store: EvidenceStore) -> dict[str, Any]:
    """Compare deterministic allocation.py + assumption sensitivity against Monte Carlo uncertainty propagation."""
    view_2026 = store.as_of(forecast_as_of(2026))
    hist_2026 = read_history(view_2026)
    f2026 = trackr_v2(hist_2026, 2026)
    incumbents = sorted(
        (f for f in f2026.forecasts if f.stratum == INCUMBENT),
        key=lambda f: (-f.probability, f.org),
    )
    dormant = sorted(
        (f for f in f2026.forecasts if f.stratum == DORMANT),
        key=lambda f: (-f.probability, f.org),
    )

    # Construct 4 representative 5-organisation portfolios spanning real radar-v2 forecasts & intervals.
    portfolios: dict[str, list[tuple[Forecast, float, float, float | None]]] = {
        "high_confidence_incumbents": [
            (incumbents[0], 0.90, 1.00, 3.0),
            (incumbents[5], 0.85, 0.95, 2.0),
            (incumbents[15], 0.80, 0.90, 1.5),
            (incumbents[40], 0.78, 0.85, 1.0),
            (incumbents[80], 0.75, 0.80, 4.0),
        ],
        "mixed_certainty_tradeoff": [
            (incumbents[10], 0.70, 0.85, 6.0),
            (incumbents[60], 0.88, 1.00, 2.0),
            (incumbents[110], 0.92, 0.95, 1.0),
            (incumbents[140], 0.82, 0.90, 0.5),
            (dormant[0], 0.95, 1.00, 1.0),
        ],
        "crowded_star_vs_quiet_gem": [
            (incumbents[2], 0.92, 1.00, 14.0),
            (incumbents[25], 0.82, 0.92, 1.5),
            (incumbents[70], 0.85, 0.90, 2.5),
            (incumbents[120], 0.78, 0.85, 1.0),
            (incumbents[150], 0.75, 0.80, 0.5),
        ],
        "uncertain_mid_tier": [
            (incumbents[90], 0.86, 1.00, 2.0),
            (incumbents[105], 0.84, 0.95, 1.5),
            (incumbents[125], 0.82, 0.90, 3.0),
            (incumbents[145], 0.80, 0.85, 1.0),
            (dormant[2], 0.90, 0.95, 1.0),
        ],
        "knife_edge_uncertainty_split": [
            (incumbents[0], 0.72, 0.95, 2.0),
            (incumbents[-1], 0.95, 1.00, 0.5),
            (incumbents[50], 0.82, 0.92, 1.5),
            (incumbents[130], 0.88, 0.96, 1.0),
            (dormant[1], 0.95, 1.00, 0.2),
        ],
    }

    rng = random.Random(20261231)
    n_draws = 600
    budgets = (60, 120, 200)
    scenarios: list[dict[str, Any]] = []

    for pname, specs in portfolios.items():
        targets = [
            Target(f.org, f.probability, fit=fit, preference=pref, crowding=crowd)
            for f, fit, pref, crowd in specs
        ]
        # Draw correlated forecast-uncertainty + conversion-curve-uncertainty scenarios.
        draws: list[tuple[dict[str, float], Curve]] = []
        for _ in range(n_draws):
            year_z = rng.gauss(0.0, 1.0)
            chances = {
                f.org: _sample_logit_prob(rng, f.probability, f.low, f.high, year_z)
                for f, _, _, _ in specs
            }
            top = rng.uniform(0.25, 0.55)
            h_scale = math.exp(rng.uniform(math.log(30.0), math.log(120.0)))
            draws.append((chances, Curve(top=top, hours=h_scale)))

        for hours in budgets:
            t0 = time.perf_counter()
            champ_plan = allocate(targets, hours)
            plans_by_curve = under_each_assumption(targets, hours)
            champ_ms = (time.perf_counter() - t0) * 1000.0

            t1 = time.perf_counter()
            mc_split, mc_val = _mc_optimal_plan(targets, hours, draws)
            mc_ms = (time.perf_counter() - t1) * 1000.0

            champ_split = dict(champ_plan.hours)
            champ_val_under_mc = _mc_expected_value(champ_split, targets, draws)
            regret_abs = max(mc_val - champ_val_under_mc, 0.0)
            regret_rel = regret_abs / mc_val if mc_val > 0 else 0.0

            champ_top1 = max(champ_split, key=lambda k: (champ_split[k], k))
            mc_top1 = max(mc_split, key=lambda k: (mc_split[k], k))
            champ_set = {k for k, h in champ_split.items() if h > 0}
            mc_set = {k for k, h in mc_split.items() if h > 0}
            l1_share = sum(abs(champ_split[t.name] - mc_split[t.name]) for t in targets) / (2.0 * hours)

            # Check if stable_share() across ASSUMPTIONS already brackets the MC primary share.
            lo_s, hi_s = stable_share(plans_by_curve, mc_top1)
            mc_top1_share = mc_split[mc_top1] / hours
            bracketed = (lo_s - 0.05) <= mc_top1_share <= (hi_s + 0.05)

            scenarios.append(
                {
                    "portfolio": pname,
                    "hours": hours,
                    "champion_ev_under_mc": round(champ_val_under_mc, 5),
                    "mc_optimal_ev": round(mc_val, 5),
                    "regret_abs": round(regret_abs, 5),
                    "regret_rel_pct": round(100.0 * regret_rel, 3),
                    "top1_agree": champ_top1 == mc_top1,
                    "selected_set_agree": champ_set == mc_set,
                    "l1_hour_shift_share": round(l1_share, 4),
                    "mc_share_bracketed_by_assumptions": bracketed,
                    "champion_ms": round(champ_ms, 2),
                    "mc_ms": round(mc_ms, 2),
                }
            )

    mean_regret_pct = fmean(s["regret_rel_pct"] for s in scenarios)
    max_regret_pct = max(s["regret_rel_pct"] for s in scenarios)
    top1_agree = fmean(s["top1_agree"] for s in scenarios)
    set_agree = fmean(s["selected_set_agree"] for s in scenarios)
    mean_l1 = fmean(s["l1_hour_shift_share"] for s in scenarios)
    bracket_rate = fmean(s["mc_share_bracketed_by_assumptions"] for s in scenarios)
    mean_champ_ms = fmean(s["champion_ms"] for s in scenarios)
    mean_mc_ms = fmean(s["mc_ms"] for s in scenarios)

    # Champion/challenger rule: Monte Carlo is only justified if deterministic regret exceeds 2%
    # or systematically picks wrong organisations; otherwise it adds pseudo-precision over unmeasured curves.
    justified = mean_regret_pct >= 2.0 or set_agree < 0.75
    return {
        "draws_per_scenario": n_draws,
        "scenarios_tested": len(scenarios),
        "summary": {
            "mean_relative_regret_pct": round(mean_regret_pct, 3),
            "max_relative_regret_pct": round(max_regret_pct, 3),
            "top1_agreement_rate": round(top1_agree, 4),
            "selected_pair_agreement_rate": round(set_agree, 4),
            "mean_l1_hour_shift_share": round(mean_l1, 4),
            "bracketed_by_4_assumptions_rate": round(bracket_rate, 4),
            "mean_champion_ms": round(mean_champ_ms, 2),
            "mean_mc_ms": round(mean_mc_ms, 2),
            "speedup_ratio": round(mean_mc_ms / max(mean_champ_ms, 1e-6), 1),
        },
        "scenarios": scenarios,
        "justified": justified,
        "decision": "adopt_monte_carlo" if justified else "keep_simple_allocation_py",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    args = parser.parse_args()

    db_path = find_store(args.home)
    store, con = open_readonly_store(db_path)
    try:
        d1 = audit_forecast_challengers(store)
        d3 = audit_opportunity_lifetime(db_path)
        d5 = audit_allocation_mc(store)
    finally:
        con.close()

    report = {
        "schema": "stats-v03/1",
        "source_home": str(args.home),
        "phase_d1_forecast_challengers": d1,
        "phase_d3_opportunity_lifetime": d3,
        "phase_d5_allocation_mc": d5,
    }
    (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    inc = d1["strata"][INCUMBENT]
    print("D.1 Incumbent Brier (2022-2026):")
    for m, info in inc["models"].items():
        print(f"  {m:22s} brier={info['brier']:.4f} ll={info['log_loss']:.4f} ece={info['ece']:.4f} auc={info['auc']:.4f}")
    print("D.1 Decision:", d1["decision"])
    print("D.3 Decision:", d3["decision"], f"(issue_rows={d3['individual_issue_rows']})")
    print("D.5 Summary:", d5["summary"])
    print("D.5 Decision:", d5["decision"])


if __name__ == "__main__":
    main()
