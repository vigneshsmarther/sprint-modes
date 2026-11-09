---
name: autosprint
description: Run a range of Track A sprints without the user's approvals, like /ultrasprint but with the autosprint team (user decision 2026-10-26) - Sonnet medium orchestrator and close, Opus medium superior (draft pre-check, review check, merge gate, step-ins, Inspector), DeepSeek V4.1 Flash high drafter and fixer and Muse Spark reviewer on OpenCode Go, Haiku xhigh worker on the $20 account (2026-10-31; was Haiku medium from W9b), Haiku high tester. tools/autosprint.py drives it. Use in D:\tablebooking when the user says /autosprint <from>-<to>, e.g. /autosprint S30-S32 or /autosprint W8.
---

# /autosprint <from>-<to>

`tools/autosprint.py` subclasses `tools/ultrasprint.py`: every ultrasprint rule holds (phases, state files and resume, range rules, stops, step-ins, limits, token rules, no-merge worktree mode, never pushing main). Read `.claude/skills/ultrasprint/SKILL.md` for those; this file lists only what differs.

## Roles (user decision 2026-10-26)
| # | Step | Model | Account |
|---|---|---|---|
| 1 | Plan: copy the approved draft (delta check of files changed since its Base). When main changed a code file the draft names since its pre-check, Opus pre-checks it again first (2026-10-27) | Sonnet 5.5 medium (orchestrator) | claude ($200) |
| 1a | Draft, only when the sprint has none | DeepSeek V4.1 Flash high (`cc-drafter`, `tools/ds_draft.py` rules) | OpenCode Go |
| 2 | Pre-check every draft, new or saved: fix it, mark `Status: APPROVED` and `Version:` in precheck.md | Opus 5.5 high (`draft-checker` agent; high since 2026-10-27, medium missed Plan errors) | claude ($200) |
| 3 | Build, one fresh session per task, **one try** (2026-10-27): a failed check (VERIFY, 300-line cap, outside Allowed) is a runner flag that the review turns into a finding for the fix round; the runner commits leftover task files; only no run, the task cap or no commit stops (worker `haiku2xhigh`, 2026-10-31; was `haiku2med` from W9b) | Haiku 5.5 xhigh | claude2 ($20) |
| 4 | Draft the next sprint during the build; skipped when it has a draft; then step 2 at once | DeepSeek V4.1 Flash high | OpenCode Go |
| 5 | Test, as soon as the build ends (after the early CI push): scoped tests, goldens, at most 4 mutations; reports only | Haiku 5.5 high (`tester` agent) | claude ($200) |
| 6 | Review, read only (from the commits), at the same time as the tester and on next to the Report (2026-10-27); a failed after-build check: the tester and the review wait for the Report | Muse Spark 1.3 Contributor (`cc-reviewer`) | OpenCode Go |
| 7 | Review check: drop wrong findings, add misses, exact fix and failing test for each | Opus 5.5 medium | claude ($200) |
| 8 | Fix, test first (red, then green): under ~20 lines the orchestrator fixes itself; bigger ones the fixer; over ~100 lines or a design change -> Opus step-in | Sonnet 5.5 medium / DeepSeek V4.1 Flash high (worker `opencode`) | claude ($200) / OpenCode Go |
| 9 | Merge gate after CI: the driver's 0-token check; Opus only on a gap | driver / Opus 5.5 medium | claude ($200) |
| 10 | Close: merge into main locally, Closure, lessons, pending rows, Context for next sprint, progress | Sonnet 5.5 medium | claude ($200) |
| 11 | Inspect: up to 3 rule-file edits, then rates the whole mode (Overall 0-10, a score and gap per step, open flow gaps) into `review/ultra/autosprint-ratings.md` (git-ignored, every run, newest last); the run report shows each sprint's rating and the run average; one summary row per sprint is committed to `docs/sprints/autosprint-ratings.md` at the next clean main | Opus 5.5 medium | claude ($200) |

Fallback: a worker, fixer, reviewer or tester that cannot run, or a plan limit on claude2 -> Sonnet 5.5 low on claude ($200) (worker `sonnetlow`) at once, no waiting. No draft (DeepSeek failed) or pre-check verdict REPLAN -> Opus medium plans, as in /ultrasprint.

Newer rules this mode adds to the ultrasprint flow: the DeepSeek drafter with `draft_lint.py` and the Opus `draft-checker` (2026-10-26); early CI: the driver pushes the sprint branch and starts CI for the changed areas when the build ends, and a docs-only head waits for that run (README "CI budget", S27); the scoped tester rule with at most 4 mutations (S26, W3a); the Closure's Context for next sprint pack (W4b).

## Steps
1. Parse the range. Unclear -> ask once. The folder must be `D:\tablebooking`.
2. `python tools/autosprint.py <range> --dry-run`: one line to the user with the next sprint. A STOPPED line -> tell the user and stop.
3. ONE background command (`run_in_background: true`): `python tools/autosprint.py <range>`. Do not poll and do not read the per-call logs; wait for the completion notice.
4. Report the printed run report (`review/ultra/S-<start>-report.md`). Give the run's mode rating line from it, and the top open flow gap from `review/ultra/autosprint-ratings.md`. Remind the user that **main is not pushed**. Exit 2 -> give the STOPPED reason and what the user must decide; the same command then continues.

Before changing `tools/autosprint.py`, `tools/ultrasprint.py` or `tools/sprint_runner.py`, run `python tools/test_autosprint.py` and `python tools/test_ultrasprint.py` (no model calls).

## Setup it needs
- OpenCode agents in `~/.config/opencode/agents/`: `cc-drafter.md`, `cc-worker.md`, `cc-reviewer.md` (read only).
- Accounts logged in: claude ($200), claude2 ($20, `~/.claude-account2`), OpenCode Go, `gh`.

## Never
- Review, fix or approve sprints yourself while the driver runs, or start a second driver in the same folder.
- Push main for the user.
