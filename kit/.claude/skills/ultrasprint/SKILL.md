---
name: ultrasprint
description: Run a range of Track A sprints (Laravel API + admin) without the user's approvals. tools/ultrasprint.py runs each sprint phase by phase with a headless Sonnet orchestrator ($200), the chosen worker as worker, Opus 5.5 high as the superior (fixer, gate on a gap, repairs), Opus medium as planner and drafter and Sonnet on the $20 account for review and close. Use in D:\tablebooking when the user says /ultrasprint WORKER:<name> <from>-<to>, e.g. /ultrasprint WORKER:QODER S07-S09.
---

# /ultrasprint WORKER:<name> <from>-<to>

| WORKER | Worker and fixer | Account |
|---|---|---|
| `OPENCODE` | DeepSeek V4.1 Flash #high (OpenCode) | OpenCode Go |
| `QODER` | DeepSeek-Flash high (Qoder CLI) | Qoder |
| `SONNET` | Sonnet 5.5 high | claude ($200) |
| `HAIKU` | Haiku 5.5 high | claude ($200) |
| `SONNET2` | Sonnet 5.5 medium | claude2 ($20) |
| `HAIKU2` | Haiku 5.5 high | claude2 ($20) |

Range: sprint numbers, inclusive; splits belong to their number (S07-S09 covers S07, S07b … S09c). One number runs that sprint and all its parts (`S08` = S08a and S08b); a part runs only that part (`S08a`), and `S08a-S08b` runs those parts.

## Roles (user decision 2026-10-21)
| # | Step | Model | Account |
|---|---|---|---|
| 1 | Plan | With a draft: Sonnet medium copies it. Without one: Opus medium plans. No Opus plan check (`PLAN_CHECK`, 2026-10-22) | claude |
| 2 | Draft the next sprint (also the one after the range) | Opus medium (`drafter` agent; no pre-check; a draft older than main gets an Opus medium re-check), writes only in `D:/sprint-drafts`) | claude ($200) |
| 3 | Build | WORKER (one fresh session per task, one retry) | per WORKER |
| 4 | Report | Sonnet medium | claude |
| 5 | Review | Sonnet high (`reviewer` agent, read-only) | claude2 |
| 6 | Fixer (`OPUS_FIXER`, 2026-10-22) | Opus high, one session: checks the findings (drops wrong, adds misses), fixes each with its test, writes sections 4 and 5, closure docs, pushes the sprint branch, starts CI | claude |
| 7 | Gate | Driver check, 0 tokens (`GATE_CHECK` off): CI green, sections 4 and 5 filled, pending rows in; Opus high gates only on a gap | claude |
| 8 | Close | Sonnet low; merges into main **locally**, never pushes main | claude2 |
| 10 | Inspect | Opus medium; EDIT blocks for the rule files, applied by the driver | claude |

## Steps
1. Parse `WORKER:<name>` and the range; no `WORKER:` given → `muse` (Muse Spark 1.3 Contributor, xhigh effort; user decision 2026-10-23). Unclear → ask once. The folder must be `D:\tablebooking`.
2. `python tools/ultrasprint.py <worker> <range> --dry-run`: one line to the user with the next sprint. A STOPPED line → tell the user and stop.
3. ONE background command (`run_in_background: true`): `python tools/ultrasprint.py <worker> <range>`. Do not poll and do not read the per-call JSON logs; wait for the completion notice.
4. Report the printed run report (`review/ultra/S-<start>-report.md`). Remind the user that **main is not pushed**: they check it and push. Exit 2 → give the STOPPED reason and what the user must decide; the same command then continues from the progress file.

The user can also run step 3 in a plain terminal; it prints a line per phase and per worker task (0 tokens).

## Token rules built into the driver
- No model waits: the driver runs `tools/sprint_runner.py` and watches CI with `gh` itself, then starts a fresh orchestrator session with only the result file.
- A fresh session per phase (plan, after build, fix, close); a resumed session only for a short fix note.
- Opus runs as the planner and drafter (medium), the Fixer (high, edit tools), the gate only when the driver check finds a gap, repairs and the Inspector.
- All headless calls run with `--strict-mcp-config` (no MCP servers loaded).
- Parallel steps (2026-10-21): after a clean build the Sonnet review runs while the orchestrator writes the Report (it is used only if no code changed meanwhile); the drafter starts when the Plan is final, so it runs next to the build and the draft is ready before the next plan; the Inspector runs next to the next sprint's planning, and its edits are applied at the next point where main is checked out and clean.
- Briefs aim for 18 KB (line ranges, only the lesson lines a task needs): fewer worker turns.
- A Qoder task that is queued at its call limit, or writes nothing for 5 minutes while no command of it runs (model idle or down), is stopped without a retry, and the sprint goes on with `OPENCODE` (no orchestrator call). Fallback chain: QODER → OPENCODE → HAIKU (Haiku 5.5 high, $200); OPENCODE → HAIKU; any other worker → HAIKU. Sonnet is never a fallback worker.
- Before every build the runner stops workers a stopped run left behind (busy OpenCode `cc-worker` sessions in this folder, its qodercli / claude worker processes): a restarted S07 ran two T3 workers at once.

## Run status and restarts
- Every log line names the phase; orchestrator and close calls also log each tool step live (`orchestrator: Read docs/...`), the other calls a "still working (N min)" line every 3 min. Each call's done line shows the run's list $ so far.
- The driver saves each sprint's phase and counters in `review/ultra/state-<sprint>.json`; a restart goes on from there with no "Continue" call, and the runner skips the tasks that already passed (`--resume`). The file goes at the close.
- Before changing `tools/ultrasprint.py` or `tools/sprint_runner.py`, run `python tools/test_ultrasprint.py` (no model calls, about 3 s).

## When it stops (user decision 2026-10-21: Opus resolves every stop it can)
- Opus steps in with edit tools instead of stopping when: the plan check still has fixes after the last round (Opus applies its own note, then the build starts); CI is still red after 3 fix notes (Opus fixes it, pushes the sprint branch, restarts CI); the gate still asks for a fix after 3 fix notes (Opus applies it, pushes, restarts CI); repairs pass their limit of 2. At most 3 step-ins per sprint.
- A superior call without a verdict line is asked once more.
- The run stops only when Opus says STOP (a product decision, a secret or an account the user must give), after 3 step-ins in one sprint, on a plan limit that does not reset in 8 h, or on a pre-flight failure.

## Never
- Review, fix or approve sprints yourself while the driver runs, or start a second driver in the same folder.
- Push main for the user: the run ends with main merged locally.

## No-merge worktree mode (W sprints in a worktree, S runs continue in D:\tablebooking)
- On automatically when the repo folder is a linked git worktree (e.g. `D:\tablebooking-wiring`), or with `--no-merge`. Example: `python tools/ultrasprint.py qoder W5-W6` (add `--area restaurant_app|customer_app` if the index row does not name the app).
- Ids: `W\d+[a-z]?` (and `C..`) work wherever S ids do; the run takes only index rows of its own kind. Checks are `flutter analyze` and the filtered `flutter test` (cwd = the app); no Pint, PHPStan or test database; CI is `restaurant-app.yml` or `customer-app.yml`.
- No step checks out, commits to or merges into main: the sprint branch is made with `git switch -c sprint/<id>-<name> main`, and the plan, status and report commits go on it. There is no Close phase: when the gate approves, the driver stops with "READY TO MERGE" and prints the manual steps (rebase on main in the worktree; `git merge --no-ff <branch> ... [skip ci]` in the main folder; set the sprint Closed in progress.md). Run the same command again after the merge for the next sprint. The Inspector only reports (no edits); the drafter is off (`--draft` turns it on).
- Temp files go to `%TEMP%\ultra-<folder tag>\`, the state, logs and reports to the worktree's own `review/ultra/` (stamp carries the tag), so it never shares a file with a run in the main folder.
