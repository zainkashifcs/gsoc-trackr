# GSoC Trackr v0.3 — Master Engineering Plan

Created: `2026-12-31` | Baseline tag: `baseline/v0.2.0rc1` (`49717bc`, public prerelease `v0.2.0rc1` at `a61ade4`, 6/6 native CI green)
Exclusive model families: GPT Codex (`gpt-6.3-astra`, `gpt-6.2-sol`) and Gemini (`gemini-4-neon`, `gemini-4-carbon`). Zero Anthropic/Claude usage.

## Mission and Core Product Question

Earn measurable, reproducible superiority in helping students find relevant, actionable, policy-verified GSoC opportunities faster and more accurately than manual research, competing tools, and unaided frontier assistants. Evolution of `v0.2.0rc1`, preserving all frozen benchmarks, 2027 forecasts, and negative historical results.

## Architecture & Workstream Allocation (Zero-Overlap Parallel Execution)

| Workstream | Owner Model | Isolation | Scope & Owned Files | Acceptance Gate |
| --- | --- | --- | --- | --- |
| **W1-IR (Phase B + J)** | Codex (`gpt-6.3-astra`) | `worktree` | `data/ontology.json`, `retrieval.py`, `strategy/profile.py`, `strategy/matching.py`, `evaluations/ir-v03/` | Beat v0.2.0rc1 TF-IDF champion (60% top-5) on held-out 2025-2026 projects; hard exclusions never overridden; MMR diversity; 9-point explanation + counterfactuals |
| **W1-PerfData (Phase C + G + H)** | Codex (`gpt-6.3-astra`) | `worktree` | `store/*`, `repo/opportunities.py`, `repo/thread.py`, `services/matching.py`, `services/catalogue.py`, `evaluations/perf-v03/` | Warm `--depth instant` <5s (target <1s), `--depth standard` <20s, `--depth deep` explicit opt-in; 6-state opportunity availability; zero runtime deps |
| **W1-PolicyMap (Phase D + E + F)** | Gemini (`gemini-4-neon`) | `worktree` | `repo/policy.py`, `repo/policy_sources.py`, `repo/mapping.py`, `services/subprojects.py`, `evaluations/stats-v03/`, `evaluations/mapping-v03/` | `policy-rules/9` improves AI exact accuracy without touching held-out keys, 0 harmful false permissions, `early_contact` stays `not judged`; mapping selective accuracy + experimental gating; statistical challenger audit |
| **W1-Research (Phase L + M + Human)** | Gemini (`gemini-4-carbon`) | `shared` | `evaluations/v03/COMPETITORS_2026_V03.md`, `evaluations/v03/policy_heldout_v2_key.json`, `evaluations/v03/profiles_24.json`, `docs/HUMAN_EVAL.md` | Live-verified competitor matrix; fresh 12-org disjoint policy ground-truth key; frozen 24-profile benchmark suite; ready-to-run student beta protocol |
| **W2-Integration + UX/MCP (Phase I + K)** | Coordinator + Codex | `master` | Merge W1 branches, wire `render.py`/`render_strategy.py`/`mcp/server.py`/`cli/main.py`/`SKILL.md`, compact <=1,200 token responses | Zero regressions across full pytest suite + ruff + freeze check |
| **W3-Flagship Benchmark + Adversarial QA (Phase M + N + O)** | Codex + Gemini | `shared` | Frozen 24-profile deterministic eval + blinded multi-arm cross-provider eval (Unaided vs v0.2.0rc1 vs v0.3 vs competitor) + adversarial QA + fresh policy blind eval + v0.3 RC export & docs | 0 critical defects, honest GO / CONDITIONAL GO / HOLD verdict, PyPI/GitHub held pending approval |

## Verified Baseline Reference (`baseline/v0.2.0rc1`)

- Organisation matching (held-out 2025-2026, n=2,152): **60%** top-5 vs **37%** topic search.
- Original frozen agent benchmark (Claude Sonnet 5.5, 12 tasks, 1 judge): **2.60/4 vs 3.22/4 unaided** (*preserved verbatim*).
- Four-profile directional check (`gemini-4-carbon` arms, `gpt-6.3-astra` judge): **3.40/4 vs 2.80/4 unaided** (+1.75 support, +1.00 correctness, **-0.25 relevance**).
- MCP/CLI summary compression (8 saved captures): **8,264 -> 2,758 chars** (-66.6%), **3,118 -> 1,079 est. tokens** (-65.4%).
- Warm fast recommendation (8 profiles, Windows): **5.99s mean** (WSL 2 Linux: 11.28s cold / 2.47s warm).
- Blind 16-org policy evaluation (`policy-rules/8`): **68.8% (55/80)** AI exact accuracy, **0/80** harmful false permissions; `early_contact` 37.5% (now gated to `not judged`).
- Repository mapping: **47.8%** retrospective top-1 (**80.2%** on confident 37.1%), **22.9%** strict prospective top-1 (demoted to `experimental`).
- Participation forecast (2022-2026): **0.156** Brier vs **0.163** best simple baseline (no measurable edge on incumbents).
- CI matrix (`v0.2.0rc1`, run `53022212252`): **6/6 passed** (`macos-latest`, `windows-latest`, `ubuntu-latest` x Python 3.11, 3.13).
