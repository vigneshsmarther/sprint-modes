"""Autosprint: /ultrasprint with other models and accounts (user decision 2026-10-26).

Usage (from D:\\tablebooking):
    python tools/autosprint.py <from>-<to> [--dry-run] [--no-inspect] [--inspect-report] [--no-draft]
                               [--no-merge] [--auto-merge] [--draft] [--area restaurant_app|customer_app]

It subclasses tools/ultrasprint.py's Run, so the phases, state files, resume, stops, step-ins, limits and Inspector
are the same; only these differ:
 1. Plan: Sonnet medium ($200) copies a draft that passed the Opus pre-check. No draft -> DeepSeek V4.1 Flash high
    (OpenCode Go, agent cc-drafter) drafts the sprint first. Opus medium plans only when no draft can be made or the
    pre-check says REPLAN.
 2. Pre-check: Opus high ($200, agent draft-checker) checks every draft, new or saved, fixes it in place and writes
    precheck.md; the driver adds `Status: APPROVED` and `Version:`. A draft approved on an older main is not checked
    again: the Sonnet plan step re-checks the files changed since its Base (ultrasprint's delta check).
 3. Build: Haiku xhigh on claude2 ($20), worker `haiku2xhigh` (2026-10-31; was Haiku medium `haiku2med` from W9b), one try
    per task (user decision 2026-10-27): failed
    checks are runner flags that reach the review check as findings, not retries.
 4. Next draft: DeepSeek drafts the sprint after the running one during the build (skipped when it has a draft);
    Opus pre-checks it right after.
 5. Test, as soon as the build ends: the driver pushes the sprint branch and starts CI for the changed areas
    (README "CI budget"), then Haiku high ($200, agent tester) runs scoped tests, goldens, at most 4 mutations.
 6. Review, at the same time as the tester (user decision 2026-10-27; it reads only the commits): Muse Spark 1.3
    Contributor (OpenCode Go, agent cc-reviewer, read only), on next to the Report. A failed after-build check: the
    tester and the review both wait for the Report.
 7. Review check: Opus medium drops wrong findings, adds misses, writes each exact fix and its failing test.
 8. Fix: under ~20 lines the Sonnet orchestrator fixes itself; bigger: DeepSeek V4.1 Flash high (OpenCode Go, worker
    `opencode`), test first; a big fix or design change -> Opus.
 9. Merge gate: the driver's 0-token check (CI green, sections 4 and 5, pending rows); Opus medium only on a gap.
10. Close: Sonnet medium ($200), merges into main locally (never pushes main).
11. Inspect: Opus medium; it also rates the whole mode, updates review/ultra/GAPS.md (local: Pending and Fixed gaps,
    one line each) and one summary
    row per sprint is committed to docs/sprints/autosprint-ratings.md at the next clean main.
Fallback: a worker, fixer, reviewer or tester that cannot run, or a plan limit on claude2 -> Sonnet low ($200, worker
`sonnetlow`) at once.
Exit 0 = range done, 2 = stopped for the user. Re-running the same command continues from the progress file.
"""
import argparse
import ctypes
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import ds_draft  # noqa: E402
import sprint_runner  # noqa: E402
import ultrasprint as us  # noqa: E402
from ultrapixel import VERDICT_RE, notify  # noqa: E402

WORKER, FIXER, FALLBACK = "haiku2xhigh", "opencode", "sonnetlow"  # Haiku xhigh (2026-10-31; was medium from W9b)
REVIEW_MODEL = sprint_runner.WORKERS["muse"]["model"]
DS_STEP0_MIN, DS_DRAFT_MIN = ds_draft.STEP0_MIN, ds_draft.DRAFT_MIN
PRECHECK_MINUTES = 40    # the draft-checker's budget is about 15 min
REVIEW_MINUTES = 40
TEST_MINUTES = 45
GAPS = ROOT / "review" / "ultra" / "GAPS.md"  # git-ignored; the flow gaps, one line each: Pending and Fixed (2026-10-27)
GAPS_HEAD = ("# Autosprint gaps\n\nOne line per flow gap; tools/autosprint.py updates it from the Inspector after every "
             "sprint. Full reports: review/ultra/*-inspect-*.md.\n")
PENDING_HEAD = "| # | Since | Last seen | Role | Gap | Fix | Min lost |\n|---|---|---|---|---|---|---|"
FIXED_HEAD = "| # | Since | Gap | Fix | Fixed in |\n|---|---|---|---|---|"
GAPS_RE = re.compile(r"GAPS START\s*(.*?)\s*GAPS END", re.S)
SUMMARY = ROOT / "docs" / "sprints" / "autosprint-ratings.md"  # committed: one row per sprint
SUMMARY_HEAD = ("# Autosprint mode ratings (summary)\n\nOne row per sprint, written by tools/autosprint.py from the "
                "Inspector's mode rating and committed on main after the close. Gaps (local): "
                "review/ultra/GAPS.md.\n\n| Date | Sprint | Worker | Min | Overall /10 | Top open flow gap |\n"
                "|---|---|---|---|---|---|\n")
RATING_RE = re.compile(r"MODE RATING START\s*(.*?)\s*MODE RATING END", re.S)
CHECK_TOOLS = us.DRAFT_TOOLS + ["Bash(python tools/plan_index.py:*)", "Bash(git rev-parse:*)"] + [
    f"Bash(git -C {root} {cmd}:*)" for root in ("D:/tablebooking", "/d/tablebooking") for cmd in (
        "log", "diff", "show", "grep", "status", "rev-parse")]  # W8a-W8c: the pre-check used `git -C` and was denied
PRECHECK_EFFORT = "high"  # W8a-W8b-2: medium passed wrong dates, goldens and line estimates (scores 5-7)
TEST_DENY = us.ALL_PUSH + ["Bash(git commit:*)", "Bash(git stash:*)", "Bash(git switch:*)", "Bash(git reset:*)",
                           "Bash(git merge:*)", "Bash(git rebase:*)", "Bash(git add:*)"]
BIGFIX_RE = re.compile(rf"ULTRA:\s*BLOCKED\s+({us.SPRINT_ID})\s+BIGFIX\b[ \t]*(.*)")

DS_PROMPT = """You draft sprint {target} for the Eatspot project. {context} These sprints already have a draft, so never draft them again: {have}.
Draft ONLY that one sprint (its first part not yet drafted if it must be split, checklist 12). Follow `.claude/agents/drafter.md` and its layer file exactly. Write only in {drafts}/draft-<id>/. Start with step 0: write confirm.md and reply with the `CONFIRM? <id> <slice>` line, then stop and wait.
This is a headless run started by /autosprint: the driver answers your step 0, and no one else can answer. Decide and note it in notes.md (`QUESTION:` only for a real product decision). App sprint: the last task refreshes each golden the Plan names as changing by design (`--update-goldens --plain-name "<test name>" <file>`, one at a time), reads the new PNG next to its `design/<app>/exports/png/` file and commits it only when it differs from the old one by the named change alone (anything more: `git checkout` the PNG and report it as a flag, W8b-2 19b), then runs every golden the Plan says must stay without `--update-goldens` (W7e retro: review saw stale PNGs). Before your final reply, run the `Build:` command and `python tools/draft_lint.py` on your folder until it prints `0 errors`."""

DS_RUNNING = ("Sprint {sn} is building in this folder now (sprint file {sprint_file}, branch {branch}): read its code with "
              "`git show {branch}:<path>`, everything else from `main`. Draft the sprint right after {sn}; when {sn} is a "
              "part of a split slice whose draft notes.md lists more parts, that is its next part (S13a -> S13b).")
DS_PLANNING = "No sprint is building now; the last closed sprint is {last}. Read everything from `main`."

PRECHECK_PROMPT = """Pre-check the draft of sprint {sprint} in {folder} (main is at {base}; {running}). Follow your agent rules (.claude/agents/draft-checker.md) exactly.
This is a headless run started by /autosprint: no one can answer questions; decide and write it in precheck.md. Write only inside {folder}. precheck.md starts with the lines `Base: {base}` and `Sprint: <the draft's sprint id>`."""

MUSE_SCOPE = """
Report only defects you checked in the branch's code: wrong behaviour, a broken rule, or a missing or weak test for an AC. These are not findings: Plan notes or wording, a choice the Plan or an AI-ASSUMPTION already made, style, a test-file split the runner asked for, and any claim you did not confirm in the code (W8b: 3 of 6 findings wrong; W8b-2: 6 were Plan notes).
The tester runs next to you and changes files in the working tree for a moment (mutation checks): read the sprint's code only from its commits (`git diff main...<branch>`, `git show <branch>:<path>`), never with the read tool."""

TEST_PROMPT = """Test sprint {sn}: sprint file {sprint_file}, branch {branch} (base main). This is a headless run started by /autosprint: no one can answer.
Area: {area}. Follow your agent steps with the scoped rule of this area (step 4), with these changes:
- Write or change no test: report each missing or weak AC test under Failures as `MISSING <AC id>: <what the test must assert>`; the fixer writes it.
- Run the sprint's scoped tests{goldens}, then at most 4 mutation checks on the guards the Plan names (BR-xx, SEC-xx, double-tap and state guards): break one line, run the test that should catch it, restore the file with `git checkout -- <file>`, and write `caught` or `SURVIVED` per mutation.
- Never commit, stage, stash, switch branch or push. End with a clean tree: `git status --porcelain --untracked-files=no` prints nothing.
End with your Output block, then one line: VERDICT: REPORT <ALL PASS|FAILURES>, <n> of <m> mutations caught"""

MODE_RATING = """
Then rate the whole autosprint mode on this sprint: the flow and each role, not only the gaps above (user decision 2026-10-26: track the full flow to improve it later). First read {gaps} (the Pending and Fixed flow gaps of earlier sprints), and say which pending gaps you still see. Write the rating between two lines `MODE RATING START` and `MODE RATING END`:
Overall: <0-10> (10 = no wasted minute, no rework, no quality miss)
| Step | Role and model | Score 0-10 | Gap (one line, with evidence; or -) |
One row each: Plan, Pre-check, Build, Next draft, Review, Test, Review check, Fix, Merge gate, Close, Driver.
Flow gaps open: <each flow gap still open (new, or seen before: since which sprint), one line each; or None.>
Then, after MODE RATING END, the gap list update between two lines `GAPS START` and `GAPS END`, one line each, plain words, no `|` inside a cell:
NEW | <role> | <the gap, at most 15 words> | <the fix: file and change, at most 15 words> | <min lost>
SEEN | <G number from {gaps}> | <min lost>
FIXED | <G number> | <what fixed it, at most 10 words>
NEW only for a gap that is not in Pending (else SEEN); FIXED for a pending gap that a commit or this sprint shows is gone; your own APPLIED fixes stay NEW (a later sprint confirms them)."""

BIGFIX_TASK = """Do the fix yourself: every finding in {findings}. Test first: write each finding's test, run it and see it fail on the old code, then fix and see it pass. Run the Plan's filtered tests and the area's checks once at the end. Commit `{sn}: fix <what> (F-xx)`. Then write section 5 "Fixes applied" (each finding: the fix and its test) and the {worker} rating table, do the Plan's closure docs step (its AI-ASSUMPTION rows and "Follow-ups to add at closure" into docs/plan/pending.md, and every doc line a finding names), and commit."""


def update_gaps(sn, lines):
    """Apply the Inspector's NEW / SEEN / FIXED lines to GAPS: a Pending and a Fixed table, one row per gap."""
    text = GAPS.read_text(encoding="utf-8") if GAPS.exists() else ""

    def rows(title):
        part = text.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0] if f"## {title}\n" in text else ""
        return [[c.strip() for c in r.strip().strip("|").split("|")] for r in part.splitlines() if r.startswith("| G")]
    pending, fixed = rows("Pending"), rows("Fixed")
    last = max((int(r[0][1:]) for r in pending + fixed if r[0][1:].isdigit()), default=0)
    for line in lines.splitlines():
        c = [x.strip() for x in line.split("|")]
        if c[0].upper() == "NEW" and len(c) >= 5:
            last += 1
            pending.append([f"G{last}", sn, sn, c[1], c[2], c[3], c[4] if len(c) > 4 else "-"])
        elif c[0].upper() in ("SEEN", "FIXED") and len(c) >= 3:
            row = next((r for r in pending if r[0] == c[1].upper()), None)
            if not row:
                continue
            if c[0].upper() == "FIXED":
                pending.remove(row)
                fixed.append([row[0], row[1], row[4], row[5], f"{sn}: {c[2]}"])
                continue
            row[2] = sn
            try:
                row[6] = f"{float(row[6]) + float(c[2]):g}"
            except ValueError:
                pass

    def table(head, rs):
        return "\n".join([head] + ["| " + " | ".join(r) + " |" for r in rs])
    GAPS.parent.mkdir(parents=True, exist_ok=True)
    GAPS.write_text(f"{GAPS_HEAD}\n## Pending\n{table(PENDING_HEAD, pending)}\n\n## Fixed\n{table(FIXED_HEAD, fixed)}\n",
                    encoding="utf-8")


def swap(text, old, new):
    """text with old replaced once; an ultrasprint template that lost `old` stops the driver (template drift)."""
    if text.count(old) != 1:
        raise SystemExit(f"autosprint: ultrasprint text not found once (update tools/autosprint.py): {old[:70]!r}")
    return text.replace(old, new)


def configure():
    """The autosprint roles and prompt changes, set on the ultrasprint module (its Run reads its own globals)."""
    us.ROLES.update({"orchestrator": ("sonnet", "medium", "claude"), "superior": ("opus", "medium", "claude"),
                     "close": ("sonnet", "medium", "claude"), "inspect": ("opus", "medium", "claude"),
                     "review": ("sonnet", "low", "claude"),  # the fallback reviewer; Muse reviews first
                     "tester": ("haiku", "high", "claude")})
    us.FALLBACKS.clear()
    us.FALLBACKS.update({WORKER: FALLBACK, FIXER: FALLBACK})
    us.FALLBACK = FALLBACK
    us.WORKER_LABELS.update({WORKER: "Haiku 5.5 xhigh (Claude Code $20, /autosprint)",
                             FALLBACK: "Sonnet 5.5 low (Claude Code $200, /autosprint fallback)",
                             FIXER: "DeepSeek V4.1 Flash high (OpenCode, /autosprint fixer)"})
    us.OPUS_FIXER, us.GATE_CHECK, us.PLAN_CHECK = False, False, False  # Opus gates only on a gap (2026-10-26)
    us.PLANNER = ("opus", "medium")
    us.DRAFT_MINUTES = (DS_STEP0_MIN + DS_DRAFT_MIN + PRECHECK_MINUTES) // 2  # the main loop waits 2x this for the drafter
    us.PHASES.update({"tester": "Test", "superior-precheck": "Draft pre-check"})
    for f in (".claude/skills/autosprint/SKILL.md", ".claude/agents/draft-checker.md", ".claude/agents/tester.md"):
        if f not in us.INSPECT_FILES:
            us.INSPECT_FILES.append(f)
    us.ULTRA_RULES = swap(us.ULTRA_RULES, "Worker for this run: {worker} (it is also the fixer).",
                          "Worker for this run: {worker}. The fixer is `opencode` (DeepSeek V4.1 Flash high): a fix "
                          "plan's \"worker\" is \"opencode\" (the driver sets it).")
    us.ULTRA_RULES = swap(us.ULTRA_RULES, "the driver runs the drafter, the reviewer and the Opus checks.",
                          "the driver runs the drafter, the reviewer, the tester and the Opus checks.")
    us.ULTRA_RULES = swap(us.ULTRA_RULES, "Push only the sprint branch: once after the fixes, again only after a code change.",
                          "Push only the sprint branch. The driver pushed it and started CI when the Report was in "
                          "(early CI, README \"CI budget\"): push again after the fixes, and start CI again only when a "
                          "code file (a golden PNG counts) changed since that run; a docs-only commit is pushed without a new CI run.")
    us.FIX_PROMPT = swap(us.FIX_PROMPT, '"Tester: not used, orchestrator ran the tests"',
                         "the tester's Result line and mutation count (in the findings file)")
    us.FIX_PROMPT = swap(us.FIX_PROMPT, "push the sprint branch (the one push) and start CI for the changed areas",
                         "push the sprint branch, and start CI for the changed areas only if a code file (a golden "
                         "PNG counts) changed since the early CI run")
    us.FIX_PROMPT = swap(us.FIX_PROMPT, "2. No findings: write the",
                         "2. No findings: write section 5 \"Fixes applied\" (`None.`) and the")
    us.FIX_PROMPT = swap(us.FIX_PROMPT, "3. Findings: write ONE fix brief",
                         "3. Findings whose fixes together change under about 20 lines (code and tests): fix them "
                         "yourself (user decision 2026-10-26), test first: write each test, run it red, then fix and "
                         "run it green; run the Plan's filtered tests and the area's checks once, commit `{sn}: fix "
                         "<what> (F-xx)`, write section 5 \"Fixes applied\" (each finding: the fix and its test), then "
                         "do step 2 from the rating table on. Bigger findings: write ONE fix brief for the fixer")
    us.FIX_PROMPT = swap(us.FIX_PROMPT, "each finding with its exact fix and a test that fails on the old code",
                         "each finding with its exact fix and a test that fails on the old code; test first: write the "
                         "test, run it red and paste the failing line, then fix and run it green")
    us.FIX_PROMPT = swap(us.FIX_PROMPT, "A fix of more than about 100 lines or a design change: end with ULTRA: BLOCKED {sn} <why>.",
                         "A fix of more than about 100 lines or a design change: write section 4 first, then end with "
                         "ULTRA: BLOCKED {sn} BIGFIX <why> (the superior does it).")
    us.REVIEW_CHECK_PROMPT = swap(us.REVIEW_CHECK_PROMPT, "A Sonnet reviewer reviewed sprint {sn}", "A reviewer (Muse Spark) "
                                  "reviewed sprint {sn}, and a tester (Haiku) ran its tests and mutation checks")
    us.REVIEW_CHECK_PROMPT = swap(us.REVIEW_CHECK_PROMPT, "base main). Its findings:", "base main). Their reports:")
    us.REVIEW_CHECK_PROMPT = swap(us.REVIEW_CHECK_PROMPT, "1. Remove each wrong or out-of-scope finding (one line why).",
                                  "1. Remove each wrong or out-of-scope finding (one line why). Each tester failure, "
                                  "MISSING test and SURVIVED mutation is a finding unless you show it is wrong.")
    us.REVIEW_CHECK_PROMPT = swap(us.REVIEW_CHECK_PROMPT, "A fix the worker could get wrong gets the exact code.",
                                  "The fixer is DeepSeek and works test first: give every fix the exact change (the code "
                                  "for anything it could get wrong) and the exact failing test (file, name, assert).")
    us.CLOSE_PROMPT = swap(us.CLOSE_PROMPT, "and the **Notes for next sprint**.",
                           "and the **Notes for next sprint** with its **Context for next sprint** pack (close-sprint "
                           "step 9): the DeepSeek drafter reads it first.")
    us.AFTER_FIX_PROMPT = swap(us.AFTER_FIX_PROMPT, "The fixer ({worker}) ran",
                               "The fixer (opencode, DeepSeek V4.1 Flash high, or its fallback) ran")
    us.INSPECT_PROMPT = swap(us.INSPECT_PROMPT, "Then `Top fix:` and `Not worth fixing:`.",
                             "Then `Top fix:` and `Not worth fixing:`." + MODE_RATING.format(gaps=GAPS.as_posix()))
    us.INSPECT_PROMPT = swap(us.INSPECT_PROMPT, "tools/ultrasprint.py (the prompts)",
                             "tools/ultrasprint.py and tools/autosprint.py (the prompts)")
    us.PLAN_PRECHECKED = ("4. The draft passed the Opus pre-check: {drafts}/draft-{draft}/precheck.md (`Status: APPROVED`); "
                          "its fixes are already in the draft files, so do not apply them again. Do only draft-check "
                          "step 2 (the Plan parts that use a file changed since its `Base:` commit, the removal and "
                          "changed-response greps, the `wc -l` sizes) and the brief Build; skip draft-check steps 1, 3 "
                          "and 4 (done by the pre-check).\n")


class AutoRun(us.Run):
    NAME = "Autosprint"
    ROLES_LINE = ("orchestrator and close Sonnet medium, superior Opus medium, tester Haiku high (claude); worker Haiku "
                  "xhigh (claude2); drafter and fixer DeepSeek, reviewer Muse (OpenCode Go); fallback Sonnet low (claude)")

    def __init__(self, args):
        super().__init__(args)
        self.fixer, self.fixing = FIXER, False
        self.raters = []  # threads that record the Inspector's mode rating
        self.tests = {}  # sprint id -> (commit, tester report) from the end of its build
        self.summary_rows = []  # rating rows for SUMMARY, committed at the next clean main

    # --- 1-2. plan: a draft that passed the Opus pre-check ---
    def sprint(self, row):
        sn = row[0]
        self.fixer = FIXER
        if (row[2] in ("Not planned", "Planned") and not self.branches(sn)
                and (self.branch() == "main" or self.no_merge) and not self.load_state(sn)):
            self.ready_draft(sn)
        return super().sprint(row)

    def ready_draft(self, sn):
        """Before the plan: the draft of sn exists and passed the Opus pre-check. Without either, the ultrasprint
        Planning call plans with Opus medium. An approved draft is checked again only when main changed a code file
        the draft names since its pre-check (user decision 2026-10-27); other changes get the Sonnet delta check."""
        pre = self.prechecked(sn)
        if pre:
            touched = self.draft_touched(sn, pre["base"])
            if not touched:
                self.log(f"draft {sn}: pre-check APPROVED earlier (base {pre['base']}); main changed no file it names")
                return
            self.log(f"draft {sn}: main changed {', '.join(touched[:5])}{' ...' if len(touched) > 5 else ''} since its "
                     f"pre-check (base {pre['base']}): Opus checks it again")
        elif not self.draft_id(sn):
            got = self.ds_draft(None, None, sn)
            if not got or not self.draft_id(sn):
                self.log(f"no draft of {sn}: Opus medium plans it")
                return
        self.precheck(self.draft_id(sn), None)

    def draft_touched(self, sn, base):
        """Code files changed on main since base that the draft's sprint file or briefs name (path or file name).
        Docs and *.md are left out: every close changes them. An unknown base counts as all changed."""
        if not self.git("rev-parse", "--verify", "--quiet", f"{base}^{{commit}}"):
            return [f"(base {base} not found)"]
        changed = [f for f in self.git("diff", "--name-only", f"{base}..main").split()
                   if not f.startswith("docs/") and not f.endswith(".md")]
        folder = us.DRAFTS / f"draft-{self.draft_name(sn)}"
        text = " ".join(f.read_text(encoding="utf-8", errors="replace")
                        for f in sorted(folder.glob("*.md")) if f.name != "precheck.md") if folder.is_dir() else ""
        return [f for f in changed if f in text or Path(f).name in text]

    def area(self, sn):
        """As ultrasprint; a sprint with no index row yet takes its app from its sprint file or draft (W7e stopped:
        no row, no --area). The title line decides first, then the Plan head."""
        try:
            return super().area(sn)
        except us.Stop:
            files = [ROOT / self.sprint_file(sn)]
            folder = us.DRAFTS / f"draft-{self.draft_name(sn)}"
            files += sorted(folder.glob(f"{sn}*-*.md")) if folder.is_dir() else []
            for f in (f for f in files if f.is_file()):
                head = f.read_text(encoding="utf-8", errors="replace")[:4000].lower()
                for text in (head.split("\n", 1)[0], head):
                    found = [a for a in ("restaurant_app", "customer_app")
                             if a in text or a.replace("_", " ") in text]
                    if len(found) == 1:
                        self.log(f"{sn}: area {found[0]} (from {f.name})")
                        return found[0]
            raise

    def draft_id(self, sn):
        """sn, or its first part, when it has a draft sprint file; else None."""
        have = self.drafted()
        return next((x for x in (sn, f"{sn}a") if x in have), None)

    @staticmethod
    def draft_name(sn):
        """draft-<sn>, draft-<sn>a (a split slice whose index row has no parts yet), else the slice's folder."""
        if (us.DRAFTS / f"draft-{sn}").is_dir():
            return sn
        if (us.DRAFTS / f"draft-{sn}a").is_dir():
            return f"{sn}a"
        return re.sub(r"[a-z]$", "", sn)

    def prechecked(self, sn):
        """{base, text} when the draft of sn passed the Opus pre-check (`Status: APPROVED`), else None."""
        f = us.DRAFTS / f"draft-{self.draft_name(sn)}" / "precheck.md"
        text = f.read_text(encoding="utf-8") if f.exists() else ""
        m = re.search(r"^Base:\s*`?([0-9a-f]{4,40})", text, re.M)
        if not m or not re.search(rf"^Sprint:\s*{sn}[a-z]?\s*$", text, re.M) \
                or not re.search(r"^Status: APPROVED", text, re.M):
            return None
        return {"base": m[1], "text": text.strip()}

    def precheck(self, sprint, sn, folder=None):
        """The Opus draft-checker: fixes the draft in place and writes precheck.md; APPROVE or FIXED -> the driver
        marks it APPROVED with its version. Returns the verdict, or None."""
        folder = Path(folder or us.DRAFTS / f"draft-{self.draft_name(sprint)}")
        f = folder / "precheck.md"
        base = self.git("rev-parse", "--short", "main")
        since = time.time()
        running = f"sprint {sn} is building" if sn else "no sprint is building"
        r = self.claude("superior-precheck", PRECHECK_PROMPT.format(sprint=sprint, folder=folder.as_posix(), base=base,
                                                                    running=running),
                        PRECHECK_MINUTES, tools=CHECK_TOOLS, agent="draft-checker", add_dir=str(us.DRAFTS), persist=False,
                        effort=PRECHECK_EFFORT)
        text = f.read_text(encoding="utf-8") if f.exists() and f.stat().st_mtime >= since - 1 else ""
        m = re.search(r"^Verdict:\s*\**\s*(APPROVE|FIXED|REPLAN)", text, re.M)
        if not m:
            self.log(f"draft pre-check of {sprint}: no verdict in precheck.md ({r['error'] or 'not written'}); "
                     f"Opus medium plans it")
            return None
        if m[1] == "REPLAN":
            self.log(f"draft pre-check of {sprint}: REPLAN; Opus medium plans it")
            return "REPLAN"
        if not re.search(r"^Base:", text, re.M):
            text = f"Base: {base}\n{text}"
        if not re.search(rf"^Sprint:\s*{sprint}\s*$", text, re.M):
            text = f"Sprint: {sprint}\n{text}"
        f.write_text(f"{text.rstrip()}\nStatus: APPROVED\nVersion: {base} {datetime.now():%Y-%m-%d %H:%M} ({m[1]})\n",
                     encoding="utf-8")
        self.log(f"draft pre-check of {sprint}: {m[1]} -> APPROVED (version {base})")
        return m[1]

    # --- 4. DeepSeek drafter (OpenCode Go) ---
    def start_drafter(self, sn, branch):
        if self.args.no_draft or (self.drafter and self.drafter.is_alive()):
            return
        for folder in sorted(us.DRAFTS.glob(f"draft-{self.prefix}*")):  # S08b: a draft written but never built
            if (folder / "notes.md").exists() and not any(re.match(r"[SWC]\d+[a-z]?-[a-z0-9]", f.name)
                                                          for f in folder.glob("*.md")):
                self.build_draft(folder)

        def work():
            try:
                ahead = sorted((x for x in self.drafted() if x[0] == sn[0] and self.num(x) > self.num(sn)), key=self.num)
                nxt = ahead[0] if ahead else self.ds_draft(sn, branch)
                if ahead:  # user decision 2026-10-22: one draft ahead only
                    self.log(f"drafter skipped: {nxt} (the next sprint) has its draft already")
                if nxt and not self.prechecked(nxt):
                    self.precheck(nxt, sn)
            except BaseException as e:  # the drafter must never stop the loop (ds_draft exits on no session)
                self.log(f"drafter failed: {e!r}")
        self.drafter = threading.Thread(target=work, daemon=True)
        self.drafter.start()

    def ds_draft(self, sn, branch, target=None):
        """DeepSeek drafts the sprint after the running sn (or target, when none runs). Returns the drafted id or None."""
        have = self.drafted()
        if sn:
            context = DS_RUNNING.format(sn=sn, sprint_file=self.sprint_file(sn), branch=branch)
            target = target or f"<the sprint right after {sn}>"
        else:
            closed = [r[0] for r in self.rows() if r[2] == "Closed"]
            context = DS_PLANNING.format(last=closed[-1] if closed else "none")
        prompt = DS_PROMPT.format(target=target, context=context, have=", ".join(have) or "none", drafts=us.DRAFTS)
        started = time.time()
        sid, info, err = self.opencode("drafter", ["--agent", "cc-drafter", "-m", ds_draft.MODEL, prompt], DS_STEP0_MIN,
                                       "deepseek-v4.1-flash")
        m = us.CONFIRM_RE.findall(info["report"]) or self.fresh_confirm(started)
        if not m and sid and not err:  # 2026-10-23: ask once more before the draft is lost
            sid, info, err = self.opencode("drafter", ["--agent", "cc-drafter", "-m", ds_draft.MODEL, "--session", sid,
                                                       "Your reply had no `CONFIRM? <SPRINT> <slice>` line. Do step 0 "
                                                       "now: write confirm.md and reply with that line, then stop."],
                                           DS_STEP0_MIN, "deepseek-v4.1-flash")
            m = us.CONFIRM_RE.findall(info["report"]) or self.fresh_confirm(started)
        if err or not m:
            self.log(f"drafter: no CONFIRM line ({err or 'none'}); draft skipped")
            return None
        nxt, slice_ = m[-1]
        if nxt in have:
            self.log(f"drafter: CONFIRM? {nxt} -> it has a draft already ({have[nxt]}); draft skipped")
            return None
        answer = self.confirm_answer(nxt, sn, target if not sn else None)
        self.log(f"drafter: CONFIRM? {nxt} {slice_[:80]} -> {answer}")
        self.opencode("drafter", ["--agent", "cc-drafter", "-m", ds_draft.MODEL, "--session", sid, answer],
                      DS_DRAFT_MIN, "deepseek-v4.1-flash")
        if "CONFIRMED" not in answer:
            return None
        folder = us.DRAFTS / f"draft-{self.draft_name(nxt)}"
        problems = self.draft_problems(nxt, folder, self.build_draft(folder))
        if problems and sid:  # one fix round, so a draft is not lost
            self.log(f"draft {nxt} incomplete: {'; '.join(problems)}; the drafter fixes it")
            self.opencode("drafter", ["--agent", "cc-drafter", "-m", ds_draft.MODEL, "--session", sid,
                                      f"The driver checked your {nxt} draft in {folder} and found: {'; '.join(problems)}. "
                                      f"Fix each one inside {folder} (the Build: line in notes.md, the sprint file, every "
                                      f"brief), run the Build: command and the lint again, and draft nothing else. "
                                      f"End with: DONE {nxt}"], DS_DRAFT_MIN, "deepseek-v4.1-flash")
            folder = us.DRAFTS / f"draft-{self.draft_name(nxt)}"
            problems = self.draft_problems(nxt, folder, self.build_draft(folder))
        if problems:
            self.log(f"draft {nxt} still incomplete: {'; '.join(problems)}; no pre-check, so Opus plans {nxt}")
            return None
        self.log(f"draft {nxt} ready in {folder}")
        return nxt

    def confirm_answer(self, nxt, sn, target=None):
        """The driver's answer to the drafter's step 0; an unexpected or blocked slice goes to the superior."""
        confirm = us.DRAFTS / f"draft-{nxt}" / "confirm.md"
        text = confirm.read_text(encoding="utf-8") if confirm.exists() else "(no confirm.md)"
        known = {row[0]: row[2] for row in self.rows()}
        blocked = re.search(r"Blocked:\s*yes", text, re.I)
        expected = re.fullmatch(rf"{target}[a-z]?", nxt) if target else self.num(nxt) > self.num(sn)
        if expected and known.get(nxt) not in ("Closed", "Deferred") and not blocked:
            return f"CONFIRMED {nxt}"
        verdict, note, _ = self.opus("draft-confirm", us.DRAFT_CONFIRM_PROMPT.format(sprint=nxt, sn=sn or target,
                                                                                     confirm=text))
        if verdict == "APPROVE":
            return f"CONFIRMED {nxt}"
        return f"{note} (do step 0 again for it)" if verdict == "FIX" else "STOP"

    def opencode(self, role, args, minutes, model_key):
        """One headless OpenCode Go session (0 Claude tokens); returns (session id, summary, error or None)."""
        phase = us.PHASES.get(role, role)
        with self.lock:
            self.calls += 1
            log = self.out / f"{self.stamp}-{self.calls:02d}-{role}-oc.log"
        model = next((a for i, a in enumerate(args) if i and args[i - 1] == "-m"), "?")
        self.log(f"{phase} started ({role}: {model}, OpenCode Go)")
        t0, sid, info, err = time.time(), None, dict(sprint_runner.EMPTY_INFO), None
        try:
            sid, _, timed_out = sprint_runner.run_opencode(args, log, minutes)
            if sid:
                data, outcome = sprint_runner.wait_idle(sid)
                info = sprint_runner.summarise(data)
                err = "timed out" if timed_out else None if outcome == "succeeded" else f"session ended: {outcome}"
                if not info["models"] or not all(model_key in m for m in info["models"]):
                    err = err or f"model check: {info['models']}"
            else:
                err = f"no session (see {log.name})"
        except Exception as e:
            err = repr(e)
        mins = round((time.time() - t0) / 60, 1)
        with self.lock:
            self.cost.setdefault(role.split("-")[0] + " (OpenCode)", [0, 0])[0] += mins
        self.log(f"{phase} done ({role}, OpenCode Go): {mins} min, {info.get('turns')} turns"
                 f"{', ' + err if err else ''}")
        return sid, info, err

    # --- 5-6. Muse review, Haiku tester, early CI ---
    def run_review(self, sn, branch):
        prompt = us.REVIEW_PROMPT.format(sn=sn, sprint_file=self.sprint_file(sn), branch=branch,
                                         runner_md=us.TEMP / f"{sn}-runner.md") + MUSE_SCOPE
        sid, info, err = self.opencode("review", ["--agent", "cc-reviewer", "-m", REVIEW_MODEL, prompt], REVIEW_MINUTES,
                                       "muse-spark")
        if not err and re.search(r"VERDICT: REPORT", info["report"]):
            return {"text": info["report"] + self.runner_flags(sn), "sid": sid, "error": None}
        self.log(f"Muse review failed ({err or 'no VERDICT line'}): Sonnet low reviews")
        r = super().run_review(sn, branch)  # ROLES["review"]: Sonnet low ($200), reviewer agent
        return {**r, "text": (r.get("text") or "") + self.runner_flags(sn)}

    @staticmethod
    def runner_flags(sn):
        """The runner's one-try flags (failed checks it did not retry), for the Opus review check: each one becomes a
        finding unless the branch shows it fixed, so the fix round repairs it."""
        f = us.TEMP / f"{sn}-runner.md"
        text = f.read_text(encoding="utf-8") if f.exists() else ""
        m = re.search(r"^## Runner flags.*?\n(.*?)(?=^## |\Z)", text, re.M | re.S)
        if not m:
            return ""
        return ("\n\nRUNNER FLAGS (one try: the runner did not retry these failed checks; each is a finding unless "
                "the branch code shows it fixed):\n" + m[1].strip())

    def start_review(self, sn, branch):
        """When the build ends (user decision 2026-10-27): early CI, then the review and the tester at the same time
        (the review reads the commits, the tester only runs tests); the Report waits for the tester, the review runs
        on next to it. An after-build check that failed: both wait for the Report, which fixes code (W8d)."""
        if self.after_failed(sn):
            self.log("an after-build check failed: the tester and the review wait for the Report")
            return
        self.early_ci(sn, branch)
        sha = self.git("rev-parse", branch)
        super().start_review(sn, branch)
        self.tests[sn] = (sha, self.run_tester(sn, branch))

    def take_review(self, sn, branch):
        """The tester's report (again if code changed since it ran, next to the review) and the review; one text for
        the Opus check."""
        sha, tester = self.tests.pop(sn, (None, None))
        moved = sha and self.git("diff", "--name-only", sha, branch, "--", ".", *us.NOT_REVIEWED)
        review, rv = super().take_review, {}
        th = threading.Thread(target=lambda: rv.update(review(sn, branch)), daemon=True)
        th.start()
        if tester is None or moved:
            if tester is None:
                self.early_ci(sn, branch)
            tester = self.run_tester(sn, branch)
        th.join()
        rv = rv or {"text": "", "sid": None, "error": "the review thread failed"}
        if rv["error"] or not rv["text"]:
            return rv
        return {**rv, "text": f"## Reviewer findings\n{rv['text'][-14000:]}\n\n## Tester report\n{tester[-6000:]}"}

    def run_tester(self, sn, branch):
        area = self.area(sn)
        prompt = TEST_PROMPT.format(sn=sn, sprint_file=self.sprint_file(sn), branch=branch, area=area,
                                    goldens="" if area == "backend" else ", the changed screens' goldens "
                                    "(`--tags golden`, never `--update-goldens`)")
        before = set(sprint_runner.changed_paths())
        text = ""
        for model, effort in ((None, None), ("sonnet", "low")):  # Haiku high, then the Sonnet low fallback
            r = self.claude("tester", prompt, TEST_MINUTES, agent="tester", persist=False, deny=TEST_DENY,
                            model=model, effort=effort)
            self.keep_tree_clean(sn, before)
            text = r["text"] or f"(tester failed: {r['error']})"
            if not r["error"] and "Result:" in r["text"]:
                break
            if not model:
                self.log(f"tester failed ({r['error'] or 'no Result line'}): Sonnet low tests")
        return text

    def keep_tree_clean(self, sn, before):
        """Files the tester left changed (a mutation not restored) are stashed, never deleted."""
        left = [f for f in sprint_runner.changed_paths() if f not in before]
        if left:
            subprocess.run(["git", "stash", "push", "-u", "-m", f"{sn} tester leftovers", "--", *left], cwd=us.ROOT,
                           capture_output=True)
            self.log(f"tester left {', '.join(left)} changed: stashed as '{sn} tester leftovers'")

    def early_ci(self, sn, branch, what="early CI"):
        """Push the sprint branch and start CI for the changed areas when the Report is in (README "CI budget")."""
        changed = self.git("diff", "--name-only", f"main...{branch}").split()
        flows = [a["workflow"] for a in us.AREAS.values() if any(f.startswith(a["cwd"] + "/") for f in changed)]
        p = subprocess.run(["git", "push", "-u", "origin", branch], cwd=us.ROOT, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if p.returncode:
            self.log(f"{what}: push of {branch} failed ({p.stderr.strip()[-150:]}); the fix step pushes")
            return
        for wf in flows:
            subprocess.run(["gh", "workflow", "run", wf, "--ref", branch], cwd=us.ROOT, capture_output=True)
        self.log(f"{what}: pushed {branch}; started {', '.join(flows) or 'no workflow (no code area changed)'}")

    def list_runs(self, branch):
        out = subprocess.run(["gh", "run", "list", "--branch", branch, "--limit", "10", "--json",
                              "databaseId,headSha,status"], cwd=us.ROOT, capture_output=True, text=True,
                             encoding="utf-8", errors="replace").stdout
        try:
            return json.loads(out or "[]")
        except ValueError:
            return []

    def watch_ci(self, branch):
        """As ultrasprint, but a docs-only head waits for the early CI run of its last code commit first, and a head
        with code (a golden PNG counts) changed since the last run and no run of its own gets one from the driver
        (W9c, G16: the fix step pushed the golden commit without CI and an LLM call had to start it)."""
        sha = self.git("rev-parse", branch)
        listed = self.list_runs(branch)
        if not any(r["headSha"] == sha for r in listed):
            stale = True  # no earlier run on this branch, or code changed since it
            for run_sha in dict.fromkeys(r["headSha"] for r in listed):
                if subprocess.run(["git", "merge-base", "--is-ancestor", run_sha, sha], cwd=us.ROOT).returncode:
                    continue
                if self.git("diff", "--name-only", run_sha, sha, "--", ".", ":(exclude)docs", ":(exclude,glob)**/*.md"):
                    break  # code changed since: that run does not count
                stale = False
                for r in (r for r in listed if r["headSha"] == run_sha and r["status"] != "completed"):
                    self.log(f"CI: waiting for the early run {r['databaseId']} (only docs changed since)")
                    try:
                        subprocess.run(["gh", "run", "watch", str(r["databaseId"]), "--interval", "30"], cwd=us.ROOT,
                                       capture_output=True, timeout=us.CI_MINUTES * 60)
                    except subprocess.TimeoutExpired:
                        pass  # ultrasprint's own watch reports it
                break
            if stale:
                time.sleep(20)  # a run the fix step just started can take a few seconds to show up
                if not any(r["headSha"] == sha for r in self.list_runs(branch)):
                    self.early_ci(None, branch, "CI for the head")
        return super().watch_ci(branch)

    # --- 8. fixer: DeepSeek; a big fix goes to Opus ---
    def set_worker(self, plan):
        """A fix plan runs the fixer; during a fix run self.worker already is the fixer (or its fallback)."""
        if "-fix" not in plan.name or self.fixing:
            return super().set_worker(plan)
        saved, self.worker = self.worker, self.fixer
        try:
            super().set_worker(plan)
        finally:
            self.worker = saved

    def runner(self, plan, start_at=None, resume=False):
        if "-fix" not in plan.name and plan.exists():  # the build worker runs each task once (user decision 2026-10-27)
            d = json.loads(plan.read_text(encoding="utf-8"))
            if not d.get("one_try"):
                plan.write_text(json.dumps({**d, "one_try": True}, indent=1), encoding="utf-8")
        if "-fix" not in plan.name or self.fixing:
            return super().runner(plan, start_at, resume)
        saved, self.worker, self.fixing = self.worker, self.fixer, True  # a fallback inside switches the fixer
        try:
            return super().runner(plan, start_at, resume)
        finally:
            self.fixer, self.worker, self.fixing = self.worker, saved, False

    def orchestrate(self, prompt, phase, resume=None, model=None, effort=None):
        r = super().orchestrate(prompt, phase, resume, model, effort)
        m = BIGFIX_RE.search(r["text"] or "")
        if r["error"] or not m:
            return r
        sn = m[1]
        done = self.step_in(sn, self.sprint_branch(sn), f"the fix is too big for the fixer: {m[2].strip()}",
                            BIGFIX_TASK.format(findings=us.TEMP / f"eatspot-oc-{sn}-findings.md", sn=sn,
                                               worker=self.worker), push=True)
        return {"text": f"(the superior did the fix: {done})\nULTRA: READY {sn}", "sid": r["sid"], "error": None}

    # --- 11. Inspector: also rates the whole mode ---
    def inspect(self, sn, first_line, first_call, d):
        super().inspect(sn, first_line, first_call, d)
        if self.inspector:
            t = threading.Thread(target=self.record_rating, args=(sn, self.inspector, d), daemon=True)
            t.start()
            self.raters.append(t)

    def record_rating(self, sn, inspector, d):
        """The Inspector's mode rating of sn (its score for SUMMARY) and its gap lines into GAPS (user decision
        2026-10-27: one short file, Pending and Fixed, instead of the full rating appended per sprint)."""
        inspector.join(us.INSPECT_MINUTES * 2 * 60)
        f = self.out / f"{self.stamp}-inspect-{sn}.md"
        text = f.read_text(encoding="utf-8") if f.exists() else ""
        m = RATING_RE.search(text)
        body = m[1].strip() if m else "(no rating: the Inspector gave none)"
        score = re.search(r"Overall:\s*\**\s*(\d+(?:\.\d+)?)", body)
        d["mode"] = float(score[1]) if score else None
        g = GAPS_RE.search(text)
        if g:
            with self.lock:
                update_gaps(sn, g[1])
        gap =re.search(r"Flow gaps open:[ \t]*(.*?)(?:\n\s*\n|\Z)", body, re.S)
        top = next((x for x in (gap[1].splitlines() if gap else []) if x.strip()), "-")
        top = re.sub(r"^[-*\d.)\s]+", "", top).replace("|", "/")[:140] or "-"
        overall = f"{d['mode']:g}" if score else "-"
        with self.lock:
            self.summary_rows.append(f"| {datetime.now():%Y-%m-%d} | {sn} | {d['worker']} | {d['min']} | {overall} | "
                                     f"{top} |")
        self.log(f"mode rating {sn}: {d['mode'] if score else 'none'}/10; gaps {'updated' if g else 'not given'} "
                 f"({GAPS.name})")

    def apply_pending(self, wait=False):
        super().apply_pending(wait)
        if wait:
            for t in self.raters:
                t.join(us.INSPECT_MINUTES * 2 * 60)
        self.commit_ratings()

    def commit_ratings(self):
        """Commit the new rating rows to SUMMARY on main (clean tree, [skip ci]); otherwise keep them for later."""
        with self.lock:
            rows, self.summary_rows = self.summary_rows, []
        if not rows:
            return
        if self.no_merge or self.branch() != "main" or self.git("status", "--porcelain", "--untracked-files=no"):
            with self.lock:
                self.summary_rows = rows + self.summary_rows
            return
        text = SUMMARY.read_text(encoding="utf-8") if SUMMARY.exists() else SUMMARY_HEAD
        SUMMARY.write_text(text.rstrip("\n") + "\n" + "\n".join(rows) + "\n", encoding="utf-8", newline="\n")
        rel = SUMMARY.relative_to(ROOT).as_posix()
        self.git("add", "--", rel)
        self.git("commit", "-m", f"autosprint: mode ratings ({len(rows)} sprints) [skip ci]")
        self.log(f"mode ratings committed: {self.git('log', '-1', '--format=%h %s')}")

    def report(self):
        for t in self.raters:
            t.join(us.INSPECT_MINUTES * 2 * 60)
        self.commit_ratings()
        text = super().report()
        rated = [d for d in self.done if d.get("mode") is not None]
        if rated:
            avg = sum(d["mode"] for d in rated) / len(rated)
            text += (f"\nAutosprint mode rating: {', '.join(f'{d['sn']} {d['mode']:g}' for d in rated)}; run average "
                     f"{avg:.1f}/10. Flow gaps (Pending and Fixed): {GAPS}")
        else:
            text += f"\nAutosprint mode rating: none this run (Inspector off or no rating). Gaps: {GAPS}"
        (self.out / f"{self.stamp}-report.md").write_text(text + "\n", encoding="utf-8")
        return text

    def preflight(self):
        super().preflight()
        if not shutil.which("opencode"):
            self.log("pre-flight: opencode not found: the drafter falls back to Opus planning, the reviewer and "
                     "the fixer to Sonnet low")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("range", help="e.g. S07-S09, S07 = S07 and all its splits, S08a = that part only, W7-W8")
    ap.add_argument("--dry-run", action="store_true", help="check and show the next sprint; call no model")
    ap.add_argument("--no-inspect", action="store_true", help="skip the Inspector after each close")
    ap.add_argument("--inspect-report", action="store_true", help="Inspector reports only; it edits no rule file")
    ap.add_argument("--no-draft", action="store_true", help="do not draft the next sprint during the build")
    ap.add_argument("--no-merge", action="store_true",
                    help="worktree mode: never touch main, stop at 'ready to merge' (automatic in a linked git worktree)")
    ap.add_argument("--auto-merge", action="store_true", help="no-merge mode only: merge each approved sprint into main")
    ap.add_argument("--draft", action="store_true", help="no-merge mode only: draft the next sprint (off by default)")
    ap.add_argument("--area", choices=("restaurant_app", "customer_app"),
                    help="app of a W/C sprint (default: read from its index row)")
    args = ap.parse_args()
    try:
        args.first, args.last = us.parse_range(args.range)
    except ValueError as e:
        ap.error(str(e))
    args.worker = WORKER
    args.no_merge = args.no_merge or us.is_linked_worktree(us.ROOT)
    if args.no_merge:
        us.TEMP = us.TEMP / f"ultra-{us.worktree_tag(us.ROOT)}"  # never shares temp files with the main folder
        us.TEMP.mkdir(parents=True, exist_ok=True)
        args.no_draft = args.no_draft or not args.draft
    configure()
    run = AutoRun(args)
    if not args.dry_run:  # keep the PC awake
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    outcome = f"{args.first}-{args.last} done"
    try:
        run.main()
        code = 0
    except us.Stop as e:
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
    notify("Autosprint", f"{outcome}, {len(run.done)} sprints closed"[:250], warn=code != 0)
    sys.exit(code)


if __name__ == "__main__":
    main()
