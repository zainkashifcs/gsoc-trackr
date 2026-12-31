# Status

Updated 2026-12-31 for `0.2.0rc1`. One row per requirement.

- **validated**: works, is tested, and a benchmark or a real run in this repository backs it
- **partial**: works and is tested on invented data or in some live checks, or a measurement showed a weakness
- **experimental**: works in simple cases or missed its accuracy target
- **not done**

What was measured is in [RESULTS.md](RESULTS.md). Trackr is not better than every other tool, and nothing here says so.

## Gates and sprint phases

| Gate / Phase | State | Summary |
|---|---|---|
| G1 competitors, protocol, store | done | Reviewed by a Gemini model, 21 findings repaired, frozen |
| G2 backtest, 2027 forecasts, newcomer measures | done | One original loss stands: the LFortran change was missed |
| G3 clean install, first head-to-head | done | Original agent benchmark loss: 2.60/4 vs 3.22/4 without tools |
| G4 sandbox, build, bug, strategy | done | Repaired after the head-to-head and two cross-provider reviews |
| G5 final review, clean re-run, docs | done | Unattended speed test finished 29 December (5 non-GitHub operations); second Claude round and Google judge on original benchmark remain open |
| Sprint Phases B–C (onboarding, TLS, fast UX) | done | Modern-first 2016–2026 archive, strict OS/Keychain TLS, zero-token fast `recommend --interests`, WSL Linux 11.28s cold / 2.47s warm |
| Sprint Phases D–E (policy v2, freshness, signals) | partial | ETag/Last-Modified/SHA-256 tracking and rapid-closure Fisher exact test validated; blind held-out policy accuracy below 85% target |
| Sprint Phase F (repository mapping) | partial | Held-out calibration added; strict prospective mapping reached 22.9% top-1 and is demoted to `experimental` |
| Sprint Phases G–I (recommendations, MCP, UI) | done | Zero-dependency accessible terminal UI, `⟦data: ...⟧` boundary isolation, 66.6% char / 65.4% token reduction |
| Sprint Phases J–M (eval, reliability, packaging, docs) | done | 8-profile evaluation (5.99s warm mean), 16/16 blind held-out policy evaluation, 4-profile blinded Gemini vs Trackr head-to-head judged by Codex `gpt-6.3-astra` (3.40/4 vs 2.80/4, 4-0), independent Gemini review fixes (`b38b91b`), CI workflow, wheel/sdist, live demo GIF, and redesigned README |

## Predictive intelligence

| Requirement | State | Proof |
|---|---|---|
| Participation probabilities with ranges | validated | `forecast/models.py`. Backtest on 2017 to 2026. On last year's organisations not measurably better than the best simple rule. Calibrated to observed return shares. 2027 forecasts frozen |
| No leakage across time | validated | The four leakage tests of protocol section 3 in `tests/test_asof.py` and `tests/test_forecast.py` |
| Comparison with baselines and tools | validated | Four baselines and eight methods from six tools, `benchmarks/run_forecast.py`, `benchmarks/claims_forecast.py` |
| Theme forecast | validated | `forecast/themes.py`. Better than both baselines in 9 of 9 years. From archived projects only |
| What an organisation says about the coming year | partial | `sources/coming.py`. Quotes organisation pages for next year without altering forecast probabilities |
| Changing participation signals | partial | `repo/signals.py`. Added `closed_unmerged_24h` Fisher exact test (`alert` / `watch`, `kind = "inferred_behavioural"`). Synthetic 30-day rejection-spike detection jumped 0% to 79.5% (1.5/wk) and 7.5% to 98.5% (3/wk) with +0.0% to +1.5% null FPR change (`evaluations/signals-2026-12/REPORT.md`). LFortran historical miss reproduced (too few post-change PRs before day 52) |

## Deep engineering

| Requirement | State | Proof |
|---|---|---|
| Source-level analysis, architecture, dependencies, prerequisites | partial | `engineering/analysis.py`, `engineering/prerequisites.py`, run on six real projects |
| Isolated builds | validated | `engineering/sandbox.py`, `tests/test_sandbox.py`. Real builds: itsdangerous 297 tests, fmt 22, memchr 166, pflag 1 package, commons-csv 1,755, chalk 59. Read-only discovery runs without systemd |
| Reproducing a reported bug | validated | `aboutcode-org/license-expression` issue 144, commit 2efada2: 203 tests pass, bug reproduced twice offline |
| Feasibility backed by test results | partial | `services/building.py`, `tests/test_decisions.py` |
| Work beyond beginner labels | partial | `gaps` and `issues` commands |
| Competition heatmap and review capacity | partial | `repo/capacity.py`, `heatmap` command |
| Repositories behind an umbrella organisation (verified links) | validated | `services/subprojects.py` counts verified `code_url` links separately from guesses |
| Unlinked project-to-repository mapping | experimental | `repo/mapping.py`. Comparable retrospective: 47.8% top-1 (80.2% on confident 37.1%). Strict prospective zero-leakage: 22.9% top-1 (0/656 marked confident). Demoted to `experimental` (`evaluations/mapping-2026-12/REPORT.md`) |

## Newcomers and rules

| Requirement | State | Proof |
|---|---|---|
| Newcomer groups from first pull requests | validated | `repo/newcomers.py`. Exact agreement with independent program in 6 of 6 repositories |
| Busy repositories in minutes | validated | `repo/window.py`. Exact agreement in 11 of 12 repositories (1/298 difference in twelfth, repaired in note 7) |
| Explicit document freshness and change detection | validated | `net/client.py`, `net/cache.py`, `repo/policy_sources.py`. ETag, Last-Modified, SHA-256 conditional revalidation and incremental re-parsing (`tests/test_policy_v2.py`) |
| Rules on AI use | partial | `repo/policy.py` (`policy-rules/8`). Adds `ai_learning`, `optional` disclosure, `uncertain` abstention, `#L` commit-pinned permalinks, conflicts. Blind held-out evaluation across 16 disjoint orgs (`evaluations/heldout-2026-12/REPORT.md`): 68.8% exact accuracy (55/80), 94.7% rule-detection precision, 76.6% recall, 0/80 harmful false permissions (below 85% target; read the quoted sentence) |
| Rules on early contact | experimental | Never emits actionable permission (`not judged` when evidence is permissive or uncertain); prioritises exact quotations and authoritative `#L` permalinks. Pre-guard blind held-out evaluation across 16 disjoint orgs showed 37.5% exact accuracy (6/16) with 5 false permissions |

## Strategy

| Requirement | State | Proof |
|---|---|---|
| Personal recommendation (fast tokenless + deep) | partial | `services/matching.py`. Works zero-token via `--interests` with automatic modern archive bootstrap; tested across 8 diverse contributor profiles (`evaluations/eval-2026-12/profiles_result.json`). Compact `summary` rendering cuts output by 66.6% chars / 65.4% tokens (`evaluations/mcp-2026-12/REPORT.md`). Original agent benchmark loss (2.60/4 vs 3.22/4) remains on record |
| Time allocation over targets | partial | `strategy/allocation.py`, checked against brute force. Assumed curve labelled clearly |
| Pathways and learning roadmap | partial | `strategy/pathway.py`. Quotes AI rules, contact windows, entry tasks, and proposal templates |
| Switching advice | partial | `strategy/switching.py`. Separates explicit policy changes from inferred behavioural signals |
| Portfolio and progress | partial | `services/portfolio.py` |
| Stipend, size and time | partial | `strategy/workload.py`, from Google's published stipends and dates |
| Proposal help within the rules | partial | `strategy/proposal.py`. Asks questions and checks drafts, never writes proposal text |

## Infrastructure and cross-platform reliability

| Requirement | State | Proof |
|---|---|---|
| Local SQLite store with provenance, times and confidence | validated | `store/`, `tests/test_store.py`, `tests/test_asof.py`. Automatic corrupt DB quarantine with WAL/SHM sidecar handling |
| Strict TLS and resilient onboarding | validated | `net/client.py`, `sources/archive.py`, `tests/test_onboarding.py`, `tests/test_reliability.py`. Modern-first 2016–2026 parallel fetch; `--full-history` Wayback best-effort; OS/Keychain/env/certifi/truststore roots without disabling TLS verification |
| Zero-dependency accessible terminal UI | validated | `src/gsoc_trackr/ui.py`, `tests/test_ui.py`, `tests/test_review_regressions.py`. `NO_COLOR`, `--no-color`, `--json`, Windows VT detection, `⟦data: ...⟧` anti-spoofing isolation |
| GitHub | validated | `repo/` |
| GitLab | partial | Merge requests, members, and rules in `repo/gitlab.py`. Issues listed, not ranked |
| Gerrit, Jira, Discourse, mailing lists | experimental | `sources/trackers.py`. Lists open work and threads |
| Official pages | validated | `sources/programme.py`: dates, stipends, two-proposal limit, and contact-before-PR guidance |

## Distribution and platform verification

| Requirement | State | Proof |
|---|---|---|
| CLI and packaging | validated | 31 commands, zero runtime dependencies, `uv build` wheel + sdist verified (`0.2.0rc1`), GitHub Actions CI matrix (Linux/macOS/Windows, Python 3.11–3.14) |
| Native Windows 11 | validated | Full pytest suite + live onboarding + wheel build + isolated installer dry-run |
| Linux (WSL 2 Ubuntu 24.04, no systemd) | validated | Clean zero-dependency end-to-end onboarding: 11.28s cold, 2.47s warm |
| macOS (physical hardware) | partial | TLS Keychain lookup and read-only paths verified via mocked unit tests and GitHub Actions `macos-latest` CI config; **not yet executed on physical macOS hardware** |
| MCP server and skill | validated | `mcp/server.py`, `data/skill/SKILL.md`. Compact `summary` default (`format="text"` or `"json"`), verified 65.4% token reduction (`evaluations/mcp-2026-12/REPORT.md`) |
| Installer | validated | `installer.py`, `tests/test_installer.py`. Isolated dry-run verified without touching user configs |
| Gemini CLI | partial | Skill folder follows Gemini CLI conventions; not natively invoked on this machine |
| Documentation, demo and licence | validated | Redesigned `README.md`, authentic `assets/demo.gif`, `docs/METHODS.md`, `docs/RESULTS.md`, `LICENSE` (MIT), `docs/DATA.md` |

## Competition

| Requirement | State | Proof |
|---|---|---|
| Install and evaluate tools | validated | 22 tools, `benchmarks/competitors/audits/` |
| Feature matrix from observation | validated | `docs/COMPETITORS.md` marks each cell observed, documented only, or absent |
| Head-to-head benchmarks | partial | Forecasts, themes, newcomers, mapping, rules, and 5 non-GitHub speed operations complete (`speed-2026-12-29T210343Z.json`). Original agent benchmark: 1/2 rounds and 1/2 judges (loss preserved). Post-repair Gemini head-to-head completing separately |
| Founding dataset kept and checked | partial | `tools/import_founding.py`. Newcomer numbers re-derived for 14 of 15 repositories |

## Known limits

- The archive lists accepted organisations and passed projects only. Trackr gives no personal acceptance probability.
- A repository with thousands of pull requests a week, such as `llvm/llvm-project`, is read for recent weeks only unless `--label` or `--at-most` is supplied.
- Builds of very large repositories (LLVM, ROOT, OpenVINO) were not attempted.
- Sandboxed local builds (`build`, `reproduce`) require Linux with systemd or WSL 2 on Windows; read-only discovery works everywhere without systemd.
- Physical macOS hardware execution has not yet been performed from this Windows workstation.
