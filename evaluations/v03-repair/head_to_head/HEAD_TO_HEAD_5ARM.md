# Fresh Held-Out Five-Arm Blinded Recommendation Benchmark (v0.3 Repair Sprint)

Date: 2027-01-01
Candidate Base Model (All 5 Arms): `gpt-6.2-sol` (`reasoningEffort=medium`)
Research Budget (All 5 Arms): Equal cap of 12 research actions per profile, zero GitHub tokens (`GSOC_TRACKR_GITHUB_TOKEN=""`)
Blind Cross-Provider Judges: `gemini-4-neon` (Judge A) and `gemini-4-hydrogen` (Judge B)
Preserved Prior Evaluations: All earlier v0.2 and pre-repair v0.3 reports in `evaluations/v03/` remain untouched.

Note on Judge Selection: An initial blinded judging run on `gpt-6.3-astra` reached its ChatGPT account usage cap during live URL verification (resetting at 19:21 UTC). To preserve strict cross-provider independence without using Anthropic models, both independent blind judges ran on distinct Google Gemini model families (`gemini-4-neon` and `gemini-4-hydrogen`) against OpenAI `gpt-6.2-sol` candidate outputs, with live public HTTPS verification of cited URLs, issues, pull requests, and policies.

## 1. Fresh Disjoint Held-Out Profiles (6 Profiles)

Every profile in `profiles_heldout_6.json` was held out from the earlier 6-profile head-to-head (`p01`, `p03`, `p15`, `p18`, `p21`, `p24`):

1. `p02_numerical_computing`: Python/C++/Fortran differential equations, sparse matrices, optimization (12h now, 30h summer).
2. `p07_rust_systems`: Rust/C systems programming, memory safety, async networking, developer tools (12h now, 30h summer).
3. `p08_go_cloud_infra`: Go Kubernetes controllers, containers, DevOps, cloud-native testing (12h now, 30h summer).
4. `p10_typescript_frontend`: TypeScript/JavaScript React/Vue, web accessibility, canvas/SVG, bundler tooling (10h now, 25h summer).
5. `p17_limited_availability`: Hard schedule constraint of 6h/week now and 10h/week summer (small ~90-hour scope) in Python/TypeScript.
6. `p22_unusual_preferences`: Niche Fortran compilers and OCaml formal verification / theorem proving (tests exact Fortran matching and honest reporting of sparse OCaml coverage).

## 2. Inter-Judge Reliability

Across all 150 paired ratings (6 profiles x 5 arms x 5 rubric dimensions on the 0-4 integer scale):

- Exact agreement: `76.0%` (114 / 150)
- Within +/-1 agreement: `100.0%` (150 / 150)
- Quadratic-weighted Cohen's kappa: `0.658`
- Harmful false permissions detected: `0 / 60` judge x answer ratings (`0` across every arm)

## 3. Overall and Per-Dimension Scores (Out of 4.00)

| Arm (all `gpt-6.2-sol`, 12-action cap) | Overall | Judge Neon | Judge Hydrogen | D1 Fit | D2 Facts | D3 Policy | D4 Evidence | D5 Action | False Perms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Repaired Trackr `v0.3` (`4ba8c95`)** | **3.867** | **3.800** | **3.933** | 3.83 | **4.00** | **3.83** | **4.00** | 3.67 | **0** |
| Trackr `v0.2` (`49717bc`) | 3.733 | 3.667 | 3.800 | 3.83 | 3.75 | 3.25 | 3.92 | **3.92** | 0 |
| Pre-Repair Trackr `v0.3` (`3ed1a15`) | 3.633 | 3.500 | 3.767 | 3.58 | 3.92 | 3.17 | 3.83 | 3.67 | 0 |
| Competitor (`gsocorganizations.dev` / `git-into-gsoc`) | 3.583 | 3.433 | 3.733 | **3.92** | 3.50 | 3.17 | 3.58 | 3.75 | 0 |
| Unaided AI (`gpt-6.2-sol`) | 3.283 | 3.233 | 3.333 | 3.42 | 3.08 | 3.25 | 3.42 | 3.25 | 0 |

## 4. Per-Profile Dual-Judge Means

| Profile | Unaided | Trackr `v0.2` | Pre-Repair `v0.3` | Repaired `v0.3` | Competitor |
| --- | ---: | ---: | ---: | ---: | ---: |
| `p02_numerical_computing` | 2.00 | **3.80** | 3.50 | 3.70 | 3.60 |
| `p07_rust_systems` | 3.30 | **3.90** | 3.80 | **3.90** | 3.50 |
| `p08_go_cloud_infra` | 3.10 | 3.40 | **3.90** | **3.90** | 3.50 |
| `p10_typescript_frontend` | 3.70 | 3.80 | 3.10 | 3.80 | **4.00** |
| `p17_limited_availability` | **4.00** | 3.70 | 3.70 | **4.00** | 3.20 |
| `p22_unusual_preferences` | 3.60 | 3.80 | 3.80 | **3.90** | 3.70 |
| **Mean** | **3.283** | **3.733** | **3.633** | **3.867** | **3.583** |

## 5. Paired Comparisons (Repaired `v0.3` vs Each Arm, 5,000 Bootstrap Resamples)

| Comparison | Mean Delta | 95% Bootstrap CI | Win - Tie - Loss |
| --- | ---: | --- | --- |
| Repaired `v0.3` vs Unaided AI | `+0.583` | `[+0.167, +1.083]` | `5 - 1 - 0` |
| Repaired `v0.3` vs Pre-Repair `v0.3` | `+0.233` | `[+0.083, +0.433]` | `5 - 1 - 0` |
| Repaired `v0.3` vs Competitor | `+0.283` | `[+0.050, +0.533]` | `5 - 0 - 1` |
| Repaired `v0.3` vs Trackr `v0.2` | `+0.133` | `[-0.017, +0.317]` | `3 - 2 - 1` |

## 6. Key Findings and Remaining Trade-Offs

1. The D3 contributor policy gap closed cleanly. Automatic multi-source policy verification in `standard` mode lifted D3 Policy from `3.17` (pre-repair `v0.3`) and `3.25` (unaided and `v0.2`) to `3.83 / 4.00` with zero harmful false permissions.
2. Factual accuracy (`D2 = 4.00`) and evidence traceability (`D4 = 4.00`) reached full marks across all 6 profiles on both independent judges, aided by zero-extra-call open-PR conflict detection and direct `Ideas:` URL surfacing.
3. Repaired `v0.3` ranked first on both judges independently (`3.800` on Neon, `3.933` on Hydrogen, `3.867 / 4.00` overall), exceeding the `3.50 / 4.00` target and outperforming unaided AI (`+0.583`), pre-repair `v0.3` (`+0.233`), and the competitor workflow (`+0.283`) with 95% confidence intervals strictly above zero.
4. Remaining limitations: Repaired `v0.3` (`4ba8c95`) trailed `v0.2` (`3.92`) and Competitor (`3.75`) on `D5 Actionability` (`3.67`), trailed `v0.2` by `-0.10` on `p02_numerical_computing` (`3.70` vs `3.80`), and trailed Competitor by `-0.20` on `p10_typescript_frontend` (`3.80` vs `4.00`). No tuning was performed against this held-out set after unsealing.
5. Post-benchmark security hardening (`4ba8c95` -> `ff4b728`): Following independent Codex (`gpt-6.3-astra`) reviews ending in a clean **GO** sign-off on `ff4b728`, a focused regression comparison (`evaluations/v03-repair/regression_4ba8c95_vs_final.json`) verified `0/12` ranking or repository diffs across 12 stratified profiles (`max_tokens = 1,171 <= 1,200`) and 1 conservative safety tightening on `p02_numerical_computing` where `ff4b728` refused a cross-subproject 1-hop `code: allowed` attribution in favour of explicit policy uncertainty.
