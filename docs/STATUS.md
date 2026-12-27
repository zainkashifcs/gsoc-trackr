# Status

Updated 2026-12-27. One row per requirement.

- **validated**: works, is tested, and a benchmark or a real run in this repository backs it
- **partial**: works and is tested on invented data or in some live checks, but nobody has measured how good it is, or a measurement showed a weakness
- **experimental**: works in simple cases
- **not done**

What was measured is in [RESULTS.md](RESULTS.md). Trackr is not better than every other tool, and nothing here says so.

## Gates

| Gate | State | What is missing |
|---|---|---|
| G1 competitors, protocol, store | done | Reviewed by a Gemini model, 21 findings repaired, frozen |
| G2 backtest, 2027 forecasts, newcomer measures | done | One loss stands: the LFortran change was missed |
| G3 clean install, first head-to-head | done | A loss: answers made with Trackr were judged the worst of four |
| G4 sandbox, build, bug, strategy | done | Repaired after the head-to-head and after two reviews by another provider, 15 and 10 findings |
| G5 final review, clean re-run, docs | partial | The second round and the second judge of the agent tasks are missing, and so is the speed comparison |

## Predictive intelligence

| Requirement | State | Proof |
|---|---|---|
| Participation probabilities with ranges | validated | `forecast/models.py`. Backtest on 2017 to 2026. On last year's organisations not measurably better than the best simple rule. The chances are close to the observed shares. 2027 forecasts frozen |
| No leakage across time | validated | The four leakage tests of protocol section 3 in `tests/test_asof.py` and `tests/test_forecast.py` |
| Comparison with baselines and tools | validated | Four baselines and eight methods from six tools, `benchmarks/run_forecast.py`, `benchmarks/claims_forecast.py` |
| Theme forecast | validated | `forecast/themes.py`. Better than both baselines. From archived projects only. Roadmaps and discussions are not used |
| What an organisation says about the coming year | partial | `sources/coming.py`. The sentences found for eight organisations were read by hand and were to the point. They never change a chance |
| Changing participation signals | partial | `repo/signals.py`. Missed the one known change, found one that nobody had listed |

## Deep engineering

| Requirement | State | Proof |
|---|---|---|
| Source-level analysis, architecture, dependencies, prerequisites | partial | `engineering/analysis.py`, `engineering/prerequisites.py`, run on six real projects |
| Isolated builds | validated | `engineering/sandbox.py`, `tests/test_sandbox.py`. Real builds: itsdangerous 297 tests, fmt 22, memchr 166, pflag 1 package, commons-csv 1,755, chalk 59 |
| Reproducing a reported bug | validated | `aboutcode-org/license-expression` issue 144, commit 2efada2: 203 tests pass, the bug shows in both runs without a network. Script in `examples/bugs/` |
| Feasibility backed by test results | partial | `services/building.py`, `tests/test_decisions.py` |
| Work beyond beginner labels | partial | `gaps` and `issues` commands |
| Competition heatmap and review capacity | partial | `repo/capacity.py`, `heatmap` command |
| Repositories behind an umbrella organisation | validated | `repo/mapping.py`. Better than two simple rules on 245 hidden links |

## Newcomers and rules

| Requirement | State | Proof |
|---|---|---|
| Newcomer groups from first pull requests | validated | `repo/newcomers.py`. Same numbers as an independent program in six repositories |
| Busy repositories in minutes | validated | `repo/window.py`. Same newcomer numbers as a full reading in 11 of 12 repositories, one person different in the twelfth |
| Rules on AI use | partial | `repo/policy.py`. The version that was scored had 29 of 40 answers right and invented no quotation. The reader was changed since and has no score |
| Rules on early contact | experimental | Sentences are quoted without a label, because 2 of 10 labels were right. Whether the right sentences are found has not been measured since |

## Strategy

| Requirement | State | Proof |
|---|---|---|
| Personal recommendation | partial | `services/matching.py`, `strategy/choosing.py`. Answered within two minutes in 8 of 8 runs of a [separate test](RESULTS.md#the-repaired-version-measured-separately), the earlier version in 4 of 8. All 39 issues it offered there were free, against 26 of 28. Interests lead to the right organisation among the first five for 60% of 2,152 past projects. Agents that used an earlier version gave the worst advice of four. This version has not been compared with other tools as a whole |
| Time allocation over targets | partial | `strategy/allocation.py`, checked against brute force. The curve from hours to success is an assumption and is labelled so |
| Pathways and learning roadmap | partial | `strategy/pathway.py`. Quotes the project's rules on AI, the days for first contact and tasks it asks for at the step they belong to, and links its proposal template |
| Switching advice | partial | `strategy/switching.py`. Reads new rules, falling newcomer rates, the published list and your own waiting pull requests |
| Portfolio and progress | partial | `services/portfolio.py` |
| Stipend, size and time | partial | `strategy/workload.py`, from Google's published stipends and dates |
| Proposal help within the rules | partial | `strategy/proposal.py`. Asks questions and checks a draft, never writes text |

## Infrastructure

| Requirement | State | Proof |
|---|---|---|
| Local SQLite store with provenance, times and confidence | validated | `store/`, `tests/test_store.py`, `tests/test_asof.py`. Archive import: 762 linked organisations, 12,047 projects, 2009 to 2026 |
| Snapshots, incremental reads, cache | partial | `net/client.py`, `tests/test_client.py` |
| Monitoring and alerts | partial | `services/watching.py` |
| GitHub | validated | `repo/` |
| GitLab | partial | Merge requests, members and rules in `repo/gitlab.py`, open work in `sources/trackers.py`. Code can be read and built. Issues are listed, not ranked |
| Gerrit, Jira, Discourse, mailing lists | experimental | `sources/trackers.py`. Lists open work and threads. One live check each |
| Official pages | validated | `sources/programme.py`: dates, stipends, the two-proposal limit and the rule to talk to a project first are read from Google's pages |

## Distribution

| Requirement | State | Proof |
|---|---|---|
| CLI | validated | 31 commands from one table, `tests/test_services.py`. Clean install in 13 seconds, first `update` in under a minute |
| MCP server | partial | `mcp/server.py`. Start and tool list checked over standard input, and one conversation with a small model |
| Skill | partial | `data/skill/SKILL.md`. The version that agents used in the benchmark lost. It was rewritten and has not been tested again |
| Installer | validated | `installer.py`, `tests/test_installer.py`, and decision 17: installed, repeated and removed with three real programs |
| Claude Code, Codex, Antigravity | partial | Skill and MCP registration tried with the real programs in a throwaway home (decision 17) |
| Gemini CLI | not done | Not on the machine this was built on. The skill folder follows its documentation |
| Configurable scoring and profiles | partial | Weights and profile file, `strategy/profile.py` |
| Documentation and example reports | validated | README, `docs/METHODS.md`, `docs/RESULTS.md`, `examples/choosing-an-organisation.md` |
| Licence and data permissions | validated | `LICENSE`, `THIRD_PARTY_NOTICES.md`, `docs/DATA.md`. Google's archive is not included |

## Competition

| Requirement | State | Proof |
|---|---|---|
| Install and evaluate tools | validated | 22 tools, `benchmarks/competitors/audits/` |
| Feature matrix from observation | validated | `docs/COMPETITORS.md` marks each cell observed, documented only or absent |
| Head-to-head benchmarks | partial | Forecasts, themes, newcomers, mapping and rules are done. Agent tasks: one of two rounds and one of two judges. Speed: not done |
| Methods, data, results, limits | validated | `benchmarks/PROTOCOL.md`, `benchmarks/AMENDMENTS.md`, `docs/RESULTS.md` |
| Founding dataset kept and checked | partial | `tools/import_founding.py`. Newcomer numbers derived again for 14 of 15 repositories. The other founding values stay `unverified` |

## Known limits

- The archive lists accepted organisations and passed projects only. Trackr gives no acceptance rate for contributors.
- A repository with thousands of pull requests a week, such as `llvm/llvm-project`, is read for some weeks only. `--label` reads one part of it over the whole half-year.
- Builds of LLVM, ROOT or OpenVINO do not fit on the machine this was built on and were not tried.
- The sandbox needs Linux with systemd, or WSL 2 on Windows. There is none for macOS.
