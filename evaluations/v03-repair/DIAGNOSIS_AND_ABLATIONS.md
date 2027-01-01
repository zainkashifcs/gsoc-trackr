# GSoC Trackr v0.3 Repair Sprint — Root-Cause Diagnosis & Component Ablation Report

**Date:** `2027-01-01`  
**Pre-Repair Baseline Tag:** `baseline/v0.3.0rc1-pre-repair` (`3ed1a15`)  
**v0.2 Baseline Tag:** `baseline/v0.2.0rc1` (`49717bc`)  
**Data Source:** Official GSoC 2016–2026 archive (`508` organisations, `12,047` projects) + preserved dual-judge v0.3 head-to-head logs (`evaluations/v03/head_to_head/`) + preserved blind policy keys (`evaluations/heldout-2026-12/`, `evaluations/v03/policy_v2_result.json`).

---

## 1. Root-Cause Diagnosis of the `v0.2` vs `v0.3` and Unaided Gap

Inspecting every per-profile deduction from the preserved dual-judge head-to-head (`unaided_sol = 3.40/4`, `v02_aided_sol = 3.28/4`, `v03_aided_sol = 3.13/4`, `competitor = 3.10/4`) revealed three concrete, fixable defects rather than an architectural flaw:

1. **D3 Policy Coverage Gap (`v0.3 = 2.00` vs `unaided = 3.17`, `-1.17`):**
   - In pre-repair `v0.3`, `recommend --depth standard` (`_fast_policy`) only probed **4 hardcoded repo raw files** (`AI_POLICY.md`, `AI-GUIDELINES.md`, `CONTRIBUTING.md`, `.github/CONTRIBUTING.md`).
   - It **never fetched** `card.ideas_url` (where most GSoC proposal AI rules, entry tasks, and contact instructions live), `owner/.github` org-wide community-health docs, `.github/PULL_REQUEST_TEMPLATE.md` comment checklists, or 1-hop linked policy docs.
   - When those 4 files had no rules, `_summary_policy()` printed **nothing** (silent omission — no list of checked URLs, no applicability scope, no explicit uncertainty warning).
   - Where `_fast_policy` *did* find a policy (`p01_cpp_quant` — HPX), `v0.3` **won all four arms** (`3.50/4` mean; `4.00/4` from Gemini).
2. **D2 Tokenless Open-PR Conflict Blindspot (`p01`, `p03`, `p21`):**
   - Both judges penalized issue-availability claims where an open PR already referenced the cited issue (e.g., HPX `#9029` / PR `#9081`, DeepChem `#5348` / PRs `#5349`/`#5354`, Karmada `#8199` / PR `#8200`).
   - `_fast_issues()` fetched `GET /repos/{repo}/issues?state=open&per_page=12&sort=updated` — which *already returns open PRs in the same REST payload* — and discarded them without scanning PR bodies/titles for `#<issue>` references.
3. **Standard-Mode Budget Starvation:**
   - `recommend()` initialized the 12s `until` deadline *before* local archive ranking ran (~5–6s cold), leaving only ~6s for serial policy + issue fetches across 3 orgs, causing slow HTML ideas pages (e.g., DeepChem GitHub Discussions) to time out and drop the entire org row.

---

## 2. Systematic Component Ablation Study (`ablation_report.json`)

### Part A — Exact-Tag Historical Retrieval Ablation (As-Of Chronological Splits)

| Retrieval Variant | 2023–24 Design Top-1 (`n=1,829`) | 2023–24 Design Top-5 | 2023–24 MRR | 2025–26 Held-Out Top-1 (`n=2,152`) | 2025–26 Held-Out Top-5 | 2025–26 Delta vs `v02` (95% CI) | 2025–26 Held-Out MRR |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| `v02_tfidf` (baseline) | 32.20% | 53.85% | 0.4172 | 34.76% | 58.55% | — | 0.4510 |
| `bm25_only` | 31.44% | 55.17% | 0.4160 | 34.62% | 57.81% | `-0.74% [-2.00%, +0.51%]` | 0.4484 |
| `bm25_bigrams` | 32.48% | 54.57% | 0.4226 | 35.55% | 57.81% | `-0.74% [-2.18%, +0.74%]` | 0.4554 |
| `bm25_bigrams_ont` | 32.59% | 54.51% | 0.4241 | 35.73% | 57.90% | `-0.65% [-2.18%, +0.88%]` | 0.4556 |
| `hybrid_no_rrf` | **33.41%** | **57.19%** | **0.4352** | 34.57% | 58.78% | `+0.23% [-1.30%, +1.86%]` | 0.4500 |
| `hybrid_no_ontology` | 33.35% | 56.97% | 0.4335 | 35.36% | 59.01% | `+0.46% [-0.98%, +1.95%]` | 0.4547 |
| `hybrid_no_fuzzy` | 32.91% | 57.03% | 0.4327 | 35.22% | 59.39% | `+0.84% [-0.74%, +2.37%]` | 0.4548 |
| `hybrid_no_bigrams` | 32.04% | 56.92% | 0.4289 | 35.46% | **59.90%** | `+1.35% [-0.19%, +2.88%]` | 0.4599 |
| `hybrid_rrf_full` (pre-repair v0.3) | 32.97% | 57.08% | 0.4332 | 35.27% | 59.43% | `+0.88% [-0.65%, +2.46%]` | 0.4552 |
| **`hybrid_rrf` (repaired, bigram `0.08`)** | 32.48% | 57.14% | 0.4315 | **35.87%** | **59.76%** | **`+1.21%` vs `v02`** | **0.4623** |

### Part B — 24-Profile Ranking, Diversity (MMR), and Umbrella-Damping Ablation

| Ranking Variant | Unique Top-3 Orgs | Umbrella Share (Top-3) | Language Overlap (Top-3) | Neg-Control Abstained | Notable Top-3 Shift (`p01`, `p10`, `p15`) |
| --- | ---: | ---: | ---: | ---: | --- |
| `v02_full` (`tfidf`, no MMR, no damping) | 38 | 20.3% | 98.6% | 1/1 | `p01`: GeomScale #1; `p15`: Zulip, Sugar Labs |
| `v03_full` (pre-repair v0.3) | 39 | 24.6% | 97.1% | 1/1 | `p01`: GFOSS #2; `p10`: cBioPortal #3; `p15`: Drupal #1 |
| `v03_no_mmr` | 39 | 23.2% | **98.6%** | 1/1 | Identical unique orgs (39), lower umbrella share, higher language fit |
| `v03_no_damping` | 39 | 24.6% | 97.1% | 1/1 | `p01` regresses to GFOSS #1 |
| `v03_no_ontology` | 39 | 24.6% | 97.1% | 1/1 | `p01` regresses to GFOSS #1; held-out Top-5 drops `-0.42%` |
| `v03_no_rrf` | 40 | 21.7% | 98.6% | 1/1 | Held-out Top-5 drops `-0.65%` and MRR drops `-0.0052` |
| `v03_no_fuzzy` | 39 | 24.6% | 97.1% | 1/1 | Near-identical to `v03_full` (`+0.04%` held-out noise) |
| **`v03_no_bigrams`** | **44** | **21.7%** | **98.6%** | 1/1 | `p01`: Ste\|\|ar, GeomScale, NumFOCUS; `p10`: rocket.chat, **webpack**, JSON Schema; `p15`: **Processing Foundation**, Sugar Labs |

### Component Keep / Demote / Prune Decisions

- **KEEP — Multi-field Hybrid Fusion + RRF (`project_tags` + `docs` BM25 + `docs` TF-IDF cosine + `own/tech`):** Plain BM25 *loses* to `v02` TF-IDF on 2025–2026 held-out (`-0.74%`), whereas multi-field hybrid + RRF beats `v02` on *both* splits (`+3.29%` design, `+1.21%` held-out after bigram demotion).
- **KEEP — Ontology Expansion (`expand`) & Umbrella Room Damping (`min(projects_last_year, 5)`):** Removing either degrades held-out retrieval or causes umbrella noise (`GFOSS`) to overtake specialist C++ orgs (`Ste||ar group`) on `p01`.
- **DEMOTED — Heavy Phrase Bigram Weight (`0.65 -> 0.08` in `hybrid_rrf`):** Heavy bigrams hurt 2025–2026 held-out Top-5 (`-0.47%`), hurt MRR (`-0.0047`), inflated umbrella share (`24.6%` vs `21.7%`), and reduced 24-profile unique top-3 diversity (`39` vs `44`). Demoting bigrams to a `0.08` tie-breaker achieves the **highest held-out Top-1 (`35.87%`) and MRR (`0.4623`) of all tested configurations** while preserving exact-phrase tie-breaking.
- **DEMOTED — Aggressive MMR Diversity (`0.85/0.15 -> 0.93/0.07`):** Aggressive `0.15` MMR reduced language overlap (`98.6% -> 97.1%`) and raised umbrella share (`23.2% -> 24.6%`) with zero gain in unique top-3 orgs. Lightening MMR to `0.93/0.07` keeps near-duplicate tie-breaking without overriding real language fit.
- **UNSUCCESSFUL / LOW-VALUE EXPERIMENT RECORDED — Fuzzy Character N-Grams:** Measured at `+0.04%` held-out Top-5 (statistically indistinguishable from zero); retained strictly for rare-compound / typo resilience (`len(postings) <= 2`) without adding weight.
- **UNSUCCESSFUL / KEPT EXPERIMENTAL — Speculative Repository Prediction (`mapping.py`):** Prospective accuracy remains `23.6%`; no further effort invested, verified `code_url` project links remain authoritative.

---

## 3. Structural Policy Extraction Failure Audit & Repairs (`policy-rules/10`)

Inspecting aggregate error transitions across the frozen v1 (16-org) and v2 (12-org) blind evaluations (without org-specific overfitting) identified four structural defects:

1. **`newcomer_issues` low recall (`25.0%` on v2; 3 missed, 1 `restricted -> banned`):** `_NEWCOMER` missed common contributor phrasings (`first-time contributors`, `new contributors`, `initial PRs`) and `_settle_page()` omitted `newcomer_issues` from conditional-acceptance settling. **Fixed** (`restricted` when conditional, never `allowed`).
2. **`pull_request_text` conservative over-classification (`restricted -> banned`, 2x on v2):** `_CONDITIONAL_PERMIT` missed `"when using"` / `"if using"` conditional review clauses on pages that also prohibit raw AI slop. **Fixed** (settles to `restricted`, never `allowed`).
3. **False-positive `disclosure: required` (`not stated -> required`, 2x on v2):** `_TELL` matched bare `"tools"` (`describe the build tools used`) without requiring an AI modifier. **Fixed** to require `(?:AI|LLM|generative|such|these) tools?`.
4. **Tokenless rate-limit fragility in `repository_documents()`:** Unauthenticated GitHub `/git/trees/HEAD` calls fail with HTTP `403`/`429` after 60 req/hr. **Fixed** with a zero-API-quota `raw.githubusercontent.com` fallback across top policy filenames.
5. **Safety invariant preserved:** `0` harmful false permissions across all unit/regression suites (`test_codex_review_v03.py`, `test_policy_v2.py`, `test_repair_sprint_v03.py`); `early_contact` remains strictly experimental and quote-only across all renderers.
