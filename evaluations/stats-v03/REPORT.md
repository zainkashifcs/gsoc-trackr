# Phase D — Statistical Challenger Audit (v0.3)

Offline, read-only statistical audit run via `evaluations/stats-v03/eval_challengers.py` against `.work/heldout-policy-home/trackr.sqlite` (`evaluations/stats-v03/report.json`). No frozen forecast, benchmark result, or `src/gsoc_trackr/forecast/models.py` file was altered.

## Executive Decisions (Champion / Challenger Rule)

| Audit | Challenger / Proposal | Champion | Verdict | Action |
|---|---|---|---|---|
| **D.1 Participation Forecast** (2022–2026) | Hierarchical Empirical-Bayes / Beta-Binomial recency models (`eb-betabinom-*`) | `radar-v2` (ridge logistic, 2 features incumbent / 3 dormant) | **Rejected** (none beats `radar-v2` on Brier or Log Loss) | Keep `radar-v2` unchanged in `forecast/models.py` |
| **D.3 Opportunity Lifetime** (Time-to-Event) | Issue-lifetime survival / availability probability curves | Heuristic availability state (`free`/`asked`/`doubtful`/`taken`) | **Rejected as unsupported** (`0` individual issue rows; left-truncated open-only snapshot) | Do not publish issue-lifetime probabilities |
| **D.5 Strategy Allocation** | Monte Carlo uncertainty propagation (`600` draws over forecast + curve priors) | Deterministic DP (`allocation.py`) + 4 explicit `ASSUMPTIONS` | **Rejected** (`0.0%` mean regret across 15 scenarios; `10.6x` slower; pseudo-precision over unmeasured curve) | Keep simple `allocation.py` + `under_each_assumption()` |

---

## D.1 Participation Forecast Challengers (Held-Out Years 2022–2026)

All models were trained strictly on transitions ending `<= Y - 1` via `AsOfView` at `forecast_as_of(Y)` (`{Y-1}-12-25T23:59:59Z`) with zero leakage from year `Y` or later.

> **Note on identity linkage:** Because `.work/heldout-policy-home/trackr.sqlite` stores the full 2009–2026 archive already imported with frozen identity overrides, `AsOfView` enforces strict temporal filtering on `valid_at` (matching the frozen `radar-v2` incumbent Brier of `0.1557` vs `0.156` benchmark headline). Five held-out years give an exact sign-flip floor of `p >= 0.0625`.

### Headline Stratum: Incumbents (2022–2026, n = 955 org-years)

| Model | Mean Brier | Mean Log Loss | Mean AUC | Pooled ECE | Cal. Intercept | Cal. Slope | Δ Brier vs `radar-v2` (95% t-CI) | Claim Rule Met? |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `B1` (state base rate) | 0.1847 | 0.5574 | 0.5000 | 0.0717 | -2.058 | 4.002 | — | — |
| `B2` (smoothed streak) | 0.1645 | 0.5030 | 0.6950 | 0.0233 | -0.126 | 1.247 | — | — |
| `B3` (small logistic) | 0.1630 | 0.4978 | 0.7034 | 0.0230 | -0.076 | 0.994 | — | — |
| **`radar-v2` (Champion)** | **0.1557** | **0.4774** | **0.7349** | 0.0306 | -0.074 | 1.125 | — | Champion |
| `eb-betabinom-hier` | 0.1575 | 0.4811 | 0.7297 | 0.0222 | -0.174 | 1.027 | +0.0017 (-0.0064, +0.0098), p=0.5625 | No (1/5 yrs better) |
| `eb-betabinom-recency` | 0.1577 | 0.4825 | 0.7282 | 0.0300 | -0.170 | 0.974 | +0.0020 (-0.0075, +0.0114), p=0.6250 | No (2/5 yrs better) |
| `eb-betabinom-group` | 0.1588 | 0.4851 | 0.7152 | **0.0171** | -0.140 | 1.094 | +0.0031 (-0.0048, +0.0109), p=0.3750 | No (1/5 yrs better) |

### Dormant Stratum (2022–2026, n = 2,574 org-years)

| Model | Mean Brier | Mean Log Loss | Mean AUC | Pooled ECE | Δ Brier vs `radar-v2` (95% t-CI) | Claim Rule Met? |
|---|---:|---:|---:|---:|---:|---|
| **`radar-v2` (Champion)** | **0.0313** | **0.1193** | **0.8995** | 0.0090 | — | Champion |
| `eb-betabinom-recency` | 0.0318 | 0.1219 | 0.8875 | **0.0031** | +0.0005 (+0.0001, +0.0009), p=0.0625 | No (0/5 yrs better) |
| `eb-betabinom-hier` | 0.0319 | 0.1224 | 0.8879 | 0.0041 | +0.0006 (+0.0000, +0.0011), p=0.1250 | No (1/5 yrs better) |
| `eb-betabinom-group` | 0.0323 | 0.1259 | 0.8702 | 0.0059 | +0.0010 (-0.0002, +0.0022), p=0.1250 | No (1/5 yrs better) |

### Pooled All Organisations (2022–2026, n = 3,529 org-years)

- **`radar-v2`:** Brier `0.0653`, Log Loss `0.2169`, AUC `0.9598`, ECE `0.0142`
- `eb-betabinom-hier`: Brier `0.0663` (+0.0010), Log Loss `0.2204`, AUC `0.9579`, ECE `0.0088`
- `eb-betabinom-recency`: Brier `0.0663` (+0.0010), Log Loss `0.2205`, AUC `0.9576`, ECE `0.0100`
- `eb-betabinom-group`: Brier `0.0669` (+0.0017), Log Loss `0.2240`, AUC `0.9547`, ECE `0.0089`

**Conclusion (D.1):** Although all three hierarchical Empirical-Bayes / Beta-Binomial challengers clearly beat `B1`–`B3` and achieve slightly lower binned ECE via conservative shrinkage, **`radar-v2` dominates every challenger on Brier score, log loss, and AUC across incumbents, dormant organisations, and pooled candidates**. Under the champion/challenger claim rule (requiring >=2% relative Brier gain and 95% t-CI excluding zero), `radar-v2` remains the champion and `forecast/models.py` is left untouched.

---

## D.3 Opportunity Lifetime Time-to-Event Feasibility

Inspection of `.work/heldout-policy-home/trackr.sqlite` (read-only) found:

- Individual `issue` rows (`predicate='issue'`): **0**
- Individual `issues_read` snapshot rows: **0**
- Individual `pull_request` rows: **0**
- Aggregate `founding.issues.*` summary rows: **65 rows across 64 repositories** (`median open_total = 181`, `median of repo median_age_days = 25.6d` over 54 rows, `median of repo median_first_human_reply_hours = 28.82h` over 53 rows), captured across at most **2 snapshot timestamps** (not a longitudinal cohort).

**Statistical Barriers:**
1. **Zero event-level data:** There are `0` individual issue timestamp histories stored in `.work/heldout-policy-home/trackr.sqlite`.
2. **Severe left truncation / length-biased sampling:** `src/gsoc_trackr/repo/issues.py` queries `states: OPEN` only. Fast-claimed or fast-resolved issues close before a snapshot is taken and never enter the sample, systematically biasing open-issue age distributions upward.
3. **100% right censoring on resolution/claim times:** Without repeated longitudinal polling or closed-issue `closedAt` / PR-claim event timestamps, Kaplan-Meier or Aalen-Johansen issue-lifetime curves are statistically unidentifiable.

**Conclusion (D.3):** Publishing issue-lifetime probabilities is **REJECTED as unsupported**. Keep explicit, auditable issue availability checks (`free`, `asked`, `doubtful`, `taken`) until longitudinal or closed-issue event histories are collected.

---

## D.5 Strategy Time-Allocation Sensitivity & Monte Carlo Propagation

Evaluated across **5 realistic 5-organisation portfolios** drawn directly from 2026 `radar-v2` forecasts and their calibrated 80% uncertainty intervals `[low, high]` (`high_confidence_incumbents`, `mixed_certainty_tradeoff`, `crowded_star_vs_quiet_gem`, `uncertain_mid_tier`, `knife_edge_uncertainty_split`) across **3 time budgets** (`60h`, `120h`, `200h`; **15 scenarios total**). Each Monte Carlo challenger ran **600 correlated draws** propagating both forecast logit uncertainty (shared year-effect correlation `rho = 0.35`) and unknown conversion-curve uncertainty (`top ~ U(0.25, 0.55)`, `hours ~ LogUniform(30, 120)`).

| Metric | Deterministic `allocation.py` + 4 `ASSUMPTIONS` | Monte Carlo Challenger (600 draws) |
|---|---:|---:|
| Mean relative expected-value regret vs MC-optimal | **0.000%** | 0.000% (oracle) |
| Max relative expected-value regret across 15 scenarios | **0.000%** | 0.000% |
| Top-1 organisation agreement | **100.0% (15/15)** | — |
| Selected proposal-pair agreement | **100.0% (15/15)** | — |
| Mean L1 hour-allocation shift | **0.000** | — |
| MC primary share bracketed by `stable_share()` (4 assumptions) | **100.0% (15/15)** | — |
| Mean runtime per scenario | **17.85 ms** | 190.06 ms (**10.6× slower**) |

**Conclusion (D.5):** Because acceptance conversion (`hours -> P(acceptance)`) is concave and unmeasured in public GSoC data, propagating synthetic priors over `Curve(top, hours)` yields **0.000% expected-value gain** and **0 hour shifts** relative to `allocation.py`, while costing `10.6×` more compute and risking false precision from arbitrary prior distributions. Showing explicit deterministic sensitivity across the 4 transparent `ASSUMPTIONS` curves (`under_each_assumption()` / `stable_share()`) already brackets 100% of MC optima honestly. Under the champion/challenger rule, **Monte Carlo allocation complexity is REJECTED** and `strategy/allocation.py` is kept unchanged.
