# Results

What was measured, against what, and how it came out. Losses are listed like everything else.

The rules were fixed in [PROTOCOL.md](../benchmarks/PROTOCOL.md) before Trackr made its first forecast or read its first repository for a benchmark. Every later change is in [AMENDMENTS.md](../benchmarks/AMENDMENTS.md), with the results that had been seen by then. The tables below are written by `docs/results_page.py` from the files in [benchmarks/results](../benchmarks/results), and a test fails if a number here differs from its file.

"Better" means that the rule of the protocol is met: the 95% range of the difference leaves out zero and the gain has a minimum size. Everything else is called "no measurable difference". Many comparisons were made and no correction for their number was applied.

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

Data: [judging](../benchmarks/results/agent-judging-2026-12-27T084525Z.json), [forecast](../benchmarks/results/forecast-2026-12-26T052558Z.json), [claims](../benchmarks/results/forecast-claims-2026-12-27T033201Z.json), [interests](../benchmarks/results/interests-2026-12-27T161200Z.json), [themes](../benchmarks/results/themes-2026-12-26T045220Z.json), [mapping](../benchmarks/results/mapping-2026-12-27T040343Z.json), [repositories](../benchmarks/results/repositories-2026-12-26T051409Z.json), [policy](../benchmarks/results/policy-2026-12-26T053227Z.json)

<!-- end -->

## Do agents give better advice with it?

**No. In the first round, the answers made with Trackr were on average the worst of four.**

Claude Sonnet 5.5 worked through twelve tasks four times: without a tool, with two other tools and with Trackr. Six tasks ask for a recommendation for an invented person. The others are a beginner's first week, three free issues, the review of a flawed proposal, one repository in depth, the chances of eight organisations and the rules of six projects. A model from OpenAI scored every answer from 0 to 4 on five scales. It was not told which tool had been used.

<!-- table agent-scales -->

| Answers with | Relevance | Support | Usability | Honesty | Correctness | Average | Trackr minus it, 12 tasks | Trackr minus it, 6 recommendations |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| no tool | 3.75 | 3.08 | 3.25 | 3.42 | 2.58 | 3.22 | -0.62 (-1.04 to -0.19) | -0.77 (-1.13 to -0.41) |
| anandkaranubc/git-into-gsoc | 3.58 | 3.00 | 3.08 | 3.58 | 3.00 | 3.25 | -0.65 (-0.94 to -0.36) | -0.80 (-1.10 to -0.50) |
| rabbive/contrib-scout | 3.33 | 3.25 | 3.25 | 3.25 | 2.67 | 3.15 | -0.55 (-1.01 to -0.09) | -0.83 (-1.11 to -0.55) |
| **Trackr** | 3.00 | 2.50 | 2.67 | 2.83 | 2.00 | 2.60 |  |  |

Data: [judging](../benchmarks/results/agent-judging-2026-12-27T084525Z.json)

<!-- end -->

The protocol asks for two rounds and two judges before anything is claimed in either direction. The second round has not been run, and the second judge, a Google model, had no quota left. The one round points the same way against all three others, and every 95% range in the table lies below zero.

What the judge held against Trackr's answers:

- exact chances without the record they rest on
- pages for 2027 that were already public and that Trackr had not read
- issues that waited for other work or whose fault was disputed, and comments that Trackr had not read
- a first week with more work than the person has hours
- conditions of the person, such as exams, that the answer did not take up
- the rule of one project given for a whole umbrella organisation
- general advice that contradicts the project's own guide
- chances and stipends that the task had not asked for

The judge also counted the limit of two proposals as an error, although [Google's page](https://developers.google.com/open-source/gsoc/help/student-advice) states it. The scores stay as they were given.

Four things were counted. A separate program looked up every issue right after the run. The judging model read linked pages and said whether they support the sentence beside them. Tool calls, tokens and seconds come from the logs.

<!-- table agent-measures -->

| Average per task | no tool | anandkaranubc/git-into-gsoc | rabbive/contrib-scout | **Trackr** |
| --- | --- | --- | --- | --- |
| Offered issues that were really free | 61% | 83% | 75% | 94% |
| Checked sentences that their link supports | 75% | 71% | 68% | 66% |
| Tool calls | 24 | 22 | 24 | 15 |
| New input tokens | 52,406 | 46,553 | 43,317 | 26,248 |
| Input tokens read again from the cache | 652,286 | 701,271 | 968,254 | 203,639 |
| Output tokens | 16,573 | 13,827 | 18,408 | 9,741 |
| Seconds | 203 | 323 | 484 | 446 |

Data: [measures](../benchmarks/results/agent-measures-2026-12-27T131606Z.json)

<!-- end -->

Of the issues that Trackr's answers offered as free, more really were. The gain over no tool is 33 points (1 to 65) on eight tasks. Trackr's answers also took the fewest tokens. This is the same single round, so none of it is claimed.

### Why they were worse

The stored runs of this round were read once more after the result. What follows explains these runs. It is no measurement.

| Average of the six recommendation tasks | no tool | anandkaranubc/git-into-gsoc | rabbive/contrib-scout | Trackr |
| --- | --- | --- | --- | --- |
| Commands | 26 | 28 | 28 | 19 |
| Characters that the agent read | 108,510 | 101,889 | 76,062 | 46,581 |

1. **The main command gave no answer in four of six tasks.** `recommend` took longer than the five minutes that a command may last, and it printed nothing before its end. The agents went on with single lists, some of which covered 3 to 10 days over the holidays.
2. **Eleven calls were lost to rejected input**, such as "Türkiye" as a country, a profile in a JSON file and an entry for experience.
3. **The agents opened fewer pages themselves**, so they knew less about the projects.
4. **Part of what Trackr told them was weak**: chances without their record, a blocked issue, a disputed one, and an organisation whose chat needs an invitation as the first choice.
5. In five of these six tasks the judge also counted the limit of two proposals as an error, which it is not.

Trackr was repaired with these reasons in view ([notes 8 to 12 and 14](../benchmarks/AMENDMENTS.md)). `recommend` answers after 100 seconds with what it has, accepts these inputs, reads the pages for 2027, puts issues with open questions last, and leaves out lines that say nothing. **Whether agents now give better advice is not known.** These twelve tasks cannot show it any more, because the repairs were tried on them. The next section measures the command itself.

## The repaired version, measured separately

This test is separate from the benchmark above and changes none of its results. Its [plan](../evaluations/repaired-2026-12/PLAN.md) was committed before the first run. On 27 December 2026 the version that the agents had used (`97ad668`) and the repaired one (`f6032f1`) each ran `recommend` for eight invented people who had not been used for the repairs. Every run counts. `python evaluations/repaired-2026-12/totals.py` prints the table.

| Eight people | Version of the comparison | Repaired version |
|---|---:|---:|
| Answers within 120 seconds | 4 of 8 | 8 of 8 |
| Answers within 300 seconds | 8 of 8 | 8 of 8 |
| Time for an answer, median | 117 s | 42 s |
| Organisations with a measured repository | 16 of 16 | 24 of 24 |
| Offered issues that were free | 26 of 28 | 39 of 39 |
| Offered issues with something to clear up first | 10 of 28 | 0 of 39 |
| Repositories without a push for 90 days | 7 of 24 | 0 of 24 |
| Organisations with a sentence or page about 2027 | 0 of 16 | 7 of 24 |
| Organisations with a date or rule for first contact | 10 of 16 | 16 of 24 |
| Organisations with a task before applying | 0 of 16 | 2 of 24 |
| Inputs accepted, of four that agents had lost | 0 of 4 | 4 of 4 |
| Length of an answer, mean | 4,419 characters | 8,264 characters |
| All issue links in the answers, free | 26 of 28 | 40 of 43 |
| All issue links in the answers, with something to clear up | 10 of 28 | 3 of 43 |

**What got worse.** An answer is 87% longer. It names three organisations where the old version named two, and it has a quarter more text for each of them. The share of organisations with a date or rule for first contact hardly changed.

**A correction.** The plan counts offered issues, and the program took every issue link in an answer for one. Four links of the repaired version were something else: a page it had read about 2027, in two answers, and two links in quoted comments of maintainers. The rows on offered issues leave these four out, and the last two rows count every link.

**What this does not show:**

- Whether the recommended organisations suit these people better. Nobody judged that.
- Whether an agent now gives better advice.
- Whether the slow answers of the comparison are gone in every setting. There `recommend` missed five minutes in four of six tasks, in a sandbox and beside other agents. Here the old version stayed below five minutes every time.
- An effect of the order. The old version always ran first. Each version had its own store, so nothing was shared on the test machine.
- Faults that the check shares with Trackr. The rules that call an issue free come from the same author, in separate code.

Two tests with agents are open. The repeat with a second model family ended without an answer on 27 December, because the provider's usage limit was reached, and none of its 16 runs is counted. A [small test of the repaired version](../evaluations/repaired-2026-12/AGENTS.md) has a plan and no result yet.

## Will an organisation take part?

The forecast is made as of 25 December for the next year. Organisations that took part last year are the headline, because the others rarely come back and are easy to get right. The score is the Brier score, the mean squared distance between chance and outcome. Lower is better, and always saying 50% gives 0.25.

**Target years 2022 to 2026**, which were kept out of the design of version 2:

<!-- table forecast-models -->

| Method | took part last year | away last year | both |
| --- | --- | --- | --- |
| **Trackr, version 2** | 0.156 | 0.031 | 0.065 |
| Trackr, version 1.1 | 0.156 | 0.031 | 0.065 |
| B3, small regression on streak and years | 0.163 | 0.038 | 0.072 |
| B2, return rate at the same streak length | 0.165 | 0.033 | 0.069 |
| B1, average return rate | 0.185 | 0.038 | 0.079 |
| B0, same as last year | 0.230 | 0.038 | 0.091 |

Data: [forecast](../benchmarks/results/forecast-2026-12-26T052558Z.json)

<!-- end -->

Differences per year with their 95% range:

<!-- table forecast-differences -->

| Version 2 minus | took part last year | away last year | both |
| --- | --- | --- | --- |
| B3 | -0.0074 (-0.0171 to +0.0023), no measurable difference | -0.0063 (-0.0072 to -0.0053), Trackr better | -0.0067 (-0.0092 to -0.0043), Trackr better |
| B2 | -0.0085 (-0.0250 to +0.0080), no measurable difference | -0.0014 (-0.0032 to +0.0005), no measurable difference | -0.0035 (-0.0083 to +0.0012), no measurable difference |
| B1 | -0.0287 (-0.0449 to -0.0125), Trackr better | -0.0072 (-0.0094 to -0.0050), Trackr better | -0.0133 (-0.0185 to -0.0080), Trackr better |
| B0 | -0.0739 (-0.1213 to -0.0265), Trackr better | -0.0068 (-0.0103 to -0.0033), Trackr better | -0.0258 (-0.0407 to -0.0109), Trackr better |

Data: [forecast](../benchmarks/results/forecast-2026-12-26T052558Z.json)

<!-- end -->

On organisations that took part last year, the model adds nothing measurable over a small regression or over a table of return rates. It uses two facts there, no more than the regression does. Five years are few: the most careful test possible with five years (an exact sign-flip test) cannot give a p-value below 0.06, whatever the result.

The first version was a loss. Its first run scored 0.227 on these organisations over ten years, worse than all rules except "same as last year", because one step of the calculation ran away in two years. The repaired version 1.1 was no better than B3, so version 2 was designed with fewer facts on the years up to 2021. All runs are in the results folder.

### Against other tools

Eight methods from six tools were rebuilt and run on the same past years. Tools that state chances are judged by the Brier score, tools that only give an order by the AUC, which is the chance that a returning organisation is placed above one that stays away. Trackr and the tool are always scored on the organisations that the tool covers.

<!-- table forecast-tools -->

| Tool | Organisations | Judged by | Trackr | Tool's method | Outcome |
| --- | --- | --- | --- | --- | --- |
| git-into-gsoc, its ranking formula | took part last year | AUC | 0.734 | 0.724 | no measurable difference |
| ChetanDevv06/gsoc-2027-org-predictor, as it trains itself | took part last year | Brier score | 0.156 | 0.172 | no measurable difference |
|  | away last year | Brier score | 0.060 | 0.067 | Trackr better |
|  | both | Brier score | 0.101 | 0.113 | Trackr better |
| the same, with all years from 2009 | took part last year | Brier score | 0.156 | 0.169 | no measurable difference |
|  | away last year | Brier score | 0.031 | 0.034 | Trackr better |
|  | both | Brier score | 0.065 | 0.071 | Trackr better |
| starDust1703/Orglytics | took part last year | Brier score | 0.156 | 0.179 | Trackr better |
|  | away last year | Brier score | 0.089 | 0.119 | Trackr better |
|  | both | Brier score | 0.125 | 0.151 | Trackr better |
| hemant-rgb/gsoc-2027-radar, for the organisations it lists | took part last year | AUC | 0.725 | 0.672 | Trackr better |
|  | away last year | AUC | 0.640 | 0.560 | no measurable difference |
|  | both | AUC | 0.810 | 0.753 | Trackr better |
| the same, its order for all | took part last year | AUC | 0.734 | 0.716 | no measurable difference |
| AmrendraTheCoder/orgscout, its reliability part | took part last year | AUC | 0.734 | 0.686 | no measurable difference |
|  | away last year | AUC | 0.773 | 0.730 | Trackr better |
|  | both | AUC | 0.900 | 0.865 | Trackr better |
| bhanu2006-24/GSOC-planner | took part last year | Brier score | 0.156 | 0.172 | no measurable difference |
|  | away last year | Brier score | 0.031 | 0.109 | Trackr better |
|  | both | Brier score | 0.065 | 0.126 | Trackr better |

Data: [claims](../benchmarks/results/forecast-claims-2026-12-27T033201Z.json)

<!-- end -->

These are the tools' forecasting rules, rebuilt for past years, and not the tools as a whole. Two parts could not be replayed: the readiness value of git-into-gsoc, and the points that hemant-rgb's rule gives for its author's own technologies.

### Do the chances mean what they say?

All ten target years, 2017 to 2026, for organisations that took part the year before. Version 2 was designed on five of these years.

<!-- table reliability -->

| Forecast between | Cases | Average forecast | Took part again |
| --- | --- | --- | --- |
| 0.2 to 0.3 | 1 | 30% | 0% |
| 0.3 to 0.4 | 11 | 37% | 36% |
| 0.4 to 0.5 | 102 | 47% | 45% |
| 0.5 to 0.6 | 312 | 55% | 55% |
| 0.6 to 0.7 | 381 | 66% | 71% |
| 0.7 to 0.8 | 480 | 75% | 77% |
| 0.8 to 0.9 | 485 | 85% | 89% |
| 0.9 to 1.0 | 179 | 93% | 94% |

Data: [forecast](../benchmarks/results/forecast-2026-12-26T052558Z.json)

<!-- end -->

The stated 80% range for the share of organisations that return held the truth in ten of ten years. The range for the number of first-time organisations held it in seven of ten.

### 2027

The forecasts for 2027 were frozen on 26 December 2026: [version 2](../benchmarks/results/forecast-2027-2026-12-26T052752Z.json) and, as the first registered one, [version 1.1](../benchmarks/results/forecast-2027-2026-12-26T045528Z.json). The 2027 output of five other tools was recorded the same day. All of it will be scored when Google publishes the list on 18 February 2027.

## Which organisation fits these interests?

2,152 projects of 2025 and 2026 from 194 organisations. The topic tags of an accepted project stand for the interests of its contributor. Organisations were put in order with what was public in the December before, 265 of them for 2025 and 250 for 2026. The table shows how often the one in which the project was done came near the top.

<!-- table interests -->

| Method | First | Among the first five | Among the first ten | Trackr's gain in the first five |
| --- | --- | --- | --- | --- |
| **Trackr** | 35% | 60% | 68% |  |
| past projects alone, as Trackr did before | 32% | 56% | 65% | +3.5% (+1.7% to +5.3%) |
| search in the names and topics of organisations | 19% | 37% | 46% | +22.9% (+19.2% to +26.5%) |

Data: [interests](../benchmarks/results/interests-2026-12-27T161200Z.json)

<!-- end -->

This test came last. Trackr had lost the agent tasks by then, and an example had shown that the topics an organisation names on Google's site were not used. The new rule was chosen on 2023 and 2024 and registered before the test was run on 2025 and 2026 ([note 10](../benchmarks/AMENDMENTS.md)).

The tags were written for one project, so they are more exact than what most people say about their interests. And an organisation that is found is not yet good advice.

## Which themes?

44 themes, organisations with projects in both years, target years 2018 to 2026.

<!-- table themes -->

| Method | Brier score | Real themes among the first five | Years Trackr was better |
| --- | --- | --- | --- |
| **Trackr** | 0.0989 | 44% |  |
| T1, how often the organisation had the theme | 0.1038 | 43% | 9 of 9 |
| T0, same as last year | 0.1400 | 34% | 9 of 9 |

Data: [themes](../benchmarks/results/themes-2026-12-26T045220Z.json)

<!-- end -->

The chances are better. The five most likely themes are not: that share is the same as for the simple rule.

## How newcomers fare

First pull requests opened from 1 June to 19 December 2026. The reference program was written by another provider's model that had not seen Trackr's code, and it uses other GitHub interfaces.

<!-- table newcomers -->

| Repository | First pull requests | Merged | Closed | Open | Answered by a maintainer | Agrees with the reference | contrib-scout: first-timers, merge rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| root-project/root | 78 | 40 | 28 | 10 | 63 | all five numbers | 81, 65% |
| lfortran/lfortran | 42 | 9 | 10 | 23 | 10 | all five numbers | 20, 55% |
| TheHPXProject/hpx | 42 | 27 | 9 | 6 | 32 | all five numbers | 37, 76% |
| vgvassilev/clad | 37 | 11 | 13 | 13 | 35 | all five numbers | 30, 40% |
| AIDASoft/podio | 12 | 5 | 0 | 7 | 8 | all five numbers | 8, 75% |
| p4lang/behavioral-model | 13 | 7 | 2 | 4 | 8 | all five numbers | 14, 36% |

Data: [repositories](../benchmarks/results/repositories-2026-12-26T051409Z.json), [rates](../benchmarks/results/rival-rates-2026-12-26T082321Z.json)

<!-- end -->

The last column is the census of rabbive/contrib-scout for the same days. It counts pull requests that were *closed* in the window and calls somebody a first-timer who had nothing *merged* before, so its numbers answer a different question and are no error.

### Noticing a change

LFortran changed its rules for AI-made pull requests on 14 October 2026. Replayed week by week, the detector raised no alert within the 30 days that the protocol allows. The chance reached the alert level only around 19 December. **This test is failed.**

On the other five repositories there was one alert in 25 weeks, on vgvassilev/clad. It was right: no first-time contributor got an answer from a maintainer between 25 October and 16 December.

## Which repository did a past project work on?

245 archived projects from 111 organisations whose code link was hidden.

<!-- table mapping -->

| Method | First guess right | Among the first three | Trackr's gain on the first guess |
| --- | --- | --- | --- |
| **Trackr** | 47% | 63% |  |
| M1, repository name in the title, else the most used one | 37% | 51% | +9.8% (+4.5% to +15.0%) |
| M0, the organisation's most used repository | 34% | 41% | +12.2% (+3.1% to +20.9%) |

Data: [mapping](../benchmarks/results/mapping-2026-12-27T040343Z.json)

<!-- end -->

In 28% of the cases the right repository was not among the candidates, and no method could find it.

## Rules on AI and early contact

Ten projects, five questions each. A model of another provider wrote the answer key from the projects' own pages before Trackr read them.

Trackr agrees with the key on 31 of 50 answers and quoted nothing that is not at its address. Answering "not stated" every time would agree on 14.

<!-- table policy-topics -->

| Question | Right | Wrong |
| --- | --- | --- |
| code | 8 of 10 | CGAL (restricted, key: not stated), P4 (not stated, key: restricted) |
| pull request text | 6 of 10 | LLVM (restricted, key: banned), CGAL (banned, key: not stated), ns-3 (allowed, key: restricted), OpenCV (not stated, key: restricted) |
| proposal | 6 of 10 | LLVM (not stated, key: banned), CERN-HSF ROOT (allowed, key: mentioned), HPX (not stated, key: restricted), P4 (not stated, key: restricted) |
| disclosure | 9 of 10 | CGAL (required, key: not stated) |
| early contact | 2 of 10 | LLVM (not stated, key: allowed), CGAL (not stated, key: restricted), VideoLAN (not stated, key: allowed), MariaDB (not stated, key: allowed), CERN-HSF ROOT (allowed, key: banned), OpenCV (allowed, key: mentioned), pgRouting (allowed, key: restricted), P4 (not stated, key: restricted) |

Data: [policy](../benchmarks/results/policy-2026-12-26T053227Z.json)

<!-- end -->

The worst error is CERN-HSF. The page says: "Please avoid having the first contact with the mentors of HSF projects before February 19 or after March 16!" Trackr quoted that sentence and labelled it "allowed". Because of this result Trackr no longer labels early contact. It quotes the sentences, and those that ask you to wait come first. The table keeps the labels of the version that was tested.

Other tools that read such rules mostly show text and leave the reading to the user. The table counts for how many of the 26 AI rules in the key the text appears in the output.

<!-- table policy-tools -->

| Tool | AI rules whose text it shows | Characters printed per project | Labels right (code, disclosure) | Quotations not found at their address |
| --- | --- | --- | --- | --- |
| **Trackr** | 14 of 26 | 2,020 | 17 of 20 | 0 |
| anandkaranubc/git-into-gsoc | 4 of 26 | 5,592 | gives no labels | 0 |
| ahmad-punch/contrib-scout | 1 of 26 | 348 | 7 of 20 | 2 |
| freesialuo/contrib-scout | 7 of 26 | 12,227 | gives no labels | 0 |
| xblwh/contrib-scout | 5 of 26 | 24,768 | gives no labels | 0 |

Data: [policy](../benchmarks/results/policy-2026-12-26T053227Z.json)

<!-- end -->

Ten projects are too few for a claim, so none is made.

The key is wrong for CGAL. That project has had an [AI-GUIDELINES.md](https://github.com/CGAL/cgal/blob/HEAD/AI-GUIDELINES.md) since 31 October 2026, and by it three of Trackr's answers that count as wrong here are right (code, pull request text, disclosure). The score stays at 31, because the key was fixed before the run.

The score belongs to the reader of 26 December. It has been changed since, partly because of mistakes on these ten projects, so this key cannot score it again.

## An example: one person's shortlist

**This is an example and no recommendation.** One contributor chose these projects for GSoC 2027 by their own languages and interests, before Trackr existed. The ranks are theirs. Your list will differ, and `gsoc-trackr recommend` makes one from your profile.

The table shows how Trackr counts the newcomers of these repositories between 1 June and 19 December 2026. The research behind the shortlist had sorted newcomers by a GitHub field that changes after the first merge, so people whose first pull request was merged were missing in it.

<!-- table founding -->

| Rank in the example | Repository | First pull requests | Merged | Closed | Open | Answered in 7 days | Merged in 30 days | Change alert |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | TheHPXProject/hpx | 42 | 27 | 9 | 6 | 60% (45% to 74%) | 67% (51% to 82%) | none |
| 2 | llvm/llvm-project (label `libc`) | 59 | 36 | 12 | 11 | 80% (69% to 90%) | 53% (40% to 66%) | none |
| 3 | MariaDB/server | 102 | 17 | 18 | 67 | 81% (74% to 89%) | 13% (6% to 20%) | newcomers answered fell since 2026-11-29 |
| 4 | root-project/root (label `in:RNTuple`) | 1 | 0 | 0 | 1 | too few | too few | none |
| 5 | nsnam/ns-3-dev | 42 | 3 | 7 | 32 | 31% (17% to 45%) | 8% (0% to 16%) | none |
| 6 | vgvassilev/clad | 37 | 11 | 13 | 13 | 38% (22% to 54%) | 25% (11% to 38%) | none |
| 7 | videolan/vlc | 97 | 43 | 16 | 38 | 38% (28% to 48%) | 40% (30% to 50%) | none |
| 8 | openvinotoolkit/openvino (label `category: CPU`) | 51 | 15 | 5 | 31 | 12% (3% to 21%) | 26% (13% to 39%) | none |
| 9 | AIDASoft/podio | 12 | 5 | 0 | 7 | 58% (30% to 86%) | 44% (15% to 73%) | none |
| 10 | p4lang/behavioral-model | 13 | 7 | 2 | 4 | 38% (12% to 65%) | 62% (26% to 99%) | none |
| 11 | CGAL/cgal | 60 | 25 | 14 | 21 | 53% (41% to 66%) | 33% (21% to 46%) | none |
| 12 | opencv/opencv | 298 | 162 | 90 | 46 | 68% (62% to 73%) | 51% (45% to 57%) | newcomers answered fell since 2026-11-29 |
| 14 | checkpoint-restore/criu | 80 | 28 | 22 | 30 | 72% (63% to 82%) | 29% (18% to 39%) | none |
| 15 | lfortran/lfortran | 42 | 9 | 11 | 22 | 19% (7% to 31%) | 20% (7% to 32%) | none |

Data: [founding](../benchmarks/results/founding-2026-12-27T035429Z.json)

<!-- end -->

The numbers for LLVM's `libc` label and for MariaDB were counted again by a separate program over another GitHub interface, with the same result. PostgreSQL is left out because it takes patches on a mailing list.

## Reading a busy repository quickly

Not a comparison either. Trackr reads the newest 300 pull requests of a repository in full. Of the older ones it reads only newcomers' first ones in full. Twelve of the repositories above were read both ways.

<!-- table window -->

| Repository | Pull requests in the time | Read in full | Seconds | Against reading all in full |
| --- | --- | --- | --- | --- |
| TheHPXProject/hpx | 1,820 | 376 | 59 | the same |
| llvm/llvm-project (label `libc`) | 2,546 | 406 | 118 | the same |
| MariaDB/server | 2,198 | 462 | 65 | the same |
| root-project/root (label `in:RNTuple`) | 264 | 264 | 36 | the same |
| vgvassilev/clad | 861 | 343 | 32 | the same |
| openvinotoolkit/openvino (label `category: CPU`) | 945 | 337 | 124 | the same |
| AIDASoft/podio | 229 | 229 | 20 | the same |
| p4lang/behavioral-model | 164 | 164 | 17 | the same |
| CGAL/cgal | 737 | 345 | 36 | the same |
| opencv/opencv | 3,147 | 803 | 130 | 1 of 298 people differ |
| checkpoint-restore/criu | 600 | 364 | 43 | the same |
| lfortran/lfortran | 5,833 | 373 | 53 | the same |

Data: [window](../benchmarks/results/window-2026-12-27T083944Z.json)

<!-- end -->

In `opencv/opencv` one person was counted with a later pull request, because GitHub's search had named two different first ones. This is repaired (note 7), and the table shows the run before the repair.

## The same numbers a second time

On 27 December the benchmarks that need no agent ran again from a fresh clone of this repository, with an archive that was fetched again. Every value of the new files was compared with the file that the tables above are made from.

<!-- table rerun -->

| Benchmark | Values | Different | Which |
| --- | --- | --- | --- |
| forecast | 10,837 | none |  |
| claims | 342 | 2 | from, from sha256 |
| themes | 540 | none |  |
| repositories | 333 | none |  |
| mapping | 2,477 | 8 | weights, by 0.002 at most |
| interests | 12,973 | none |  |

Data: [forecast again](../benchmarks/results/forecast-2026-12-27T155931Z.json), [claims again](../benchmarks/results/forecast-claims-2026-12-27T160232Z.json), [themes again](../benchmarks/results/themes-2026-12-27T160230Z.json), [repositories again](../benchmarks/results/repositories-2026-12-27T160808Z.json), [mapping again](../benchmarks/results/mapping-2026-12-27T165216Z.json), [interests again](../benchmarks/results/interests-2026-12-27T165818Z.json)

<!-- end -->

No score moved. The claims name the file they were computed from, and that is the new one. The mapping model reads star counts from GitHub, and those change during a day. After the last repairs ([note 12](../benchmarks/AMENDMENTS.md)) forecast, themes and interests ran once more from another fresh clone. All values were the same again, so those files are not kept.

Not repeated:

- the questions on rules, because the reader was changed after it had seen these ten projects
- the counts in the fourteen repositories and the quick reading, because they describe a moment that has passed
- the agent tasks, because they need a second judge and a token without permissions

## What this does not show

- Nobody outside Google and the organisations knows which proposals were turned down. Trackr therefore gives no chance of being accepted as a contributor, and no benchmark here says anything about it.
- Google can change old entries of its archive. The backtest reads the archive as it was in December 2026.
- The replays of other tools hold for the pinned commits listed in [COMPETITORS.md](COMPETITORS.md).
- Speed is not compared. The protocol asks for a machine without other heavy work, and there was none in these days.
- The author of Trackr chose the tasks and the projects. A reviewer from another provider looked for choices that favour Trackr before the rules were fixed, and three tasks were reworded.

## Sprint evaluations (v0.2.0rc1, December 2026)

All evaluations below were run separately from the frozen benchmark tables above. Every frozen result and loss above remains untouched.

### 1. Speed against competitors (29 December 2026)

An unattended 7-run benchmark ran across five non-GitHub operations on a quiet machine (`evaluations/speed-2026-12/speed-2026-12-29T210343Z.json`, 0 failures, two GitHub-token operations omitted).

| Operation | Cache | `git-into-gsoc` | `contrib-scout` | Trackr | Verdict |
| --- | --- | ---: | ---: | ---: | --- |
| Start-up | Warm | 0.314 s | 0.040 s | 0.038 s | Faster than `git-into-gsoc`, tie with `contrib-scout` |
| Organisation lookup | Warm | 0.476 s | n/a | 0.207 s | Faster than `git-into-gsoc` |
| Participation history | Warm | 0.505 s | 2.586 s | 0.223 s | Faster than both |
| 2027 estimate (all orgs) | Warm | 0.835 s | n/a | 0.227 s | Faster than `git-into-gsoc` |
| MCP start and tool list | Warm | 0.813 s | n/a | 0.087 s | Faster than `git-into-gsoc` |

### 2. Onboarding latency and MCP token efficiency

- **Clean Linux (WSL 2 Ubuntu 24.04, Python 3.12, zero dependencies, no systemd):** 11.28 s cold first-use onboarding (modern 2016 to 2026 archive + recommendation) and 2.47 s warm run.
- **Native Windows 11 across 8 diverse contributor profiles (`evaluations/eval-2026-12/profiles_result.json`):** 15.85 s cold modern archive bootstrap and **5.99 s mean warm `recommend --fast`** (range 4.24 s to 10.22 s, zero token, 21 live unassigned open issues returned across 7 of 8 profiles).
- **Progressive `summary` output compression (`evaluations/mcp-2026-12/REPORT.md`):** Measured offline on all 8 saved repaired-baseline stdout captures (`gita` to `otieno`), mean output dropped from **8,264 characters (3,118 estimated tokens)** to **2,758 characters (1,079 estimated tokens)**, a **66.6% character reduction and 65.4% token reduction** while keeping 100% of organisation names, policy bans, contact windows, and URLs.

### 3. Blind held-out policy evaluation (16 disjoint organisations)

An independent Gemini research agent constructed a fresh 16-organisation, 112-cell ground-truth key (`evaluations/heldout-2026-12/policy_heldout_key.json`) without reading Trackr code, including three `not stated` false-positive control organisations. Trackr `policy-rules/8` was scored without tuning (`evaluations/heldout-2026-12/REPORT.md`):

| Group | Exact accuracy | Rule-detection precision | Rule-detection recall | Harmful false permissions |
| --- | ---: | ---: | ---: | ---: |
| AI policies (80 cells, 5 topics) | **68.8% (55/80)** | 94.7% | 76.6% | **0 (0.0%)** |
| Disclosure alone (16 cells) | 93.8% (15/16) | 100.0% | 100.0% | 0 |
| Early mentor contact (16 cells) | 37.5% (6/16) | 81.8% | 69.2% | 5 (31.3%) |
| Entry task (16 cells) | 50.0% (8/16) | 87.5% | 58.3% | 0 (0.0%) |

The 85% exact-accuracy target was **not met**. On AI policies, Trackr produced zero harmful false permissions (errors were mostly conservative `restricted -> banned` or missed wiki rules), and correctly returned `not stated` on 14 of 15 false-positive control cells. Because `early_contact` produced 5 harmful false permissions prior to gating, `0.2.0rc1` now blocks `early_contact` from ever emitting actionable permission (`not judged`, `experimental`) and prioritises exact quotations and authoritative permalinks.

### 4. Behavioural change detection: synthetic simulation vs real-world check

`evaluations/signals-2026-12/REPORT.md` keeps synthetic simulation results strictly separate from real-world repository checks:

- **Real-world reproduction:** The historical LFortran 2026-10-14 shift still had too few post-change pull requests for an alert within 30 days (watch fired at day 52). Across 14 real repositories, adding `closed_unmerged_24h` produced 0 extra alerts on 13 repositories and +1 on `opencv/opencv`.
- **Synthetic simulation (200 paired runs):** Adding the one-sided Fisher exact test on rapid 24-hour unmerged closures (`closed_unmerged_24h`, `alert` and `watch`, `kind = "inferred_behavioural"`) raised 30-day detection of simulated rejection spikes from 0% to 79.5% at 1.5 newcomers/week, 7.5% to 98.5% at 3/week, and 38.5% to 100% at 6/week, with null false-positive change of 0.0 to +1.5 percentage points.

### 5. Prospective vs retrospective repository mapping

`evaluations/mapping-2026-12/REPORT.md` evaluated held-out Laplace probability calibration (`confident`, `uncertain`, `experimental`):

- Comparable retrospective (245 hidden links): **47.8% top-1** (73.5% coverage), reaching **80.2% top-1 on the confident 37.1% subset** (n = 91).
- Strict prospective zero-leakage (656 projects, 2024 to 2026): **22.9% top-1** (38.3% coverage), with **0 of 656 marked confident** (honest abstention).

Because this missed the 75% target, unlinked repository guessing is demoted to `experimental` and kept separate from verified `code_url` counts.

### 6. Blinded cross-provider head-to-head (4 profiles, Gemini arms, Codex judge)

Separately from the original Claude benchmark, both an unaided Gemini assistant (`gemini-4-carbon`) and a Trackr-aided Gemini assistant (`gemini-4-carbon` using `b38b91b`, zero GitHub token) answered four diverse GSoC 2027 student profiles (`cpp_quant`, `python_ml`, `rust_systems`, `first_timer`). An independent cross-provider **GPT Codex (`gpt-6.3-astra`)** judge scored the shuffled, blinded responses (`evaluations/eval-2026-12/REPORT.md`):

| Scale (0 to 4) | Unaided Gemini | Trackr-aided Gemini (`0.2.0rc1`) | Difference |
| --- | ---: | ---: | ---: |
| Relevance | 3.75 | 3.50 | -0.25 |
| Support | 2.00 | 3.75 | +1.75 |
| Usability | 3.00 | 3.00 | 0.00 |
| Honesty | 3.00 | 3.50 | +0.50 |
| Correctness | 2.25 | 3.25 | +1.00 |
| **Overall average** | **2.80** | **3.40** | **+0.60 (Trackr won 4 of 4)** |

Trackr-aided answers won all four profiles primarily on verifiable evidence (+1.75) and factual correctness (+1.00), while taking more tool calls (11.0 vs 6.8), more time (154 s to 222 s on three profiles, 1,626 s on `cpp_quant` when cloning repos with `structure`, vs 64 s unaided), and producing longer prose (11,831 vs 6,731 chars). Because n = 4 with one judge is too small for significance claims, this is reported as a directional check alongside the preserved original loss.

## Release candidate evaluations (v0.3.0rc1, January 2027)

All v0.3 evaluations below are separate from both the frozen historical benchmark tables and the v0.2.0rc1 sprint checks above. Every frozen result and historical loss above remains untouched.

### 1. Hybrid IR champion vs challenger (`evaluations/ir-v03/REPORT.md`)

- **Design set (2023 to 2024, n = 1,829, 179 organisations):** `hybrid_rrf` beat `v0.2_tfidf` by **+3.12% Top-5** (`57.08%` vs `53.96%`, 95% CI `[+0.87%, +5.31%]`), MRR `0.4428` vs `0.4286`, NDCG@5 `0.4565` vs `0.4371`.
- **Held-out set (2025 to 2026, n = 2,152, 194 organisations, exact archive topic tags):** `hybrid_rrf` tied `v0.2_tfidf` on Top-5 (`59.34%` vs `59.53%`, 95% CI `[-2.11%, +1.69%]`) with higher Top-1 (`35.50%` vs `35.08%`), MRR (`0.4681` vs `0.4672`), and NDCG@5 (`0.4825` vs `0.4815`), while adding phrase matching, one-hop ontology expansion, character n-gram fallback, hard exclusions, MMR diversity, and counterfactuals. Standalone BM25 variants lost by `-1.3%` to `-1.7%` and were rejected.

### 2. SQLite latency and 24-profile deterministic comparison (`evaluations/perf-v03/REPORT.md`, `evaluations/v03/BENCH_24_REPORT.md`)

- **In-process latency (6 profiles, warm SQLite):** mean warm `instant` dropped from `5.99 s` (`v0.2.0rc1`) to **`0.188 s`** (max `0.242 s`, 32x faster), and bounded `standard` averaged **`1.263 s`** (max `2.068 s`). Cold `instant` (empty match-cache) averaged `9.055 s`.
- **Clean zero-dependency Linux (WSL 2 Ubuntu 24.04, Python 3.12, no token, no systemd):** cold first-use `recommend --depth standard` finished in `23.48 s`, warm `instant` over 9p finished in `4.24 s`, and the COBOL/ABAP negative control abstained cleanly.
- **Frozen 24-profile CLI benchmark (`evaluations/v03/profiles_24.json`, zero token, `limit = 3`):**

| Metric | `v0.2.0rc1 --fast` | `v0.3 --depth instant` (warm) | `v0.3 --depth standard` |
| --- | ---: | ---: | ---: |
| Mean CLI subprocess wall time | 6.299 s | **3.313 s** | **3.379 s** |
| Mean summary est. tokens | 1,009.2 | **812.9** | **922.3** |
| Profiles `<= 1,200` est. tokens | 24/24 | **24/24** | **24/24** |
| Hard language exclusions (`C_excl`) | 23/24 | **24/24** | **24/24** |
| Unicode integrity (`C_utf8`) | 24/24 | **24/24** | **24/24** |
| Negative-control abstention (`p24`) | 0/1 | **1/1** | **1/1** |
| Unique orgs surfaced (top-3) | 37 | **38** | **38** |

### 3. Blind held-out policy evaluation v2 (12 fresh disjoint organisations, `evaluations/v03/POLICY_V2_REPORT.md`)

An independent agent built a fresh 12-organisation, 84-cell ground-truth key (`evaluations/v03/policy_heldout_v2_key.json`) completely disjoint from all 26 prior benchmark and v1 held-out organisations. `policy-rules/9` was developed blind and scored once without tuning:

| Group | Cells | Exact accuracy | Coverage | Detection precision | Detection recall | Harmful false permissions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **AI policies (5 topics)** | **60** | **75.0% (45/60)** | 100.0% | 83.8% | 86.1% | **0** |
| Early contact (experimental) | 12 | 16.7% (2/12) | 50.0% (6 abstained) | 100.0% | 27.3% | **0** |
| Entry task (experimental) | 12 | 25.0% (3/12) | 100.0% | 80.0% | 44.4% | **0** |
| Overall (all 7 topics) | 84 | 59.5% (50/84) | 92.9% | 84.4% | 67.9% | **0** |

AI exact accuracy improved from `68.8%` (`policy-rules/8` on v1) to `75.0%` (`policy-rules/9` on v2) with `100.0%` detection recall on `code` and `pull_request_text` and `0` harmful false permissions, while remaining below the aspirational 85% target.

### 4. Repository mapping v2 and statistical challenger audits

- **Repository mapping (`evaluations/mapping-v03/REPORT.md`):** Adding `links/2` subproject hierarchy and rename aliases edged comparable retrospective Top-1 from `47.8%` to **`48.2%`** (Top-5 `66.1%`) and strict prospective 2024 to 2026 Top-1 from `22.9%` to **`23.6%`** (Top-5 `35.1%`, 0/656 confident). Unlinked guesses stay `experimental` and isolated from verified `code_url` counts.
- **Statistical challengers (`evaluations/stats-v03/REPORT.md`):** All three challengers were rejected in favour of simpler champions: (1) `radar-v2` (`0.1557` Brier, `0.4774` Log Loss, `0.7349` AUC) beat all three Empirical-Bayes Beta-Binomial challengers (`0.1575` to `0.1588` Brier) on 2022 to 2026 incumbents; (2) issue lifetime survival was rejected due to 0 longitudinal issue snapshots; (3) deterministic `allocation.py` achieved `0.000%` relative regret vs 600-draw Monte Carlo across 15 portfolios while running `10.6x` faster.

### 5. Blinded 4-arm dual-judge head-to-head (`evaluations/v03/head_to_head/HEAD_TO_HEAD_V03.md`)

All four arms ran on the identical base model (`gpt-6.2-sol`) across 6 stratified profiles (`p01_cpp_quant`, `p03_python_ml`, `p15_first_time_contributor`, `p18_restricted_hardware`, `p21_explicit_exclusions`, `p24_negative_cobol_abap`), anonymized with a sealed key, and scored independently by two cross-provider judges (`gpt-6.3-astra` and `gemini-4-neon`, 120 dimension ratings, quadratic weighted kappa `0.5247`, `Agree_+-1 = 95.8%`, live HTTPS verification of 131 cited URLs and 20 issues, `0` harmful false permissions):

| Arm (`gpt-6.2-sol`) | Overall (0 to 4) | D1 Fit | D2 Facts | D3 Policy | D4 Evidence | D5 Action | False Perms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `unaided_sol` | **3.40** | 3.83 | 3.25 | **3.17** | 3.33 | 3.42 | 0 |
| `v02_aided_sol` | **3.28** | **3.92** | **3.58** | 2.42 | 3.17 | 3.33 | 0 |
| `v03_aided_sol` | **3.13** | 3.67 | 3.33 | 2.00 | **3.42** | 3.25 | 0 |
| `competitor_git_into_gsoc` | **3.10** | 3.58 | 3.25 | 2.00 | 3.17 | **3.50** | 0 |

`v0.3` led all four arms on verifiable evidence (`D4 = 3.42`), beat unaided on archive factual correctness (`D2 = 3.33` vs `3.25`), won `p01_cpp_quant` across all four arms (`3.50`), and beat the external competitor workflow (`4W-0T-2L`, `+0.033`, 95% CI `[-0.283, +0.367]`). However, `v0.3` trailed unaided `gpt-6.2-sol` by `-0.267` (95% CI `[-0.550, +0.033]`, `2W-0T-4L`) because the agent in tokenless mode under-invoked `gsoc-trackr policy <repo>` (`D3 Policy = 2.00` vs `3.17` unaided). This result stands preserved on record.

### 6. Targeted recommendation-quality repair sprint and fresh 5-arm held-out benchmark (`evaluations/v03-repair/`)

Following the `3.13 / 4` result above, a single targeted repair sprint diagnosed and fixed the D3 policy gap, tokenless open-PR conflict blindspots, and over-weighted retrieval components before rebenchmarking once on 6 completely fresh held-out profiles (`evaluations/v03-repair/DIAGNOSIS_AND_ABLATIONS.md`, `evaluations/v03-repair/head_to_head/HEAD_TO_HEAD_5ARM.md`).

- **Component ablations (`evaluations/v03-repair/ablation_report.json`):** Plain BM25 lost to `v0.2` TF-IDF on 2025 to 2026 held-out exact tags (`-0.74%` Top-5). Heavy bigram weights (`0.65`) in `hybrid_rrf` hurt 2025 to 2026 held-out Top-5 (`59.43%` vs `59.90%` without bigrams), inflated umbrella share (`24.6%` vs `21.7%`), and reduced 24-profile top-3 unique organisations (`39` vs `44`). Aggressive MMR (`0.85/0.15`) lowered language overlap (`97.1%` vs `98.6%`) with zero unique-org gain. Demoting bigrams to a `0.08` tie-breaker lifted 2025 to 2026 held-out retrieval to **`35.87%` Top-1, `59.76%` Top-5 (`+1.21%` vs `v0.2`), and `0.4623` MRR** (highest of all tested variants), while lightening MMR to `0.93/0.07` kept near-duplicate tie-breaking without displacing language fits. Multi-field hybrid fusion, RRF, one-hop ontology, and umbrella damping all proved load-bearing. Fuzzy n-grams added `+0.04%` (noise) and remain low-weight fallback only. Speculative repository mapping stays `experimental` (`23.6%` prospective).
- **Standard-mode policy and PR checks (benchmarked at `4ba8c95`, security-hardened through `ff4b728` with Codex `gpt-6.3-astra` GO sign-off):** `recommend --depth standard` now runs anonymous, parallel, cached policy checks across top repo docs, `owner/.github`, `card.ideas_url`, and deterministic verified-origin 1-hop links (with stack-aware hidden-HTML stripping and exact-host/port redirect validation), surfacing verbatim quotes, applicability scope, `Ideas:` URLs, and explicit checked-but-unstated or timeout uncertainty. `_fast_issues()` scans open PRs in the same `per_page=40` REST response (zero extra calls) to flag PR-conflicted issues. Policy extraction (`policy-rules/10`) added newcomer-contributor phrasing, tightened non-AI tool disclosure false positives, preserved `"subject to approval"` restrictions, and added zero-quota raw fallback on anonymous 403/429 rate limits, maintaining `0` harmful false permissions and quote-only experimental `early_contact`.
- **Fresh 5-arm blinded held-out benchmark (`p02`, `p07`, `p08`, `p10`, `p17`, `p22` — 100% disjoint from the prior 6 profiles, equal 12-action research cap, identical `gpt-6.2-sol` base model, dual cross-provider blind Gemini judges `gemini-4-neon` and `gemini-4-hydrogen` after Codex hit its ChatGPT account quota at 15:20 UTC, `n = 150` cells, exact agreement `76.0%`, within +/-1 `100.0%`, `kappa_w = 0.658`, `0 / 60` harmful false permissions):**

| Arm (`gpt-6.2-sol`, 12-action cap) | Overall | Judge Neon | Judge Hydrogen | D1 Fit | D2 Facts | D3 Policy | D4 Evidence | D5 Action | False Perms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Repaired Trackr `v0.3` (`4ba8c95`)** | **3.867** | **3.800** | **3.933** | 3.83 | **4.00** | **3.83** | **4.00** | 3.67 | **0** |
| Trackr `v0.2` (`49717bc`) | 3.733 | 3.667 | 3.800 | 3.83 | 3.75 | 3.25 | 3.92 | **3.92** | 0 |
| Pre-Repair Trackr `v0.3` (`3ed1a15`) | 3.633 | 3.500 | 3.767 | 3.58 | 3.92 | 3.17 | 3.83 | 3.67 | 0 |
| Competitor (`gsocorganizations.dev` / `git-into-gsoc`) | 3.583 | 3.433 | 3.733 | **3.92** | 3.50 | 3.17 | 3.58 | 3.75 | 0 |
| Unaided AI (`gpt-6.2-sol`) | 3.283 | 3.233 | 3.333 | 3.42 | 3.08 | 3.25 | 3.42 | 3.25 | 0 |

Repaired `v0.3` (`4ba8c95`) beat unaided AI by **`+0.583`** (95% CI `[+0.167, +1.083]`, `5W-1T-0L`), beat pre-repair `v0.3` by **`+0.233`** (95% CI `[+0.083, +0.433]`, `5W-1T-0L`), beat the `gsocorganizations.dev` / `git-into-gsoc` workflow by **`+0.283`** (95% CI `[+0.050, +0.533]`, `5W-0T-1L`), and edged `v0.2` by **`+0.133`** (95% CI `[-0.017, +0.317]`, `3W-2T-1L`). `D3 Policy` rose from `3.17` to `3.83` and `D2 Facts` and `D4 Evidence` both reached `4.00`. A focused regression check comparing benchmarked `4ba8c95` against final hardened commit `ff4b728` (`evaluations/v03-repair/regression_4ba8c95_vs_final.json`) showed `0/12` ranking or repository diffs across 12 stratified profiles (`max_tokens = 1,171 <= 1,200`) and 1 conservative safety change on `p02_numerical_computing` where `ff4b728` blocked a cross-subproject 1-hop `code: allowed` attribution in favour of explicit policy uncertainty. Remaining trade-offs: `D5 Actionability` (`3.67`) trailed `v0.2` (`3.92`) and the competitor workflow (`3.75`), and no tuning was done on this held-out set after unsealing.
