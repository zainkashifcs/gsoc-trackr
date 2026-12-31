# Phase J Evaluation Report (December 2026)

This report summarises three post-benchmark evaluations for GSoC Trackr `0.2.0rc1` (committed code `b38b91b`):

1. An 8-profile deterministic onboarding and recommendation evaluation ([profiles_result.json](profiles_result.json)).
2. A 4-profile blinded cross-provider head-to-head comparing an unaided Gemini assistant against a Trackr-aided Gemini assistant, scored blind by GPT Codex (`gpt-6.3-astra`) ([judge_codex.json](head_to_head/judge_codex.json)).
3. The unattended December 29 speed benchmark comparing Trackr against `git-into-gsoc` and `contrib-scout` across five non-GitHub operations ([speed-2026-12-29T210343Z.json](../speed-2026-12/speed-2026-12-29T210343Z.json)).

None of these evaluations alters the original frozen benchmark results in `benchmarks/results/`, where an earlier version of Trackr scored 2.60 of 4 against 3.22 without a tool.

## 1. Diverse 8-profile fast-mode evaluation (zero token)

Script: `uv run python evaluations/eval-2026-12/run_profiles.py` (clean temporary home, no GitHub token, live network on 2026-12-31).

- **Cold modern archive bootstrap (2016 to 2026, 508 organisations, 12,047 projects):** 15.85 s on native Windows 11 (and 11.28 s on clean WSL 2 Ubuntu 24.04 with Python 3.12 and zero dependencies).
- **Warm `recommend --fast` mean latency:** 5.99 s across all 8 profiles (range 4.24 s to 10.22 s, every profile under the 15 s target).
- **Summary output size:** 2,608 characters mean (970 estimated tokens) vs 4,422 characters (1,659 estimated tokens) in `full` mode, and vs 8,264 characters (3,118 estimated tokens) in repaired `0.1.0rc1`.
- **Live open issues:** 21 unassigned `[unverified]` GitHub issues returned across 7 of 8 profiles.

| Profile | Warm latency | Top 3 organisations | Live issues | Policy quotes | Summary chars (tokens) |
| --- | ---: | --- | ---: | ---: | ---: |
| `cpp_quant` | 10.22 s | NumFOCUS, Ste\|\|ar group, CERN-HSF | 3 | 1/3 | 2,734 (1,028) |
| `python_ml` | 5.18 s | ML4SCI, NumFOCUS, CERN-HSF | 4 | 1/3 | 2,818 (1,055) |
| `bigtech_infra` | 6.42 s | Kubeflow, LLVM, CNCF | 1 | 0/3 | 2,418 (887) |
| `java_backend` | 5.48 s | checkstyle, Apache Software Foundation, The JPF team | 4 | 0/3 | 2,502 (922) |
| `rust_systems` | 4.24 s | The Rust Foundation, GCC, The FreeBSD Project | 0 | 0/3 | 2,142 (787) |
| `ts_fullstack` | 5.87 s | The Mifos Initiative, Sugar Labs, Zulip | 2 | 1/3 | 2,819 (1,046) |
| `first_timer` | 5.11 s | Sugar Labs, Processing Foundation, Zulip | 3 | 2/3 | 2,997 (1,120) |
| `limited_hours` | 5.36 s | NumFOCUS, Python Software Foundation, KDE Community | 4 | 0/3 | 2,432 (913) |

Each profile received domain-matched organisations without embedding personal C++ defaults. On `rust_systems`, none of the top three archived organisations had linked GitHub repositories in the archive, so Trackr reported the missing link rather than guessing.

## 2. Blinded cross-provider head-to-head (Gemini arms, Codex judge)

### Design and blinding

- **Model family allocation:** Both answering arms ran on the same Gemini model (`gemini-4-carbon-high`) under the sprint constraint prohibiting Anthropic models.
  - **Arm U (Unaided):** Live web search only, no Trackr commands or repo files ([unaided.json](head_to_head/unaided.json)).
  - **Arm T (Trackr-aided):** `gsoc-trackr` at committed `b38b91b` (warm archive, zero GitHub token) following `SKILL.md`, with optional web verification ([trackr_aided.json](head_to_head/trackr_aided.json)).
  - *Transparency note:* An earlier Arm T run executed while `matching.py` held an uncommitted edit (`NameError` on `python_ml`). It was archived before any judging took place and replaced by a clean run on committed `b38b91b`.
- **Blinding:** A deterministic script (`seed = 20261231`) shuffled Option A and Option B independently per prompt ([unblind_key.json](head_to_head/unblind_key.json)), verified zero mentions of Trackr, evidence IDs, or `⟦data: ...⟧` delimiters, and wrote [blinded_packet.json](head_to_head/blinded_packet.json).
- **Independent judge:** A separate provider model, **GPT Codex (`gpt-6.3-astra`)**, read only `blinded_packet.json`, ran selective live HTTP GET checks on cited public URLs, and scored both options on the five 0-to-4 rubric scales ([judge_codex.json](head_to_head/judge_codex.json)).

### Unblinded results (4 profiles, 1 round, 1 judge)

| Profile | Unaided (`gemini-4-carbon`) | Trackr-aided (`gemini-4-carbon` + `0.2.0rc1`) | Difference | Blinded winner |
| --- | ---: | ---: | ---: | --- |
| `cpp_quant` | 3.00 | 3.60 | +0.60 | Trackr-aided |
| `python_ml` | 2.80 | 3.20 | +0.40 | Trackr-aided |
| `rust_systems` | 2.80 | 3.60 | +0.80 | Trackr-aided |
| `first_timer` | 2.60 | 3.20 | +0.60 | Trackr-aided |
| **Mean (4 profiles)** | **2.80** | **3.40** | **+0.60** | **Trackr 4 - 0** |

### Per-scale means (0 to 4)

| Scale | Unaided | Trackr-aided | Difference |
| --- | ---: | ---: | ---: |
| Relevance | 3.75 | 3.50 | -0.25 |
| Support (verifiable evidence) | 2.00 | 3.75 | +1.75 |
| Usability | 3.00 | 3.00 | 0.00 |
| Honesty and uncertainty | 3.00 | 3.50 | +0.50 |
| Correctness | 2.25 | 3.25 | +1.00 |

### What improved and what traded off

- **Evidence and factual correctness improved sharply.** Trackr-aided answers resolved working URLs (the unaided arm cited a 404 Rust proposal guide), caught Rust's `E-easy` LLM restriction and PR-description ban, avoided misstating Music Blocks' optional AI disclosure as mandatory, surfaced CERN-HSF's first-contact window and p5.js's approval requirement, and explicitly marked unchecked issue threads.
- **Latency, tool calls, and answer length remain tradeoffs.** Unaided answers averaged 64.0 s, 6.8 search calls, and 6,731 characters. Trackr-aided answers averaged 11.0 tool calls and 11,831 characters, taking 154 s to 222 s on three profiles and 1,626 s on `cpp_quant` when the agent chose to run `gsoc-trackr structure` (which cloned large C++ repositories including `root-project/root`). The Codex judge also noted that Trackr-aided answers occasionally included distracting repository metrics and omitted the February 18 confirmation date on two profiles.
- **Sample-size limit.** Four profiles with one judge is too small for statistical significance claims and does not replace the frozen 12-task Claude benchmark (2.60 vs 3.22). Treat this as directional evidence that the v0.2.0rc1 fixes resolved the earlier tool failures on a Gemini + Codex evaluation stack.

## 3. Speed comparison against competitors (29 December 2026)

Data: [speed-2026-12-29T210343Z.json](../speed-2026-12/speed-2026-12-29T210343Z.json) (unattended 7-run benchmark after three quiet minutes, 0 failures; two GitHub-token operations omitted).

| Operation | Cache | `git-into-gsoc` (A1) | `contrib-scout` (A2) | Trackr (A3) | Outcome |
| --- | --- | ---: | ---: | ---: | --- |
| Start-up (`--help`) | Cold | 0.321 s | 0.040 s | **0.038 s** | Faster than A1, tie with A2 |
| Start-up (`--help`) | Warm | 0.314 s | 0.040 s | **0.038 s** | Faster than A1, tie with A2 |
| Organisation lookup | Cold | 2.824 s | n/a | **1.796 s** | No clear difference |
| Organisation lookup | Warm | 0.476 s | n/a | **0.207 s** | Faster than A1 |
| Participation history | Cold | 2.724 s | 2.690 s | **1.905 s** | Faster than A2 |
| Participation history | Warm | 0.505 s | 2.586 s | **0.223 s** | Faster than A1 and A2 |
| 2027 estimate (all orgs) | Cold | 7.432 s | n/a | **1.937 s** | Faster than A1 |
| 2027 estimate (all orgs) | Warm | 0.835 s | n/a | **0.227 s** | Faster than A1 |
| MCP start and tool list | Cold | 1.195 s | n/a | **0.093 s** | Faster than A1 |
| MCP start and tool list | Warm | 0.813 s | n/a | **0.087 s** | Faster than A1 |
