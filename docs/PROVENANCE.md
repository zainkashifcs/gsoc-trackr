# Provenance

This repository begins with one commit. The work before it was done in a private repository from 25 to 27 December 2026, and its history is kept there unchanged. The project was called GSoC Radar then.

This version was made from the private commit `1e60ef0d8ad9dd4b4bce07bb17c7948a26268602`. Result files, amendments and documents name commits of the private repository, such as `97ad668`, the version that agents used in the comparison.

| File | First private commit | SHA-256 at this version |
| --- | --- | --- |
| Protocol of the benchmark, frozen before the first forecast | `ac17de3 2026-12-26T00:13:50Z` | `4a94fb488614e183a481d184407509f6fc49397e94641572ebd1ffa0261d2d2e` |
| Frozen files with their hashes | `92c364c 2026-12-26T04:27:00Z` | `5b16582e6347db968bc812e964250c6dfb6a4cf67e7343bff215a37610a95cb4` |
| Changes since then | `68a2e4d 2026-12-26T04:42:27Z` | `2a79d9b48f488ae03630fc60a6b3dff45057355062d0871b48bfefeaada073ab` |
| Forecast for 2027, version 1.1 | `db3ab21 2026-12-26T04:55:50Z` | `5cbef5077cc017270b13e650c88d07a50c32634efa614ef2b5a062dd527f0b1c` |
| Forecast for 2027, version 2 | `db3ab21 2026-12-26T04:55:50Z` | `9b75ef1ff8454ee0387d9bfc585999227f5f39f50270a343739dded736b80cf4` |
| Log of decisions, private | `04f77a1 2026-12-26T00:24:41Z` | `cbc87de6b19d8a699e37bf30653c4a260e9ee79179bbb1783d0a74544a040f1d` |

[provenance/results.sha256](../provenance/results.sha256) lists all result files, the losses among them. They are the same bytes as in the private repository. `uv run python tools/freeze.py check` tests the frozen files against `benchmarks/FREEZE.json` and the amendments.

Three things differ from the private repository:

- The log of decisions is left out, because it is about the daily work. Its hash is above.
- Notes on security weaknesses of four compared tools are withheld until their owners know about them.
- The script that makes this version is left out.
