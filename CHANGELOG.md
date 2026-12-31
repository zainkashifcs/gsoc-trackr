# Changes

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
