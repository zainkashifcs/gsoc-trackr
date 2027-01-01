# Blind Held-Out Policy Evaluation v2 (`policy-rules/9`)

**Evaluated:** `2026-12-31T23:58:03Z`  
**Extractor Version:** `policy-rules/9` (developed strictly blind without inspecting `policy_heldout_key.json` or `policy_heldout_v2_key.json`)  
**Ground-Truth Dataset:** [`evaluations/v03/policy_heldout_v2_key.json`](./policy_heldout_v2_key.json) — 12 fresh GSoC 2025/2026 organisations (`FreeCAD`, `JabRef e.V.`, `MDAnalysis`, `Apache DataFusion`, `kro`, `Neovim`, `Mixxx`, `ScummVM`, `ArduPilot`, `rocket.chat`, `Jenkins`, `SageMath`), 100% disjoint from all 26 prior benchmark and v1 held-out organisations.  
**Network Mode:** Tokenless public HTTPS (`GSOC_TRACKR_GITHUB_TOKEN` unset), 12/12 organisations completed in `152.6 s` with `0` errors.  
**No-Tuning Rule:** No policy rules were modified after inspecting these results.

## Summary Results (`policy_heldout_v2_key.json`, 84 cells)

| Slice | Cells | Exact Accuracy | Coverage | Abstentions | Detection Precision | Detection Recall | Harmful False Permissions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **AI Policies (5 topics)** | **60** | **75.0% (45/60)** | **100.0%** | 0 | **83.8%** | **86.1%** | **0** |
| `code` | 12 | 75.0% (9/12) | 100.0% | 0 | 81.8% | 100.0% | 0 |
| `pull_request_text` | 12 | 75.0% (9/12) | 100.0% | 0 | 90.0% | 100.0% | 0 |
| `proposal` | 12 | 83.3% (10/12) | 100.0% | 0 | 83.3% | 83.3% | 0 |
| `newcomer_issues` | 12 | 66.7% (8/12) | 100.0% | 0 | 100.0% | 25.0% | 0 |
| `disclosure` | 12 | 75.0% (9/12) | 100.0% | 0 | 77.8% | 87.5% | 0 |
| **Early Contact (experimental)** | **12** | **16.7% (2/12)** | **50.0%** | **6** | **100.0%** | **27.3%** | **0** |
| **Entry Task (experimental)** | **12** | **25.0% (3/12)** | **100.0%** | 0 | **80.0%** | **44.4%** | **0** |
| **Overall (all 7 topics)** | **84** | **59.5% (50/84)** | **92.9%** | 6 | **84.4%** | **67.9%** | **0** |

## Honest Comparison & Limitations

1. **Improvement over v0.2 (`policy-rules/8`):** On its blind 16-org held-out set, `policy-rules/8` scored `68.8%` exact accuracy on AI policies (`73.9%` detection recall, `0` harmful false permissions). On this completely fresh 12-org blind set, `policy-rules/9` achieved **`75.0%` exact accuracy** on AI policies with **`86.1%` detection recall** (`100.0%` recall on both `code` and `pull_request_text`) while maintaining **`0` harmful false permissions**.
2. **Below ambitious 85% target:** `75.0%` exact accuracy on unseen organisations is below the aspirational `85%` engineering target. Remaining errors are strictly conservative (`restricted -> banned` on 2 PR text cells and 1 newcomer cell; `not stated -> restricted/required` on 4 cells; missed `newcomer_issues` rules on 3 cells), never permissive.
3. **Experimental `early_contact` and `entry_task` remain quote-first:** Exact-label accuracy is `16.7%` on `early_contact` (with `6/12` safe abstentions as `not judged` and `0` false permissions) and `25.0%` on `entry_task` (`0` false permissions). Trackr therefore continues to withhold actionable `allowed` permissions on uncertain `early_contact` evidence and prioritises verbatim quotes plus authoritative page links.
4. **Partial untuned v1 recheck:** A tokenless re-check on the older 16-org v1 key hit GitHub's 60 req/hr unauthenticated limit after 7/16 repositories (`62.9%` AI exact on the first 7 repos, `95.8%` detection precision, `85.2%` detection recall, `0` false permissions); see [`policy_v1_recheck_result.json`](./policy_v1_recheck_result.json).
