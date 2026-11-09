"""Ultrasprint: run a range of Track A sprints (Laravel API + admin) end to end, with Opus as the superior.

Usage (from D:\\tablebooking):
    python tools/ultrasprint.py <worker> <from>-<to> [--dry-run] [--no-inspect] [--inspect-report] [--no-draft]
    e.g. python tools/ultrasprint.py qoder S07-S09

worker (WORKER:<name> in /ultrasprint; it is both the worker and the fixer; tools/sprint_runner.py WORKERS):
    opencode = OpenCode DeepSeek V4.1 Flash #high     qoder   = Qoder DeepSeek-Flash high
    muse     = OpenCode Muse Spark 1.3 Contributor #xhigh (the default worker, user decision 2026-10-23)
    sonnet   = Sonnet 5.5 high ($200)                 haiku   = Haiku 5.5 high ($200)
    sonnet2  = Sonnet 5.5 medium ($20, claude2)       haiku2  = Haiku 5.5 high ($20, claude2)
Range: sprint numbers, inclusive; splits are part of their number (S07-S09 covers S07, S07b ... S09c).

Per sprint the driver runs these phases; the orchestrator (Sonnet medium, $200) ends every reply with one
`ULTRA: <STATE> SNN` line and the driver acts on it. No model waits for a worker or for CI.
 1. Plan: with a draft, the orchestrator copies it (only checking what changed on main); without one, Opus medium
    plans. It creates the sprint branch, writes the briefs and the runner plan -> PLANNED. No Opus plan check
    (PLAN_CHECK, user decision 2026-10-22).
 2. Build: the driver runs tools/sprint_runner.py (0 tokens) with the chosen worker, and starts the drafter for the
    next sprint (Opus medium, $200) in the background; the last sprint of a range drafts the one after the range. A fresh orchestrator session reads the runner report and
    fills the Report -> REVIEW (or BUILD Tn to re-run from a task, or BLOCKED ... WORKER to fall back to sonnet).
 3. Review: Sonnet high ($20, the reviewer agent) reviews read-only, next to the Report.
 4. Fix (OPUS_FIXER, user decision 2026-10-22): one Opus high session checks the findings (drops wrong ones, adds
    misses), writes section 4, fixes each finding with its test, writes section 5, does the closure docs step,
    pushes the sprint branch once and starts CI -> READY. (OPUS_FIXER False: the old Opus review check, a fix brief
    and the worker as the fixer.)
 5. Gate: the driver waits for CI (gh, 0 tokens) and checks sections 4 and 5 and the pending rows (GATE_CHECK False);
    only a gap calls the Opus high gate (approve, fix note, or stop).
 6. Close: a fresh Sonnet low session ($20) merges into main LOCALLY (user decision 2026-10-21: never push main)
    -> CLOSED. Then the Inspector (Opus medium) reviews the sprint and writes EDIT blocks for the rule files; the
    driver applies them in one commit on main, or none.
Anything else (error, timeout, no status line, BLOCKED, wrong branch) -> Opus recovery (edit tools, max 2 per
sprint), then a fresh orchestrator session continues. Where the loop would stop (plan fixes, CI fixes or gate fixes
used up, repairs past 2), Opus steps in and resolves it itself, at most MAX_STEP_IN times per sprint. A plan limit pauses the loop. Never pushes main.
Log: review/ultra/S-<start time>.md plus every call's raw output; <start time>-report.md at the end.
No-merge worktree mode (automatic in a linked git worktree, or --no-merge; W/C sprints of an app): never touches main,
stops after the gate with 'ready to merge' and the manual merge commands; see the ultrasprint skill. With --auto-merge it merges each approved sprint into main itself (temporary worktree, [skip ci], never pushed) and goes on.
Exit 0 = range done, 2 = stopped for the user. Re-running the same command continues from the progress file.
"""
import argparse
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import sprint_runner  # noqa: E402
import ultrawatch  # noqa: E402
from ultrapixel import EDIT_RE, LIMIT_RE, MARKER_RE, VERDICT_RE, notify  # noqa: E402

CLAUDE = sprint_runner.CLAUDE
ACCOUNTS = {"claude": None, "claude2": sprint_runner.ACCOUNT2}  # CLAUDE_CONFIG_DIR per account
TEMP = Path(tempfile.gettempdir())
DRAFTS = Path("D:/sprint-drafts/sadath")
PROGRESS = ROOT / "docs" / "plan" / "progress.md"
WORKER_LABELS = {"opencode": "DeepSeek V4.1 Flash high (OpenCode, /ultrasprint)",
                 "qoder": "DeepSeek-Flash high (Qoder CLI, /ultrasprint)",
                 "muse": "Muse Spark 1.3 Contributor xhigh (OpenCode, /ultrasprint)",
                 "sonnet": "Sonnet 5.5 high (Claude Code, /ultrasprint)",
                 "haiku": "Haiku 5.5 high (Claude Code, /ultrasprint)",
                 "sonnet2": "Sonnet 5.5 medium (Claude Code $20, /ultrasprint)",
                 "haiku2": "Haiku 5.5 high (Claude Code $20, /ultrasprint)"}
# a worker tool that cannot run (queued, idle 5 min, fails to start) hands the sprint to the next one
# (user decision 2026-10-21: Qoder -> OpenCode DeepSeek -> Haiku high $200; never Sonnet as a fallback worker)
FALLBACKS = {"qoder": "opencode", "muse": "opencode", "opencode": "haiku"}
FALLBACK = "haiku"
# role -> (model, effort, account); user decision 2026-10-21 (drafter: Opus medium, 2026-10-22)
ROLES = {"orchestrator": ("sonnet", "medium", "claude"), "drafter": ("opus", "medium", "claude"),
         "review": ("sonnet", "high", "claude2"), "close": ("sonnet", "low", "claude2"),
         "superior": ("opus", "high", "claude"), "inspect": ("opus", "medium", "claude")}
PHASE_MINUTES = 90       # one orchestrator call
OPUS_MINUTES = 30
REVIEW_MINUTES = 30
DRAFT_MINUTES = 60
# user decision 2026-10-22: Opus medium plans (the drafter, or the Planning call when no draft exists), so no Opus plan
# check runs; True brings the check back
PLAN_CHECK = False
PLANNER = ("opus", "medium")
# user decision 2026-10-22: one Opus high Fixer replaces the review check, the fix brief, the worker fix and the fix
# check; the driver's 0-token gate check replaces the Opus gate (Opus gates only when a check fails)
OPUS_FIXER = True
GATE_CHECK = False
FIXER = ("opus", "high")
INSPECT_MINUTES = 15
RUNNER_HOURS = 6
CI_MINUTES = 40
MAX_FIX = 3              # fix notes per sprint after the build (CI failures and gate together), then stop
MAX_PLAN_FIX = 2         # plan-check rounds with a fix note (S07: one note per round used up MAX_FIX in planning)
MAX_RECOVER = 2
MAX_STEP_IN = 3          # user decision 2026-10-21: Opus resolves a stop itself (plan, CI, gate), at most 3 per sprint
MAX_REBUILD = 2          # BUILD Tn re-runs of the runner per sprint
LIMIT_WAIT_MIN, LIMIT_MAX_HOURS = 15, 8
# an account error that is not a plan limit (S08b: "organization has disabled Claude subscription access")
ACCOUNT_RE = re.compile(r"subscription access|not logged in|please run /login|invalid api key|oauth token|"
                        r"authentication_error|api error: 5\d\d|internal server error|ECONNRESET|ETIMEDOUT", re.I)
ACCOUNT_WAIT_MIN, ACCOUNT_MAX_MIN = 10, 60
HEARTBEAT_MIN = 3        # a call that logs nothing this long gets a 'still working' line
LIVE_ROLES = {"orchestrator", "close"}  # their tool steps are logged one by one (the others: heartbeat only)
# a sprint id: S07, S08a, or a later part of a lettered sprint, W8b-2 (W8b-2 stopped the W8 run: read as W8b)
SPRINT_ID = r"[SWC]\d+(?:[a-z](?:-\d+(?![a-z0-9]))?)?"
ULTRA_RE = re.compile(rf"ULTRA:\s*(PLANNED|BUILD|REVIEW|FIX|READY|CLOSED|BLOCKED)\s+({SPRINT_ID})\b[ \t]*(.*)")
CONFIRM_RE = re.compile(rf"CONFIRM\?\s+({SPRINT_ID})\b[ \t]*(.*)")
# area -> where the checks run and which CI workflow covers it (S ids = backend; W/C ids = an app)
AREAS = {"backend": {"cwd": "backend", "workflow": "backend.yml"},
         "restaurant_app": {"cwd": "restaurant_app", "workflow": "restaurant-app.yml"},
         "customer_app": {"cwd": "customer_app", "workflow": "customer-app.yml"}}


def sprint_id(name):
    """The sprint id a file or branch name starts with (`W8b-2-x.md`, `sprint/W8b-x`), or None."""
    m = re.match(rf"(?:sprint/)?({SPRINT_ID})(?:-|\.md$|$)", name)
    return m[1] if m else None


READ_TOOLS = ["Read", "Glob", "Grep", "Bash(git log:*)", "Bash(git diff:*)", "Bash(git show:*)",
              "Bash(git status:*)", "Bash(git grep:*)", "Bash(wc:*)"]
# user decision 2026-10-21: Sonnet high on $200 (Qwen3.8-Flash in Qoder took 80 min on S08 and did not finish).
# Edit rules also cover Write; the path rule keeps the drafter's writes in D:/sprint-drafts (smoke-tested 2026-10-21)
DRAFT_TOOLS = READ_TOOLS + ["Edit(//d/sprint-drafts/**)", "Bash(mkdir -p D:/sprint-drafts/:*)",
                            "Bash(mkdir -p /d/sprint-drafts/:*)", "Bash(grep:*)", "Bash(head:*)", "Bash(tail:*)",
                            "Bash(sed -n:*)", "Bash(sort:*)", "Bash(date:*)", "Bash(python D:/sprint-drafts/:*)",
                            "Bash(python /d/sprint-drafts/:*)", "Bash(python tools/draft_lint.py:*)", "Bash(git ls-tree:*)", "Bash(git ls-files:*)"]
ALL_PUSH = ["Bash(git push:*)", "Bash(git -C * push:*)"]
MAIN_PUSH = ["Bash(git push origin main:*)", "Bash(git push -f:*)", "Bash(git push --force:*)",
             "Bash(git push origin HEAD:main:*)"]
INSPECT_FILES = ["docs/sprints/worker-lessons.md", ".claude/skills/run-sprint-oc/SKILL.md",
                 ".claude/skills/ultrasprint/SKILL.md", ".claude/agents/drafter.md", ".claude/agents/reviewer.md"]
RULE_CAPS = {"docs/sprints/worker-lessons.md": 40}
# phase names in the log for roles that always do the same phase (orchestrator calls pass theirs)
PHASES = {"superior-step-in": "Superior step-in", "superior-plan": "Plan check", "superior-review": "Review check",
          "superior-gate": "Merge gate", "superior-precheck": "Draft pre-check",
          "superior-recover": "Repair", "draft-confirm": "Draft confirm", "review": "Review", "close": "Close",
          "inspect": "Inspection", "drafter": "Drafting next sprint"}

ULTRA_RULES = """ULTRASPRINT MODE (headless, run by tools/ultrasprint.py). No user is present; no one can answer questions.
- /run-sprint-oc (.claude/skills/run-sprint-oc/SKILL.md) is the reference for every step, with the changes below. Do ONLY the phase this prompt names, then end your reply.
- Never ask the user (no AskUserQuestion): make the sensible choice and note it in the sprint file.
- No Agent calls: the driver runs the drafter, the reviewer and the Opus checks.
- Never start tools/sprint_runner.py or a worker yourself: write the plan JSON and end your reply; the driver runs it (no tokens) and starts a new session with the result. Never wait for CI: the driver watches it.
- Worker for this run: {worker} (it is also the fixer). Worker model header and progress row: `{label}`.
- Never merge and never push main. Push only the sprint branch: once after the fixes, again only after a code change.
- Lessons for workers go in docs/sprints/worker-lessons.md (at most 40 rules). Headless runs cannot edit files under .claude/: write any skill or drafter change in the sprint file's section 5 under "Rule changes for the Inspector" (file and exact change); the Inspector applies them.
- The LAST line of every reply must be exactly one of:
  ULTRA: PLANNED SNN            (plan committed, sprint branch checked out, briefs and runner plan written)
  ULTRA: BUILD SNN Tn           (the driver must run the runner plan again from task Tn)
  ULTRA: REVIEW SNN             (section 3 Report filled, Status In review, committed)
  ULTRA: FIX SNN                (section 4 written, fix brief and fix plan written)
  ULTRA: READY SNN              (fixes checked, sprint branch pushed, CI started)
  ULTRA: CLOSED SNN             (merged into main locally, Closed in progress.md)
  ULTRA: BLOCKED SNN <reason>   (you cannot go on; `BLOCKED SNN WORKER <reason>` when the worker tool cannot run)"""

PLAN_PROMPT = """Phase PLAN for sprint {sn}.
1. /run-sprint-oc step 1 (Plan). A draft exists when {drafts}/draft-{draft}/ holds a sprint file for {sn} (a split slice has one sprint file per part there, e.g. S08a-*.md and S08b-*.md): do the draft check (its notes.md has the checklist and the Build line). Commit on main with [skip ci], no push. At most 8 tasks per sprint (complex logic such as slots or booking creation at most 6): a slice with more is split into parts (S08 -> S08a, S08b ...; each its own sprint file and progress row); plan and build only the first part not closed and use its id (e.g. S08a) in every status line.
2. Step 2's first two bullets: check the test database, create and check out `sprint/{sn}-<short-name>` from main, Status `In progress`, commit. Handoff steps that need no user (Step 0 installs and the like) you do yourself now and commit; a step that needs the user's secret or account: BLOCKED.
3. Write each task brief to {temp}/eatspot-oc-{sn}-T<n>.md (from a draft: copy its briefs; Keep every brief's `WHERE:` lines (the REPO_MAP.md lines with their line ranges) when you copy, edit or trim it: trim other text instead (S08b: trimmed briefs lost them, and the workers made 92 whole-file reads and 43 greps).) and the runner plan {temp}/eatspot-oc-{sn}-plan.json in the format of the tools/sprint_runner.py docstring, with "sprint": "{sn}", "worker": "{worker}", and "after" = the Plan's filtered tests (every test file in every task's VERIFY, W9b G15: T6's file was missing), then `pint-changed` and `php vendor/bin/phpstan analyse` (cwd backend; the checks run in Windows cmd, so never a bash `$(...)` list).
{precheck}End with: ULTRA: PLANNED {sn}"""

PLAN_PRECHECKED = """4. The draft was pre-checked by the superior during the last build: {drafts}/draft-{draft}/precheck.md. Apply each of its numbered fixes first. Then do only draft-check step 2 (the Plan parts that use a file changed since its `Base:` commit, the removal and changed-response greps, the `wc -l` sizes) and the brief Build; skip draft-check steps 1, 3 and 4 (done by the pre-check).
"""

PRECHECK_PROMPT = """You are the superior (Opus) of the Ultrasprint loop in {root}. The drafter has drafted sprint {sprint} in {folder} while sprint {sn} builds. Pre-check the draft now, read only, in about 10 minutes, so the next plan step only has to check what changes after this (main is at {base}).
Read the draft's sprint file(s), notes.md and briefs (brief-*.md). Check: (1) notes.md: every Checklist item has evidence, and each QUESTION: has an answer you can give from the docs (a real product decision: STOP); (2) the 2-3 riskiest ACs (authorization, 2FA and sessions, locks, Stripe, status changes, time zones) against the module doc, docs/product/business-rules.md and roles-permissions.md; (3) each task: at most about 8 files, 300 test lines and an estimated 40 worker turns (split a bigger one), one VERIFY with test files only, brief under 24,000 bytes, lesson lines and `WHERE:` lines present, a per-AC test count and a mutation check only on tasks with BR-xx or SEC-xx guards.
Find every problem in ONE pass. The LAST line of your reply must be exactly one of:
VERDICT: APPROVE
VERDICT: FIX <all fixes, numbered (1) (2) ..., on one line: draft file and exact change>
VERDICT: STOP <what the user must decide>"""

AFTER_BUILD_PROMPT = """Phase AFTER BUILD for sprint {sn} (branch {branch}). The driver ran tools/sprint_runner.py with {temp}/eatspot-oc-{sn}-plan.json: exit {code}.
Read {temp}/{sn}-runner.md first; read a task's raw log ({temp}/{sn}-T<n>-a<try>.json) only for a failed task.
- Exit 0: /run-sprint-oc step 2 "After the last task" (section 3 Report with the Worker line; the filtered tests already ran as "after": re-run only a failed one). For each task, compare the number of test cases written (the `it(` and `test(` calls in its new test files) with the cases its brief lists, and put every shortfall in the Report as a worker flag, so the review checks it. A sprint that changes an admin page or layout: run `python tools/admin_shots.py admin/<page> ... --seed <Seeder> --name {sn}` (workers take no screenshots, user decision 2026-10-22), look at each PNG it prints, and put each problem in the Report as a worker flag. Status `In review`, commit, end with: ULTRA: REVIEW {sn}
- Exit 2 (stopped at Tn): fix it yourself if small and commit, then end with `ULTRA: BUILD {sn} T<next>`; or correct the brief and end with `ULTRA: BUILD {sn} Tn`; a big problem: BLOCKED. If the worker tool itself cannot run (no session, it fails to start, model check fails twice): `ULTRA: BLOCKED {sn} WORKER <reason>`."""

REVIEW_PROMPT = """Review sprint {sn}: sprint file {sprint_file}, branch {branch} (base main; `git diff main...{branch}`).
This is a headless run: no one can answer, and you have read-only tools. Do not run tests. Besides your agent's steps, check the effects on existing features, the worker flags (section 3, or the "Worker reports" in {runner_md} while section 3 is still being written), and weak or missing tests per AC.
Give every finding an id (F-1, F-2 ...), a severity (blocker, major, minor), file:line, what is wrong, and the fix. End with one line: VERDICT: REPORT <n> findings"""

REVIEW_CHECK_PROMPT = """You are the superior (Opus) of the Ultrasprint loop in {root}. A Sonnet reviewer reviewed sprint {sn} (sprint file {sprint_file}, branch {branch}, base main). Its findings:
<<<
{findings}
>>>
Check them, read only (`git diff main...{branch}`, the Plan's ACs, the module doc, docs/product/business-rules.md, docs/product/roles-permissions.md):
1. Remove each wrong or out-of-scope finding (one line why).
2. Add what the reviewer missed: authorization (another owner's or user's data -> 404, each role), locks and transactions on read-modify-write, idempotency, time zones, secrets in logs or responses, an AC without a test, a test that cannot fail, effects on existing features.
3. For every finding left: id, severity, file:line, the exact fix, and the test that must fail on the old code. A fix the worker could get wrong gets the exact code.
Write the final list under the heading `## Findings` (or `## Findings` then `None.`), then `Removed:` and `Added:` lines.
The LAST line must be exactly: VERDICT: REPORT <n> findings, <a> added, <r> removed"""

FIX_PROMPT = """Phase FIX for sprint {sn} (branch {branch}). The final review findings (Sonnet review, checked by Opus) are in {findings_file}; they are final.
1. Write section 4 (verdict, the findings, "Tester: not used, orchestrator ran the tests", and the results of the runner's after-build checks in {temp}/{sn}-runner.md) and commit. Do not run those tests, Pint or PHPStan again: the runner ran them on this commit; run them only when a code commit came after it.
2. No findings: write the {worker} rating table (step 2 "After the last task"), do the Plan's closure docs step (below), push the sprint branch (the one push) and start CI for the changed areas (README "CI budget": `gh workflow run <workflow> --ref {branch}`), then end with: ULTRA: READY {sn}
3. Findings: write ONE fix brief {temp}/eatspot-oc-{sn}-F1.md like a task brief (each finding with its exact fix and a test that fails on the old code, Allowed files, VERIFY = the changed test files, the lesson lines that apply, and for a finding that strengthens a test guarding app code: name that guard (file and the line to break) for ONE mutation check, allow that `backend/app/` file for the check only, and require it restored identical (`git diff --quiet -- <file>`) (S12a: the F-3/F-4 asserts were only read, never broken), commit message `{sn}: fix <what> (F-xx)`, "Do not push. Do not edit the sprint file.") and {temp}/eatspot-oc-{sn}-fix.json ("sprint": "{sn}-fix", "worker": "{worker}", one task "F1", "after" = the Plan's filtered tests, lint and analyse). End with: ULTRA: FIX {sn}
A fix of more than about 100 lines or a design change: end with ULTRA: BLOCKED {sn} <why>.
The closure docs step, always before the one push (the merge gate checks it; S07 lost a gate round and a CI wait): the Plan's AI-ASSUMPTION rows and "Follow-ups to add at closure" into docs/plan/pending.md, and every doc line a finding names."""

OPUS_FIX_PROMPT = """Phase FIX for sprint {sn} (branch {branch}), done by you, the superior (Opus), with edit tools. The Sonnet reviewer's findings are in {findings_file} (not checked yet).
1. Check the findings against `git diff main...{branch}`, the Plan's ACs, the module doc, docs/product/business-rules.md and docs/product/roles-permissions.md: drop each wrong or out-of-scope one (one line why); add what the reviewer missed (authorization: another owner's or user's data -> 404, each role; locks and transactions on read-modify-write; idempotency; time zones; secrets in logs or responses; an AC without a test; a test that cannot fail; effects on existing features).
2. Write section 4 (verdict, the final findings with id, severity and file:line, "Removed:" and "Added:" lines, "Tester: not used, orchestrator ran the tests", and the results of the runner's after-build checks in {temp}/{sn}-runner.md) and commit.
3. Fix every finding yourself, each with a test that fails on the old code; for a finding that strengthens a test guarding app code, break that guard once to see the test fail, then restore it identical (`git diff --quiet -- <file>`). Run the Plan's filtered tests, `pint-changed` (vendor/bin/pint --test on the changed PHP files) and `php vendor/bin/phpstan analyse` (cwd backend) once at the end. Commit `{sn}: fix <what> (F-xx)`.
4. Write section 5 "Fixes applied" (each finding: the fix and its test; or "None.") and the {worker} rating table (step 2 "After the last task"). Do the Plan's closure docs step: its AI-ASSUMPTION rows and "Follow-ups to add at closure" into docs/plan/pending.md, and every doc line a finding names. Commit.
5. Push the sprint branch (the one push) and start CI for the changed areas (README "CI budget": `gh workflow run <workflow> --ref {branch}`). End with: ULTRA: READY {sn}
A fix of more than about 100 lines or a design change: end with ULTRA: BLOCKED {sn} <why>."""

AFTER_FIX_PROMPT = """The fixer ({worker}) ran {temp}/eatspot-oc-{sn}-fix.json: exit {code}. Read {temp}/{sn}-fix-runner.md.
Check that each finding is fixed and has its test (finish a small leftover yourself and commit). The fix runner's after-build checks in that file are this commit's test, Pint and PHPStan results: run them again only after your own code change. write section 5 "Fixes applied" and the {worker} rating table (step 2 "After the last task"), do the Plan's closure docs step (its AI-ASSUMPTION rows and "Follow-ups to add at closure" into docs/plan/pending.md, and every doc line a finding names: the merge gate checks them), commit. Then push the sprint branch and start CI for the changed areas (README "CI budget"). End with: ULTRA: READY {sn}"""

CI_FAIL_PROMPT = """CI failed on {branch}:
<<<
{ci}
>>>
Fix it: a small fix yourself (with a test when it is a code bug), or a fix brief for the worker as in phase FIX (then end with ULTRA: FIX {sn}). Push, start CI again for the changed areas, and end with: ULTRA: READY {sn}"""

GATE_FIX_PROMPT = """The superior (Opus) did not approve {sn} yet. Fix note: {note}
Fix it: under about 20 lines yourself (with a test that fails on the old code), else a fix brief for the worker as in phase FIX (then end with ULTRA: FIX {sn}). Push, start CI again for the changed areas, and end with: ULTRA: READY {sn}"""

PLAN_CHECK_PROMPT = """You are the superior (Opus) of the Ultrasprint loop in {root}: you check the Sonnet orchestrator's plan for sprint {sn} before any worker runs. Sprint file {sprint_file}, branch {branch}, briefs {temp}/eatspot-oc-{sn}-T*.md, runner plan {temp}/eatspot-oc-{sn}-plan.json (worker {worker}).
Check, read only, in about 10 minutes; do not re-plan what is right. Find every problem in ONE pass and put ALL fixes in one FIX note, numbered (1) (2) ... on one line; never keep one back for a later round.{recheck}{prechecked}
1. The slice follows docs/plan/progress.md and the roadmap, and no open decision in docs/plan/pending.md blocks it.
2. The 2-3 riskiest ACs (authorization, 2FA and sessions, locks, Stripe, status changes, time zones) against the module doc, docs/product/business-rules.md and roles-permissions.md: right, complete, testable.
3. Each task: at most about 8 files, 300 test lines and about 40 worker turns, one VERIFY with test files only (never folders) that matches the Plan, lesson lines present. The driver already checked (do not redo): brief sizes, `WHERE:` lines, "worker" is {worker}, and every VERIFY file plus Pint and PHPStan in "after".
The LAST line of your reply must be exactly one of:
VERDICT: APPROVE
VERDICT: FIX <all fixes for the orchestrator, numbered, on one line: file and exact change>
VERDICT: STOP <what the user must decide>
FIX is only for changes the orchestrator can make in the plan files; a problem the user must decide, or one that makes the plan unsafe to build, is STOP."""

PRECHECKED_NOTE = """
You pre-checked the draft of this sprint during the last build (verdict and fixes below). Check that each fix is applied, and re-check items 1-2 only for Plan parts that use a file changed since the pre-check's base commit ({base}); do not redo the rest.
<<<
{text}
>>>"""

RECHECK = """
This is a RE-CHECK: your earlier fix note was: {note}
Check only that each fix was applied correctly in the sprint file, the briefs and the runner plan, and that nothing it touched broke. APPROVE unless a fix is missing or wrong; do not start a new review."""

GATE_PROMPT = """You are the superior (Opus): the final gate of sprint {sn} in {root}; your approval replaces the user's "Merge?" yes. The sprint is on branch {branch}.
Orchestrator's reply (end):
<<<
{reply}
>>>
CI on the branch's last commit (the driver watched it):
<<<
{ci}
>>>
Final review findings: {findings_file}
Check, read only:
0. CI: not green, or no run for the last code commit -> never APPROVE.
1. {sprint_file}: every AC has a test, section 3 worker flags, section 4 findings, section 5 "Fixes applied" covers every finding with its test.
2. `git diff --stat main...{branch}`: only the slice's files; no secret, no `.env`, no unrelated edit; new AI-ASSUMPTIONs have a docs/plan/pending.md row.
3. Read the diff of the riskiest part (authorization, locks, money, sessions): it does what the AC says.
Approve when the sprint meets its ACs and nothing open is a blocker or major.
The LAST line of your reply must be exactly one of:
VERDICT: APPROVE
VERDICT: FIX <one-line note for the orchestrator>
VERDICT: STOP <what the user must decide>"""

CLOSE_PROMPT = """Phase CLOSE for sprint {sn}. The superior (Opus) approved {sn}: this is the user's "yes" for this sprint.
Do /run-sprint-oc step 6 Close (close-sprint steps 3-10) with these changes:
- Merge LOCALLY only: `git switch main && git merge --no-ff {branch} -m "{sn}: <summary> (F-xx)" -m "[skip ci]"` plus the commit attribution lines. No `git pull`, and never push main: the user pushes after the run.
- Re-run tests only if a code commit came after the last local run.
- Set the sprint's row in the docs/plan/progress.md "Sprint index" to `Closed`, and before you end, check it: `grep "| {sn} |" docs/plan/progress.md` must show `Closed` (S08b's close left it `In review` and needed a repair).
- Set the `**Next sprint:**` line in docs/plan/progress.md "Current" to the sprint after {sn} (S09a's close left it at S09a and the run looped).
- In section 5 add a **Worker** line for {worker} and the **Notes for next sprint**. A draft's "Follow-ups to add at closure" rows go into docs/plan/pending.md.
- Rule changes for files under .claude/ go under "Rule changes for the Inspector" in section 5 (you cannot edit .claude/).
- At the start of section 5 write one line `Covers: <what this sprint built, max 20 plain words>`.
End with: ULTRA: CLOSED {sn}"""

CONTINUE_PROMPT = """Continue sprint {sn} from where it stopped (Status {status}, branch {branch}). The sprint file, git and {temp} (briefs, runner plans, {sn}-runner.md, findings) hold the state. {note}
Do the next phase that is not done and end with its status line."""

DRAFT_PROMPT = """You draft the sprint after {sn}. The running sprint is {sn} (sprint file {sprint_file}, branch {branch}). These sprints already have a draft, so never draft them again: {have}. Draft ONLY the one sprint right after {sn} (user decision 2026-10-22): a slice that must be split gets only its first part drafted (its sprint file, briefs and notes.md naming the later parts); never draft a later part or a later sprint. When {sn} is a part of a split slice whose draft notes.md lists more parts, the sprint right after {sn} is its next part (S13a -> S13b), drafted from that notes.md. If the sprint right after {sn} is in that list, reply `ALREADY DRAFTED <id>` and stop. Follow your agent rules (.claude/agents/drafter.md) exactly; this is a headless run started by /ultrasprint, so the driver answers your step 0 `CONFIRM?` instead of Opus. Name no worker in a brief. Write only inside {drafts}/.
Rules of this run:
- No one can answer questions: never ask one and never stop to wait; decide and note it in notes.md (`QUESTION:` only for a real product decision).
- Files: create and change them ONLY with the Write and Edit tools, inside {drafts}/ (Write makes the folders). Never `cat >`, `echo >`, `tee` or a heredoc. Sprint {sn} is building in {root} right now.
- Bash, read-only (anything else is denied): `git show`, `git grep`, `git diff`, `git log`, `git status`, `wc`, `grep`, `head`, `tail`, `sed -n`, `sort`, `date`, and `python {drafts}/<draft folder>/<script>.py` (the brief build command). Pipes between these are fine; `&&`, `;` and redirects (`>`) are not.
- Keep the draft moving: at most 8 tasks per part, and stop after notes.md; do not re-cut a finished part.
- {sn} is not closed yet: read its code with `git show {branch}:<path>`; read everything else from `main`.
- A denied command is not a reason to stop: use another allowed command and go on with the draft.
- Do not run the brief build command yourself: write it as the `Build:` line in notes.md and the driver runs it after you finish (it prints each brief's size and unmatched lesson count)."""

DRAFT_CONFIRM_PROMPT = """You are the superior (Opus). The drafter wants to draft {sprint} next, while {sn} runs. Its confirm.md:
<<<
{confirm}
>>>
Check read only against docs/plan/progress.md, docs/plan/roadmap.md and docs/plan/pending.md. The LAST line must be exactly one of:
VERDICT: APPROVE                  ({sprint} is right and not blocked)
VERDICT: FIX <sprint id> <slice>  (another sprint is next)
VERDICT: STOP <why no draft now>"""

INSPECT_PROMPT = """You are the Inspector of the Ultrasprint loop in {root} (Track A, main branch). Sprint {sn} just closed ({mins} min, {fixes} fix notes, {recoveries} recoveries, worker {worker}). Find what cost time or quality in {sn} and propose the smallest fix so the next sprints run smoother. {mode_rule}
Earlier inspections of this run (a gap seen in 2 sprints is a pattern and comes first; do not repeat a fix already applied): {earlier}
The driver's log of {sn}:
<<<
{log}
>>>
Read as needed (read only): {sprint_file} (plan, Report, worker rating, section 4, Closure and its "Rule changes for the Inspector"), {temp}/{sn}-runner.md, {temp}/{sn}-fix-runner.md, these raw call outputs: {calls}; the rules: .claude/skills/run-sprint-oc/SKILL.md, .claude/agents/drafter.md, docs/sprints/worker-lessons.md, tools/ultrasprint.py (the prompts).
Look for, by role: worker and fixer (misses, retries), orchestrator (repeated or failed commands, slow planning), reviewer (misses Opus added, wrong findings Opus removed), superior (shallow or wrong checks), drafter, driver. Count minutes from the log.
## {sn} inspection
| # | Role | Gap | Evidence | Min lost | Fix (file + the exact rule or change) | Confidence |
Then `Top fix:` and `Not worth fixing:`. Max 5 gaps; none: "No gaps." Never more than 40 rules in worker-lessons.md (merge rules instead).
{apply_rule}
The LAST line must be exactly: VERDICT: REPORT <n> gaps, about <m> min lost, <k> applied"""

INSPECT_APPLY_RULES = """Apply: write EDIT blocks for up to 3 gaps with confidence high or medium (the closure's "Rule changes for the Inspector" count as gaps), only in these files: {files}.
- The smallest edit: extend or merge an existing rule before you add one; one line per rule with the sprint id ({sn}); worker-lessons.md keeps at most 40 numbered rules.
- You have no edit tool. Write each edit at the start of a line, after the report and before the VERDICT line:
EDIT <file path from the list>
<<<OLD
<exact text from the file; it must occur exactly once>
===
<the new text>
>>>NEW
To delete a line, put it in OLD with the line before it, and only that line before it in the new text.
- End the Fix cell of each applied gap with `APPLIED`; a fix for another file goes under `For the user:`.
The driver applies the good blocks in one commit on main and skips a block whose OLD is not found exactly once."""

STEP_IN_PROMPT = """You are the superior (Opus) of the Ultrasprint loop in {root}: sprint {sn}, branch {branch}. The loop would stop here: {why}
The user wants no stop that you can resolve. Step in and resolve it yourself now (you have edit tools):
{task}
Rules: work on the sprint branch only; never merge and never push main; stage files by name; commit as `{sn}: superior step-in - <what>`. The briefs and runner plans live in {temp}. {push_rule}
A product decision, a secret or an account only the user can give: do not guess, stop.
The LAST line of your reply must be exactly one of:
VERDICT: RESUME <one line: what you did>
VERDICT: STOP <what the user must decide>"""

RECOVER_PROMPT = """You are the superior (Opus) of the Ultrasprint loop in {root}. The loop broke at sprint {sn}: {problem}
Orchestrator's last reply (end):
<<<
{reply}
>>>
git: branch {branch}
{status}
Find the cause and fix the smallest thing (repo state, a red test, a broken brief or runner plan in {temp}) so a fresh orchestrator session can continue the sprint. Do not do the sprint's remaining work. Never merge, never push main. Stage files by name. Commit as `{sn}: superior fix - <what>`.
A plan limit, a product decision, a secret or account the user must give: do not guess, stop.
The LAST line of your reply must be exactly one of:
VERDICT: RESUME <one line: what you fixed>
VERDICT: STOP <what the user must decide>"""


NOMERGE_RULES = """NO-MERGE WORKTREE MODE (this repo folder is a git worktree; main is checked out in another folder and another run uses it).
- Never check out, switch to, commit to or merge into main. Create the sprint branch from main without checking it out: `git switch -c sprint/<id>-<short-name> main`.
- The plan, status, progress-row and report commits go on the sprint branch. There is no Close phase: the driver stops after the gate with "ready to merge" and the user merges by hand. Never end a reply with ULTRA: CLOSED.
- Area of this sprint: {area} (checks run in `{cwd}`, CI workflow {workflow}). {checks}"""


def worktree_tag(root):
    """A short name for this repo folder (its folder name, 12 chars): keys temp, state and log names so a worktree run
    and a main-folder run never share a file."""
    return re.sub(r"[^a-z0-9]", "", Path(root).name.lower())[-12:] or "wt"


def is_linked_worktree(root):
    """True when root is a linked git worktree, i.e. not the main one (where main is checked out)."""
    def rp(opt):
        out = subprocess.run(["git", "rev-parse", opt], cwd=root, capture_output=True, text=True, encoding="utf-8",
                             errors="replace").stdout.strip()
        return os.path.normcase(os.path.abspath(os.path.join(root, out))) if out else None
    return rp("--git-dir") != rp("--git-common-dir")


class Stop(Exception):
    pass


# A change only here keeps the early review and test (W9b-W9c, G14: the Report commits golden PNGs); CI still runs them.
NOT_REVIEWED = (":(exclude)docs", ":(exclude,glob)**/*.md", ":(exclude,glob)**/*.png")

class Run:
    NAME = "Ultrasprint"  # a subclass (tools/autosprint.py) sets its own name and roles line
    ROLES_LINE = ("orchestrator Sonnet medium (claude), superior Opus high (claude), planner and drafter Opus medium "
                  "(claude), reviewer and close Sonnet (claude2)")

    def __init__(self, args):
        self.args = args
        self.no_merge = bool(getattr(args, "no_merge", False))  # worktree mode: no step touches main
        self.tag = worktree_tag(ROOT)
        self.prefix = (getattr(args, "first", "S") or "S")[0]  # S, W or C: which index rows this run takes
        self.titles = {}  # sprint id -> its index row text (the app of a W sprint is named in it)
        self.out = ROOT / "review" / "ultra"
        self.out.mkdir(parents=True, exist_ok=True)
        self.stamp = "S-" + (self.tag + "-" if self.no_merge else "") + datetime.now().strftime("%Y%m%d-%H%M")
        self.logfile = self.out / f"{self.stamp}.md"
        self.calls, self.done, self.lines = 0, [], []
        self.run_cost = 0.0  # list $ of every call in this run
        self.cost = {}  # role -> [minutes, list $] for the current sprint
        self.cur = None
        self.lock = threading.Lock()
        self.drafter = None  # background thread
        self.review = None  # the review started next to the Report: {sn, sha, thread, result}
        self.inspector, self.pending = None, None  # the Inspector thread and its EDIT blocks to apply later

    def log(self, line):
        with self.lock:
            line = f"{datetime.now():%H:%M} {self.cur + ' ' if self.cur else ''}{line}"
            try:
                print(line, flush=True)
            except OSError:
                sys.stdout = open(os.devnull, "w")
            self.lines.append(line)
            with self.logfile.open("a", encoding="utf-8") as f:
                f.write(f"- {line}\n")

    # --- git and progress file ---
    def git(self, *a):
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                              errors="replace").stdout.strip()

    def branch(self):
        return self.git("rev-parse", "--abbrev-ref", "HEAD")

    def rows(self):
        """Sprint index rows of progress.md: [(id, number, status)]."""
        out = self.parse_rows(PROGRESS.read_text(encoding="utf-8"), self.prefix, self.titles)
        if self.no_merge:  # main is not checked out here: its index decides what is Closed; a sprint branch adds its own row
            mine = sprint_id(self.branch())
            own = {r[0]: r for r in out if r[0] == mine}
            main_rows = self.parse_rows(self.main_progress(), self.prefix, self.titles)
            out = [own.pop(r[0], r) for r in main_rows] + list(own.values())
        return out

    def main_progress(self):
        """docs/plan/progress.md as main has it (no-merge mode); Stop when git cannot show it."""
        text = self.git("show", "main:docs/plan/progress.md")
        if "## Sprint index" not in text:
            raise Stop("no-merge mode: cannot read docs/plan/progress.md from main (git show main:...)")
        return text

    @staticmethod
    def parse_rows(text, prefix="S", titles=None):
        """Index rows of one sprint kind (S, W or C) in a progress.md text: [(id, number, status)]."""
        text = text.split("## Sprint index", 1)[1].split("\n## ", 1)[0]
        out = []
        for line in text.splitlines():
            m = re.match(rf"\|\s*\[?((?={prefix}){SPRINT_ID})\]?(?:\([^)]*\))?\s*\|", line)
            if m and line.count("|") > 5:
                cells = re.sub(r"`[^`]*`", "", line).split("|")  # S10b: `GET|PUT` in a title split the row
                out.append((m[1], int(re.search(r"\d+", m[1])[0]), cells[4].strip()))
                if titles is not None:
                    titles[out[-1][0]] = line
        return out

    def next_sprint(self, skip=None):
        """(id, number, status): the first index row not Closed, else the `Next sprint:` line (not planned yet).
        skip(id) True leaves a row out (rows after the run's range, so a parallel W track is not picked)."""
        row = next((r for r in self.rows() if r[2] not in ("Closed", "Deferred") and not (skip and skip(r[0]))), None)
        if row:
            return row
        m = re.search(rf"\*\*Next sprint:\*\*\s*((?={self.prefix}){SPRINT_ID})\b",
                      self.main_progress() if self.no_merge else PROGRESS.read_text(encoding="utf-8"))
        if m and self.status_of(m[1]) == "Closed":  # a stale line restarted a closed sprint in a loop (S09a)
            ahead = sorted((x for x in self.drafted() if x[0] == m[1][0] and self.num(x) > self.num(m[1])
                            and not (skip and skip(x))), key=self.num)
            if not ahead:
                raise Stop(f"progress.md 'Next sprint:' names {m[1]}, which is Closed, and no later sprint has a "
                           f"draft: set it to the next sprint")
            self.log(f"progress.md 'Next sprint:' names {m[1]}, which is Closed: going on with {ahead[0]} (its draft)")
            return ahead[0], self.num(ahead[0])[0], "Not planned"
        return (m[1], self.num(m[1])[0], "Not planned") if m else None

    def status_of(self, sn):
        return next((r[2] for r in self.rows() if r[0] == sn), None)

    def sprint_file(self, sn):
        return next((f"docs/sprints/{f.name}" for f in (ROOT / "docs" / "sprints").glob(f"{sn}-*.md")
                     if sprint_id(f.name) == sn), f"docs/sprints/{sn}-*.md")  # not W8b-2-x.md for W8b

    def on_branch(self, sn):
        """True when the checked-out branch is sn's own (sprint/W8b-2-x is not W8b's)."""
        return sprint_id(self.branch()) == sn and self.branch().startswith("sprint/")

    def branches(self, sn):
        """sn's own local sprint branches (git's `sprint/W8b-*` also lists W8b-2's)."""
        return [x for x in self.git("branch", "--list", "--format=%(refname:short)", f"sprint/{sn}-*").split()
                if sprint_id(x) == sn]

    def sprint_branch(self, sn):
        b = self.branch()
        if self.on_branch(sn):
            return b
        return next(iter(self.branches(sn)), b)

    # --- claude calls ---
    def claude(self, role, prompt, minutes, account=None, model=None, effort=None, resume=None, tools=None,
               persist=True, deny=ALL_PUSH, agent=None, add_dir=None, phase=None):
        """One headless call; waits out plan limits. Returns dict(text, sid, error)."""
        base = role.split("-")[0] if role.split("-")[0] in ROLES else "superior"
        m, e, a = ROLES[base]
        model, effort, account = model or m, effort or e, account or a
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
        if ACCOUNTS[account]:
            env["CLAUDE_CONFIG_DIR"] = ACCOUNTS[account]
        waited = acc_waited = 0
        phase = phase or PHASES.get(role, role)
        self.log(f"{phase} started ({role}: {model} {effort}, {account})")
        while True:
            cmd = [CLAUDE, "-p", "--model", model, "--effort", effort, "--output-format", "json", "--strict-mcp-config"]
            cmd += ["--permission-mode", "dontAsk", "--allowedTools", *tools] if tools else ["--permission-mode", "auto"]
            cmd += ["--disallowedTools", *deny]
            if agent:
                cmd += ["--agent", agent]
            if add_dir:
                cmd += ["--add-dir", add_dir]
            if resume:
                cmd += ["--resume", resume]
            if not persist:
                cmd += ["--no-session-persistence"]
            with self.lock:
                self.calls += 1
                n = self.calls
                raw = self.out / f"{self.stamp}-{n:02d}-{role}.json"
            start = time.time()
            marker = f"[ultrasprint call {self.stamp}-{n:02d}]"  # finds this call's transcript for the live lines
            tail = LiveTail(self, role, phase, account, marker, persist and role.split("-")[0] in LIVE_ROLES)
            p = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 stdin=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
            tail.start()
            try:  # the prompt goes through stdin: briefs and findings can pass the command-line limit
                out, err = p.communicate(f"{prompt}\n\n{marker}", timeout=minutes * 60)
                timed_out = False
            except subprocess.TimeoutExpired:
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
                out, err = p.communicate()
                timed_out = True
            finally:
                tail.stop.set()
            raw.write_text(out + "\n--- stderr ---\n" + err, encoding="utf-8")
            try:
                d = json.loads(out[out.index("{"):])
            except ValueError:
                d = {}
            text = d.get("result") or ""
            sid = d.get("session_id") or resume
            error = "timed out" if timed_out else ("error" if d.get("is_error") or not d else None)
            mins = round((time.time() - start) / 60, 1)
            with self.lock:
                c = self.cost.setdefault(base if base != "superior" else "opus", [0, 0])
                c[0] += mins
                c[1] += d.get("total_cost_usd", 0) or 0
                self.run_cost += d.get("total_cost_usd", 0) or 0
            self.log(f"{phase} done ({role}: {model} {effort}, {account}): {mins} min, {d.get('num_turns')} turns, "
                     f"${d.get('total_cost_usd', 0) or 0:.2f} list (run so far ${self.run_cost:.2f})"
                     f"{', ' + error if error else ''}")
            if error and not timed_out and LIMIT_RE.search(text + err[-2000:]):
                if waited >= LIMIT_MAX_HOURS * 60:
                    raise Stop(f"{account} plan limit did not reset in {LIMIT_MAX_HOURS} h")
                self.log(f"{account} plan limit: waiting {LIMIT_WAIT_MIN} min")
                time.sleep(LIMIT_WAIT_MIN * 60)
                waited += LIMIT_WAIT_MIN
                if sid and persist:  # continue the stopped session, not a new one
                    resume, prompt = sid, "The plan limit has reset. Continue where you stopped."
                continue
            if error and not timed_out and ACCOUNT_RE.search(text + err[-2000:]):
                if acc_waited >= ACCOUNT_MAX_MIN:
                    raise Stop(f"{account} account error did not clear in {ACCOUNT_MAX_MIN} min: {(text or err).strip()[-200:]}")
                self.log(f"{account} account error: waiting {ACCOUNT_WAIT_MIN} min, then the same call again")
                time.sleep(ACCOUNT_WAIT_MIN * 60)
                acc_waited += ACCOUNT_WAIT_MIN
                continue
            return {"text": text, "sid": sid, "error": error and f"{error}: {(text or err).strip()[-400:]}"}

    def area(self, sn):
        """backend (S ids) or the app a W/C sprint wires: --area, else the app named in its index row or sprint file."""
        if getattr(self.args, "area", None):
            return self.args.area
        if sn.startswith("S"):
            return "backend"
        text = (self.titles.get(sn, "") + " " + self.sprint_file(sn)).lower()
        found = [a for a in ("restaurant_app", "customer_app") if a.split("_")[0] in text]
        if len(found) != 1:
            raise Stop(f"{sn}: cannot tell if it is restaurant_app or customer_app from its index row; run with --area")
        return found[0]

    ADAPT_KINDS = {"Phase PLAN for": "plan", "Phase FIX for": "fix", "The fixer (": "afterfix",
                   "The driver checked the runner plan": "planfix"}

    def adapt(self, prompt, sn):
        """The prompt as written for backend sprints, changed for an app area and for no-merge mode. Each change
        names the prompt it belongs to; a prompt of that kind that lacks the text means the template drifted: Stop."""
        area = self.area(sn)
        pairs = []  # (kind of prompt that must contain old, old, new)
        if area != "backend":
            pairs += [("plan", "then `pint-changed` and `php vendor/bin/phpstan analyse` (cwd backend; the checks run in "
                       "Windows cmd, so never a bash `$(...)` list).",
                       f"then `flutter analyze` (cwd {area}). The Plan's tests are `flutter test <files>` (cwd {area}); "
                       f"no Pint, no PHPStan, no test database."),
                      ("plan", "check the test database, create", "create"),
                      ("fix", "Do not run those tests, Pint or PHPStan again", "Do not run flutter test or flutter analyze again"),
                      ("fix", "lint and analyse)", "`flutter analyze`)"),
                      ("afterfix", "test, Pint and PHPStan results", "flutter test and flutter analyze results"),
                      (("fix", "opusfix"), "`gh workflow run <workflow>", f"`gh workflow run {AREAS[area]['workflow']}"),
                      ("opusfix", "Run the Plan's filtered tests, `pint-changed` (vendor/bin/pint --test on the changed PHP files) "
                       "and `php vendor/bin/phpstan analyse` (cwd backend) once at the end.",
                       f"Run the Plan's filtered `flutter test <files>` and `flutter analyze` (cwd {area}) once at the end."),
                      ("planfix", "(write lint as `pint-changed` and `php vendor/bin/phpstan analyse`, cwd backend)",
                       f"(write lint as `flutter analyze`, cwd {area})")]
        if self.no_merge:
            pairs += [("plan", "Commit on main with [skip ci], no push.",
                       "Commit on the sprint branch (create it in step 2 first) with [skip ci], no push; never touch main."),
                      ("plan", "create and check out `sprint/{sn}-<short-name>` from main,".replace("{sn}", sn),
                       f"create `sprint/{sn}-<short-name>` with `git switch -c sprint/{sn}-<short-name> main` (main is "
                       f"checked out in another folder: never check it out),")]
        kind = next((k for start, k in self.ADAPT_KINDS.items() if prompt.startswith(start)), None)
        if kind == "fix" and "done by you, the superior" in prompt:
            kind = "opusfix"  # OPUS_FIX_PROMPT starts like FIX_PROMPT but has its own check line
        for need, old, new in pairs:
            if old not in prompt:
                if kind in (need if isinstance(need, tuple) else (need,)):
                    raise Stop(f"{sn}: the {kind} prompt no longer contains {old[:60]!r}; update Run.adapt")
                continue
            prompt = prompt.replace(old, new)
        return prompt

    def rules(self):
        text = ULTRA_RULES.format(worker=self.worker, label=WORKER_LABELS[self.worker])
        if self.no_merge and self.cur:
            area = self.area(self.cur)
            checks = "Checks: tests, Pint, PHPStan." if area == "backend" else "Checks: flutter analyze and flutter test."
            text += "\n" + NOMERGE_RULES.format(area=area, cwd=AREAS[area]["cwd"], workflow=AREAS[area]["workflow"],
                                                 checks=checks)
        return text

    def orchestrate(self, prompt, phase, resume=None, model=None, effort=None):
        if self.cur and (self.no_merge or self.prefix != "S"):
            prompt = self.adapt(prompt, self.cur)
        return self.claude("orchestrator", f"{prompt}\n\n{self.rules()}", PHASE_MINUTES, resume=resume,
                           deny=MAIN_PUSH, phase=phase, model=model, effort=effort)

    def opus(self, role, prompt, tools=READ_TOOLS, deny=ALL_PUSH, add_dir=None, effort=None):
        for attempt in (1, 2):
            r = self.claude(role, prompt, OPUS_MINUTES, tools=tools, persist=False, deny=deny, add_dir=add_dir,
                            effort=effort)
            found = VERDICT_RE.findall(r["text"])
            if not r["error"] and found:
                break
            self.log(f"superior {role} gave no verdict ({r['error'] or 'no VERDICT line'})"
                     + ("; asking once more" if attempt == 1 else ""))
        else:
            raise Stop(f"superior {role} gave no verdict twice; see {self.out}")
        verdict, note = found[-1]
        self.log(f"superior {role}: {verdict} {note}".rstrip())
        return verdict, note.strip(), r["text"]

    # --- tools the driver runs (0 tokens) ---
    def runner(self, plan, start_at=None, resume=False):
        """tools/sprint_runner.py; its task lines go to the log. Returns the exit code. resume: skip the tasks an
        earlier, stopped run of this plan already passed (the runner's progress file)."""
        cmd = [sys.executable, str(ROOT / "tools" / "sprint_runner.py"), str(plan)] + (["--from", start_at] if start_at else [])
        cmd += ["--resume"] if resume else []
        self.log(f"{'Fix build' if '-fix' in plan.name else 'Build'} started (runner, worker {self.worker}): "
                 f"{plan.name}{' --from ' + start_at if start_at else ''}")
        env = {**os.environ, "TEMP": str(TEMP), "TMP": str(TEMP)} if self.no_merge else None  # own temp folder
        p = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace", env=env)
        deadline = time.time() + RUNNER_HOURS * 3600
        for line in p.stdout:
            if line.strip():
                self.log(f"  {line.strip()[:200]}")
            if time.time() > deadline:
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
                self.log(f"runner killed after {RUNNER_HOURS} h")
                break
        code = p.wait()
        self.log(f"{'Fix build' if '-fix' in plan.name else 'Build'} done (runner): exit {code}"
                 f"{' (stopped at a task)' if code else ''}")
        report = json.loads(plan.read_text(encoding="utf-8"))["sprint"]
        result = TEMP / f"{report}-runner.json"
        stopped = json.loads(result.read_text(encoding="utf-8")).get("stopped_at") if code and result.exists() else None
        tasks = json.loads(result.read_text(encoding="utf-8")).get("tasks", []) if stopped else []
        nxt = self.fallback()
        if stopped and nxt and any("cannot run now" in " ".join(t.get("reasons", [])) for t in tasks):
            self.log(f"worker fallback: {self.worker} -> {nxt} (the worker tool cannot run now)")
            self.worker = nxt
            self.set_worker(plan)
            return self.runner(plan, stopped.split()[0])
        return code

    def watch_ci(self, branch):
        """Wait for every CI run on the branch's last commit (gh); return a short result text."""
        sha = self.git("rev-parse", branch)
        self.log(f"CI wait started (driver, gh): {branch} at {sha[:7]}")
        runs = []
        for attempt in range(12):  # a dispatched run can take a few seconds to show up
            out = subprocess.run(["gh", "run", "list", "--branch", branch, "--limit", "10", "--json",
                                  "databaseId,headSha,workflowName,status,conclusion"], cwd=ROOT,
                                 capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
            try:
                listed = json.loads(out or "[]")
            except ValueError:
                listed = []
            runs = [r for r in listed if r["headSha"] == sha]
            if runs:
                break
            if attempt == 0:  # S07: a docs-only commit after green CI gets no run (README "CI budget")
                reuse = self.docs_only_green(listed, sha)
                if reuse:
                    self.log(f"CI wait done: green (only docs changed since {reuse})")
                    return True, f"commit {sha[:7]}: only docs changed since {reuse}, whose CI run was green"
            time.sleep(15)
        if not runs:
            return False, f"No CI run found for {branch} at {sha[:7]}."
        lines, ok = [], True
        for r in runs:
            try:
                p = subprocess.run(["gh", "run", "watch", str(r["databaseId"]), "--exit-status", "--interval", "30"],
                                   cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   timeout=CI_MINUTES * 60)
                good = p.returncode == 0
            except subprocess.TimeoutExpired:
                good = False
            ok &= good
            line = f"{r['workflowName']} run {r['databaseId']}: {'success' if good else 'FAILED or timed out'}"
            if not good:
                log = subprocess.run(["gh", "run", "view", str(r["databaseId"]), "--log-failed"], cwd=ROOT,
                                     capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
                line += "\n" + "\n".join(log.strip().splitlines()[-60:])
            lines.append(line)
        text = f"commit {sha[:7]}\n" + "\n".join(lines)
        self.log(f"CI wait done: {'green' if ok else 'FAILED'} ({len(runs)} runs)")
        return ok, text

    def docs_only_green(self, listed, sha):
        """The short sha of the newest commit whose CI runs all succeeded and after which only docs (docs/, *.md) changed."""
        for run_sha in dict.fromkeys(r["headSha"] for r in listed):  # newest first, as gh lists them
            runs = [r for r in listed if r["headSha"] == run_sha]
            if not all(r["status"] == "completed" and r["conclusion"] == "success" for r in runs):
                continue
            if subprocess.run(["git", "merge-base", "--is-ancestor", run_sha, sha], cwd=ROOT).returncode == 0:
                changed = self.git("diff", "--name-only", run_sha, sha, "--", ".", ":(exclude)docs",
                                   ":(exclude,glob)**/*.md")  # S07: backend/AGENTS.md is a doc too
                return None if changed else run_sha[:7]
        return None

    # --- drafter (background, $20) ---
    def start_drafter(self, sn, branch):
        if self.args.no_draft or (self.drafter and self.drafter.is_alive()):
            return
        for folder in sorted(DRAFTS.glob("draft-S*")):  # S08b: the S10 draft was written but never built
            if (folder / "notes.md").exists() and not any(re.match(r"S\d+[a-z]?-[a-z0-9]", f.name)
                                                          for f in folder.glob("S*.md")):
                self.build_draft(folder)
        ahead = sorted((x for x in self.drafted() if self.num(x) > self.num(sn)), key=self.num)
        skip = bool(ahead)  # user decision 2026-10-22: one draft ahead only (S13b, S13c drafted early were wasted)
        if skip:
            self.log(f"drafter skipped: {ahead[0]} (the next sprint) has its draft already")
        stale = self.stale_draft(sn)
        if skip and not stale:
            return

        def work():
            try:
                if stale:  # S12a: the S12 draft was pre-checked on an old main and named S11c, never built
                    self.log(f"draft pre-check of {stale[0]} is older than main: checking it again")
                    self.precheck(stale[0], sn, stale[1])
                if not skip:
                    self.draft(sn, branch)
            except Exception as e:  # the drafter must never stop the loop
                self.log(f"drafter failed: {e!r}")
        self.drafter = threading.Thread(target=work, daemon=True)
        self.drafter.start()

    def draft(self, sn, branch):
        kw = dict(tools=DRAFT_TOOLS, agent="drafter", add_dir=str(DRAFTS))
        have = self.drafted()
        started = time.time()
        r = self.claude("drafter", DRAFT_PROMPT.format(sn=sn, sprint_file=self.sprint_file(sn), branch=branch,
                                                       drafts=DRAFTS, root=ROOT, have=", ".join(have) or "none"),
                        DRAFT_MINUTES, **kw)
        m = CONFIRM_RE.findall(r["text"])
        if not r["error"] and not m:  # S09b: the drafter drafted on without stopping; its confirm.md names it
            m = self.fresh_confirm(started)
            if m:
                self.log(f"drafter: no CONFIRM line in the reply; using {m[-1][0]} from its confirm.md")
        if r["error"] or not m:  # 2026-10-23: ask once more before the draft is lost
            self.log(f"drafter: no CONFIRM line ({r['error'] or 'none'}); asking once more")
            again = ("Your reply had no `CONFIRM? <SPRINT> <slice>` line. Do step 0 now for the one sprint right after "
                     f"{sn}: write its confirm.md and reply with that line, then stop.")
            r = self.claude("drafter", again, DRAFT_MINUTES, resume=r["sid"], **kw) if r["sid"] else self.claude(
                "drafter", DRAFT_PROMPT.format(sn=sn, sprint_file=self.sprint_file(sn), branch=branch, drafts=DRAFTS,
                                               root=ROOT, have=", ".join(have) or "none"), DRAFT_MINUTES, **kw)
            m = CONFIRM_RE.findall(r["text"]) or (self.fresh_confirm(started) if not r["error"] else [])
            if r["error"] or not m:
                self.log(f"drafter: no CONFIRM line twice ({r['error'] or 'none'}); draft skipped")
                return
        nxt, slice_ = m[-1]
        if nxt in have:  # user decision 2026-10-22: never draft past the next sprint
            self.log(f"drafter: CONFIRM? {nxt} -> it has a draft already ({have[nxt]}); draft skipped")
            return
        confirm = DRAFTS / f"draft-{nxt}" / "confirm.md"
        text = confirm.read_text(encoding="utf-8") if confirm.exists() else "(no confirm.md)"
        known = {row[0]: row[2] for row in self.rows()}
        blocked = re.search(r"Blocked:\s*yes", text, re.I)
        if self.num(nxt) >= self.num(sn) and nxt != sn and known.get(nxt) not in ("Closed", "Deferred") and not blocked:
            answer = f"CONFIRMED {nxt}"
        else:  # the superior decides an unexpected or blocked slice
            verdict, note, _ = self.opus("draft-confirm", DRAFT_CONFIRM_PROMPT.format(sprint=nxt, sn=sn, confirm=text))
            answer = f"CONFIRMED {nxt}" if verdict == "APPROVE" else note.split()[0] if verdict == "FIX" else "STOP"
            if verdict == "FIX":
                answer = f"{note} (do step 0 again for it)"
        self.log(f"drafter: CONFIRM? {nxt} {slice_[:80]} -> {answer}")
        r = self.claude("drafter", answer, DRAFT_MINUTES * 2, resume=r["sid"], **kw)
        reply = (r["text"] or r["error"] or "-").strip().splitlines() or ["-"]
        self.log(f"drafter done: {reply[0][:150]}")
        if "CONFIRMED" not in answer:
            return
        folder = DRAFTS / f"draft-{self.draft_name(nxt)}"
        problems = self.draft_problems(nxt, folder, self.build_draft(folder))
        if problems and r["sid"]:  # 2026-10-23: one fix round, so a paid Opus draft is not lost
            self.log(f"draft {nxt} incomplete: {'; '.join(problems)}; the drafter fixes it")
            r = self.claude("drafter", f"The driver checked your {nxt} draft in {folder} and found: "
                                       f"{'; '.join(problems)}. Fix each one with Write or Edit inside {folder} (the "
                                       f"Build: line in notes.md, the sprint file, every brief), and draft nothing else. "
                                       f"End with: DONE {nxt}", DRAFT_MINUTES, resume=r["sid"], **kw)
            folder = DRAFTS / f"draft-{self.draft_name(nxt)}"
            problems = self.draft_problems(nxt, folder, self.build_draft(folder))
        if problems:
            self.log(f"draft {nxt} still incomplete: {'; '.join(problems)}; no precheck.md, so Opus plans {nxt}")
            return
        # Opus drafted it: no pre-check call (user decision 2026-10-22)
        (folder / "precheck.md").write_text(f"Base: {self.git('rev-parse', '--short', 'main')}\nSprint: {nxt}\n"
                                            f"Verdict: APPROVE\nFixes: none (drafted by Opus)\n", encoding="utf-8")
        self.log(f"draft {nxt} ready in {folder}")

    @staticmethod
    def fresh_confirm(since):
        """CONFIRM_RE matches in the confirm.md files written since `since` (newest last), or []."""
        files = sorted((f for f in DRAFTS.glob("draft-*/confirm.md") if f.stat().st_mtime >= since),
                       key=lambda f: f.stat().st_mtime)
        return [x for f in files for x in CONFIRM_RE.findall(f.read_text(encoding="utf-8"))][-1:]

    def precheck(self, sprint, sn, folder):
        """Opus checks the finished draft while the build runs (user decision 2026-10-22), so the next PLAN phase
        only checks the delta. Writes precheck.md in the draft folder; a missing file means a full check."""
        base = self.git("rev-parse", "--short", "main")
        try:
            verdict, note, _ = self.opus("superior-precheck", PRECHECK_PROMPT.format(
                root=ROOT, sprint=sprint, folder=folder, sn=sn, base=base), add_dir=str(DRAFTS), effort=PLANNER[1])
        except Stop as e:
            self.log(f"draft pre-check failed: {e}; the next plan check is a full one")
            return
        if verdict == "STOP":
            self.log(f"draft pre-check STOP: {note}; the next plan check is a full one")
            return
        (folder / "precheck.md").write_text(f"Base: {base}\nSprint: {sprint}\nVerdict: {verdict}\n"
                                            f"Fixes: {note or 'none'}\n", encoding="utf-8")

    @staticmethod
    def draft_problems(sprint, folder, built):
        """What a draft lacks before the next plan can copy it ([] = ready). `built` is build_draft's problem list."""
        if not folder.is_dir():
            return [f"no folder {folder.name}"]
        problems = list(built)
        if not list(folder.glob(f"{sprint}-*.md")):
            problems.append(f"no sprint file {sprint}-<short-name>.md")
        briefs = sorted(folder.glob(f"brief-{sprint}-T*.md"))
        if not briefs:
            problems.append(f"no briefs brief-{sprint}-T<n>.md")
        for b in briefs:
            text = b.read_text(encoding="utf-8", errors="replace")
            if len(text.encode("utf-8")) > 24000:
                problems.append(f"{b.name} is over 24,000 bytes")
            if "WHERE" not in text:
                problems.append(f"{b.name} has no WHERE: lines")
            if "Allowed files" not in text:
                problems.append(f"{b.name} has no Allowed files")
        return problems

    def build_draft(self, folder):
        """Run the draft's `Build:` command (0 tokens): it writes the briefs and sprint files and prints their sizes.
        Returns the problems found ([] when it built cleanly)."""
        notes = folder / "notes.md"
        m = re.search(r"^Build:\s*(.+)$", notes.read_text(encoding="utf-8"), re.M) if notes.exists() else None
        if not m:
            self.log(f"draft build: no `Build:` line in {notes}")
            return ["notes.md has no `Build: <command>` line"]
        cmd = re.sub(r"\s{2,}\(.*$", "", m[1]).strip().strip("`")  # drop a note after the command ("   (WARNING ...)")
        git_bin = "C:/Program Files/Git/usr/bin"  # build scripts call grep and git
        env = {**os.environ, "PATH": git_bin + os.pathsep + os.environ.get("PATH", "")}
        try:
            p = subprocess.run(cmd, cwd=ROOT, shell=True, env=env, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=600)
            out = (p.stdout + p.stderr).strip().splitlines()
            bad = [x for x in out if "PROBLEM" in x or "Traceback" in x or "Error" in x]
            self.log(f"draft build: exit {p.returncode}, {len(out)} lines" + (f"; {len(bad)} problems: {bad[0][:120]}"
                                                                              if bad else ""))
            return ([f"the Build: command exited {p.returncode}"] if p.returncode else []) + [x[:200] for x in bad[:5]]
        except (OSError, subprocess.TimeoutExpired) as e:
            self.log(f"draft build failed: {e!r}")
            return [f"the Build: command failed: {e!r}"]

    @staticmethod
    def draft_name(sn):
        """The draft folder name of sn: draft-S13a when the drafter wrote one part only (2026-10-22), else draft-S13."""
        return sn if (DRAFTS / f"draft-{sn}").is_dir() else re.sub(r"[a-z]$", "", sn)

    def prechecked(self, sn):
        """{base, text} of the draft pre-check for sn, or None (no pre-check, or it was for another sprint)."""
        f = DRAFTS / f"draft-{self.draft_name(sn)}" / "precheck.md"
        text = f.read_text(encoding="utf-8") if f.exists() else ""
        m = re.search(r"^Base: (\S+)$", text, re.M)
        if not m or not re.search(rf"^Sprint: {sn}$", text, re.M):
            return None
        return {"base": m[1], "text": text.strip()}

    def stale_draft(self, sn):
        """(sprint id, folder) of the nearest drafted sprint after sn whose pre-check is missing or older than main."""
        later = sorted((x for x in self.drafted() if self.num(x) > self.num(sn)), key=self.num)
        if not later:
            return None
        nxt = later[0]
        pre = self.prechecked(nxt)
        main = self.git("rev-parse", "--short", "main")
        if pre and main.startswith(pre["base"]) or pre and pre["base"].startswith(main):
            return None
        return nxt, Path(self.drafted()[nxt])

    def drafted(self):
        """{sprint id: draft folder} for every open sprint that already has a draft sprint file in DRAFTS."""
        closed = {row[0] for row in self.rows() if row[2] == "Closed"}
        have = {}
        for f in sorted(DRAFTS.glob("draft-*/*.md")):
            m = re.match(rf"({SPRINT_ID})-[a-z0-9]", f.name)
            if m and m[1] not in closed:
                have.setdefault(m[1], str(f.parent))
        return have

    @staticmethod
    def num(sn):
        """Sort key (number, part): S09 (9, ''), W8b (8, 'b'), W8b-2 (8, 'b-002'), between W8b and W8c."""
        m = re.match(r"[SWC](\d+)([a-z]?)(?:-(\d+))?", sn)
        return (int(m[1]), m[2] + (f"-{int(m[3]):03d}" if m[2] and m[3] else "")) if m else (0, "")

    # --- inspector ---
    def inspect(self, sn, first_line, first_call, d):
        apply = not self.args.inspect_report and not self.no_merge  # no-merge mode: report only
        try:
            calls = " ".join(str(f) for n in range(first_call + 1, self.calls + 1)
                             for f in self.out.glob(f"{self.stamp}-{n:02d}-*.json")) or "(none)"
            earlier = " ".join(str(self.out / f"{self.stamp}-inspect-{e['sn']}.md") for e in self.done[:-1]
                               if e.get("inspect")) or "(none)"
            prompt = INSPECT_PROMPT.format(
                root=ROOT, sn=sn, mins=d["min"], fixes=d["fixes"], recoveries=d["recoveries"], worker=d["worker"],
                earlier=earlier, log="\n".join(self.lines[first_line:])[-12000:], sprint_file=self.sprint_file(sn),
                temp=TEMP, calls=calls,
                mode_rule="APPLY MODE: after the report you write the fixes as EDIT blocks; the driver applies them."
                if apply else "REPORT ONLY: change nothing (write `applied 0`).",
                apply_rule=INSPECT_APPLY_RULES.format(files=", ".join(INSPECT_FILES), sn=sn) if apply else "")
        except Exception as e:  # the Inspector must never stop the loop
            self.log(f"Inspector {sn} failed: {e!r}")
            return

        def work():
            try:
                r = self.claude("inspect", prompt, INSPECT_MINUTES, tools=READ_TOOLS, persist=False)
                found = VERDICT_RE.findall(r["text"])
                f = self.out / f"{self.stamp}-inspect-{sn}.md"
                f.write_text(r["text"] + "\n", encoding="utf-8")
                d["inspect"] = found[-1][1].strip() if found and found[-1][0] == "REPORT" else (r["error"] or "no verdict")
                self.log(f"Inspector {sn}: {d['inspect']} ({f.name})")
                if apply:
                    self.pending = (sn, r["text"])
            except Exception as e:
                self.log(f"Inspector {sn} failed: {e!r}")
        self.inspector = threading.Thread(target=work, daemon=True)  # runs next to the next sprint's planning
        self.inspector.start()

    def apply_pending(self, wait=False):
        """Apply the Inspector's EDIT blocks once it is done, at a point where main is checked out and clean."""
        if self.inspector and wait:
            self.inspector.join(INSPECT_MINUTES * 2 * 60)
        if self.inspector and self.inspector.is_alive():
            return
        if self.pending:
            sn, text = self.pending
            self.pending = None
            self.apply_edits(sn, text)

    @staticmethod
    def after_failed(sn):
        """True when an after-build check of the runner failed (the Report then fixes code)."""
        result = TEMP / f"{sn}-runner.json"
        after = json.loads(result.read_text(encoding="utf-8")).get("after", []) if result.exists() else []
        return any(not a.get("ok") for a in after)

    def start_review(self, sn, branch):
        """The Sonnet review of the build, in the background while the orchestrator writes the Report."""
        if self.after_failed(sn):  # S10b: the Report fixes a red check, so the early review is wasted
            self.log("an after-build check failed: the review waits for the Report")
            return
        review = {"sn": sn, "sha": self.git("rev-parse", branch), "result": None}

        def work():
            review["result"] = self.run_review(sn, branch)
        review["thread"] = threading.Thread(target=work, daemon=True)
        review["thread"].start()
        self.review = review
        self.log("review started next to the Report")

    def run_review(self, sn, branch):
        return self.claude("review", REVIEW_PROMPT.format(sn=sn, sprint_file=self.sprint_file(sn), branch=branch,
                                                          runner_md=TEMP / f"{sn}-runner.md"),
                           REVIEW_MINUTES, tools=READ_TOOLS, persist=False, agent="reviewer")

    def take_review(self, sn, branch):
        """The early review if it covers the code as it is now (the Report changes only docs or goldens), else a fresh one."""
        rv, self.review = self.review, None
        if rv and rv["sn"] == sn:
            rv["thread"].join(REVIEW_MINUTES * 60)
            moved = self.git("diff", "--name-only", rv["sha"], branch, "--", ".", *NOT_REVIEWED)
            if rv["result"] and not rv["result"]["error"] and not moved:
                self.log("using the review that ran next to the Report")
                return rv["result"]
            self.log("code changed after the early review" if moved else "the early review failed: reviewing again")
        return self.run_review(sn, branch)

    def apply_edits(self, sn, text):
        """Apply the Inspector's good EDIT blocks to the rule files in one commit on main; a bad block is skipped
        (W8c: one stale OLD used to drop every fix)."""
        blocks = EDIT_RE.findall(text.replace("\r\n", "\n"))
        if not blocks or self.no_merge:
            return
        bad, new = [], {}
        if self.branch() != "main":
            bad.append(f"branch {self.branch()}")
        if self.git("status", "--porcelain", "--untracked-files=no"):
            bad.append("the tree is not clean")
        if bad:
            self.log(f"Inspector {sn} edits rejected: {', '.join(bad)}")
            return
        for path, old, rep in blocks:
            path = path.replace("\\", "/")
            if path not in INSPECT_FILES:
                bad.append(f"{path} is not a rule file")
                continue
            raw = new.get(path) or (ROOT / path).read_bytes().decode("utf-8")
            crlf = "\r\n" in raw
            body = raw.replace("\r\n", "\n")
            if MARKER_RE.search(old) or MARKER_RE.search(rep):
                bad.append(f"{path}: a block holds EDIT markers")
                continue
            if body.count(old) != 1:
                bad.append(f"{path}: OLD text found {body.count(old)} times")
                continue
            body = body.replace(old, rep)
            new[path] = body.replace("\n", "\r\n") if crlf else body
        for p, cap in RULE_CAPS.items():
            n = len(re.findall(r"(?m)^\d+\. ", new[p])) if p in new else 0
            if n > cap:
                bad.append(f"{p} would have {n} rules (cap {cap}): its edits skipped")
                del new[p]
        if bad:
            self.log(f"Inspector {sn} edits skipped: {', '.join(bad)}")
        if not new:
            return
        for p, body in new.items():
            (ROOT / p).write_bytes(body.encode("utf-8"))
        self.git("add", "--", *new)
        self.git("commit", "-m", f"inspector: rule fixes in {len(new)} files ({sn}) [skip ci]", "-m", "Files: " + ", ".join(new))
        self.log(f"Inspector {sn} applied: {self.git('log', '-1', '--format=%h %s')}")

    # --- checks and report ---
    def preflight(self):
        for drive in ("C:/", "D:/"):
            if Path(drive).exists() and shutil.disk_usage(drive).free < sprint_runner.MIN_FREE_GB * 2**30:
                raise Stop(f"pre-flight: {drive} has under {sprint_runner.MIN_FREE_GB} GB free")
        kind = sprint_runner.WORKERS[self.worker]["kind"]
        if kind == "qoder" and not sprint_runner.QODER.exists():
            raise Stop(f"pre-flight: {sprint_runner.QODER} is missing (use WORKER:OPENCODE or WORKER:HAIKU)")
        if kind == "opencode" and not shutil.which("opencode"):
            raise Stop("pre-flight: opencode is not on PATH (use WORKER:QODER or WORKER:HAIKU)")
        for account in ACCOUNTS:  # `claude auth status` costs no tokens
            env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
            if ACCOUNTS[account]:
                env["CLAUDE_CONFIG_DIR"] = ACCOUNTS[account]
            out = subprocess.run([CLAUDE, "auth", "status"], env=env, capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=60).stdout
            if '"loggedIn": true' not in out:
                raise Stop(f"pre-flight: account {account} is not logged in")
        if subprocess.run(["gh", "auth", "status"], capture_output=True).returncode != 0:
            raise Stop("pre-flight: gh is not logged in (the driver watches CI with it)")
        b = self.branch()
        if self.no_merge:
            if b == "main":
                raise Stop(f"pre-flight: {ROOT} is on main; a no-merge worktree runs on its own branch (never main)")
        elif b != "main" and not b.startswith(f"sprint/{self.prefix}"):
            raise Stop(f"pre-flight: {ROOT} is on {b}, expected main or a sprint/* branch")
        if self.git("status", "--short", "--untracked-files=no"):
            raise Stop("pre-flight: the worktree has uncommitted changes; commit or stash them first")
        self.log("pre-flight: OK")

    def runner_stats(self, sn):
        """(task minutes text, first-pass FAILs) from the runner's JSON."""
        f = TEMP / f"{sn}-runner.json"
        if not f.exists():
            return "-", "-"
        tasks = json.loads(f.read_text(encoding="utf-8")).get("tasks", [])
        mins = ", ".join(f"{t['task']} {t['minutes']}" for t in tasks if t.get("ok"))
        first = [t for t in tasks if t["attempt"] == 1]
        return mins or "-", f"{sum(not t['ok'] for t in first)}/{len(first)}"

    def covers(self, sn):
        f = ROOT / self.sprint_file(sn)
        m = re.search(r"Covers:\**\s*(.+)", f.read_text(encoding="utf-8")) if f.exists() else None
        return m[1].strip() if m else "(no Covers line)"

    def report(self):
        nxt = self.next_sprint()
        lines = [f"# {self.NAME} report {self.stamp} (WORKER:{self.args.worker.upper()} {self.args.first}-{self.args.last})", "",
                 "| Sprint | Covers | Worker | Min | Tasks (min) | First-pass FAIL | Findings | Fix notes | Recoveries | Opus min | List $ by role |",
                 "|---|---|---|---|---|---|---|---|---|---|---|"]
        lines += [f"| {d['sn']} | {d['covers']} | {d['worker']} | {d['min']} | {d['tasks']} | {d['first']} | {d['findings']} | "
                  f"{d['fixes']} | {d['recoveries']} | {d['opus']} | {d['cost']} |" for d in self.done] or ["| - | no sprint closed |"]
        lines += [f"- {d['sn']} Inspector: {d['inspect']} ({self.stamp}-inspect-{d['sn']}.md)" for d in self.done if d.get("inspect")]
        total = sum(d["min"] for d in self.done)
        lines += ["", f"Total: {len(self.done)} sprints, {total} min, ${self.run_cost:.2f} list for every call of the "
                      f"run (the rows above miss a drafter or Inspector that ended after their close). "
                      f"Next open sprint: {nxt[0] if nxt else 'none'}.",
                  (f"No-merge mode: nothing was merged. Ready to merge: "
                   f"{', '.join(d['sn'] for d in self.done if d.get('ready')) or 'none'}."
                   if self.no_merge else "main is NOT pushed: check it, then `git push origin main`."),
                  f"Log: {self.logfile}"]
        text = "\n".join(lines)
        (self.out / f"{self.stamp}-report.md").write_text(text + "\n", encoding="utf-8")
        return text

    # --- one sprint ---
    def sprint(self, row):
        sn = base = row[0]
        self.worker = self.args.worker
        fixes = recoveries = rebuilds = plan_fixes = 0
        self.step_ins = 0
        plan_note, plan_final, where_asked, lint_asked = None, False, False, False
        findings = "-"
        self.cost = {}
        first_line, first_call = len(self.lines), self.calls
        start = time.time()
        plan = TEMP / f"eatspot-oc-{sn}-plan.json"
        findings_file = TEMP / f"eatspot-oc-{sn}-findings.md"
        def save(**kw):  # the phase and the counters as they are now (read when called)
            self.save_state(sn, sid=sid, fixes=fixes, recoveries=recoveries, rebuilds=rebuilds, plan_fixes=plan_fixes,
                            plan_final=plan_final, plan_note=plan_note, findings=findings, step_ins=self.step_ins,
                            worker=self.worker, **kw)

        planned = row[2] in ("Not planned", "Planned") and not self.branches(sn)
        st = self.load_state(sn)
        sid = st.get("sid") if st else None
        if self.no_merge and st and st.get("state") == "APPROVED":  # approved earlier, not merged yet
            self.ready_to_merge(sn, self.sprint_branch(sn), first_line, first_call, start, 0, 0, st.get("findings", "-"),
                                again=True)
            return
        if st and self.on_branch(sn):  # a stopped run: go on from the saved phase, no model call
            fixes, recoveries, rebuilds, plan_fixes = st["fixes"], st["recoveries"], st["rebuilds"], st["plan_fixes"]
            plan_final, plan_note, findings = st["plan_final"] or st.get("approved", False), st["plan_note"], st["findings"]
            self.step_ins, self.worker = st["step_ins"], st["worker"]
            self.log(f"resuming {sn} from its state file: {st['state']} (saved {st.get('saved')})")
            branch = self.sprint_branch(sn)
            if st["state"] == "PLANNED" and st.get("approved"):
                self.start_drafter(sn, branch)  # skips a sprint that has its draft already
                code = st.get("built")
                if code is None:
                    code = self.runner(plan, resume=True)
                    save(state="PLANNED", approved=True, built=code)
                if code == 0:
                    self.start_review(sn, branch)
                r = self.orchestrate(AFTER_BUILD_PROMPT.format(sn=sn, branch=branch, temp=TEMP, code=code), "Report")
            elif st["state"] == "FIX" and st.get("fix_built") is not None:
                r = self.orchestrate(AFTER_FIX_PROMPT.format(sn=sn, temp=TEMP, code=st["fix_built"], worker=self.worker),
                                     "Fix check and push", resume=sid)
            else:  # the loop below does the saved phase again (plan check, review, fix build, CI wait)
                r = {"text": f"ULTRA: {st['state']} {sn} {st.get('extra', '')}".rstrip(), "sid": sid, "error": None}
        elif planned and (self.branch() == "main" or self.no_merge):  # no sprint branch yet (a split part has a Planned row only)
            draft = self.draft_name(sn)
            pre = self.prechecked(sn)  # a checked draft: Sonnet copies it; none: Opus medium plans (2026-10-22)
            r = self.orchestrate(PLAN_PROMPT.format(sn=sn, drafts=DRAFTS, temp=TEMP, worker=self.worker, draft=draft,
                                                    precheck=PLAN_PRECHECKED.format(drafts=DRAFTS, draft=draft)
                                                    if pre else ""), "Planning", None, *((None, None) if pre else PLANNER))
        else:  # stopped before any state file: the orchestrator finds the phase from the sprint file and git
            r = self.orchestrate(CONTINUE_PROMPT.format(sn=sn, status=row[2], branch=self.branch(), temp=TEMP, note=""),
                                 "Continue")
        sid = r["sid"] or sid
        while True:
            found = ULTRA_RE.findall(r["text"])
            state, xn, extra = found[-1] if found else (None, sn, "")
            if xn == base and sn != base:  # a split part: the orchestrator may still name the slice (S08 for S08a)
                xn = sn
            problem = None
            branch = self.sprint_branch(sn)
            if r["error"]:
                problem = f"orchestrator session {r['error']}"
            elif not state:
                problem = "the orchestrator ended without an ULTRA status line"
            elif xn != sn and self.num(xn)[0] == self.num(base)[0] and self.num(sn)[1] == "":
                self.log(f"{base} is split: this run does {xn} (at most 8 tasks per sprint)")
                sn = self.cur = xn
                plan = TEMP / f"eatspot-oc-{sn}-plan.json"
                findings_file = TEMP / f"eatspot-oc-{sn}-findings.md"
                continue
            elif xn != sn:
                problem = f"status line names {xn}, expected {sn}"
            elif (part := re.match(rf"sprint/({re.escape(sn)}[a-z])-", self.branch())) and self.num(sn)[1] == "":
                self.log(f"{sn} is split: the branch is {self.branch()}, so this run does {part[1]}")
                sn = self.cur = part[1]
                plan = TEMP / f"eatspot-oc-{sn}-plan.json"
                findings_file = TEMP / f"eatspot-oc-{sn}-findings.md"
                if not plan.exists() and (TEMP / f"eatspot-oc-{base}-plan.json").exists():
                    problem = f"the runner plan is named for {base}, not {sn}: rename the briefs and the plan to {sn}"
                else:
                    continue
            elif state in ("PLANNED", "BUILD", "REVIEW", "FIX", "READY") and not self.on_branch(sn):
                problem = f"{state} {sn} but the branch is {self.branch()}"
            elif state == "PLANNED":
                if not plan.exists():
                    problem = f"PLANNED but {plan} is missing"
                else:
                    save(state="PLANNED", approved=plan_final, built=None)
                    problems = [] if plan_final or lint_asked else self.plan_problems(plan, self.worker)
                    if problems:  # 0 tokens; one Sonnet round before the Opus check
                        lint_asked = True
                        self.log(f"runner plan problems: {'; '.join(problems)}")
                        r = self.orchestrate(f"The driver checked the runner plan and briefs: " + "; ".join(problems)
                                             + f". Fix each one (write lint as `pint-changed` and "
                                             f"`php vendor/bin/phpstan analyse`, cwd backend), commit, and end with: "
                                             f"ULTRA: PLANNED {sn}", "Plan fix", resume=sid)
                        sid = r["sid"] or sid
                        continue
                    missing = [] if plan_final or where_asked else self.briefs_without_where(plan)
                    if missing:  # 0 tokens; one Sonnet round to restore them before the Opus check
                        where_asked = True
                        self.log(f"briefs without WHERE lines: {', '.join(missing)}")
                        r = self.orchestrate(f"These briefs have no `WHERE:` lines: {', '.join(missing)}. Restore them "
                                             f"from the draft briefs (or REPO_MAP.md, with their L<from>-<to> line "
                                             f"ranges), keeping each brief under 24,000 bytes by trimming other "
                                             f"text, and end with: ULTRA: PLANNED {sn}", "Plan fix", resume=sid)
                        sid = r["sid"] or sid
                        continue
                    verdict, note, _ = ("APPROVE", "", "") if plan_final or not PLAN_CHECK else self.opus("superior-plan", PLAN_CHECK_PROMPT.format(
                        root=ROOT, sn=sn, sprint_file=self.sprint_file(sn), branch=branch, temp=TEMP, worker=self.worker,
                        recheck=RECHECK.format(note=plan_note) if plan_note else "",
                        prechecked=PRECHECKED_NOTE.format(**pre) if (pre := self.prechecked(sn)) and not plan_note else ""))
                    if plan_final:
                        self.log("plan fixes of the last round applied: build without another plan check")
                    elif not PLAN_CHECK:
                        self.log("plan by Opus medium (or its draft): build without an Opus plan check")
                    if verdict == "FIX" and plan_fixes < MAX_PLAN_FIX - 1:
                        plan_fixes += 1
                        plan_note = note
                        r = self.orchestrate(f"The superior (Opus) checked the plan. Fix note: {note}\nApply EVERY "
                                             f"numbered fix to the sprint file, the briefs and the runner plan, check "
                                             f"each one in the file after the edit, commit, list each number with "
                                             f"`done` in your reply, and end with: ULTRA: PLANNED {sn}",
                                             "Plan fix", resume=sid)
                        sid = r["sid"] or sid
                        continue
                    if verdict == "FIX":  # S08a: the second round's fixes were left half done, so Opus applies them
                        done = self.step_in(sn, branch, "the plan check still has fixes after the last plan round",
                                            f"Apply every fix of your plan-check note to the sprint file, the briefs "
                                            f"and the runner plan, check each one in the file, and commit: {note}")
                        plan_fixes, plan_final = MAX_PLAN_FIX, True
                        r = {"text": f"{done}\nULTRA: PLANNED {sn}", "sid": sid, "error": None}
                        continue
                    if verdict != "APPROVE":
                        raise Stop(f"{sn}: plan check {verdict.lower()}: {note}")
                    self.set_worker(plan)
                    save(state="PLANNED", approved=True)
                    self.start_drafter(sn, branch)  # user decision 2026-10-21: the Plan is final, and the draft is
                    # ready long before the next plan (it runs next to the build, not after the review)
                    code = self.runner(plan, resume=True)
                    save(state="PLANNED", approved=True, built=code)
                    if code == 0:
                        self.start_review(sn, branch)
                    r = self.orchestrate(AFTER_BUILD_PROMPT.format(sn=sn, branch=branch, temp=TEMP, code=code), "Report")
                    sid = r["sid"]
                    continue
            elif state == "BUILD":
                m = re.match(r"(T\d+)", extra)
                if rebuilds >= MAX_REBUILD or not m:
                    problem = f"BUILD {extra or '(no task)'}" + (" (re-runs used up)" if m else "")
                else:
                    rebuilds += 1
                    self.set_worker(plan)
                    save(state="BUILD", extra=m[1])
                    code = self.runner(plan, m[1])
                    save(state="PLANNED", approved=True, built=code, extra="")
                    if code == 0:
                        self.start_review(sn, branch)
                    r = self.orchestrate(AFTER_BUILD_PROMPT.format(sn=sn, branch=branch, temp=TEMP, code=code), "Report")
                    sid = r["sid"]
                    continue
            elif state == "REVIEW":
                save(state="REVIEW", built=None)
                rv = self.take_review(sn, branch)
                if rv["error"] or not rv["text"]:
                    problem = f"the reviewer failed: {rv['error']}"
                elif OPUS_FIXER:  # user decision 2026-10-22: Opus checks the findings and fixes them in one session
                    m = re.findall(r"VERDICT: REPORT (\d+)", rv["text"])
                    findings = f"{m[-1]} Sonnet findings" if m else "-"
                    findings_file.write_text(f"# {sn} Sonnet review findings\n\n{rv['text'][-20000:]}\n", encoding="utf-8")
                    r = self.orchestrate(OPUS_FIX_PROMPT.format(sn=sn, branch=branch, findings_file=findings_file,
                                                                temp=TEMP, worker=self.worker), "Opus fix", None, *FIXER)
                    sid = r["sid"]
                    continue
                else:
                    _, note, text = self.opus("superior-review", REVIEW_CHECK_PROMPT.format(
                        root=ROOT, sn=sn, sprint_file=self.sprint_file(sn), branch=branch, findings=rv["text"][-20000:]))
                    findings = note
                    body = text[text.index("## Findings"):] if "## Findings" in text else text
                    findings_file.write_text(f"# {sn} final review findings ({note})\n\n{body}\n", encoding="utf-8")
                    r = self.orchestrate(FIX_PROMPT.format(sn=sn, branch=branch, findings_file=findings_file,
                                                           temp=TEMP, worker=self.worker), "Fix brief")
                    sid = r["sid"]
                    continue
            elif state == "FIX":
                fix_plan = TEMP / f"eatspot-oc-{sn}-fix.json"
                if not fix_plan.exists():
                    problem = f"FIX but {fix_plan} is missing"
                else:
                    self.set_worker(fix_plan)
                    save(state="FIX", fix_built=None)
                    code = self.runner(fix_plan, resume=True)
                    save(state="FIX", fix_built=code)
                    r = self.orchestrate(AFTER_FIX_PROMPT.format(sn=sn, temp=TEMP, code=code, worker=self.worker),
                                         "Fix check and push", resume=sid)
                    sid = r["sid"] or sid
                    continue
            elif state == "READY":
                save(state="READY", fix_built=None)
                ok, ci = self.watch_ci(branch)
                if not ok:
                    if fixes >= MAX_FIX:
                        done = self.step_in(sn, branch, f"CI is not green after {fixes} fix notes",
                                            f"Fix the CI failure below (a code bug gets a test that fails on the old "
                                            f"code), run the Plan's filtered tests, commit:\n{ci[-4000:]}", push=True)
                        r = {"text": f"(the superior stepped in: {done})\nULTRA: READY {sn}", "sid": sid, "error": None}
                        continue
                    fixes += 1
                    r = self.orchestrate(CI_FAIL_PROMPT.format(sn=sn, branch=branch, ci=ci[-4000:]), "CI fix", resume=sid)
                    sid = r["sid"] or sid
                    continue
                gaps = None if GATE_CHECK else self.gate_gaps(sn, branch)
                if gaps == []:
                    verdict, note = "APPROVE", ""
                    self.log("gate check (driver, 0 tokens): CI green, sections 4 and 5 filled, pending rows in")
                else:
                    if gaps:
                        self.log(f"gate check found gaps: {'; '.join(gaps)}; the superior gates")
                    verdict, note, _ = self.opus("superior-gate", GATE_PROMPT.format(
                        root=ROOT, sn=sn, branch=branch, reply=r["text"][-3000:], ci=ci[-3000:],
                        findings_file=findings_file, sprint_file=self.sprint_file(sn)))
                if verdict == "APPROVE" and self.no_merge:
                    save(state="APPROVED")
                    self.ready_to_merge(sn, branch, first_line, first_call, start, fixes, recoveries, findings)
                    return
                if verdict == "APPROVE":  # a fresh small session: resuming re-loads the whole context
                    r = self.claude("close", f"{CLOSE_PROMPT.format(sn=sn, branch=branch, worker=self.worker)}\n\n{self.rules()}",
                                    PHASE_MINUTES)
                    continue
                if verdict == "FIX" and fixes < MAX_FIX:
                    fixes += 1
                    r = self.orchestrate(GATE_FIX_PROMPT.format(sn=sn, note=note), "Gate fix", resume=sid)
                    sid = r["sid"] or sid
                    continue
                if verdict == "FIX":
                    done = self.step_in(sn, branch, f"the gate still asks for a fix after {fixes} fix notes",
                                        f"Apply your own gate note (with a test that fails on the old code when it "
                                        f"is a code fix), run the Plan's filtered tests, commit: {note}", push=True)
                    r = {"text": f"(the superior stepped in: {done})\nULTRA: READY {sn}", "sid": sid, "error": None}
                    continue
                raise Stop(f"{sn}: gate {verdict.lower()}: {note}")
            elif state == "CLOSED":
                if self.branch() == "main" and self.status_of(sn) == "Closed":
                    self.state_file(sn).unlink(missing_ok=True)
                    mins = round((time.time() - start) / 60)
                    self.log(f"{sn} CLOSED in {mins} min ({fixes} fix notes, {recoveries} recoveries); "
                             f"main at {self.git('log', '-1', '--format=%h %s')}")
                    tasks, first = self.runner_stats(sn)
                    self.done.append({
                        "sn": sn, "covers": self.covers(sn), "worker": self.worker, "min": mins, "tasks": tasks,
                        "first": first, "findings": findings, "fixes": fixes, "recoveries": recoveries,
                        "opus": round(self.cost.get("opus", [0, 0])[0], 1),
                        "dollars": sum(v[1] for v in self.cost.values()),
                        "cost": ", ".join(f"{k} {v[1]:.2f}" for k, v in self.cost.items())})
                    self.apply_pending()  # the previous sprint's Inspector edits, now that main is clean
                    if not self.args.no_inspect:
                        self.inspect(sn, first_line, first_call, self.done[-1])
                    return
                problem = f"CLOSED {sn} but the branch is {self.branch()} and its index status is {self.status_of(sn)}"
            elif extra.startswith("WORKER") and self.fallback():
                nxt = self.fallback()
                self.log(f"worker fallback: {self.worker} -> {nxt} for {sn} ({extra})")
                self.worker = nxt
                r = self.orchestrate(CONTINUE_PROMPT.format(
                    sn=sn, status=self.status_of(sn), branch=self.branch(), temp=TEMP,
                    note=f"The worker tool could not run ({extra}); the worker is now {nxt}: set \"worker\": "
                         f"\"{nxt}\" in the runner plan and end with ULTRA: BUILD {sn} <the first task not done>."),
                    "Continue (worker fallback)")
                sid = r["sid"]
                continue
            else:
                problem = f"the orchestrator is blocked: {extra}"
            self.log(f"{sn} loop broke: {problem}")
            if recoveries >= MAX_RECOVER:  # more repairs use the step-in budget instead of stopping the run
                self.step_ins += 1
                if self.step_ins > MAX_STEP_IN:
                    raise Stop(f"{sn}: {problem} (after {recoveries} recoveries and {MAX_STEP_IN} step-ins)")
            recoveries += 1
            verdict, note, _ = self.opus("superior-recover", RECOVER_PROMPT.format(
                root=ROOT, sn=sn, problem=problem, reply=r["text"][-3000:], branch=self.branch(), temp=TEMP,
                status=self.git("status", "--short")[:2000] or "(clean)"), tools=None)
            if verdict != "RESUME":
                raise Stop(f"{sn}: {note}")
            r = self.orchestrate(CONTINUE_PROMPT.format(sn=sn, status=self.status_of(sn), branch=self.branch(),
                                                        temp=TEMP, note=f"The superior fixed: {note}"),
                                 "Continue (after repair)")
            sid = r["sid"]

    def main_root(self):
        """The folder of the main worktree (where main is checked out and the merge is done)."""
        common = self.git("rev-parse", "--git-common-dir")
        return Path(os.path.abspath(os.path.join(ROOT, common))).parent if common else ROOT

    def merge_steps(self, sn, branch):
        main = self.main_root()
        return [f"cd {ROOT} && git rebase main            (on {branch}; resolve, then re-run the sprint's tests)",
                f"cd {main} && git merge --no-ff {branch} -m \"{sn}: <summary> (F-xx)\" -m \"[skip ci]\"",
                f"in {main}: set {sn} to Closed in docs/plan/progress.md (Sprint index and Next sprint), commit [skip ci]",
                "push main yourself when ready (the driver never pushes main)"]

    def auto_merge(self, sn, branch):
        """--auto-merge (no-merge mode): merge an approved sprint into main in a temporary detached worktree, so no
        checked-out folder changes. Conflicts only in docs/plan/*.md keep both sides; AS ids the branch adds that main
        (or a draft) already uses get the next free numbers. The ref moves only when main is still where the merge
        started (another loop may close a sprint meanwhile): then it retries. Any other conflict -> False (merge by hand)."""
        wt = TEMP / "automerge"
        for attempt in range(3):
            if wt.exists():
                self.git("worktree", "remove", "--force", str(wt))
            old = self.git("rev-parse", "main")
            self.git("worktree", "add", "--detach", str(wt), old)
            g = lambda *a: subprocess.run(["git", *a], cwd=wt, capture_output=True, text=True, encoding="utf-8",
                                          errors="replace")
            g("merge", "--no-ff", "--no-commit", branch)
            bad = [f for f in g("diff", "--name-only", "--diff-filter=U").stdout.split() if f]
            if any(not re.fullmatch(r"docs/plan/[\w-]+\.md", f) for f in bad):
                self.log(f"  auto-merge: conflict outside docs/plan ({', '.join(bad)}): merge by hand")
                g("merge", "--abort")
                self.git("worktree", "remove", "--force", str(wt))
                return False
            for f in bad:  # keep main's lines, then the branch's
                p = wt / f
                text = re.sub(r"<<<<<<< [^\n]*\n(.*?)=======\n(.*?)>>>>>>> [^\n]*\n", r"\1\2",
                              p.read_text(encoding="utf-8"), flags=re.S)
                p.write_text(text, encoding="utf-8", newline="")
            self.renumber_as(sn, branch, old, wt)
            prog = wt / "docs" / "plan" / "progress.md"
            prog.write_text(re.sub(rf"(?m)^(\|\s*{sn}\s*\|(?:[^|]*\|){{2}})[^|]*\|", r"\1 Closed |",
                                   prog.read_text(encoding="utf-8")), encoding="utf-8", newline="")
            g("add", "-A")
            title = re.sub(r"\s*\(.*$", "", self.covers(sn) or sn)[:70]
            g("commit", "-q", "-m", f"{sn}: {title} [skip ci]", "-m", "Merged by ultrasprint --auto-merge.")
            new = g("rev-parse", "HEAD").stdout.strip()
            moved = subprocess.run(["git", "update-ref", "refs/heads/main", new, old], cwd=ROOT,
                                   capture_output=True, text=True).returncode == 0
            self.git("worktree", "remove", "--force", str(wt))
            if moved:
                self.log(f"  auto-merge: {branch} merged into main as {new[:7]}, {sn} Closed (not pushed)")
                return True
            self.log(f"  auto-merge: main moved during the merge (try {attempt + 1}); merging again")
        self.log("  auto-merge: main kept moving: merge by hand")
        return False

    def renumber_as(self, sn, branch, old, wt):
        """AS ids added by the branch that main or a draft already uses -> the next free ids, in the branch's files."""
        added = set(re.findall(r"^\+\| (AS-\d+) \|", self.git("diff", f"{old}...{branch}", "--", "docs/plan/pending.md"),
                               re.M))
        main_text = self.git("grep", "-hoE", r"AS-[0-9]+", old, "--", "docs")
        drafts = " ".join(p.read_text(encoding="utf-8", errors="replace") for p in DRAFTS.glob("draft-*/*.md")) \
            if DRAFTS.exists() else ""
        used = {int(n) for n in re.findall(r"AS-(\d+)", main_text + " " + drafts)}
        clash = sorted((a for a in added if int(a[3:]) in used), key=lambda a: int(a[3:]))
        if not clash:
            return
        nxt = max(used | {int(a[3:]) for a in added}) + 1
        new_ids = {}
        for a in clash:
            new_ids[a], nxt = f"AS-{nxt}", nxt + 1
        files = [f for f in self.git("diff", "--name-only", f"{old}...{branch}").split() if f.endswith(".md")
                 or f.endswith(".dart") or f.endswith(".php")]
        for f in files:
            p = wt / f
            if not p.exists():
                continue
            text = p.read_text(encoding="utf-8")
            if f == "docs/plan/pending.md" or f == "docs/plan/progress.md":  # main's own rows keep their ids
                base = self.git("show", f"{old}:{f}").splitlines()
                lines = [ln if ln in base else re.sub(r"\bAS-\d+\b", lambda m: new_ids.get(m[0], m[0]), ln)
                         for ln in text.split("\n")]
                text = "\n".join(lines)
            else:
                text = re.sub(r"\bAS-\d+\b", lambda m: new_ids.get(m[0], m[0]), text)
            p.write_text(text, encoding="utf-8", newline="")
        self.log(f"  auto-merge: {sn} AS ids renumbered: " + ", ".join(f"{a}->{b}" for a, b in new_ids.items()))

    def ready_to_merge(self, sn, branch, first_line, first_call, start, fixes, recoveries, findings, again=False):
        """No-merge mode: the gate approved, so stop here with the merge commands. Nothing touches main."""
        mins = round((time.time() - start) / 60)
        self.log(f"{sn} READY TO MERGE{' (still)' if again else ''} on {branch} after {mins} min: the gate approved; "
                 f"no Close phase in no-merge mode")
        for line in self.merge_steps(sn, branch):
            self.log(f"  merge: {line}")
        if not again:
            self.done.append({"sn": sn, "covers": self.covers(sn), "worker": self.worker, "min": mins,
                              "tasks": self.runner_stats(sn)[0], "first": self.runner_stats(sn)[1],
                              "findings": findings, "fixes": fixes, "recoveries": recoveries,
                              "opus": round(self.cost.get("opus", [0, 0])[0], 1),
                              "dollars": sum(v[1] for v in self.cost.values()),
                              "cost": ", ".join(f"{k} {v[1]:.2f}" for k, v in self.cost.items()), "ready": True})
            if not self.args.no_inspect:
                self.inspect(sn, first_line, first_call, self.done[-1])  # report only in this mode

    def gate_gaps(self, sn, branch):
        """What the 0-token gate check misses on the branch (CI is green already): [] means approve."""
        text = self.git("show", f"{branch}:{self.sprint_file(sn)}")
        gaps = []
        # W8e: a closure may write the label in bold (`**Fixes applied**`) instead of a heading
        fixes = "**Fixes applied**" if "### Fixes applied" not in text and "**Fixes applied**" in text else "### Fixes applied"
        for title, nxt in (("## 4. Review", "## 5."), (fixes, "\n**" if fixes.startswith("**") else "### ")):
            part = text.split(title, 1)[1] if title in text else ""
            body = part.split(nxt, 1)[0] if nxt in part else part
            filled = re.sub(r"[\s_*-]|TBD|\(.*?\)", "", body)
            if len(filled) < 20 and not (title == fixes and re.fullmatch(r"None\.?", filled)):  # W9r: `None.` is filled
                gaps.append(f"{title.strip('#* ')} is empty")
        if "AI-ASSUMPTION" in text.split("## 2.", 1)[0] and "docs/plan/pending.md" not in self.git(
                "diff", "--name-only", f"main...{branch}"):
            gaps.append("the Plan has AI-ASSUMPTIONs but docs/plan/pending.md did not change")
        return gaps

    def step_in(self, sn, branch, why, task, push=False):
        """Opus resolves what would stop the run (edit tools). Returns its RESUME note; raises Stop when it cannot."""
        self.step_ins += 1
        if self.step_ins > MAX_STEP_IN:
            raise Stop(f"{sn}: {why} (the superior already stepped in {MAX_STEP_IN} times)")
        rule = ("Push the sprint branch and start CI for the changed areas (README \"CI budget\": "
                f"`gh workflow run <workflow> --ref {branch}`)." if push else "Do not push.")
        verdict, note, _ = self.opus("superior-step-in", STEP_IN_PROMPT.format(
            root=ROOT, sn=sn, branch=branch, why=why, task=task, temp=TEMP, push_rule=rule),
            tools=None, deny=MAIN_PUSH if push else ALL_PUSH, add_dir=str(TEMP))
        if verdict != "RESUME":
            raise Stop(f"{sn}: {note}")
        return note

    @staticmethod
    def plan_problems(plan, worker):
        """Mechanical runner-plan checks the driver makes before the Opus plan check (0 tokens; S09b: two of six
        plan-check fixes were these): brief sizes, worker, and every VERIFY test file and lint in `after`."""
        try:
            data = json.loads(plan.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            return [f"the runner plan cannot be read: {e}"]
        out = [] if data.get("worker") == worker else [f'"worker" is {data.get("worker")!r}, not {worker!r}']
        after = " ".join(a.get("cmd", "") for a in data.get("after", []))
        for t in data.get("tasks", []):
            try:
                size = Path(t["brief"]).stat().st_size
                if size > 24000:
                    out.append(f"{t['id']} brief is {size} bytes (limit 24,000)")
            except (OSError, KeyError):
                out.append(f"{t.get('id')} brief is missing")
            for f in re.findall(r"\S+(?:Test\.php|_test\.dart)", t.get("verify", "")):
                if f not in after:
                    out.append(f"{t.get('id')} VERIFY file {f} is not in the \"after\" tests")
        if any(t.get("verify_cwd") == "backend" for t in data.get("tasks", [])):
            out += [f'"after" has no {x} check' for x in ("pint", "phpstan") if x not in after]
        if any(t.get("verify_cwd") in ("restaurant_app", "customer_app") for t in data.get("tasks", [])) \
                and "flutter analyze" not in after:
            out.append('"after" has no flutter analyze check')
        return out

    @staticmethod
    def briefs_without_where(plan):
        """Task ids whose brief has no `WHERE:` line (the REPO_MAP.md pointers the workers read first)."""
        try:
            tasks = json.loads(plan.read_text(encoding="utf-8")).get("tasks", [])
        except (OSError, ValueError):
            return []
        out = []
        for t in tasks:
            try:
                text = Path(t["brief"]).read_text(encoding="utf-8")
            except (OSError, KeyError):
                continue
            if not re.search(r"^WHERE\b", text, re.M):
                out.append(t["id"])
        return out

    def state_file(self, sn):
        return self.out / f"state-{sn}.json"

    def load_state(self, sn):
        try:
            return json.loads(self.state_file(sn).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def save_state(self, sn, **kw):
        """The sprint's phase and counters, merged into review/ultra/state-<sprint>.json: a restart resumes here."""
        st = self.load_state(sn) or {}
        st.update(kw, saved=datetime.now().strftime("%F %T"))
        self.state_file(sn).write_text(json.dumps(st, indent=1), encoding="utf-8")

    def fallback(self):
        """The worker to switch to when this one cannot run, or None (Haiku is the last one)."""
        nxt = FALLBACKS.get(self.worker, FALLBACK)
        return None if nxt == self.worker else nxt

    def set_worker(self, plan):
        """The runner plan always uses this sprint's worker (a fallback changes it)."""
        d = json.loads(plan.read_text(encoding="utf-8"))
        if d.get("worker") != self.worker:
            d["worker"] = self.worker
            plan.write_text(json.dumps(d, indent=1), encoding="utf-8")
            self.log(f"runner plan {plan.name}: worker set to {self.worker}")

    def main(self):
        lo = self.num(self.args.first)
        hi_n, hi_l = self.num(self.args.last)
        # S08 = every part of S08; S08a = S08a and its parts S08a-2 ...; S08a-2 = that part only
        hi = (hi_n, hi_l if "-" in hi_l else hi_l + "~")

        def after_hi(sn):  # an unsplit row (S08, not planned yet) is in range while its number is
            n, letter = self.num(sn)
            return (n, letter) > hi if letter else n > hi_n

        def before_lo(sn):
            n, letter = self.num(sn)
            return (n, letter) < lo if letter else n < lo[0]
        self.worker = self.args.worker
        self.log(f"{self.NAME} WORKER:{self.worker.upper()} {self.args.first}-{self.args.last}: {self.ROLES_LINE}")
        self.preflight()
        while True:
            if self.drafter and self.drafter.is_alive():  # the next plan may use its draft and its pre-check
                self.log("waiting for the drafter")
                self.drafter.join((DRAFT_MINUTES * 2 + OPUS_MINUTES) * 60)
            self.apply_pending()  # an Inspector that finished during the close
            row = self.next_sprint(skip=after_hi)
            self.cur = None
            if not row or after_hi(row[0]):
                self.apply_pending(wait=True)
                self.log(f"Range done. Next sprint: {row[0] if row else 'none'}")
                return
            if before_lo(row[0]):
                raise Stop(f"{row[0]} (before the range) is not closed")
            self.log(f"Next: {row[0]} ({row[2]})")
            self.cur = row[0]
            if self.args.dry_run:
                return
            self.log(f"Sprint started (status {row[2]}, worker {self.worker})")
            self.sprint(row)
            if self.no_merge:  # the next sprint builds on this one: it starts after the manual merge
                self.apply_pending(wait=True)
                if self.args.auto_merge and self.done and self.done[-1].get("sn") == row[0] \
                        and self.done[-1].get("ready") and self.auto_merge(row[0], self.sprint_branch(row[0])):
                    # W6b 2026-10-23: still on the sprint branch, its own "In review" row hid main's Closed row
                    self.git("switch", "--detach", "main")
                    continue
                self.log("Range paused: merge the sprint by hand, then run the same command again")
                return


def parse_range(text):
    """'S07-S09' -> ('S07', 'S09'); 'S08a' -> ('S08a', 'S08a'); 'W8b-2' -> ('W8b-2', 'W8b-2') (a part after a
    letter, not W8b to W2); 'W8b-2-W8d', 'C2a-2b'; letters lower-case."""
    part = r"(\d+)(?:([a-z])(?:-(\d+))?)?"
    m = re.fullmatch(rf"([SWC]){part}(?:-\1?{part})?", text.strip(), re.I)
    if not m:
        raise ValueError("range must look like S07-S09, S07 (with its splits), S08a (one part), S08a-S08b, W8b-2 "
                         "or W5-W6")
    kind = m[1].upper()

    def sid(n, letter, sub):
        return f"{kind}{n}{(letter or '').lower()}" + (f"-{sub}" if letter and sub else "")
    first = sid(m[2], m[3], m[4])
    last = sid(m[5], m[6], m[7]) if m[5] else first
    if Run.num(last) < Run.num(first):
        raise ValueError(f"range {text} ends before it starts")
    return first, last


class LiveTail(threading.Thread):
    """Log lines while a headless call runs (no tokens): each tool step of an orchestrator or close session, read
    from its transcript; for the other calls (no transcript, or too many steps) a 'still working' line."""

    def __init__(self, run, role, phase, account, marker, steps):
        super().__init__(daemon=True)
        self.run_, self.role, self.phase, self.marker, self.steps = run, role, phase, marker, steps
        self.dir = ultrawatch.project_dir(account)
        self.stop, self.start_t, self.file, self.pos, self.seen = threading.Event(), time.time(), None, 0, set()
        self.last = time.time()

    def find(self):
        for f in sorted(self.dir.glob("*.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True)[:6]:
            if f.stat().st_mtime < self.start_t - 5 or f in self.seen:
                continue
            try:
                with f.open(encoding="utf-8", errors="replace") as fh:
                    head = fh.read(200000)
            except OSError:
                continue
            if self.marker in head:
                self.file = f
                return
            self.seen.add(f)

    def lines(self):
        if not self.file:
            self.find()
        if not self.file:
            return []
        out = []
        with self.file.open(encoding="utf-8", errors="replace") as fh:
            fh.seek(self.pos)
            for line in fh:
                if not line.endswith("\n"):
                    break
                self.pos += len(line.encode("utf-8"))
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                for b in (d.get("message") or {}).get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_use" and d.get("type") == "assistant":
                        out.append(f"{b.get('name')} {self.target(b.get('input') or {})}".rstrip())
        return out

    @staticmethod
    def target(i):
        t = i.get("file_path") or i.get("path") or i.get("command") or i.get("pattern") or i.get("description") or ""
        t = str(t).replace(str(ROOT) + "\\", "").replace(str(ROOT).replace("\\", "/") + "/", "")
        return " ".join(t.split())[:100]

    def run(self):
        while not self.stop.wait(20):
            try:
                steps = self.lines() if self.steps else []
            except OSError:
                steps = []
            for step in steps:
                self.run_.log(f"  {self.role}: {step}")
                self.last = time.time()
            if time.time() - self.last >= HEARTBEAT_MIN * 60:
                self.run_.log(f"  {self.phase}: still working ({round((time.time() - self.start_t) / 60)} min)")
                self.last = time.time()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("worker", type=str.lower, choices=sprint_runner.WORKERS, help="WORKER: worker and fixer")
    ap.add_argument("range", help="e.g. S07-S09, S07 = S07 and all its splits, S08a = that part only, S08a-S08b")
    ap.add_argument("--dry-run", action="store_true", help="check and show the next sprint; call no model")
    ap.add_argument("--no-inspect", action="store_true", help="skip the Inspector after each close")
    ap.add_argument("--inspect-report", action="store_true", help="Inspector reports only; it edits no rule file")
    ap.add_argument("--no-draft", action="store_true", help="do not draft the next sprint")
    ap.add_argument("--no-merge", action="store_true",
                    help="worktree mode: never touch main, stop at 'ready to merge' (automatic in a linked git worktree)")
    ap.add_argument("--auto-merge", action="store_true",
                    help="no-merge mode only: merge each approved sprint into main (temporary worktree, [skip ci], "
                         "never pushed) and go on to the next one")
    ap.add_argument("--draft", action="store_true", help="no-merge mode only: draft the next sprint (off by default)")
    ap.add_argument("--area", choices=("restaurant_app", "customer_app"),
                    help="app of a W/C sprint (default: read from its index row)")
    args = ap.parse_args()
    try:
        args.first, args.last = parse_range(args.range)
    except ValueError as e:
        ap.error(str(e))
    args.no_merge = args.no_merge or is_linked_worktree(ROOT)
    if args.no_merge:
        global TEMP
        TEMP = TEMP / f"ultra-{worktree_tag(ROOT)}"  # a worktree run never shares temp files with the main folder
        TEMP.mkdir(parents=True, exist_ok=True)
        args.no_draft = args.no_draft or not args.draft
    run = Run(args)
    if not args.dry_run:  # keep the PC awake (the display may still turn off)
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    outcome = f"{args.first}-{args.last} done"
    try:
        run.main()
        code = 0
    except Stop as e:
        run.log(f"STOPPED: {e}")
        code, outcome = 2, f"STOPPED: {e}"
    except Exception as e:  # always leave a summary
        run.log(f"STOPPED (driver error: {e!r})")
        code, outcome = 2, f"STOPPED (driver error: {e!r})"
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
    if args.dry_run:
        sys.exit(code)
    try:
        report = run.report()
    except Exception as e:
        report = f"(report failed: {e!r}) log: {run.logfile}"
    try:
        print("\n" + report)
    except OSError:
        pass
    notify("Ultrasprint", f"{outcome}, {len(run.done)} sprints closed"[:250], warn=code != 0)
    sys.exit(code)


if __name__ == "__main__":
    main()
