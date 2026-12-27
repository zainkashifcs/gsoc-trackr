<img src="assets/icon.svg" width="64" height="64" alt="">

# GSoC Trackr

GSoC Trackr helps you choose where to contribute for Google Summer of Code, and shows the evidence behind each answer. It is a command line tool, an MCP server and an agent skill. It works with any agent that can run a command, and without one.

It answers questions such as:

- How likely is it that this organisation takes part next year?
- How do its maintainers treat a newcomer's first pull request, and has that changed lately?
- Which repository did past GSoC projects really work on?
- What do its rules say about AI, word for word?
- When may you write to its mentors, and does it want a task from you first?
- Which open issues are free, and which offer real engineering?
- How should I split the hours I have before the deadline?

Every number is stored with its evidence. Answers link the public page or carry an evidence id, and `gsoc-trackr evidence 123` shows the source, when it was published and when it was read.

## What has been measured

The rules for every test were fixed before the first forecast was made. [docs/RESULTS.md](docs/RESULTS.md) has all numbers with the losses among them.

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

**An agent did not give better advice with Trackr.** In the first of two planned rounds, its answers were [judged the worst of four](docs/RESULTS.md#do-agents-give-better-advice-with-it). Trackr was repaired afterwards and has not been tested against other tools again. In a [separate test of the command](docs/RESULTS.md#the-repaired-version-measured-separately) for eight invented people, the repaired version answered faster than the earlier one and offered only issues that were free. Its answers were 87% longer.

The forecasts for 2027 are frozen in [benchmarks/results](benchmarks/results) and will be scored when Google publishes the list on 18 February 2027.

[docs/STATUS.md](docs/STATUS.md) says how far each feature is, and [docs/COMPETITORS.md](docs/COMPETITORS.md) compares 22 existing tools.

## Install

You need Python 3.11 or newer. There are no other dependencies.

```
uv tool install git+https://github.com/zainkashifcs/gsoc-trackr    # or in a copy of it: uv tool install .
gsoc-trackr update            # archive, dates, stipends and rules. About a minute
gsoc-trackr install           # optional: add the skill to the agents on this computer
```

`install --mcp` also registers the MCP server, through each agent's own command. `--dry-run` shows what would change. `uninstall` removes exactly what was added.

Reading GitHub repositories needs a token in `GSOC_TRACKR_GITHUB_TOKEN`. Create one **without any scopes**. Forecasts, organisations, themes, dates and GitLab projects work without a token.

## Use

```
gsoc-trackr profile                              # a file with your languages, interests and hours
gsoc-trackr recommend                            # measure your best matches, under two minutes
gsoc-trackr org "GNU Octave"                     # record, forecast and latest projects
gsoc-trackr repo owner/name                      # newcomers, reviewers, recent changes
gsoc-trackr policy owner/name                    # rules on AI and early contact, quoted
gsoc-trackr issues owner/name                    # free issues, best engineering first
gsoc-trackr target "GNU Octave" --repo owner/name
gsoc-trackr plan                                 # hours per target, with a fallback for each
gsoc-trackr advice                               # keep, hedge or switch, and why
```

`gsoc-trackr --help` lists all commands. Add `--json` for the full data. [One complete run](examples/choosing-an-organisation.md) shows the answers for an invented person, with their weak points.

## Safety

- **Read-only.** The client refuses every request that could write, in code and with tests. It cannot comment, claim an issue or open a pull request.
- **Your token** is sent to `api.github.com` and nowhere else.
- **Builds run in a sandbox** without a network, without your files and with fixed limits. They need Linux with systemd, or WSL 2. Without that, Trackr does not build.
- **Text from projects is data.** Instructions to AI agents inside an issue or README are reported and never followed.
- **It does not write proposals.** Google asks you to write your own. Trackr asks questions and checks your draft.
- **Your profile, hours and targets** stay in a separate local file.

## What it cannot tell you

Trackr gives no chance of being accepted as a contributor. Google publishes totals for the whole programme ([2026: 1,141 of 15,245 applicants](https://opensource.googleblog.com/2026/04/the-journey-begins-meet-the-2026-gsoc-contributors.html)) and a few organisations publish their own rate, but nothing published says how one person's chance differs. [docs/METHODS.md](docs/METHODS.md) explains how each number is made and where it is weak.

## Development

```
uv run pytest
uv run ruff check .
```

The benchmarks refuse to run on changed files unless the change is explained in `benchmarks/AMENDMENTS.md`.

## Licence

[MIT](LICENSE). [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) names what others contributed, and [docs/DATA.md](docs/DATA.md) says why Google's archive is not included. GSoC Trackr is an independent project. Google has not reviewed or endorsed it.

Created in [T3 Code](https://t3.codes).
