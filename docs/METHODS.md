# Methods

How each number is made. Nothing here is typed in by hand: every score is computed from rows in the evidence store, and `gsoc-trackr evidence ID` shows the source of a row.

The table says how much weight a number can carry. [RESULTS.md](RESULTS.md) has the benchmark results behind it.

| Output | Basis | Kind of claim |
|---|---|---|
| Chance that an organisation takes part | statistical model on Google's archive | backtested forecast |
| Likely themes | statistical model on archived projects | backtested forecast |
| How often similar organisations came back | counted in the archive | measurement |
| What an organisation says about next year | sentences on its own pages | quotation, sorted by fixed patterns |
| Newcomer merge and answer rates | counted from public pull requests | measurement |
| Change alerts | statistical test on the same counts | measurement with a known false-alarm rate on simulated data |
| Which repository a project worked on | links in the archive | measurement |
| AI rules | fixed rules over quoted text | quotation first, label second |
| Issue score, organisation fit | weighted sums | choice, you can change the weights |
| Which repository to look at first | product of a few facts | choice |
| Hours per target | exact optimum of an assumed curve | assumption, shown with alternatives |

## Evidence and time

Each row has two dates. `valid_at` is when the fact became public and `observed_at` is when Trackr read it. A forecast made for a date gets a view of the store that shows only rows with `valid_at` up to that date. The view has no way back to the store. A page read today cannot claim an earlier `valid_at` unless an official archive or a git history dates it. The column `dated_by` says which.

In a backtest, organisations are also linked again for each target year from earlier records only. Otherwise a record of 2020 could join two older names, and a forecast for 2018 would know that the organisation came back. The outcome of a target year is also decided with the links known up to that year and no later ones.

Rows are never changed. A wrong row is retracted by a second row, and scores that rest on it disappear.

## Taking part next year

Two groups are forecast separately: organisations that took part last year, and organisations that took part earlier but not last year. Each has a logistic regression with a ridge penalty, fitted only on years before the target.

| Group | What the model looks at | Weight of old years |
|---|---|---|
| Took part last year | total years, projects last year | all alike |
| Dormant | years since the last participation, total years, projects in its last year | halves every three years |

This is version 2 of the model. Version 1 used more facts and did no better than a simple rule. Version 2 was designed on the target years 2017 to 2021 and first scored on 2022 to 2026 afterwards. Both stay in every benchmark table.

The range on a forecast covers uncertain coefficients and whole-year surprises, because some years Google accepts fewer returning organisations across the board. How large such surprises are is estimated from the years since 2013, after taking out what chance in each organisation explains. The range runs from the 10th to the 90th percentile.

Some tools give an order and no probability. They are compared with Trackr by how well the order separates those that came back from those that did not, never by a probability they did not state.

Organisations that never took part cannot be named from the archive. Trackr gives an expected number of them and no names.

Beside a chance stands how often organisations with a similar record came back. Similar means the same group by years in all (1, 2 to 3, 4 to 6, 7 to 10, 11 or more) and the same group by projects in the last year (0 to 2, 3 to 5, 6 to 10, 11 or more). For an organisation that is away, the second group is its years of absence (1, 2, 3 to 4, 5 or more). This is a plain count over the whole archive and no forecast. Another line says how often chances of that size came true in the test on 2017 to 2026.

Exact definitions are in [PROTOCOL.md](../benchmarks/PROTOCOL.md), section 3.

### What the organisation itself says

An announcement can be newer than anything in the archive. Trackr reads the ideas page, the same address with the coming year in it, and up to two announcements that these link to. If the ideas page is only a list, it also reads up to twelve pages of single ideas. With a token it searches the titles of issues, pull requests and discussions that people of the project opened.

Sentences that name the coming year are sorted by fixed patterns: the organisation will not take part, it limits who can apply, it takes part, or it only mentions the year. Sentences about other years are left out. None of this changes a chance. In `recommend`, an organisation that will not take part or limits who can apply comes after the others, with its sentence quoted.

## Themes

A project carries a theme if its title, summary or tags match one of the patterns in [themes.json](../src/gsoc_trackr/data/themes.json), which names 44 themes. One logistic regression over all organisations and themes gives the chance that a theme comes up again. It looks at last year's projects, at how often the organisation had the theme before, and at how common the theme is among all organisations. Roadmaps and mailing lists play no part.

## Newcomers

A person's first pull request in a repository is the earliest one by number. GitHub's `author_association` field is not used for this. It is worked out at the moment of reading, so somebody whose first pull request was merged no longer looks new. The contrib-scout project by rabbive documented this trap first.

An open pull request is neither a success nor a failure yet. Rates such as "merged within 30 days" use the Aalen-Johansen estimator, which counts an open pull request as waiting for as long as it has been open. Ranges are 95%. When nobody was merged, the upper end is the largest rate that would still give zero with a chance of 5%.

"Answered" means that a maintainer other than the author, and not a bot, commented, reviewed, merged or closed. Some automation runs under ordinary accounts. Trackr keeps a [list of those](../src/gsoc_trackr/data/service_accounts.json) and also leaves out logins that end in `-bot`, `_bot` or `-robot`.

If everybody has had an answer or a merge by a certain day, the rate stays known after that day. When all of them did, the lower end of the range is the smallest rate that would still give everyone with a chance of 5%.

A busy repository opens thousands of pull requests in half a year. Trackr reads the newest 300 in full, lists the others without detail, asks GitHub for each author's first pull request and reads those that are newcomers' first ones in full. The newcomer numbers are the same as from reading everything in [11 of 12 repositories](RESULTS.md#reading-a-busy-repository-quickly). In the twelfth, one of 298 newcomers differed, because GitHub's search had named two different first pull requests for the same person. Trackr looks through 5,000 pull requests at most (`recommend` through 2,500). If that does not reach back half a year, the output gives the shorter window, and no change alert is computed. `--at-most` raises the limit and `--label` reads one part of a repository.

Some projects put changes in by hand and close the pull request, so GitHub shows no merge. Trackr counts closed first pull requests as merged if GitHub lists their authors as contributors today, if there are at least five of them, and if they are more than five times as many as the merged ones. The output says so. FreeBSD is such a project: 1 of its 119 first pull requests was merged on GitHub, and 22 of 30 closed ones that were looked at have a commit that refers to them. A project that merges most changes on GitHub and puts in a few by hand does not meet the rule, and those few count as closed.

First pull requests of people who are staff today stay in the group and are counted separately, because a newcomer who later got write access looks the same.

On GitLab, a maintainer is a member with the Developer role or higher.

## Change alerts

Two kinds of change detection are kept separate:

1. **Explicit document changes** (`policy` and `watch`): HTTP requests store `ETag`, `Last-Modified`, and `body_sha256` per document. Re-reads issue conditional requests, skip re-parsing unchanged documents, and record added, removed, changed, and stale URLs alongside stance transitions.
2. **Inferred behavioural changes** (`repo` and `watch`): the last 28 days of newcomers are compared with the 180 days before. From the older group comes the chance of an answer or merge for each day of waiting. Applied to the time each recent pull request has really waited, it gives an expected count. The observed count is compared with that by a negative binomial distribution, which allows for the older group being a sample too. An alert needs a chance below 0.003, at least two expected events, and at least three older ones. A pull request that was closed without a merge keeps counting as not merged, so a project that turns everyone away at once is noticed. A one-sided Fisher exact test also compares the share of newcomers closed unmerged within 24 hours (eligible after a full day of follow-up), emitting `alert` below 0.003 or `watch` below 0.01. Every behavioural signal carries `kind = "inferred_behavioural"` and never claims an explicit policy change.

The level was picked on simulated repositories: 0.05 to 0.22 false alarms per half year. In 200 paired synthetic runs across three traffic rates, adding the rapid-closure detector raised 30-day detection of sudden rejection spikes from 0% to 79.5% at 1.5 newcomers a week, 7.5% to 98.5% at 3 a week, and 38.5% to 100% at 6 a week, with null false-positive change between 0.0 and +1.5 percentage points. Silence from the detector still means little in a quiet repository, and real projects have holidays and release freezes.

## Review capacity

These numbers cover the last 90 days, or the part of them that was read in full. The output says since when.

- **Effective people merging**: (sum of merges)² / sum of (merges per person)². Four people who merge equally often give 4.0. One person who does nearly everything gives a number close to 1.
- **Pressure**, in the heatmap: newcomers in four weeks, divided by the maintainers who merged or answered something in those weeks.

Merges by bots are listed as automation and not counted as people.

## Umbrella organisations

`subprojects` counts the repositories behind the verified `code_url` links of archived projects. Forks are followed to the original. A personal repository that only one project links to is left out, because it is usually a contributor's own report. The number left out is shown.

Unlinked project-to-repository guesses (`repo/mapping.py`) use held-out Laplace probability calibration (`confident`, `uncertain`, `experimental`) and stay strictly separate from verified `code_url` counts. Because strict prospective zero-leakage mapping reached 22.9% top-1 accuracy on 2024 to 2026 projects (with 0 of 656 marked confident), unlinked repository guesses are labelled experimental rather than presented as established facts.

## Which repository to look at first

The archive names organisations and no repositories, and an umbrella organisation has dozens. `recommend` chooses among

- repositories in which past projects worked, by their code link or by a title that names the repository,
- repositories of the organisation's own account,
- others that its ideas pages link at least twice, or once if its account holds no code.

Archived repositories and paperwork are left out. Web pages, and other people's repositories with under ten stars, count only if past projects worked in them. Each candidate gets a value, which is the product of these parts:

| Part | Value |
|---|---|
| work is wanted there | 1 - 0.9 × 0.4^(past projects) × 0.6^(links on the ideas pages). Projects count 0.35 each if the last one is more than three years old |
| near your interests | 0.67 to 1 |
| language | 0.15 + 0.85 × your level in its main language, relative to your best one. Another language with at least 15% of the code counts 40% of that |
| alive | 1 if something changed in the last 90 days, 0.6 within a year, otherwise 0.2 |
| belongs to somebody else | 0.5 if it is only linked and the account has code of its own |
| copy | 0.5 if it takes no pull requests on GitHub |

A repository without a change for a year comes after all others. If more of the latest projects link to a GitLab server than to GitHub, Trackr goes there and takes the project in which at least half of them worked.

**These numbers are choices.** The mapping benchmark does not test them, because it asks where one past project worked and not where a new person should start.

## AI and contact rules

Trackr finds the pages itself: the guides and templates in the repository, the `.github` repository of its owner, the organisation's GSoC pages, linked AI policies, and threads that staff wrote in the project's forum. Mailing lists, and forums that do not say who speaks for the project, are left out, because anybody can write there. It splits them into sentences and keeps those that match fixed patterns. Descriptions of project ideas and questions of visitors are left out. The quotation is stored with its address, the heading above it and, where git allows it, the date it was written. The label comes second:

| Label | Meaning |
|---|---|
| banned | people must write it themselves, even if grammar help is tolerated |
| restricted | accepted under a condition about AI |
| allowed | accepted with the duties every contribution has |
| mentioned | comes up without a rule |
| not stated | the pages say nothing, which does not mean allowed |

Whether AI use must be disclosed is a separate answer (required, mentioned, not stated). If pages disagree, the strictest counts. Of GSoC pages that are written anew each year, only the latest one that speaks on a topic counts. If a page is deleted, its rules go. If it does not answer, its earlier rules stay and the output names the page.

What a page says under a heading such as "Motivation" counts only if it has no rule on the topic elsewhere. In a wiki made for GSoC every page describes one idea, unless its name says that it is a guide, and its rules are left out.

Sentences about contacting mentors before you apply are quoted without a label. The benchmark had tested one, and 8 of its 10 labels were wrong. Sentences that ask you to wait come first. If such a sentence names days, `policy`, `recommend` and `path` say from when to when you may write. Google moves its dates every year and old pages stay online, so days without a year count only if one of them is an official date of the coming year.

Sentences that ask for a test, a task or a first contribution before somebody applies are quoted without a label too. On the 124 pages about GSoC that were read for six invented people, the patterns found seven sentences, and all seven ask for one. How many they miss is not known.

Text addressed to AI agents inside such pages is reported as a finding. Trackr never follows it.

## Issues

An issue is **taken** if it has an assignee, an open pull request, a merged pull request in the same repository, a lock, or a claim in the comments of the last 60 days that was not released. It is **doubtful** if a comment says that it may be done, if a maintainer sees no fault, does not want the change or does not offer the issue, or if a part of a long thread was not read. It is **asked** if somebody asked for it and got no answer. Otherwise it is **free**.

Trackr reads the last 25 comments and links of an issue. What is said of one person changes nothing for the others. Questions, wishes and conditions, such as "I would like to work on this if it is still open", count as asked and not as a claim. Fixed patterns can misread a sentence, so the output shows the sentence behind a state, the last comment and whether the issue seems to wait for other work. Open the thread before you start. Claims on mailing lists and chat are invisible to Trackr. The rule is cautious: a merged pull request that only mentions the issue makes it "taken", however old it is, so some free issues are missed.

The score of a free issue is a weighted sum of facts between 0 and 1:

| Part | Weight | Fact |
|---|---|---|
| maintainer_interest | 2.0 | written or answered by maintainers, on a milestone |
| fits_you | 2.0 | similarity to your interests |
| clear_problem | 1.5 | steps to reproduce, code in the text |
| substance | 1.5 | labels such as performance or regression, length of the description |
| code_pointers | 1.0 | file paths named |
| demand | 1.0 | reactions and comments |
| still_alive | 1.0 | exp(-days since last activity / 180) |
| dormant | -1.5 | nobody has written in it for two years |
| undecided | -2.0 | labels such as needs-discussion or blocked, or a title that asks. Half if it waits for other work |
| beginner_crowd | -1.0 | beginner labels, which attract many people |

An issue that somebody asked for loses one more point, a doubtful one loses two. If your profile says beginner, clear and small issues come first: clear_problem 2.0, code_pointers 1.5, demand 0.5, substance 0.5, undecided -2.5, and beginner_crowd +1.5.

Free issues without anything to clear up come first, in the order of the score. The others follow: those with a part of negative weight, with an earlier claim or a closed attempt, or in which somebody other than the author and the maintainers wrote in the last 30 days. `recommend` shows the others only if there is nothing better.

## Fit

Score = chance of taking part × fit. Fit is the weighted mean of the parts that are known:

- **languages**: mean over the projects of the last three years of your best level in any language of the project
- **interests**: similarity (TF-IDF) between your interests and the three closest texts of the organisation, relative to the best one. Its texts are the projects of the last three years and, like one more project, its name with the topics it names on Google's site. Forms of a word count as one, so "databases" finds "database". [Tested on past projects](RESULTS.md#which-organisation-fits-these-interests)
- **room**: 1 - exp(-projects last year / 5)
- **newcomers**: share of first pull requests merged within 30 days
- **review**: share answered within 7 days

The last two are empty until the repository has been measured, and an empty part is named in the output. The weights are in your profile file.

`recommend` measures the best five and scores them again:

- **languages** becomes your level in the chosen repository.
- **newcomers** and **review** are drawn towards the average, 38% and 59%, as if ten more newcomers had been seen. So two lucky ones do not put a repository first. The averages come from 26 repositories that were measured while Trackr was built.
- The fit is multiplied by 0.6 if nothing changed in the repository for 90 days and by 0.2 after a year, because there may be nobody who could answer. It is multiplied by 0.2 if the project bans AI-made code and your profile says that you write code with AI.

After 100 seconds `recommend` answers with what was measured until then and names what is missing. The next call goes on from there. The five are chosen without a look at earlier measurements, so a second call works on the same ones and gives the same answer.

Trackr gives no chance of being accepted as a contributor. Google publishes totals ([2026: 15,245 applicants, 23,371 proposals, 1,141 contributors](https://opensource.googleblog.com/2026/04/the-journey-begins-meet-the-2026-gsoc-contributors.html)) and a few organisations publish their own rate. Nobody publishes which proposals were rejected, so there is nothing to learn a personal chance from.

## Hours per target

What a person can reach in *h* hours is assumed to be `top × fit × (1 - exp(-h / 60))`, with `top` = 0.5 and less in crowded projects. **No public data supports this curve.** Trackr finds the exact best split in steps of five hours, for at most as many organisations as Google allows proposals. It repeats the calculation for three other curves and shows how far each share moves. Use the order of the targets and the size of the range. The hours themselves are a starting point.

## Size and stipend

Stipends, dates and extensions come from Google's own tables. A size fits if its hours, at your weekly pace plus one spare week, end before the standard final date.

## First steps

`path` divides the hours before the proposal deadline: 15% for the set-up, 25% for a first change, 40% for a real one and 20% for the proposal. **These shares are a choice.** Build and test commands are copied from the project's CI files, from the workflow that tests on Linux first. Commands of jobs on Windows or macOS come last, and those that build something the step has just fetched, such as a library, are left out. They have not been tried unless you ran `build`. The project's rules on AI are quoted at the step they belong to, and so are the days for the first contact, a task it asks for, [Google's advice](https://developers.google.com/open-source/gsoc/faq) to talk to a project before the first pull request, and the proposal template that its pages link.

## Onboarding, TLS, caching and terminal presentation

First-time `update` (and automatic bootstrap on `recommend` or `match`) fetches the official modern Google GSoC archive (2016 to 2026) in parallel without requiring the Wayback Machine. Passing `--full-history` fetches 2009 to 2015 Melange snapshots best-effort and warns on partial coverage rather than aborting onboarding. Forecasts run cleanly on modern-only archives with an explicit coverage note.

TLS verification stays mandatory (`CERT_REQUIRED` and `check_hostname = True`). The HTTP client respects `SSL_CERT_FILE`, `SSL_CERT_DIR`, `REQUESTS_CA_BUNDLE`, and `CURL_CA_BUNDLE`, uses optional `truststore` or `certifi` if installed, checks standard system CA paths, and reads `/System/Library/Keychains/SystemRootCertificates.keychain` on macOS via `/usr/bin/security` without a shell. TLS failures fail fast with actionable diagnostics rather than retrying or disabling verification. If an on-disk SQLite cache or evidence database is corrupted, it is quarantined with its WAL/SHM sidecars under a unique filename and rebuilt.

`recommend` runs in fast tokenless mode by default when no GitHub token is set, using local archive ranking, raw GitHub policy reads, and unassigned REST issues marked `[unverified]`. When a read-only `GSOC_TRACKR_GITHUB_TOKEN` is set (or `--deep` is passed), Trackr runs GraphQL newcomer cohort analysis and full comment-thread claim verification, marking confirmed open issues `[verified free]`.

Terminal output uses a small zero-dependency renderer (`src/gsoc_trackr/ui.py`) rather than adding a third-party library such as `rich`. Keeping runtime dependencies at zero keeps CLI startup around 38 ms, avoids transitive packaging failures across Python 3.11 to 3.14 on Windows, Linux, and macOS, and lets the renderer enforce a strict `⟦data: ...⟧` boundary so untrusted text from repositories cannot inject ANSI escapes, bare carriage returns, spoofed status badges, or clickable OSC-8 hyperlinks. All human and MCP renderers default to `detail = "summary"` (cutting mean `recommend` output by 66.6% characters and 65.4% estimated tokens on saved baseline captures), with full prose available via `-v` / `--verbose` or `detail = "full"`.

## Builds and bugs

Code from a repository runs only inside a sandbox: a separate Linux user with an empty home, no access to your files or tokens, no network after the download step, and limits on time, memory and disk. A bug counts as reproduced if the script shows it twice in a row. A script that cannot start is reported as broken, which says nothing about the bug.

## Limits

- The archive holds accepted organisations and passed projects only.
- Pull requests say nothing about help given in chat, on lists or in meetings.
- Similarity of texts is overlap of words and their forms. "Vectorisation" and "SIMD" do not match, and neither do "maps" and "geospatial".
- Fixed rules for policies miss unusual wording. Read the quoted page before you rely on a label.
- Rules are read for the chosen repository and the organisation's pages. If they stand only in another repository of the organisation, they are missed.
- `gitlab.torproject.org` refuses programs. Projects on servers of their own, such as RTEMS, KDE or Blender, are often named without being measured.
- A very busy repository, such as VideoLAN's, may not be finished within the 100 seconds of `recommend`. `repo` has no such limit.
- GitLab issues, Gerrit, Jira, Discourse and mailing lists are listed, not ranked.
- Trackr only connects to public addresses, so that a link on a page cannot lead it into your own network. Behind a proxy it cannot check this fully, because the proxy looks the name up itself.
