"""/autopixel driver for Track B / C: HTML design -> Flutter screens, no manual approval.

Models (user decision 2026-11-09; .claude/skills/autopixel/SKILL.md):
  1 find, sync     no model                                   next, sync, preflight
  2 spec           Beam Free max (OpenCode, cc-worker)        spec
  3 plan           DeepSeek V4.1 Flash high (OpenCode Go)     plan
  4 build          Beam Free max (runner, OpenCode Go)        build
  5 check          Opus 5.5 high (claude, $200)               check (tools/pixel_review.py)
  6 fix            Beam Free max (OpenCode Go)                inside check
  7 approve        no model (Opus verdicts + suite)           gate, baseline
  8 close          Opus 5.5 high inspector, then no model     inspect, repair, close
                   repair: Opus 5.5 high applies the inspector's driver fixes in a temporary worktree of main;
                   the driver keeps them only if they touch the autopixel files and test_autopixel.py passes,
                   then merges them into main locally (never pushed); the next sync brings them into the track.

  python tools/autopixel.py run B12a-2 [B12b ...]   # all steps, one sprint after another; stops on a problem
  python tools/autopixel.py run B12a-2 --from baseline   # resume a STOPPED run at the step its line names
  During the build, the next sprint's specs and plan are drafted in the background (--no-draft: off).
  python tools/autopixel.py next B                  # the next Planned sprint and its screens
  Single steps: sync | preflight | spec | plan | build | check | gate | baseline | inspect | repair | close  <id>

Exit codes: 0 done, 2 stopped (a STOPPED line says why). Every model call is logged in
<track>/review/<id>/models.txt with the model the provider reports.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import date, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TRACKS = {
    "B": {"folder": Path("D:/tablebooking-customer"), "branch": "track/customer-ui", "app": "customer_app",
          "design": "customer", "progress": "docs/plan/progress-customer.md"},
    "C": {"folder": Path("D:/tablebooking-restaurant"), "branch": "track/restaurant-ui", "app": "restaurant_app",
          "design": "restaurant", "progress": "docs/plan/progress-restaurant.md"},
}
SPEC_MODEL = "opencode-go/beam-free#max"
PLAN_MODEL = "opencode-go/deepseek-v4.1-flash#high"  # OpenCode (2026-11-10; was Sonnet 5.5 medium on claude2)
BUILD_WORKER = "beam"                            # sprint_runner WORKERS: Beam Free max, OpenCode (2026-11-10; was Sonnet, Haiku, Luna)
MAX_SCREENS = 3  # plan size: at most 3 layouts per sprint; preflight asks for a split before any model call (B12c)
INSPECT_MODEL, INSPECT_EFFORT = "opus", "high"   # claude ($200)
SPEC_MIN, PLAN_MIN, INSPECT_MIN, REPAIR_MIN = 20, 30, 15, 25
# repair (user decision 2026-11-09): Opus may change only these files; sprint_runner.py and fix_finish.py are
# shared with other modes, so a fix there stays a listed gap for the user
REPAIR_FILES = ("tools/autopixel.py", "tools/pixel_review.py", "tools/review_shots.py", "tools/test_autopixel.py",
                ".claude/skills/autopixel/SKILL.md")
REPAIR_TESTS = [[sys.executable, "tools/test_autopixel.py"]]
REPAIR_MAX_LINES = 200  # added + removed; a bigger change is a redesign for the user
GENERATED = ("pubspec.lock", "analysis_options.yaml")  # tools rewrite them; never committed by this mode
FLUTTER_BIN = Path("C:/src/flutter-3.44.1/bin")  # app-worker-lessons rule 41: this Flutter first on PATH for every child
if FLUTTER_BIN.is_dir():
    os.environ["PATH"] = str(FLUTTER_BIN) + os.pathsep + os.environ.get("PATH", "")


class Stop(Exception):
    """A gate or step failed: the run stops and prints STOPPED <reason>."""


# ---------------------------------------------------------------- helpers
def track_of(sprint_id):
    if not re.fullmatch(r"[BC]\d+[a-z]?(-\d)?", sprint_id):  # B12a, C16, B12a-1 (split parts)
        raise Stop(f"bad sprint id: {sprint_id} (expected e.g. B12a, C16 or B12a-1)")
    return TRACKS[sprint_id[0]]


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def rundir(sprint_id):
    d = track_of(sprint_id)["folder"] / "review" / sprint_id  # git-ignored in the track folder
    d.mkdir(parents=True, exist_ok=True)
    return d


_thread = threading.local()  # .tag = " (draft)" in the draft thread (B12b-3: tell its calls from the run's)


def record(sprint_id, step, model):
    with (rundir(sprint_id) / "models.txt").open("a", encoding="utf-8") as f:
        f.write(f"{date.today().isoformat()} {step}{getattr(_thread, 'tag', '')}: {model}\n")


def runner():
    sys.path.insert(0, str(REPO / "tools"))
    import sprint_runner as sr
    return sr


def opencode_call(sprint_id, step, model, prompt, cwd, log, minutes):
    """One OpenCode cc-worker session in `cwd`; waits until the session is idle (OpenCode keeps a session
    going after `opencode run` exits). Returns the models the provider reports."""
    sr = runner()
    old = sr.REPO
    sr.REPO = Path(cwd)  # run_opencode starts the session in sr.REPO
    try:
        sid, _, timed_out = sr.run_opencode(["--agent", "cc-worker", "-m", model, prompt], log, minutes)
    finally:
        sr.REPO = old
    info = sr.summarise(sr.wait_idle(sid)[0]) if sid and not timed_out else {}
    used = f"{info.get('models') or '?'} variant {info.get('variant') or '?'}"
    record(sprint_id, step, f"{model} -> {used}{' (timed out)' if timed_out else ''}")
    return info, timed_out


def claude_call(sprint_id, step, prompt, cwd, model, effort, tools, account, log, minutes):
    """Headless `claude -p`; account None = main ($200), else a config dir (claude2)."""
    sr = runner()
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}
    if account:
        env["CLAUDE_CONFIG_DIR"] = account
    cmd = [sr.CLAUDE, "-p", "--model", model, "--effort", effort, "--output-format", "json",
           "--no-session-persistence", "--permission-mode", "dontAsk", "--strict-mcp-config", "--allowedTools", *tools]
    try:
        p = subprocess.run(cmd, input=prompt, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=minutes * 60)
        out, err, timed_out = p.stdout, p.stderr, False
    except subprocess.TimeoutExpired as exc:
        out, err, timed_out = str(exc.stdout or ""), str(exc.stderr or ""), True
    log.write_text(out + "\n--- stderr ---\n" + err, encoding="utf-8")
    try:
        d = json.loads(out[out.index("{"):])
    except ValueError:
        d = {}
    record(sprint_id, step, f"claude {model} {effort} ({'claude2' if account else 'main'}) -> "
                            f"{sorted(d.get('modelUsage') or {}) or '?'}{' (timed out)' if timed_out else ''}")
    return d, timed_out


RUNNER_LINES = r"(T\d+ (started|done)|after-build check (started|done)|resuming:)"
CHECK_LINES = r"(round \d+:|recheck: |fix: )"


def stream(sprint_id, label, cmd, cwd, show):
    """Run cmd; echo its lines that match `show` as progress lines (T1 started, T1 done, ...).
    Returns an object with returncode, stdout and stderr, like subprocess.run."""
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                         errors="replace")
    err = []
    reader = threading.Thread(target=lambda: err.extend(p.stderr), daemon=True)
    reader.start()
    out = []
    for line in p.stdout:
        out.append(line)
        if re.match(show, line):
            say(sprint_id, f"{label} | {line.strip()}")
    p.wait()
    reader.join()
    return subprocess.CompletedProcess(cmd, p.returncode, "".join(out), "".join(err))


def progress_rows(track):
    text = (track["folder"] / track["progress"]).read_text(encoding="utf-8")
    rows = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 5 and re.fullmatch(r"\[?[BC]\d+[a-z]?(-\d)?\]?.*", cells[0]):
            rows.append({"id": re.match(r"\[?([BC]\d+[a-z]?(?:-\d)?)", cells[0]).group(1), "title": cells[1],
                         "screens": cells[2], "worker": cells[3], "status": cells[4], "line": line})
    return rows


def screens_of(sprint_id):
    """NN-name screen ids of a progress row ("15, 15d" -> 15-takeaway-menu, 15d-takeaway-loading)."""
    t = track_of(sprint_id)
    row = next((r for r in progress_rows(t) if r["id"] == sprint_id), None)
    if not row:
        raise Stop(f"no row for {sprint_id} in {t['progress']}")
    folder = t["folder"] / "design" / t["design"] / "screens"
    names = []
    for tok in re.findall(r"\b\d+[a-z]?\b", row["screens"]):
        hit = sorted(p.stem for p in folder.glob(f"{tok}-*.html"))
        if not hit:
            raise Stop(f"{sprint_id}: no design screen for '{tok}' in {folder}")
        names.append(hit[0])
    return names


def slug(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    return "-".join(w for w in words if w not in {"and", "the", "a", "of", "track", "b", "c"})[:40].strip("-") or "screens"


# ---------------------------------------------------------------- step 1: find, sync, preflight
def next_sprint(letter):
    t = TRACKS[letter]
    row = next((r for r in progress_rows(t) if r["status"] not in ("Closed", "Deferred")), None)
    if not row:
        return None
    return row["id"], screens_of(row["id"])


def sync(sprint_id):
    t = track_of(sprint_id)
    if git(t["folder"], "branch", "--show-current").stdout.strip() != t["branch"]:
        git(t["folder"], "checkout", "-q", t["branch"])
    revert_generated(t)
    if git(t["folder"], "status", "--porcelain", "--untracked-files=no").stdout.strip():
        raise Stop(f"{t['folder']} has uncommitted changes")
    res = git(t["folder"], "merge", "--no-edit", "main")
    if res.returncode:
        git(t["folder"], "merge", "--abort")
        raise Stop(f"merge main into {t['branch']} failed: {res.stdout.strip()[-300:]}")
    return f"synced {t['branch']} with main"


def preflight(sprint_id):
    t = track_of(sprint_id)
    problems = []
    if not t["folder"].exists():
        return [f"folder missing: {t['folder']}"]
    cur = git(t["folder"], "branch", "--show-current").stdout.strip()
    if cur != t["branch"]:
        problems.append(f"folder is on '{cur}', expected '{t['branch']}'")
    row = next((r for r in progress_rows(t) if r["id"] == sprint_id), None)
    if not row or row["status"] != "Planned":
        problems.append(f"{sprint_id} is not a Planned row in {t['progress']}")
    elif len(re.findall(r"\b\d+[a-z]?\b", row["screens"])) > MAX_SCREENS:  # before any spec or plan call
        problems.append(f"{sprint_id} has {len(re.findall(r'[0-9]+[a-z]?', row['screens']))} screens "
                        f"({row['screens']}); the limit is {MAX_SCREENS}: split the row in {t['progress']} "
                        f"(e.g. {sprint_id}-1, {sprint_id}-2)")
    for name in ("autopixel.py", "pixel_review.py", "sprint_runner.py", "review_shots.py", "fix_finish.py"):
        a, b = REPO / "tools" / name, t["folder"] / "tools" / name
        if not b.exists() or a.read_bytes().replace(b"\r\n", b"\n") != b.read_bytes().replace(b"\r\n", b"\n"):
            problems.append(f"tools/{name} in the track differs from main: commit on main and run sync")
    try:
        sr = runner()
    except Exception as exc:
        return problems + [f"sprint_runner import failed: {exc}"]
    if BUILD_WORKER not in sr.WORKERS:
        problems.append(f"sprint_runner has no '{BUILD_WORKER}' worker")
    if not Path(sr.ACCOUNT2).exists():
        problems.append(f"claude2 account folder missing: {sr.ACCOUNT2}")
    if not Path(sr.CLAUDE).exists():
        problems.append(f"claude CLI missing: {sr.CLAUDE}")
    if not shutil.which("opencode"):
        problems.append("opencode CLI not on PATH")
    if not (Path.home() / ".config" / "opencode" / "agents" / "cc-worker.md").exists():
        problems.append("OpenCode agent cc-worker.md missing")
    problems += deepai_problems([SPEC_MODEL, sr.WORKERS.get(BUILD_WORKER, {}).get("model", ""), fix_model()])
    return problems


DEEPAI_HEALTH = "http://127.0.0.1:8799/health"  # the local Deep AI Code bridge (~/.config/opencode/deepai-bridge)


def fix_model():
    sys.path.insert(0, str(REPO / "tools"))
    import pixel_review
    return pixel_review.FIX_MODEL


def deepai_problems(models):
    """A `deepai/` model needs the DeepAI Code app and its local bridge; both stop after a reboot."""
    if not any(str(m).startswith("deepai/") for m in models):
        return []
    import urllib.request
    try:
        with urllib.request.urlopen(DEEPAI_HEALTH, timeout=5) as r:
            if json.loads(r.read().decode("utf-8")).get("healthy"):
                return []
            why = "not healthy (is the DeepAI Code app open and signed in?)"
    except Exception as exc:
        why = f"not reachable ({exc.__class__.__name__})"
    return [f"Deep AI Code bridge {why}: open the DeepAI Code app, then run "
            "`start pythonw $HOME\\.config\\opencode\\deepai-bridge\\deepai_bridge.py`"]


# ---------------------------------------------------------------- step 2: spec (Beam Free)
def spec_prompt(design, name, out):
    return (f"Write a Flutter build spec for one screen. Read {design}/screens/{name}.html (layout, states, labels, "
            f"copy), the KIT.md sections and components.css classes it uses in {design}, and the CONTENT.md rows "
            f"for it. Resolve every CSS token to its value in design-tokens.css. Write the spec to {out}. Sections: "
            "Layout, States, Copy, Components, Sizes and colours (exact CSS values), Do not build. Note any later CSS "
            "rule that overrides an earlier one for the same element. Facts only: no Dart code, no invented values. "
            "If the design shows prices, add a line: the prices are design values; verify before build. "
            "The file must end with the last list item, nothing after it.")


def spec(sprint_id, screens):
    t = track_of(sprint_id)
    design = (t["folder"] / "design" / t["design"]).as_posix()
    out_dir = rundir(sprint_id) / "spec"
    out_dir.mkdir(exist_ok=True)
    for name in screens:
        out = out_dir / f"{name}.md"
        if out.exists() and out.stat().st_size > 200:
            record(sprint_id, f"spec {name}", "reused draft")  # B12b-2: tell a reuse from a new call in models.txt
            continue  # reuse: a split sprint (B12a-2) may share specs
        for attempt in (1, 2):
            why = f" ({'timed out' if timed_out else 'no spec file'} after try 1)" if attempt == 2 else ""
            info, timed_out = opencode_call(sprint_id, f"spec {name} try {attempt}{why}", SPEC_MODEL,
                                            spec_prompt(design, name, out.as_posix()), t["folder"],
                                            out_dir / f"{name}.log", SPEC_MIN)
            if out.exists() and out.stat().st_size > 200:
                break
        else:
            raise Stop(f"spec {name}: no spec after 2 tries (log {out_dir / (name + '.log')})")
    return f"specs: {', '.join(screens)}"


# ---------------------------------------------------------------- step 3: plan (Sonnet, claude2)
def plan_prompt(sprint_id, screens, t, out):
    specs = ", ".join(f"review/{sprint_id}/spec/{s}.md" for s in screens)
    return (f"Write the sprint plan for Track {sprint_id[0]} sprint {sprint_id}: Flutter screens {', '.join(screens)} "
            f"on sample data (static UI; no API). Read first: {t['app']}/AGENTS.md, docs/sprints/app-worker-lessons.md, "
            f"and the design specs {specs}. Look at one existing screen and its tests under {t['app']}/lib/features and "
            f"{t['app']}/test for the patterns (pumpScreen, expectScreenGolden in test/helpers/pump_screen.dart). "
            f"Write the plan with the Write tool to {out}. Start with '# {sprint_id} — <short title>'. Sections: "
            "## Goal; ## Scope (only these screens; name the others as not in this sprint); "
            "## Acceptance criteria (AC-<id>.N, exact values from the specs: copy, prices, counts, sizes, colours); "
            "## Tasks; ## Do not build; ## Open items.\n"
            "Tasks: 1 to 3, in exactly this format (a script parses it):\n"
            "### T1 — <title>\n- Files: `<path>`, `<path>`\n- Test file: `<path>`\n"
            f"- VERIFY: `flutter test --no-pub <path relative to {t['app']}/>`\n- Commit: `{sprint_id}: <message>`\n"
            "- ACs: AC-<id>.1 to AC-<id>.N\n"
            # B12b-3: T1 'data and item count' carried AC-16C.1 to .15 and the worker tested only .1-.2
            "A task's title names everything its `ACs:` line covers; ACs that only re-check built layout say so in "
            "the title (e.g. `T1 — Long cart data, item count and layout re-check`). Its test file names each of "
            "those AC ids (the driver checks). "
            "Rules: at most 3 layouts per sprint (a scrolling screen counts as 2; loading/empty states add no layout but "
            "a state that rebuilds a whole screen is its own task). Paths start with the app folder. Each test file stays "
            "under 250 lines (split up front). The LAST task writes test/screens/<feature>_golden_test.dart with "
            "@Tags(['golden']) and one expectScreenGolden(tester, '<NN-name>') per screen, named after the design file. "
            f"The golden task's Files list each `{t['app']}/test/goldens/<NN-name>.png` it writes. "
            "An AC may require only a state or option the shared widget already has (grep its file); a missing one "
            "(pressed fill, scale, label, icon option) goes under Open items as a Track A request, not into the ACs. "
            "For every shared control in an AC (button, chip, field), quote any parent-scoped override in "
            "components.css (`.parent > .btn…`, e.g. `.sheet-panel__foot > .btn--primary { padding: 6px 12px }`) and "
            "put its values in the AC. Name each icon from the artboard's `<use href>` / ICONS.md name, never from the "
            "spec's description (e.g. 'trash'). "
            "Facts only from the specs. Flag takeaway prices as verify. Max 160 lines. Change no other file.")


def plan(sprint_id, screens):
    t = track_of(sprint_id)
    out = rundir(sprint_id) / "plan.md"
    if out.exists() and sprint_branch(sprint_id):  # a rerun: the build already used this plan; never re-plan it
        return f"plan: reused ({len(parse_plan(out.read_text(encoding='utf-8')))} tasks; the sprint branch exists)"
    if out.exists():  # a draft written during the previous sprint's build (draft step)
        try:
            tasks = plan_problems(out, t["app"], screens)
        except Stop as exc:
            tasks = None  # a bad draft: plan again
            record(sprint_id, "plan", f"draft rejected: {exc}")  # B12b-3: a re-plan had no reason in models.txt
        if tasks:
            record(sprint_id, "plan", "draft reused")
            missing_icons(sprint_id, out)
            return f"plan: draft reused ({len(tasks)} tasks)"
    # DeepSeek V4.1 Flash high in OpenCode (user decision 2026-11-10: spare the claude2 $20 plan; was Sonnet medium)
    d, timed_out = opencode_call(sprint_id, "plan", PLAN_MODEL, plan_prompt(sprint_id, screens, t, out.as_posix()),
                                 t["folder"], rundir(sprint_id) / "plan.log", PLAN_MIN)
    if not out.exists() or out.stat().st_size < 500:
        raise Stop(f"plan: no plan written ({'timed out' if timed_out else (d.get('report') or '')[:200]})")
    tasks = plan_problems(out, t["app"], screens)
    missing_icons(sprint_id, out)
    return f"plan: {len(tasks)} tasks"


def missing_icons(sprint_id, out):
    """Stop when the plan names an icon `<name>` with no <app>/assets/icons/<name>.svg (B12b-1: the minus icon)."""
    t = track_of(sprint_id)
    names = dict.fromkeys(re.findall(r"\bicon `([\w-]+)`", out.read_text(encoding="utf-8"), re.I))
    missing = [n for n in names if not (t["folder"] / t["app"] / "assets" / "icons" / f"{n}.svg").exists()]
    icons_md = t["folder"] / "design" / t["design"] / "ICONS.md"
    known = set(re.findall(r"^([a-z0-9-]+) <svg", icons_md.read_text(encoding="utf-8"), re.M)) if icons_md.exists() else set()
    unknown = [n for n in missing if n not in known]
    if unknown:  # the plan names an icon the design does not have
        raise Stop(f"plan: icon not in the design: {', '.join(unknown)} (design/{t['design']}/ICONS.md); fix plan.md, "
                   f"then run {sprint_id} --from plan")
    # In ICONS.md but no SVG yet: the brief tells the worker to add `<name>.svg` from ICONS.md (no stop).
    return missing


def plan_problems(out, app, screens):
    """The plan's tasks; Stop when the plan breaks a rule (1 to 3 tasks, golden task last, naming each golden PNG)."""
    tasks = parse_plan(out.read_text(encoding="utf-8"))
    if not 1 <= len(tasks) <= 3:
        raise Stop(f"plan has {len(tasks)} tasks: need 1 to 3")
    if not any("golden" in f for f in tasks[-1]["files"]):
        raise Stop("plan: the last task is not the golden-test task")
    # B12b-2: T2 Files omitted 16b-cart-empty.png and the worker committed it outside Files
    pngs = [f"{app}/test/goldens/{s}.png" for s in screens if f"{app}/test/goldens/{s}.png" not in tasks[-1]["files"]]
    if pngs:
        raise Stop(f"plan: the golden task's Files do not name {', '.join(pngs)}")
    return tasks


# ---------------------------------------------------------------- draft: the next sprint, during this build
def following(sprint_id):
    """The first row after `sprint_id` in the progress file that is not Closed or Deferred."""
    rows = progress_rows(track_of(sprint_id))
    ids = [r["id"] for r in rows]
    after = rows[ids.index(sprint_id) + 1:] if sprint_id in ids else []
    return next((r["id"] for r in after if r["status"] not in ("Closed", "Deferred")), None)


def draft(sprint_id):
    """Specs (Beam) and plan (Sonnet, claude2) of the next sprint while this one builds, like /autosprint's drafter.
    The next run reuses them (spec: existing files; plan: a valid plan.md). Never stops the running sprint."""
    nxt = following(sprint_id)
    if not nxt:
        return "draft: no next sprint in the progress file"
    if (rundir(nxt) / "plan.md").exists():
        return f"draft: {nxt} has a plan already"
    _thread.tag = " (draft)"
    try:
        screens = screens_of(nxt)
        spec(nxt, screens)
        plan(nxt, screens)
    except Stop as exc:
        return f"draft: {nxt} not drafted ({exc}); its run plans it"
    finally:
        _thread.tag = ""
    return f"draft: {nxt} specs and plan ready ({', '.join(screens)})"


def parse_plan(text):
    tasks = []
    heads = list(re.finditer(r"^### (T\d+)\s*[—–-]\s*(.+)$", text, re.M))
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        body = text[m.end():end]
        body = re.split(r"^## ", body, maxsplit=1, flags=re.M)[0]  # stop at the next section

        def field(name):
            mm = re.search(rf"^\s*-\s*{name}:\s*(.*)$", body, re.M | re.I)
            return mm.group(1) if mm else ""
        tasks.append({
            "id": m.group(1), "title": m.group(2).strip(), "body": body.strip(),
            "files": re.findall(r"`([^`]+)`", field("Files")) + re.findall(r"`([^`]+)`", field("Test file")),
            "verify": next(iter(re.findall(r"`([^`]+)`", field("VERIFY"))), ""),
            "commit": next(iter(re.findall(r"`([^`]+)`", field("Commit"))), ""),
            "acs": expand_acs(field("ACs")),
            "test_file": next(iter(re.findall(r"`([^`]+)`", field("Test file"))), ""),
        })
    return tasks


def expand_acs(line):
    """`AC-16C.1 to AC-16C.3, AC-16C.7` -> ['AC-16C.1', 'AC-16C.2', 'AC-16C.3', 'AC-16C.7']."""
    def rng(m):
        return ", ".join(f"{m.group(1)}.{n}" for n in range(int(m.group(2)), int(m.group(3)) + 1))
    line = re.sub(r"(AC-[\w-]+?)\.(\d+)\s*(?:to|–|—)\s*(?:AC-[\w-]+?\.|\.)?(\d+)", rng, line)
    return list(dict.fromkeys(re.findall(r"AC-[\w-]+?\.\d+", line)))


def ac_coverage(folder, tasks):
    """{task id: AC ids of its `ACs:` line that its test file does not name} (B12b-3: T1 tested 2 of 15 ACs)."""
    missing = {}
    for task in tasks:
        path = folder / task["test_file"] if task["test_file"] else None
        text = path.read_text(encoding="utf-8") if path and path.is_file() else ""
        ids = [a for a in task["acs"] if not re.search(re.escape(a) + r"(?!\d)", text)]
        if ids:
            missing[task["id"]] = ids
    return missing


def acceptance_criteria(text):
    m = re.search(r"^## Acceptance criteria\s*$(.*?)(?=^## )", text, re.M | re.S)
    return m.group(1).strip() if m else ""


# ---------------------------------------------------------------- step 4: build (Beam Free, runner)
def sprint_branch(sprint_id):
    t = track_of(sprint_id)
    found = git(t["folder"], "branch", "--list", f"sprint/{sprint_id}-*").stdout.split()
    return found[-1].lstrip("*").strip() if found else None


def sprint_file(sprint_id):
    t = track_of(sprint_id)
    hit = sorted((t["folder"] / "docs" / "sprints").glob(f"{sprint_id}-*.md"))
    return hit[0] if hit else None


def build(sprint_id, run=True):
    t = track_of(sprint_id)
    folder, app = t["folder"], t["app"]
    plan_text = (rundir(sprint_id) / "plan.md").read_text(encoding="utf-8")
    tasks = parse_plan(plan_text)
    for task in tasks:
        if not task["files"] or not task["verify"] or not task["commit"]:
            raise Stop(f"{task['id']}: Files, VERIFY or Commit missing in plan.md")
    title = re.search(rf"^# {re.escape(sprint_id)}\s*[—–-]\s*(.+)$", plan_text, re.M)
    name = f"{sprint_id}-{slug(title.group(1) if title else 'screens')}"
    # sprint branch and sprint file (Plan + Handoff), as every sprint has (docs/sprints/README.md)
    if not sprint_branch(sprint_id):
        if git(folder, "checkout", "-q", "-b", f"sprint/{name}", t["branch"]).returncode:
            raise Stop(f"cannot create branch sprint/{name}")
    else:
        git(folder, "checkout", "-q", sprint_branch(sprint_id))
    sf = sprint_file(sprint_id) or folder / "docs" / "sprints" / f"{name}.md"
    if not sf.exists():
        sf.write_text(
            f"# {sprint_id} — {title.group(1) if title else 'screens'}\n\n- **Status:** In progress\n"
            f"- **Mode:** /autopixel (models: see SKILL.md; per-call log `review/{sprint_id}/models.txt`)\n\n"
            f"## 1. Plan (Orchestrator)\n{plan_text.split(chr(10), 1)[1].strip()}\n\n"
            f"## 2. Handoff (Orchestrator)\nOne brief per task in `review/{sprint_id}/build/T<n>.md` (task, ACs, design "
            "specs, worker lessons), run by `tools/sprint_runner.py` with the Beam Free worker.\n\n"
            "## 3. Report (Worker)\n_Filled at close from the runner summary._\n\n"
            "## 4. Review (Reviewer / Tester)\n_Filled at close from the visual review._\n\n"
            "## 5. Closure (Orchestrator)\n_Filled at close._\n", encoding="utf-8")
        git(folder, "add", sf.relative_to(folder).as_posix())
        git(folder, "commit", "-q", "-m", f"{sprint_id}: plan (autopixel)\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>")
    out = rundir(sprint_id) / "build"
    out.mkdir(exist_ok=True)
    # The runner passes the brief on the OpenCode command line (Windows limit 32 767 chars): keep the brief
    # short and put the design specs in a file the worker reads (inside the track folder, so cc-worker may read it).
    specs = "\n\n".join((rundir(sprint_id) / "spec" / f).read_text(encoding="utf-8")
                        for f in sorted(os.listdir(rundir(sprint_id) / "spec")) if f.endswith(".md"))
    (out / "specs.md").write_text(specs, encoding="utf-8")
    acs = acceptance_criteria(plan_text)
    features = sorted({m.group(1) for task in tasks for f in task["files"] for m in [re.search(r"features/([a-z_]+)/", f)] if m})
    runner_tasks = []
    for task in tasks:
        brief = out / f"{task['id']}.md"
        brief.write_text(
            f"# Brief {sprint_id} {task['id']} — {task['title']}\n"
            f"You are the Worker for sprint {sprint_id} of the Eatspot project, in {folder.as_posix()} on branch "
            f"{sprint_branch(sprint_id)}. Build only {task['id']}, commit it with the message below, then stop. "
            "Do not merge, do not push, do not touch files outside Files.\n\n"
            f"Files: {', '.join(task['files'])}\nCommit message: {task['commit']}\n"
            f"VERIFY (run from {app}/): {task['verify']}\n\n"
            "Write the tests first for this task's ACs; run them and quote the failing line (red run); then write the "
            "code until VERIFY passes. Each test file stays under 250 lines. Golden task: run the test once with "
            "--update-goldens, then VERIFY. Design values come only from the design specs; never invent values. "
            "Test every AC on your task's `ACs:` line (none is left for a later task) and name each AC id (e.g. "
            "`AC-16C.3`) in its test name; the driver stops the sprint for an AC id missing from your test file. "
            # B12b-3: T2 widened a scroll tolerance from the plan's 1.5 px to 32 px so its test would pass.
            "A tolerance (`closeTo`, `moreOrLessEquals`) is never wider than the AC or spec value: when a test fails, "
            "fix the code, not the tolerance.\n\n"
            # B12b-1 (GPT 6 Luna): T1 passed its tests early, kept polishing in 75 small patches, hit the 150-step
            # limit after 43 min and ended with nothing committed.
            "Commit early: the moment VERIFY passes, stage your files by name and commit with the message above. A "
            "task with no commit fails. Polish after that only with small extra commits, and stop when VERIFY "
            "still passes. You have at most 150 steps: reach a passing VERIFY by about step 60. Edit with few, "
            "complete changes per file (one patch per change, not line by line); re-read a file only when a patch "
            "fails.\n\n"
            # B12b-1: a feature test and the golden test both wrote 16-cart.png (they differ by a few pixels), and a
            # missing icon SVG was replaced by a hand-drawn painter.
            "A screen's golden (`expectScreenGolden` / `matchesGoldenFile`) is written only by the golden task's test "
            f"file under {app}/test/screens/; never in a feature test. An icon named in ICONS.md with no file in "
            f"{app}/assets/icons/: add `<name>.svg` with that icon's ICONS.md svg (no class / aria-hidden, add "
            "xmlns), never draw an icon by hand.\n\n"
            f"Read first, in this order: docs/sprints/app-worker-lessons.md and docs/sprints/app-visual-lessons.md "
            f"(follow every rule), then the design specs in review/{sprint_id}/build/specs.md; the artboards are in "
            f"design/{t['design']}/screens/ if a detail is missing.\n\n"
            f"## Task\n{task['body']}\n\n## Acceptance criteria (all tasks; build only yours)\n{acs}\n", encoding="utf-8")
        if len(brief.read_text(encoding="utf-8")) > 24000:
            raise Stop(f"{task['id']} brief over 24 000 chars (OpenCode command-line limit): shorten the plan")
        allowed = sorted({f"{app}/lib/features/{x}/**" for x in features} | {f"{app}/test/features/{x}/**" for x in features}
                         | {f for f in task["files"] if f.startswith(app)} | {f"{app}/test/goldens/**", f"{app}/test/screens/**"})
        runner_tasks.append({"id": task["id"], "brief": brief.as_posix(),
                             "verify": task["verify"].replace(f"{app}/", ""), "verify_cwd": app, "allowed": allowed})
    after = [{"cmd": "dart format --set-exit-if-changed .", "cwd": app}, {"cmd": "flutter analyze", "cwd": app}]
    after += [{"cmd": f"flutter test --no-pub test/features/{x}", "cwd": app} for x in features]
    plan_json = out / "runner-plan.json"
    plan_json.write_text(json.dumps({"sprint": sprint_id, "worker": BUILD_WORKER, "out_dir": out.as_posix(),
                                     "tasks": runner_tasks, "after": after}, indent=2), encoding="utf-8")
    if not run:
        return f"build files in {out}"
    sr = runner()
    record(sprint_id, "build", f"runner worker {BUILD_WORKER} = {sr.WORKERS[BUILD_WORKER]['model']} (models per task in {sprint_id}-runner.md)")
    res = stream(sprint_id, "build", [sys.executable, str(folder / "tools" / "sprint_runner.py"), str(plan_json)],
                 folder, RUNNER_LINES)
    (out / "runner-stdout.txt").write_text(res.stdout + "\n--- stderr ---\n" + res.stderr, encoding="utf-8")
    revert_generated(t)
    if res.returncode:
        raise Stop(f"build stopped (runner exit {res.returncode}); read {out / (sprint_id + '-runner.md')}")
    flags = report_flags(out / f"{sprint_id}-runner.md")
    if flags:  # B12c-1: T1 wrote "The Plan's AC needs correcting" and no step saw it; a FLAG never stops the run
        with (out / f"{sprint_id}-runner.md").open("a", encoding="utf-8") as f:
            f.write("".join(f"- FLAG: {k}: {s}\n" for k, s in flags))
        for k, _ in flags:
            record(sprint_id, "build", f"flag {k}")
    failed =after_build_failures(out / f"{sprint_id}-runner.md")
    if failed:  # B12b-1: the runner said DONE while the cart tests failed on a duplicate golden
        raise Stop(f"build: after-build check failed: {failed[0]}")
    missing = ac_coverage(folder, tasks)
    if missing:  # B12b-3: T1 left AC-16C.3 to .15 "for later tasks" and the gate passed
        lines = "".join(f"- FAIL: ac coverage {k}: {', '.join(v)}\n" for k, v in missing.items())
        with (out / f"{sprint_id}-runner.md").open("a", encoding="utf-8") as f:
            f.write(lines)
        raise Stop("ac coverage: " + "; ".join(f"{k} test file does not name {', '.join(v)}" for k, v in missing.items()))
    return f"build done: {[x['id'] for x in runner_tasks]}"


def after_build_failures(runner_md):
    """The commands of the `- FAIL:` lines in the runner summary's `## After-build checks` section."""
    text = runner_md.read_text(encoding="utf-8") if runner_md.exists() else ""
    section = re.split(r"^## After-build checks\s*$", text, maxsplit=1, flags=re.M)[1:]
    section = re.split(r"^## ", section[0], maxsplit=1, flags=re.M)[0] if section else ""
    return [m.group(1) for m in re.finditer(r"^- FAIL:\s*`([^`]+)`", section, re.M)]


def report_flags(runner_md):
    """(task, sentences) for each `### T<n>` worker report that says a Plan AC is wrong or could not be met."""
    text = runner_md.read_text(encoding="utf-8") if runner_md.exists() else ""
    reports = re.split(r"^## Worker reports\s*$", text, maxsplit=1, flags=re.M)[1:]
    reports = re.split(r"^## ", reports[0], maxsplit=1, flags=re.M)[0] if reports else ""
    flags = []
    for m in re.finditer(r"^### (T\d+)\s*\n(.*?)(?=^### |\Z)", reports, re.M | re.S):
        hits = [s.strip(" -*") for s in re.split(r"(?<=[.!?])\s+|\n", m.group(2))
                if re.search(r"could not be met|needs correcting|\bAC\b.*\b(wrong|incorrect)\b", s, re.I)]
        if hits:
            flags.append((m.group(1), " ".join(hits)[:500]))
    return flags


# ---------------------------------------------------------------- step 5-6: check and fix (pixel_review.py)
def golden_files(sprint_id):
    t = track_of(sprint_id)
    tasks = parse_plan((rundir(sprint_id) / "plan.md").read_text(encoding="utf-8"))
    files = sorted({f.replace(f"{t['app']}/", "") for task in tasks for f in task["files"]
                    if "golden" in f and f.endswith("_test.dart")})
    if not files:
        raise Stop("no golden test file in the plan")
    return files


def recheck(sprint_id):
    """After a hand fix of a FAIL screen: re-shoot and let Opus review again, with no fixer (B12b-1)."""
    return check(sprint_id, recheck=True)


def check(sprint_id, recheck=False):
    t = track_of(sprint_id)
    folder = t["folder"]
    pngs = folder / "design" / t["design"] / "exports" / "png"
    names = [s.stem for s in (rundir(sprint_id) / "spec").glob("*.md")]
    if any(not (pngs / f"{n}.png").exists() for n in names):
        subprocess.run([sys.executable, "tools/export_design_png.py", f"design/{t['design']}"], cwd=folder)
    files = golden_files(sprint_id)
    shots = subprocess.run([sys.executable, "tools/review_shots.py", sprint_id, *files], cwd=folder,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
    (rundir(sprint_id) / "shots-stdout.txt").write_text(shots.stdout + shots.stderr, encoding="utf-8")
    extra = ["--recheck"] if recheck else []  # no fixer; keeps the earlier round files (B12b-1)
    started = datetime.now().timestamp()
    res = stream(sprint_id, "check", [sys.executable, "tools/pixel_review.py", sprint_id, *files, *extra], folder,
                 CHECK_LINES)
    (rundir(sprint_id) / f"{'recheck' if recheck else 'check'}-stdout.txt").write_text(
        res.stdout + "\n--- stderr ---\n" + res.stderr, encoding="utf-8")
    revert_generated(t)
    for line in res.stdout.splitlines():
        if line.startswith(("round ", "recheck: ")):
            record(sprint_id, "check", line)
    for step, text in review_model_calls(rundir(sprint_id), started):
        record(sprint_id, step, text)
    if res.returncode not in (0, 2):
        raise Stop(f"pixel_review failed (exit {res.returncode}); see review/{sprint_id}/check-stdout.txt")
    return "check: all screens PASS" if res.returncode == 0 else "check: some screens still FAIL"


def review_model_calls(d, since=0.0):
    """(step, text) per reviewer / fixer call of this check, from the `[reviewer <model>...]` and
    `[fixer <screen> <label> <model>: ...]` reply trailers pixel_review.py writes (B12c-1: models.txt had neither)."""
    rounds, fixes = [], []
    for p in d.glob("*-review-r*.txt"):
        m = re.fullmatch(r"(.+)-review-r(\d+)\.txt", p.name)
        found = re.findall(r"^\[reviewer (\S+)(?: \([^)]*\))?: ", p.read_text(encoding="utf-8"), re.M)
        if m and found and p.stat().st_mtime >= since:
            rounds.append((int(m.group(2)), m.group(1), found[-1]))
    for p in sorted(d.glob("*-fix.txt")):
        found = re.findall(r"^\[fixer (\S+) (.+?) (\S+): ", p.read_text(encoding="utf-8"), re.M)
        if found and p.stat().st_mtime >= since:
            fixes.append(("fix", f"{found[-1][0]} {found[-1][1]} -> {found[-1][2]}"))
    lines = [("check", f"round {n} reviewer {s} -> {m}") for n, s, m in sorted(rounds)]
    first = sum(1 for n, _, _ in rounds if n == 0)  # the fix round runs between round 0 and round 1
    return lines[:first] + fixes + lines[first:]


# ---------------------------------------------------------------- step 7: gate
def gate(sprint_id):
    folder = track_of(sprint_id)["folder"]
    summary = folder / "review" / sprint_id / "review-summary.md"
    if not summary.exists():
        return [f"no review summary: {summary}"]
    text = summary.read_text(encoding="utf-8")
    problems = []
    verdicts = re.findall(r"^\|\s*(\S+)\s*\|\s*(PASS|FAIL)\s*\|", text, re.M)
    if not verdicts:
        problems.append("no screen verdicts in the review summary")
    problems += [f"{name} FAIL" for name, v in verdicts if v == "FAIL"]
    if re.search(r"^Still FAIL", text, re.M) and not any(v == "FAIL" for _, v in verdicts):
        problems.append("screens still FAIL")
    if re.search(r"Full test suite after the fixes: FAIL", text) and not (summary.parent / "baseline-ok.txt").exists():
        problems.append("suite FAIL after the fixes: run `autopixel.py baseline <id>`")
    return problems


def failing_tests(cwd, app):
    """Full app suite; returns (exit code, set of 'test/file.dart: test name' that failed)."""
    flutter = shutil.which("flutter") or str(FLUTTER_BIN / "flutter.bat")
    p = subprocess.run([flutter, "test", "--no-pub", "--reporter", "expanded"], cwd=Path(cwd) / app,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
    fails = set()
    for line in p.stdout.splitlines():
        m = re.search(r"(test/[\w/.-]+_test\.dart): (.*?) \[E\]\s*$", line.replace("\\", "/"))
        if m:
            fails.add(f"{m.group(1)}: {m.group(2)}")
    return p.returncode, fails


def baseline(sprint_id):
    """Run the full suite on the sprint head and on its base; pass when every failure also fails on the base."""
    t = track_of(sprint_id)
    folder, app = t["folder"], t["app"]
    head_rc, head = failing_tests(folder, app)
    revert_generated(t)
    if head_rc == 0:
        (rundir(sprint_id) / "baseline-ok.txt").write_text("suite passes on the sprint head\n", encoding="utf-8")
        return "baseline: suite passes"
    base = git(folder, "merge-base", "HEAD", t["branch"]).stdout.strip()
    tmp = Path(tempfile.mkdtemp(prefix="autopixel-base-"))
    try:
        git(folder, "worktree", "add", "--detach", str(tmp / "w"), base)
        subprocess.run([shutil.which("flutter") or str(FLUTTER_BIN / "flutter.bat"), "pub", "get"], cwd=tmp / "w" / app,
                       capture_output=True)
        _, base_fails = failing_tests(tmp / "w", app)
    finally:
        git(folder, "worktree", "remove", "--force", str(tmp / "w"))
        shutil.rmtree(tmp, ignore_errors=True)
    new = sorted(head - base_fails)
    report = rundir(sprint_id) / "baseline.txt"
    report.write_text(f"base {base}\nhead failures: {len(head)}\nbase failures: {len(base_fails)}\n"
                      "new failures:\n" + "\n".join(new) + "\n", encoding="utf-8")
    if new:
        raise Stop(f"{len(new)} test(s) fail only on the sprint head; see {report}")
    (rundir(sprint_id) / "baseline-ok.txt").write_text("\n".join(sorted(head)) + "\n", encoding="utf-8")
    return f"baseline: {len(head)} failures, all also fail on the base (pre-existing)"


# ---------------------------------------------------------------- step 8: inspect (Opus) and close
def inspect_prompt(sprint_id, t):
    return (f"You are the /autopixel Inspector for Track {sprint_id[0]} sprint {sprint_id} (Opus 5.5 high). Read only "
            f"these files: .claude/skills/autopixel/SKILL.md, review/{sprint_id}/models.txt, review/{sprint_id}/plan.md, "
            f"review/{sprint_id}/build/{sprint_id}-runner.md, review/{sprint_id}/review-summary.md, "
            f"review/{sprint_id}/*-review*.txt, review/{sprint_id}/*-fix.txt, review/{sprint_id}/baseline.txt (if any), "
            "docs/sprints/app-worker-lessons.md and docs/sprints/app-visual-lessons.md.\n"
            f"1. Write review/{sprint_id}/inspect.md: a table | Step | Model | Score 0-10 | Gap | for the 8 steps "
            "(find/sync, spec, plan, build, check, fix, approve, close), then a line `Driver: N/10 — <main gap>`, "
            "a line `Builder: N/10 — <main miss>`, and a list `Driver fixes` (each: the file and the exact change; "
            "at most 5; only real problems seen in these files; write `- none` when there are none). Opus applies "
            "these fixes next, so make each one exact and testable.\n"
            "2. Lessons: for each real mistake the reviewer or runner caught (skip anti-aliasing and moves under 2 px), "
            "add or extend ONE rule (one line, sprint id in brackets) in docs/sprints/app-visual-lessons.md (visual) or "
            "docs/sprints/app-worker-lessons.md (build process). Follow each file's header rules and its rule limit: "
            "merge into an existing rule when one is close. At most 3 rule edits. Also add this sprint's row to the "
            "`First-pass score` table in docs/sprints/app-visual-lessons.md from review-summary.md "
            "(`| <id> | <N/M FAIL> | <screens> | <builder model> |`). Edit nothing else.\n"
            "3. Final reply: the two score lines only.")


def inspect(sprint_id):
    t = track_of(sprint_id)
    d, timed_out = claude_call(sprint_id, "inspect", inspect_prompt(sprint_id, t), t["folder"], INSPECT_MODEL,
                               INSPECT_EFFORT, ["Read", "Glob", "Grep", "Write", "Edit"], None,
                               rundir(sprint_id) / "inspect.log", INSPECT_MIN)
    out = rundir(sprint_id) / "inspect.md"
    if not out.exists():
        raise Stop(f"inspect: no inspect.md ({'timed out' if timed_out else (d.get('result') or '')[:200]})")
    return "inspect: done"


def driver_fixes(text):
    """The numbered or bulleted items under the inspector's `Driver fixes` heading ('none' items dropped)."""
    m = re.search(r"^#*\s*Driver fixes\s*:?\s*\n(.*?)(?=^#|\Z)", text, re.S | re.M)
    items = re.findall(r"^\s*(?:\d+\.|-)\s+(.+)$", m.group(1), re.M) if m else []
    return [i.strip() for i in items if not re.fullmatch(r"(?i)none\.?|-", i.strip())]


def repair_prompt(sprint_id):
    files = ", ".join(REPAIR_FILES)
    return (f"You are the /autopixel driver repairer (Opus 5.5 high). The inspector of sprint {sprint_id} listed driver "
            f"fixes in review/{sprint_id}/inspect.md, section `Driver fixes`. This folder is a temporary worktree of "
            "main; read .claude/skills/autopixel/SKILL.md first.\n"
            f"1. Apply each fix that is a real driver problem, changing only these files: {files}. Skip a fix that "
            "needs any other file (sprint_runner.py and fix_finish.py are shared with other modes), changes a model or "
            "effort the user chose, removes a gate, or is already done in the code.\n"
            "2. Small, surgical changes in the existing style. For each code change add or update a test in "
            "tools/test_autopixel.py (no model calls in tests).\n"
            "   SKILL.md: Claude Code blocks edits under .claude/, so do not edit it there. When the code changes what "
            f"SKILL.md says, write the WHOLE updated file to review/{sprint_id}/SKILL.md.new (read the current "
            ".claude/skills/autopixel/SKILL.md first, change only the lines your fixes touch); the driver installs it.\n"
            "3. Run `python tools/test_autopixel.py` until it passes. Do not commit, stage or run any other git command.\n"
            "4. Final reply: one line per fix, `APPLIED <n>: <what changed>` or `SKIPPED <n>: <reason>`.")


def repair(sprint_id):
    """Opus applies the inspector's driver fixes on a branch from main; kept only when the files and tests pass."""
    run_dir = rundir(sprint_id)
    src = run_dir / "inspect.md"
    fixes = driver_fixes(src.read_text(encoding="utf-8")) if src.exists() else []
    report = run_dir / "driver-fix.md"

    def done(result, detail=""):
        report.write_text(f"Result: {result}\n\n{detail}".rstrip() + "\n", encoding="utf-8")
        return f"repair: {result}"
    if not fixes:
        return done("no driver fixes")
    branch = f"autopixel/driver-{sprint_id}"
    if git(REPO, "rev-parse", "--verify", "-q", f"refs/heads/{branch}").returncode == 0:
        return done(f"skipped, branch {branch} already exists (an earlier repair waits for the user)")
    tmp = Path(tempfile.mkdtemp(prefix="autopixel-driver-"))
    wt = tmp / "w"
    res = git(REPO, "worktree", "add", "-q", "-b", branch, str(wt), "main")
    if res.returncode:
        shutil.rmtree(tmp, ignore_errors=True)
        return done(f"skipped, worktree failed: {(res.stderr or res.stdout).strip()[-200:]}")
    keep_branch, result, reply = False, "", ""
    try:
        (wt / "review" / sprint_id).mkdir(parents=True, exist_ok=True)  # review/ is git-ignored
        shutil.copy(src, wt / "review" / sprint_id / "inspect.md")
        tools = ["Read", "Glob", "Grep", "Edit", "Write", "Bash(python tools/test_autopixel.py)",
                 "Bash(python tools/test_autopixel.py:*)", "Bash(python -m py_compile:*)"]
        d, timed_out = claude_call(sprint_id, "repair", repair_prompt(sprint_id), wt, INSPECT_MODEL, INSPECT_EFFORT,
                                   tools, None, run_dir / "repair.log", REPAIR_MIN)
        reply = (d.get("result") or "").strip()
        skill_new = wt / "review" / sprint_id / "SKILL.md.new"  # B12b-1..3: Opus may not edit .claude/ itself
        if skill_new.exists() and skill_new.stat().st_size > 1000 and \
                "name: autopixel" in skill_new.read_text(encoding="utf-8")[:200]:
            shutil.copy(skill_new, wt / ".claude" / "skills" / "autopixel" / "SKILL.md")
        changed = sorted(set(git(wt, "diff", "--name-only").stdout.split()
                             + git(wt, "ls-files", "--others", "--exclude-standard").stdout.split()))
        outside = [p for p in changed if p not in REPAIR_FILES]
        if changed and not outside:
            git(wt, "add", "--", *changed)  # by name; new files count in the diff
        lines = sum(int(a) + int(b) for a, b, *_ in (r.split("\t") for r in
                    git(wt, "diff", "--cached", "--numstat").stdout.splitlines()) if a.isdigit() and b.isdigit())
        (run_dir / "driver-fix.patch").write_text(git(wt, "diff", "--cached").stdout or git(wt, "diff").stdout,
                                                  encoding="utf-8")
        if timed_out:
            result = f"rejected, Opus timed out after {REPAIR_MIN} min"
        elif not changed:
            result = "no change (all fixes skipped or already done)"
        elif outside:
            result = f"rejected, changed files outside the driver: {', '.join(outside)}"
        elif lines > REPAIR_MAX_LINES:
            result = f"rejected, {lines} changed lines (limit {REPAIR_MAX_LINES})"
        else:
            failed = [" ".join(c[1:]) for c in REPAIR_TESTS
                      if subprocess.run(c, cwd=wt, capture_output=True, text=True).returncode]
            if failed:
                result = f"rejected, tests fail: {', '.join(failed)}"
            else:
                git(wt, "commit", "-q", "-m", f"autopixel: driver fixes from the {sprint_id} inspector [skip ci]\n\n"
                                              f"{reply[:1500]}\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>")
                keep_branch = True
                on_main = git(REPO, "branch", "--show-current").stdout.strip() == "main"
                dirty = git(REPO, "status", "--porcelain", "--", *REPAIR_FILES).stdout.strip()
                if not on_main or dirty:
                    result = (f"committed on {branch}, not merged: {'main has uncommitted driver edits' if dirty else 'main is not checked out in ' + str(REPO)}"
                              "; merge it by hand")
                else:
                    m = git(REPO, "merge", "--no-ff", branch, "-m", f"Merge {branch}: driver fixes [skip ci]")
                    if m.returncode:
                        git(REPO, "merge", "--abort")
                        result = f"committed on {branch}, merge failed: {(m.stderr or m.stdout).strip()[-200:]}"
                    else:
                        keep_branch = False
                        result = f"merged {branch} into main (not pushed); the next sync brings it into the track"
    finally:
        git(REPO, "worktree", "remove", "--force", str(wt))
        shutil.rmtree(tmp, ignore_errors=True)
        if not keep_branch:
            git(REPO, "branch", "-D", branch)
    return done(result, "Inspector fixes:\n" + "\n".join(f"- {f}" for f in fixes) + f"\n\nOpus reply:\n{reply}")


def revert_generated(t):
    paths = [f"{t['app']}/{g}" for g in GENERATED]
    dirty = [line[3:] for line in git(t["folder"], "status", "--porcelain", "--untracked-files=no", "--", *paths).stdout.splitlines()]
    if dirty:
        git(t["folder"], "checkout", "--", *dirty)  # tool rewrites of generated files: never part of a sprint
    return dirty


def score(text, label):
    m = re.search(rf"^{label}:\s*(\d+)\s*/\s*10\s*[—–-]?\s*(.*)$", text, re.M)
    return (m.group(1), m.group(2).strip()) if m else ("?", "")


def close(sprint_id):
    t = track_of(sprint_id)
    folder = t["folder"]
    problems = gate(sprint_id)
    if problems:
        raise Stop("gate: " + "; ".join(problems))
    branch = sprint_branch(sprint_id)
    if not branch:
        raise Stop(f"no sprint branch sprint/{sprint_id}-*")
    git(folder, "checkout", "-q", branch)
    revert_generated(t)
    run_dir = rundir(sprint_id)
    inspect_text = (run_dir / "inspect.md").read_text(encoding="utf-8") if (run_dir / "inspect.md").exists() else ""
    driver, builder = score(inspect_text, "Driver"), score(inspect_text, "Builder")
    runner_md = run_dir / "build" / f"{sprint_id}-runner.md"
    runner_text = runner_md.read_text(encoding="utf-8") if runner_md.exists() else "(no runner summary)"
    review_text = (run_dir / "review-summary.md").read_text(encoding="utf-8")
    base = (run_dir / "baseline-ok.txt").read_text(encoding="utf-8").strip() if (run_dir / "baseline-ok.txt").exists() else ""
    fix_md = run_dir / "driver-fix.md"
    repaired = fix_md.read_text(encoding="utf-8").splitlines()[0].removeprefix("Result: ") if fix_md.exists() else "not run"
    sf = sprint_file(sprint_id)
    if sf:
        text = sf.read_text(encoding="utf-8")
        report = re.split(r"^## Worker reports", runner_text, maxsplit=1, flags=re.M)[0].strip()
        text = re.sub(r"(## 3\. Report \(Worker\)\n).*?(?=^## 4\.)", lambda m: m.group(1) + report + "\n\n", text, flags=re.S | re.M)
        review = re.split(r"^(?:Main Claude account|Model use:)", review_text, maxsplit=1, flags=re.M)[0].strip()
        if base:
            review += f"\n\nSuite: failures also fail on the base commit (pre-existing):\n```\n{base}\n```"
        text = re.sub(r"(## 4\. Review \(Reviewer / Tester\)\n).*?(?=^## 5\.)", lambda m: m.group(1) + review + "\n\n", text, flags=re.S | re.M)
        closure = (f"- Approved by the gate (Opus verdicts, {date.today().isoformat()}); merged into `{t['branch']}` "
                   f"(no push).\n- Driver {driver[0]}/10: {driver[1]}\n- Builder {builder[0]}/10: {builder[1]}\n"
                   f"- Driver repair (Opus): {repaired} (`review/{sprint_id}/driver-fix.md`).\n"
                   f"- Inspector report: `review/{sprint_id}/inspect.md`; models: `review/{sprint_id}/models.txt`.\n"
                   + "".join(f"{x}\n" for x in re.findall(r"^- FLAG: .*$", runner_text, re.M)))
        text = re.sub(r"(## 5\. Closure \(Orchestrator\)\n).*\Z", lambda m: m.group(1) + closure, text, flags=re.S)
        text = text.replace("- **Status:** In progress", "- **Status:** Closed")
        sf.write_text(text, encoding="utf-8")
    progress = folder / t["progress"]
    ptext = progress.read_text(encoding="utf-8")
    row = next(r for r in progress_rows(t) if r["id"] == sprint_id)
    link = f"[{sprint_id}](../sprints/{sf.name})" if sf else sprint_id
    new_row = f"| {link} | {row['title']} | {row['screens']} | Beam Free max (autopixel) | Closed |"
    progress.write_text(ptext.replace(row["line"], new_row), encoding="utf-8")
    ratings = folder / "docs" / "sprints" / "autopixel-ratings.md"
    if not ratings.exists():
        ratings.write_text("# Autopixel ratings\n\n| Date | Sprint | Builder 0-10 | Driver 0-10 | Main miss | Driver gap |\n"
                           "|---|---|---|---|---|---|\n", encoding="utf-8")
    with ratings.open("a", encoding="utf-8") as f:
        f.write(f"| {date.today().isoformat()} | {sprint_id} | {builder[0]} | {driver[0]} | {builder[1]} | {driver[1]} |\n")
    paths = [t["progress"], "docs/sprints/autopixel-ratings.md", "docs/sprints/app-worker-lessons.md",
             "docs/sprints/app-visual-lessons.md"] + ([str(sf.relative_to(folder)).replace("\\", "/")] if sf else [])
    git(folder, "add", "--", *paths)
    git(folder, "commit", "-q", "-m", f"{sprint_id}: closure, ratings and lessons (autopixel)\n\n"
                                      "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>")
    git(folder, "checkout", "-q", t["branch"])
    res = git(folder, "merge", "--no-ff", branch, "-m", f"Merge {branch} ({sprint_id}) [skip ci]")
    if res.returncode:
        git(folder, "merge", "--abort")
        raise Stop(f"merge conflict, aborted: {(res.stderr or res.stdout).strip()[-300:]}")
    return f"closed: merged {branch} into {t['branch']} (not pushed)"


# ---------------------------------------------------------------- run: all steps
STEP_MODELS = {  # shown on each progress line, like /autosprint
    "sync": "no model", "spec": "Beam Free max (OpenCode)", "plan": "DeepSeek V4.1 Flash high (OpenCode)",
    "build": "Beam Free max (OpenCode)",
    "check": "Opus 5.5 high review (claude) + Beam Free max fix (OpenCode)",
    "baseline": "no model", "inspect": "Opus 5.5 high (claude)", "repair": "Opus 5.5 high (claude)",
    "close": "no model",
    "draft": "Beam Free max specs + DeepSeek V4.1 Flash high plan (OpenCode)",
}


def say(sprint_id, line):
    print(f"{datetime.now():%H:%M} {sprint_id} {line}", flush=True)


RUN_STEPS = ("sync", "spec", "plan", "build", "check", "baseline", "inspect", "repair", "close")


def run(sprint_id, start="sync", drafting=True):
    """All steps; `start` resumes a stopped run at that step (earlier steps are not run again).
    With `drafting`, the next sprint's specs and plan are drafted in the background from the build on."""
    log, first = [], RUN_STEPS.index(start)
    current = [start]
    drafter = []

    def start_draft():
        if not drafting or drafter:
            return

        def work():
            say(sprint_id, f"draft next | {STEP_MODELS['draft']} ...")
            try:
                msg = draft(sprint_id)
            except Exception as exc:  # a draft never stops the running sprint
                msg = f"draft: failed ({exc!r})"
            log.append(msg)
            say(sprint_id, f"draft next | {msg}")
        drafter.append(threading.Thread(target=work, daemon=True))
        drafter[0].start()

    def step(name, fn, *a):
        current[0] = name
        say(sprint_id, f"{name} | {STEP_MODELS[name]} ...")
        t0 = datetime.now()
        msg = fn(*a)
        mins = int((datetime.now() - t0).total_seconds() // 60)
        log.append(f"{name}: {msg}")
        say(sprint_id, f"{name} | {mins} min | {msg}")
        return msg

    def todo(name):
        return RUN_STEPS.index(name) >= first

    try:
        if todo("sync"):
            step("sync", sync, sprint_id)
            problems = preflight(sprint_id)
            if problems:
                raise Stop("preflight: " + "; ".join(problems))
            say(sprint_id, f"preflight | no model | OK; screens {', '.join(screens_of(sprint_id))}")
        elif todo("build") and not sprint_branch(sprint_id):
            raise Stop(f"--from {start}: no sprint branch yet; run without --from")
        screens = screens_of(sprint_id)
        if todo("spec"):
            step("spec", spec, sprint_id, screens)
        if todo("plan"):
            step("plan", plan, sprint_id, screens)
        if todo("check"):
            start_draft()  # during the build and the check (the longest steps)
        if todo("build"):
            step("build", build, sprint_id)
        if todo("check"):
            step("check", check, sprint_id)
        summary = rundir(sprint_id) / "review-summary.md"
        if not summary.exists():
            raise Stop(f"no review/{sprint_id}/review-summary.md: run from check")
        if start == "baseline" or (todo("baseline") and re.search(r"Full test suite after the fixes: FAIL",
                                                                   summary.read_text(encoding="utf-8"))):
            step("baseline", baseline, sprint_id)
        current[0] = "baseline"
        problems = gate(sprint_id)
        if problems:
            if any(p.endswith(" FAIL") for p in problems):  # a screen: fix it, Opus re-checks it, then resume
                raise Stop("gate: " + "; ".join(problems) + f"\n  read review/{sprint_id}/<screen>-review.txt; after the "
                           f"fix: python tools/autopixel.py recheck {sprint_id}") from None
            raise Stop("gate: " + "; ".join(problems))
        say(sprint_id, "gate | Opus verdicts | PASS")
        if todo("inspect"):
            step("inspect", inspect, sprint_id)
        if todo("repair"):
            step("repair", repair, sprint_id)  # never stops the sprint: a rejected repair is reported, not raised
        step("close", close, sprint_id)
    except Stop as exc:  # before the build there is no sprint branch for --from; a plain run reuses specs and plan
        resume = f" --from {current[0]}" if current[0] not in ("sync", "spec", "plan") else ""
        raise Stop(f"{exc}\n  after the fix, continue: python tools/autopixel.py run {sprint_id}{resume}") from None
    finally:
        for t in drafter:  # let the draft finish: the next run reuses it
            if t.is_alive():
                say(sprint_id, "draft next | waiting for the draft to finish ...")
            t.join()
    return log


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["run", "next", "sync", "preflight", "spec", "plan", "build", "check", "gate",
                                    "baseline", "inspect", "repair", "close", "recheck"])
    ap.add_argument("ids", nargs="+", help="sprint id(s); for next: B or C")
    ap.add_argument("--no-run", action="store_true", help="build: write the briefs and runner plan only")
    ap.add_argument("--no-draft", action="store_true", help="run: do not draft the next sprint during the build")
    ap.add_argument("--from", dest="start", choices=RUN_STEPS, default="sync",
                    help="run: resume a stopped sprint at this step (the STOPPED line names it)")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "next":
            nxt = next_sprint(a.ids[0])
            print(f"{nxt[0]} {' '.join(nxt[1])}" if nxt else "none")
            return 0
        for sid in a.ids:
            if a.cmd == "run":
                print("\n".join(run(sid, a.start if sid == a.ids[0] else "sync", not a.no_draft)))  # --from: first id only
            elif a.cmd == "preflight":
                problems = preflight(sid)
                print("\n".join(problems) if problems else "preflight OK")
                if problems:
                    return 2
            elif a.cmd == "gate":
                problems = gate(sid)
                print("\n".join(problems) if problems else "gate PASS")
                if problems:
                    return 2
            elif a.cmd in ("spec", "plan"):
                print(globals()[a.cmd](sid, screens_of(sid)))
            elif a.cmd == "build":
                print(build(sid, run=not a.no_run))
            else:
                print(globals()[a.cmd](sid))
    except Stop as exc:
        print(f"STOPPED {exc}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
