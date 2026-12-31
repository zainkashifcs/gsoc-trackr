<img src="assets/icon.svg" width="64" height="64" alt="GSoC Trackr icon">

# GSoC Trackr

Find a suitable Google Summer of Code organisation, verify its AI and mentor contact rules, and pick an open issue worth working on without spending a weekend scraping tabs.

GSoC Trackr is a zero-dependency Python CLI, MCP server, and agent skill backed by a local SQLite evidence store. Every number links to a public page or a stored evidence record you can inspect with `gsoc-trackr evidence <id>`.

![GSoC Trackr terminal demo](assets/demo.gif)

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
gsoc-trackr recommend --interests "TypeScript, web, education"   # fast default (no token needed)
gsoc-trackr recommend --interests "C++, HPC" --deep              # opt-in GraphQL cohort and claim checks (--seconds 100)
gsoc-trackr recommend --interests "Java, databases" -v           # full prose instead of compact summary
gsoc-trackr org "CERN-HSF"                                       # participation history, 2027 forecast, past projects
gsoc-trackr forecast "LLVM" "CERN-HSF" "Ste||ar group"           # return probabilities with 80% intervals
gsoc-trackr repo TheHPXProject/hpx                               # newcomer merge/answer rates and behavioural alerts
gsoc-trackr policy root-project/root                             # quoted AI rules, contact windows, entry tasks
gsoc-trackr issues TheHPXProject/hpx                             # open issues ranked by engineering substance
gsoc-trackr structure TheHPXProject/hpx --allow-clone --timeout 120  # opt-in bounded shallow clone for code-tree analysis
gsoc-trackr target "Ste||ar group" --repo TheHPXProject/hpx      # track a target organisation
gsoc-trackr plan                                                 # hour split across targets with fallbacks
gsoc-trackr advice                                               # keep, hedge, or switch based on fresh signals
gsoc-trackr evidence 123                                         # inspect raw source, valid_at, and observed_at
```

Run `gsoc-trackr --help` for all 31 commands. Add `--json` on any command for machine-readable output without ANSI escapes, or `--no-color` for plain text. See [examples/choosing-an-organisation.md](examples/choosing-an-organisation.md) for a full worked run.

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

### Separate post-benchmark evaluations (v0.2.0rc1)

The frozen historical benchmarks in the table above stand unchanged. Separate evaluations for `0.2.0rc1` keep real-world measurements, synthetic simulations, and small directional checks strictly distinct:

**Real-world measurements**
- **Context efficiency (`evaluations/mcp-2026-12/REPORT.md`)**: measured offline on the 8 saved repaired-baseline `recommend` captures, progressive `summary` rendering reduced mean output from 8,264 characters (3,118 estimated tokens) to 2,758 characters (1,079 estimated tokens), a 66.6% character reduction and 65.4% token reduction while preserving organisation names, policy bans, and URLs.
- **Cold and warm onboarding (`evaluations/eval-2026-12/profiles_result.json`)**: clean zero-dependency Linux (WSL 2 Ubuntu 24.04) first-use onboarding finished in 11.28 s cold and 2.47 s warm without a token or systemd. Across 8 diverse contributor profiles on native Windows 11, cold modern archive bootstrap took 15.85 s and warm `recommend --fast` averaged **5.99 s** (range 4.24 s to 10.22 s).
- **Speed against competitors (`evaluations/speed-2026-12/speed-2026-12-29T210343Z.json`)**: in an unattended 7-run benchmark across five non-GitHub operations on 29 December 2026 (two GitHub-token operations omitted), Trackr started in 38 ms (vs 314 ms warm for `git-into-gsoc` and 40 ms for `contrib-scout`), ran warm organisation lookups in 0.21 s, participation history in 0.22 s, and MCP tool discovery in 0.09 s.
- **Blind 16-organisation held-out policy evaluation (`evaluations/heldout-2026-12/REPORT.md`)**: AI policies reached 68.8% exact accuracy (55/80) with 94.7% detection precision and 0 harmful false permissions (below the 85% target). Early mentor contact reached 37.5% (6/16) with 5 false permissions before the safety guard was added. Early contact now never emits an actionable permission label (`not judged`), prioritising exact quotations and authoritative permalinks.
- **Repository mapping (`evaluations/mapping-2026-12/REPORT.md`)**: comparable retrospective mapping reached 47.8% top-1 (80.2% on the confident 37.1% subset), while strict prospective zero-leakage mapping on 656 projects (2024 to 2026) reached 22.9% top-1 with 0 of 656 marked confident (below the 75% target). Unlinked repository guesses are demoted to `experimental` and kept separate from verified `code_url` counts.
- **Participation forecasts (`benchmarks/results/`)**: backtested on 2022 to 2026 with no measurable edge over the best two-feature logistic baseline on returning organisations. Frozen 2027 forecasts will be scored when Google publishes the 2027 list on 18 February 2027.

**Synthetic simulation vs real-world behavioural change detection (`evaluations/signals-2026-12/REPORT.md`)**
- *Synthetic simulation (200 paired runs)*: adding the one-sided Fisher exact test for 24-hour unmerged closures (`closed_unmerged_24h`) raised 30-day detection of simulated rejection spikes from 0% to 79.5% at 1.5 newcomers/week and 7.5% to 98.5% at 3 newcomers/week, with null false-positive change between 0.0 and +1.5 percentage points.
- *Real-world check*: the historical LFortran 2026-10-14 shift still had too few post-change pull requests to alert within 30 days (watch fired at day 52). Across 14 real repositories, the detector added 0 alerts on 13 repositories and +1 on `opencv/opencv`.

**Small directional four-profile evaluation (`evaluations/eval-2026-12/REPORT.md`)**
- Separate from the frozen 12-task Claude benchmark (where Trackr lost 2.60/4 vs 3.22/4), 4 diverse student profiles were answered by `gemini-4-carbon` unaided vs aided by Trackr `0.2.0rc1` (zero GitHub token) and scored blind by GPT Codex (`gpt-6.3-astra`). Trackr-aided answers scored **3.40/4 vs 2.80/4 unaided** (4 of 4 profiles, +1.75 on verifiable evidence and +1.00 on correctness, -0.25 on relevance), while taking more tool calls, longer wall-clock time, and longer prose. Four profiles with one judge is directional only and supports no general superiority claim.

See [docs/STATUS.md](docs/STATUS.md) for feature maturity and [docs/COMPETITORS.md](docs/COMPETITORS.md) for the observed comparison of 22 existing tools.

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
