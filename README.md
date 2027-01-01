# GSoC Trackr

**Find where to contribute, what to work on and how to get started.**

Discover personalised GSoC opportunities using historical participation data, live repository activity and verified contribution guidelines.

- **Zero runtime dependencies:** pure Python standard library (`>= 3.11`) backed by a local SQLite evidence store.
- **Cross-platform support:** runs on Linux, macOS, and Windows as a CLI, MCP server, and AI agent skill.
- **No API key required for basic recommendations:** match organisations, check contribution policies, and inspect open issues with no token, account, or config file.

In a blinded six-profile evaluation, AI agents using Trackr scored **3.87/4** compared with **3.28/4** without it, a **17.8%** improvement in average advice quality. See the [evaluation details](#benchmarks) below or [docs/RESULTS.md](docs/RESULTS.md) for the full methodology and historical record.

## Quickstart

Requires Python 3.11 or newer. Run immediately with `uvx`:

```bash
uvx --from git+https://github.com/zainkashifcs/gsoc-trackr gsoc-trackr recommend \
  --interests "Rust, systems programming" \
  --languages "rust:3"
```

Or install once as a local CLI tool:

```bash
uv tool install git+https://github.com/zainkashifcs/gsoc-trackr
gsoc-trackr recommend --interests "Python, machine learning" --languages "python:3"
```

On first run, Trackr downloads the official GSoC archive (2016 to 2026) in parallel, ranks matching organisations, reads live contribution policies and ideas pages, and checks unassigned open issues. Warm local lookups finish in under a second (`--depth instant`).

### Example output

```text
$ gsoc-trackr recommend --interests "Rust, systems programming" --languages "rust:3" --limit 2

Graphite
  2027 78% (73% of 237 returned) https://summerofcode.withgoogle.com/archive/2026/organizations/graphite
  Fit: rust / ⟦data: Feature-complete SVG import and rendering support⟧ (2026)
  Prereqs: rust, vulkan, webgpu
  Ideas: https://graphite.art/volunteer/guide/student-projects/
  [BAN] AI proposals [GSoC page] ⟦data: Proposals also must not be written by AI...⟧ (2027-01-01)
  [WARN] contact restricted [GSoC page] ⟦data: Then, you must reach out to a core team...⟧ (2027-01-01)
  [unverified] (open/unassigned, thread not checked) #5364 https://github.com/GraphiteEditor/Graphite/issues/5364

The Rust Foundation
  2027 91% (94% of 65 returned) https://summerofcode.withgoogle.com/archive/2026/organizations/the-rust-foundation
  Fit: rust / ⟦data: Improve bootstrap⟧ (2025)
  Prereqs: rust, python
  Ideas: https://github.com/rust-lang/google-summer-of-code
  [UNK] contact [GSoC page] ⟦data: If you would like to do this project, pleas...⟧ (2027-01-01)
```

Every output line links to a public source or a local evidence record you can inspect with `gsoc-trackr evidence <id>`.

### Deeper verification (optional GitHub token)

For newcomer merge rates, maintainer response times, rapid-closure alerts, and full issue comment-thread claim checks, set a fine-grained GitHub personal access token **with zero scopes** and pass `--depth deep`:

```bash
export GSOC_TRACKR_GITHUB_TOKEN="github_pat_..."
gsoc-trackr recommend --interests "Rust, compilers, systems" --depth deep
```

## What Trackr does

- **Hybrid organisation matching:** combines BM25, technical ontology expansion, hard language and organisation exclusions (`--required-languages`, `--exclude-languages`, `--exclude-orgs`), and counterfactual rank checks (`whatif`).
- **Live policy verification:** reads repository policy files, `owner/.github`, GSoC ideas pages, and verified same-origin links, quoting exact AI, disclosure, entry-task, and contact rules with `#L` permalinks and explicit uncertainty when a rule is missing.
- **Unclaimed issue discovery:** scans open pull requests in the same REST response to flag competing PRs without extra API calls, and separates `[verified free]` issues (`--depth deep`) from `[unverified]` fast checks.
- **Newcomer cohort metrics:** measures first-time contributor merge and answer rates from earliest pull requests rather than GitHub's mutable `author_association` field (verified against an independent program in 6 of 6 repositories).
- **Contribution planning:** tracks shortlisted targets, splits weekly hours with fallbacks (`plan`), and monitors policy or maintainer-response changes (`advice`).

## Core commands

| Command | Purpose |
| --- | --- |
| `gsoc-trackr recommend --interests "..."` | Ranked organisations, live policy quotes, and open issues |
| `gsoc-trackr recommend --depth instant` | Sub-second local ranking from cached archive evidence |
| `gsoc-trackr whatif --add-language rust` | Counterfactual rank shifts for profile changes |
| `gsoc-trackr org "CERN-HSF"` | Participation history, 2027 forecast, and past projects |
| `gsoc-trackr policy root-project/root` | Quoted AI, disclosure, contact, and entry-task rules |
| `gsoc-trackr issues TheHPXProject/hpx` | Open issues ranked by engineering substance |
| `gsoc-trackr repo TheHPXProject/hpx` | Newcomer merge/answer rates and behavioural alerts |
| `gsoc-trackr plan` / `gsoc-trackr advice` | Weekly hour allocation and target-switching checks |
| `gsoc-trackr evidence <id>` | Inspect raw stored source, timestamps, and validity |

Run `gsoc-trackr --help` for all 32 commands. Add `--json` for machine-readable output, `-v` for full prose, or `--no-color` for plain text. See [examples/choosing-an-organisation.md](examples/choosing-an-organisation.md) for a full worked run.

## Agent and MCP integration

GSoC Trackr runs natively as a local MCP server (`gsoc-trackr mcp`) and ships an agent skill (`src/gsoc_trackr/data/skill/SKILL.md`).

```bash
gsoc-trackr install --dry-run   # preview detected agent paths
gsoc-trackr install --mcp       # register skill and MCP server
gsoc-trackr uninstall           # remove only entries added by Trackr
```

MCP responses default to `detail: "summary"` and `format: "text"` to keep agent context compact (under 1,200 estimated tokens for default `limit=3` shortlists). Pass `detail: "full"` or `format: "json"` when full records are needed.

## Benchmarks

### Five-arm blinded agent evaluation (`v0.3`)

In a blinded five-arm evaluation on six held-out contributor profiles (`p02`, `p07`, `p08`, `p10`, `p17`, `p22`), `gpt-6.2-sol` answered every profile under an equal 12-action research cap with no GitHub token. Two independent cross-provider Gemini judges (`gemini-4-neon` and `gemini-4-hydrogen`, 150 paired ratings, weighted kappa `0.658`, `100%` within-1 agreement) scored every answer from 0 to 4 after live public URL and issue verification.

| System | Score (/4) | v0.3 gain | W-T-L |
| --- | ---: | ---: | :---: |
| **Trackr v0.3** (`4ba8c95`) | **3.87** | baseline | - |
| Trackr v0.2 (`49717bc`) | 3.73 | +0.13 | 3-2-1 |
| Pre-repair v0.3 (`3ed1a15`) | 3.63 | +0.23 | 5-1-0 |
| `gsocorganizations.dev` / `git-into-gsoc` | 3.58 | +0.28 | 5-0-1 |
| Unaided AI (`gpt-6.2-sol`) | 3.28 | +0.58 | 5-1-0 |

Repaired Trackr `v0.3` (`4ba8c95`) scored **4.00/4** on factual accuracy, **4.00/4** on evidence traceability, **3.83/4** on policy accuracy, **3.83/4** on profile fit, and **3.67/4** on actionability, with **0/60** harmful false permissions and a 95% bootstrap CI of `[+0.17, +1.08]` over unaided AI. Post-benchmark security hardening through `ff4b728` passed independent Codex (`gpt-6.3-astra`) review and matched `4ba8c95` with `0/12` ranking diffs on 12 stratified profiles plus one conservative cross-subproject safety tightening ([regression report](evaluations/v03-repair/regression_4ba8c95_vs_final.json)).

### System measurements (`v0.3.0rc1`)

| Metric | Measured (`v0.3`) | Scope |
| --- | --- | --- |
| Warm local ranking (`instant`) | `0.19 s` mean | In-process SQLite cache (`32x` vs `v0.2` at `5.99 s`) |
| Standard live check (`standard`) | `1.26 s` mean | Bounded anonymous checks (`3.38 s` full CLI wall time) |
| AI policy accuracy (blind v2) | `75.0%` (`45/60`) | 12 unseen orgs, `0` harmful false permissions |
| Hard constraint compliance | `24/24` profiles | Exclusions and negative-control abstention |
| Default summary size | `813` to `922` tokens | `24/24` profiles `<= 1,200` tokens (`limit=3`) |

### Scope, limitations, and historical record

- **Sample size:** six profiles scored by two LLM judges measure directional advice quality, not real applicant outcomes. A student beta protocol is ready in [docs/HUMAN_EVAL.md](docs/HUMAN_EVAL.md).
- **No personal acceptance odds:** Trackr forecasts organisation participation, not individual selection probability. Past project counts are not reserved seats.
- **Policy and mapping limits:** blind AI policy accuracy (`75.0%`) remains below the `85%` target. Early mentor-contact timing (`16.7%`) and prospective unlinked repository mapping (`23.6%`) stay marked `experimental`, and unjudged contact rules never emit actionable permissions. On the five-arm benchmark, `v0.3` trailed `v0.2` on actionability (`3.67` vs `3.92`).
- **Historical benchmarks preserved:** full protocols, ablation studies, competitor comparisons, and earlier benchmark losses (including the frozen `v0.1` 12-task round and pre-repair `v0.3` run) stay on record in [docs/RESULTS.md](docs/RESULTS.md), [evaluations/v03-repair/head_to_head/HEAD_TO_HEAD_5ARM.md](evaluations/v03-repair/head_to_head/HEAD_TO_HEAD_5ARM.md), [docs/METHODS.md](docs/METHODS.md), and [docs/STATUS.md](docs/STATUS.md).

## Safety and privacy

- **Read-only network client:** HTTP methods and GraphQL mutations that can write are blocked in code and tests. Trackr never comments, opens issues, or submits pull requests.
- **Strict TLS verification:** certificate and hostname verification (`CERT_REQUIRED`) stay enabled, with support for environment CA bundles, system roots, optional `truststore`/`certifi`, and the macOS System Root Keychain.
- **Zero-scope token isolation:** tokens are sent only to `api.github.com` and stripped from cached headers and errors.
- **Untrusted text fencing:** quoted repository and issue text is stripped of ANSI escapes and carriage returns and wrapped in `⟦data: ...⟧` delimiters. Embedded prompt-injection instructions are flagged and ignored.
- **Sandboxed local builds:** `build` and `reproduce` run only inside an isolated Linux systemd sandbox with no network after checkout, and refuse to run unsandboxed elsewhere.
- **No proposal writing:** Trackr helps plan and check drafts against stated rules rather than generating proposals.

## Development

Verified across native GitHub Actions CI (`ubuntu-latest`, `macos-latest`, and `windows-latest` on Python 3.11 and 3.13).

```bash
uv run pytest
uv run ruff check .
uv run python tools/freeze.py check
```

## Licence

[MIT](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [docs/DATA.md](docs/DATA.md) for attribution and runtime archive terms. GSoC Trackr is an independent open-source project and is not affiliated with or endorsed by Google.
