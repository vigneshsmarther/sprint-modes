"""Ultrapixel: run a range of Track B / C Pixel Loop sprints end to end, with Opus as Code Director.

Usage (from the track folder, D:\\tablebooking-customer or D:\\tablebooking-restaurant):
    python tools/ultrapixel.py <mode> <from>-<to> [--runner claude2|claude] [--dry-run]
    e.g. python tools/ultrapixel.py qoder C2-C5 --runner claude2

mode: opencode = /run-pixel-sprint (OpenCode DeepSeek), sonnet = /run-pixel-20-sprint (Claude-only team),
      qoder = /run-pixel-qoder (DeepSeek-Flash in Qoder).
Range: sprint numbers, inclusive. Splits are part of their number: C2-C5 covers C2a, C2b, C3a ... C5c;
one number (C3) runs C3 and every split the planner makes of it (C3a, C3b, C3c).

Per sprint (the progress file's Sprint index is the truth; the skill picks its first row that is not Closed):
1. The orchestrator (Sonnet medium, headless `claude -p`, on the --runner account) runs the skill up to
   step 7 and ends with `ULTRA: READY XN`.
2. The Code Director (Opus high, headless, always the main $200 account ~/.claude) reviews it read-only
   and sends `fix NN: <note>` into the same orchestrator session (max MAX_FIX notes), or approves.
   On approval a fresh orchestrator session closes and merges into the track branch (`ULTRA: CLOSED XN`).
3. Anything else (error, timeout, no status line, BLOCKED, wrong branch) -> the Director in recovery mode
   (edit tools) fixes the cause, then a fresh orchestrator session continues the sprint (max MAX_RECOVER).
A plan limit on either account pauses the loop (LIMIT_WAIT_MIN steps, up to LIMIT_MAX_HOURS) and resumes.
Never merges to main, never pushes. Re-running the same command after a stop continues from the progress file.
Progress: tools/ultrawatch.py adds a line per step (subagent, task, review, fixer, commit) from the
session files, so the terminal shows what runs; it costs no tokens.
Before each gate the driver runs the sprint's own test files and gives the result to the Director.
A pre-flight check (disk, Flutter, the worker tool, both accounts logged in, clean tree) runs first, also in
--dry-run. During a real run the PC is kept awake, and a Windows pop-up shows the outcome at the end.
Approval closes the sprint in a fresh small session (a resumed one re-loads the whole context: C3b's close
cost as much as its build). A worker that cannot run (BLOCKED ... WORKER) makes that sprint fall back to
/run-pixel-20-sprint once.
Log: review/ultra/<start time>.md, plus every call's raw output; at the end <start time>-report.md lists
each closed sprint (Covers line, mode, minutes, task minutes, first-pass FAILs, fix notes, recoveries,
Director minutes, list cost per role) and the next open sprint. Exit 0 = range done, 2 = stopped for the user.
After each close the Inspector (Opus medium, $200 account) reviews that sprint's log, files and the run's earlier
inspections for mistakes and lost minutes and writes review/ultra/<start time>-inspect-XN.md. Apply mode (default
from C12): it also writes up to 3 fixes as EDIT blocks for the rule files (INSPECT_FILES: lessons, visual review,
the pixel skills); it stays read-only (headless runs cannot edit .claude/), and the driver applies them in one commit
on the track branch, or none if one names another file, misses its text or breaks a rule cap. It never stops the run; --inspect-report makes it report only, --no-inspect turns it off.
"""
import argparse
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import ultrawatch  # noqa: E402

CLAUDE = str(Path.home() / ".local" / "bin" / "claude.exe")
ACCOUNTS = {"claude": None, "claude2": str(Path.home() / ".claude-account2")}  # CLAUDE_CONFIG_DIR per account
SKILLS = {"opencode": "run-pixel-sprint", "sonnet": "run-pixel-20-sprint", "qoder": "run-pixel-qoder"}
FALLBACK = "run-pixel-20-sprint"  # a sprint whose worker tool cannot run goes on with Haiku workers
FLUTTER = Path("C:/src/flutter/bin/flutter.bat")
QODER = Path.home() / ".qoder" / "bin" / "qodercli" / "qodercli.exe"
MIN_FREE_GB = 5
TRACKS = {"B": ("track/customer-ui", "docs/plan/progress-customer.md", "customer_app"),
          "C": ("track/restaurant-ui", "docs/plan/progress-restaurant.md", "restaurant_app")}
ORCH_MODEL, ORCH_EFFORT = "sonnet", "medium"     # the skills' step 0 model
DIRECTOR_MODEL, DIRECTOR_EFFORT = "opus", "high"  # user decision 2026-10-20: Opus 5.5 high, $200 account
INSPECT_MODEL, INSPECT_EFFORT, INSPECT_MINUTES = "opus", "medium", 15  # user decision 2026-10-20
# apply mode (user decision 2026-10-20, after the C8-C11 run): the Inspector may edit only these rule files
INSPECT_FILES = ["docs/sprints/app-worker-lessons.md", "docs/sprints/app-visual-lessons.md",
                 "docs/sprints/app-visual-review.md", ".claude/skills/run-pixel-sprint/SKILL.md",
                 ".claude/skills/run-pixel-qoder/SKILL.md", ".claude/skills/run-pixel-20-sprint/SKILL.md"]
RULE_CAPS = {"docs/sprints/app-worker-lessons.md": 40, "docs/sprints/app-visual-lessons.md": 30}
SPRINT_MINUTES = 150     # one orchestrator call; a sprint should take 30-40 min
DIRECTOR_MINUTES = 30
TEST_MINUTES = 15        # the driver runs the sprint's own tests before the gate
MAX_FIX = 2              # Director fix notes per sprint, then stop for the user
MAX_RECOVER = 2          # Director recoveries per sprint, then stop for the user
LIMIT_WAIT_MIN, LIMIT_MAX_HOURS = 15, 8
LIMIT_RE = re.compile(r"usage limit|hit your limit|rate.?limit|limit reached|limit will reset|overloaded|\b429\b", re.I)
ULTRA_RE = re.compile(r"ULTRA:\s*(READY|CLOSED|BLOCKED)\s+([BC]\d+[a-z]?)\b[ \t]*(.*)")
VERDICT_RE = re.compile(r"(?:VERDICT|VERIFY):\s*(APPROVE|FIX|STOP|RESUME|REPORT)\b[ \t:]*(.*)")
GATE_TOOLS = ["Read", "Glob", "Grep", "Bash(git log:*)", "Bash(git diff:*)", "Bash(git show:*)", "Bash(git status:*)"]
# The Inspector stays read-only: headless dontAsk denies every edit under .claude/ (C12), so it writes EDIT blocks
# and the driver applies them (apply_edits)
EDIT_RE = re.compile(r"^EDIT (\S+)\n<<<OLD\n(.*?)\n===\n(.*?)\n?>>>NEW$", re.S | re.M)  # empty new text = delete
MARKER_RE = re.compile(r"^(EDIT |<<<OLD|===$|>>>NEW)", re.M)  # a block that ran into the next one (C12b)
NO_PUSH = ["Bash(git push:*)"]

ULTRA_RULES = """ULTRAPIXEL MODE (headless, run by tools/ultrapixel.py). No user is present and no one can answer questions.
- Run the sprint as the skill says, up to step 7. Do not ask questions: make the sensible choice and note it in the sprint file.
- At step 7 do not wait for the user: fill section 4, then end your reply. The Code Director (Opus) reviews the sprint and answers in this session with `approve XN` or `fix NN: <note>`, as the user would.
- Never merge to main, never push.
- A `fix NN` note about a cut, clipped or wrapped label: check it on the regenerated PNG at 402 and 320, and measure the text's natural width (TextPainter), never the clipped box (C5 reported a cut label as fixed).
- Every open item for Track A in section 4 also gets a row in the progress file's "Requests to Track A" table (C5's 320 label item was lost).
- At step 8, start section 5 Closure with one line `Covers: <what this sprint built, max 20 plain words>` (the run report lists it).
- The LAST line of every reply must be exactly one of:
  ULTRA: READY XN              (step 7 reached, waiting for approval)
  ULTRA: CLOSED XN             (step 8 done, merged into the track branch)
  ULTRA: BLOCKED XN <reason>   (you cannot go on)
  If the worker tool cannot run (it fails to start, or MODEL CHECK FAIL twice), end with: ULTRA: BLOCKED XN WORKER <reason>"""

GATE_PROMPT = """You are the Code Director: the final gate of the Pixel Loop in {root} (track {track}). The orchestrator (Sonnet) finished sprint {xn} up to step 7 and waits for approval. This is the user's approval step: the user approved about 95% of sprints as they were.
Orchestrator's reply (end):
<<<
{reply}
>>>
The driver ran this sprint's own test files just now:
<<<
{tests}
>>>
Check, read only:
0. Tests: any failure, or no test file at all → never APPROVE (FIX with the failing test, or STOP).
1. docs/sprints/{xn}-*.md: the Plan's ACs, section 3 worker flags, section 4 verdicts and open items.
2. Screen sprint: review/{xn}/review-summary.md (every screen PASS, the full suite after fixes). For each screen that failed the first pass or has an accepted difference, open its golden and the design PNG and compare them yourself (C6/C7 gates took 0.6 min). Widget sprint (no screens): open at least one of this sprint's gallery golden PNGs (the most complex widget) and compare it with the design spec (KIT.md section or components/specimen.html); look at more when a worker flag leaves a doubt.
3. `git diff --stat {track}...HEAD`: only the app folder and the sprint's docs; no `failures/` images, no main/design/backend/pubspec/CI edits.
4. Section 4 open items: does any block a static UI demo? A label cut, clipped or overflowing at 320 or 402 is either fixed or an open item for Track A; each open item for Track A must have a row in docs/plan/progress-*.md "Requests to Track A", else FIX.
Copy that differs from the artboard (yours or the sprint's) must have a row in docs/plan/progress-*.md "Design questions for the user" (C7 changed the payment hint), else FIX.
Approve when the sprint meets its ACs and nothing open blocks the demo. Do not ask for anti-aliasing, moves under 2 px, or items already listed as Track A requests or design questions.
The LAST line of your reply must be exactly one of:
VERDICT: APPROVE
VERDICT: FIX <NN-name>: <one-line note for the fixer>
VERDICT: STOP <what the user must decide>"""

INSPECT_PROMPT = """You are the Inspector of the Pixel Loop in {root} (track {track}). Sprint {xn} just closed ({mins} min, {fixes} Director fix notes, {recoveries} recoveries). The next sprint starts after you. Your job: find what cost time or quality in {xn}, and propose the smallest fix so the next sprints run smoother. {mode_rule}
Earlier inspections of this run (read them: a gap seen in 2 sprints is a pattern and comes first; do not repeat a fix already applied): {earlier}
The driver's log of {xn} (one line per step; times are HH:MM):
<<<
{log}
>>>
Read as needed (read only): docs/sprints/{xn}-*.md (plan, worker flags, section 4, closure, worker rating), review/{xn}/review-summary.md and its *-review.txt / *-fix.txt, these raw call outputs of {xn} (the gate replies are inside): {calls}; the rules the team follows: .claude/skills/{skill}/SKILL.md, docs/sprints/app-worker-lessons.md, docs/sprints/app-visual-lessons.md, docs/sprints/app-visual-review.md, tools/ultrapixel.py (ULTRA_RULES, GATE_PROMPT).
Look for, by role: worker (misses, retries), orchestrator (repeated or failed commands, red suites, slow planning, idle waits), reviewer (false FAILs, misses the Director found), fixer (fixes that broke tests or were reverted), Director (shallow or wrong gate), driver (a wrong log line, a missing step). Count minutes from the log. Skip what a rule already covers and was followed; skip anti-aliasing and moves under 2 px.
Write in plain short sentences:
## {xn} inspection
| # | Role | Gap | Evidence (log time or file:line) | Min lost | Fix (file + the exact rule or change) | Confidence |
Then `Top fix:` the one change with the best saving, and `Not worth fixing:` items you rejected and why. Max 5 gaps; no gap: write "No gaps." Prefer an edit to a lessons file, a skill step or a review rule over a tool change; never propose more than 40 rules in a lessons file (merge rules instead).
{apply_rule}
The LAST line must be exactly: VERDICT: REPORT <n> gaps, about <m> min lost, <k> applied"""

INSPECT_REPORT_ONLY = "REPORT ONLY: change nothing (write `applied 0`)."
INSPECT_APPLY = "APPLY MODE: after the report you write the fixes as EDIT blocks; the driver applies and commits them (the rules below)."
INSPECT_APPLY_RULES = """Apply (after the report): write EDIT blocks for up to 3 gaps with confidence high or medium, and only in these files: {files}.
- The smallest edit: extend or merge an existing rule or step before you add one. One line per rule, with the sprint id ({xn}). Keep the caps: app-worker-lessons.md at most 40 rules, app-visual-lessons.md at most 30 (merge two rules to make room).
- You have no edit tool: do not try to edit or commit. Write each edit as this block, at the start of a line, after the report and before the VERDICT line:
EDIT <file path from the list>
<<<OLD
<exact text copied from the file; it must occur exactly once>
===
<the new text>
>>>NEW
To delete a line, put it in OLD with the line before it, and only that line before it in the new text.
- In the table, end the Fix cell of each applied gap with `APPLIED`. A fix that needs another file (a tool, app code, a Track A widget) goes under `For the user:` with the file and the change.
The driver applies all blocks in one commit, or none: a file outside the list, an OLD text not found exactly once, or a cap broken rejects all of them."""

RECOVER_PROMPT = """You are the Code Director of the Pixel Loop in {root} (track {track}, skill /{skill}). The automated loop broke at sprint {xn}: {problem}
Orchestrator's last reply (end):
<<<
{reply}
>>>
git: branch {branch}
{status}
Find the cause and fix it so the loop can go on from where it stopped; a fresh orchestrator session then continues the sprint from the progress file.
- Fix the smallest thing (repo state, a red test, a broken tool or skill step). Do not do the sprint's remaining work yourself.
- Obey the skill's "Never" list (.claude/skills/run-pixel-sprint/SKILL.md). Never edit or merge main, never push. Stage files by name. Commit as `{xn}: director fix - <what>`.
- A plan limit, a design question, missing Track A work or any choice the user must make: do not guess, stop.
The LAST line of your reply must be exactly one of:
VERDICT: RESUME <one line: what you fixed>
VERDICT: STOP <what the user must decide>"""


class Stop(Exception):
    pass


class Run:
    def __init__(self, args):
        self.args, self.skill = args, SKILLS[args.mode]
        self.letter = args.first[0]
        self.track, self.progress, self.app = TRACKS[self.letter]
        self.out = ROOT / "review" / "ultra"
        self.out.mkdir(parents=True, exist_ok=True)
        self.stamp = datetime.now().strftime("%Y%m%d-%H%M")
        self.logfile = self.out / f"{self.stamp}.md"
        self.calls, self.done, self.watcher = 0, [], None
        self.lines = []  # this run's log lines; a sprint's slice goes to the Inspector
        self.tasks, self.cost = {}, {}  # per sprint: task -> [start, end]; role -> [minutes, list $]
        self.cur = None  # the sprint in progress; every log line carries it

    def log(self, line):
        line = f"{datetime.now():%H:%M} {self.cur + ' ' if self.cur else ''}{line}"
        try:
            print(line, flush=True)
        except OSError:  # console or pipe gone; the log file still gets the line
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
        """Sprint index rows of the progress file: [(id, number, status)]."""
        text = (ROOT / self.progress).read_text(encoding="utf-8").split("## Sprint index", 1)[1].split("\n## ", 1)[0]
        out = []
        for line in text.splitlines():
            m = re.match(r"\|\s*\[?([BC])(\d+)([a-z]?)\]?(?:\([^)]*\))?\s*\|", line)
            if m:
                out.append((f"{m[1]}{m[2]}{m[3]}", int(m[2]), line.rstrip().rstrip("|").rsplit("|", 1)[1].strip()))
        return out

    def next_row(self):
        return next((r for r in self.rows() if r[2] != "Closed"), None)

    def status_of(self, xn):
        return next((r[2] for r in self.rows() if r[0] == xn), None)

    # --- claude calls ---
    def claude(self, role, account, prompt, model, effort, minutes, resume=None, tools=None, persist=True):
        """One headless call; waits out plan limits. Returns dict(text, sid, error)."""
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
        if ACCOUNTS[account]:
            env["CLAUDE_CONFIG_DIR"] = ACCOUNTS[account]
        waited = 0
        while True:
            cmd = [CLAUDE, "-p", prompt, "--model", model, "--effort", effort, "--output-format", "json"]
            cmd += ["--permission-mode", "dontAsk", "--strict-mcp-config", "--allowedTools", *tools] if tools \
                else ["--permission-mode", "auto"]
            cmd += ["--disallowedTools", *NO_PUSH]
            if resume:
                cmd += ["--resume", resume]
            if not persist:
                cmd += ["--no-session-persistence"]
            self.calls += 1
            raw = self.out / f"{self.stamp}-{self.calls:02d}-{role}.json"
            start = time.time()
            p = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")
            try:
                out, err = p.communicate(timeout=minutes * 60)
                timed_out = False
            except subprocess.TimeoutExpired:
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)  # qodercli, flutter too
                out, err = p.communicate()
                timed_out = True
            raw.write_text(out + "\n--- stderr ---\n" + err, encoding="utf-8")
            try:
                d = json.loads(out[out.index("{"):])
            except ValueError:
                d = {}
            text = d.get("result") or ""
            sid = d.get("session_id") or resume
            error = "timed out" if timed_out else ("error" if d.get("is_error") or not d else None)
            mins = round((time.time() - start) / 60, 1)
            c = self.cost.setdefault(role, [0, 0])
            c[0] += mins
            c[1] += d.get("total_cost_usd", 0) or 0
            self.log(f"{role} ({account}): {mins} min, {d.get('num_turns')} turns, "
                     f"${d.get('total_cost_usd', 0):.2f} list{', ' + error if error else ''}")
            if error and not timed_out and LIMIT_RE.search(text + err[-2000:]):
                if waited >= LIMIT_MAX_HOURS * 60:
                    raise Stop(f"{account} plan limit did not reset in {LIMIT_MAX_HOURS} h")
                self.log(f"{account} plan limit: waiting {LIMIT_WAIT_MIN} min")
                time.sleep(LIMIT_WAIT_MIN * 60)
                waited += LIMIT_WAIT_MIN
                if sid and persist:  # continue the stopped session, not a new one
                    resume, prompt = sid, "The plan limit has reset. Continue where you stopped.\n\n" + ULTRA_RULES
                continue
            return {"text": text, "sid": sid, "error": error and f"{error}: {(text or err).strip()[-400:]}"}

    def orchestrate(self, prompt, resume=None, role="orchestrator"):
        return self.claude(role, self.args.runner, prompt, ORCH_MODEL, ORCH_EFFORT, SPRINT_MINUTES, resume)

    def director(self, role, prompt, tools=None):
        r = self.claude(role, "claude", prompt, DIRECTOR_MODEL, DIRECTOR_EFFORT, DIRECTOR_MINUTES,
                        tools=tools, persist=False)
        found = VERDICT_RE.findall(r["text"])
        if r["error"] or not found:
            raise Stop(f"Director {role} gave no verdict ({r['error'] or 'no VERDICT line'}); see {self.out}")
        verdict, note = found[-1]
        self.log(f"Director {role}: {verdict} {note}".rstrip())
        return verdict, note.strip()

    def sprint_tests(self):
        """Run the test files this sprint added or changed (0 tokens); the result goes to the gate."""
        files = [f.split("/", 1)[1] for f in self.git("diff", "--name-only", f"{self.track}...HEAD", "--",
                                                      f"{self.app}/test").splitlines() if f.endswith("_test.dart")]
        if not files:
            return "No test file was added or changed in this sprint."
        cmd = [sys.executable, str(ROOT / "tools" / "quiet_test.py"), "flutter", "test", "--no-pub", *files]
        try:
            p = subprocess.run(cmd, cwd=ROOT / self.app, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=TEST_MINUTES * 60)
            out = (p.stdout + p.stderr).strip()[-2500:]
        except subprocess.TimeoutExpired:
            out = f"TIMED OUT after {TEST_MINUTES} min"
        except OSError as e:
            out = f"could not run: {e}"
        self.log(f"sprint tests ({len(files)} files): {(out.splitlines() or [''])[0][:150]}")
        return f"{len(files)} files: {' '.join(files)}\n{out}"

    def covers(self, xn):
        """The sprint file's `Covers:` line, else its index title."""
        for f in (ROOT / "docs" / "sprints").glob(f"{xn}-*.md"):
            m = re.search(r"Covers:\**\s*(.+)", f.read_text(encoding="utf-8"))
            if m:
                return m[1].strip()
        row = next((line for line in (ROOT / self.progress).read_text(encoding="utf-8").splitlines()
                    if re.match(rf"\|\s*\[?{xn}\]?[(|\s]", line)), "")
        return row.split("|")[2].strip() if row.count("|") > 3 else "(no Covers line)"

    def on_event(self, text):
        """A watcher line: log it and note task start/end times for the report."""
        self.log(f"  {text}")
        for part in text.split("; "):
            m = re.search(r"\bT(\d+)\b", part)
            if not m:
                continue
            t = f"T{m[1]}"
            if re.match(r"(pixel-worker started|Qoder task T\d+ started)", part):
                self.tasks.setdefault(t, [time.time(), None])
            elif t in self.tasks and (part.endswith(" finished") or re.match(r"Qoder task T\d+ checked", part)):
                self.tasks[t][1] = time.time()

    def first_pass(self, xn):
        """Round-1 FAILs from review/XN/review-summary.md (screen sprints), else '-'."""
        f = ROOT / "review" / xn / "review-summary.md"
        m = re.search(r"First pass:\s*(\d+/\d+)", f.read_text(encoding="utf-8")) if f.exists() else None
        return m[1] if m else "-"

    def report(self):
        """review/ultra/<stamp>-report.md: one row per closed sprint, then the totals and next open sprint (0 tokens)."""
        nxt = self.next_row()
        lines = [f"# Ultrapixel report {self.stamp} (/{self.skill} {self.args.first}-{self.args.last})", "",
                 "| Sprint | Covers | Mode | Min | Tasks (min) | First-pass FAIL | Fix notes | Recoveries | Director min | List $ by role |",
                 "|---|---|---|---|---|---|---|---|---|---|"]
        lines += [f"| {d['xn']} | {d['covers']} | {d['mode']} | {d['min']} | {d['tasks']} | {d['first']} | {d['fixes']} | "
                  f"{d['recoveries']} | {d['director']} | {d['cost']} |" for d in self.done] or ["| - | no sprint closed |"]
        lines += [f"- {d['xn']} Inspector: {d['inspect']} ({self.stamp}-inspect-{d['xn']}.md)"
                  for d in self.done if d.get("inspect")]
        total = sum(d["min"] for d in self.done)
        build = sum(d["build"] for d in self.done)
        lines += ["", f"Total: {len(self.done)} sprints, {total} min"
                      + (f" ({round(100 * build / total)}% plan and build, {100 - round(100 * build / total)}% review, fixes "
                         f"and close)" if total else "") + f". Next open sprint: {nxt[0] if nxt else 'none'}.",
                  f"Log: {self.logfile}"]
        text = "\n".join(lines)
        (self.out / f"{self.stamp}-report.md").write_text(text + "\n", encoding="utf-8")
        return text

    def inspect(self, xn, first_line, first_call, d):
        """Inspector after a close: review/ultra/<stamp>-inspect-XN.md; in apply mode the driver applies its EDIT
        blocks to the rule files on the track branch (apply_edits). Never stops the run."""
        apply = not self.args.inspect_report
        try:
            calls = " ".join(str(f) for n in range(first_call + 1, self.calls + 1)
                             for f in self.out.glob(f"{self.stamp}-{n:02d}-*.json")) or "(none)"
            earlier = " ".join(str(self.out / f"{self.stamp}-inspect-{e['xn']}.md") for e in self.done[:-1]
                               if e.get("inspect")) or "(none)"
            prompt = INSPECT_PROMPT.format(
                root=ROOT, track=self.track, xn=xn, mins=d["min"], fixes=d["fixes"], recoveries=d["recoveries"],
                log="\n".join(self.lines[first_line:])[-12000:], calls=calls, skill=self.skill, earlier=earlier,
                mode_rule=INSPECT_APPLY if apply else INSPECT_REPORT_ONLY,
                apply_rule=INSPECT_APPLY_RULES.format(files=", ".join(INSPECT_FILES), xn=xn) if apply else "")
            r = self.claude("inspect", "claude", prompt, INSPECT_MODEL, INSPECT_EFFORT, INSPECT_MINUTES,
                            tools=GATE_TOOLS, persist=False)
            found = VERDICT_RE.findall(r["text"])
            f = self.out / f"{self.stamp}-inspect-{xn}.md"
            f.write_text(r["text"] + "\n", encoding="utf-8")
            d["inspect"] = found[-1][1].strip() if found and found[-1][0] == "REPORT" else (r["error"] or "no verdict")
            self.log(f"Inspector {xn}: {d['inspect']} ({f.name})")
            if apply:
                self.apply_edits(xn, r["text"])
        except Exception as e:  # the Inspector must never stop the loop
            self.log(f"Inspector {xn} failed: {e!r}")

    def apply_edits(self, xn, text):
        """Apply the Inspector's EDIT blocks to the rule files in one commit, or none of them."""
        blocks = EDIT_RE.findall(text.replace("\r\n", "\n"))
        if not blocks:
            return
        bad, new = [], {}
        if self.branch() != self.track:
            bad.append(f"branch {self.branch()}")
        if self.git("status", "--porcelain", "--untracked-files=no"):
            bad.append("the tree is not clean")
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
                bad.append(f"{p} would have {n} rules (cap {cap})")
        if bad:
            self.log(f"Inspector {xn} edits rejected: {', '.join(bad)}")
            return
        for p, body in new.items():
            (ROOT / p).write_bytes(body.encode("utf-8"))
        self.git("add", "--", *new)
        self.git("commit", "-m", f"inspector: {len(blocks)} rule fixes ({xn}) [skip ci]", "-m",
                 "Files: " + ", ".join(new))
        self.log(f"Inspector {xn} applied: {self.git('log', '-1', '--format=%h %s')}")

    def preflight(self):
        """Fail in seconds, before any model call, when the run could not get far."""
        for drive in ("C:/", "D:/"):
            if Path(drive).exists() and shutil.disk_usage(drive).free < MIN_FREE_GB * 2**30:
                raise Stop(f"pre-flight: {drive} has under {MIN_FREE_GB} GB free")
        if not FLUTTER.exists():
            raise Stop(f"pre-flight: {FLUTTER} is missing")
        if self.args.mode == "qoder" and not QODER.exists():
            raise Stop(f"pre-flight: {QODER} is missing (use mode sonnet)")
        if self.args.mode == "opencode" and not shutil.which("opencode"):
            raise Stop("pre-flight: opencode is not on PATH (use mode sonnet)")
        for account in {self.args.runner, "claude"}:  # `claude auth status` costs no tokens
            env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
            if ACCOUNTS[account]:
                env["CLAUDE_CONFIG_DIR"] = ACCOUNTS[account]
            out = subprocess.run([CLAUDE, "auth", "status"], env=env, capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=60).stdout
            if '"loggedIn": true' not in out:
                raise Stop(f"pre-flight: account {account} is not logged in")
        b = self.branch()
        if b != self.track and not b.startswith(f"sprint/{self.letter}"):
            raise Stop(f"pre-flight: wrong folder or branch: {ROOT} is on {b}, expected {self.track}")
        if self.git("status", "--short", "--untracked-files=no"):
            raise Stop("pre-flight: the worktree has uncommitted changes; commit or stash them first")
        self.log("pre-flight: OK")

    # --- one sprint ---
    def sprint(self, row):
        fixes = recoveries = 0
        skill, ready_at = self.skill, None
        self.tasks, self.cost = {}, {}
        first_line, first_call = len(self.lines), self.calls
        start = time.time()
        if self.branch().startswith(f"sprint/{self.letter}"):  # a restart mid-sprint (C12b logged 2 of ~45 min)
            first = self.git("log", "--reverse", "--format=%ct", f"{self.track}..HEAD").split()
            start = int(first[0]) if first else start
        r = self.orchestrate(f"/{skill}\n\nExpected next sprint: {row[0]}.\n\n{ULTRA_RULES}")
        sid = r["sid"]
        while True:
            found = ULTRA_RE.findall(r["text"])
            state, xn, extra = found[-1] if found else (None, row[0], "")
            self.cur = xn
            problem = None
            if r["error"]:
                problem = f"orchestrator session {r['error']}"
            elif not state:
                problem = "the orchestrator ended without an ULTRA status line"
            elif state == "READY":
                if not self.branch().startswith(f"sprint/{xn}-"):
                    problem = f"READY {xn} but the branch is {self.branch()}"
                else:
                    self.log(f"{xn} ready for review")
                    ready_at = ready_at or time.time()
                    verdict, note = self.director("gate", GATE_PROMPT.format(
                        root=ROOT, track=self.track, xn=xn, reply=r["text"][-3000:], tests=self.sprint_tests()),
                        GATE_TOOLS)
                    if verdict == "APPROVE":  # a fresh small session: resuming re-loads the whole context
                        r = self.orchestrate(f"/{skill}\n\nThe Code Director approved sprint {xn} (approve {xn}). "
                                             f"Do ONLY step 8 Close for {xn}; the sprint file and git hold the state."
                                             f"\n\n{ULTRA_RULES}", role="close")
                        continue
                    if verdict == "FIX" and fixes < MAX_FIX:
                        fixes += 1
                        r = self.orchestrate(f"fix {note}\n\n{ULTRA_RULES}", resume=sid)
                        sid = r["sid"] or sid
                        continue
                    raise Stop(f"{xn}: Director {verdict.lower()}: {note}" + (" (fix notes used up)" if verdict == "FIX" else ""))
            elif state == "CLOSED":
                if self.branch() == self.track and self.status_of(xn) == "Closed":
                    mins = round((time.time() - start) / 60)
                    self.log(f"{xn} CLOSED in {mins} min ({fixes} fix notes, {recoveries} recoveries); "
                             f"{self.track} at {self.git('log', '-1', '--format=%h %s')}")
                    tasks = ", ".join(f"{t} {round((e - s) / 60)}" for t, (s, e) in sorted(self.tasks.items()) if e)
                    gate = self.cost.get("gate", [0, 0])[0] + self.cost.get("recover", [0, 0])[0]
                    self.done.append({
                        "xn": xn, "covers": self.covers(xn), "mode": {v: k for k, v in SKILLS.items()}[skill], "min": mins,
                        "build": round(((ready_at or time.time()) - start) / 60), "tasks": tasks or "-",
                        "first": self.first_pass(xn), "fixes": fixes, "recoveries": recoveries,
                        "director": round(gate, 1),
                        "cost": ", ".join(f"{k} {v[1]:.2f}" for k, v in self.cost.items())})
                    if not self.args.no_inspect:
                        self.inspect(xn, first_line, first_call, self.done[-1])
                    return
                problem = f"CLOSED {xn} but the branch is {self.branch()} and its index status is {self.status_of(xn)}"
            elif extra.startswith("WORKER") and skill != FALLBACK:
                self.log(f"worker fallback: /{skill} -> /{FALLBACK} for {xn} ({extra})")
                skill = FALLBACK
                r = self.orchestrate(f"/{skill}\n\nContinue sprint {xn} from where it stopped; the earlier tasks are "
                                     f"committed. The previous worker tool could not run: {extra}\n\n{ULTRA_RULES}")
                sid = r["sid"]
                continue
            else:
                problem = f"the orchestrator is blocked: {extra}"
            self.log(f"{xn} loop broke: {problem}")
            if recoveries >= MAX_RECOVER:
                raise Stop(f"{xn}: {problem} (after {recoveries} Director recoveries)")
            recoveries += 1
            verdict, note = self.director("recover", RECOVER_PROMPT.format(
                root=ROOT, track=self.track, skill=self.skill, xn=xn, problem=problem, reply=r["text"][-3000:],
                branch=self.branch(), status=self.git("status", "--short")[:2000] or "(clean)"))
            if verdict != "RESUME":
                raise Stop(f"{xn}: {note}")
            r = self.orchestrate(f"/{skill}\n\nContinue sprint {xn} from where it stopped. The Code Director "
                                 f"fixed: {note}\n\n{ULTRA_RULES}")
            sid = r["sid"]

    def main(self):
        lo, hi = int(self.args.first[1:]), int(self.args.last[1:])
        self.log(f"Ultrapixel /{self.skill} {self.args.first}-{self.args.last}, orchestrator on {self.args.runner}, "
                 f"Director {DIRECTOR_MODEL} {DIRECTOR_EFFORT} on claude ($200)")
        self.preflight()
        while True:
            row = self.next_row()
            if not row or row[1] > hi:
                self.log(f"Range done. Next not-closed row: {row[0] if row else 'none'}")
                return
            if row[1] < lo:
                raise Stop(f"{row[0]} (before the range) is not closed; the skill always takes the first open row")
            self.cur = None
            self.log(f"Next: {row[0]} ({row[2]})")
            self.cur = row[0]
            if self.args.dry_run:
                return
            if not self.watcher:  # live progress lines from the session files (no tokens)
                self.watcher = ultrawatch.Watcher(self.args.runner, lambda text, _: self.on_event(text))
                self.watcher.start()
            self.sprint(row)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=SKILLS)
    ap.add_argument("range", help="e.g. C2-C5, or C3 = C3 and all its splits")
    ap.add_argument("--runner", choices=ACCOUNTS, default="claude2", help="orchestrator account")
    ap.add_argument("--dry-run", action="store_true", help="check and show the next sprint; call no model")
    ap.add_argument("--no-inspect", action="store_true", help="skip the Inspector after each close")
    ap.add_argument("--inspect-report", action="store_true", help="Inspector reports only; it edits no rule file")
    args = ap.parse_args()
    m = re.fullmatch(r"([BC]\d+)(?:-([BC]?\d+))?", args.range.upper())
    if not m:
        ap.error("range must look like C2-C5, or C3 for one sprint and its splits")
    args.first, args.last = m[1], m[1][0] + (m[2] or m[1]).lstrip("BC")
    run = Run(args)
    if not args.dry_run:  # keep the PC awake (the display may still turn off); closing the lid can still sleep it
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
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
    except Exception as e:  # the run is over; keep the exit code
        report = f"(report failed: {e!r}) log: {run.logfile}"
    try:
        print("\n" + report)
    except OSError:
        pass
    notify("Ultrapixel", f"{outcome}, {len(run.done)} sprints closed"[:250], warn=code != 0)
    sys.exit(code)


def notify(title, text, warn=False):
    """End alert: a banner and the terminal bell (seen in any terminal, e.g. herdr), plus a Windows toast
    for the desktop (the NotifyIcon balloon did not show on Windows 11). Never blocks or fails the run."""
    try:
        print(f"\a\n===== {title.upper()} {'STOPPED' if warn else 'DONE'} =====\n{text}\n", flush=True)
    except OSError:
        pass
    ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] "
          "| Out-Null; $x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
          "[Windows.UI.Notifications.ToastTemplateType]::ToastText02); $t = $x.GetElementsByTagName('text'); "
          "$t.Item(0).AppendChild($x.CreateTextNode($env:UPX_TITLE)) | Out-Null; "
          "$t.Item(1).AppendChild($x.CreateTextNode($env:UPX_TEXT)) | Out-Null; "
          "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
          "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe')"
          ".Show([Windows.UI.Notifications.ToastNotification]::new($x))")
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-Command", ps],
                         env={**os.environ, "UPX_TITLE": title, "UPX_TEXT": text},
                         creationflags=0x08000000)  # CREATE_NO_WINDOW
    except OSError:
        pass


if __name__ == "__main__":
    main()
