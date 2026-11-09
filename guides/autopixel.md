# /autopixel (Track B / C): HTML design -> Flutter screens, no manual approval

Created 2026-11-09. Driver `tools/autopixel.py`, skill `.claude/skills/autopixel/SKILL.md`, tests `tools/test_autopixel.py`.
It is the Track B / C version of /autosprint: one command runs every step of a sprint; Opus is the approver;
the sprint merges into the track branch (never `main`, never pushed).

## Steps and models
| # | Step | Model | Account |
|---|---|---|---|
| 1 | Find, sync, preflight | No model (driver) | — |
| 2 | Spec, one per screen | Beam Free max (`opencode-go/beam-free#max`, agent `cc-worker`) | OpenCode Go |
| 3 | Plan (1 to 3 tasks, golden task last; reuses a valid draft) | DeepSeek V4.1 Flash high (`opencode-go/deepseek-v4.1-flash#high`) | OpenCode Go |
| 4 | Build, one session per task | Beam Free max (runner worker `beam`) | OpenCode Go |
| 5 | Next draft (background, during build and check) | Beam Free max specs + DeepSeek V4.1 Flash high plan | OpenCode Go |
| 6 | Check: screen diffs and findings | Opus 5.5 high (`tools/pixel_review.py`) | claude ($200) |
| 7 | Fix: failed screens, one round | Beam Free max (`cc-worker`, in `pixel_review.py`) | OpenCode Go |
| 8 | Gate (+ baseline) | Opus verdicts, no new call | — |
| 9 | Inspect: rate steps, builder and driver; add lessons | Opus 5.5 high | claude ($200) |
| 10 | Repair the driver | Opus 5.5 high | claude ($200) |
| 11 | Close + merge into the track branch | No model (driver) | — |

Model history: Muse Spark 1.3 Contributor xhigh build + DeepSeek V4.1 Flash high fix (B12a-2: builder 8/10) -> GPT 6 Luna high both (B12b-1: builder 4/10, fixer 2/10) -> Haiku 5.5 high on claude2 both (B12b-2/3: builder 8/10, 6/10) -> Sonnet 5.5 high builder (Haiku stays the fixer), from 2026-11-10. -> to spare the claude2 $20 plan: DeepSeek V4.1 Flash high plan, Beam Free max build and fix (OpenCode), from 2026-11-10 (B12c-2).

## Run (PowerShell, from the main repo folder)
```powershell
cd D:\tablebooking
python tools\autopixel.py next B                       # next sprint id and its screens (B or C)
python tools\autopixel.py preflight B12b-1             # checks only, prints "preflight OK"
python tools\autopixel.py run B12b-1                   # all steps
python tools\autopixel.py run B12b-1 B12b-2            # several sprints, one after another
python tools\autopixel.py run B12b-1 --from baseline   # resume a STOPPED run at the step it names
python tools\autopixel.py run B12b-1 --no-draft        # no background draft of the next sprint
python tools\autopixel.py <step> <id>                  # one step: sync|preflight|spec|plan|build|check|gate|baseline|inspect|repair|close
```
Add `| Tee-Object -FilePath review\autopixel-<id>.log` to keep a copy of the output.
Exit code: 0 = closed and merged; 2 = stopped (the `STOPPED` line says why and gives the `--from` command).

Each progress line shows time, sprint, step and model, and the live task lines:
```
19:30 B12a-2 spec | Beam Free max (OpenCode) ...
20:10 B12a-2 build | T2 started (try 1, worker sonnet2high)
20:22 B12a-2 build | T2 done (try 1): PASS (12.0 min, 55 turns)
20:40 B12a-2 check | round 0: 15b-item-sheet FAIL
20:40 B12a-2 check | fix: 15b-item-sheet started (Haiku 5.5 high, claude2)
21:40 B12b-1 draft next | draft: B12b-2 specs and plan ready
```

## What each step does
1. **Sync and preflight**: `git merge main` into the track branch; checks the folder and branch, a `Planned` row in the
   progress file, the track's `tools/` equal to main's, the runner worker, the claude2 folder, the CLIs, and the
   Deep AI Code bridge health when a step uses a `deepai/` model (see `opencode-setup.md`).
2. **Spec**: one Beam session per screen writes `review/<id>/spec/<screen>.md` from the HTML artboard. Reused if present.
3. **Plan**: Sonnet writes `review/<id>/plan.md`: Goal, Scope, ACs with exact values, 1 to 3 tasks in a fixed
   format, golden-test task last, test files under 250 lines. It must quote parent-scoped CSS overrides and name icons
   from the artboard `<use href>`.
4. **Build**: creates `sprint/<id>-<slug>`, writes the sprint file `docs/sprints/<id>-<slug>.md` (Plan + Handoff),
   writes short briefs (specs and lessons by path, max 24,000 characters: the Windows command line limit), and runs
   `tools/sprint_runner.py` (one OpenCode session per task, VERIFY, format, analyze, feature tests). Generated files
   (`pubspec.lock`, `analysis_options.yaml`) are reverted.
5. **Draft**: a background thread drafts the next non-Closed row of the progress file (specs + plan). Never stops the sprint.
6. **Check**: re-shoots the screens, then `pixel_review.py`: Opus reviews each screen with diff bands (0 bands = PASS
   without a call), writes findings with cause and file.
7. **Fix**: one fixer session per FAIL screen; it finishes only through `tools/fix_finish.py` (format, analyze, golden,
   the tests that import the changed files, commit). Opus re-checks the fixed screens. Each round's review is kept.
8. **Gate**: every screen PASS. If the full suite fails, `baseline` runs it on the sprint head and on its base commit in a
   temporary worktree; it passes only if every failing test also fails on the base.
9. **Inspect**: Opus writes `review/<id>/inspect.md` (score per step, `Driver: N/10`, `Builder: N/10`, Driver fixes)
   and adds at most 3 one-line lessons plus the First-pass score row.
10. **Repair**: Opus applies the Driver fixes in a temporary worktree of `main` (branch `autopixel/driver-<id>`). Kept
    only if it changes only autopixel files (`autopixel.py`, `pixel_review.py`, `review_shots.py`, `test_autopixel.py`,
    the SKILL), at most 200 lines, and `test_autopixel.py` passes. Then merged into `main` locally (never pushed);
    the next sync brings it to the track. If `main` is busy, the branch waits for the user. Never stops the sprint.
11. **Close**: fills sections 3-5 of the sprint file, sets the progress row Closed, adds a row to
    `docs/sprints/autopixel-ratings.md`, commits by file name, `--no-ff` merge into the track branch with `[skip ci]`.

## Gates added after the first runs
- Preflight: at most 3 screens per progress row (split it first: `<id>-1`, `<id>-2`).
- Build: an after-build check FAIL stops (`--from build`); every AC id of a task must appear in its test file (AC coverage).
- Brief: commit the moment VERIFY passes; one golden writer per screen; icons from ICONS.md, never drawn; tolerances never wider than the AC.
- Repair: Opus writes `review/<id>/SKILL.md.new`; the driver installs it (Claude Code blocks edits under `.claude/`).

## Outputs
- `<track>/review/<id>/` (git-ignored): `models.txt` (every model call with the model the provider reports), `spec/`,
  `plan.md`, `build/` (briefs, runner plan, runner summary), review files per round, `baseline.txt`, `inspect.md`,
  `driver-fix.md` + `.patch`.
- `docs/sprints/<id>-<name>.md`: the sprint file. `docs/sprints/autopixel-ratings.md`: one row per sprint.

## Rules it keeps
- Never push; never merge a sprint into `main` (only the repair branch, tools only).
- Stage files by name, never `git add -A` or `.`.
- Workers never edit `tools/`, `design/`, `pubspec.yaml`, CI or the other track.
- One run per track folder at a time.

## Lessons from the first runs (2026-11-09)
- OpenCode keeps a session going after `opencode run` exits: always wait for idle (`wait_idle`).
- OpenCode takes the session folder from `PWD`, not the real cwd: the runner sets `PWD` (Git Bash sent sessions to the main repo).
- Pass long briefs by file path (Windows 32,767-character command line limit).
- A visual fix can break a unit test that pins the old value: `fix_finish.py` runs the importing tests.
- First full run B12a-2: build 29 min (3 tasks, all first try), check 13 min, first pass 1/2 FAIL, Driver 7/10, Builder 8/10.
