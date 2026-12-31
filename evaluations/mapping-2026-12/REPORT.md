# Repository Mapping Evaluation (2026-12)

Evaluated offline with zero temporal leakage (`evaluations/mapping-2026-12/eval_mapping.py`) against both the comparable 245-project retrospective split and a strict prospective temporal split (train strictly on years < T, predict year T for 2024–2026 without present-day GitHub org catalogues, stars, or topics).

## Results

| Split | Projects | Candidate coverage | Top-1 accuracy | Top-3 accuracy | Confident share | Accuracy when confident | Brier |
|---|---:|---:|---:|---:|---:|---:|---:|
| Frozen baseline (retrospective) | 245 | 72.2% | 47.3% | 62.9% | — | — | — |
| Updated mapper (retrospective) | 245 | 73.5% | 47.8% | 62.0% | 37.1% (91) | **80.2%** | 0.190 |
| Prospective 2024 (strict `<2024`) | 233 | 25.3% | 12.9% | 20.6% | 0.0% (0) | — | 0.104 |
| Prospective 2025 (strict `<2025`) | 218 | 42.2% | 28.0% | 34.9% | 0.0% (0) | — | 0.228 |
| Prospective 2026 (strict `<2026`) | 205 | 48.8% | 28.8% | 39.5% | 0.0% (0) | — | 0.196 |
| **Prospective 2024–2026 total** | **656** | **38.3%** | **22.9%** | **31.3%** | **0.0% (0)** | — | **0.174** |

## Decision: Experimental Demotion (Phase F)

Overall top-1 accuracy remains below the 75% target (47.8% retrospective, 22.9% strict prospective), driven primarily by candidate coverage limits (26.5% retrospective / 61.7% prospective targets are absent from prior linked repositories).

Accordingly, unlinked repository inference is **demoted to experimental** in `services/subprojects.py`:
- Verified archived `code_url` repository counts remain primary and validated.
- Unlinked repository guesses are separated from verified links, carry held-out calibrated `confidence` and `status` (`confident`, `uncertain`, or `experimental`), and are never presented as established facts.
- In prospective tests where accuracy is low, the calibration gate abstained on 100% of cases (`0/656` marked confident) rather than emitting overconfident guesses.
