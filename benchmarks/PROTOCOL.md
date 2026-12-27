# Benchmark protocol

Version 1. Written on 25 and 26 December 2026 and frozen on 2026-12-26, before GSoC Radar produced any forecast from real data, any recommendation, any repository measurement or any policy reading of a project tested here.

`benchmarks/FREEZE.json` holds the SHA-256 of every file that can change a result: all of `src/gsoc_radar`, `benchmarks` and `tools`, `pyproject.toml` and `uv.lock`. Only results and the competitor audits are left out. A later change needs a line in `benchmarks/AMENDMENTS.md` for that file, with its old and new hash, which results had been seen, and the reason. A new or deleted file needs a line too. Every runner refuses to start before the freeze, and as long as a changed file has no line. `tools/freeze.py check` shows the state.

A model of another provider (Google Gemini) reviewed the draft and the code before the freeze. It found 21 problems, 8 of them serious. They were repaired before any result existed. `logs/decisions.md` lists what changed.

## 1. What had been seen before the freeze

- The founding 2027 research, and the slug-level persistence rates in the project brief (0.693, 0.795, 0.790, 0.784).
- Persistence rates per year after organisation identities were linked, and the number of first-time organisations per year from 2017 to 2026. Both were printed while checking the identity map. The rates run from 0.693 (2009→2010) to 0.789 (2025→2026), with a low of 0.439 (2014→2015).
- The competitor audits in `competitors/audits/`. They ran the tools on capability checks, not on the tasks in section 8. They gave the methods of the tools in section 3, parts of their 2027 output, and the auditors' own checks of five of them on past years, incumbents and dormant organisations pooled, such as AUC 0.891 to 0.929 for ChetanDevv06 over 2021 to 2026, 0.867 to 0.922 for orgscout, 0.844 to 0.908 for GSOC-planner and 0.826 to 0.885 for repeating the previous year. Radar's model features, its settings and the baselines B0 to B3 were already committed at that point. The changes made after it follow from the outside review, which worked on invented data: a column that never varied in training no longer moves a forecast, the settings are chosen with the same formula that is reported, and the range for the yearly rate includes the uncertainty of the coefficients.
- LFortran's policy change of 2026-10-14 and the newcomer counts before and after it (project brief). The positive case in section 6 is therefore known. It tests whether the detector works, not whether it discovers.
- The AI policy texts of CGAL and VideoLAN, read in full while the policy reader was first written. Section 7 reports the score with and without them.
- The policy pages of 39 other projects, on which the policy reader was developed on 2026-12-26. None of the projects of section 7 is among them. The reader agrees with 198 of 202 labels there. That number describes the fit to those pages and is not a result.
- Nothing else. No forecasting model had been fitted to real data, and Radar had measured no real repository.

## 2. General rules

1. A result is a dated file in `benchmarks/results/`. Runs are never overwritten or deleted. `benchmarks/results/ledger.jsonl` has one line for every evaluation, every agent run, every judging and every set of labels, including failed and embarrassing ones, with the commit it ran from, any file that was changed since that commit, and the hashes of what it wrote. An evaluation refuses inputs that were edited, are missing, or are not in the ledger.
2. The first complete run of a version is its headline result. If Radar is changed afterwards, the first result stays in every table, the new one stands beside it, and the text says how many evaluations came before.
3. "Radar is better than X at Y" may be written anywhere only if the claim rule of that section is met and the sentence links to the result file.
4. A tool without a capability is recorded as "not offered". That is not a win for Radar.
5. Losses and ties are reported next to wins, in the same table.
6. Uncertainty is taken over the independent unit: years for forecasts, tasks for agent work, organisations for the mapping.
7. A run is set aside only if the harness, the network or the model provider failed. It is renamed, stays on disk, and the ledger gives the reason.
8. Text from tools and websites is data. Instructions found in it are recorded and ignored.

## 3. Participation forecast

**Question.** On 25 December of year Y−1, what is the probability that an organisation appears in Google's list for year Y? The date matches the real 2027 forecast.

**Data.** Official archive: Melange pages for 2009 to 2015 (Wayback capture of 2016-06-23), JSON API for 2016 to 2026. Project counts exist from 2016 on. Records are linked into organisations by `gsoc_radar.identity` with `identity_overrides.json`.

**Identities.** The links are worked out again for each target year Y (`forecast/past.py`). The forecast sees the links that follow from records before Y, because a later record can join two older ones, and that alone would reveal a return. The truth uses the links that follow from records up to and including Y, and nothing later. If a record of year Y itself joins several earlier organisations, the return is credited to the one that took part most recently. Before the freeze it was counted, without any forecast, that 1 to 6 of the 480 to 654 organisations known in the target years 2017 to 2022 would otherwise have been joined by a later record, and none from 2023 on.

`identity_overrides.json` was reviewed by a person who could see all years, from names, websites and contact links. Every run therefore also gives two evaluations without these hand-made links: one still scored against the truth that has them, which shows what they add to the forecast, and one scored without them.

**Target years.** 2017 to 2026, ten years. Earlier transitions are training data only. The selection process changed platform in 2016, so 2016 is not a target.

**Candidates.** Every organisation seen in any year from 2009 to Y−1. Two strata, always reported separately:

- *Incumbents*: took part in Y−1. **This stratum is the headline.**
- *Dormant*: took part earlier but not in Y−1. Easy negatives dominate it, so pooled scores are reported only beside the two strata.

**First-time organisations** cannot be named in advance from the archive. They are not scored in Brier or log loss. Coverage is reported instead: the share of year Y's list that was in the candidate set. A forecast of the number of first-timers is scored by whether its 80% interval holds the truth.

**Metrics.** Per target year, then averaged over years with equal weight: Brier score (primary), log loss with probabilities clipped to [0.01, 0.99], area under the ROC curve. Over all years pooled: reliability table in ten bins [0.0, 0.1), …, [0.9, 1.0], expected calibration error over the bins that are not empty, and calibration intercept and slope from a logistic fit on the forecast log-odds, with probabilities clipped to [0.0001, 0.9999] and left out for models with at most two different values. For intervals: how often the yearly retention rate falls inside the stated 80% range.

**Baselines.** All are fitted only on transitions known at `as_of`.

| Id | Baseline |
|---|---|
| B0 | Persistence: 0.99 if it took part last year, else 0.01 |
| B1 | State base rate: (returns + 1) / (transitions + 2), over all earlier transitions of incumbents, or of dormant organisations |
| B2 | Smoothed streak base rate: retention by current streak (1, 2, 3, 4, 5, 6+) or by years absent (1, 2, 3, 4, 5+), Beta prior centred on B1 with weight 10 |
| B3 | Small logistic model: took part last year, log(1+streak), log(1+total years), standardised, ridge penalty 1 |

**Competitors**, replayed for past years by `benchmarks/replays.py` on the same history. Windows that would reach before 2009 are cut there.

| Id | Tool | Method | Judged by |
|---|---|---|---|
| C1 | git-into-gsoc 0.30.0 | Order from its published formula: 0.4 × share of the last five years attended + 0.3 × min(1, log2(1 + projects last year) / log2(26)) + 0.3 × readiness. Readiness cannot be known for past years and is held constant | AUC |
| C2a | ChetanDevv06/gsoc-2027-org-predictor | Its gradient boosting model with its own window: history from 2016, training targets from 2020. Targets 2021 to 2026 | Brier |
| C2b | the same | The same model with all history from 2009 and all earlier targets, which is more than it uses itself. Categories and technologies before 2016 are passed as missing | Brier |
| C3 | starDust1703/Orglytics | Balanced logistic regression on four yearly flags, fitted on the one transition before the target | Brier |
| C4 | hemant-rgb/gsoc-2027-radar | Order from its point rule, without the 20 points for the author's own technology stack, for the organisations it lists: at least three of the last five years, and one of the last two | AUC |
| C4x | the same | The same order for every incumbent, which the tool itself does not offer | AUC |
| C5 | AmrendraTheCoder/orgscout | Order from its reliability part: the n ≤ 5 last years attended, weighted 1 to n from old to new, divided by n(n+1)/2, for every organisation of those years | AUC |
| C6 | bhanu2006-24/GSOC-planner | The percentages it shows for 3, 2, 1 or 0 of the last three years attended: 95, 75, 50, 25. Its years are fixed in the code and are moved to the three before the target | Brier |

C1, C4, C4x and C5 give an order and no probability, so they are judged by the AUC of that order. A logistic fit of the outcome on the score, on earlier transitions, also turns the order into a probability. Its Brier score is shown for information and decides nothing. For C1, C4 and C4x that fit uses origins from 2016 on, when project counts begin. C1 and C4x are compared on incumbents. C2 to C6 are also compared on dormant organisations and on both together. Radar and the tool are always scored on the same organisations, those the tool covers, and the share it covers is reported. 10billionpercent/gsoc-predictor is left out: its published model estimates a different label and covers front-end organisations only. Any further predictor is added through `AMENDMENTS.md` before it is run.

**Registered Radar model (v1).** Two ridge logistic regressions, one per stratum, refitted for each target year on earlier transitions only.

- Incumbent features: log(1+streak), log(1+total years), first-ever year flag, share of the last five years attended, log(1+projects last year), zero-projects-last-year flag, change in log project count from the year before (0 if absent then), share of organisation's years with a gap, retention rate of the latest transition minus the long-run rate.
- Dormant features: log(years absent), log(1+total years), longest streak, log(1+projects in its last year), returned-before flag, share of its first-to-last span attended.
- The long-run retention rate is the mean of all yearly rates known, the latest included. Features are standardised on the training rows. A missing value takes the training mean. A column that had one value in all training rows is ignored in the forecast.
- Training rows are weighted by 0.5^(age/h), where a transition from year t to t+1 has age (Y−2) − t.
- Penalty λ ∈ {0.3, 1, 3, 10, 30} and half-life h ∈ {3, 6, 12, ∞} years are chosen for each target year by the mean yearly log loss of one-step-ahead forecasts on the preceding years from 2013 on. These forecasts include the coefficient uncertainty described below, without the year effect. Ties go to the larger λ, then the larger h. They use the identities known at Y−1. No choice uses the target year or later.
- Year effect: for each finished year from 2013 on, the shift in log-odds that would have made that year's one-step-ahead total right, estimated with a normal prior of standard deviation 2, which shrinks it by a known factor k. The variance of the effect is (Σ shift² − Σ expected sampling part 4k(1−k)) / Σ k², never below zero. With fewer than three finished years the standard deviation is set to 0.3.
- Uncertainty of a forecast: year effect plus coefficient uncertainty from the penalised information matrix, both on the log-odds. The reported probability is the mean of that distribution (probit approximation). The reported range is its 10th to 90th percentile.
- Range for the yearly retention rate: 10th to 90th percentile of 4,000 simulated years. Each has one year effect and one draw of the coefficients, both shared by all incumbents, and organisations that then return or not on their own.

**Number of first-timers.** Mean of the last five yearly counts, with an 80% interval of ± 1.533·s·√1.2, where s is their standard deviation (t distribution, 4 degrees of freedom).

**Development and hold-out.** Any later version may be designed only on target years 2013 to 2021. Target years 2022 to 2026 are the hold-out. The ledger counts every forecast run that included them, and each result states how many came before. The v1 result stays in every report. v1 was fixed before any real data was fitted, so all ten years count for it. A claim for a later version uses the years 2022 to 2026 only. Five years are few: an exact sign-flip test over them cannot give a p-value below 0.0625, and the text says so wherever such a claim is made.

**Claim rule.** Radar beats a baseline, or a tool that states probabilities, on a stratum if, over the target years it can be run for, the mean paired yearly Brier difference favours Radar, the 95% t-interval over years excludes zero, and the improvement is at least 2% of the other's Brier score. Against a tool that gives an order, the same is asked of the yearly AUC: the 95% t-interval of the paired difference excludes zero and the mean gain is at least 0.01. "Better forecasts than simple baselines" needs the rule against each of B0, B1, B2 and B3 on incumbents. "Better forecasts than tool X" needs it against X on incumbents. The same rule turned round says that Radar is worse. Each claim names the one method it was tested against. No correction for the number of comparisons is made, and the report says so. A sentence about all baselines or all tools needs every single comparison to pass. If it fails, the text says the model adds nothing measurable over the best baseline, and the simpler model is used.

**Leakage tests, required to pass before any result counts.** (a) The forecaster receives an `AsOfView` and has no route to the store. (b) Planting rows dated after `as_of` leaves every forecast byte-identical. (c) Deleting all data for years ≥ Y, before identities are worked out, leaves the forecast for Y byte-identical. (d) Shuffling the target year's outcomes leaves the forecast for Y byte-identical.

## 4. Prospective test, 2027

- Radar's 2027 forecast for every candidate is written, hashed and committed on 2026-12-26 or as soon as the leakage tests pass, and never edited. Later versions are separate files. The baselines B0 to B3 are frozen on the same day.
- On the same day, the complete 2027 output of each competitor that has one is recorded with its command, commit and hash.
- After Google publishes the list on 2027-02-18, its records are linked by the frozen identity rules and the frozen `identity_overrides.json`. No link is added by hand afterwards. Renames that this misses are listed. Tools that state probabilities are scored by Brier score, log loss and AUC, tools that give an order by AUC, each on the organisations it covers.
- This is one year. Section 3's claim rule does not apply to it. It is reported as one result.

## 5. Theme forecast

- **Question.** For an organisation with archived projects in both Y−1 and Y, which of the 44 themes in `src/gsoc_radar/data/themes.json` appear among its year-Y projects? Forecast on 25 December of Y−1.
- **Target years** 2018 to 2026, nine years. Project lists begin in 2016, so 2016→2017 is the first transition to train on. Unit of uncertainty: years.
- **Metrics.** Brier score over organisation-theme pairs, computed per year and averaged over years (primary). Recall of true themes among the five highest probabilities, ties broken by theme name, averaged over the returning organisations with at least one true theme in Y, then over years with equal weight.
- **Baselines.** T0: last year's themes, 0.95 or 0.05. T1: (years with the theme + 2g) / (years with projects + 2), over all the organisation's years up to Y−1, where g is the share of organisations with that theme last year.
- **Radar model.** One ridge logistic regression over all pairs, λ = 1, features standardised: present last year, T1's value, g, change in g from the year before (0 if there is none), share of last year's projects with the theme, log(1 + projects last year).
- Roadmaps and maintainer discussions have no dated archive we can replay for nine years. If Radar shows such signals, they are labelled "not backtested" and do not change the probability.
- **Claim rule** as in section 3 for Brier scores, against both T0 and T1. Until it is met, the tool itself shows T1.

## 6. Repository measurements

**Newcomer group.** Repositories: root-project/root, lfortran/lfortran, TheHPXProject/hpx, vgvassilev/clad, AIDASoft/podio, p4lang/behavioral-model. Window: pull requests opened from 2026-06-01 to 2026-12-19, both days included, in UTC.

- *Reference.* `reference_newcomers.py` was written by another provider's model that had not read Radar's measurement code. It uses GitHub's REST and search interfaces, Radar uses GraphQL. It runs first, `run_repositories.py` right after it, and Radar reports each group as it stood when the reference read that repository.
- *Definitions.* A newcomer pull request is the earliest pull request, by number, that its author has opened in that repository, if it was opened in the window. "Answered by a maintainer" means that someone other than the author, and not a bot, merged it, closed it at any time (also if it was opened again), or left a comment or review while listed as owner, member or collaborator.
- *Bots.* Accounts that GitHub marks as bots, and the accounts and login endings in `src/gsoc_radar/data/service_accounts.json`, which GitHub lists as ordinary users. Both programs read that list. Bots are neither newcomers nor maintainers.
- *Accounts that cannot be checked.* Pull requests of deleted accounts, and of accounts that the search does not find, are listed and not counted. Members of the owning organisation stay in the group and are listed.
- *Metrics.* Exact agreement on group size, merged, closed unmerged, still open, and answered by a maintainer. Every pull request that only one of the two has is listed and looked at by hand.
- *Competitors.* rabbive/contrib-scout is the only audited tool that rebuilds a newcomer group and states its merge rate. Its census runs over the same days with its option for the exact group (`run_rival_rates.py`). It counts pull requests closed in the window, so the absolute error is given against both merged / opened and merged / closed of the reference. Tools that report merge rates of outsiders measure something else and are not scored here.

**Changed signals.** The detector compares newcomers of the last 28 days with those of the 180 days before, by one-sample log-rank count with a negative binomial reference, for answers and merges, up and down. A pull request that was closed without a merge stays in the merge comparison, because otherwise a project that turns everyone away at once would look as if nobody had waited. The detector alerts below 0.003. That level was chosen on simulated repositories only (`simulate_signals.py`: 0.05 to 0.22 false alarms per half-year, an end of answers found within 30 days in 57% to 100% of the runs, a project that turns everyone away in 0% to 92%, depending on the number of newcomers). Positive case: lfortran/lfortran, policy change on 2026-10-14. Pass if an alert for fewer answers or fewer merges is dated within 30 days after the change when the data is replayed every Saturday from 2026-07-04 to 2026-12-19. False alarms: alerts on the other five repositories over the same dates, each checked by hand for a documented cause. All alerts are listed, explained or not.

**Umbrella mapping.** Which repository did an archived project of 2022 to 2026 work on?

- *Truth.* The `owner/name` in the project's code link, if the link is any github.com address below a repository. A fork is replaced by its root parent. Left out: repositories that no longer exist, and repositories owned by a personal account that only one project links to, because those are usually a contributor's own report.
- *Split.* Test set: projects whose SHA-256(id) in hex starts with 0 to 3. Their links are hidden from every method, and the known links are cleaned without looking at them. All other links may be used, whatever their year.
- *Methods.* M0: the organisation's most linked repository, ties by name. M1: the longest repository name of that organisation found in the title, else M0. Radar: a conditional logit over the candidates with the eight features named in `repo/mapping.py` (share of the organisation's links, linked at all, name in title, name in summary, words shared with the description, words shared with past projects of the repository, language, log stars), ridge penalty 1, fitted on the known links. All methods choose from the same candidates: repositories linked outside the test set, and the public non-fork repositories of the GitHub organisation accounts behind those links, at most the 300 with most stars per account.
- *Metrics.* Top-1 and top-3 accuracy over all test projects. No answer counts as wrong. The share of test projects whose repository is not among the candidates is reported.
- *Claim rule.* The 95% interval of the paired top-1 difference to M1 excludes zero. It comes from 5,000 bootstrap samples of whole organisations, each project weighted alike.

## 7. Policy extraction

**Projects.** LLVM, CGAL, VideoLAN, ns-3, MariaDB, CERN-HSF ROOT, OpenCV, pgRouting, HPX, P4 Language Consortium. `run_policy.py` lists the repository of each. Projects that live on a GitLab server are read there by the tools that can, and at their official GitHub mirror by the others. pgRouting takes part through OSGeo.

**Answer key.** A model of another provider writes `policy_key.json` from the primary documents: the contribution guide, AI policies, pull request template, the ideas page for 2026, and the guidance for applicants that these link to. It does not see Radar's code or answers. Every label except "not stated" comes with the sentence that decides it and its address. The key is complete and hashed before Radar reads any of these projects.

**Labels.**

| Label | Meaning for AI use | Meaning for contact before applying |
|---|---|---|
| banned | People must write it themselves. Exceptions for grammar, translation or understanding code do not change that | Asks not to be contacted before a date, or at all |
| restricted | Accepted only under a condition that is about AI | Only through stated channels, with some of the mentors, or after a stated step |
| allowed | Accepted with no more than the duties every contribution has | Applicants are invited to talk to mentors or the community first |
| mentioned | The topic comes up without a rule that answers the question | the same |
| not stated | The pages say nothing about it | the same |

The topics are AI for code, for pull request text and for the GSoC proposal, disclosure of AI use (required, mentioned, not stated), and early contact. A duty to disclose does not make AI use "restricted". A bare duty to disclose AI code makes the label for code "mentioned". If official pages disagree, the strictest counts. Rules made for GSoC applicants count. Google's own rules do not.

**Score for Radar.** Agreement on 50 labels. A label other than "not stated" agrees only if at least one quotation behind it stands word for word at its address, compared as words without markup. Every quotation that does not stand there, or whose address does not exist, counts as two further errors. A server that cannot be reached is tried twice and then listed. Radar gets the repository and the ideas page that Google's archive lists for 2026, and nothing else. The score of answering "not stated" to everything is shown beside it.

**Other tools** (`policy_rivals.py`). Four tools read such rules: git-into-gsoc, ahmad-punch/contrib-scout, freesialuo/contrib-scout and xblwh/contrib-scout. Only ahmad-punch's gives labels, for code and disclosure, and is compared with Radar on those two. Its "disclose" stances say nothing about permission, so "allowed" and "mentioned" are both accepted for code. For all tools and Radar: the share of the AI rules in the key whose text the output shows, which means eight words in a row of the key's quotation or all of a shorter one, next to the length of the output. A tool that prints whole files will do well here and leaves the reading to the user. The report says so. Quotations are checked for them as for Radar.

This is a count over ten projects. No claim of being better is made from it, only the counts are given.

## 8. Head-to-head agent tasks

- **Tasks** are in `tasks/tasks.json`, profiles in `tasks/profiles.json`. Both were written before any arm was run. B1, B2 and B3 were chosen because competitors are likely to win them. R1, R3 and R5 ask an open question, because the fuller wording of R2, R4 and R6 names things that Radar reports.
- **Arms.** A0: the agent with a shell that has `curl`, `git` and `python`, and no GSoC tool. A1: the same plus git-into-gsoc. A2: the same plus rabbive/contrib-scout. A3: the same plus GSoC Radar. Every arm gets its tool's own documented agent instructions, word for word, and nothing else. All tools are used through their command line, no MCP server is attached for any of them. The pinned versions, the one-time setup that each tool's documents ask for, and the instruction files are in `agents/arms.json`. Setup happens before the clock starts. Its time and size are reported. Radar's setup downloads Google's archive, git-into-gsoc ships its data, contrib-scout has none. That is an advantage of the tools that have data, and it is stated next to the results.
- **Same conditions.** Same model and settings, same sandbox, same network access, same GitHub quota, same system prompt, same day where the quota allows it. The model is Claude Sonnet 5.5 at high effort, run by `agents/run_tasks.py`. Its only tool is a shell in the sandbox (`agents/box_shell.py`). Each run starts from a fresh copy of the arm's workspace. The arms take turns, starting one further each time. After 60 commands or 20 minutes every further command is refused and the agent has to answer. After 25 minutes it is stopped. A second model family, OpenAI's default model in Codex CLI on the day, repeats R1, R4, B2 and P1, one run per arm, to check that the ranking does not depend on the model.
- **Quota.** Every arm uses the same token without scopes if the user supplies one, otherwise none. Each run waits until the quota of the hour is full (at least 58 of 60 requests, or 1,000 with a token). Without a token fewer tasks may be run, in the order R1, B2, P1, F1, R2, B1, D1, B3, R3, R4, R5, R6, for all arms equally. A claim still needs the full set.
- **Failures.** A run that crashes, times out or hits its limit is scored on what it had written. If nothing was written, every scale is 0. A run is repeated only under rule 7 of section 2.
- **Repeats.** Two runs per arm and task. More if time allows, for every arm equally.
- **D1 repository.** Among GitHub repositories with at least three archived projects from 2022 to 2026, a primary language of C, C++, Java, Go, Python or Rust, a repository size under 60 MB on the GitHub API, and not archived: the first three in order of SHA-256 of the lower-case owner/name (`agents/pick_repositories.py`). The list is computed and logged before D1 is run. The first repeat uses the first repository, the second repeat the second. The third replaces one that has disappeared.
- **Judging** (`agents/judge.py`). Every arm is told not to name tools, local paths or record numbers. What is left of tool names, commands, paths, record numbers and model names is removed from the outputs. Order is shuffled with a recorded seed. Two judges from two providers other than the author's, OpenAI and Google, score each output with `tasks/rubric.md`, without seeing each other. They work without tools: Codex in a read-only empty folder, Antigravity with every permission denied. A reply whose event log shows any tool step is thrown away and asked again. Outputs are scored first, then ranked. The total of an output is the mean of its five scales. For B3 the judges get the list of planted flaws, for P1 the answer key of section 7. One of the judges is of the same family as the second model. That is stated next to those results.
- **Evidence check** (`agents/claims.py`, `agents/measures.py`). From each output, up to eight (sentence, link) pairs with at least four words besides the link are drawn without replacement with a recorded seed. Each source is opened, on GitHub, GitLab and Google's site through the file or data behind the page. The OpenAI judge labels each pair supports, contradicts or not found, from the fetched text, in shuffled order and without the run or the arm. Its labels count. The Google judge labels a quarter of them, chosen by hash, and their agreement is reported. A source that cannot be opened counts as not supporting. Metric: share of the drawn pairs that are supported. Sentences that hold a number or a quotation and no link are counted separately. A3 is not excused for claims that cite its own database: the original source must be cited.
- **Freshness.** Every issue in an output is checked right after the run by `benchmarks/check_issue.py`, which shares no code with Radar. The issues that count are those that both judges list as offered for a start. Free means: open, unassigned, not locked, no open pull request that mentions it or is linked to it, and nobody asked for it or was given it in the comments of the last 60 days without giving it back. Metric: share truly free. An issue that is not free counts against the arm whether or not the arm gave a caveat. An answer that offers no issue has no share, and the number of such answers is reported.
- **Cost.** Input, cached input and output tokens, tool calls and wall time for the whole task, from the agent's own usage report.
- **Claim rule.** Repeats are averaged within a task. For each measure: mean paired difference over the tasks where both arms have a value, with a 95% t-interval over tasks. "Better at recommendations" means the total, averaged over the two judges, with an interval that excludes zero over R1 to R6 and both judges agreeing in direction. A claim about all tasks needs the same over all twelve. Evidence support, freshness and cost need an interval that excludes zero over at least six tasks with a value in both arms. Only the first model family counts for a claim. The same rule turned round says that Radar is worse.

## 9. Speed

Same machine, plugged in, no other heavy job, same quota state, inside the sandbox, with the clock inside too. The commands are in `speed.json`, the runner is `run_speed.py`. Runs of the tools are interleaved. Every cold run works on a new copy of the workspace as it was right after the documented setup, with the tool's web cache emptied. The warm run that follows uses what the cold one left. Measured: start-up (`--help`), organisation lookup, participation history of one organisation, 2027 estimate for all organisations where offered, issue search in one repository, pull-request statistics for one repository, MCP initialise plus tool list. Seven runs each, median and full range. Only operations that both tools offer are compared. The tools do not do the same work for the same question, for example a local archive against a page read from Google each time. `speed.json` says where. Claim rule: no overlap between the two ranges.

## 10. What this protocol cannot show

- The archive holds only accepted organisations and projects that passed. Rejected applications, applicant numbers and failure rates are unknown. No acceptance rate for contributors is computed or implied.
- Google can edit old entries of its archive. The backtest reads the archive as it is today and cannot tell what an entry said in the past.
- Ten target years give wide intervals. A small real improvement may not reach the claim rule.
- Judges are language models. Agreement between two of them is not proof of usefulness to people.
- The author of Radar chose the tasks and profiles. The outside review looked for tasks that favour Radar, and three were reworded for that reason, but the choice stays the author's.
- Competitors change. Results hold for the pinned commits and the run date.
