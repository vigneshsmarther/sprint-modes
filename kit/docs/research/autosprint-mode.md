# Autosprint: A Five-Model, Eleven-Step Pipeline for Unattended Micro-Sprints

**Project:** Eatspot (restaurant table and takeaway booking, Australia) — Track A (API, admin, app wiring)

**Period covered:** 2026-10-26 (mode created) to 2026-10-31 (worker switched to Haiku xhigh)

**Sources:** `tools/autosprint.py`, `tools/ultrasprint.py`, `tools/sprint_runner.py`, `.claude/skills/autosprint/SKILL.md`, run logs and reports in `review/ultra/` (git-ignored), `review/ultra/GAPS.md`, `review/ultra/autosprint-ratings.md`, `docs/sprints/autosprint-ratings.md`, `docs/plan/progress.md`, git history.

**Status of numbers:** every time, cost and score below is copied from the run logs or the Inspector's ratings. Costs are **list-price estimates** printed by the driver, not invoiced spend. OpenCode Go calls show $0.00 because that plan is flat-rate.

---

## Abstract

Autosprint is an unattended mode that runs a range of ~30–60 minute micro-sprints from plan to merge with no user approvals in between. It splits the work of one sprint into eleven steps and gives each step to the cheapest model that can do it reliably, across three accounts: a Claude $200 plan, a second Claude $20 plan, and OpenCode Go. Five models take part: **Sonnet 5.5** (orchestrator and close), **Opus 5.5** (pre-check, review check, merge gate, step-ins, Inspector), **Haiku 5.5** (build worker and tester), **DeepSeek V4.1 Flash** (drafter and fixer) and **Muse Spark 1.3 Contributor** (reviewer). A Python driver runs the steps, keeps state for resume, and decides most gates itself at zero token cost.

From 26 to 28 October 2026 the mode closed **11 sprints** (W7e–W9d) in **620 sprint-minutes** (56 min average) for about **$75 list** in total (about $6.8 per sprint). No sprint needed a recovery, a fallback model, or a user fix note beyond one. After every sprint an Opus "Inspector" scored the whole flow from 0 to 10. The average was **7.4**. It rose from 6–7 in the first W8 sprints to 8–9 by W9b–W9d, because the Inspector's gap list (G1–G19) fed back into the rule files and the driver. Switching the build worker from Sonnet low to Haiku medium cut the mean sprint time from 60 to 46 minutes, and the scores went up rather than down.

---

## 1. Introduction

### 1.1 Problem
Eatspot is built in **micro-sprints** (ADR-006). Each one is a single slice of one feature, about 30 minutes, with its own sprint file (Plan · Handoff · Report · Review · Closure), its own branch `sprint/SNN-name` and its own CI run. The method works, but run by hand each sprint needs the user five or six times: approve the plan, pick a worker, read the review, approve fixes, approve the merge. With 100+ sprints on the roadmap, the user's attention became the bottleneck, and so did the cost of running every role on top models.

### 1.2 Lineage
Autosprint is the last step in a series of increasingly automated modes:

| Mode | Date (first) | What it automated | Who still decided |
|---|---|---|---|
| Manual skills (`plan-sprint`, `review-sprint`, `close-sprint`) | S01 | Nothing; the skills structure the work | User, every step |
| `/run-sprint` | early S-sprints | One sprint end to end: Opus plans, Sonnet builds, Opus reviews and fixes | User: "Merge?" |
| `/run-sprint-oc`, `-qoder`, `-muse`, `-haiku-20` | S07–S18 | Cheaper external workers (DeepSeek, Muse, Haiku), one session per task through `tools/sprint_runner.py` | User: "Merge?" |
| `/ultrasprint` | 2026-10-21 | A **range** of sprints with no approvals; headless Sonnet orchestrator, Opus superior | Driver + Opus gates |
| **`/autosprint`** | **2026-10-26** (`0472b99a`) | Same as ultrasprint, but every role moves to its cheapest reliable model, plus a parallel drafter, early CI, a zero-token merge gate and a self-rating Inspector | Driver; Opus only on a gap |

`tools/autosprint.py` **subclasses** `tools/ultrasprint.py` (class `AutoRun(us.Run)`). Every ultrasprint rule still applies: phases, state files and resume, range rules, stops, step-ins, limits, the no-merge worktree mode, and "never push main". Autosprint changes only who does each step and adds the steps it is missing.

### 1.3 Contributions
1. A role-to-model assignment across five models and three accounts, with a fallback for each role (§3).
2. An 11-step sprint pipeline where drafting, pre-checking and CI overlap with the build (§4).
3. Deterministic, zero-token gates, so the expensive model is called only when something is wrong (§4, step 9).
4. A built-in measurement loop: per-sprint Inspector ratings, a running gap register, and committed summary rows (§8).
5. An evaluation over 11 real production sprints (§7).

---

## 2. Background: the micro-sprint method

### 2.1 Sprint file
Each sprint has one file, `docs/sprints/SNN-short-name.md`, and every role writes only its own section:

| Section | Written by | Content |
|---|---|---|
| Plan | orchestrator (from the approved draft) | Goal, ACs with exact values, Allowed files, "Do not build", read list, tasks T1..Tn with briefs, VERIFY lines, test-line estimates, CI areas |
| Handoff | orchestrator | Worker model, branch, runner plan (`eatspot-oc-SNN-plan.json`) |
| Report | worker (and the orchestrator for the summary) | What was built per task, runner flags, 9-point self-check |
| Review | reviewer + tester (+ Opus check) | Findings with severity, test results, mutations, golden diffs |
| Closure | close step | Merge commit, Definition of Done, lessons, pending rows, **Context for next sprint** pack |

Status moves through Planned → In progress → In review → Fixing → Closed.

### 2.2 Constraints the mode must respect
- Golden rules in `AGENTS.md`: stay in scope, never invent facts, every AC has a test with exact values, no secrets, mobile visuals come only from `design/`.
- Size: up to 8 tasks (about 60 minutes) per automated sprint. Complex logic is capped at 6. Each test file is capped at 300 lines.
- CI budget (ADR-007): CI runs by hand on the sprint branch, only for the changed areas. Docs-only and merge commits on `main` carry `[skip ci]`.
- Only the orchestrator merges. `main` is merged **locally** and never pushed by the mode. The user pushes.

---

## 3. System design

### 3.1 The team (user decision 2026-10-26; worker changed 2026-10-28 and 2026-10-31)

| Role | Model and effort | Account | Why this model |
|---|---|---|---|
| Orchestrator (plan copy, Report, small fixes) and Close | Sonnet 5.5 medium | claude ($200) | Reliable at following rules and editing docs; cheap enough to run every step |
| Superior: draft pre-check | Opus 5.5 **high** (`draft-checker` agent) | claude ($200) | Medium let wrong dates, goldens and line estimates through in W8a–W8b-2 (scores 5–7), so it moved to high on 2026-10-27 |
| Superior: review check, merge gate on a gap, step-ins, Inspector | Opus 5.5 medium | claude ($200) | Judgment calls on a small input |
| Drafter (next sprint) | DeepSeek V4.1 Flash high (`cc-drafter`) | OpenCode Go | Long reads at flat cost; output always pre-checked by Opus |
| Build worker | Sonnet 5.5 low (`sonnet2low`) → Haiku 5.5 medium (`haiku2med`, from W9b) → **Haiku 5.5 xhigh** (`haiku2xhigh`, 2026-10-31) | claude2 ($20) | Narrow, well-briefed tasks; the $20 plan keeps the $200 limits free |
| Tester | Haiku 5.5 high (`tester` agent) | claude ($200) | Runs scoped tests and at most 4 mutations; about $0.02–$0.13 per sprint |
| Reviewer | Muse Spark 1.3 Contributor xhigh (`cc-reviewer`, read-only) | OpenCode Go | A different model family from the builder, which gives an independent read |
| Fixer | Sonnet medium (<~20 lines) / DeepSeek Flash high (bigger) / Opus step-in (>~100 lines or a design change) | claude / OpenCode Go | Fix size decides the cost |
| Fallback for worker, fixer, reviewer, tester | Sonnet 5.5 low (`sonnetlow`) | claude ($200) | Used at once, with no waiting, on a claude2 limit or a tool that cannot start |

The "five models" are Sonnet, Opus, Haiku, DeepSeek Flash and Muse Spark. The driver itself is a sixth participant that uses no tokens.

### 3.2 Components

| Component | Role |
|---|---|
| `tools/autosprint.py` (772 lines) | The driver. `AutoRun` overrides ultrasprint's phases: `precheck`, `start_drafter`/`ds_draft`, `run_review`/`take_review`, `run_tester`, `early_ci`, `watch_ci`, `inspect`, `record_rating`, `update_gaps`, `commit_ratings`, `report` |
| `tools/ultrasprint.py` | The base loop: range parsing, phases, state files and resume, stops, token rules |
| `tools/sprint_runner.py` (648 lines) | Runs one fresh worker session per task from the runner plan JSON. Checks VERIFY, the 300-line cap, Allowed files and commits, and flags any run whose reported effort differs from the requested one |
| `tools/ds_draft.py` + `tools/draft_lint.py` | The DeepSeek draft protocol (CONFIRM the next sprint id, then draft) and a lint for briefs (WHERE lines, test files near the cap, runner-plan problems) |
| `.claude/agents/draft-checker.md`, `tester.md` | Opus pre-check rules, Haiku tester rules |
| `~/.config/opencode/agents/cc-drafter.md`, `cc-worker.md`, `cc-reviewer.md` | The OpenCode agents |
| `tools/quiet_test.py`, `tools/plan_index.py`, `REPO_MAP.md` | Token-saving helpers: summary-only test output, fact lookup by id, a code map |
| `tools/test_autosprint.py`, `test_ultrasprint.py` | Driver unit tests that make no model calls; required before any driver change |

### 3.3 State, resume and stops
For each sprint the driver writes a state file (for example `PLANNED`, saved with a timestamp). A rerun of the same command resumes from the last state. In run S-20261027-2326, W9b resumed from `PLANNED` saved 12 minutes earlier by the stopped run. When the driver hits something it cannot decide, it prints `STOPPED: <reason>` and exits with code 2. The user decides, and the same command continues.

### 3.4 Overall flow

```mermaid
flowchart TD
  A[1 Plan: copy approved draft<br/>Sonnet medium] --> B{draft exists?}
  B -- no --> B1[1a Draft<br/>DeepSeek Flash] --> C
  B -- yes --> C[2 Pre-check<br/>Opus high: FIXED → APPROVED]
  C -- REPLAN --> R[Opus medium plans]
  R --> D
  C --> D[3 Build, one session per task<br/>Haiku on $20]
  D -.parallel.-> N[4 Draft next sprint<br/>DeepSeek → step 2 at once]
  D --> E[early CI push]
  E --> F[5 Test<br/>Haiku high]
  E --> G[6 Review<br/>Muse Spark]
  F --> H[7 Review check<br/>Opus medium]
  G --> H
  H --> I[8 Fix, test first<br/>Sonnet / DeepSeek / Opus step-in]
  I --> J[9 Merge gate<br/>driver 0 tokens; Opus on a gap]
  J --> K[10 Close: local merge, Closure<br/>Sonnet medium]
  K --> L[11 Inspect and rate<br/>Opus medium]
  L --> A
```

---

## 4. The steps in detail

The skill counts **11 numbered steps** (plus 1a). People sometimes call it "the 10 steps" because step 11, the Inspector, runs after the sprint is already closed. Typical times below come from the 11 closed sprints.

| # | Step | Model | Input → output | Typical time | Typical list $ |
|---|---|---|---|---|---|
| 1 | **Plan**: copy the approved draft into the sprint file; delta-check files changed on `main` since the draft's Base; Opus pre-checks again if a named code file changed (2026-10-27) | Sonnet medium | draft + precheck.md → Plan + Handoff + runner plan | 1.0–2.6 min, plus 0.3–0.5 min per plan-fix call | ~$0.5–1.7 (orchestrator, all steps) |
| 1a | **Draft**, only if the sprint has none | DeepSeek Flash | progress, roadmap, Context pack → `D:/sprint-drafts/sadath/draft-SNN` | 3–15 min | $0 (flat) |
| 2 | **Pre-check** every draft: lint, audit evidence, fix in place, mark `Status: APPROVED` + `Version:` | Opus high | draft → fixed draft + precheck.md | 3.3–11.4 min, 58–117 turns | $1.2–3.3 |
| 3 | **Build**: one fresh session per task, **one try** (2026-10-27); a failed VERIFY, cap or Allowed check becomes a runner flag for review; the runner commits leftover files | Haiku ($20) | brief per task → commits | 1–16 min per task; 15–22 min per sprint (W9) | inside the $20 plan |
| 4 | **Draft next sprint** while the build runs (skipped if a draft exists), then step 2 at once | DeepSeek Flash → Opus | → next draft, pre-checked before the current sprint closes | 2.6–15 min, off the critical path | $0 + pre-check |
| — | **Early CI**: the driver pushes the branch and starts CI for the changed areas as soon as the build ends | driver (`gh`) | → CI run in parallel with steps 5–8 | 7–13 min wall time | 0 tokens |
| 5 | **Test**: scoped tests, goldens, at most 4 mutations; report only | Haiku high | branch → test section | 4.1–8.4 min | $0.02–0.13 |
| 6 | **Review**: read-only, from the commits, **in parallel with the tester** (G1 fix, W9r) | Muse Spark xhigh | commits + Plan → findings | 1.3–4.8 min | $0 (flat) |
| 7 | **Review check**: drop wrong findings, add misses, give each an exact fix and a failing test | Opus medium | findings → verified list | 0.5–1.9 min | $0.5–0.6 |
| 8 | **Fix**, test first (red, then green), routed by size | Sonnet / DeepSeek / Opus | verified list → fix commits + "Fixes applied" | 0 (no findings) to 7.5 min | small |
| 9 | **Merge gate** after CI: driver checks CI green, sections 4–5 filled, pending rows in; Opus only on a gap | driver / Opus medium | → go / step-in | 0 tokens; Opus 0.6 min when triggered | $0 / ~$0.5 |
| 10 | **Close**: local merge into `main`, Closure, lessons, pending rows, Context for next sprint, progress | Sonnet medium | → `main` at a new commit (not pushed) | 1.4–2.4 min | $0.25–0.40 |
| 11 | **Inspect**: up to 3 rule-file edits, then rate the whole mode (Overall 0–10, a score and a gap per step, open flow gaps) | Opus medium | all logs → ratings, GAPS.md, summary row | 1.5–3.0 min | $0.6–1.0 |

### 4.1 Step notes

**Step 1 — Plan.** The orchestrator does not plan. It copies a draft that is already approved, so the expensive thinking (step 2) happens earlier, during the previous sprint's build. Before the build, the driver lints the runner plan and sends small problems back to Sonnet as "Plan fix" calls. For example, in W9b: "T6 VERIFY file … is not in the 'after' tests" and "briefs without WHERE lines: T1–T6" took two calls and 0.9 min.

**Step 2 — Pre-check.** Every draft has gone through `FIXED → APPROVED` so far (16 pre-checks in the logs), and none has come back REPLAN. This is the single most expensive call in a sprint, about 40–60% of the Opus spend, and it runs off the critical path.

**Step 3 — Build.** The worker gets only its task brief, the Allowed list and the read list, never the whole sprint. Until 2026-10-27 the runner retried failed tasks. W8a needed 4 tries over 3 tasks, and W8b needed 6 tries over 3 tasks; a failed try cost 2–10 minutes, often because of the 300-line cap or files outside Allowed. Since then each task runs **once**, and any failure becomes a finding for the fix round (`b45ab114`). Under that rule, W9r and W9b–W9d passed every task on the first try (0 first-pass FAILs in 17 tasks).

**Steps 5–6 — Test and review.** Until W8e the review waited for the tester, which cost 1.5–5 minutes per sprint. From W9r both run at once (`f3090452`). If the after-build check fails, both wait for the Report so that neither works on a broken branch.

**Step 7 — Review check.** This was the best-scored step: 9/10 in every sprint. Muse finds real defects (W8a F-2 major, W8b's blocker) but also raises false positives: 3 of 6 in W8b, 6 non-defects in W8b-2. Opus removes them with reasons and keeps the real ones.

**Step 9 — Merge gate.** Most sprints never call Opus here. Early false alarms ("Fixes applied" written in bold, or as "None.") triggered unneeded Opus gates in W8e and W9r. Gap G2 fixed the parser.

**Step 11 — Inspector.** The Inspector writes a detailed rating to `review/ultra/autosprint-ratings.md` (git-ignored, newest last) and its gap lines to `GAPS.md`. The driver commits one summary row per sprint to `docs/sprints/autosprint-ratings.md` at the next clean `main`.

---

## 5. A sprint end to end: W9b (Customer app Saved screens)

From log `S-20261027-2326.md`, worker Haiku medium:

| Time | Event |
|---|---|
| 23:26 | Resume W9b from state `PLANNED`; runner-plan lint finds 2 problems → 2 Sonnet plan-fix calls (0.9 min, $1.01) |
| 23:27 | Build starts (6 tasks); **in parallel** the DeepSeek drafter starts on the next sprint |
| 23:30 | Drafter: `CONFIRM? W9c …` → CONFIRMED; drafts W9c (7.4 min, 70 turns) |
| 23:37–23:44 | Opus high pre-checks W9c **during the W9b build**: FIXED → APPROVED (6.7 min, $2.43) |
| 23:29–23:50 | T1 1.9, T2 7.2, T3 3.3, T4 3.2, T5 5.8, T6 0.8 min — all PASS on try 1 (T6 with a VERIFY flag) |
| 23:51 | After-build checks (scoped tests, golden test, `flutter analyze`) PASS → **early CI** pushed; review + tester start together |
| 23:56 / 00:00 | Muse review 4.4 min; Haiku tester 8.4 min ($0.04) |
| 00:00 | Sonnet writes the Report, refreshes the planned goldens and compares them with the design PNGs |
| 00:02–00:07 | Review and test run again because the Report commit changed only golden PNGs (the waste later fixed as G14) |
| 00:07 | Opus review check 1.5 min ($0.51): 3 findings, 1 added, 1 removed |
| 00:12–00:21 | CI wait: green on the first run (9 min) |
| 00:21 | Driver gate, 0 tokens: CI green, sections 4 and 5 filled, pending rows in |
| 00:21–00:23 | Sonnet close 1.5 min ($0.29) → **W9b CLOSED in 57 min**, `main` at `d24b8aa2` |
| 00:23 | Inspector (3.0 min, $0.65) **and** W9c's pre-check/build start straight away |

Two kinds of overlap remove most of the idle time. The next sprint's draft and pre-check run inside the current build, and CI runs inside the review. The 9-minute CI wait was the largest fixed cost left.

---

## 6. Replans, recovery and stops

| Path | Trigger | What happens | Seen in these runs |
|---|---|---|---|
| Pre-check REPLAN | Opus judges the draft unusable | Opus medium plans the sprint, as in ultrasprint | 0 times (16 of 16 FIXED → APPROVED) |
| No draft | DeepSeek drafter failed | Opus medium plans | 0 times |
| Re-pre-check | `main` changed a code file the draft names since its pre-check (2026-10-27, `da5aa8ff`) | Opus pre-checks again before the build | Rule active from W8b-2 |
| Plan fix | Runner-plan lint finds problems (VERIFY file not in "after" tests, missing WHERE lines) | Short Sonnet calls patch the Plan | W9b ×2, W9r ×1 |
| Task failure | VERIFY failed, cap exceeded, outside Allowed, no commit | Before 2026-10-27: retry, then the runner stops. After: one try, flag → finding | W8a (4 tries), W8b (6), W8b-2 (1), W8c (3) under the old rule |
| Fix routing | Finding size | <~20 lines Sonnet; bigger DeepSeek; >~100 lines or a design change → Opus step-in (`BIGFIX`) | No Opus BIGFIX used |
| Fallback | claude2 limit, or a role cannot start | Sonnet low on the $200 account, at once | 0 times |
| User fix note | The driver asks the user | — | 1 (W9c) |
| STOPPED | The driver cannot decide | Exit 2 and a reason | 3 times: area unknown for W7e and W9b (fixed by `2046c617`: read the area from the sprint file or draft); "W9p (before the range) is not closed" (the user set W9p to Deferred) |

The design rule behind all of this: **never retry blindly; turn every failure into a written finding or a STOPPED line.** A one-try build is cheaper than retries, because a reviewed fix round is short (2.6–7.5 min) and fixes the real cause.

---

## 7. What each step reads (references)

| Step | Reads |
|---|---|
| Drafter | `AGENTS.md`, `docs/plan/progress.md`, `roadmap.md`, `demo-50.md`, the last Closure's **Context for next sprint** pack, `docs/sprints/drafter.md` / `drafter-app.md`, module docs for the F-xx/AC-xx, `PLAN_INDEX.md` lookups, `REPO_MAP.md`, `design/` for app screens |
| Pre-check | The draft, `draft-checker.md`, `draft_lint.py` output, the fakes and fixtures (AC values are checked against them since G9), `main` at the Base commit (git access added after W8a) |
| Worker | Its task brief only (WHERE lines, Allowed files, VERIFY), `docs/sprints/worker-lessons.md` (rules 1–40+, e.g. rule 19 on mutations, rule 34 `wc -l` before the first run, rule 40 on pending timers), the part `AGENTS.md` files |
| Tester | Sprint ACs, `tester.md` (scoped set, at most 4 mutations, item 5), the goldens |
| Reviewer | Commits on the branch, the Plan, `docs/quality/security.md`, business rules |
| Review check / gate | Findings, the diff, the sprint file sections 4–5, `docs/plan/pending.md` |
| Close | Sprint file, `close-sprint` rules, `progress.md`, `pending.md`, area rule files |
| Inspector | Every per-call log of the sprint, the previous ratings, `GAPS.md`, the rule files it may edit (at most 3 edits) |

---

## 8. Results

### 8.1 Runs

| Run | Range | Worker | Sprints closed | Run minutes | List $ | Note |
|---|---|---|---|---|---|---|
| S-20261026-2346 | W7e | sonnet2low | 0 | — | 1.15 | STOPPED: area unknown |
| S-20261027-0016 | W7e | sonnet2low | 1 | 53 | 4.63 | |
| S-20261027-0120 | W8 | sonnet2low | 2 (W8a, W8b) | 114 | 11.94 | Old retry rule |
| S-20261027-0834 | W8 | sonnet2low | 2 (W8b-2, W8c) | 120 | 13.26 | |
| S-20261027-1109 | W8 | sonnet2low | 2 (W8d, W8e) | 156 | 13.27 | |
| S-20261027-2131 | W9r | sonnet2low | 0 | — | 0.00 | STOPPED: W9p not closed |
| S-20261027-2141 | W9r | sonnet2low | 1 | 39 | 9.36 | |
| S-20261027-2307 | W9b–W9d | haiku2med | 0 | — | 2.56 | STOPPED: area unknown |
| S-20261027-2326 | W9b–W9d | haiku2med | 3 | 138 | 18.60 | Three sprints in one run |
| **Total** | | | **11** | **620** | **≈ 74.8** | ≈ $6.8 per closed sprint |

### 8.2 Per sprint

| Sprint | What it built | Worker | Tasks | Min | Task minutes | First-pass FAIL | Findings (Opus +/−) | Opus min | Rating /10 |
|---|---|---|---|---|---|---|---|---|---|
| W7e | Restaurant app Submit for approval, status screen | Sonnet low | 5 | 53 | 1.9, 8.7, 3.1, 3.1, 2.6 | 0/5 | 5 (+1/−1) | 7.4 | 8 |
| W8a | Restaurant Home dashboard | Sonnet low | — | 53 | (retries) | 3 tries failed | major F-2 | — | 6 |
| W8b | Requests accept / reject | Sonnet low | — | 61 | (retries) | 4 tries failed | blocker + major | — | 6 |
| W8b-2 | Bookings day list | Sonnet low | — | 44 | — | 1 (cap) | F1 major | — | 7 |
| W8c | Booking detail, assign, no-show | Sonnet low | — | 76 | — | 3 | 1 Plan id error | — | 6 |
| W8d | More, Account, Edit profile, logout | Sonnet low | 5 | 94 | 3.3, 7.4, 10.7, 6.9, 16.2 | 0/5 | 3 (0/−1) | 14.1 | 7 |
| W8e | Offline screen, labels, demo APK | Sonnet low | 5 | 62 | 5.2, 4.0, 3.4, 2.4 (T5 failed) | 1/5 | 1 (0/−1) | 12.3 | 7 |
| W9r | Home v2 hardening | Sonnet low | 4 | 39 | 3.4, 7.2, 6.9, 1.6 | 0/4 | 0 (0/−1) | 13.0 | 9 |
| W9b | Saved screens, v2 card, bookmark | Haiku med | 6 | 57 | 1.9, 7.2, 3.3, 3.2, 5.8, 0.8 | 0/6 | 3 (+1/−1) | 8.2 | 8 |
| W9c | Card v2 on Explore | Haiku med | 4 | 49 | 3.8, 4.4, 4.7, 3.9 | 0/4 | 0 | 5.9 | 8 |
| W9d | Home quick search → Explore | Haiku med | 3 | 32 | 6.2, 3.2, 5.6 | 0/3 | 0 | 8.0 | 9 |

A dash means that run's report file was not written (the W8a–W8c run reports are missing), so the value comes only from the log and the rating. Treat those rows as partial.

### 8.3 Aggregates

| Measure | Sonnet low worker (8 sprints) | Haiku medium worker (3 sprints) | All 11 |
|---|---|---|---|
| Mean sprint minutes | 60.3 | 46.0 | 56.4 |
| Mean Inspector rating | 7.0 | 8.3 | 7.4 |
| First-pass task FAILs (where recorded) | 1 of 19 after the one-try rule | 0 of 13 | — |
| Recoveries / fallbacks | 0 / 0 | 0 / 0 | 0 / 0 |
| User fix notes | 0 | 1 | 1 |

For comparison, the earlier ultrasprint mode with Muse as worker (S12a–S18b, 16 backend sprints) averaged about 48 minutes. Those were API sprints, not Flutter wiring sprints, so the two sets are not directly comparable.

### 8.4 Where the cost goes (per sprint, list $)
Opus is about $2.5–4.3: the pre-check takes most of it, then the review check and the Inspector. The Sonnet orchestrator is about $1.0–1.7 and close about $0.3. The Haiku tester is $0.02–0.13. DeepSeek and Muse show $0 on the flat plan, and the build worker is covered by the $20 plan. The most expensive judgment, the pre-check, was moved off the critical path, and the most token-heavy work, the build, went to the cheapest account.

### 8.5 Rating trend
`8 → 6 → 6 → 7 → 6 → 7 → 7 → 9 → 8 → 8 → 9` (W7e → W9d). The drop at W8a–W8c came from retry storms and Plan errors the medium pre-check missed. The recovery from W9r on matches four changes: the one-try build, the pre-check moved to high effort, the review running next to the tester, and the shell permission fixes.

---

## 9. Self-improvement: the Inspector and the gap register

After every sprint the Inspector lists flow gaps with evidence and minutes lost. It may apply up to 3 rule-file edits itself, and it leaves the rest "for the user". The driver merges the gaps into `GAPS.md` (Pending / Fixed). From 19 gaps, 15 are fixed:

| Gap | Seen from | Problem | Fix |
|---|---|---|---|
| G1 | W8b-2 | Review waits for the tester | Run both in parallel (W9r, `f3090452`) |
| G2 | W8e | Gate parser misreads a bold "Fixes applied" or "None." | `gate_gaps` accepts both |
| G3 | W7e | Worker shell denies mutation restore, `pub get`, goldens | `sprint_runner` allows `git restore`, `flutter pub get`, `flutter test` |
| G4 | W8e | `drafter-app.md` prescribes a denied `git checkout` | Use `git restore` |
| G5 | W8e | APK build fails with Gradle `-Xmx8G` on a 12 GB laptop | `-Xmx3G` in both apps |
| G6 | W8c | Inspector edits all-or-none | Skip only the bad block |
| G7 | W8e | Golden refresh as a worker task fails | Goldens move to the orchestrator's Finish |
| G8 | W8d | Pre-check costs ~$3 and 100+ turns | Turn cap ~60 or medium effort |
| G9 | W8c | Pre-check misses data errors in ACs | Check AC values against the fakes |
| G10 | S13b | Briefs add tests to a file near the 300-line cap | `draft_lint` warns past ~250 lines |
| G11 | W9r | VERIFY runs in cmd; grep fails | `drafter.md` item 7 |
| G13 | W9b | Uncaught mutation flagged, not fixed in the task | Worker rule 19: add the assertion, re-run |
| G14 | W9b | Full re-review after a PNG-only commit | Skip the re-run when the diff is only PNG or docs |
| G15 | W9b | Approved a draft that needed Plan fixes | Run the runner-plan lint before APPROVED |
| G16 | W9c | Fix step skipped CI after a golden commit | `watch_ci` starts the missing run |

Still pending: G12 (pending timers from `addTearDown` disposal), G17 (mutation lines must say "after the code commit"), G18 (tester mutates against a 68-file set instead of the sprint's own tests), G19 (tests-only briefs ask for an impossible red run).

So the mode measures itself, writes down what went wrong, and most of what it writes down is fixed within one or two sprints. Gaps fixed by the Inspector itself usually did not come back in the next sprint's rating.

### 9.1 Change history of the mode

| Date | Commit | Change |
|---|---|---|
| 2026-10-26 | `0472b99a` | `/autosprint` created: DeepSeek drafter and fixer, Opus medium superior, Sonnet low worker, Muse review, Haiku tester, mode rating |
| 2026-10-27 | `bd45afed` | Tester first at build end, small fixes by the orchestrator, driver gate, claude2 limit fallback, committed rating summary |
| 2026-10-27 | `2046c617`, `da5aa8ff` | Area read from the sprint file or draft; re-pre-check when `main` touches a named file |
| 2026-10-27 | `260c68c2`, `c9b6994f`, `0e60e9c4` | Goldens refreshed in the last app task; 7 fixes from the W7e–W8b-2 ratings; numbered parts like W8b-2 |
| 2026-10-27 | `b45ab114` | One try per build task (user decision) |
| 2026-10-27 | `f3090452` | Tester and review run at the same time |
| 2026-10-28 | `73b34f7e` / `c9ea6660` | 5 gap fixes, `GAPS.md` report, worker trial Haiku medium |
| 2026-10-28 | `1eac863c` / `3d8c3709` | G14 and G16 fixes |
| 2026-10-31 | `75b5986f`, `cc486abc` | Worker Haiku 5.5 **xhigh** (`haiku2xhigh`) |

---

## 10. Discussion

### 10.1 What worked
- **Pipelining.** Next-sprint drafting and pre-checking inside the build, plus early CI inside the review, cut the critical path to roughly build + test/review + CI + close.
- **Cheap builder, expensive checker.** A narrow brief and an Opus pre-check let the cheapest model build reliably: Haiku medium had 0 first-pass FAILs in 13 tasks.
- **Cross-family review.** Muse finds real issues the Claude worker missed, and Opus removes its false positives. Together the two scored higher than either alone.
- **Zero-token gates.** Most merges were decided by the driver without calling a model.
- **One try, then fix.** This removed the retry storms of W8a–W8c.

### 10.2 Limitations and threats to validity
- **Small sample.** 11 sprints, 3 of them with the Haiku worker. The sprints differ in size (3–6 tasks) and in area (restaurant app vs customer app).
- **Self-rating.** Opus rates a flow that Opus partly runs. The scores are useful as a trend, not as an absolute measure.
- **List prices.** Dollar figures are estimates. The flat OpenCode Go plan and the $20 plan hide their real per-sprint cost.
- **Missing reports.** The W8a–W8c run reports were not written, so their task-level data is partial.
- **Human steps remain.** Pushing `main`, deciding STOPPED cases, deferred sprints (W9p was done by hand), and the release build.

---

## 11. Future work
1. Measure the **Haiku xhigh** worker (switched 2026-10-31; no sprint has run on it yet) against Haiku medium on the same kind of sprint.
2. Close G12, G17, G18 and G19.
3. Bring the pre-check cost down further (G8 is marked fixed; confirm in the next ratings).
4. Make the CI wait (7–13 min) overlap with the close, or shorten it with narrower area filters.
5. Port the mode to other projects. The driver currently hard-codes tablebooking paths, areas and draft folders.

---

## Appendix A. How to run
```
python tools/autosprint.py W9q-W9s --dry-run   # prints the next sprint, or a STOPPED line
python tools/autosprint.py W9q-W9s             # run in the background; wait for the notice
```
Then read `review/ultra/S-<start>-report.md`, the rating line, and the top open gap in `review/ultra/GAPS.md`. **`main` is not pushed**: check it, then `git push origin main`. Before changing the driver, run `python tools/test_autosprint.py` and `python tools/test_ultrasprint.py`.

## Appendix B. Worker presets named in this paper
| Preset | Model | Account |
|---|---|---|
| `sonnet2low` | Sonnet 5.5 low | claude2 ($20) |
| `haiku2med` | Haiku 5.5 medium | claude2 ($20) |
| `haiku2xhigh` | Haiku 5.5 xhigh | claude2 ($20) |
| `sonnetlow` | Sonnet 5.5 low (fallback) | claude ($200) |
| `opencode` | DeepSeek V4.1 Flash high (fixer) | OpenCode Go |
| `muse` | Muse Spark 1.3 Contributor xhigh (reviewer) | OpenCode Go |
