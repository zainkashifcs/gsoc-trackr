# Held-Out Policy Evaluation Key (`heldout-2026-12`)

## Purpose & Independence

This directory contains a fresh, independent, blind held-out ground-truth key (`policy_heldout_key.json`) for evaluating GSoC Trackr's repository and GSoC policy extraction across **16 real, GitHub-hosted Google Summer of Code organisations**.

- **Blind construction:** Created without reading or inspecting `src/gsoc_trackr/repo/policy.py`, `policy_sources.py`, or any existing files under `src/`, `tests/`, or `benchmarks/`.
- **Complete disjointness:** All 16 organisations are completely disjoint from the legacy 10-project benchmark set (`LLVM`, `CGAL`, `VideoLAN`, `ns-3`, `MariaDB`, `CERN-HSF ROOT`, `OpenCV`, `pgRouting`, `HPX`, `P4`).
- **Live GSoC participation verification:** Every organisation's GSoC 2025 and/or 2026 participation was verified directly against the official Google Summer of Code program API (`https://summerofcode.withgoogle.com/api/program/2025/organizations/` and `2026`) and official umbrella lists (Matplotlib verified in `numfocus/gsoc/blob/HEAD/2026/ideas-list.md`).

## Organisation Selection & Diversity

The 16 projects span 9+ primary programming languages (Python, C, C++, Rust, Java, TypeScript, JavaScript, Go, Julia, Kotlin) and 14+ technical domains (Scientific Visualization, Symbolic Mathematics, Web Frameworks, Team Chat, Virtualization/Systems, Version Control, Compilers, EdTech, Creative Coding/Graphics, Cloud Native, Scientific Computing/ML, Mobile, Game Development Tools, Static Analysis, 2D Animation, and Signal Processing/SDR).

The set intentionally tests both recall and abstention:
- **Explicit AI bans** on code (`mapeditor/tiled`), PR/commit text (`matplotlib/matplotlib`, `sympy/sympy`, `qemu/qemu`, `git/git`, `rust-lang/rust`), GSoC proposals (`sympy/sympy`, `zulip/zulip`, `git/git`, `rust-lang/rust`, `mapeditor/tiled`), and newcomer/good-first issues (`matplotlib/matplotlib`, `ankidroid/Anki-Android`).
- **Restricted / conditional AI + mandatory disclosure** (`matplotlib/matplotlib`, `sympy/sympy`, `django/django`, `zulip/zulip`, `qemu/qemu`, `rust-lang/rust`, `processing/p5.js`, `kubevirt/kubevirt`, `JuliaLang/julia`, `ankidroid/Anki-Android`).
- **Permissive / AI-welcoming policies** (`oppia/oppia`, `kubevirt/kubevirt`, `JuliaLang/julia`).
- **True `not stated` AI-policy controls (3 projects):** `checkstyle/checkstyle`, `synfig/synfig`, and `gnss-sdr/gnss-sdr`. Crucially, both `checkstyle/checkstyle` and `gnss-sdr/gnss-sdr` mention LLMs/AI solely as *project idea topics* (XPath LLM generation; AI signal-processing techniques) while stating no contributor AI policy—making them high-signal false-positive abstention tests.
- **Explicit GSoC contact and entry-task rules:** Includes channel/window restrictions (`django/django`, `git/git`, `rust-lang/rust`, `oppia/oppia`, `ankidroid/Anki-Android`), hard PR/microproject prerequisites (`sympy/sympy`, `git/git`, `oppia/oppia`, `kubevirt/kubevirt`, `ankidroid/Anki-Android`, `checkstyle/checkstyle`, `synfig/synfig`), recommended contributions, and an explicit non-requirement (`processing/p5.js`, mapped to `not stated` within the `required | recommended | not stated` enum and documented in `notes`).

## Verification Methodology

1. **Primary sources audited (2026-12-31 UTC):** For each repository, live primary URLs were fetched directly, including `CONTRIBUTING.md` / `.github/CONTRIBUTING.md` / `CONTRIBUTING.rst`, `AI_POLICY.md` / `AI_USAGE_POLICY.md`, `AGENTS.md` / `CLAUDE.md`, `.github/PULL_REQUEST_TEMPLATE.md` / `.github/pull_request_template.md`, developer documentation (e.g., `docs/devel/llm-usage.rst`, `submitting-patches.txt`, `Documentation/SubmittingPatches`, `forge.rust-lang.org/policies/llm-usage.html`), GitHub wikis, and official GSoC ideas/contributor guide pages.
2. **Programmatic verbatim quote validation:** Every non-`not stated` entry (72 quotes total across 112 project-topic cells) was verified programmatically on 2026-12-31 UTC by fetching its live `url` and asserting exact substring presence (raw text for GitHub blob files; browser-rendered text with inline formatting tags stripped for HTML/wiki pages).
3. **Anti-bot gate compliance:** `https://wiki.qemu.org/Google_Summer_of_Code_2026` was gated behind an Anubis proof-of-work challenge during verification and was intentionally not bypassed; accordingly, QEMU's GSoC-wiki-only topics (`proposal`, `early_contact`, `entry_task`) are recorded as `not stated` with an explicit note, while its repository-hosted AI policies (`code`, `pull_request_text`, `disclosure`) are verified directly from `qemu/qemu` on GitHub.

## Label Distribution (16 Projects × 7 Topics = 112 Cells)

| Topic | Distribution |
|---|---|
| `code` | `restricted`: 9, `allowed`: 3, `not stated`: 3, `banned`: 1 |
| `pull_request_text` | `banned`: 5, `not stated`: 5, `restricted`: 3, `mentioned`: 2, `allowed`: 1 |
| `proposal` | `not stated`: 8, `banned`: 5, `restricted`: 3 |
| `newcomer_issues` | `not stated`: 11, `restricted`: 3, `banned`: 2 |
| `disclosure` | `required`: 10, `not stated`: 6 |
| `early_contact` | `allowed`: 8, `restricted`: 5, `not stated`: 3 |
| `entry_task` | `required`: 7, `recommended`: 5, `not stated`: 4 |
