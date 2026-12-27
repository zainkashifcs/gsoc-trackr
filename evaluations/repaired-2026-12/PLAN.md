# Evaluation of the repaired version

Written on 27 December 2026 before any run. It stands apart from the frozen benchmark in `benchmarks/`, whose results and losses stay as they are.

**Question.** Does `recommend` answer more often and offer better starting points than the version that agents used when they gave the worst advice of four? The answer says nothing about other tools and nothing about the advice an agent writes with it.

**Versions.** The frozen one, commit `97ad668` of the private repository, and the repaired one, commit `f6032f1`. Each gets a data folder of its own and imports the archive first. Both run on the same evening, one after the other for each person, with the same GitHub token without scopes.

**People.** Eight invented ones in `people.json`. They were written for this evaluation and not used while the tool was built. The frozen version does not know the entry `experience`, so it gets the profile without it.

**Measured by a program**, `run.py`, which shares no code with either version except the independent issue check of the benchmark:

1. Did `recommend` answer within 120 seconds, and within 300? A run ends after 600.
2. How many organisations did it recommend with a repository it had measured?
3. How many of the issues it offers are really free (`benchmarks/check_issue.py`)?
4. How many of the offered issues have something to clear up: a stranger wrote in them within 30 days, or nobody within two years?
5. How many chosen repositories had no push for 90 days?
6. How many recommended organisations come with a sentence or page about 2027, a date or rule for first contact, or a task before applying?
7. How long is the answer in characters?
8. Which of four inputs that agents tried in the comparison are accepted?

**Rules.** Every run counts, including failures. No run is repeated because of its result. With eight people the numbers describe these runs, and no significance is claimed.
