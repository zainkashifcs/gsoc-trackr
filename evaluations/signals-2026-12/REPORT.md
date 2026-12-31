# Behavioural Change Detection Evaluation (2026-12)

Independent reproduction of the LFortran 2026-10-14 miss and paired synthetic + 14-repository real evaluation (`evaluations/signals-2026-12/eval_signals.py`, 200 paired runs per rate and scenario).

## 1. LFortran 2026-10-14 Reproduction

Replaying `lfortran/lfortran` from `.work/bench-home` around the 2026-10-14 AI PR policy change across 28-, 21-, and 14-day recent windows shows why statistical newcomer-rate detection missed the 30-day window:
- Through 2026-11-07 (24 days post-change), the 28-day window had 8 recent newcomer PRs (`observed=2` answered vs `expected=4.65`, `lower_tail=0.216`; `observed=1` merged vs `expected=4.70`, `lower_tail=0.096`).
- Even with shorter 21-day (`recent=4`, `lower_tail=0.085`) or 14-day (`recent=2`, `expected=0.85`, ineligible) windows, the post-change sample was too small to separate from normal Poisson/negative-binomial variance without severely inflating false positives.
- With the new `watch` tier (`p < 0.01`), LFortran surfaces at day 52 (`alert` and `original`: not triggered within the replay window).

**Conclusion:** Low-volume policy changes cannot be reliably caught within 30 days by behavioural PR counts alone. Explicit document-change monitoring (ETag / Last-Modified / SHA-256 diff in `policy_sources.py`) is kept strictly separate from inferred behavioural signals (`kind="inferred_behavioural"`).

## 2. Paired Synthetic Evaluation (200 runs per cell)

New addition justified by independent simulation: a one-sided Fisher exact test on rapid unmerged closures within 24 hours (`closed_unmerged_24h`, requiring >=3 rapid closures and >=10 mature baseline PRs), plus an opt-in `watch` tier (`p < 0.01`) kept separate from default `alert` (`p < 0.003`).

| Rate (newcomers/wk) | Scenario | Original (`p<0.003`) | New `alert` (`p<0.003` + 24h close) | `watch_or_alert` (`p<0.01`) |
|---|---|---:|---:|---:|
| 1.5 | `steady` (FPR / half-yr) | 2.5% (0.025 ep) | 2.5% (0.025 ep) | 10.0% (0.115 ep) |
| 1.5 | `steady_fast_closes` (FPR) | 4.0% (0.040 ep) | 7.0% (0.070 ep) | 17.0% (0.230 ep) |
| 1.5 | `answer_stop` (<=30d / med) | 61.0% / 27.0d | 61.0% / 27.0d | 76.0% / 25.5d |
| 1.5 | `rejection_spike` (<=30d / med) | 0.0% / 45.0d | **79.5% / 23.5d** | 85.5% / 21.0d |
| 3.0 | `steady` (FPR / half-yr) | 11.0% (0.110 ep) | 11.5% (0.115 ep) | 32.5% (0.480 ep) |
| 3.0 | `steady_fast_closes` (FPR) | 13.0% (0.135 ep) | 14.5% (0.155 ep) | 40.0% (0.550 ep) |
| 3.0 | `answer_stop` (<=30d / med) | 91.0% / 22.5d | 91.0% / 22.5d | 96.0% / 20.0d |
| 3.0 | `rejection_spike` (<=30d / med) | 7.5% / 36.0d | **98.5% / 16.0d** | 98.5% / 15.0d |
| 6.0 | `steady` (FPR / half-yr) | 15.5% (0.170 ep) | 17.0% (0.185 ep) | 44.5% (0.615 ep) |
| 6.0 | `steady_fast_closes` (FPR) | 16.5% (0.180 ep) | 19.0% (0.210 ep) | 45.0% (0.690 ep) |
| 6.0 | `answer_stop` (<=30d / med) | 100.0% / 18.0d | 100.0% / 18.0d | 100.0% / 16.0d |
| 6.0 | `rejection_spike` (<=30d / med) | 38.5% / 31.0d | **100.0% / 11.0d** | 100.0% / 10.0d |

## 3. Real 14-Repository Replay (`.work/bench-home`)

Across all 14 stored repositories (2026-06-01 to 2026-12-20):
- Default `alert` tier adds **0 extra episodes on 13 of 14 repositories** (preserving `vgvassilev/clad`: 1 episode) and 1 additional episode on high-volume `opencv/opencv` (4 -> 5).
- `watch_or_alert` stays opt-in (`include_watch=True`) because its null FPR rises to 10–45% across arrival rates.
