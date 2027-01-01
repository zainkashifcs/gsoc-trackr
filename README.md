# GSoC Trackr

**Find where to contribute, what to work on and how to get started.**

Discover personalised GSoC opportunities using historical participation data, live repository activity and verified contribution guidelines.

- **Zero runtime dependencies:** pure Python standard library (`>= 3.11`) backed by a local SQLite evidence store.
- **Cross-platform support:** runs on Linux, macOS, and Windows as a CLI, MCP server, and AI agent skill.
- **No API key required for basic recommendations:** match organisations, check contribution policies, and inspect open issues with no token, account, or config file.

In a blinded six-profile evaluation, AI agents using Trackr scored **3.87/4** compared with **3.28/4** without it, a **17.8%** improvement in average advice quality.
See the [full five-arm evaluation methodology](evaluations/v03-repair/head_to_head/HEAD_TO_HEAD_5ARM.md) and [historical results and limitations](docs/RESULTS.md). Every number links to a public page or a stored evidence record you can inspect with `gsoc-trackr evidence <id>`.

## 30-second quickstart

Requires Python 3.11 or newer. No API token, account, or config file is needed to start.

```bash
uvx --from git+https://github.com/zainkashifcs/gsoc-trackr gsoc-trackr recommend --interests "C++, HPC, systems"
```

Or install it once as a tool:

```bash
uv tool install git+https://github.com/zainkashifcs/gsoc-trackr
gsoc-trackr recommend --interests "Python, machine learning, scientific computing"
```

On the first run, Trackr downloads the official modern GSoC archive (2016 to 2026) in parallel without relying on the Wayback Machine, ranks organisations by participation probability and interest fit, reads top policy documents, and checks unassigned open issues. Warm runs finish in a few seconds. Pass `--full-history` to `gsoc-trackr update` if you also want best-effort 2009 to 2015 Melange records.

For deeper repository measurement (first-time contributor merge rates, maintainer response times, rapid-closure alerts, and issue comment claim verification), set a GitHub personal access token **with zero scopes**:

```bash
export GSOC_TRACKR_GITHUB_TOKEN="github_pat_..."
gsoc-trackr recommend --interests "Rust, compilers, systems" --deep
```

## Core commands

```bash
gsoc-trackr recommend --interests "TypeScript, web, education"                  # bounded standard checks (default, no token)
gsoc-trackr recommend --interests "C++, quant, HPC" --exclude-languages "java" --depth instant  # sub-second warm local ranking
gsoc-trackr recommend --interests "C++, HPC" --depth deep                       # opt-in GraphQL cohort and paged thread checks (--seconds 100)
gsoc-trackr whatif --interests "C++, quant, HPC" --add-language "rust" --drop-top  # counterfactual rank shifts
gsoc-trackr recommend --interests "Java, databases" -v                          # full prose instead of compact summary
gsoc-trackr org "CERN-HSF"                                                      # participation history, 2027 forecast, past projects
gsoc-trackr forecast "LLVM" "CERN-HSF" "Ste||ar group"                          # return probabilities with 80% intervals
gsoc-trackr repo TheHPXProject/hpx                                              # newcomer merge/answer rates and behavioural alerts
gsoc-trackr policy root-project/root                                            # quoted AI rules, contact windows, entry tasks
gsoc-trackr issues TheHPXProject/hpx                                            # open issues ranked by engineering substance
gsoc-trackr structure TheHPXProject/hpx --allow-clone --timeout 120             # opt-in bounded shallow clone for code-tree analysis
gsoc-trackr target "Ste||ar group" --repo TheHPXProject/hpx                     # track a target organisation
gsoc-trackr plan                                                                # hour split across targets with fallbacks
gsoc-trackr advice                                                              # keep, hedge, or switch based on fresh signals
gsoc-trackr evidence 123                                                        # inspect raw source, valid_at, and observed_at
```

Run `gsoc-trackr --help` for all 32 commands. Add `--json` on any command for machine-readable output without ANSI escapes, or `--no-color` for plain text. See [examples/choosing-an-organisation.md](examples/choosing-an-organisation.md) for a full worked run.

## Why Trackr instead of manual research

Manual GSoC research usually stalls on three traps: relying on GitHub's `author_association` field (which mutates after a contributor's first PR merges), missing buried AI bans or mentor-contact blackouts in wikis and PR templates, and starting work on issues someone already claimed in comments.

Trackr automates those checks against a single local database:

- Computes newcomer cohorts from earliest pull requests rather than `author_association`, verified against an independent program in 6 of 6 repositories.
- Quotes exact policy sentences with `#L` line permalinks, retrieval timestamps, and conflict markers, and tracks document changes via `ETag`, `Last-Modified`, and `SHA-256`.
- Distinguishes `[verified free]` issues (comments and linked PRs checked in `--deep` mode) from `[unverified]` unassigned REST issues in fast tokenless mode.
- Separates explicit policy document changes from inferred maintainer behavioural shifts (`closed_unmerged_24h` rapid-closure Fisher exact test and survival-adjusted answer/merge rate checks).

## Transparent benchmarks and limitations

Every benchmark rule was frozen in [benchmarks/PROTOCOL.md](benchmarks/PROTOCOL.md) before the first forecast ran. Losses and missed targets are reported alongside gains in [docs/RESULTS.md](docs/RESULTS.md).

<!-- table summary -->

| Question | Trackr | Compared with |
| --- | --- | --- |
| Does an agent give better advice with it? | **no**, 2.60 of 4 points | 3.22 without a tool, 3.25 and 3.15 with two other tools. One of two planned rounds, one of two judges, and an earlier version of Trackr |
| Will an organisation from last year come back? Target years 2022 to 2026 | Brier score 0.156, lower is better | 0.163 for the best simple rule, no measurable difference. Better than 2 of 8 methods taken from other tools, worse than none |
| Do somebody's interests lead to the right organisation? | among the first five in 60% | 37% for a search in the names and topics of organisations |
| Which themes will its projects have? | Brier score 0.099 | 0.104 for the best simple rule. Better in 9 of 9 years |
| Which repository did a past project work on? | first guess right in 47% | 37% for the best simple rule |
| Are newcomers' pull requests counted correctly? | yes in 6 of 6 repositories | an independent program |
| Does it notice within 30 days that a project changed its rules? | **missed** | one change known in advance |
| What do the rules say about AI and early contact? | 31 of 50 answers right | 14 for always saying "not stated" |

Data: [judging](benchmarks/results/agent-judging-2026-12-27T084525Z.json), [forecast](benchmarks/results/forecast-2026-12-26T052558Z.json), [claims](benchmarks/results/forecast-claims-2026-12-27T033201Z.json), [interests](benchmarks/results/interests-2026-12-27T161200Z.json), [themes](benchmarks/results/themes-2026-12-26T045220Z.json), [mapping](benchmarks/results/mapping-2026-12-27T040343Z.json), [repositories](benchmarks/results/repositories-2026-12-26T051409Z.json), [policy](benchmarks/results/policy-2026-12-26T053227Z.json)

<!-- end -->

### Separate post-benchmark evaluations (v0.2.0rc1 and v0.3.0rc1)

The frozen historical benchmarks in the table above stand unchanged. Separate evaluations keep real-world measurements, synthetic simulations, and small directional checks strictly distinct:

**Real-world measurements (`0.3.0rc1`)**
- **Hybrid retrieval and 24-profile deterministic benchmark (`evaluations/ir-v03/REPORT.md`, `evaluations/v03/BENCH_24_REPORT.md`)**: `hybrid_rrf` beat `v0.2` TF-IDF by +3.12% Top-5 on 2023 to 2024 design queries (`57.08%` vs `53.96%`) and held Top-5 parity (`59.34%` vs `59.53%`) with higher Top-1 (`35.50%` vs `35.08%`) on 2025 to 2026 exact archive topic tags. Across 24 frozen profiles (`limit = 3`, zero token), `v0.3` cut mean CLI wall time from `6.299 s` (`v0.2`) to **`3.313 s`** (`instant`) and **`3.379 s`** (`standard`), lowered mean summary tokens from `1,009.2` to `812.9` (`instant`) and `922.3` (`standard`, `24/24 <= 1,200`), passed `24/24` hard language exclusions (vs `23/24`), and abstained cleanly on the COBOL/ABAP negative control (`1/1` vs `0/1`).
- **Warm SQLite latency and cross-platform onboarding (`evaluations/perf-v03/REPORT.md`)**: in-process warm `instant` runs averaged **`0.188 s`** (max `0.242 s`, 32x faster than `v0.2.0rc1` at `5.99 s`), and bounded `standard` averaged **`1.263 s`**. On clean zero-dependency Linux (WSL 2 Ubuntu 24.04, Python 3.12, no token, no systemd), cold `recommend --depth standard` finished in `23.48 s` and warm `instant` over 9p finished in `4.24 s`.
- **Blind 12-organisation held-out policy evaluation v2 (`evaluations/v03/POLICY_V2_REPORT.md`)**: on 12 unseen organisations disjoint from all 26 earlier benchmark and v1 organisations, `policy-rules/9` reached **75.0% exact accuracy (45/60)** on AI policies (83.8% precision, 86.1% recall, 100% recall on `code` and `pull_request_text`, **0 harmful false permissions**), up from `68.8%` on the v1 held-out set but still below the 85% target. Experimental `early_contact` (`16.7%`, 6/12 safe abstentions) and `entry_task` (`25.0%`) produced 0 false permissions and never emit actionable permissions or dates when `not judged`.
- **Repository mapping v2 and statistical challenger audit (`evaluations/mapping-v03/REPORT.md`, `evaluations/stats-v03/REPORT.md`)**: comparable retrospective mapping reached 48.2% Top-1 (66.1% Top-5), while strict prospective 2024 to 2026 mapping reached 23.6% Top-1 (0/656 confident, stays `experimental`). All three statistical challengers were rejected in favour of simpler champions (`radar-v2` at `0.1557` Brier beat three Empirical-Bayes challengers, issue lifetime survival had 0 longitudinal snapshots, and deterministic `allocation.py` had `0.000%` regret vs Monte Carlo at 10.6x speed).
- **Speed against competitors (`evaluations/speed-2026-12/speed-2026-12-29T210343Z.json`)**: in an unattended 7-run benchmark across five non-GitHub operations on 29 December 2026 (two GitHub-token operations omitted), Trackr started in 38 ms (vs 314 ms warm for `git-into-gsoc` and 40 ms for `contrib-scout`), ran warm organisation lookups in 0.21 s, participation history in 0.22 s, and MCP tool discovery in 0.09 s.

**Blinded multi-arm evaluations (losses and wins reported together)**
- *Fresh five-arm held-out dual-judge evaluation (`evaluations/v03-repair/head_to_head/HEAD_TO_HEAD_5ARM.md`, benchmarked at commit `4ba8c95`, followed by security hardening through `ff4b728`)*: across 6 fresh disjoint profiles (`p02`, `p07`, `p08`, `p10`, `p17`, `p22`) on `gpt-6.2-sol` with equal 12-action research budgets, scored blind by two cross-provider Gemini judges (`gemini-4-neon` and `gemini-4-hydrogen`, 150 ratings, `kappa_w = 0.658`, `Agree_+-1 = 100.0%`, 0 harmful false permissions), repaired `v0.3` (`4ba8c95`) ranked first at **`3.867 / 4`** (`D2 Facts = 4.00`, `D3 Policy = 3.83`, `D4 Evidence = 4.00`), beating unaided AI (`3.283 / 4`, `+0.583`, 95% CI `[+0.167, +1.083]`, `5W-1T-0L`), pre-repair `v0.3` (`3.633 / 4`, `+0.233`), the `gsocorganizations.dev` / `git-into-gsoc` public discovery workflow (`3.583 / 4`, `+0.283`), and `v0.2` (`3.733 / 4`, `+0.133`), while trailing `v0.2` (`3.92`) on `D5 Actionability` (`3.67`). A focused regression check between `4ba8c95` and final hardened commit `ff4b728` confirmed `0/12` ranking or repository diffs and 1 conservative safety tightening (blocking a cross-subproject 1-hop `code: allowed` leak on `p02_numerical_computing` in favour of explicit uncertainty).
- *Earlier six-profile, four-arm dual-judge evaluation (`evaluations/v03/head_to_head/HEAD_TO_HEAD_V03.md`, pre-repair `0.3.0rc1`)*: preserved on record (`3.13 / 4` vs `3.40 / 4` unaided, `3.28 / 4` `v0.2`, `3.10 / 4` `git-into-gsoc` workflow, `D3 Policy = 2.00` before `standard`-mode automatic policy verification).
- *Four-profile single-judge check (`evaluations/eval-2026-12/REPORT.md`, `0.2.0rc1`)*: `gemini-4-carbon` aided by `0.2.0rc1` scored **3.40 / 4 vs 2.80 / 4 unaided** (4 of 4 profiles, judged by `gpt-6.3-astra`), while taking more time and producing longer prose.
- *Synthetic simulation vs real-world behavioural change detection (`evaluations/signals-2026-12/REPORT.md`)*: in 200 paired synthetic simulations, `closed_unmerged_24h` raised 30-day rejection-spike detection from 0% to 79.5% (1.5 newcomers/week) and 7.5% to 98.5% (3/week) with 0.0 to +1.5 pp null FPR change. On real repositories, LFortran's 2026-10-14 shift still had too few post-change PRs to alert within 30 days (watch fired at day 52), and 13 of 14 real repositories had 0 extra alerts (+1 on `opencv/opencv`).

See [docs/STATUS.md](docs/STATUS.md) for feature maturity, [docs/HUMAN_EVAL.md](docs/HUMAN_EVAL.md) for the real-student beta protocol, and [docs/COMPETITORS.md](docs/COMPETITORS.md) plus [evaluations/v03/COMPETITORS_2026_V03.md](evaluations/v03/COMPETITORS_2026_V03.md) for observed comparisons of existing tools.

## Agent and MCP integration

GSoC Trackr works directly in a terminal and as a local MCP server (`gsoc-trackr mcp`) or agent skill (`src/gsoc_trackr/data/skill/SKILL.md`).

```bash
gsoc-trackr install --dry-run        # preview skill installation paths
gsoc-trackr install --mcp            # register both skill and MCP server with detected local agents
gsoc-trackr uninstall                # remove only entries added by Trackr
```

MCP tool responses default to `detail: "summary"` and `format: "text"` to keep agent context compact. Pass `detail: "full"` or `format: "json"` when full evidence fields are needed.

## Safety and privacy

- **Read-only network client**: every HTTP method or GraphQL mutation that could write is rejected in code and verified by tests. Trackr cannot comment, open issues, or submit pull requests.
- **Strict TLS verification**: certificate and hostname verification (`CERT_REQUIRED`) stay enabled at all times. Environment CA bundles, optional `truststore`/`certifi`, system roots, and the macOS System Root Keychain are supported without disabling verification.
- **Token scoping and isolation**: your GitHub token is sent only to `api.github.com` and stripped from cached headers and error output. Create a fine-grained token with zero permissions.
- **Untrusted text fencing**: external text quoted from repositories or issues is stripped of ANSI escapes and carriage returns and fenced inside `⟦data: ...⟧` delimiters. Instructions aimed at AI agents inside repository files are flagged as findings and ignored.
- **Sandboxed local builds**: `gsoc-trackr build` and `reproduce` run repository code only inside an isolated Linux systemd sandbox with no network after checkout and no access to user files. On systems without Linux systemd or WSL 2, read-only discovery works normally and builds refuse to run unsandboxed.
- **No proposal writing**: Google prohibits AI-generated proposals in many organisations and expects applicants to write their own. Trackr asks planning questions and checks drafts against stated rules.

## What Trackr cannot tell you

Trackr does not estimate your personal acceptance probability. Google publishes programme-wide totals ([2026: 1,141 accepted out of 15,245 applicants](https://opensource.googleblog.com/2026/04/the-journey-begins-meet-the-2026-gsoc-contributors.html)), and a few organisations publish acceptance rates, but rejected proposals are private. Completed past project counts are not allocated seats for the coming year.

Full methodology and limits are documented in [docs/METHODS.md](docs/METHODS.md).

## Platform support and development

- **Tested end-to-end**: native Windows 11 (Python 3.13/3.14 via `uv`) and Linux (WSL 2 Ubuntu 24.04, Python 3.12, zero dependencies, no systemd).
- **macOS**: TLS Keychain lookup and read-only CLI paths are covered by mocked unit tests and the GitHub Actions `macos-latest` CI matrix.

```bash
uv run pytest
uv run ruff check .
uv run python tools/freeze.py check
```

Benchmark files are protected by SHA-256 hashes in `benchmarks/FREEZE.json` and `benchmarks/AMENDMENTS.md`.

## Licence

[MIT](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [docs/DATA.md](docs/DATA.md) for attribution and archive download terms (Google's archive is downloaded at runtime and not redistributed in this repository). GSoC Trackr is an independent open-source project and is not affiliated with or endorsed by Google.
