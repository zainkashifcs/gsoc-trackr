# Held-Out Policy Evaluation Key v2 (`evaluations/v03/policy_heldout_v2_key.json`)

## Purpose & Strict Blinding Guarantee

This file documents the fresh **12-organisation blind held-out ground-truth policy key (`policy_heldout_v2_key.json`)** constructed for Phase E of the **GSoC Trackr v0.3 Engineering Programme**.

- **100% Blind construction:** Built entirely from primary public upstream documentation without reading or inspecting `src/gsoc_trackr/repo/policy*.py`, `tests/test_policy*.py`, or any Trackr extraction heuristics.
- **100% Disjointness from all 26 prior organisations:** Every organisation and repository in `policy_heldout_v2_key.json` is strictly disjoint from **both**:
  - **Legacy 10-organisation benchmark:** `LLVM`, `CGAL`, `VideoLAN`, `MariaDB`, `CERN-HSF/ROOT`, `HPX (Ste||ar group)`, `ns-3`, `OpenCV`, `pgRouting`, `P4`
  - **December 2026 16-organisation held-out key v1 (`heldout-2026-12`):** `NumFOCUS (Matplotlib)`, `SymPy`, `Django Software Foundation`, `Zulip`, `QEMU`, `Git`, `The Rust Foundation`, `Oppia Foundation`, `Processing Foundation (p5.js)`, `KubeVirt`, `The Julia Language`, `AnkiDroid`, `Tiled`, `checkstyle`, `Synfig`, `GNSS-SDR`
- **Live GSoC 2025/2026 archive verification:** Every organisation's participation in GSoC 2025 and/or GSoC 2026 was verified directly against the official Google Summer of Code program JSON API (`https://summerofcode.withgoogle.com/api/program/2025/organizations/` and `2026/organizations/`) on `2026-12-31 UTC`.
- **Schema compatibility:** Matches the exact JSON schema and 7-topic `label_taxonomy` of [`evaluations/heldout-2026-12/policy_heldout_key.json`](../heldout-2026-12/policy_heldout_key.json).

---

## Organisation Selection, Technical Diversity & Controls

The 12 fresh organisations span **12 programming languages** (`C`, `C++`, `Python`, `Cython`, `Rust`, `SQL`, `Go`, `Java`, `TypeScript`, `JavaScript`, `Lua`, `Assembly`) and **12 distinct engineering domains**:

| # | Organisation | Primary Repo | GSoC Years | Languages | Domain | Key Policy Testing Characteristics |
|---:|---|---|---|---|---|---|
| 1 | **FreeCAD** | `FreeCAD/FreeCAD` | 2025, 2026 | C++, Python | Parametric 3D CAD & Engineering | Dedicated `AI_POLICY.md`, PR-template prose ban, GSoC wiki proposal AI ban, newcomer AI discouragement & heightened scrutiny, `Assisted-by` trailer disclosure. |
| 2 | **JabRef e.V.** | `JabRef/jabref` | 2025, 2026 | Java | Academic Reference Management | `AI_USAGE_POLICY.md` assistive-only code rule, PR communication AI ban, GSoC site proposal restriction, exact model ID + AIL disclosure, required JabRef contribution link. |
| 3 | **MDAnalysis** | `MDAnalysis/mdanalysis` | 2025, 2026 | Python, Cython, C++ | Molecular Dynamics & Computational Biophysics | `AI_POLICY.md` v2.0 (`2026-12-05`), stricter newcomer generative-AI rejection, GSoC pre-proposal & full proposal generative-AI ban + non-AI certification, mandatory pre-proposal/interview gate. |
| 4 | **Apache DataFusion** | `apache/datafusion` | 2025 | Rust, SQL | Analytical Query Engine & Databases | Secondary doc `docs/source/contributor-guide/ai-policy.md`, bans autonomous agents & "AI dumps", flags rapid first-timer agent PRs as spam, no general disclosure checkbox in PR template. |
| 5 | **kro \| Kube Resource Orchestrator** | `kubernetes-sigs/kro` | 2025 | Go | Cloud-Native Kubernetes Orchestration | Permissive Kubernetes AI Guidance (`code: allowed`, `proposal: allowed` with human accountability), bans AI commit messages/trailers & agent review replies, requires one-time PR disclosure. |
| 6 | **Neovim** | `neovim/neovim` | 2025, 2026 | C, Lua | Extensible Text Editor & Systems Tooling | Bans "one-shot" AI PRs and verbose AI testing noise in PR descriptions, `AGENTS.md` mandates generic `AI-assisted` commit trailer *without* model names, issue-tracker GSoC question ban. |
| 7 | **Mixxx** | `mixxxdj/mixxx` | 2025, 2026 | C++, JavaScript | Real-Time DJ Audio Mixing Software | `AGENTS.md` bans autonomous PRs/replies & mandates start/end AI text disclaimers; `Gsocadvice` wiki runs AI detectors on GSoC proposals/code with immediate disqualification and mandates early `#gsoc` Zulip introduction. |
| 8 | **ScummVM** | `scummvm/scummvm` | 2025, 2026 | C++, Assembly | Classic Game Engine Recreation | `AI-GUIDELINES.md` & PR template mandate human-written PR descriptions/commit logs, reserve extensive AI code generation for established team members, mandate PR disclosure, and expect a GSoC bug-fix PR. |
| 9 | **ArduPilot** | `ArduPilot/ardupilot` | 2025, 2026 | C++, Python, Lua | Autonomous Robotics & UAV Flight Control | Safety-critical `AGENTS.md` rules requiring disclosure, full line-by-line understanding, and no raw AI discussion replies; GSoC docs explicitly note existing PRs are *not* required and forbid asking "how/where to contribute". |
| 10 | **rocket.chat** | `RocketChat/Rocket.Chat` | 2025, 2026 | TypeScript, JavaScript | Enterprise Team Communication | Split-repo edge case: main repo (`RocketChat/Rocket.Chat`) states no contributor AI policy (`not stated` on code/PR text/newcomers/disclosure), while `RocketChat/google-summer-of-code` restricts LLM/agent-created GSoC proposals (`proposal: restricted`). |
| 11 | **Jenkins** *(False-Positive AI Control #1)* | `jenkinsci/jenkins` | 2025, 2026 | Java | Continuous Integration & Delivery Automation | **True `not stated` across all 5 AI topics** while GSoC 2026 project ideas explicitly feature `LLM, AI/ML` and `AI Chatbot` topics—high-signal false-positive abstention test, paired with public-only mentor contact rules. |
| 12 | **SageMath** *(False-Positive AI Control #2)* | `sagemath/sage` | 2025, 2026 | Python, Cython | Computational Mathematics & Computer Algebra | **True `not stated` across all 5 AI topics** across `CONTRIBUTING.md`, `PULL_REQUEST_TEMPLATE.md`, Sphinx developer docs, and MoinMoin GSoC wikis, paired with mailing-list contact etiquette and recommended PRs. |

---

## Live Programmatic Verification (`2026-12-31T20:48:00Z`)

1. **Primary sources audited:** Across the 12 projects, 61 primary source URLs (`CONTRIBUTING.md`, `AI_POLICY.md` / `AI_USAGE_POLICY.md` / `AI-GUIDELINES.md`, `AGENTS.md` / `CLAUDE.md`, `.github/PULL_REQUEST_TEMPLATE.md`, Sphinx/Markdown contributor guides, GitHub wikis/issues, and official GSoC application pages) were audited read-only over HTTPS with zero credentials and zero anti-bot/CAPTCHA bypasses.
2. **100% programmatic quote verification:** All **56 non-`not stated` verbatim quotes** (across **26 unique live primary `https://` URLs** and **84 total project-topic cells**, with **28 `not stated` cells**) passed automated live HTTPS retrieval and substring assertion on `2026-12-31T20:50:51Z` (`55/56` exact raw character-for-character substring matches; `1/56` exact match after collapsing HTML newline wrapping on `jenkins.io`).
3. **Canonical redirect hygiene:** During live verification, `kro-run/kro/issues/288` was detected as transferred to `kubernetes-sigs/kro/issues/288` and updated to its canonical HTTP 200 URL.

---

## Label Distribution (12 Projects × 7 Topics = 84 Cells)

| Topic | Distribution |
|---|---|
| `code` | `restricted`: 8, `not stated`: 3, `allowed`: 1 |
| `pull_request_text` | `restricted`: 6, `banned`: 3, `not stated`: 3 |
| `proposal` | `not stated`: 6, `banned`: 3, `restricted`: 2, `allowed`: 1 |
| `newcomer_issues` | `not stated`: 8, `restricted`: 4 |
| `disclosure` | `required`: 8, `not stated`: 4 |
| `early_contact` | `allowed`: 6, `restricted`: 5, `not stated`: 1 |
| `entry_task` | `recommended`: 5, `required`: 4, `not stated`: 3 |
