# Choosing an organisation: one complete run

An invented person asks where to contribute. The outputs below are what Trackr printed on 27 December 2026, and `[…]` marks lines that were left out. The numbers change daily, so your own run will look different.

## The person

`gsoc-trackr profile` writes a file, and the person fills it in:

```toml
[languages]
python = 3
javascript = 1

[about]
interests = "maps, earth observation, data visualisation"
experience = "intermediate"
country = "Colombia"
hours_per_week_now = 8
hours_per_week_summer = 30
project_size = "any"
uses_ai = "helper"
```

## Ask for a recommendation

`gsoc-trackr recommend` measured five organisations in 43 seconds and kept three. This is one of them as it was printed:

```
NumFOCUS (numfocus), score 0.59
  Takes part in 2027: 96%. Basis: of 70 earlier cases with 11 or more years in all and 11 or more projects in the last one, 97% took part the next year. Record: https://summerofcode.withgoogle.com/archive/2026/organizations/numfocus
  About 2027: nothing yet on https://github.com/numfocus/gsoc/blob/master/2026/ideas-list.md
  Topics it names: data science, graphics, ai, scientific computing, numerical computation
  Fits: python, javascript. Past projects: Stateless API for Scalable and Composable Inference in sbi (2026) [16692]; Bivariate Colormaps (2024) [13954]
  Repository: https://github.com/matplotlib/matplotlib (6 past projects worked on it; linked 1 time on its ideas page; close to your interests; mostly Python, which you know). Also: sbi-dev/sbi, weecology/retriever, aiidateam/aiida-core
  Newcomers since 2026-06-30: 185 first pull requests, 60 merged, 50 open; answered in 7 days 72% (65%-78%), merged in 30 days 27% (20%-33%). https://github.com/matplotlib/matplotlib/pulls
[…]
  Issue, free: #20655 Repositioned Axes3d do not scale size with Figure size change https://github.com/matplotlib/matplotlib/issues/20655 (open, unassigned, no open pull request, no claim in 60 days)
    note: an earlier pull request for it was closed without a merge: #32553
    last comment, by a maintainer on 2026-10-16: "I can still reproduce this with current `main`."
  Against: newcomers merged fell since 2026-11-29
```

The three side by side:

| | ML4SCI | INCF | NumFOCUS |
|---|---|---|---|
| Score | 0.61 | 0.59 | 0.59 |
| Takes part in 2027 | 94% | 96% | 96% |
| Repository | `ML4SCI/EXXA` | `DevoLearn/DevoGraph` | `matplotlib/matplotlib` |
| First pull requests since 30 June | 4, none merged yet | 4, of which 3 merged | 185, of which 60 merged |
| Answered in 7 days | 0% (0% to 78%) | 33% (0% to 87%) | 72% (65% to 78%) |
| What Trackr holds against it | too few newcomers to judge | too few newcomers to judge, no free issue | fewer merges for newcomers since 29 November |

How to read this:

- 0.61 and 0.59 are the same for any practical purpose. The rows below the score decide.
- Four first pull requests in half a year prove nothing. Trackr then assumes an average project and says so. For NumFOCUS the numbers carry weight, the bad ones too.
- 96% is the chance that the organisation takes part. It says nothing about whether this person is accepted.

Two more were measured. Liquid Galaxy fits the interests best, and it dropped to 0.13 because nobody had changed the chosen repository since March 2023. The Python Software Foundation came to 0.56.

A second `recommend` on the same day gives the same answer and is faster, because what was read is kept.

## Look behind the first impression

`gsoc-trackr repo matplotlib/matplotlib`:

```
First pull requests 2026-06-30 to 2026-12-27: 185 opened, 60 merged, 75 closed unmerged, 50 still open, 146 answered by a maintainer
  answered within 7 days: 72% (65%-78%), half of all were answered by day 0.4
  merged within 30 days: 27% (20%-33%), fewer than half were merged in the time that was read
[…]
CHANGE: newcomers merged fell since 2026-11-29: 5 seen, 19.2 expected (chance 0.00069)
```

Maintainers answer within a day and turn many first pull requests down.

`gsoc-trackr policy matplotlib/matplotlib` shows what the project says about AI, and this person uses AI as a helper:

```
pull request text: banned
  "✍️ Describe what issue is resolved and why you chose this solution in your own words (no AI please)." https://github.com/matplotlib/matplotlib/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md (2026-12-01, git) [18194]
[…]
newcomer issues: banned
  "Good first issues are intended to onboard newcomers with a genuine interest in improving Matplotlib, in the hopes that they will continue to participate in our development community; therefore, pull requests that are :ref:`AI generated <generative_ai>` will be closed." https://github.com/matplotlib/matplotlib/blob/HEAD/doc/devel/contribute.rst under "Good first issues" (2026-12-01, git) [18193]
[…]
disclosure: required
  "✍️ Describe if and how AI is used." https://github.com/matplotlib/matplotlib/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md (2026-12-01, git) [18196]
```

`gsoc-trackr structure ML4SCI/EXXA` shows that the first organisation offers another kind of work. The repository had 30 commits by 3 authors in a year, Trackr found no build system, and folders such as `DENOISING_DIFFUSION/Final Submission` each hold one past project. There is little shared code to improve.

## Find work

`gsoc-trackr issues matplotlib/matplotlib` read the 200 issues with the latest activity: 57 free, 123 taken, 11 asked for, 9 doubtful. The first one:

```
 6.54  #27717 [Bug]: Performance Issue: Significant Time Difference when Plotting Time Series Data with and without Timezones [18776]
       free: open, unassigned, no open pull request, no claim in 60 days. https://github.com/matplotlib/matplotlib/issues/27717
       for it: maintainers take part, real engineering work, names the files, active lately
       note: an earlier pull request for it was closed without a merge: #32832
       last comment, by somebody on 2026-11-13: "Fixed, no, the code is still the same as it was. But I am not convinced this is the matplotlib issue; as I have said above, this depends on whether matplotlib wants to implements pandas-specific code …"
```

"Free" means that nobody claims it. The last comment doubts that Matplotlib should fix it at all, and one attempt has failed. So the person should read the thread and ask before writing code, or take the second one, which a maintainer confirmed in October.

## Plan the time

The person keeps two targets:

```
gsoc-trackr target numfocus --repo matplotlib/matplotlib
gsoc-trackr target incf --repo DevoLearn/DevoGraph
gsoc-trackr plan
```

```
106 hours left before 2027-03-30. Organisations are published on 2027-02-18.
[…]
target    hours  share  under other assumptions  takes part  spent
numfocus  60     57%    52%-67%                  96%         0
incf      45     43%    33%-48%                  96%         0
If numfocus is not accepted: incf 105 h
If incf is not accepted: numfocus 105 h
```

`gsoc-trackr path matplotlib/matplotlib` turns the hours into dated steps. The second of four:

```
2027-01-10 to 2027-02-02, about 27 h: first change
  - Read lib/mpl_toolkits first: 10459 lines, used by 2 other parts, 20 authors in the last year
  - Candidate: #20243 matplotlib eventplot not shows all the binary data for big number of events https://github.com/matplotlib/matplotlib/issues/20243
[…]
  - Rule, pull request text: banned: "✍️ Describe what issue is resolved and why you chose this solution in your own words (no AI please)." https://github.com/matplotlib/matplotlib/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md
  - Rule, disclosure: required: "✍️ Describe if and how AI is used." https://github.com/matplotlib/matplotlib/blob/HEAD/.github/PULL_REQUEST_TEMPLATE.md
  Done when: One small pull request has a maintainer's answer.
```

`gsoc-trackr advice` compares each target with the day it was chosen:

```
HEDGE  numfocus (matplotlib/matplotlib), chosen 2026-12-27
  - Newcomers merged fell since 2026-11-29: 5 seen, 19.2 expected. [18100]
KEEP  incf (DevoLearn/DevoGraph), chosen 2026-12-27
  - Nothing that you relied on has changed for the worse. [18153]
```

## Where this answer is weak

- **The person asked for maps, and none of the three is about maps.** OSGeo, the organisation for map software, stands at place 20 of 218 for them. Of its 22 projects in the last three years, 9 name neither Python nor JavaScript, and most descriptions share few words with "earth observation" and "data visualisation". In the [test on past projects](../docs/RESULTS.md#which-organisation-fits-these-interests) the right organisation was not among the first ten in about a third of the cases. If one subject matters most to you, search for it as well: `gsoc-trackr orgs gis`.
- Trackr picks one repository for an umbrella such as NumFOCUS, which has projects in dozens of them. `gsoc-trackr subprojects numfocus` lists the others.
- The split of the hours rests on an assumed link between hours and success. Nobody publishes data for it, and the output says so.
- "Not stated" for ML4SCI and INCF means that the pages Trackr read are silent. It does not mean that AI is allowed.
