<p align="left">
  <img src="assets/logo.svg" width="52" height="52" alt="GSoC Trackr logo" />
</p>

# GSoC Trackr

**Find where to contribute, what to work on and how to get started.**

Discover personalised GSoC opportunities using historical participation data, live repository activity and verified contribution guidelines.

[![CI](https://github.com/zainkashifcs/gsoc-trackr/actions/workflows/ci.yml/badge.svg)](https://github.com/zainkashifcs/gsoc-trackr/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/zainkashifcs/gsoc-trackr?include_prereleases&label=release)](https://github.com/zainkashifcs/gsoc-trackr/releases)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)](pyproject.toml)
[![Zero dependencies](https://img.shields.io/badge/dependencies-0-2ea44f)](pyproject.toml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

- **Zero runtime dependencies:** pure Python standard library (`>= 3.11`) with a local SQLite evidence store.
- **Cross-platform support:** Linux, macOS, and Windows as a CLI, MCP server, and AI agent skill.
- **No API key required:** organisation matching, live policy checks, and open-issue lookup work out of the box.

![GSoC Trackr terminal demo](assets/demo.gif)

## Quickstart

Requires Python 3.11 or newer. Run immediately with `uvx` (pinned to the current prerelease):

```bash
uvx --from git+https://github.com/zainkashifcs/gsoc-trackr@v0.3.0rc1 \
  gsoc-trackr recommend --interests "Rust, systems" --languages "rust:3"
```

Or install once as a local CLI tool:

```bash
uv tool install git+https://github.com/zainkashifcs/gsoc-trackr@v0.3.0rc1
gsoc-trackr recommend --interests "Python, ML" --languages "python:3"
```

On first run, Trackr downloads the official GSoC archive (2016 to 2026) in parallel, ranks matching organisations, reads live contribution policies and ideas pages, and checks unassigned open issues. Warm local rankings run in under a second (`--depth instant`).

For deeper checks (newcomer merge rates, maintainer response times, rapid-closure alerts, and full issue comment-thread verification), set a fine-grained GitHub personal access token **with zero scopes**:

```bash
export GSOC_TRACKR_GITHUB_TOKEN="github_pat_..."
gsoc-trackr recommend --interests "Rust, compilers" --depth deep
```

## Core capabilities

- **Hybrid organisation matching:** BM25 + technical ontology retrieval with hard exclusions (`--required-languages`, `--exclude-languages`, `--exclude-orgs`) and counterfactual rank checks (`whatif`).
- **Live policy verification:** inspects repository docs, `owner/.github`, GSoC ideas pages, and verified same-origin links, quoting exact AI, disclosure, entry-task, and contact rules with `#L` permalinks.
- **Unclaimed issue discovery:** checks open pull requests in the same REST response to flag competing PRs without extra API calls, separating `[verified free]` issues (`--depth deep`) from `[unverified]` fast checks.
- **Accurate newcomer cohorts:** measures first-time contributor merge and answer rates from earliest pull requests rather than GitHub's mutable `author_association` field (verified in 6 of 6 repositories).
- **Contribution planning:** tracks shortlisted targets, allocates weekly hours with fallbacks (`plan`), and monitors policy or maintainer-response shifts (`advice`).

| Command | Purpose |
| --- | --- |
| `gsoc-trackr recommend --interests "..."` | Ranked orgs, live policy quotes, open issues |
| `gsoc-trackr recommend --depth instant` | Sub-second local ranking from cache |
| `gsoc-trackr whatif --add-language rust` | Counterfactual rank shifts |
| `gsoc-trackr org "CERN-HSF"` | History, 2027 forecast, past projects |
| `gsoc-trackr policy root-project/root` | Quoted AI, contact, and entry-task rules |
| `gsoc-trackr issues TheHPXProject/hpx` | Open issues ranked by substance |
| `gsoc-trackr repo TheHPXProject/hpx` | Newcomer rates and behavioural alerts |
| `gsoc-trackr plan` / `advice` | Hour allocation and switch checks |
| `gsoc-trackr evidence <id>` | Raw source, timestamps, and validity |

Run `gsoc-trackr --help` for all 32 commands (`--json`, `-v`, `--no-color`). See [examples/choosing-an-organisation.md](examples/choosing-an-organisation.md) for a full worked run.

## Benchmarks

In a blinded six-profile evaluation under equal 12-action budgets with no GitHub token, AI agents using Trackr scored **3.87/4** compared with **3.28/4** without it, a **17.8%** improvement in average advice quality with **0/60** harmful false permissions.

| System | Advice quality |
| --- | ---: |
| **GSoC Trackr v0.3** | **3.87/4** |
| Trackr v0.2 | 3.73/4 |
| Competing workflow | 3.58/4 |
| Unaided AI | 3.28/4 |

## Agent integration

GSoC Trackr runs natively as a local MCP server (`gsoc-trackr mcp`) and ships an agent skill (`src/gsoc_trackr/data/skill/SKILL.md`).

```bash
gsoc-trackr install --dry-run   # preview detected agent paths
gsoc-trackr install --mcp       # register skill and MCP server
gsoc-trackr uninstall           # remove only Trackr entries
```

MCP responses default to compact summaries (`detail: "summary"`, under 1,200 estimated tokens for default `limit=3` shortlists) with `detail: "full"` and `format: "json"` available on demand.

## Technical details and limitations

<details>
<summary><strong>Benchmark methodology, ablations, and historical results</strong></summary>

- **Five-arm blinded evaluation (`v0.3`, commit `4ba8c95`):** six fresh held-out contributor profiles (`p02`, `p07`, `p08`, `p10`, `p17`, `p22`), `gpt-6.2-sol` across all five arms, equal 12-action cap, zero GitHub token, scored blind by two cross-provider Gemini judges (`gemini-4-neon` and `gemini-4-hydrogen`, 150 paired ratings, weighted kappa `0.658`, `100%` within-1 agreement) after live public URL and issue verification.
- **Full arm comparison:** Repaired `v0.3` (`4ba8c95`) `3.87/4` (Facts `4.00`, Evidence `4.00`, Policy `3.83`, Fit `3.83`, Actionability `3.67`, 95% bootstrap CI `[+0.17, +1.08]` vs unaided, `5W-1T-0L`), `v0.2` (`49717bc`) `3.73/4`, pre-repair `v0.3` (`3ed1a15`) `3.63/4`, competing workflow (`gsocorganizations.dev` / `git-into-gsoc`) `3.58/4`, unaided AI `3.28/4`.
- **Post-benchmark hardening (`ff4b728`):** passed independent Codex (`gpt-6.3-astra`) review and matched `4ba8c95` with `0/12` ranking diffs on 12 stratified profiles plus one conservative cross-subproject safety tightening ([regression report](evaluations/v03-repair/regression_4ba8c95_vs_final.json)).
- **Other `v0.3.0rc1` measurements:** warm in-process local ranking averaged `0.19 s`, bounded anonymous `standard` checks averaged `1.26 s` (`3.38 s` full CLI wall time), blind v2 AI policy accuracy reached `75.0%` (`45/60` across 12 unseen orgs, `0` harmful false permissions), and hard language exclusions passed `24/24` profiles.
- **Full record and earlier losses:** all frozen protocols, ablation reports, competitor comparisons, and earlier benchmark losses (including the frozen `v0.1` 12-task round and pre-repair `v0.3` run) remain preserved in [docs/RESULTS.md](docs/RESULTS.md), [HEAD_TO_HEAD_5ARM.md](evaluations/v03-repair/head_to_head/HEAD_TO_HEAD_5ARM.md), [docs/METHODS.md](docs/METHODS.md), and [docs/STATUS.md](docs/STATUS.md).

</details>

<details>
<summary><strong>Known limitations and safety guarantees</strong></summary>

**Limitations**
- Six profiles scored by two LLM judges measure directional advice quality, not real applicant outcomes. A student beta protocol is ready in [docs/HUMAN_EVAL.md](docs/HUMAN_EVAL.md).
- Trackr forecasts organisation participation, not personal acceptance probability. Past project counts are not reserved seats.
- Blind AI policy accuracy (`75.0%`) remains below the `85%` target. Early mentor-contact timing (`16.7%`) and prospective unlinked repository mapping (`23.6%`) stay `experimental`, and unjudged contact rules never emit actionable permissions.
- On the five-arm benchmark, `v0.3` trailed `v0.2` on actionability (`3.67` vs `3.92`).

**Safety and privacy**
- **Read-only network client:** HTTP write methods and GraphQL mutations are blocked in code and tests. Trackr never comments, opens issues, or submits pull requests.
- **Strict TLS verification:** `CERT_REQUIRED` stays enabled, supporting environment CA bundles, system roots, optional `truststore`/`certifi`, and the macOS System Root Keychain.
- **Zero-scope token isolation:** tokens are sent only to `api.github.com` and stripped from cached headers and errors.
- **Untrusted text fencing:** quoted external text is stripped of ANSI escapes and wrapped in `⟦data: ...⟧` delimiters. Embedded prompt-injection instructions are flagged and ignored.
- **Sandboxed local builds:** `build` and `reproduce` run only inside an isolated Linux systemd sandbox with no network after checkout and refuse to run unsandboxed elsewhere.
- **No proposal writing:** Trackr assists with planning and rule checks rather than generating proposals.

</details>

## Development and licence

Verified on native GitHub Actions CI (`ubuntu-latest`, `macos-latest`, and `windows-latest` on Python 3.11 and 3.13).

```bash
uv run pytest
uv run ruff check .
uv run python tools/freeze.py check
```

Licensed under [MIT](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [docs/DATA.md](docs/DATA.md) for attribution and runtime archive terms. GSoC Trackr is an independent open-source project and is not affiliated with or endorsed by Google.
