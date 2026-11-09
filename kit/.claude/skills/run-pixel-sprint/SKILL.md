---
name: run-pixel-sprint
description: Track B (Customer app) and Track C (Restaurant app) static UI orchestrator — find the next sprint in the track's progress file and run it end to end with the Pixel Loop. Sonnet plans; DeepSeek builds through tools/sprint_runner.py; a headless Opus reviewer and Sonnet fixer on the main Claude account; review screenshots; the user approves; merge into the track branch. Use in D:\tablebooking-customer (B) or D:\tablebooking-restaurant (C) when the user says /run-pixel-sprint, "next B sprint" or "next C sprint".
---

# /run-pixel-sprint (Track B / C, Pixel Loop)

## Track (pick from the folder you run in)
| | Track B | Track C |
|---|---|---|
| Folder | `D:\tablebooking-customer` | `D:\tablebooking-restaurant` |
| Track branch | `track/customer-ui` | `track/restaurant-ui` |
| Progress file `<progress>` | `docs/plan/progress-customer.md` | `docs/plan/progress-restaurant.md` |
| Sprint id `XN` / branch | `BN`, `sprint/BN-*` | `CN`, `sprint/CN-*` |
| App folder `<app>` | `customer_app` | `restaurant_app` |
| Design folder `<D>` | `design/customer` | `design/restaurant` |
| Screen ids `<ID>` | `CA-xx` | `RA-xx` |
| Widget sprints (no screens) | B1–B4 | C2–C5 |

Below, `XN`, `<progress>`, `<track>`, `<app>`, `<D>` and `<ID>` mean the values of your track. `tools/review_shots.py` and `tools/pixel_review.py` pick the app from the sprint letter.

The source of truth is `<progress>` (read it first, every time): roles, "Team and visual review", "Build with the runner", the session-start loop, ownership rules. This skill is the order of work; when the two differ, `<progress>` wins. Track C copies Track B's loop: where `progress-restaurant.md` says "same as `progress-customer.md`", read that section of `progress-customer.md`.

## 0. Checks
- Work only in the track's folder on its track branch (or the sprint branch). If the folder or branch is wrong, stop and tell the user.
- You should run as **Sonnet 5.5, effort medium**. If you are another model, say so in one line and continue only if the user agrees.
- Flutter is at `C:\src\flutter\bin`. MySQL is not needed (no backend tests in Tracks B and C).

## 1. Find the sprint
- In the "Sprint index" of `<progress>`: if a sprint is `In progress`, `Fixing` or `In review`, continue it from its section 3/4. Otherwise take the first row whose status is not `Closed`.
- One line to the user: `Next: XN <title> (screens …). Starting.` No question unless the row is blocked (a design question open, a Track A request not done).

## 2. Sync and design PNGs
`git merge main` into `<track>`, then `python tools/repomap.py . --lines` and `python tools/export_design_png.py <D>` (design PNGs are git-ignored).

## Time budget (user rule: a sprint never runs over 30–40 min)
| Step | Budget | Enforced by |
|---|---|---|
| 1–3 Find, sync, plan, briefs | 5 min | you: Haiku readers in parallel, no extra reading |
| 4 Build | usually 15–30 min | plan size below; **no task cap** (user decision 2026-10-19, B8a: T1 hit a 9 min cap twice): a task runs until it finishes. VERIFY (5 min) and after-checks (15 min) keep their hang caps |
| 5–6 Review and fix | 12 min cap, usually 2–5 | `pixel_review.py`: one Opus review per round (8 min cap; usually 1–2 min), Sonnet fixer 8 min each, no new fixer after 12 min |
| Your own fixes | 5 min | you: fix only what is small; list the rest as open in section 4 for the user |
- **Plan size (trial from B8, user decision 2026-10-19):** at most 3 tasks and 3 layouts per sprint; a long (scrolling) screen counts as 2 layouts. State screens of those layouts (filters, empty, loading) add no layout but a state that rebuilds a whole screen is still its own task (below). Split anything bigger into a/b/c sprints. B7e (2 tasks, 1 layout + 4 states) took 30 min; B7a (3 screens, one long, 3 big tasks, no caps) took 2 h. Go back to 2 tasks if, over B8 and the next sprint, a sprint passes 40 min, a task takes over 15 min, or first pass fails more than 1 in 5.
- **Task size:** one task ≈ 10 min (about 40 worker turns); in a 3-task sprint ≈ 8 min (one widget or one state, about 30 turns). A state that rebuilds a whole screen (loading skeleton, empty) is its own task, never added to a task that builds another screen. B7c T2 (09d loading) needed 69 turns and hit the cap. One layout or one state per task: a pinned bar, a route and a golden go into the body's task only when the body is short (no grouped list, no form of more than 4 fields); C11 T2 took 33 min, C11b T2 20 min and a retry.
- Run `pixel_review.py` once per sprint; never a second full run. Re-check one screen only with `--fix-rounds 0`.
- At 40 min, stop fixing: fill section 4 with what is open and ask the user to approve or give a `fix NN:` note.

## Token budget ($20 plan; the main rule of this skill)
- Never open a PNG or any image (images cost many tokens): the user looks at the images; you read only text (`XN-runner.md`, `review-summary.md`, `<name>-review.txt` of a FAIL screen).
- Never read raw design HTML, `components.css` or whole `KIT.md` / `CONTENT.md`: the `design-reader` subagents (Haiku) do it (step 3).
- Never start, poll or watch DeepSeek sessions: `sprint_runner.py` and `pixel_review.py` run them in the background; wait for the completion notice.
- Keep every reply short. One sprint per session: after the close, tell the user to run `/clear` before the next `/run-pixel-sprint`.

## 3. Plan
**Size first, then specs (C9):** apply the plan size above to the index row before any spec: when the row needs a split, this sprint is only the first part, so the second part's screens get no spec now. A split-off sprint (XNb) reuses a spec that already exists in `$TEMP/eatspot-oc-<earlier XN>-spec-<NN-name>.md` (copy it to this sprint's name with `cp`); start a reader only for a screen with no spec. C9 read 11c and 11d, then C9b read them again (about 3 min).
**Design specs (Haiku):** for each screen of the sprint that has no spec, start one `design-reader` subagent (`subagent_type: "design-reader"`, `model: "haiku"`), all in ONE message so they run in parallel. Prompt: `Sprint XN, screen <NN-name>. Write the spec to C:\Users\intel\AppData\Local\Temp\eatspot-oc-XN-spec-<NN-name>.md.` Read only their short replies (path, open questions). Read a spec file yourself only when the Plan's ACs need a detail; never the HTML.
Per `<progress>` → session-start loop step 2: write `docs/sprints/XN-*.md` (Plan + Handoff; see the plan size in the time budget; max 2 widgets or 15 states per task), create branch `sprint/XN-*` from `<track>`, set Status `In progress`, commit (`XN: plan (<ID>)`).
Then one brief per task in `$TEMP/eatspot-oc-XN-T<n>.md`: the task's Handoff part, `WHERE:` lines with ranges from `REPO_MAP.md`, the design spec of each screen the task builds (append it with a shell command, e.g. `cat "$TEMP/eatspot-oc-XN-spec-<NN-name>.md" >> "$TEMP/eatspot-oc-XN-T<n>.md"`; do not read it), the artboard path for details (`<D>/screens/<NN-name>.html`), the full lines of `docs/sprints/app-worker-lessons.md` and `docs/sprints/app-visual-lessons.md` that apply plus the rules that apply from the other track's visual lessons (`git show <other track>:docs/sprints/app-visual-lessons.md`; read only, never copy the file), VERIFY, the commit message, "Do not write tests for AC-x; Tn writes them", and `EARLIER TASKS: <filled by the runner>`. Every golden test names its golden after the design file (`expectScreenGolden(tester, '<NN-name>')`).

## 4. Build (no watching)
Write `$TEMP/eatspot-oc-XN-plan.json` as `<progress>` → "Build with the runner" says (`verify_cwd` `<app>`, allowed globs, model `#medium`, `#high` for the sprints `<progress>` marks, no `"task_minutes"` (no cap), `after` = format, analyze, the app's full suite `flutter test --no-pub` (not only the sprint's tests: B7d's VERIFY missed a broken Home test), and `python tools/review_shots.py XN <golden test files>` with `"raw": true`). Start ONE background command `python tools/sprint_runner.py "$TEMP/eatspot-oc-XN-plan.json"`. Do not poll; wait for the completion notice. The runner stops before T1 if a drive has under 5 GB free, and kills a VERIFY over 5 min or an after-check over 15 min (B7d). Read only `$TEMP/XN-runner.md`. If a plan ever sets `task_minutes`, a task stopped at it has its edits stashed (`git stash list`, `XN Tn: stopped at N min`).
- Exit 2 (stopped at Tn): fix it yourself if small and commit, or correct the brief; restart with `--from Tn` (or `--from T<n+1>`). Re-plan if big.

## Widget sprints (no screens)
No design PNG exists, so skip the PNG export, `review_shots.py` and `pixel_review.py`. Step 3: one `design-reader` per component group (no artboard; give the KIT.md classes). Step 4: `after` has no screenshot command. Steps 5–6 become: run format, analyze and the sprint's tests; give the user the gallery golden paths (`<app>/test/goldens/<xN>-*.png`) and the specimen path `<D>/components/specimen.html` to compare by eye. Step 7: fill section 4 from the test results and the worker flags, then wait for `approve XN`.

## 5–6. Review and fix (no watching)
Start ONE background command: `python tools/pixel_review.py XN <golden test files>` (`run_in_background: true`). Screens with 0 diff bands pass without a call. All other screens get ONE Opus review session (`claude -p`, effort medium: reads the cut images and reports, writes findings with cause and file), then one Sonnet fixer per FAIL (`claude -p`, effort high, stopped at 8 min), one at a time, no new fixer after 12 min; then it rebuilds the screenshots and Opus re-checks only the fixed screens that still differ: 1 fix round (about 5–15 min; the summary prints the loop time and the $200-account tokens). **Reviewer and fixer run on the main Claude account (`~/.claude`, $200 plan), not on yours:** the script removes `CLAUDE_CONFIG_DIR` (set by `claude2`) from their environment. Never review or fix a screen with your own session or an Agent subagent (both bill `claude2`, $20 plan) unless the fixer failed and the fix is a one-line change. Wait for the notice; read only its printed summary (`review/XN/review-summary.md` + the "Review screenshots" section).
- The fixer finishes only through `tools/fix_finish.py` (format, analyze, golden, commit; for a shared widget it also runs that widget's tests and gallery goldens under `test/shared/`). If a fixer committed, the summary shows `Full test suite after the fixes`; FAIL → another screen's golden broke: fix it before step 7.
- **Targeted re-run (C8):** after a red full suite, re-run only the failing files (`python ../tools/quiet_test.py flutter test --no-pub <failing files>`) until they pass, then ONE full run. Never loop on the full suite: C8 ran it 4 times (11 min).
- **Suite line (C8):** after any repair, write the last full-suite result in section 4 (`Suite after repair: +N, all passed`), so the gate sees the suite is green after the last commit.
- Exit 0: every screen PASS → step 7.
- Exit 2: some screens still FAIL after the fixer. Read only those screens' `review/XN/<name>-review.txt` and `<name>-fix.txt` (text, never the images). Send it once more with `--fix <NN-name> "<what to change>"`, or fix a one-line change yourself with the Edit tool, one file at a time (a text with `'` becomes a Dart double-quoted string `"We're"`; never a shell or `python -` rewrite: C12 lost 5 min to broken escapes and a 120 s timeout) (then `python tools/review_shots.py XN <files>` and `python tools/pixel_review.py XN <that screen's test file> --fix-rounds 0`), or ask the user how to proceed.

## 7. Approval
- `pixel_review.py` has already rebuilt the images with the verdicts.
- Fill section 4 (Review: per screen verdict, main findings, fixes) from `review-summary.md`.
- Ask the user to approve. End the reply with the "Review screenshots" section exactly as the script prints it (folder, `index.html`, one line per screen: full path, diff %, verdict).
- `approve XN` → step 8. `fix NN: <note>` → one background `python tools/pixel_review.py XN <that screen's test file> --fix <NN-name> "<note>"` (the Sonnet fixer on the main account; it then rebuilds and re-reviews that screen), and ask again.

## 8. Close
- Merge `sprint/XN-*` into `<track>` with `--no-ff` and the message `Merge sprint/XN-<name> (<ID>) [skip ci]` (no push unless the user asks; the driver reads this message).
- Fill section 5 Closure. Rate the worker (/10, main miss). Write the sprint time (plan commit to close, from `git log`) and the review loop time; over 40 min → one line why and one rule that prevents it.
- Add or extend rules in `docs/sprints/app-worker-lessons.md` (max 40, one line, sprint id).
- **DeepSeek's visual mistakes:** read only the FAIL screens' `review/XN/<name>-review.txt` and the fixer replies (`review/XN/<name>-fix.txt`), never images. Skip anti-aliasing and moves under 2 px. For each real mistake write one row in section 5 (`| Screen | Mistake | Cause | Rule |`), then add or extend the rule in `docs/sprints/app-visual-lessons.md` (max 30, one line, sprint id) and add the sprint's row to its "First-pass score" table from `review-summary.md`. Widget sprints: use the worker flags and your own fixes instead.
- Update `<progress>` (index row Closed, Active sprint, Next).
- **Playbook:** append a row to `C:\Users\intel\OneDrive\Desktop\chat\agentic-playbook\16-model-scorecard.md` (`| tablebooking | XN <name> | App | DeepSeek V4.1 Flash | <rating> | <main miss> |`); copy each general Flutter lesson to `agentic-playbook\master-lessons\app-flutter.md` → "Added after", tagged `[DeepSeek · tablebooking XN]`.
- At each merge checkpoint in `<progress>` (Track B: after B4 and B11), tell the user: "`<track>` is ready to merge to main".
- Report in 3–5 lines and offer `/run-pixel-sprint` for the next sprint.

## Never
- Edit `main`, `design/`, `backend/`, the other track's app folder, `pubspec.yaml` packages, CI, or `AGENTS.md` files (put requests in "Requests to Track A").
- Start, watch or poll worker sessions by hand while the runner runs.
- Let a session review its own work, or give the reviewer edit tools.
- Claim a screen matches without the diff numbers; merge without `approve XN`.
- Stage with `git add -A`, `.` or a folder: stage files by name and check `git show --stat` before the merge (B7a/B7c committed ~50 golden `failures/` images).
