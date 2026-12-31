# GSoC Trackr — Flagship Sprint State (`0.2.0rc1`)

Updated: `2026-12-31T13:55Z` | Rollback tag: `baseline/v0.1.0rc1` (`e59ef06`) | Exclusive models used: GPT Codex (`gpt-6.3-astra`, `gpt-6.2-sol`) and Gemini (`gemini-4-neon`, `gemini-4-carbon`) — zero Anthropic/Claude models invoked.

| Phase | Status | Key Artifacts & Verified Evidence |
| --- | --- | --- |
| A — Baseline | DONE | Tag `baseline/v0.1.0rc1` (`e59ef06`), Dec 29 speed run archived in `evaluations/speed-2026-12/speed-2026-12-29T210343Z.json` |
| B — Onboarding & TLS (P0) | DONE | Commit `ddee87d`: strict OS/Keychain/env/certifi/truststore TLS, modern-first 2016–2026 archive default, `--full-history` Wayback best-effort, SQLite quarantine. Tested on native Windows 11 & WSL 2 Ubuntu 24.04 (no systemd); physical macOS hardware not natively executed |
| C — Fast First-Use UX | DONE | Commits `8580e28`, `b38b91b`: zero-token `recommend --interests`, auto-bootstrap, auto-language inference. Clean WSL 2: 11.28s cold / 2.47s warm; Native Windows 8 profiles: 15.85s cold / 5.99s warm mean (all <15s) |
| D — Policy Intelligence | DONE (missed 85% target) | Commit `2d3ff55`, `b38b91b`: `policy-rules/8`, `ai_learning`, `optional` disclosure, `uncertain`, commit-pinned `#L` permalinks. 16-org blind held-out (`evaluations/heldout-2026-12/REPORT.md`): 68.8% AI exact accuracy (55/80), 94.7% precision, 76.6% recall, 0/80 harmful false permissions; `early_contact` 37.5% (5 false perms, kept `experimental`) |
| E — Freshness & Behavioural Signals | DONE | Commits `2d3ff55`, `7bc4358`, `b38b91b`: ETag/Last-Modified/SHA-256 doc tracking + `closed_unmerged_24h` Fisher exact test (`alert`/`watch`, `inferred_behavioural`). Synthetic rejection-spike <=30d detection: 0%->79.5% (1.5/wk), 7.5%->98.5% (3/wk), 38.5%->100% (6/wk), +0.0 to +1.5pp null FPR (`evaluations/signals-2026-12/REPORT.md`) |
| F — Repository Mapping | DONE (demoted to experimental) | Commit `7bc4358`: held-out Laplace calibration; retrospective 47.8% top-1 (80.2% on confident 37.1%), strict prospective 22.9% top-1 (0/656 confident). Unlinked guessing demoted to `experimental` (`evaluations/mapping-2026-12/REPORT.md`) |
| G — Recommendation Quality | DONE | Commits `8580e28`, `b38b91b`: 6-question cards, `[verified free]` vs `[unverified]`, zero C++ default bias verified across 8 diverse profiles (`evaluations/eval-2026-12/profiles_result.json`) |
| H — MCP & Context Efficiency | DONE | Commit `80b32b6`: progressive `detail="summary"` cuts mean `recommend` output from 8,264 chars (3,118 tok) -> 2,758 chars (1,079 tok) = -66.6% chars / -65.4% tokens (`evaluations/mcp-2026-12/REPORT.md`) |
| I — Terminal UI System | DONE | Commits `80b32b6`, `b38b91b`: zero-dependency `ui.py`, `NO_COLOR`/`--no-color`/`--json`, Windows VT detection, `⟦data: ...⟧` anti-spoofing boundary |
| J — Independent Evaluation | DONE | 8-profile evaluation + 4-profile blinded Gemini arms vs GPT Codex (`gpt-6.3-astra`) judge: Trackr **3.40/4 vs 2.80/4 unaided** (4–0 wins, +1.75 support, +1.00 correctness; `evaluations/eval-2026-12/REPORT.md`) |
| K — Reliability & Security Audit | DONE | Independent Gemini security/UX review addressed and committed at `b38b91b` with 11 regression tests (`tests/test_review_regressions.py`) |
| L — Packaging, CI & Distribution | DONE | `0.2.0rc1` PyPI metadata (`dependencies = []`), `uv build` wheel+sdist verified, `.github/workflows/ci.yml`, isolated `install --dry-run --mcp` verified |
| M — Docs, Demo & Release Prep | DONE | Redesigned `README.md`, live `assets/demo.gif` (13.91s, 376 KB), `docs/RESULTS.md`, `docs/METHODS.md`, `docs/STATUS.md`, `CHANGELOG.md`, `benchmarks/AMENDMENTS.md` (note 16, `freeze.py check` exit 0), clean trial public export |
