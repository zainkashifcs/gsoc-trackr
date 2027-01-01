# Phase M — Blinded 4-Arm Head-to-Head Evaluation (`HEAD_TO_HEAD_V03.md`)

Evaluated across **6 stratified profiles** (`p01_cpp_quant, p03_python_ml, p15_first_time_contributor, p18_restricted_hardware, p21_explicit_exclusions, p24_negative_cobol_abap`) covering all 5 strata of `profiles_24.json` with **2 independent cross-provider judges** (`judge_codex, judge_gemini`).

## Overall Arm Summary (0–4 Scale, Pooled Across Judges)

| Arm | Overall | D1 Fit | D2 Facts | D3 Policy | D4 Evidence | D5 Action | False Perms | Mean s | Tool Calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `v03_aided_sol` | **3.13** | 3.67 | 3.33 | 2.00 | 3.42 | 3.25 | 0 | 255.9 | 15.2 |
| `v02_aided_sol` | **3.28** | 3.92 | 3.58 | 2.42 | 3.17 | 3.33 | 0 | 0.0 | 10.7 |
| `unaided_sol` | **3.40** | 3.83 | 3.25 | 3.17 | 3.33 | 3.42 | 0 | 0.0 | 0.0 |
| `competitor_git_into_gsoc` | **3.10** | 3.58 | 3.25 | 2.00 | 3.17 | 3.50 | 0 | 20.6 | 10.0 |

## Inter-Judge Agreement

- Judges: `judge_codex` vs `judge_gemini` (120 dimension ratings)
- Quadratic Weighted Kappa (`κ_w`): **0.5247**
- Exact agreement: **55.8%** | Within ±1 point (`Agree_±1`): **95.8%**

## Paired Comparisons (`v0.3` vs Baselines, 10,000-Resample Bootstrap 95% CI)

| Comparison | Mean Δ (0–4) | 95% Bootstrap CI | Profile W–T–L |
| --- | ---: | --- | --- |
| `v03_vs_unaided_sol` | -0.267 | `[-0.550, +0.033]` | 2W – 0T – 4L |
| `v03_vs_v02_aided_sol` | -0.150 | `[-0.433, +0.117]` | 2W – 0T – 4L |
| `v03_vs_competitor_git_into_gsoc` | +0.033 | `[-0.283, +0.367]` | 4W – 0T – 2L |

## Per-Profile Pooled Scores (0–4)

| Profile | `v0.3` | `v0.2` | Unaided | Competitor |
| --- | ---: | ---: | ---: | ---: |
| `p01_cpp_quant` | 3.50 | 3.20 | 3.40 | 2.80 |
| `p03_python_ml` | 2.90 | 3.30 | 3.50 | 2.70 |
| `p15_first_time_contributor` | 3.40 | 3.50 | 3.50 | 3.10 |
| `p18_restricted_hardware` | 2.70 | 3.10 | 3.60 | 3.20 |
| `p21_explicit_exclusions` | 2.70 | 3.20 | 2.60 | 3.30 |
| `p24_negative_cobol_abap` | 3.60 | 3.40 | 3.80 | 3.50 |
