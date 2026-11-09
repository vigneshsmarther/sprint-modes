"""Run the Track B / C review + fix loop for one sprint without the orchestrator watching.

Usage (from the repo root, after review_shots.py built review/BN/):
    python tools/pixel_review.py BN <golden test files> [--fix-rounds 1]
    python tools/pixel_review.py BN <golden test files> --fix <screen> "<user note>"   (one fixer run on the
        user's note, then that screen is reviewed again)
    python tools/pixel_review.py BN <golden test files> --recheck   (after a hand fix: review only, no fixer;
        writes <name>-review-r<next>.txt and keeps the fix rounds in the summary)

Golden test paths are relative to the app folder (the same list as review_shots.py, which also
picks the app from the sprint id: B = customer_app/, C = restaurant_app/).
The Opus reviewer runs as headless `claude -p` on the MAIN Claude account (~/.claude, $200 plan):
CLAUDE_CONFIG_DIR is removed from its environment, because the orchestrator runs in `claude2`
(~/.claude-account2, $20 plan) and every child would inherit it. The fixer runs in OpenCode.
Per round:
1. A screen whose measured report has 0 bands and no size difference is PASS without a model call.
   All other screens are reviewed in ONE Opus session (effort high, REVIEW_MINUTES cap) with the
   rules in docs/sprints/app-visual-review.md: it reads the side-by-side cut images and the reports
   and writes findings with their cause and file. Saves review/BN/<name>-review.txt.
   (Until B7c: one DeepSeek session per screen; it listed noise and missed real defects.)
2. For each FAIL, a Beam Free max fixer (2026-11-10; was Haiku high on claude2, GPT 6 Luna, DeepSeek) (OpenCode cc-worker, FIX_MINUTES cap; /autopixel,
   2026-11-09; was Sonnet high) fixes the findings,
   refreshes the screen's golden and commits `BN: fix <name>`. Fixers run one at a time (one git
   index), and no new fixer starts after FIX_BUDGET_MIN; the rest is left to the orchestrator. A
   stopped fixer's uncommitted edits are stashed, not kept.
3. review_shots.py rebuilds the goldens, diffs and images; the next round reviews only the fixed
   screens that still have bands.
If a fixer committed, it runs the app's full test suite once (no golden update): a fix to a shared
widget can break other screens' goldens. Then it rebuilds the images with the verdicts in the titles, writes review/BN/review-summary.md (with
the $200-account minutes and tokens) and prints it plus the "Review screenshots" section.
Exit 0 = every screen PASS, 2 = some FAIL remain.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
FLUTTER_BIN = Path("C:/src/flutter-3.44.1/bin")  # app-worker-lessons rule 41: this Flutter first for every child
if FLUTTER_BIN.is_dir():
    os.environ["PATH"] = str(FLUTTER_BIN) + os.pathsep + os.environ.get("PATH", "")
import review_shots  # noqa: E402

CLAUDE = str(Path.home() / ".local" / "bin" / "claude.exe")
REVIEW_MODEL, REVIEW_EFFORT = "opus", "high"  # user decision (2026-11-09, /autopixel): Opus 5.5 high checks
# FIX_MODEL `claude2:<model>#<effort>` runs `claude -p` on claude2 (Haiku used it until 2026-11-10); else OpenCode
FIX_MODEL = "opencode-go/beam-free#max"  # 2026-11-10: Beam Free max, OpenCode (spare claude2); was Haiku high on claude2
FIX_TOOLS = ["Read", "Edit", "Write", "Glob", "Grep", "Bash(python tools/fix_finish.py:*)", "Bash(git status:*)",
             "Bash(git diff:*)"]
REVIEW_TOOLS = ["Read", "Glob", "Grep"]
RULES = (ROOT / "docs" / "sprints" / "app-visual-review.md").read_text(encoding="utf-8")
TRACK_BRANCH = {"B": "track/customer-ui", "C": "track/restaurant-ui"}
REVIEW_MINUTES = 8       # one Opus session for all screens of a round
FIX_MINUTES = 8          # B7a: DeepSeek fixers took 4-40 min and the slow ones changed nothing useful
FIX_BUDGET_MIN = 12      # no new fixer starts after this many minutes of fixing
USAGE = []               # one line per Claude call, for the summary


def claude_run(prompt, log, model, effort, tools, minutes, role, account=None):
    """Run `claude -p` on the main account, or on `account` (a config dir: claude2); return (reply, timed out)."""
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CONFIG_DIR"}  # the reviewer: not claude2's $20 account
    if account:
        env["CLAUDE_CONFIG_DIR"] = account
    cmd = [CLAUDE, "-p", prompt, "--model", model, "--effort", effort, "--output-format", "json",
           "--no-session-persistence", "--permission-mode", "dontAsk", "--strict-mcp-config", "--allowedTools", *tools]
    try:
        p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, timeout=minutes * 60)
        out, err, timed_out = p.stdout, p.stderr, False
    except subprocess.TimeoutExpired as exc:
        def dec(b):
            return b.decode("utf-8", "replace") if isinstance(b, bytes) else (b or "")
        out, err, timed_out = dec(exc.stdout), dec(exc.stderr), True
    log.write_text(out + "\n--- stderr ---\n" + err, encoding="utf-8")
    try:
        d = json.loads(out[out.index("{"):])
    except ValueError:
        USAGE.append(f"{role}: no result ({'timed out' if timed_out else 'error'})")
        return err.strip()[-500:], timed_out
    u = d.get("usage") or {}
    usage = (f"{role} {'/'.join(d.get('modelUsage') or {})}{'' if account else ' (claude)'}: {round(d.get('duration_ms', 0) / 60000, 1)} min, "
             f"{d.get('num_turns')} turns, in {u.get('input_tokens', 0)}, out {u.get('output_tokens', 0)}, "
             f"cache read {u.get('cache_read_input_tokens', 0)}, cache write {u.get('cache_creation_input_tokens', 0)}")
    USAGE.append(usage)
    return f"{d.get('result', '')}\n[{usage}]", timed_out


def worker_flags(sprint):
    """The '- Flag' lines of the sprint file's section 3 Report (B9b: the diff missed a flagged 20 vs 24 px icon)."""
    for doc in (ROOT / "docs" / "sprints").glob(f"{sprint}-*.md"):
        report = doc.read_text(encoding="utf-8").split("## 3.", 1)[-1].split("## 4.", 1)[0]
        return [line.strip() for line in report.splitlines() if line.strip().lower().startswith("- flag")]
    return []


def review_all(out, sprint, names):
    """Review the screens of one round; return {name: PASS | FAIL} and write <name>-review.txt."""
    verdicts, ask = {}, []
    for name in names:
        report = (out / f"{name}-report.txt").read_text(encoding="utf-8")
        _, bands, size_issue = review_shots.diff_stats(report)
        if bands == 0 and not size_issue:
            (out / f"{name}-review.txt").write_text(
                f"=== {name}\n(none: the measured report has 0 bands)\nVERDICT: PASS\nREASON: images match.\n",
                encoding="utf-8")
            verdicts[name] = "PASS"
        else:
            ask.append((name, report))
    if not ask:
        return verdicts
    design = f"design/{review_shots.DESIGN_NAME}"
    where = "\n".join(f"- {f}" for f in sprint_files(sprint)) or "- (see REPO_MAP.md)"
    blocks = []
    for name, report in ask:
        cuts = "\n".join(f"- {p}" for p in sorted(out.glob(f"{name}-cut*.png")))
        blocks.append(f"### {name}\nArtboard: {design}/screens/{name}.html\nImages (DESIGN | APP | DIFF):\n{cuts}\n"
                      f"MEASURED REPORT:\n{report}")
    prompt = (f"{RULES}\n\n## This round: sprint {sprint}, {len(ask)} screen(s)\n"
              f"This sprint's code files (start here when you name a cause):\n{where}\n\n" + "\n\n".join(blocks))
    flags = worker_flags(sprint)
    if flags:  # the diff can miss a small size or shift the worker measured
        prompt += ("\n\n## Worker flags\nCheck each against the images; one that shows on a screen above is a "
                   "finding (name the shared widget as the cause), even if the report has no band there.\n"
                   + "\n".join(flags))
    reply, timed_out = claude_run(prompt, out / "review-opus.log", REVIEW_MODEL, REVIEW_EFFORT, REVIEW_TOOLS,
                                  REVIEW_MINUTES, "reviewer")
    parts = {m.group(1).strip(): m.group(2) for m in re.finditer(r"^===\s*(\S+)\s*\n(.*?)(?=^===|\Z)", reply, re.M | re.S)}
    for name, _ in ask:
        text = parts.get(name)
        if text is None:
            text = (f"VERDICT: FAIL\nREASON: the reviewer gave no block for this screen"
                    f"{f' (stopped at {REVIEW_MINUTES} min)' if timed_out else ''}.")
        (out / f"{name}-review.txt").write_text(f"=== {name}\n{text.strip()}\n", encoding="utf-8")
        m = re.search(r"VERDICT:\s*(PASS|FAIL)", text)
        verdicts[name] = m.group(1) if m else "FAIL"  # no clear verdict counts as FAIL
    return verdicts


def test_file_of(name, files):
    for f in files:
        if re.search(rf"expectScreenGolden\(\s*\w+\s*,\s*'{re.escape(name)}'", (review_shots.APP / f).read_text(encoding="utf-8")):
            return f
    return files[0]


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                          errors="replace").stdout.strip()


def sprint_files(sprint):
    """The app's lib files this sprint changed: where the reviewer and fixer look first."""
    app = review_shots.APP.name
    base = git("merge-base", "HEAD", TRACK_BRANCH[sprint[0].upper()])
    return [f for f in git("diff", "--name-only", f"{base}..HEAD", "--", f"{app}/lib").split() if f] if base else []


def fix(out, sprint, name, files, note=None):
    findings = note or (out / f"{name}-review.txt").read_text(encoding="utf-8")
    test = test_file_of(name, files)
    app, design = review_shots.APP.name, f"design/{review_shots.DESIGN_NAME}"
    where = "\n".join(f"- {f}" for f in sprint_files(sprint)) or "- (see REPO_MAP.md)"
    prompt = (f"Track {sprint[0]} sprint {sprint}, fixer. Fix ONLY these visual review findings for screen `{name}` of "
              f"the app in {app}/. The design is the truth: {design}/screens/{name}.html and "
              f"{design}/KIT.md / components.css (grep only the classes in the findings). Do not change other screens, "
              f"tests' expectations (one exception at the end), design/, pubspec.yaml or CI.\n\n"
              f"The code is in these files (this sprint's changes; start here, do not search the repo):\n{where}\n\n"
              f"{findings}\n\n"
              f"Read docs/sprints/app-visual-lessons.md first: mistakes earlier fixers corrected (check your screen "
              f"for each one too).\n\n"
              f"You have {FIX_MINUTES} minutes: the reviewer names the cause and file; fix it once; skip what needs a big "
              f"change. Never change tests' expectations to hide a difference, never `git add -A` or `.`, never push. "
              f"Never change or loosen a test expectation to fit your layout (a range, a weaker matcher, a removed "
              f"check); if a test disagrees with the artboard (other than the exact-value case below), say so and "
              f"commit nothing (B12b-1). "
              f"When the code is fixed, finish with ONE shell call: `python tools/fix_finish.py {sprint} {name} {test} "
              f"<every file you changed, repo-relative>`. It formats, analyzes, refreshes the golden, runs the tests "
              f"that import your files and commits. If it prints FAILED, fix that and run it again. A unit test that "
              f"pins the exact old value you changed to match the design (B12a-2: a 20 px padding fixed to 12): update "
              f"that one expectation to the design value, add the test file to the command and name it in your reply. "
              f"A missing icon (named in {design}/ICONS.md, no file in {app}/assets/icons/): add `<name>.svg` with "
              f"its ICONS.md svg (drop class and aria-hidden, add xmlns) and pass it to the command; never draw an "
              f"icon by hand (B12b-1). "
              f"Final reply: max 5 lines.")
    import sprint_runner as sr
    if FIX_MODEL.startswith("claude2:"):  # Haiku on claude2 ($20): headless `claude -p` in this track folder
        model, _, effort = FIX_MODEL.split(":", 1)[1].partition("#")
        reply, timed_out = claude_run(prompt, out / f"{name}-fix.log", model, effort or "high", FIX_TOOLS, FIX_MINUTES,
                                      f"fixer {name} {model} {effort} (claude2)", account=sr.ACCOUNT2)
        reply += " (timed out)" if timed_out else ""
    else:  # an OpenCode model (cc-worker); the brief is a command-line argument (keep it short)
        sid, _, timed_out = sr.run_opencode(["--agent", "cc-worker", "-m", FIX_MODEL, prompt],
                                            out / f"{name}-fix.log", FIX_MINUTES)
        info = sr.summarise(sr.wait_idle(sid)[0]) if sid and not timed_out else {}  # the session outlives `opencode run`
        usage = (f"fixer {name} {info.get('models') or FIX_MODEL} {info.get('variant') or ''}: "
                 f"{info.get('minutes', '?')} min, {info.get('turns', '?')} turns")
        USAGE.append(usage)
        reply = f"{info.get('report') or '(no reply)'}\n[{usage}]" + (" (timed out)" if timed_out else "")
    if timed_out:  # keep a half-done fix out of the tree, but recoverable
        if git("status", "--porcelain", "--untracked-files=no", "--", app):
            git("stash", "push", "-m", f"{sprint} fixer {name}: stopped at {FIX_MINUTES} min", "--", app)
        reply = f"STOPPED at the {FIX_MINUTES} min cap; uncommitted edits stashed.\n{reply}"
    (out / f"{name}-fix.txt").write_text(reply + "\n", encoding="utf-8")  # read at close for the visual lessons


def suite_excerpt(text, tail=2500):
    """The failing test names first (Flutter lines ending in ' [E]'), then a log tail cut at a line start."""
    names = []
    for line in text.splitlines():
        m = re.match(r"\s*(?:\d+:\d+\s+[-+~\d\s]*:\s*)?(.+?)\s*\[E\]\s*$", line)
        if m and m.group(1) not in names:
            names.append(m.group(1))
    out = ["Failing tests:"] + [f"- {n}" for n in names] if names else ["Failing tests: not found in the output"]
    text = text.strip()
    if len(text) > tail:
        text = text[-tail:]
        text = text[text.find("\n") + 1:] if "\n" in text else text
    return out + ["```", text, "```"]


def rebuild(sprint, files):
    subprocess.run([sys.executable, str(ROOT / "tools" / "review_shots.py"), sprint, *files], cwd=ROOT,
                   capture_output=True)  # refresh goldens, diffs, reports and cut images


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # B7a/B7b: cp1252 console crashed on "→"
    t0 = time.time()
    args = [a for a in sys.argv[1:]]
    rounds = 1  # B6: a second round took ~1 h and mostly chased text anti-aliasing
    if "--fix-rounds" in args:
        i = args.index("--fix-rounds")
        rounds = int(args[i + 1])
        del args[i:i + 2]
    recheck = "--recheck" in args  # autopixel recheck after a hand fix: no fixer, keep the earlier round files
    if recheck:
        args.remove("--recheck")
        rounds = 0
    note = None
    if "--fix" in args:  # the user's `fix NN: <note>` at approval
        i = args.index("--fix")
        note = (args[i + 1], "USER NOTE (the user looked at the screenshots):\n" + args[i + 2])
        del args[i:i + 3]
    sprint, files = args[0], args[1:]
    review_shots.set_track(sprint)
    start_head = git("rev-parse", "HEAD")
    out = ROOT / "review" / sprint
    if note:
        fix(out, sprint, note[0], files, note[1])
        rebuild(sprint, files)
        rounds = 0
    names = [n for n in review_shots.golden_names(files) if not re.search(r"-(320|360)$", n)
             and (out / f"{n}-report.txt").exists()]
    if note:
        names = [n for n in names if n == note[0]]
    results, todo, for_orchestrator = {}, list(names), []
    for rnd in range(rounds + 1):
        verdicts = review_all(out, sprint, todo)
        for name in todo:
            results[name] = (verdicts[name], rnd)
            src = out / f"{name}-review.txt"  # keep each round: the next round overwrites <name>-review.txt
            n = len(list(out.glob(f"{name}-review-r*.txt"))) if recheck else rnd  # B12b-1: recheck overwrote r0
            if src.exists():
                (out / f"{name}-review-r{n}.txt").write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            print(f"{'recheck:' if recheck else f'round {rnd}:'} {name} {verdicts[name]}", flush=True)
        todo = [n for n in todo if results[n][0] == "FAIL"]
        if not todo or rnd == rounds:
            break
        fix_start, fixed = time.time(), []
        for name in todo:
            if time.time() - fix_start > FIX_BUDGET_MIN * 60:
                for_orchestrator.append(f"{name} (fix budget of {FIX_BUDGET_MIN} min used)")
            else:
                print(f"fix: {name} started ({FIX_MODEL})", flush=True)
                fix(out, sprint, name, files)
                print(f"fix: {name} done", flush=True)
                fixed.append(name)
        todo = fixed
        if not todo:
            break
        rebuild(sprint, files)
    shots = subprocess.run([sys.executable, str(ROOT / "tools" / "review_shots.py"), sprint, "--no-test", *files],
                           cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    # The first run of a sprint sets the first-pass score; later runs (after fixes) must not overwrite it.
    first_file = out / "first-pass.txt"
    if not first_file.exists() and not note and not recheck:
        first_fails = sum(1 for _, r in results.values() if r > 0) + \
            sum(1 for v, r in results.values() if r == 0 and v == "FAIL")
        first_file.write_text(f"{first_fails}/{len(results)}\n", encoding="utf-8")
    first = first_file.read_text(encoding="utf-8").strip() if first_file.exists() else "-"
    lines = [f"# {sprint} visual review", "",
             f"First pass: {first} FAIL (copy to docs/sprints/app-visual-lessons.md → First-pass score)",
             f"Review loop time: {round((time.time() - t0) / 60)} min",
             "", "| Screen | Verdict | Fix rounds |", "|---|---|---|"]
    if recheck:  # keep the automated fix rounds of the last check (B12b-1: the recheck reset them to 0)
        old = (out / "review-summary.md").read_text(encoding="utf-8") if (out / "review-summary.md").exists() else ""
        prev = dict(re.findall(r"^\|\s*(\S+)\s*\|\s*(?:PASS|FAIL)\s*\|\s*(\d+)", old, re.M))
        results = {n: (v, f"{prev.get(n, '0')} + recheck") for n, (v, _) in results.items()}
    lines += [f"| {n} | {v} | {r} |" for n, (v, r) in results.items()]
    fails = [n for n, (v, _) in results.items() if v == "FAIL"]
    if fails:
        lines += ["", "Still FAIL (findings in review/<sprint>/<name>-review.txt): " + ", ".join(fails)]
    if for_orchestrator:
        lines += ["Not sent to a fixer (orchestrator fixes or lists as open): " + "; ".join(for_orchestrator)]
    if git("rev-parse", "HEAD") != start_head:  # a fix to a shared widget can break other screens' goldens
        suite = subprocess.run([sys.executable, str(ROOT / "tools" / "quiet_test.py"), "flutter", "test", "--no-pub"],
                               cwd=review_shots.APP, capture_output=True, text=True, encoding="utf-8",
                               errors="replace")
        lines += ["", f"Full test suite after the fixes: {'pass' if suite.returncode == 0 else 'FAIL'}"]
        if suite.returncode:
            lines += suite_excerpt(suite.stdout)
    lines += ["", "Model use:"] +[f"- {u}" for u in USAGE or ["none (no screen needed a model)"]]
    (out / "review-summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(shots[shots.find("## Review screenshots"):] if "## Review screenshots" in shots else shots[-1500:])
    sys.exit(2 if fails else 0)


if __name__ == "__main__":
    main()
