# Changes

## 0.3.0rc1, 2027-01-01 (release candidate)

### Hybrid retrieval, hard exclusions, diversity, and counterfactuals
- Added a zero-dependency hybrid retrieval engine (`src/gsoc_trackr/retrieval.py`) and one-hop technical ontology (`src/gsoc_trackr/data/ontology.json`) combining Okapi BM25, phrase and bigram matching, character n-gram fallback, Unicode normalization, and Reciprocal Rank Fusion. On 2023 to 2024 design queries (`evaluations/ir-v03/REPORT.md`), hybrid RRF beat `v0.2` TF-IDF by +3.12% Top-5 (`57.08%` vs `53.96%`, 95% CI `[+0.87%, +5.31%]`). On 2025 to 2026 held-out exact archive topic tags, it held Top-5 parity (`59.34%` vs `59.53%`) with higher Top-1 (`35.50%` vs `35.08%`), MRR, and NDCG@5.
- Extended contributor profiles and CLI/MCP commands with hard constraints (`--required-languages`, `--exclude-languages`, `--exclude-orgs` by slug or display name) and preferences (`--domains`, `--os-name`, `--hardware`, `--career-goal`, `--difficulty`), natural-language negation parsing, and enforcement across organisation ranking, repository selection, and displayed prerequisites.
- Added greedy MMR shortlist diversity, umbrella project-count damping, clean negative-control abstention (`no_strong_match`) when no archive organisation matches requested unknown languages or interests, post-sort 9-point match explanations (`explain_match()`), and the `whatif` CLI command (`gsoc_whatif` MCP tool) for counterfactual ranking shifts.

### SQLite speed, three research depths, and 6-state opportunities
- Added SQLite covering indexes, `reuse_archive_reads()`, and a digest-verified `match/4/` ranking cache using true read-only SQLite connections (`ResponseCache(read_only=True)`) without write locks or disk quarantine on read-only errors. In-process warm `instant` latency dropped from `5.99 s` (`v0.2.0rc1`) to **`0.188 s`** mean (max `0.242 s`, 32x faster), and bounded `standard` averaged **`1.263 s`** (`evaluations/perf-v03/REPORT.md`).
- Added three explicit research depths (`--depth instant`, `--depth standard`, `--depth deep`) with freshness metadata (`archive_observed_at`, `cached_only`).
- Upgraded opportunity classification to a 6-state availability model (`evidence_suggests_available`, `claimed`, `active_implementation`, `requires_confirmation`, `unavailable`, `unknown`), stale assignment detection (>90 days), duplicate/superseded detection, opportunity kinds, and paged deep comment threads (`complete_thread()`) preserved across subsequent cached reads.

### Policy intelligence v3, subproject mapping v2, and terminal safety
- Upgraded policy rules (`policy-rules/9`) with conditional-restriction handling, `classify_ai_mode()`, source-authority tiering, and strict disclosure-plus-condition guards so sentences such as `"allowed, with disclosure and prior authorization"` classify as `restricted` rather than `allowed`. On a fresh 12-organisation disjoint blind held-out key (`evaluations/v03/POLICY_V2_REPORT.md`), AI policies reached **75.0% exact accuracy (45/60)** with 83.8% precision, 86.1% recall (100% on `code` and `pull_request_text`), and **0 harmful false permissions**.
- Unified experimental `early_contact` (`not judged`) suppression across summary, full, `policy`, and JSON `next_step` outputs so unjudged dates never produce actionable mentor-contact instructions. Fixed mixed proposal policy handling in `proposals.py`.
- Added `links/2` `Organisation -> Subproject -> Repository -> Project` hierarchy, rename aliases, and `input_digest` cache validation. Retrospective unlinked mapping reached 48.2% Top-1 (66.1% Top-5), while strict prospective 2024 to 2026 mapping reached 23.6% Top-1 (0/656 confident) and stays `experimental` (`evaluations/mapping-v03/REPORT.md`).
- Preserved `⟦data: ...⟧` trust boundaries across wrapped terminal lines in `ui.py`, sanitized external organisation names in `whatif`, and added a token budget in summary rendering so all 24 default `limit=3` profiles stay `<= 1,200` estimated tokens.
- Audited statistical challengers (`evaluations/stats-v03/REPORT.md`) and kept simpler champions: `radar-v2` (0.1557 Brier) beat all three Empirical-Bayes Beta-Binomial challengers (0.1575 to 0.1588), issue lifetime survival was rejected for lack of longitudinal snapshots, and deterministic `allocation.py` had 0.000% regret against 600-draw Monte Carlo while running 10.6x faster.

### Evaluation and honest limitations
- Across 24 frozen profiles (`evaluations/v03/BENCH_24_REPORT.md`), `v0.3` beat `v0.2.0rc1 --fast` on CLI wall time (`3.313 s` instant / `3.379 s` standard vs `6.299 s`), token efficiency (`812.9` / `922.3` vs `1,009.2` tokens, `24/24 <= 1,200`), hard exclusions (`24/24` vs `23/24`), and negative-control abstention (`1/1` vs `0/1`).
- In a blinded 6-profile, 4-arm evaluation prior to the repair sprint (`evaluations/v03/head_to_head/HEAD_TO_HEAD_V03.md`), `v0.3` scored `3.13 / 4` vs `3.40 / 4` unaided (`D3 Policy = 2.00` vs `3.17`) because tokenless `standard` mode only checked 4 repo filenames and silently omitted unfound policies.

### Targeted recommendation-quality repair sprint (pre-release hardening)
- Upgraded `recommend --depth standard` to run anonymous, parallel, cached policy checks across top repository documents, `owner/.github`, the linked GSoC `ideas_url`, and deterministic verified-origin 1-hop links (excluding hidden HTML comments and non-document JSON responses), surfacing `Ideas:` links, applicability tags (`[GSoC page]`, `[org-wide]`, `[subproject]`, `[repo]`), severity-ordered policy quotes, and explicit uncertainty when no rule is found or a source times out.
- Upgraded `_fast_issues()` to scan open pull requests inside the same `per_page=40` GitHub REST response (zero extra API calls, ignoring fenced code blocks, HTML comments, and cross-repo links) so issues with conflicting open PRs are flagged `[WARN] (open PR #... references this issue)` instead of appearing free.
- Conducted systematic component ablations (`evaluations/v03-repair/DIAGNOSIS_AND_ABLATIONS.md`) across 2023 to 2024 design, 2025 to 2026 held-out, and 24 student profiles: demoted phrase bigram weight in `hybrid_rrf` from `0.65` to `0.08` (lifting 2025 to 2026 held-out retrieval to `35.87%` Top-1, `59.76%` Top-5, and `0.4623` MRR while cutting umbrella dominance) and lightened MMR from `0.85/0.15` to `0.93/0.07` (bumping ranking cache to `match/5/`).
- Upgraded policy rules to `policy-rules/10` with newcomer-contributor detection, tighter non-AI tool disclosure filters, prior-permission restriction handling, immediate zero-quota raw-file fallback on anonymous 403/429 rate limits, and strict quote-only suppression for experimental `early_contact` across all renderers and planning outputs (`0` harmful false permissions).
- Rebenchmarked once at commit `4ba8c95` on 6 completely fresh held-out profiles (`p02`, `p07`, `p08`, `p10`, `p17`, `p22`) across 5 arms on `gpt-6.2-sol` with equal 12-action budgets and dual cross-provider blind Gemini judges (`gemini-4-neon` and `gemini-4-hydrogen`, `kappa_w = 0.658`, `Agree_+-1 = 100.0%`, `0 / 60` false permissions, `evaluations/v03-repair/head_to_head/HEAD_TO_HEAD_5ARM.md`): repaired `v0.3` (`4ba8c95`) ranked first at **`3.867 / 4`** (`D2 Facts = 4.00`, `D3 Policy = 3.83`, `D4 Evidence = 4.00`), beating unaided AI (`3.283`, `+0.583`, 95% CI `[+0.167, +1.083]`, `5W-1T-0L`), pre-repair `v0.3` (`3.633`, `+0.233`, `5W-1T-0L`), the `gsocorganizations.dev` / `git-into-gsoc` public discovery workflow (`3.583`, `+0.283`, `5W-0T-1L`), and `v0.2` (`3.733`, `+0.133`, `3W-2T-1L`). Subsequent security hardening through `ff4b728` received an independent Codex (`gpt-6.3-astra`) **GO** sign-off and matched `4ba8c95` with `0/12` ranking/repository diffs plus 1 conservative cross-subproject 1-hop safety tightening on `p02_numerical_computing` (`evaluations/v03-repair/regression_4ba8c95_vs_final.json`).
- Remaining limitations stay documented plainly: blind AI policy accuracy on the 12-org v2 key (`75.0%` vs `85%` target), experimental `early_contact` (`16.7%`) and `entry_task` (`25.0%`), prospective unlinked repository mapping (`23.6%` vs `75%` target, kept `experimental`), and `D5 Actionability` (`3.67` vs `3.92` for `v0.2` on the fresh 5-arm benchmark). Ready-to-run human beta protocol is provided in `docs/HUMAN_EVAL.md`.

## 0.2.0rc1, 2026-12-31 (release candidate)

### Onboarding and cross-platform reliability
- Switched default `gsoc-trackr update` and automatic archive bootstrap to fetch the official modern Google GSoC API (2016 to 2026) in parallel without requiring the Wayback Machine, resolving macOS onboarding failures caused by Wayback TLS errors.
- Moved 2009 to 2015 Wayback Melange collection behind `--full-history` as best-effort with explicit partial-coverage warnings and resume support.
- Preserved strict TLS verification (`CERT_REQUIRED` and `check_hostname = True`) while adding support for `SSL_CERT_FILE`, `SSL_CERT_DIR`, `REQUESTS_CA_BUNDLE`, `CURL_CA_BUNDLE`, optional `truststore`/`certifi`, system CA bundles, and macOS `SystemRootCertificates.keychain` via `/usr/bin/security`. TLS failures fail fast with actionable diagnostics.
- Added automatic quarantine (with PID and random suffix plus WAL/SHM sidecar handling) and recovery for corrupted SQLite cache or evidence files, and closed `http-cache.sqlite` on `Trackr.close()`.

### First-use UX, terminal UI, and MCP efficiency
- Added inline flags (`--interests`, `--languages`, `--experience`, `--hours`, `--hours-now`, `--size`, `--country`, `--uses-ai`, `--fast`, `--deep`) to `recommend` and `match`, with automatic archive bootstrap and fast tokenless mode by default on inline quickstarts (`--deep` is explicitly opt-in with bounded `--seconds`).
- Made uncached repository cloning in `structure` and `gaps` explicitly opt-in (`--allow-clone`), bounded execution to `--timeout 120` seconds by default (down from 900s), and added progress messages for clone and analysis stages.
- Distinguished `[verified free]` issues (deep comment-thread and linked-PR verification) from `[unverified]` unassigned REST issues in fast tokenless mode.
- Added a zero-dependency accessible terminal renderer (`ui.py`) respecting `NO_COLOR`, `CLICOLOR=0`, `TERM=dumb`, `--no-color`, Windows VT detection, non-colour status badges, width-aware tables, and strict `⟦data: ...⟧` boundary fencing against ANSI, carriage-return, badge, and OSC-8 spoofing.
- Defaulted human and MCP renderers to progressive `detail="summary"` (with `-v`/`--verbose` or `detail="full"` for complete text), reducing mean `recommend` output on the 8 saved repaired-baseline captures by 66.6% characters and 65.4% estimated tokens.
- Cached word stemming and single-pass TF-IDF corpus building in `text.py` and `strategy/matching.py`, cutting local `ranked()` time on Windows from 19.6 s to 5.1 s.

### Policy intelligence, freshness, signals, and mapping
- Upgraded policy rules (`policy-rules/8`) with `ai_learning`, `optional` disclosure, `uncertain` abstention, conflicting-evidence records, commit-SHA line permalinks (`#L`), retrieval timestamps, and PR-template comment quote preservation.
- Prevented experimental `early_contact` classifications from emitting actionable permission labels (`allowed`/`optional`/`recommended` downgrade to `not judged` with explicit uncertainty), and prioritised exact verbatim quotations and authoritative permalinks in both summary and full output.
- Added explicit document change detection using `ETag`, `Last-Modified`, and `body_sha256` with conditional HTTP requests and incremental re-parsing.
- Added a one-sided Fisher exact rapid-closure detector (`closed_unmerged_24h`, `alert` and `watch`, `kind="inferred_behavioural"`) kept strictly separate from explicit document changes. In 200 paired synthetic simulations, 30-day rejection-spike detection rose from 0% to 79.5% (1.5 newcomers/week) and 7.5% to 98.5% (3/week) with +0.0 to +1.5 pp null FPR change. On real repositories, the historical LFortran 2026-10-14 shift still had too few post-change PRs to alert within 30 days (watch fired at day 52), and 13 of 14 real repositories had 0 extra alerts (+1 on `opencv/opencv`).
- Added held-out Laplace probability calibration to unlinked repository mapping (`repo/mapping.py`) and demoted unlinked guesses to `experimental`, strictly separate from verified `code_url` counts.

### Packaging, CI, and documentation
- Added PyPI classifiers and project URLs in `pyproject.toml` (still zero runtime dependencies), GitHub Actions CI matrix across Linux, macOS, and Windows (Python 3.11 to 3.14), an authentic terminal demo GIF (`assets/demo.gif`), and a redesigned `README.md`.

### Upgrade and migration notes from 0.1.0rc1
- Existing SQLite caches migrate automatically to add the `body_sha256` column.
- `recommend` now runs without a profile file or GitHub token when `--interests` is passed; existing `profile.toml` files and `GSOC_TRACKR_GITHUB_TOKEN` continue to work unchanged.
- `policy` readings from older rule versions (`policy-rules/7` and earlier) re-parse automatically on the next check.

### Honest limitations preserved
- The original frozen agent benchmark loss (**2.60/4 with Trackr vs 3.22/4 without a tool**) remains recorded in [docs/RESULTS.md](docs/RESULTS.md).
- Participation forecasts show no measurable Brier improvement over the best two-feature logistic baseline on returning organisations.
- Strict prospective zero-leakage repository mapping reached 22.9% top-1 accuracy (below the 75% target) and stays `experimental`.
- Blind held-out policy classification across 16 disjoint organisations reached 68.8% exact AI accuracy (55/80) with 94.7% detection precision and 0/80 harmful false permissions (below the 85% target). Early mentor contact reached 37.5% (6/16, 5 false permissions before the safety guard) and now never emits actionable permission (`not judged`, `experimental`). Read the quoted sentence and permalink directly.
- In a small post-repair directional evaluation (4 student profiles answered by `gemini-4-carbon`, scored blind by GPT Codex `gpt-6.3-astra`), Trackr-aided answers scored 3.40/4 vs 2.80/4 unaided (4 wins, 0 losses, +1.75 support, +1.00 correctness, -0.25 relevance), while taking more time and producing longer prose. Four profiles with one judge is directional only and does not replace the frozen 12-task Claude benchmark (2.60 vs 3.22).
- Physical macOS hardware execution has not yet been performed from this Windows workstation.

## 0.1.0rc1, 2026-12-27 (GitHub prerelease)

The first public prerelease. Forecasts which organisations take part in GSoC, measures how repositories treat newcomers, quotes their rules on AI and contact, finds free issues, and plans the way to a proposal. Runs as a CLI, an MCP server, and an agent skill.

Read this before relying on 0.1.0rc1:

- Agents gave **worse** advice with an earlier version than without a tool, in one of two planned rounds and with one of two judges ([results](docs/RESULTS.md#do-agents-give-better-advice-with-it)).
- In a [separate test](docs/RESULTS.md#the-repaired-version-measured-separately) of `recommend` for eight invented people, the repaired version answered faster than the earlier one and offered only issues that were free, while answers were 87% longer.
- Forecasts are not measurably better than the best simple rule.
- Labels on AI rules were right in 31 of 50 cases. Read the quoted sentence.
- Speed was not compared with other tools in 0.1.0rc1.
- Gives no personal acceptance probability.
