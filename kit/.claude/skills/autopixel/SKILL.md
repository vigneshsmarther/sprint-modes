---
name: autopixel
description: Run Track B (Customer app) or Track C (Restaurant app) Pixel sprints end to end without manual approval - HTML design to Flutter screens on sample data. tools/autopixel.py drives every step. Beam Free max writes the specs, DeepSeek V4.1 Flash high plans, Beam Free max builds, Opus 5.5 high checks, Beam Free max fixes (all OpenCode, sparing claude2), Opus 5.5 high inspects and rates; Opus 5.5 high applies the inspector's driver fixes (tested, merged into main locally); the gate approves and the driver merges the sprint into the track branch (never main, never pushed). Use when the user says /autopixel <id> [<id>...] or /autopixel next B|C.
---

# /autopixel <sprint id> [<sprint id> ...]

Track B / C version of `/autosprint` (user decision 2026-11-09). The sprint rules (plan size, golden tests, lessons, ownership) are the Track B / C rules in `docs/plan/progress-customer.md` / `progress-restaurant.md` and `.claude/skills/run-pixel-sprint/SKILL.md`; this mode replaces only who does each step and the user's approval.

## Models
| # | Step | Model and effort | Run by | Account |
|---|---|---|---|---|
| 1 | Find, sync, preflight | Sonnet 5.5 medium (this session; no model call) | `next`, `sync`, `preflight` | claude2 ($20) |
| 2 | Spec, one per screen | Beam Free max (`opencode-go/beam-free#max`, agent `cc-worker`) | `spec` | OpenCode |
| 3 | Plan (1 to 3 tasks, golden task last) | DeepSeek V4.1 Flash high (`opencode-go/deepseek-v4.1-flash#high`, `cc-worker`; was Sonnet 5.5 medium on claude2) | `plan` | OpenCode |
| 4 | Build, one session per task | Beam Free max (runner worker `beam`; 2026-11-10, was Sonnet 5.5 high, Haiku 5.5 high, GPT 6 Luna) | `build` | OpenCode |
| 5 | Check: screen diffs and findings | Opus 5.5 high (`tools/pixel_review.py`) | `check` | claude ($200) |
| 6 | Fix: failed screens, one round; `fix_finish.py` also runs the tests that import the changed files | Beam Free max (`cc-worker`, in `pixel_review.py`; was Haiku 5.5 high on claude2) | `check` | OpenCode |
| 7 | Approve: every verdict PASS, suite green or only pre-existing failures | Opus 5.5 high verdicts (no new call) | `gate`, `baseline` | — |
| 8 | Close: rate steps, builder and driver; add lessons; fix the driver; Closure; merge | Opus 5.5 high inspector and repairer, then the driver | `inspect`, `repair`, `close` | claude ($200) |

## Run
1. The session runs as **Sonnet 5.5 medium on claude2**. If not, say so in one line.
2. `python tools/autopixel.py next B` (or `C`): the next sprint id and its screens. Unclear range: ask once.
3. ONE background command (`run_in_background: true`), from `D:\tablebooking`:
   `python tools/autopixel.py run <id> [<id> ...]`. Do not poll and do not read the per-call logs; wait for the notice.
4. Report from the printed lines: each sprint's result, the inspector's two score lines (`<track>/review/<id>/inspect.md`), and the top driver fix. A `STOPPED <reason>` line: give the reason and what the user must decide. Its second line names the resume command, `run <id> --from <step>`: after the fix it runs only that step and the later ones (no new plan or Opus check). Without `--from`, specs and the plan are reused once the sprint branch exists. A screen still FAIL at the gate: read `review/<id>/<screen>-review.txt`, fix it, run `python tools/autopixel.py recheck <id>` (re-shoot + Opus review, no fixer), then `run <id> --from baseline`.
5. Remind the user: the track branch is not pushed, and `main` gets it only at a Track A merge checkpoint, after asking.

`run` does, per sprint: sync (`git merge main` into the track branch) -> preflight -> spec -> plan -> build -> check -> baseline (only when the full suite fails) -> gate -> inspect -> repair -> close. A single step: `python tools/autopixel.py <step> <id>`.

**Draft (like /autosprint's drafter, user decision 2026-11-09):** when the build starts, a background thread drafts the next sprint: the first row after this one in the progress file that is not Closed. Beam Free max writes its specs and DeepSeek V4.1 Flash high its plan, into `review/<next id>/`. The next run reuses them (the plan only when it still passes the plan rules; else it plans again). models.txt logs `plan: draft reused` or `plan: draft rejected: <rule>`; the draft thread's calls are tagged `(draft)`. A draft never stops the running sprint; the run waits for it before it ends. Turn it off with `--no-draft`.

## Gates and stops
- Preflight: track folder on its track branch, a Planned row, the track's `tools/` equal to main's (else commit on main; `sync` merges them), runner worker `beam`, the claude2 folder, at most 3 screens on the row (else split it: `<id>-1`, `<id>-2`), the `claude` and `opencode` CLIs, agent `cc-worker`, and, when a step uses a `deepai/` model, the Deep AI Code bridge (`http://127.0.0.1:8799/health`; the DeepAI Code app and `deepai_bridge.py` must run).
- Spec: no spec after 2 tries: stop.
- Plan (prompt): a task's title names everything its `ACs:` line covers, and its test file names each of those AC ids.
- Plan: no plan, not 1 to 3 tasks, the last task is not the golden task, or it names an icon that is not in the design's ICONS.md: stop. An icon in ICONS.md with no SVG yet is no stop: the worker adds the SVG from ICONS.md.
- Build: the runner stops a task after one retry (exit 2), or an after-build check in `<id>-runner.md` is `- FAIL:` (B12b-1: a duplicate golden): stop; resume `--from build`. A worker report that says an AC `could not be met`, `needs correcting` or is wrong/incorrect adds `- FLAG: <task>: <sentences>` to `<id>-runner.md` and `build: flag <task>` to models.txt; a FLAG never stops, and `close` copies it into the Closure (B12c-1).
- AC coverage (after the build, B12b-3): each task's `- ACs:` line is expanded (`AC-16C.1 to AC-16C.15` -> .1 ... .15) and every id must appear in its `- Test file:`; missing ids append `- FAIL: ac coverage <task>: <ids>` to `<id>-runner.md` and the run stops; add the tests, then resume `--from build`. The brief also forbids widening a test tolerance beyond the AC or spec value.
- Recheck (`recheck <id>`, after a hand fix): Opus only, no fixer; it writes the next free `<screen>-review-r<N>.txt` (earlier rounds kept), marks the summary `+ recheck` and logs `check: recheck: <screen> <VERDICT>` in models.txt.
- Gate: every screen verdict PASS. If the full suite fails, `baseline` runs it on the sprint head and on its base commit (a temporary worktree); the gate passes only if every failing test also fails on the base. New failures: stop.
- Close: the generated `pubspec.lock` / `analysis_options.yaml` are reverted when a tool rewrote them; the sprint file, progress row, ratings and lessons are committed by name on the sprint branch; `--no-ff` merge into the track branch with `[skip ci]`; a conflict aborts the merge and stops.

## Outputs
- `<track>/review/<id>/`: `models.txt` (every model call with the model the provider reports; `check` adds `check: round <N> reviewer <screen> -> <model>` and `fix: <screen> <label> -> <model>` from the reply trailers, B12c-1), `spec/`, `plan.md`, `build/` (briefs, `specs.md`, runner plan and summary), the pixel review files (`review-summary.md` ends with `Model use:`, one line per call with its account), `baseline.txt`, `inspect.md`.
- `docs/sprints/<id>-<name>.md`: the sprint file (Plan, Handoff, Report, Review, Closure).
- `docs/sprints/autopixel-ratings.md`: one row per sprint (builder and driver scores from the inspector, main miss, driver gap).
- Lessons: the inspector adds or merges at most 3 one-line rules in `app-worker-lessons.md` / `app-visual-lessons.md`.

## Driver fixes (automatic, user decision 2026-11-09)
The inspector lists driver fixes in `inspect.md`. The `repair` step then runs Opus 5.5 high in a temporary worktree of `main` on branch `autopixel/driver-<id>` to apply them. The driver keeps the change only when:
- it touches only `tools/autopixel.py`, `tools/pixel_review.py`, `tools/review_shots.py`, `tools/test_autopixel.py` or this SKILL.md (`sprint_runner.py` and `fix_finish.py` are shared with other modes: those fixes stay listed for the user);
- it is at most 200 changed lines, Opus did not time out, and `python tools/test_autopixel.py` passes.

Opus cannot edit `.claude/`, so it writes the whole updated SKILL.md to `review/<id>/SKILL.md.new` and the driver installs it before the checks. A kept change is committed with `[skip ci]` and merged `--no-ff` into `main` locally (never pushed); the next sprint's `sync` brings it into the track. If `D:\tablebooking` is not on `main` or has uncommitted driver edits, the branch stays for the user to merge. A rejected repair never stops the sprint. Result: `review/<id>/driver-fix.md` (+ `driver-fix.patch`), and one line in the sprint's Closure. Report skipped and rejected fixes to the user.

## Never
- Push. Merge into `main` anything but the `repair` step's driver branch.
- Start a second `run` in the same track folder, or review, fix or approve while it runs.
- Let a worker edit `tools/`, `design/`, `pubspec.yaml`, CI or the other track's folder.
- Stage with `git add -A`, `.` or a folder.
