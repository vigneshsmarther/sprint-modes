# /autosprint (Track A): Laravel API + admin sprints, no approvals

Created 2026-10-26. Driver `tools/autosprint.py` (subclasses `tools/ultrasprint.py`), skill
`.claude/skills/autosprint/SKILL.md`, tests `tools/test_autosprint.py` and `tools/test_ultrasprint.py`.
Research paper with run metrics and gap history: `kit\docs\research\autosprint-mode.md` (and `.pdf`).

## Steps and models
| # | Step | Model | Account |
|---|---|---|---|
| 1 | Plan: copy the approved draft (delta check of files changed since its Base) | Sonnet 5.5 medium (orchestrator) | claude ($200) |
| 1a | Draft, only when the sprint has none | DeepSeek V4.1 Flash high (`cc-drafter`, `ds_draft.py` rules) | OpenCode Go |
| 2 | Pre-check every draft: fix it, mark `Status: APPROVED` and `Version:` | Opus 5.5 high (`draft-checker` agent) | claude ($200) |
| 3 | Build, one session per task, one try (failed checks become runner flags) | Haiku 5.5 xhigh (worker `haiku2xhigh`) | claude2 ($20) |
| 4 | Draft the next sprint during the build, then pre-check it | DeepSeek V4.1 Flash high + Opus pre-check | OpenCode Go / claude |
| 5 | Test, when the build ends (after the early CI push): scoped tests, goldens, max 4 mutations | Haiku 5.5 high (`tester` agent) + CI | claude ($200) |
| 6 | Review, read only, at the same time as the tester | Muse Spark 1.3 Contributor (`cc-reviewer`) | OpenCode Go |
| 7 | Review check: drop wrong findings, add misses, exact fix and failing test for each | Opus 5.5 medium | claude ($200) |
| 8 | Fix, test first: <20 lines the orchestrator; bigger DeepSeek; >100 lines or design -> Opus | Sonnet 5.5 medium / DeepSeek V4.1 Flash high / Opus | claude / OpenCode Go |
| 9 | Merge gate after CI: driver's 0-token check; Opus only on a gap | driver / Opus 5.5 medium | claude ($200) |
| 10 | Close: merge into main locally, Closure, lessons, pending rows, Context for next sprint, progress | Sonnet 5.5 medium | claude ($200) |
| 11 | Inspect: max 3 rule-file edits, rate the whole mode, update `review/ultra/GAPS.md` | Opus 5.5 medium | claude ($200) |

Fallback: a worker, fixer, reviewer or tester that cannot run, or a claude2 plan limit -> Sonnet 5.5 low on claude
(worker `sonnetlow`) at once. No draft or pre-check REPLAN -> Opus medium plans (as /ultrasprint).

## Run (from D:\tablebooking)
```powershell
python tools\autosprint.py S30-S32 --dry-run   # one line: the next sprint, or a STOPPED reason
python tools\autosprint.py S30-S32             # the range, sprint after sprint
```
Options: `--dry-run`, `--no-inspect`, `--inspect-report`, `--no-draft`, `--no-merge`, `--auto-merge`, `--draft`,
`--area restaurant_app|customer_app`. Exit 0 = range done, 2 = stopped for the user. Re-running the same command
continues from the progress file.

## Inherited from /ultrasprint
Phases, state files and resume, range rules, stops, step-ins, limits, token rules, no-merge worktree mode, never
pushing main. Read `kit\.claude\skills\ultrasprint\SKILL.md`.

Rules autosprint adds: the DeepSeek drafter with `draft_lint.py` and the Opus `draft-checker`; early CI (the driver
pushes the sprint branch and starts CI for the changed areas when the build ends); the scoped tester with at most 4
mutations; the Closure's "Context for next sprint" pack.

## Outputs
- `review/ultra/S-<start>-report.md`: the run report with each sprint's rating and the run average.
- `review/ultra/autosprint-ratings.md` (local, every run) and `docs/sprints/autosprint-ratings.md` (committed, one row per sprint).
- `review/ultra/GAPS.md`: Pending and Fixed flow gaps, one line each.
- Drafts: `D:\sprint-drafts\sadath\draft-<SPRINT>\`.

## Setup it needs
- OpenCode agents `cc-drafter.md`, `cc-worker.md`, `cc-reviewer.md` in `~\.config\opencode\agents\`.
- Claude Code agents `draft-checker`, `drafter`, `reviewer`, `tester` in the project's `.claude\agents\`.
- Accounts logged in: claude ($200), claude2 ($20, `~\.claude-account2`), OpenCode Go, `gh` (for CI).
- Before changing the drivers: `python tools\test_autosprint.py` and `python tools\test_ultrasprint.py`.

## Never
- Review, fix or approve while the driver runs, or start a second driver in the same folder.
- Push main for the user.
