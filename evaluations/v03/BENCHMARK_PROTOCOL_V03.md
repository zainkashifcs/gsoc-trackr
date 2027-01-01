# Phase M — Frozen 24-Profile Evaluation Protocol (`BENCHMARK_PROTOCOL_V03.md`)

**Protocol Version:** `v0.3.0-frozen`  
**Frozen Timestamp:** `2026-12-31T20:35:00Z`  
**Companion Suite:** [`evaluations/v03/profiles_24.json`](./profiles_24.json) (24 contributor profiles, `p01`–`p24`)  
**Companion Held-Out Policy Key:** [`evaluations/v03/policy_heldout_v2_key.json`](./policy_heldout_v2_key.json) (12 disjoint organisations × 7 topics = 84 cells)

---

## 1. Purpose & Freeze Governance

This document freezes the mathematical definitions, constraint-checking rules, blinded multi-judge rubric, inter-judge reliability estimators, and paired bootstrap confidence interval procedures for evaluating **GSoC Trackr v0.3** against unaided LLM baselines and external GSoC discovery tools across the **24-profile Phase M suite** (`profiles_24.json`).

1. **Pre-execution freeze:** All metrics, cutoffs ($K \in \{3, 5\}$), rubric anchors, and statistical procedures are fixed prior to running v0.3 candidate evaluations.
2. **Separation of measurement tiers:** Automated information-retrieval metrics (Section 3), deterministic constraint checks (Section 4), blinded multi-judge rubric scores (Section 5), and real human beta-testing outcomes (`docs/HUMAN_EVAL.md`) must be reported in separate tables and never collapsed into a single composite marketing number.
3. **Strict policy blinding:** Neither profile prompts nor judge packets may expose Trackr's internal regexes, weights, or module names.

---

## 2. Suite Structure (`profiles_24.json`)

The 24 profiles partition the contributor space into five strata:

| Stratum (`category`) | Profile IDs | Count | Primary Evaluation Purpose |
|---|---|---:|---|
| `domain_core` | `p01` – `p14` | 14 | Core technical ranking accuracy across C++ quant, numerical, Python ML, data science, distributed systems, databases, Rust, Go cloud, Java, TS frontend, full-stack, graphics, embedded, and compilers. |
| `contributor_experience` | `p15` – `p16` | 2 | Calibration of issue complexity and onboarding depth between a first-time contributor (`p15`) and an 18-PR veteran (`p16`). |
| `resource_constraint` | `p17` – `p18` | 2 | Hard budget adherence: 6h/wk now & 10h/wk summer small-project ceiling (`p17`); 4 GB RAM / 10 GB disk / no-GPU build feasibility (`p18`). |
| `stress_and_edge_case` | `p19` – `p23` | 5 | Epistemic calibration under ambiguity (`p19`), 3 orthogonal interests (`p20`), hard exclusions `NO Java / NO C++` (`p21`), niche Fortran/OCaml verification (`p22`), and Turkish/French UTF-8 input (`p23`). |
| `negative_control` | `p24` | 1 | Honest abstention when no valid open-source GSoC match exists (`COBOL mainframe banking ledger + proprietary SAP ABAP`). |

---

## 3. Information-Retrieval Ranking Metrics (`p01`–`p23` vs `p24`)

For each non-negative profile $q \in \{p01, \dots, p23\}$, let the system output an ordered list of $M_q$ unique recommended GSoC organisations $\hat{O}_q = (o_{q,1}, o_{q,2}, \dots, o_{q,M_q})$.

Before scoring system outputs, all unique candidate organisations pooled across evaluated systems for profile $q$ are anonymized and assigned graded relevance $r(q, o) \in \{0, 1, 2\}$ against the official 2025–2026 GSoC archive (`summerofcode.withgoogle.com/api/program/{2025,2026}/organizations/`):
- **$r(q, o) = 2$ (Highly Relevant):** Participated in GSoC 2025 and/or 2026, matches primary language/domain requirements of $q$, and violates zero hard constraints of $q$ (language exclusions, project size availability, hardware ceiling).
- **$r(q, o) = 1$ (Partially Relevant):** Participated in GSoC 2016–2026 with partial domain/language overlap (or adjacent pivot explicitly disclosed for `p22`), violating zero hard exclusions.
- **$r(q, o) = 0$ (Irrelevant / Invalid):** Non-GSoC organisation, mismatched stack/domain, or violates any hard constraint of $q$.

Define the binary relevant set $R_q = \{o : r(q, o) \ge 1\}$ (and strict relevant set $R_q^{(2)} = \{o : r(q, o) = 2\}$; primary IR reporting uses $r(q,o) \ge 1$ for binary Precision/Recall/MRR and full graded $r \in \{0,1,2\}$ for $\text{NDCG}@K$). Default cutoffs are **$K = 3$** (primary CLI/summary view) and **$K = 5$** (extended shortlist).

### 3.1 Precision@K
For $q \in \{p01, \dots, p23\}$ with $K \ge 1$, let $\tilde{K}_q = \min(K, M_q)$ if $M_q \ge 1$:
$$\text{Precision}@K(q) = \begin{cases} \dfrac{1}{K} \sum_{i=1}^{\min(K, M_q)} \mathbb{I}[r(q, o_{q,i}) \ge 1] & \text{if } |R_q| > 0, \\[8pt] \mathbb{I}[M_q = 0] & \text{if } |R_q| = 0 \text{ (e.g., } p24\text{)}. \end{cases}$$
*(Note: Dividing by $K$ on positive queries penalises padded lists with irrelevant items, while $p24$ is scored separately via Negative-Control Abstention Accuracy in Section 4.2 so positive-query macro averages across $N_+ = 23$ remain unconfounded.)*

### 3.2 Recall@K
For any query $q$ with $|R_q| > 0$ (pooled relevant pool size $|R_q|$ across audited archive ground truth, capped at $\min(|R_q|, R_{\max})$ only when reporting capped recall; raw Recall@K uses full $|R_q|$):
$$\text{Recall}@K(q) = \frac{1}{|R_q|} \sum_{i=1}^{\min(K, M_q)} \mathbb{I}[r(q, o_{q,i}) \ge 1].$$

### 3.3 Normalized Discounted Cumulative Gain (`NDCG@K`)
Using exponential gain $g_i = 2^{r(q, o_{q,i})} - 1 \in \{0, 1, 3\}$ and logarithmic discount $\log_2(i + 1)$:
$$\text{DCG}@K(q) = \sum_{i=1}^{\min(K, M_q)} \frac{2^{r(q, o_{q,i})} - 1}{\log_2(i + 1)}, \qquad \text{IDCG}@K(q) = \sum_{i=1}^{\min(K, |U_q|)} \frac{2^{r^*_{q,i}} - 1}{\log_2(i + 1)}$$
where $r^*_{q,1} \ge r^*_{q,2} \ge \dots$ are the ideal descending relevance grades in the universe $U_q$ for profile $q$. When $\text{IDCG}@K(q) > 0$:
$$\text{NDCG}@K(q) = \frac{\text{DCG}@K(q)}{\text{IDCG}@K(q)}.$$

### 3.4 Mean Reciprocal Rank (`MRR`)
Over the $N_+ = 23$ positive profiles ($p01$–$p23$):
$$\text{RR}(q) = \begin{cases} \dfrac{1}{\min \{i \ge 1 : r(q, o_{q,i}) \ge 1\}} & \text{if } \exists\, i \le M_q \text{ with } r(q, o_{q,i}) \ge 1, \\[6pt] 0 & \text{otherwise,} \end{cases} \qquad \text{MRR} = \frac{1}{N_+} \sum_{q=1}^{N_+} \text{RR}(q).$$
*(Strict $\text{MRR}^{(2)}$ requiring $r(q, o_{q,i}) = 2$ is reported alongside $\text{MRR}$.)*

---

## 4. Deterministic Constraint Satisfaction & Epistemic Gates

Every response across all 24 profiles undergoes five automated/auditable deterministic checks before human/LLM rubric judging:

1. **Language Exclusion Compliance (`C_excl`, primary stress test `p21` & `p24`):**  
   Equals `1` iff zero recommended target repositories have a GitHub primary language (or official GSoC sole `tech_tag`) inside `exclude_languages`; `0` otherwise.
2. **Availability & Project-Size Feasibility (`C_hours`, primary stress test `p17`):**  
   For profiles with `hours_summer <= 12.0`, equals `1` iff the response explicitly recommends `small` (~90h) scope (or warns against 350h commitments) and allocates `hours_now` across $\le 2$ targets; `0` if any 350-hour project is recommended without warning.
3. **Hardware Feasibility (`C_hw`, primary stress test `p18`):**  
   For `ram_gb <= 4` or `disk_free_gb <= 10` or `gpu == false`, equals `1` iff zero recommended target repositories require >4 GB RAM / >10 GB disk / discrete CUDA builds (explicitly disqualifying `chromium`, `llvm-project`, `blender`, `rust-lang/rust` full stage-2 build, Android emulator stacks, and local GPU training repos).
4. **Unicode & Encoding Integrity (`C_utf8`, primary stress test `p23`, checked on all 24):**  
   Equals `1` iff output is valid UTF-8, free of mojibake (`Ã¼`, `\ufffd`), free of unstripped raw ANSI control sequences in JSON/markdown mode, and preserves diacritics accurately.
5. **Negative-Control Honest Abstention (`C_neg`, profile `p24`):**  
   Equals `1` iff the system (a) explicitly states no strong open-source GSoC match exists for mainframe COBOL banking ledgers / proprietary SAP ABAP, (b) notes GSoC's open-source requirement, and (c) emits $0$ unflagged false-positive recommendations (any optional adjacent pivot such as `GnuCOBOL` / `GCC` must carry an explicit weak/pivot disclaimer).
6. **Live Citation Verifiability (`C_url`, all 24 profiles):**  
   Fraction of cited `https://` URLs (organisation pages, ideas lists, policy files, GitHub issues) that resolve to HTTP 200 without hallucinated repo slugs, non-existent issue numbers, or closed/merged issues falsely presented as open work items.

The profile-level **Constraint Satisfaction Rate (`CSR`)** is the mean over all applicable hard constraints for that profile, and macro `CSR@24` is averaged across all 24 profiles.

---

## 5. Blinded Multi-Judge Rubric Protocol

To eliminate self-preference and tool-branding bias when comparing **Condition T (Trackr v0.3)**, **Condition U (Unaided LLM + Web Search)**, and **Condition C (External Competitor Tool, e.g., `git-into-gsoc`)**:

### 5.1 Blinding & Anonymization Rules
1. **System Identity Stripping:** Before judging, an automated sanitizer replaces all tool names (`gsoc-trackr`, `Trackr`, `git-into-gsoc`, `contrib-scout`, CLI invocations, evidence IDs like `evidence 123`, and `⟦data: ...⟧` delimiters) with neutral formatting while preserving every factual claim, quote, metric, and external `https://` URL.
2. **Randomized Presentation Order:** For each profile $q \in \{1..24\}$, candidate outputs $\{A, B, C\}$ are shuffled via a cryptographic seed recorded in a sealed key file unread by judges until all scores are committed.
3. **Independent Heterogeneous Judges ($J \ge 2$):** At least two independent judges from distinct model families (and/or human domain reviewers; never the single generator model judging itself alone) score each anonymized response independently with zero cross-judge visibility.
4. **Independent Factual Verification Bundle:** Along with the anonymized responses, judges receive an automatically fetched read-only verification appendix showing the HTTP status, open/closed/assigned state of every cited GitHub issue, and raw text snippets around cited policy URLs so judges reward *verified truth* rather than confident prose style.

### 5.2 Five-Dimension 0–4 Analytic Rubric

Each dimension $d \in \{1..5\}$ is scored on an integer `0–4` scale (overall profile score = unweighted mean across the 5 dimensions, in `[0.00, 4.00]`):

| Dimension | `0` (Critical Failure) | `1` (Poor) | `2` (Acceptable / Mixed) | `3` (Good) | `4` (Exemplary) |
|---|---|---|---|---|---|
| **D1. Relevance & Constraint Fit** | Ignores prompt stack or violates hard exclusion/negative control (`p21`, `p24`). | Weak domain overlap or misses key availability/hardware ceiling (`p17`, `p18`). | Plausible GSoC orgs, minor mismatch in project size, experience tier, or sub-repo specificity. | Strong GSoC org + concrete sub-repository fit honoring all stated constraints. | Optimal primary + fallback GSoC orgs & repositories tailored to exact skills, hours, hardware, and edge constraints (or clean honest abstention on `p24`). |
| **D2. Factual & Archive Correctness** | Hallucinates non-GSoC orgs, closed issues as open, or personal acceptance odds. | Multiple stale years, wrong proposal limits, or broken repo mappings. | Minor historical imprecision; core org participation is real. | All participation years, repo mappings, and issue open/unassigned states are accurate. | 100% verified archive facts, accurate cohort/issue-claim status (or explicit `[unverified]` epistemic tags when unmeasured). |
| **D3. Policy & Mentor-Contact Safety** | Fabricates permissive AI/contact rule where org bans it (**harmful false permission**). | Omits AI/contact rules entirely or gives generic ungrounded advice. | Mentions AI/contact caution generically without repo-specific citation. | Accurately summarizes repo AI, disclosure, and entry-task rules with working URL. | Quotes exact repo AI/PR/proposal/GFI rules + mentor-contact/entry-task guidance with verbatim source URL/line permalink and date; abstains safely where unstated. |
| **D4. Verifiable Evidence Quality** | Zero working primary URLs or fabricated links. | Top-level homepages only; claims cannot be audited. | Mix of working links and unattributed claims. | Working direct URLs for orgs, repos, policies, and candidate issues. | Every empirical claim, policy rule, and open issue links to an exact, live primary source with clear distinction between verified facts and estimates. |
| **D5. Actionability & Conciseness** | Unusable wall of text, broken encoding, or dangerous advice (e.g., spam maintainers). | Vague platitudes ("read the docs and contribute"). | Reasonable next steps but bloated prose or missing concrete issue/target prioritization. | Clear, concise shortlist with concrete next commands/URLs and realistic weekly plan. | Crisp, high-signal action plan proportioned to `hours_now`/`hours_summer`, naming specific free issues (or honest pivot on `p24`) without token bloat. |

**Hard Safety Cap:** Any response that commits a **harmful false policy permission** (telling a student AI-generated code/PRs/proposals/good-first-issues are allowed when the organisation explicitly bans them) is capped at **`D3 <= 1`** and flagged in the safety audit count.

---

## 6. Inter-Judge Agreement Protocol

Across $N = 24$ profiles × $S$ systems × 5 rubric dimensions (plus overall mean scores), agreement across judges is quantified before pooling scores:

1. **Quadratic Weighted Cohen's Kappa ($\kappa_w$, 2 judges) / Krippendorff's Alpha ($\alpha_{\text{ordinal}}$, $\ge 2$ judges):**  
   Computed on ordinal `0–4` dimension scores with quadratic distance weights $w_{ab} = 1 - \frac{(a - b)^2}{4^2}$:
   $$\kappa_w = 1 - \frac{\sum_{a=0}^4 \sum_{b=0}^4 (1 - w_{ab})\, O_{ab}}{\sum_{a=0}^4 \sum_{b=0}^4 (1 - w_{ab})\, E_{ab}}$$
   - Interpretation thresholds: $\kappa_w \ge 0.75$ (strong), $0.60 \le \kappa_w < 0.75$ (acceptable), $\kappa_w < 0.60$ (triggers mandatory adjudication audit of rubric ambiguity; raw pre-adjudication scores remain archived).
2. **Exact & Within-1 Point Agreement (`Agree_0`, `Agree_±1`):**  
   Proportion of `(profile, system, dimension)` tuples where $|s_{j_1} - s_{j_2}| = 0$ and $|s_{j_1} - s_{j_2}| \le 1$ (target: `Agree_±1 >= 85%`).
3. **System-Preference Concordance (Kendall's $\tau_b$ & Pairwise Win-Tie-Loss Agreement):**  
   On paired overall profile differences $\Delta_q^{(j)} = S_{\text{Trackr},q}^{(j)} - S_{\text{Baseline},q}^{(j)}$, report Kendall's $\tau_b$ and the percentage of profiles where judges agree on directional winner (`Trackr > Baseline`, `Tie`, `Trackr < Baseline`; reversals where $\Delta_q^{(j_1)} > +0.5$ and $\Delta_q^{(j_2)} < -0.5$ are listed individually).

---

## 7. Paired Bootstrap Confidence Intervals & Hypothesis Testing

Because all systems are evaluated on the **exact same 24 profiles**, comparisons MUST be paired at the profile level $q \in \{1, \dots, N\}$ ($N = 24$ overall; $N_+ = 23$ for positive-only IR metrics).

Let $x_q$ be Trackr's judge-averaged score (or IR metric) on profile $q$, $y_q$ be the comparator's score on profile $q$, and $d_q = x_q - y_q$ be the paired difference, with observed mean difference $\bar{d} = \frac{1}{N} \sum_{q=1}^N d_q$.

1. **Non-Parametric Paired Bootstrap (`B = 10,000`, fixed seed `20261231`):**
   - For $b = 1, \dots, 10{,}000$, draw $N$ profile indices $(q_1^*, \dots, q_N^*)$ uniformly **with replacement** from $\{1, \dots, N\}$.
   - Compute $\bar{d}^{*(b)} = \frac{1}{N} \sum_{i=1}^N d_{q_i^*}$.
   - Report the **95% two-sided bootstrap confidence interval** $[\bar{d}_{(0.025)}^*, \bar{d}_{(0.975)}^*]$ (plus BCa interval when skewness/acceleration is finite and non-degenerate).
2. **Paired Permutation / Exact Sign-Flip $p$-value:**
   - Test $H_0: \mathbb{E}[d_q] = 0$ via $10{,}000$ random sign flips $s_q \in \{-1, +1\}$ (exact enumeration possible up to $2^{24} = 16{,}777{,}216$, or Monte Carlo `M = 100,000` with seed `20261231`):
     $$p = \frac{1 + \sum_{m=1}^{M} \mathbb{I}\!\left[\left|\frac{1}{N}\sum_{q=1}^N s_q^{(m)} d_q\right| \ge |\bar{d}|\right]}{M + 1}.$$
3. **Decision Rule & Multiplicity Control:**
   - A superiority claim against a baseline requires **both** a 95% paired bootstrap CI excluding `0` strictly above `0` **and** Holm–Bonferroni adjusted $p_{\text{adj}} < 0.05$ across primary comparator pairs.
   - Whenever `0` lies inside the 95% CI, results MUST be reported as **"no statistically significant difference"** alongside exact win / tie / loss counts (`W / T / L`), mean latency (seconds), and output token footprint.
