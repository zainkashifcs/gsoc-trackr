# GSoC Trackr v0.3 Feature Matrix

Updated: `2027-01-01` for `0.3.0rc1` (comparing `baseline/v0.2.0rc1` at `49717bc` to `0.3.0rc1`).

Status legend:
- **Validated**: implemented, tested, and backed by reproducible benchmarks or live runs
- **Partial**: implemented and tested, with a measured gap or limitation noted explicitly
- **Experimental**: implemented, missed its strict accuracy target, and gated against unsafe actions

| Area | Feature | `v0.2.0rc1` State | `v0.3.0rc1` State | Evidence and Known Gap |
| --- | --- | --- | --- | --- |
| **Onboarding and Infra** | Modern-first 2016 to 2026 archive and `--full-history` Wayback | Validated | Validated | Zero-dependency Linux (WSL 2 Ubuntu 24.04) cold run 23.48 s, warm instant 4.24 s (over 9p), Windows warm in-process instant 0.188 s |
| **Onboarding and Infra** | Strict TLS and read-only HTTP client | Validated | Validated | `CERT_REQUIRED`, `check_hostname = True`, SSRF protection, write refusal, and zero-secret tests verified in `tests/test_adversarial_v03.py` |
| **Onboarding and Infra** | SQLite covering indexes and read-only cache lookup | Partial | Validated | Covering indexes, `reuse_archive_reads()`, digest-verified `match/4/` cache with true `mode=ro` lookup (`ResponseCache(read_only=True)`), zero quarantine on read-only errors |
| **IR and Ranking** | Profile modelling with hard exclusions and preferences | Partial | Validated | Added `required_languages`, `exclude_languages`, `exclude_orgs` (slug or display name), `domains`, `os_name`, `hardware`, `career_goal`, `difficulty`, natural-language negation parsing, and unknown-language preservation |
| **IR and Ranking** | Hybrid retrieval (`retrieval.py` + `ontology.json`) | Validated (60% top-5) | Validated | Zero-dependency BM25, phrase/bigram matching, char n-gram fallback, one-hop technical ontology, Unicode normalization, RRF. Design 2023 to 2024: +3.12% Top-5 (`57.08%` vs `53.96%`). Held-out 2025 to 2026 exact tags: parity (`59.34%` vs `59.53%`, +0.42pp Top-1, higher MRR/NDCG) |
| **IR and Ranking** | Multi-stage ranker, MMR diversity, and negative abstention | Partial | Validated | Relevance-gated scoring, umbrella `room` cap at 5, greedy MMR diversity, clean `no_strong_match` abstention on unsupported profiles (`p24` COBOL/ABAP) |
| **IR and Ranking** | Explainability and counterfactuals (`whatif`) | Partial | Validated | 9-point `explain_match()` aligned with post-sort display ranks, plus `whatif` CLI and `gsoc_whatif` MCP tool |
| **Opportunities** | 6-state issue availability and paged deep threads | Partial | Validated | `evidence_suggests_available`, `claimed`, `active_implementation`, `requires_confirmation`, `unavailable`, `unknown`, stale assignment (>90 d), duplicate detection, and `complete_thread()` snapshot persistence |
| **Opportunities** | Opt-in bounded cloning and sandboxed builds | Validated | Validated | `structure` and `gaps` require `--allow-clone` with bounded `--timeout 120` |
| **Adaptive Research** | Three explicit depths (`instant`, `standard`, `deep`) | Partial | Validated | `instant` (zero network, 0.188 s warm in-process), `standard` (bounded 12 s public checks, 1.263 s warm in-process), `deep` (opt-in token GraphQL + paged threads) |
| **Policy Intelligence** | AI code, PR, proposal, newcomer, and disclosure (`policy-rules/9`) | Partial (68.8% AI exact) | Partial (75.0% AI exact) | Fresh 12-org disjoint blind key (`evaluations/v03/POLICY_V2_REPORT.md`): 75.0% (45/60) exact, 83.8% detection precision, 86.1% recall, 100% recall on code and PR text, **0 harmful false permissions**. Below 85% target |
| **Policy Intelligence** | Early mentor contact and entry tasks | Experimental | Experimental | Fresh 12-org blind key: 16.7% `early_contact` (6/12 safe abstentions), 25.0% `entry_task`, **0 harmful false permissions**. Never emits actionable dates or permissions when `not judged` across summary, full, policy, and JSON outputs |
| **Repository Mapping** | Verified `code_url` subproject hierarchy (`links/2`) | Validated | Validated | `Organisation -> Subproject -> Repository -> Project` graph with rename aliases, `input_digest` cache validation, and constraint enforcement through repo and prerequisite selection |
| **Repository Mapping** | Unlinked project-to-repository guessing | Experimental (22.9% prosp) | Experimental (23.6% prosp) | Retrospective Top-1 48.2% (Top-5 66.1%), strict prospective 2024 to 2026 Top-1 23.6% (Top-5 35.1%, 0/656 confident). Stays `experimental`, isolated from verified counts |
| **Statistics** | Participation forecast, lifetime audit, and allocation audit | Validated | Validated (champions kept) | `radar-v2` (0.1557 Brier) beat 3 hierarchical Empirical-Bayes challengers (0.1575 to 0.1588). Issue lifetime survival rejected (0 longitudinal snapshots). Deterministic `allocation.py` had 0.000% regret vs 600-draw MC at 10.6x speed |
| **MCP and UX** | Accessible terminal UI and compact `<= 1,200`-token summaries | Validated | Validated | Wrapped `⟦data: ...⟧` spans preserve trust boundaries across line wraps. Token-budgeted summary keeps all 24 default `limit=3` profiles `<= 1,200` est. tokens (max 1,169 on `p19`) |
| **Evaluation** | 24-profile suite, competitor audit, dual-judge eval, and human kit | Missing | Validated | Frozen `profiles_24.json`, `COMPETITORS_2026_V03.md` (14 tools/workflows), 6-profile 4-arm dual-judge eval (`HEAD_TO_HEAD_V03.md`), and ready-to-distribute `docs/HUMAN_EVAL.md` |
