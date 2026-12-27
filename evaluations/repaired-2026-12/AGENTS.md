# Do agents give better advice with the repaired version?

Written on 27 December 2026 before any run. A small test beside the frozen benchmark. Its numbers are not mixed with those in `docs/RESULTS.md` and support no claim about other tools.

**Arms.** `B0` has no tool. `B3` has the repaired version, commit `f6032f1` plus licence files. `A3` has the frozen version that lost, in the template of the first comparison.

**Tasks.** Four of the invented people of `people.json`, the first four by name. Two get the open question and two the question with a list, with the words of the first comparison. The files stand in `agents/`.

**Runs.** The harness, sandbox, limits and rubric of the first comparison without changes (60 commands and 20 minutes for each run). The agent is the default model of Codex CLI, one run for each arm and task, 12 runs. Claude has no quota until 1 January 2027, 23:00 UTC.

**Judge.** OpenAI's model, blind to the arm, with the rubric of the first comparison. It belongs to the family of the agent. A Google model can judge the same answers after its quota is renewed on 1 January, 05:00 UTC.

**Rules.** A task counts if all three arms have an answer. No answer is repeated because of its content. With four tasks and one run each, the result is a first hint and is reported as one, in either direction.
