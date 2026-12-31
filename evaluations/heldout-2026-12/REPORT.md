# Blind Held-Out Policy Evaluation (December 2026)

This evaluation tests GSoC Trackr `policy-rules/8` against a fresh, independently constructed 16-organisation held-out answer key ([policy_heldout_key.json](policy_heldout_key.json)) that is 100% disjoint from the original 10-project benchmark.

## Independence and protocol

- The answer key was built on 2026-12-31 by an independent Gemini research agent (`gemini-4-neon`) that did not inspect `src/`, `tests/`, or `benchmarks/`.
- Every non-`not stated` label in the key (72 of 112 cells) carries a verbatim quote programmatically verified against live `https://` primary pages.
- Three organisations without AI policies (`checkstyle/checkstyle`, `synfig/synfig`, `gnss-sdr/gnss-sdr`, two of which mention LLMs or AI only as GSoC project ideas) are included as false-positive controls.
- No rule in `policy.py` or `policy_sources.py` was tuned against this held-out key.
- AI policies, early mentor contact, and preliminary entry tasks are scored separately.
- Reproducible command: `uv run python evaluations/heldout-2026-12/score_policy.py --home .work/heldout-policy-home` (raw output in [result.json](result.json)).

## Summary results (16/16 organisations, 112 cells)

| Group | Cells | Exact accuracy | Coverage | Abstentions | Rule-detection precision | Rule-detection recall | Harmful false permissions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **AI policies (5 topics)** | **80** | **68.8% (55/80)** | 100.0% | 0 | **94.7%** | **76.6%** | **0 (0.0%)** |
| Early mentor contact | 16 | 37.5% (6/16) | 100.0% | 0 | 81.8% | 69.2% | 5 (31.3%) |
| Entry task | 16 | 50.0% (8/16) | 100.0% | 0 | 87.5% | 58.3% | 0 (0.0%) |
| All 7 topics combined | 112 | 61.6% (69/112) | 100.0% | 0 | 91.2% | 72.2% | 5 (4.5%) |

## Per-topic breakdown

| Topic | Exact accuracy | Rule-detection precision | Rule-detection recall | Exact-label precision on stated | Exact-label recall on stated | Harmful false permissions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `disclosure` | 93.8% (15/16) | 100.0% | 100.0% | 90.0% | 90.0% | 0 |
| `newcomer_issues` | 75.0% (12/16) | 100.0% | 40.0% | 50.0% | 20.0% | 0 |
| `pull_request_text` | 62.5% (10/16) | 100.0% | 72.7% | 62.5% | 45.5% | 0 |
| `proposal` | 62.5% (10/16) | 75.0% | 37.5% | 75.0% | 37.5% | 0 |
| `code` | 50.0% (8/16) | 92.9% | 100.0% | 42.9% | 46.2% | 0 |
| `entry_task` | 50.0% (8/16) | 87.5% | 58.3% | 62.5% | 41.7% | 0 |
| `early_contact` | 37.5% (6/16) | 81.8% | 69.2% | 45.5% | 38.5% | 5 |

## Key findings

1. **85% exact-accuracy target was not met.** AI policy exact accuracy reached 68.8% (55/80), which improves over the legacy 10-project benchmark's 62% overall rate but remains well below 85%.
2. **Zero harmful false permissions on AI policies and entry tasks.** Across all 80 AI policy cells and 16 entry-task cells, Trackr never falsely labelled a banned, restricted, required, or unstated rule as `allowed` or `optional`. The most common AI error was conservative over-strictness (`code: restricted -> banned`, 4 cases; `pull_request_text: restricted -> banned`, 2 cases).
3. **Strong false-positive control resistance.** Across the 3 control organisations without AI policies (15 AI cells), 14 of 15 returned `not stated` and 1 (`checkstyle` `code`) returned `mentioned` (zero false bans or false permissions).
4. **High disclosure accuracy and code recall.** Disclosure classification reached 93.8% (15/16) with 100% detection precision and recall. Code policy presence reached 100% detection recall with 92.9% precision.
5. **Early mentor contact remains unreliable for automated labelling.** Exact accuracy on `early_contact` was 37.5% (6/16) with 5 harmful false permissions (`restricted -> allowed` in 3 cases, `not stated -> allowed` in 2 cases). Trackr keeps `early_contact` labelled `experimental` and renders quoted sentences directly so contributors read the primary wording instead of trusting a short label.
6. **Missed rules sit mainly in external GSoC wikis or proposals.** Proposal recall (37.5%) and newcomer-issue recall (40.0%) reflect rules written on separate GSoC wiki pages or proof-of-work-gated wikis (such as `wiki.qemu.org`) that were not linked from repository root guides.
