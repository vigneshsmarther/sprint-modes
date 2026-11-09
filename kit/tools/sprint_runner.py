"""Run the build phase of a /run-sprint-oc sprint without Opus: one DeepSeek session per task.

Usage: python tools/sprint_runner.py <plan.json> [--from T3] [--resume]
--resume: skip the tasks an earlier, stopped run of this plan passed (<out_dir>/<sprint>-progress.json).

plan.json (written by Opus after it writes the briefs):
{
  "sprint": "S06",
  "worker": "qoder",                                       (optional: a WORKERS key; /ultrasprint sets it. Without it,
                                                            the OpenCode worker runs with "model" below)
  "model": "opencode-go/deepseek-v4.1-flash#medium",      (optional, this is the default)
  "task_minutes": 12,                                      (optional; default none = a task runs until it
                                                            finishes. With a cap, a task over it is stopped)
  "out_dir": "C:/Users/intel/AppData/Local/Temp",          (optional, default %TEMP%)
  "tasks": [
    {"id": "T1", "brief": "<path to brief .md>",
     "verify": "php artisan test tests/Feature/XTest.php", "verify_cwd": "backend",
     "allowed": ["backend/app/**", "backend/tests/Feature/XTest.php"]},     (allowed: optional globs)
    ...
  ],
  "after": [{"cmd": "php artisan test tests/Feature/A.php tests/Feature/B.php", "cwd": "backend"},
            {"cmd": "pint-changed", "cwd": "backend"},
            {"cmd": "python tools/review_shots.py B5 test/screens/x_test.dart", "raw": true}]   (optional;
            raw = keep the command's own output, e.g. the "Review screenshots" section;
            "pint-changed" = Pint --test on the PHP files the sprint branch changed or added: checks run in
            Windows cmd, so a bash `$(...)` file list fails there (S09b))
}

Before T1 it stops if the repo, %TEMP% or home drive has under MIN_FREE_GB free. VERIFY is stopped
after VERIFY_MINUTES and each after-build check after AFTER_MINUTES (process tree killed, counted as FAIL).
For each task: fill `EARLIER TASKS:` from the earlier reports, start `opencode run --agent cc-worker`,
wait until the session is idle, then check model, new commit, allowed files and VERIFY (through
tools/quiet_test.py). A failed task gets ONE retry with the error; a second failure stops the run.
A task stopped at an optional task_minutes gets no retry; its uncommitted
edits are stashed (`git stash list`), so the orchestrator starts from a clean tree. Nothing is deleted. Writes <out_dir>/<sprint>-runner.md and .json; exit 0 = done, 2 = stopped.
Workers (/ultrasprint WORKER:<name>): opencode and qoder run DeepSeek; the claude ones run `claude -p` on the $200
account (sonnet, haiku) or the $20 account (sonnet2, haiku2). For qoder and claude the process end is the task end.
All of them get the run-sprint-qoder worker rules and deny list, and a git-level push block.
"""
import fnmatch
import json
import re
import os
import shutil
import subprocess
import sys
import socket
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# The pinned Flutter first on PATH for every command this process starts (workers, VERIFY, after-build checks), so a
# plain `flutter` never runs the other SDK in C:\src\flutter (W7e T1: "Invalid kernel binary format version
# (expected 138, found 130)", failed twice). /ultrasprint and /autosprint import this module, so their calls get it too.
FLUTTER_BIN = Path("C:/src/flutter-3.44.1/bin")
if FLUTTER_BIN.is_dir() and str(FLUTTER_BIN).lower() not in os.environ.get("PATH", "").lower().split(os.pathsep)[0]:
    os.environ["PATH"] = str(FLUTTER_BIN) + os.pathsep + os.environ.get("PATH", "")
DEFAULT_MODEL = "opencode-go/deepseek-v4.1-flash#medium"
IDLE_TIMEOUT_MIN = 60
VERIFY_MINUTES = 5   # one task's VERIFY (a few test files)
AFTER_MINUTES = 15   # each after-build check (the full suite, review_shots.py)
MIN_FREE_GB = 5      # B7d: a full C: made Flutter's compiler fail (errno 112) and stalled T1 to its cap
TASK_MINUTES = None  # user decision 2026-10-19 (B8a: T1 hit a 9 min cap twice): no task cap, run until done
PROCESS_MAX_MIN = 120  # qoder / claude workers without a task cap: a process still running after this is killed
QODER_IDLE_MIN = 5     # user decision 2026-10-21: a Qoder session that writes nothing this long is stopped
TEST_DB_PORT = 3307    # the Laragon MySQL 8.4 test server of backend/.env
TEST_DB_START = Path.home() / "mysql84-test" / "start.ps1"
ACCOUNT2 = str(Path.home() / ".claude-account2")
# user decision 2026-10-21: one WORKER is both the worker and the fixer
WORKERS = {
    "opencode": {"kind": "opencode", "model": "opencode-go/deepseek-v4.1-flash#high"},
    "muse": {"kind": "opencode", "model": "opencode-go/muse-spark-1.3-contributor#xhigh"},
    # /autopixel (user decision 2026-11-09): Beam Free, OpenCode id confirmed by the user; effort max
    "beam": {"kind": "opencode", "model": "opencode-go/beam-free#max"},
    # /autopixel builder and fixer (user decision 2026-11-09, replaces Muse Spark and DeepSeek): GPT 6 Luna high,
    # provider Deep AI Code; id and variant confirmed live (session export: deepai/gpt-6-luna, variant high)
    "luna": {"kind": "opencode", "model": "deepai/gpt-6-luna#high"},
    "qoder": {"kind": "qoder", "model": "DeepSeek-Flash", "effort": "high"},
    "sonnet": {"kind": "claude", "model": "sonnet", "effort": "high", "account": None},
    "haiku": {"kind": "claude", "model": "haiku", "effort": "high", "account": None},
    "sonnet2": {"kind": "claude", "model": "sonnet", "effort": "medium", "account": ACCOUNT2},
    "haiku2": {"kind": "claude", "model": "haiku", "effort": "high", "account": ACCOUNT2},
    # /autosprint (2026-10-26): Sonnet low builds on the $20 account; Sonnet low on $200 is the fallback
    "sonnet2low": {"kind": "claude", "model": "sonnet", "effort": "low", "account": ACCOUNT2},
    # /autopixel builder (user decision 2026-11-10; was Haiku 5.5 high `haiku2`)
    "sonnet2high": {"kind": "claude", "model": "sonnet", "effort": "high", "account": ACCOUNT2},
    "sonnetlow": {"kind": "claude", "model": "sonnet", "effort": "low", "account": None},
    # /autosprint trial (user decision 2026-10-27): Haiku medium builds on the $20 account from W9b
    "haiku2med": {"kind": "claude", "model": "haiku", "effort": "medium", "account": ACCOUNT2},
    # /autosprint (user decision 2026-10-31): Haiku xhigh builds on the $20 account (was haiku2med)
    "haiku2xhigh": {"kind": "claude", "model": "haiku", "effort": "xhigh", "account": ACCOUNT2},
}
RULES_DIR = REPO / ".claude" / "skills" / "run-sprint-qoder"  # worker rules + deny list, shared by qoder and claude
# W8e: the auto-mode shell denied the mutation restore, `flutter pub get` and golden refreshes; `git checkout` stays
# denied (it switches branches), so a mutation restores with `git restore <file>`
CLAUDE_ALLOW = ["Bash(git restore:*)", "Bash(flutter pub get:*)", "Bash(flutter test:*)",
                "Bash(/c/src/flutter-3.44.1/bin/flutter pub get:*)", "Bash(/c/src/flutter-3.44.1/bin/flutter test:*)"]
QODER = Path.home() / ".qoder" / "bin" / "qodercli" / "qodercli.exe"
QODER_CHECK = REPO / ".claude" / "skills" / "run-pixel-qoder" / "qoder-result.py"  # DeepSeek-Flash high check
CLAUDE = str(Path.home() / ".local" / "bin" / "claude.exe")
PUSH_BLOCK = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "remote.origin.pushurl",
              "GIT_CONFIG_VALUE_0": "blocked://worker-may-not-push"}


def find_opencode():
    """The real opencode.exe behind the npm .cmd shim: a .cmd would let cmd.exe mangle the brief's & | < > "."""
    shim = shutil.which("opencode")
    if shim and shim.lower().endswith(".cmd"):
        for rel in ("node_modules/@opencode/cli/bin/opencode.exe", "node_modules/opencode-ai/bin/opencode.exe"):
            exe = Path(shim).parent / rel
            if exe.exists():
                return str(exe)
    return shim or "opencode"


OPENCODE = find_opencode()


def sh(cmd, cwd=REPO, **kw):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          shell=not isinstance(cmd, list), **kw)


def head():
    return sh(["git", "rev-parse", "HEAD"]).stdout.strip()


def changed_paths(cwd=REPO):
    """Modified and untracked (not ignored) files, repo-relative."""
    return [line[3:].strip('"') for line in sh(["git", "status", "--porcelain", "-uall"], cwd=cwd).stdout.splitlines()
            if line]


def uncommitted(task, dirty_before, cwd=REPO):
    """Task files (its Allowed files, or any file without a list) left modified or untracked since the task started
    (W8a T1: a PASS with uncommitted files)."""
    allowed = task.get("allowed")
    return [f for f in changed_paths(cwd) if f not in dirty_before
            and (not allowed or any(fnmatch.fnmatch(f, g) for g in allowed) or split_of_allowed(f, allowed))]


def export(session_id):
    """{} while the OpenCode service is down or restarting (S06 T7: a half-written export crashed the runner)."""
    try:
        out = sh([OPENCODE, "session", "export", session_id], timeout=120).stdout
        return json.loads(out[out.index("{"):]) if "{" in out else {}
    except (ValueError, subprocess.TimeoutExpired, OSError):
        return {}


def wait_idle(session_id):
    """The task ends when the session's last message is idle, not when `opencode run` exits.
    Times out only after IDLE_TIMEOUT_MIN with no new message, so a session that resumes after an
    OpenCode service restart is waited for, not killed."""
    last_count, last_change = -1, time.time()
    while time.time() - last_change < IDLE_TIMEOUT_MIN * 60:
        data = export(session_id)
        msgs = data.get("messages") or []
        if msgs and msgs[-1].get("type") == "idle":
            return data, msgs[-1].get("outcome")
        if len(msgs) != last_count:
            last_count, last_change = len(msgs), time.time()
        time.sleep(30)
    sh([OPENCODE, "api", "session.interrupt", "--param", f"sessionID={session_id}"],
       env={**os.environ, "MSYS_NO_PATHCONV": "1"})
    return export(session_id), "timeout (session interrupted)"


def summarise(data):
    replies = [m for m in data.get("messages", []) if m.get("type") == "assistant"]
    tok = {"in": 0, "out": 0, "cache_read": 0}
    models, text = set(), ""
    for m in replies:
        t = m.get("tokens") or {}
        tok["in"] += t.get("input", 0)
        tok["out"] += t.get("output", 0)
        tok["cache_read"] += (t.get("cache") or {}).get("read", 0)
        mo = m.get("model") or {}
        models.add(f"{mo.get('providerID')}/{mo.get('id')}")
        for p in m.get("content") or []:
            if p.get("type") == "text" and p.get("text"):
                text = p["text"]
    start = ((data.get("info") or {}).get("time") or {}).get("created")
    end = max(((m.get("time") or {}).get("completed") or 0 for m in replies), default=0)
    minutes = round((end - start) / 60000, 1) if start and end else 0
    variant = (((data.get("info") or {}).get("model")) or {}).get("variant")  # the effort, e.g. "high"
    return {"turns": len(replies), "minutes": minutes, "tokens": tok, "models": sorted(models), "report": text,
            "variant": variant}


def run_opencode(args, log, minutes=None):
    """Run `opencode run --format json <args>`; return (session id, stdout, timed_out).
    With `minutes`, a session still running at the cap is killed and interrupted."""
    try:
        # PWD too: OpenCode takes the session folder from PWD, not the real cwd. From Git Bash, PWD was the main repo,
        # so a track-folder session read and wrote D:\tablebooking (2026-11-09 Luna smoke test).
        p = subprocess.run([OPENCODE, "run", "--format", "json", *args], cwd=REPO, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                           env={**os.environ, **PUSH_BLOCK, "PWD": str(REPO)},
                           timeout=minutes * 60 if minutes else None)
        out, err, timed_out = p.stdout, p.stderr, False
    except subprocess.TimeoutExpired as exc:
        def dec(b):
            return b.decode("utf-8", "replace") if isinstance(b, bytes) else (b or "")
        out, err, timed_out = dec(exc.stdout), dec(exc.stderr), True
    log.write_text(out + "\n--- stderr ---\n" + err, encoding="utf-8")
    sid = None
    for line in out.splitlines():
        if line.startswith("{") and '"sessionID"' in line:
            ev = json.loads(line)
            sid = ev.get("sessionID") or (ev.get("part") or {}).get("sessionID")
            if sid:
                break
    if timed_out and sid:
        sh([OPENCODE, "api", "session.interrupt", "--param", f"sessionID={sid}"],
           env={**os.environ, "MSYS_NO_PATHCONV": "1"})
    return sid, out, timed_out


def run_worker(prompt, model, log, minutes):
    sid, _, timed_out = run_opencode(["--agent", "cc-worker", "-m", model, prompt], log, minutes)
    return sid, timed_out


EMPTY_INFO = {"report": "", "models": [], "tokens": {}, "turns": 0, "minutes": 0}


def run_process(cmd, prompt, log, minutes, env, stuck=None):
    """Run a worker that reads the brief on stdin and ends with the task; return (json dict, timed_out).
    `stuck()` is asked every 30 s; a reason text stops the worker at once (Qoder queued at its call limit)."""
    base = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}  # no account dir = the $200 account
    p = subprocess.Popen(cmd, cwd=REPO, env={**base, **PUSH_BLOCK, **env}, stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    deadline, timed_out, data = time.time() + (minutes or PROCESS_MAX_MIN) * 60, False, prompt
    while True:
        try:
            out, err = p.communicate(data, timeout=30)
            break
        except subprocess.TimeoutExpired:
            data = None  # the brief is already written
            reason = stuck() if stuck else None
            if reason or time.time() > deadline:
                sh(["taskkill", "/PID", str(p.pid), "/T", "/F"])
                out, err = p.communicate()
                if reason:
                    log.write_text(f"stopped: {reason}\n{out or ''}\n--- stderr ---\n{err or ''}", encoding="utf-8")
                    return {"is_error": True, "result": reason}, False
                timed_out = True
                break
    log.write_text((out or "") + "\n--- stderr ---\n" + (err or ""), encoding="utf-8")
    try:
        return json.loads(out[out.index("{"):]), timed_out
    except (ValueError, TypeError):
        return {}, timed_out


def qoder_has_child(sid):
    """True while the qodercli process of this session runs a command (a shell, a test): it is busy, not idle."""
    ps = ("$q = Get-CimInstance Win32_Process -Filter \"Name like 'qodercli%'\" | Where-Object CommandLine -match "
          "'SID'; if ($q) { Get-CimInstance Win32_Process | Where-Object { $_.ParentProcessId -in $q.ProcessId "
          "-and $_.Name -ne 'conhost.exe' } | Measure-Object | Select-Object -ExpandProperty Count } else { 0 }"
          ).replace("SID", sid)
    out = sh(["powershell", "-NoProfile", "-Command", ps], timeout=120).stdout.strip()
    return out.isdigit() and int(out) > 0


def run_qoder(prompt, w, log, minutes, sprint, task_id):
    """DeepSeek-Flash high in Qoder (the run-pixel-qoder command line); model check by its qoder-result.py."""
    sid = str(uuid.uuid4())
    n = task_id[1:] if task_id.startswith("T") else task_id
    (Path(tempfile.gettempdir()) / f"qd-{sprint}-T{n}.sid").write_text(sid + "\n", encoding="utf-8")
    cmd = [str(QODER), "-p", "-m", w["model"], "--reasoning-effort", w["effort"], "--context-window", "400000",
           "--permission-mode", "bypass_permissions", "--settings", str(RULES_DIR / "qoder-settings.json"),
           "--append-system-prompt", (RULES_DIR / "qoder-worker.md").read_text(encoding="utf-8"),
           "--session-id", sid, "-w", str(REPO), "-o", "json"]
    started = time.time()

    def stuck():
        """Qoder at its call limit queues the request for a long time (2026-10-21: 2,886 in the queue), and a
        stalled model writes nothing: both count as "cannot run now", so the driver moves the sprint to OpenCode."""
        files = list((Path.home() / ".qoder" / "projects").glob(f"*/{sid}.jsonl"))
        for f in (Path.home() / ".qoder" / "logs" / "runs").glob("*/qodercli.log"):
            if f.stat().st_mtime < started:
                continue
            text = f.read_text(encoding="utf-8", errors="ignore")
            if sid in text:
                if "CALL_COUNT_LIMIT" in text:
                    return "Qoder is queued at its call limit (CALL_COUNT_LIMIT): the worker tool cannot run now"
                files.append(f)
        last = max([started] + [f.stat().st_mtime for f in files])
        if time.time() - last > QODER_IDLE_MIN * 60 and not qoder_has_child(sid):  # a long test run writes nothing too
            return f"Qoder wrote nothing for {QODER_IDLE_MIN} min (model idle or down): the worker tool cannot run now"
        return None

    d, timed_out = run_process(cmd, prompt, log, minutes, {}, stuck=stuck)
    chk = sh([sys.executable, str(QODER_CHECK), "--check", sprint, n]).stdout.strip()
    info = {"report": d.get("result") or "", "models": [chk.split("|")[1].strip()] if "|" in chk else [],
            "tokens": {}, "turns": d.get("num_turns") or 0, "minutes": round((d.get("duration_ms") or 0) / 60000, 1),
            "model_problem": None if chk.startswith("MODEL CHECK: PASS") else (chk or "no model check output")}
    outcome = "succeeded" if d and not d.get("is_error") else f"error: {(d.get('result') or 'no JSON output')[:300]}"
    return (d.get("session_id") or sid), timed_out, info, outcome


def run_claude(prompt, w, log, minutes):
    """Sonnet or Haiku in `claude -p` on the worker's account; the worker rules come in the system prompt."""
    deny = json.loads((RULES_DIR / "qoder-settings.json").read_text(encoding="utf-8"))["permissions"]["deny"]
    cmd = [CLAUDE, "-p", "--model", w["model"], "--effort", w["effort"], "--output-format", "json",
           "--permission-mode", "auto", "--strict-mcp-config",
           "--append-system-prompt", (RULES_DIR / "qoder-worker.md").read_text(encoding="utf-8"),
           "--allowedTools", *CLAUDE_ALLOW, "--disallowedTools", *deny]
    env = {"CLAUDE_CONFIG_DIR": w["account"]} if w["account"] else {}
    d, timed_out = run_process(cmd, prompt, log, minutes, env)
    models = sorted(d.get("modelUsage") or {})
    # Claude Code may call Haiku for small side jobs, so a Sonnet run allows Haiku; a Haiku run allows nothing else
    other = [m for m in models if w["model"] not in m and not (w["model"] == "sonnet" and "haiku" in m)]
    problem = (f"model: {models} (want {w['model']})" if not any(w["model"] in m for m in models) or other else None)
    info = {"report": d.get("result") or "", "models": models, "tokens": {}, "turns": d.get("num_turns") or 0,
            "minutes": round((d.get("duration_ms") or 0) / 60000, 1), "cost": d.get("total_cost_usd") or 0,
            "model_problem": problem}
    outcome = "succeeded" if d and not d.get("is_error") else f"error: {(d.get('result') or 'no JSON output')[:300]}"
    if outcome != "succeeded" and CLAUDE_LIMIT_RE.search(d.get("result") or ""):
        # /autosprint 2026-10-26: a plan limit (claude2 $20) hands the sprint to the fallback worker at once
        outcome = f"plan limit on the worker's account: the worker tool cannot run now ({outcome[7:120]})"
    return d.get("session_id"), timed_out, info, outcome


CLAUDE_LIMIT_RE = re.compile(r"usage limit|hit your limit|limit reached|limit will reset", re.I)
TEST_LINE_CAP = 300  # worker-lessons: a test file over 300 lines is split (S12b F-1, S12c F-2)


def split_of_allowed(f, allowed):
    """A test file split off an allowed one (same folder, same name start: MenuItemTest.php -> MenuItemListTest.php),
    so the TEST_LINE_CAP retry can split without leaving its Allowed files."""
    for g in allowed:
        for suffix in ("Test.php", "_test.dart"):
            if g.endswith(suffix) and f.endswith(suffix) and "*" not in g:
                folder, name = g.rsplit("/", 1) if "/" in g else ("", g)
                if f.startswith(folder + "/" if folder else "") and f.rsplit("/", 1)[-1].startswith(name[:-len(suffix)]):
                    return True
    return False


def commit_problems(before, cwd=REPO):
    """Empty commit subjects and new test files over TEST_LINE_CAP since `before` (S12c: both only flagged)."""
    reasons = []
    for subject in sh(["git", "log", "--format=%s", f"{before}..HEAD"], cwd=cwd).stdout.splitlines():
        if not subject.split(":", 1)[-1].strip():
            reasons.append(f"commit message '{subject}' has no text: write `<SPRINT>: <what changed> (F-xx)` "
                           "(git commit --amend -m for the last commit)")
    added = sh(["git", "diff", "--name-only", "--diff-filter=A", f"{before}..HEAD"], cwd=cwd).stdout.split()
    for f in added:
        if f.endswith(("Test.php", "_test.dart")) and (Path(cwd) / f).exists():
            n = len((Path(cwd) / f).read_text(encoding="utf-8", errors="replace").splitlines())
            if n > TEST_LINE_CAP:
                reasons.append(f"test file {f} has {n} lines (cap {TEST_LINE_CAP}): split it into two test files "
                               "in the same folder whose names start with the old name (FooTest.php -> FooTest.php + "
                               "FooListTest.php), and run both")
    return reasons


def check(task, before, info, model, dirty_before=()):
    """Return a list of failure reasons (empty = task passed). dirty_before: files already changed before the task."""
    reasons = []
    want = model.split("#")[0]
    if "model_problem" in info:  # qoder / claude workers: checked by their backend
        if info["model_problem"]:
            reasons.append(info["model_problem"])
    elif not info["models"] or any(m != want for m in info["models"]):
        reasons.append(f"model: {info['models']} (want {want})")
    elif "#" in model and info.get("variant") and info["variant"] != model.split("#")[1]:
        reasons.append(f"effort: {info['variant']} (want {model.split('#')[1]})")
    if not sh(["git", "rev-list", f"{before}..HEAD"]).stdout.strip():
        reasons.append("no new commit")
    changed = [f for f in sh(["git", "diff", "--name-only", f"{before}..HEAD"]).stdout.split() if f]
    if task.get("allowed"):
        outside = [f for f in changed if not any(fnmatch.fnmatch(f, g) for g in task["allowed"])
                   and not split_of_allowed(f, task["allowed"])]
        if outside:
            reasons.append("files outside Allowed: " + ", ".join(outside))
    reasons += commit_problems(before)
    left = uncommitted(task, set(dirty_before))
    if left:
        reasons.append("uncommitted task files: " + ", ".join(left) + ": commit them (`git add <file>`, then "
                       "`git commit -F <message file>`); a task passes only with its files committed")
    ensure_test_db()
    v = run_quiet(task["verify"], task.get("verify_cwd", "."))
    info["verify"] = v["text"]
    if v["code"] != 0:
        reasons.append("VERIFY failed:\n" + v["text"])
    return reasons


def changed_php(cwd):
    """PHP files under cwd that the branch changed or added since main (deleted ones left out), relative to cwd."""
    base = sh(["git", "merge-base", "main", "HEAD"], cwd=cwd).stdout.strip()
    diff = sh(["git", "diff", "--name-only", "--relative", "--diff-filter=d", base, "--", "*.php"], cwd=cwd).stdout
    new = sh(["git", "ls-files", "--others", "--exclude-standard", "--", "*.php"], cwd=cwd).stdout
    return sorted({f for f in (diff + new).split() if f})


def run_quiet(cmd, cwd, raw=False, minutes=VERIFY_MINUTES):
    """Run a check through quiet_test.py; raw=True keeps the command's own output (its last 3000 chars).
    A check still running after `minutes` is killed with its whole process tree (B7d: a test hung 40 min)."""
    if cmd.strip() == "pint-changed" or ("pint" in cmd and "$(" in cmd):  # S09b: bash file lists fail in cmd
        files = changed_php(REPO / cwd)
        if not files:
            return {"code": 0, "text": "no changed PHP files"}
        cmd = "vendor/bin/pint --test " + " ".join(files)
    if cmd.startswith("vendor/bin/"):  # S07: Windows cmd cannot start vendor/bin/pint; php runs the script
        cmd = "php " + cmd
    p = subprocess.Popen(cmd if raw else f'python "{REPO / "tools" / "quiet_test.py"}" {cmd}', cwd=REPO / cwd,
                         shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                         errors="replace")
    try:
        out, _ = p.communicate(timeout=minutes * 60)
        return {"code": p.returncode, "text": (out or "").strip()[-3000:]}
    except subprocess.TimeoutExpired:
        sh(["taskkill", "/PID", str(p.pid), "/T", "/F"])
        out, _ = p.communicate()
        return {"code": 1, "text": f"STOPPED after {minutes} min (hung?)\n" + (out or "").strip()[-2500:]}


def disk_problem():
    """Text naming each drive (repo, %TEMP%, home) under MIN_FREE_GB free, or "" (B7d: C: full, errno 112)."""
    low = []
    for d in sorted({Path(x).anchor for x in (REPO, tempfile.gettempdir(), Path.home())}):
        free = shutil.disk_usage(d).free / 2**30
        if free < MIN_FREE_GB:
            low.append(f"{d} has {free:.1f} GB free (need {MIN_FREE_GB})")
    return "; ".join(low)


def fill_earlier(brief, done):
    lines = [f"- {t['id']}: " + " ".join(t["report"].split())[:600] for t in done] or ["- none (first task)"]
    marker = "EARLIER TASKS:"
    if marker in brief:
        head_, _, rest = brief.partition(marker)
        rest = rest.split("\n", 1)[1] if "\n" in rest else ""
        return head_ + marker + "\n" + "\n".join(lines) + "\n" + rest
    return brief


def ensure_test_db():
    """Start the test MySQL when nothing listens on its port (S08b: it had stopped, VERIFY hung twice for 5 min,
    and the worker ran its tests on the other MySQL on 3306). Prints one line when it acts."""
    def up():
        try:
            with socket.create_connection(("127.0.0.1", TEST_DB_PORT), timeout=2):
                return True
        except OSError:
            return False
    if up() or not TEST_DB_START.exists():
        return
    out = sh(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(TEST_DB_START)], timeout=120)
    print(f"test MySQL on {TEST_DB_PORT} was down: {(out.stdout or out.stderr).strip()[-120:]}", flush=True)


def stop_stale_workers():
    """Stop workers an earlier, stopped run left behind in this repo (S07: a restarted run's T3 ran next to the
    first run's T3, both committing). OpenCode keeps a session going after `opencode run` dies, so: interrupt every
    busy cc-worker session in this folder; kill qodercli / claude worker processes started by this runner."""
    stopped = []
    for line in sh([OPENCODE, "session", "list"], timeout=120).stdout.splitlines()[:15]:
        sid = line.split("\t", 1)[0].strip()
        if not sid.startswith("ses_"):
            continue
        info = export(sid).get("info") or {}
        here = str((info.get("location") or {}).get("directory", "")).lower() == str(REPO).lower()
        if here and info.get("agent") == "cc-worker" and not (info.get("time") or {}).get("idle"):
            sh([OPENCODE, "api", "session.interrupt", "--param", f"sessionID={sid}"],
               env={**os.environ, "MSYS_NO_PATHCONV": "1"})
            stopped.append(sid)
    marker = str(RULES_DIR / "qoder-settings.json").lower()  # qodercli workers of this runner (not the drafter)
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and ($_.Name -like 'qodercli*' -or "
          "$_.Name -like 'claude*') } | ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
    for line in sh(["powershell", "-NoProfile", "-Command", ps], timeout=120).stdout.splitlines():
        pid, _, cmd = line.partition("\t")
        low = cmd.lower()
        mine = (marker in low and str(REPO).lower() in low) or "you are a sprint worker running headless" in low
        if pid.strip().isdigit() and mine:
            sh(["taskkill", "/PID", pid.strip(), "/T", "/F"])
            stopped.append(f"pid {pid.strip()}")
    if stopped:
        print(f"stopped stale workers: {', '.join(stopped)}", flush=True)


def main():
    plan = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    start_at = sys.argv[sys.argv.index("--from") + 1] if "--from" in sys.argv else None
    worker = plan.get("worker")
    model = WORKERS[worker]["model"] if worker else plan.get("model", DEFAULT_MODEL)
    minutes = plan.get("task_minutes", TASK_MINUTES)
    out = Path(plan.get("out_dir", tempfile.gettempdir()))
    sprint = plan["sprint"]
    results, done, stopped = [], [], None
    tasks = plan["tasks"]
    if start_at:
        tasks = tasks[[t["id"] for t in tasks].index(start_at):]
    progress = out / f"{sprint}-progress.json"  # the tasks that passed, so a stopped run can resume
    if "--resume" in sys.argv and progress.exists():
        prev = json.loads(progress.read_text(encoding="utf-8"))
        done, results = prev["done"], prev["results"]
        passed = {t["id"] for t in done}
        tasks = [t for t in tasks if t["id"] not in passed]
        print(f"resuming: {', '.join(sorted(passed))} passed before", flush=True)
    elif "--resume" not in sys.argv:
        progress.unlink(missing_ok=True)
        if start_at:  # W8b: a --from run overwrote run 1's failure reasons
            results = earlier_results(out, sprint)

    state = {"current": tasks[0]["id"] if tasks else "-"}
    low = disk_problem()
    branch = sh(["git", "branch", "--show-current"]).stdout.strip()
    if low or not branch.startswith("sprint/"):  # a worker once committed to the wrong branch
        write_summary(out, sprint, results, [], f"start (disk: {low}; free space, then run again)" if low
                      else f"start (on branch '{branch}', not a sprint/* branch)")
        sys.exit(2)
    try:
        stop_stale_workers()
    except Exception as exc:  # never block a run on the clean-up
        print(f"stale-worker check failed: {exc!r}", flush=True)
    try:
        stopped = run_tasks(tasks, done, results, model, out, sprint, state, minutes, worker, plan.get("one_try", False))
    except Exception as exc:  # never exit without the summary (S06: the runner died silently in T7)
        stopped = f"{state['current']} (runner error: {type(exc).__name__}: {exc})"

    after = []
    if not stopped:
        ensure_test_db()
        for a in plan.get("after", []):
            print(f"after-build check started: {a['cmd'][:120]}", flush=True)
            r = run_quiet(a["cmd"], a.get("cwd", "."), a.get("raw", False), AFTER_MINUTES)
            after.append({"cmd": a["cmd"], "ok": r["code"] == 0, "text": r["text"], "raw": a.get("raw", False)})
            print(f"after-build check done: {'PASS' if r['code'] == 0 else 'FAIL'}", flush=True)

    write_summary(out, sprint, results, after, stopped)
    sys.exit(2 if stopped else 0)


def commit_leftovers(task, dirty_before, sprint, cwd=REPO):
    """One-try mode: commit the task files the worker left uncommitted; returns them ([] when none)."""
    left = uncommitted(task, dirty_before, cwd)
    if left:
        sh(["git", "add", "--", *left], cwd=cwd)
        sh(["git", "commit", "-q", "-m", f"{sprint}: {task['id']} files the worker left uncommitted (runner)"], cwd=cwd)
    return left


def is_hard(reasons):
    """A failure the fix round cannot repair: the worker did not run, ran out of time, or did nothing."""
    text = "\n".join(reasons)
    return any(x in text for x in ("no session id", "cannot run now", "task cap", "session ended", "no new commit"))


def run_tasks(tasks, done, results, model, out, sprint, state, minutes=TASK_MINUTES, worker=None, one_try=False):
    """Run the tasks in order; return the id of the task that failed (twice), or None.
    one_try (autosprint, user decision 2026-10-27): each task runs once; a failed check is a flag for the review and
    the fix round, not a retry; leftover task files are committed by the runner. Only a hard failure stops."""
    w = WORKERS[worker] if worker else {"kind": "opencode"}
    for task in tasks:
        state["current"] = task["id"]
        brief = fill_earlier(Path(task["brief"]).read_text(encoding="utf-8"), done)
        error = ""
        dirty_at_start = set(changed_paths())  # not per try: a try-1 file left uncommitted still fails try 2
        for attempt in ((1,) if one_try else (1, 2)):
            prompt = brief if attempt == 1 else (
                brief + "\n\n## PREVIOUS ATTEMPT FAILED\nFix this and finish the task:\n" + error[-4000:])
            before, dirty_before = head(), set(changed_paths())
            t0 = datetime.now()
            print(f"{task['id']} started (try {attempt}, worker {worker or 'opencode'})", flush=True)
            log = out / f"{sprint}-{task['id']}-a{attempt}.json"
            if w["kind"] == "opencode":
                sid, timed_out = run_worker(prompt, model, log, minutes)
                outcome = None
            elif w["kind"] == "qoder":
                sid, timed_out, info, outcome = run_qoder(prompt, w, log, minutes, sprint, task["id"])
            else:
                sid, timed_out, info, outcome = run_claude(prompt, w, log, minutes)
            if not sid:
                info, reasons = dict(EMPTY_INFO), [f"no session id from the {worker or 'opencode'} worker"] + (
                    [outcome] if outcome and "cannot run now" in outcome else [])
            else:
                if w["kind"] == "opencode":
                    data, outcome = wait_idle(sid)
                    info = summarise(data)
                left = commit_leftovers(task, dirty_at_start, sprint) if one_try and not timed_out else []
                reasons = ([] if outcome == "succeeded" else [f"session ended: {outcome}"]) + check(
                    task, before, info, model, dirty_at_start)
                if left:
                    reasons.append("the runner committed files the worker left uncommitted: " + ", ".join(left))
                if timed_out:
                    cap = minutes or PROCESS_MAX_MIN
                    reasons.insert(0, f"over the {cap} min task cap (session stopped): split the task")
                    half_done = [f for f in changed_paths() if f not in dirty_before]
                    if half_done:  # keep the worker's half-done edits out of the tree, but recoverable
                        sh(["git", "stash", "push", "-u", "-m", f"{sprint} {task['id']}: stopped at {cap} min",
                            "--", *half_done])
                        reasons.append(f"uncommitted edits stashed as '{sprint} {task['id']}: stopped at {cap} min'")
            flags = reasons if one_try and reasons and not is_hard(reasons) else []
            if flags:
                reasons = []
            row = {"task": task["id"], "attempt": attempt, "session": sid, "started": t0.strftime("%H:%M"),
                   "ok": not reasons, "reasons": reasons, "flags": flags, **info}
            results.append(row)
            shown = reasons or flags
            print(f"{task['id']} done (try {attempt}): {'FAIL' if reasons else 'PASS with flags' if flags else 'PASS'} "
                  f"({info['minutes']} min, {info['turns']} turns) {'; '.join(r.splitlines()[0] for r in shown)}", flush=True)
            if not reasons:
                note = ("RUNNER FLAGS (not retried; the fix round repairs them; do not build on what they name): "
                        + "; ".join(f.splitlines()[0] for f in flags) + "\n") if flags else ""
                done.append({"id": task["id"], "report": note + info["report"]})
                (out / f"{sprint}-progress.json").write_text(json.dumps({"done": done, "results": results}),
                                                             encoding="utf-8")
                break
            error = "\n".join(reasons)
            if timed_out or "cannot run now" in error:  # a retry would double the time / the driver switches worker
                return task["id"]
        else:
            return task["id"]
    return None


def earlier_results(out, sprint):
    """The task rows of the last summary, marked `earlier`, so a --from run keeps them ([] when none)."""
    f = out / f"{sprint}-runner.json"
    return [{**r, "earlier": True} for r in json.loads(f.read_text(encoding="utf-8"))["tasks"]] if f.exists() else []


def write_summary(out, sprint, results, after, stopped):
    (out / f"{sprint}-runner.json").write_text(json.dumps({"stopped_at": stopped, "tasks": results, "after": after},
                                                          indent=1), encoding="utf-8")
    md = [f"# {sprint} runner: " + (f"STOPPED at {stopped}" if stopped else "DONE"), "",
          "| Task | Try | Result | Min | Turns | Cache read | Session |", "|---|---|---|---|---|---|---|"]
    run = lambda r: " (earlier run)" if r.get("earlier") else ""
    for r in results:
        md.append(f"| {r['task']} | {r['attempt']}{run(r)} | {'pass' if r['ok'] else 'FAIL'} | {r['minutes']} | "
                  f"{r['turns']} | {(r.get('tokens') or {}).get('cache_read', 0):,} | {r['session']} |")
    for r in results:
        if not r["ok"]:
            md += ["", f"## {r['task']} try {r['attempt']}{run(r)} failed", *[f"- {x}" for x in r["reasons"]]]
    flagged = [r for r in results if r.get("flags")]
    if flagged:
        md += ["", "## Runner flags (one try: not retried; review them and fix in the fix round)"]
        for r in flagged:
            md += [f"### {r['task']}", *[f"- {x[:1500]}" for x in r["flags"]]]
    md += ["", "## Worker reports"] + [f"### {r['task']}\n{r['report']}" for r in results if r["ok"]]
    if after:
        md += ["", "## After-build checks"] + [f"- {'pass' if a['ok'] else 'FAIL'}: `{a['cmd']}`\n  {a['text'][-2500:] if a.get('raw') else a['text'][-400:]}" for a in after]
    path = out / f"{sprint}-runner.md"
    path.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"summary: {path}")


if __name__ == "__main__":
    main()
