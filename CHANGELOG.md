# Changes

## 0.1.0rc1, not released

The first version for the public. It forecasts which organisations take part in GSoC, measures how repositories treat newcomers, quotes their rules on AI and contact, finds free issues and plans the way to a proposal. It runs as a command line tool, an MCP server and an agent skill.

Read this before you rely on it:

- Agents gave **worse** advice with an earlier version than without a tool, in one of two planned rounds and with one of two judges ([results](docs/RESULTS.md#do-agents-give-better-advice-with-it)). It was repaired since. Nobody has measured whether agents now give better advice.
- In a [separate test](docs/RESULTS.md#the-repaired-version-measured-separately) of the command for eight invented people, the repaired version answered faster than the earlier one and offered only issues that were free. Its answers are 87% longer.
- Its forecasts are not measurably better than the best simple rule.
- Labels on AI rules were right in 31 of 50 cases. Read the quoted sentence.
- Speed was not compared with other tools.
- It gives no chance of being accepted as a contributor. Nobody can compute one from public data.
