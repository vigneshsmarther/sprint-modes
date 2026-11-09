# Sprint Rules

Decision: [ADR-006](../decisions/ADR-006-micro-sprints.md). Index of all sprints: [plan/progress.md](../plan/progress.md).

## The method
- The project is built in **micro-sprints, strictly one at a time per track** (three tracks, below). A sprint is fully built, tested, reviewed, fixed and closed before the next one starts.
- Loop: **Plan → Handoff → Build → Review → Fix → Verify → Close → next.**
- A sprint that fails review twice is re-planned or split.
- Every sprint leaves `main` working: no half-built feature that breaks a build, page or test.

## Three tracks, three orchestrators ([ADR-009](../decisions/ADR-009-app-tracks.md))
| Track | Sprints | Orchestrator | Folder and branches | Owns |
|---|---|---|---|---|
| A — API, admin, wiring | `S` (backend, admin), `W` (wire app screens to the API), `B1` / `C1` setup | Development orchestrator (main session) | `D:\tablebooking`, `sprint/SNN-*` → `main` | `main`, `backend/`, `.github/`, `design/`, all `docs/` except below |
| B — Customer app static UI | `B` (design → Flutter screens on sample data) | Customer design orchestrator (separate session) | worktree `D:\tablebooking-customer`, `sprint/BN-*` → `track/customer-ui` | `customer_app/` (lib, test, assets), `docs/sprints/B*.md`, `docs/plan/progress-customer.md` |
| C — Restaurant app static UI | `C` (same, Restaurant app) | Restaurant design orchestrator (separate session) | worktree `D:\tablebooking-restaurant`, `sprint/CN-*` → `track/restaurant-ui` | `restaurant_app/` (lib, test, assets), `docs/sprints/C*.md`, `docs/plan/progress-restaurant.md` |

- One sprint open at a time **per track**. A B or C sprint too big for 30 minutes is split with a letter (`B7a`, `B7b`), never renumbered.
- A track orchestrator merges its sprints into its track branch only. The development orchestrator merges a track branch into `main` at the checkpoints in [demo-50.md](../plan/demo-50.md), after asking the user. Before each B or C sprint, its orchestrator merges `main` into the track branch (`git merge main`; `origin/main` once `main` is pushed).
- A track never edits another track's files. Changes a B or C track needs in shared files (`AGENTS.md` files, `pubspec.yaml` packages, `analysis_options.yaml`, app ids, CI, `docs/architecture/*`, `docs/design/*`, `progress.md`, `pending.md`) go in the "Requests to Track A" table of its progress file.
- Only Track A runs backend tests (one shared test database). B and C run Flutter checks only, in their own worktree. In B and C sprints, "changed files" in the commands below means `git merge-base track/<name>-ui HEAD`, not `main`.
- B and C workers read `app-worker-lessons.md` instead of `worker-lessons.md` (whose Laravel rules don't apply). B and C sprints are not run with the `run-sprint*` skills; their orchestrator plans and reviews them by the loop in its progress file ("Design orchestrator — session start").

## Roles (models may change; roles never do)
| Role | Does | Never |
|---|---|---|
| **Orchestrator** (main agent) | Plans each sprint, writes Plan + Handoff, suggests the worker model and asks the user to confirm it, fixes or coordinates fixes, re-tests, closes, merges, updates progress | Builds a whole sprint itself without the user agreeing |
| **Worker** (developer) | Builds only the Handoff scope on `sprint/SNN-name`, tests it, fills the Report | Merges; touches files outside "Allowed files" |
| **Reviewer / Tester** | Reviews against the Plan, runs and writes tests (tester: test files only), fills the Review | Closes a sprint; edits app code |

If the worker runs outside this tool, the user pastes the Handoff into it.

## Automated runs (decided 2026-10-15, [ADR-007](../decisions/ADR-007-automated-sprint-runs-and-ci-budget.md))
The orchestrator (Opus, Claude Code) can run a whole sprint and start the worker itself. The roles, sections and Definition of Done do not change. Pick the skill by the worker the user wants (or by which model is available today):
| Skill | Worker | How the worker runs |
|---|---|---|
| `/run-sprint` | Sonnet (Claude Code subagent) | one agent for the whole sprint |
| `/run-sprint-oc` | DeepSeek V4.1 Flash (OpenCode) | `opencode run --agent cc-worker`, one session per task |
| `/run-sprint-qoder` | DeepSeek-Flash high (Qoder CLI); Sonnet orchestrator, Opus checks the plan, review and fix review, Sonnet reviews, Haiku fixes | `qoder-run.sh`, one session per task |

- One Opus `reviewer` agent reviews; the orchestrator runs the tests, fixes every finding itself, asks "Merge SNN?" and closes. No second review round.
- `/run-sprint-oc` and `/run-sprint-qoder` split the Plan into tasks T1..Tn (about 8 files and 300 test lines each, one VERIFY test file each) and give each task a brief with the lesson lines it needs from `worker-lessons.md`.
- While a worker builds, a Sonnet `drafter` agent drafts the next sprint outside the repo (`D:/sprint-drafts/sadath/draft-<SPRINT>/`). The briefs it writes work for both workers; Opus only checks the draft.
- Steps that need the user (credentials, accounts, a product decision) are done by the orchestrator before the worker starts; a headless worker can't ask.
- **Workers never push and never switch branches.** The orchestrator pushes the sprint branch when the Report is in and starts CI during the review (see "CI budget").

## CI budget (decided 2026-10-15, ADR-007)
The repo is private on a free GitHub account: about **2,000 Linux CI minutes a month**, shared by all private repos of the owner. Target: under **~1,300 a month**, so about **one CI run per changed area per sprint**. Lessons from SS Advocates, where pushing every sprint commit used up the month in two weeks:
- **Triggers:** each workflow runs on `push` to `main` (with `paths:` filters for its own folder and its workflow file) and on `workflow_dispatch`. No `push` trigger for other branches; no `pull_request` trigger (we merge locally).
- **Push at the Report:** the orchestrator pushes the sprint branch when the worker's Report is in, then starts CI by hand only for the areas the sprint changed, while the review runs: `gh workflow run backend.yml --ref sprint/SNN-name` (and/or `restaurant-app.yml`, `customer-app.yml`); run id from `gh run list --workflow <file> --branch <branch> --limit 1`; watch with `gh run watch <id> --exit-status` in the background. Re-run only after a code change (a review fix that touches code: push again and run CI once more); docs-only commits need no CI. **Early CI (from S27):** the orchestrator pushes the sprint branch as soon as the worker's Report is in and starts CI while the reviewer and tester run. No finding → merge when that run is green. A finding that changes code → push again after the fix and run CI once more (two runs for that sprint); docs-only fixes need no second run.
- **Merges skip CI:** the merge commit body carries `[skip ci]` (GitHub skips the push run); the branch run already tested the same tree (one sprint at a time, branch made from the latest `main`). Never wait for CI on `main` after a merge. Planning and docs commits on `main` also carry `[skip ci]`.
- **Workflow settings (`backend.yml`, built in S02, follows them; the Flutter workflows are added when each app is scaffolded):** `runs-on: ubuntu-24.04` (pinned); `timeout-minutes: 15` on every job, so a hung run can't burn an hour; `concurrency` with `cancel-in-progress: true`; cache Composer, npm and the Flutter SDK + pub cache; MySQL 8.4 service with `--tmpfs /var/lib/mysql`; no coverage in the normal run (coverage only on a `workflow_dispatch` input, e.g. once a week); golden (screenshot) tests excluded (pixels differ between Windows and Linux); one test bundle file per app so Flutter compiles once.
- **Never in CI on the free plan:** macOS runners (iOS builds count 10× minutes; build iOS locally on a Mac), Windows runners (2×), scheduled (`cron`) workflows, release builds of the apps.
- **Tracks B and C:** no CI per sprint. The development orchestrator runs `gh workflow run customer-app.yml --ref track/customer-ui` (or `restaurant-app.yml`) once before each checkpoint merge into `main`.
- **Weekly safety run:** about once a week, or before a release, the orchestrator may run CI on `main` by hand (`gh workflow run backend.yml --ref main`).
- **Check the budget** at each phase end: the owner's GitHub → Settings → Billing → Usage (Actions minutes). Over ~1,300 by the 20th of the month: tell the user before more CI runs.

## Local checks (worker wait cuts)
- Every test and check command runs with a 10-minute tool time limit (`timeout: 600000`), never shorter, one command at a time (tests share one database).
- While building, run only the test file of the change; run the Plan's filtered set once at the end. **The full suite runs only in CI.**
- **Changed-files format and lint:** the list has every file changed since the branch started (`git merge-base main HEAD`), committed or not, including new untracked files; skip the command when the list is empty. Copy the commands word for word.
  - In `backend/` (check only): `B=$(git merge-base main HEAD); F=$( { git diff --name-only --relative --diff-filter=d $B -- '*.php'; git ls-files --others --exclude-standard -- '*.php'; } | sort -u ); [ -z "$F" ] || vendor/bin/pint --test $F`, then `vendor/bin/phpstan analyse`.
  - In `restaurant_app/` or `customer_app/` (formats the files; run it before the last commit and commit what it changed): `B=$(git merge-base main HEAD); F=$( { git diff --name-only --relative --diff-filter=d $B -- '*.dart'; git ls-files --others --exclude-standard -- '*.dart'; } | sort -u ); [ -z "$F" ] || dart format $F`, then `flutter analyze` and the Plan's filtered `flutter test <paths>`.
- Golden tests (when they exist) run once at the end, only when a screen, shared widget or the theme changed.

## Worker lessons
`worker-lessons.md` (this folder) lists the rules learned from past review findings (seeded from SS Advocates); B and C sprints use `app-worker-lessons.md` instead (HTML design → Flutter, ported from SS Advocates Track B). Every Handoff tells the worker to read it; automated briefs copy the lines each task needs. At each closure the orchestrator adds or extends a rule for each new verified mistake (max 40 rules, see the file header).

## Sprint size (about 30 minutes for one worker)
- **One layer of one feature:** core logic/data + tests, **or** the interface layer (API endpoints / admin pages) + tests, **or** the mobile UI (screens) + tests. A feature may take 2–3 sprints.
- About **6–8 files changed**, **8–10 new tests**, a read list of **3–5 docs** (exact sections, not whole folders).
- Estimate in minutes. Over ~30 minutes → split before handoff. Track A automated runs (/ultrasprint, /autosprint, /run-sprint-oc and its clones): up to 8 tasks (about 60 minutes) per sprint, split only above 8; complex logic (slots, booking creation) at most 6 (user decision 2026-10-23).
- While working run only related tests; the full suite runs in CI (see "Local checks").

## Sprint file
One file per sprint: `docs/sprints/SNN-short-name.md` (S01, S02, …). Status: **Planned → In progress → In review → Fixing → Closed.** Each section is written only by its owner.

### Template
```markdown
# SNN — <short name>

| Status | Phase | Features | Difficulty | Estimate | Worker model |
|---|---|---|---|---|---|
| Planned | P0 | F-xx (layer) | Low/Medium/High | NN min | <model> (confirmed by user: yes/no) |

## 1. Plan (Orchestrator)
- **Goal:** one sentence.
- **Feature IDs:** F-xx (which layer / which part).
- **Read list:** `docs/...md#section` (3–5 items) + area rules: `backend/AGENTS.md`, ...
- **Allowed files:** exact paths or narrow globs.
- **Do not build:** item — reason (e.g. "admin UI — next sprint", "no new packages").
- **Acceptance criteria:** AC ids from the module + any sprint-only checks, with exact values.
- **Check commands:** exact commands for the part touched.
- **Tasks (automated runs `/run-sprint-oc`, `/run-sprint-qoder`):** T1..Tn, each with its files, ACs, test-line estimate (max ~300), one VERIFY command (one test file), the test count per AC, a worker-turn estimate (split above about 40) and, only for a task that adds a BR-xx or SEC-xx guard, the guards to mutation-check.
- **Notes / risks:**

## 2. Handoff (Orchestrator)
Self-contained instructions any model can follow:
1. Branch: `git switch main && git pull && git switch -c sprint/SNN-name`
2. Read: (same list as Plan, with exact sections) and the area AGENTS.md files.
3. Build: numbered steps.
4. Rules: only Allowed files; nothing from Do not build; no unplanned packages; **never delete, move or clean up files you didn't create (including untracked ones) — report them instead.**
5. Finish: run the check commands (filtered tests, changed-files lint, PHPStan; see "Local checks"), fill section 3 using the Report format, set Status to In review. Manual runs: push the branch once and start CI by hand (see "CI budget"). Automated runs: do not push.

## 3. Report (Worker)
- **Summary:** what was built.
- **Files changed:** list (flag any not in Allowed files).
- **Tests added:** file — AC ids covered.
- **Checks:** pasted summary lines of each command; CI link (or "orchestrator starts CI" in automated runs).
- **Self-check:** 1 ☐ 2 ☐ 3 ☐ 4 ☐ 5 ☐ 6 ☐ 7 ☐ 8 ☐ 9 ☐ (see below; explain any unticked).
- **Flags:** anything unclear, skipped, or found but not touched.
- **Time taken:** NN min (automated runs: the orchestrator writes a **Worker** line instead: model, minutes and turns per task, retries, and a worker rating).

## 4. Review (Reviewer / Tester)
- **Round:** 1 / 2
- **Reviewer verdict + findings:** (pasted from reviewer agent)
- **Tester result + AC coverage:** (pasted from tester agent)

## 5. Closure (Orchestrator)
- **Fixes applied:** finding → fix → commit.
- **Re-test:** commands + results.
- **Definition of Done:** all boxes below ticked.
- **User approved merge:** yes (date).
- **Merged:** commit hash. **Progress updated:** yes.
- **Lessons added to:** `docs/sprints/worker-lessons.md` (worker mistakes), area AGENTS.md file(s) (structure rules), skills / drafter (planning rules), or "none".
- **Notes for next sprint:** what the next sprint must know (read by the orchestrator and the drafter).
- **Context for next sprint:** the drafter's starting pack (one per sprint that may be drafted next, each starting `For: <sprint id>`), at most about 20 lines: feature and AC ids with their module section, endpoints and JSON keys with file:line, `pending.md` row ids, files with line ranges, 2–3 risks, and one `Ids:` line for `python tools/plan_index.py show` (`close-sprint` step 9).
```

## Worker self-check (before writing the Report)
1. Read the area rules (`AGENTS.md`) for every folder touched.
2. All checks pass (filtered tests, changed-files lint, static analysis; see "Local checks"); summary pasted. The full suite runs in CI.
3. Changed files are only the "Allowed files"; any exception listed as a flag.
4. Nothing from "Do not build" was added (incl. no unplanned packages).
5. Nothing deleted or moved that the worker didn't create.
6. Every acceptance criterion has a test that checks exact values.
7. If continuing another worker's job, the earlier work was reviewed first.
8. CI is green on the pushed branch; link pasted (automated runs: the orchestrator pushes and checks CI; write "n/a (orchestrator)").
9. Common review findings checked (write "Self-check: done", with any exceptions). **Proof before done:** each item that has a guard gets its evidence pasted in the Report (the mutation: the line removed, the test that failed, then restored); a skipped mutation check is an unticked point 9, not "partly" (W4a):
   - Double tap, Back then the same action again, retry after an error, reload with a stale item: no duplicate record, no stuck spinner.
   - App screens that send something (S27): Back or system back while the request is in flight cannot leave the screen (or the answer is still shown); each double-tap test fails when its guard is removed (mutation-check it).
   - Authorization: every new endpoint or action checks the role and the owner (another user's record → 404, SEC-10); prices, totals and statuses come from the server (SEC-20).
   - Data rules: money in integer cents; datetimes stored in UTC, shown in the restaurant's time zone; status changes only through the service with `status_histories`; settings only from `SettingsService`.
   - Nothing secret logged (OTP, token, mobile, Stripe secret); no test edited only to make it pass.
   - Each test can fail: mutation-check the guards your task adds, all in ONE script run (remove each in turn, run only its test file, record that a test failed, restore it; `git diff` matches the state before). List the guards checked.
   - No lookups in loops: no query, cache read or API call for each item of a list.

## Definition of Done (sprint)
- [ ] Every AC in the Plan has a passing test with exact values.
- [ ] Full check commands green locally and in CI.
- [ ] Reviewer verdict PASS, or every blocker/major finding fixed and re-checked.
- [ ] Docs updated if behaviour or a decision changed (change rule in `AGENTS.md`).
- [ ] User approved the merge; orchestrator merged to `main` (`[skip ci]`; CI was green on the branch's last code commit, see "CI budget").
- [ ] `plan/progress.md` sprint index and status updated.

## Continuing half-finished work
If a worker stops midway and another model takes over:
1. The orchestrator checks what exists on the branch (`git log`, `git status`, `git diff main...`) and writes a **continuation handoff** in section 2: what is done, what is missing, what to review.
2. The new worker first reviews the earlier work against the Plan, keeps what is correct, fixes what is not, then builds the rest — and says so in the Report (self-check item 7).

## Choosing the worker model
The orchestrator suggests one per sprint and the user confirms it. Running `/run-sprint`, `/run-sprint-oc` or `/run-sprint-qoder` is the confirmation (see "Automated runs").
| Difficulty | Typical work | Suggested worker |
|---|---|---|
| Low | Scaffolding, CRUD, simple screens, config | A fast model (e.g. Sonnet / Haiku class) |
| Medium | Services with rules, endpoints with permissions, forms | A balanced model (e.g. Sonnet class) |
| High | Slot engine, concurrency, Stripe billing/webhooks, time zones | The strongest model (e.g. Opus class) |
