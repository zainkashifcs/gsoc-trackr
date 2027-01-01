# Phase F — Repository Mapping v2 Evaluation (v0.3)

Evaluated offline with zero temporal leakage (`evaluations/mapping-v03/eval_mapping_v03.py`, `evaluations/mapping-v03/report.json`) against `.work/heldout-policy-home/trackr.sqlite` (read-only) and the frozen offline GraphQL response cache (`.work/bench-home-2/http-cache.sqlite`, read-only).

## What Changed in Repository Mapping v2 (`repo/mapping.py`, `services/subprojects.py`)

- Explicit **`Organisation -> Subproject -> Repository -> Project`** hierarchy (`Subproject`, `OrgHierarchy`, `build_hierarchy()`), keeping verified `code_url` subproject counts strictly separate from unlinked guesses.
- **Renamed / migrated repository resolution** (`canonical_repo()`, `repo_aliases`) merging fork/rename chains strictly from training-set redirects (zero test-set or future-year leakage).
- **Organisation aliases** (`org_aliases`) and **multi-URL / structured subproject discovery** (GitHub URLs, `*.github.io/<repo>`, package URLs, and `[Subproject]` / `Subproject:` title prefixes via `extract_subproject_hints()`).
- Four additional zero-leakage features (`alias_in_title`, `title_prefix_match`, `hist_tag_overlap`, `subproject_share`) enabling historical technology/topic overlap even in strict prospective mode when present-day GitHub stars, descriptions, and topics are withheld.
- Built-in **zero-leakage assertion** verified (`zero_leakage_verified = true`): poisoning rows and aliases at `>= T` leaves weights and rankings bit-identical.

## Results

| Split | Projects | Coverage | Top-1 | Top-3 | Top-5 | Confident share | Accuracy when confident | Brier |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Frozen baseline (retrospective) | 245 | 72.2% | 46.5% | 62.9% | — | — | — | — |
| v0.2 mapper (retrospective) | 245 | 73.5% | 47.8% | 62.0% | — | 37.1% (91) | 80.2% | 0.190 |
| **v0.3 Mapping v2 (retrospective)** | **245** | **73.5%** | **48.2%** | **61.2%** | **66.1%** | **37.6% (92)** | **78.3%** | **0.196** |
| Prospective 2024 (strict `<2024`) | 233 | 25.3% | 12.9% | 20.6% | 22.7% | 0.0% (0) | — | 0.106 |
| Prospective 2025 (strict `<2025`) | 218 | 42.2% | 29.4% | 34.9% | 39.9% | 0.0% (0) | — | 0.235 |
| Prospective 2026 (strict `<2026`) | 205 | 48.8% | 29.8% | 40.5% | 43.9% | 0.0% (0) | — | 0.197 |
| v0.2 mapper (prospective 2024–2026) | 656 | 38.3% | 22.9% | 31.3% | — | 0.0% (0) | — | 0.174 |
| **v0.3 Mapping v2 (prospective 2024–2026)** | **656** | **38.3%** | **23.6%** | **31.6%** | **35.1%** | **0.0% (0)** | — | **0.177** |

## Honest Decision: Keep Unlinked Guesses `experimental`

Although Mapping v2 improves Top-1 accuracy on both retrospective identification (`46.5% -> 47.8% -> 48.2%`, with `156` training-only fork/rename aliases resolved) and strict prospective prediction (`22.9% -> 23.6%`, with `+1.4 pp` in 2025 and `+1.0 pp` in 2026), overall strict prospective Top-1 accuracy (`23.6%`) remains well below the **75% promotion threshold**.

The structural bottleneck is **prospective candidate coverage (`38.3%`)**: `61.7%` of future-year project repositories did not appear in any archived `code_url` link from earlier years `< T` (and cannot be looked up in present-day GitHub org catalogues without temporal leakage). Within the covered subset of prospective projects (`251/656`), Mapping v2 reaches `61.8%` Top-1 (`155/251`), `82.5%` Top-3 (`207/251`), and `91.6%` Top-5 (`230/251`).

Accordingly:
- Verified archived `code_url` repository and subproject counts in `services/subprojects.py` remain authoritative and strictly isolated.
- Unlinked project repository suggestions remain **`experimental`** and never contribute to verified repository or subproject counts.
- In prospective mode, the held-out Laplace calibration gate abstained on 100% of projects (`0/656` marked `confident`) rather than emitting overconfident guesses.
