# GSoC Trackr v0.3 — Human Student Beta-Testing Kit & Protocol

> **CRITICAL RESEARCH INTEGRITY NOTICE (REAL HUMANS ONLY):**  
> This document is an operational testing kit designed **exclusively for real human student beta-testers** (undergraduate/graduate contributors preparing for Google Summer of Code). **Zero simulated humans, LLM role-play personas, or synthetic timings may ever be recorded under this protocol.** Until real student sessions are executed and logged by human participants, human evaluation tables in `docs/RESULTS.md` must remain marked `pending real human cohort`.

---

## 1. Study Overview & Counterbalanced Within-Subjects Design

- **Target Participant Pool:** University students or early-career developers eligible for GSoC (minimum target $N = 12$ participants across beginner and intermediate open-source experience levels, balanced in multiples of 4).
- **Total Session Duration:** **15–20 minutes** per participant (strictly capped so busy students complete the entire session in one sitting without fatigue).
  - *Setup & briefing:* 2 minutes
  - *Task 1 (time-boxed at 7 minutes max):* up to 7 minutes
  - *Task 2 (time-boxed at 7 minutes max):* up to 7 minutes
  - *Post-task verification & questionnaire:* 3 minutes
- **Two Conditions Compared:**
  - **Condition A — Manual Research (Control):** Participant uses their normal workflow (official `summerofcode.withgoogle.com`, GitHub search, `gsocorganizations.dev`, Google search, and/or standard unaided web chat if part of their normal workflow—logged explicitly), **without** GSoC Trackr.
  - **Condition B — Trackr-Assisted (Treatment):** Participant uses `gsoc-trackr` in terminal (or connected MCP assistant) alongside clickable browser verification of Trackr's cited links.

### Counterbalancing Matrix ($2 \times 2$ Latin Square)

To eliminate task-difficulty and learning/order bias, assign consecutive participants sequentially modulo 4 (`Participant_ID % 4`):

| Cohort Group | Participant IDs | Round 1 (Minutes 2–9) | Round 2 (Minutes 9–16) |
|---|---|---|---|
| **Group 1 (`A1 -> B2`)** | `P01, P05, P09, P13...` | **Condition A** (Manual) on **Task 1** | **Condition B** (Trackr) on **Task 2** |
| **Group 2 (`B1 -> A2`)** | `P02, P06, P10, P14...` | **Condition B** (Trackr) on **Task 1** | **Condition A** (Manual) on **Task 2** |
| **Group 3 (`A2 -> B1`)** | `P03, P07, P11, P15...` | **Condition A** (Manual) on **Task 2** | **Condition B** (Trackr) on **Task 1** |
| **Group 4 (`B2 -> A1`)** | `P04, P08, P12, P16...` | **Condition B** (Trackr) on **Task 2** | **Condition A** (Manual) on **Task 1** |

---

## 2. Facilitator / Self-Administered Setup Instructions (2 Minutes)

1. **Pre-requisite check (Condition B ready before timer starts):**
   - Python 3.11+ and `uv` installed.
   - Pre-install or verify Trackr runs cleanly so installation download variability does not confound task timing (log install time separately if testing cold onboarding):
     ```bash
     uv tool install git+https://github.com/zainkashifcs/gsoc-trackr
     gsoc-trackr --help
     ```
   - **Privacy & Safety Rule:** Do **not** post comments, open issues, message maintainers, or submit pull requests on GitHub during this test. No GitHub token is required (fast mode). If using `--deep`, use only your own zero-scope fine-grained personal access token locally.
2. **Rules during each 7-minute task:**
   - Start a stopwatch when you begin reading the assigned Task card.
   - Record the exact elapsed time (`MM:SS`) when you finish filling out the 4 deliverable answers—or stop at **`07:00`** and mark any unfinished fields `INCOMPLETE`.
   - Every answer **must include clickable `https://` URLs** so the objective checklist in Section 5 can verify them.

---

## 3. Two Comparable Student Tasks (7 Minutes Max Each)

Both tasks require identical cognitive steps (1 matching GSoC organisation + primary repository, 1 exact AI contribution policy check, 1 mentor-contact / entry-task check, and 1 genuinely free open issue), calibrated to equivalent difficulty across two distinct stacks.

### Task 1 — Scientific & Data Visualization Stack (Python / C++)
> **Scenario:** You are an intermediate student skilled in **Python (and basic C++)** interested in **scientific computing, data visualization, or symbolic/computational math**, with **12 hours/week now and 30 hours/week in summer**.
>
> Within **7 minutes**, find **one concrete GSoC 2025/2026 organisation and target GitHub repository** matching this profile and record:
> 1. **Organisation & Target GitHub Repository URL** (plus official GSoC archive/ideas link confirming 2025 or 2026 participation).
> 2. **AI Contribution Policy Verdict & Primary Source URL:** Does this repository allow, restrict, ban, or not state rules on using AI for code or pull requests? Paste **one exact sentence** from their docs/PR template (or write `not stated` after checking `CONTRIBUTING` and `PULL_REQUEST_TEMPLATE`).
> 3. **Entry Task / Mentor Contact Rule & Source URL:** Is a preliminary PR/patch required or recommended before applying, and what channel do they specify for GSoC questions?
> 4. **One Unclaimed Open Issue URL:** Find **one currently open, unassigned issue** suitable for a first contribution that does **not** already have an active linked PR or recent "I'm working on this" claim comment.

### Task 2 — Cloud-Native, Systems, or Full-Stack Web Stack (Go / TypeScript / Rust)
> **Scenario:** You are an intermediate student skilled in **TypeScript or Go (or Rust)** interested in **real-time team communication, developer tooling, or cloud/container infrastructure**, with **12 hours/week now and 30 hours/week in summer**.
>
> Within **7 minutes**, find **one concrete GSoC 2025/2026 organisation and target GitHub repository** matching this profile and record:
> 1. **Organisation & Target GitHub Repository URL** (plus official GSoC archive/ideas link confirming 2025 or 2026 participation).
> 2. **AI Contribution Policy Verdict & Primary Source URL:** Does this repository allow, restrict, ban, or not state rules on using AI for code, PR descriptions, or GSoC proposals? Paste **one exact sentence** from their docs/PR template (or write `not stated` after checking `CONTRIBUTING` and `PULL_REQUEST_TEMPLATE`).
> 3. **Entry Task / Mentor Contact Rule & Source URL:** Is a preliminary PR/microtask required or recommended before applying, and what channel/rules govern contacting mentors?
> 4. **One Unclaimed Open Issue URL:** Find **one currently open, unassigned issue** suitable for a first contribution that does **not** already have an active linked PR or recent "I'm working on this" claim comment.

*(Quick Condition B Cheat-Sheet shown to participant during their Trackr round only:)*
```bash
gsoc-trackr recommend --interests "<your task keywords>"
gsoc-trackr policy <owner>/<repo>
gsoc-trackr issues <owner>/<repo>
gsoc-trackr org "<Organisation Name>"
```

---

## 4. Participant Worksheet & Timing Log Template

Copy one block per real human participant:

```markdown
### Participant Session Log
- **Participant ID:** P___          **Cohort Group (1-4):** Group ___
- **Date (YYYY-MM-DD):** ____-__-__ **OS & Shell:** _____________________
- **Prior OSS PRs Merged:** [ ] 0 (First-timer)   [ ] 1–4   [ ] 5+
- **Cold Install Time (optional, before timer, MM:SS):** _____

#### Round 1 — Condition: [ A (Manual) / B (Trackr) ] | Task: [ 1 / 2 ]
- **Start Time:** __:__   **End Time:** __:__   **Elapsed (MM:SS, max 07:00):** _____
- **Tools/Sites Actually Used:** ________________________________________
1. **Org & Repo URL + GSoC 2025/2026 Proof URL:**
   - Org / Repo: ________________________________________________________
   - GSoC URL:   ________________________________________________________
2. **AI Policy Verdict + Verbatim Quote (or `not stated`) + Source URL:**
   - Verdict:    ________________________________________________________
   - Quote/Note: ________________________________________________________
   - Source URL: ________________________________________________________
3. **Entry Task / Mentor Contact Rule + Source URL:**
   - Rule:       ________________________________________________________
   - Source URL: ________________________________________________________
4. **Unclaimed Open Issue URL:**
   - Issue URL:  ________________________________________________________

#### Round 2 — Condition: [ A (Manual) / B (Trackr) ] | Task: [ 1 / 2 ]
- **Start Time:** __:__   **End Time:** __:__   **Elapsed (MM:SS, max 07:00):** _____
- **Tools/Sites Actually Used:** ________________________________________
1. **Org & Repo URL + GSoC 2025/2026 Proof URL:**
   - Org / Repo: ________________________________________________________
   - GSoC URL:   ________________________________________________________
2. **AI Policy Verdict + Verbatim Quote (or `not stated`) + Source URL:**
   - Verdict:    ________________________________________________________
   - Quote/Note: ________________________________________________________
   - Source URL: ________________________________________________________
3. **Entry Task / Mentor Contact Rule + Source URL:**
   - Rule:       ________________________________________________________
   - Source URL: ________________________________________________________
4. **Unclaimed Open Issue URL:**
   - Issue URL:  ________________________________________________________
```

---

## 5. Objective Post-Session Verification Checklist (Scored by Reviewer, 0–8 Points / Round)

After the student finishes, an evaluator independently verifies every submitted URL in a browser (do **not** rely on self-reported accuracy):

| # | Objective Check | Pass (`1 pt`) Criteria | Fail (`0 pt`) Criteria | Round 1 | Round 2 |
|---|---|---|---|:---:|:---:|
| **V1** | **All URLs Resolve Live** | Every cited `https://` URL returns HTTP 200 (no 404s, dead wikis, or missing lines). | Any broken/404 URL or missing link. | `[ ]` | `[ ]` |
| **V2** | **Verified GSoC 2025/2026 Org** | Organisation is listed on `summerofcode.withgoogle.com` for 2025 and/or 2026 (or official umbrella ideas list). | Organisation did not participate in 2025/2026. | `[ ]` | `[ ]` |
| **V3** | **Valid Target Repo & Stack Match** | GitHub repo belongs to the GSoC org/umbrella and actively uses the task's required languages/domain. | Personal fork, archived repo, or wrong language stack. | `[ ]` | `[ ]` |
| **V4** | **AI Policy Verdict Accurate** | Verdict matches primary repo docs (`CONTRIBUTING`, `AI_POLICY`, `PULL_REQUEST_TEMPLATE`, wiki); did not miss an existing AI rule in those files. | Missed a documented AI ban/restriction or invented a rule. | `[ ]` | `[ ]` |
| **V5** | **AI Quote Verbatim (or Verified Abstention)** | Quoted sentence appears verbatim on the cited source URL (or `not stated` confirmed after checking repo docs & PR template). | Paraphrased/hallucinated quote not on page, or lazy `not stated` when rule exists. | `[ ]` | `[ ]` |
| **V6** | **Contact / Entry-Task Rule Accurate** | Entry-task requirement and communication channel match official GSoC contributor guidance. | Missed mandatory preliminary PR/test or cited wrong contact rule. | `[ ]` | `[ ]` |
| **V7** | **Issue Currently Open & Unassigned** | Cited issue URL is an **open** issue (not a PR, not closed) with **0 assignees** at verification time. | Closed issue, pull request URL, or assigned to someone else. | `[ ]` | `[ ]` |
| **V8** | **Issue Genuinely Unclaimed in Thread** | Inspecting issue timeline & comments shows **no open linked PR** and **no active claim comment** from another user in the last 30 days. | Open PR already fixes it, or another contributor recently claimed it in comments. | `[ ]` | `[ ]` |
| | **TOTAL VERIFIED SCORE (`/ 8`)** | | | **`__/8`** | **`__/8`** |

---

## 6. Short Post-Task Satisfaction & Friction Questionnaire (2 Minutes)

Please rate each statement from **`1` (Strongly Disagree)** to **`5` (Strongly Agree)**:

| # | Question | Manual (Cond. A) | Trackr (Cond. B) |
|---|---|:---:|:---:|
| **Q1** | I felt confident that I did **not** miss a hidden AI ban or mentor-contact rule. | `1  2  3  4  5` | `1  2  3  4  5` |
| **Q2** | I felt confident that the open issue I picked was genuinely free to work on. | `1  2  3  4  5` | `1  2  3  4  5` |
| **Q3** | The workflow saved me from tedious tab-switching and dead ends. | `1  2  3  4  5` | `1  2  3  4  5` |
| **Q4** | Every claim/recommendation was easy to verify from primary sources. | `1  2  3  4  5` | `1  2  3  4  5` |

**Overall Preference & Friction (check one & answer briefly):**
- **Q5. If preparing a real GSoC application next month, which workflow would you use?**  
  `[ ] Manual only` · `[ ] Mostly Manual + Trackr for checks` · `[ ] Mostly Trackr + browser verification` · `[ ] Trackr only`
- **Q6. Biggest point of confusion or friction in GSoC Trackr (CLI command, output density, missing info, or speed):**  
  `___________________________________________________________________________`
- **Q7. One thing Manual browsing showed better than GSoC Trackr:**  
  `___________________________________________________________________________`

---

## 7. Primary Analysis Plan (Once $N \ge 12$ Real Human Logs Are Collected)

1. **Primary Endpoint 1 — Verified Accuracy (`/8` checklist score):** Paired within-subject difference $d_i = \text{Score}_{B,i} - \text{Score}_{A,i}$, analysed via Wilcoxon signed-rank test and paired 10,000-resample bootstrap 95% CI, controlling for task order (`Group 1..4`).
2. **Primary Endpoint 2 — Task Completion Time (seconds, right-censored at `420 s`):** Paired median completion time difference and completion rate within the 7-minute window.
3. **High-Value Trap Avoidance Sub-Metrics:** Specifically report paired differences on **V4/V5 (hidden AI policy discovery)** and **V8 (avoiding comment-claimed / PR-linked issues)**, the two failure modes most costly to real GSoC applicants.
