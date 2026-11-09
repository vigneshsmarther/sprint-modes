"""DeepSeek drafter: draft the next sprint with DeepSeek V4.1 Flash (high) in OpenCode, then lint it.

Usage (from the repo root):
  python tools/ds_draft.py start <SPRINT> --running <ID> --slice "<text>"   step 0: prints the CONFIRM? line
  python tools/ds_draft.py confirm <SPRINT> [--reply "CONFIRMED <SPRINT>"]   steps 1-7, then the lint

The drafter is the OpenCode agent `cc-drafter` (~/.config/opencode/agents/cc-drafter.md): it follows
.claude/agents/drafter.md and writes only in D:/sprint-drafts/sadath/draft-<SPRINT>/. The orchestrator checks the
CONFIRM? line itself (progress.md, roadmap, pending.md) before `confirm`. After `confirm` the Opus `draft-checker`
agent pre-checks the draft (`.claude/agents/draft-checker.md`). State and logs: draft folder, ds-*.json / ds-report.md.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import sprint_runner as sr

DRAFTS = Path("D:/sprint-drafts/sadath")
MODEL = "opencode-go/deepseek-v4.1-flash#high"
STEP0_MIN, DRAFT_MIN = 20, 120
CONFIRM_RE = re.compile(r"CONFIRM\?\s+([SWBC]\d+[a-z]?)\b[ \t]*(.*)")
PROMPT = """You draft sprint {sid} for the Eatspot project. The running (or next to run) sprint is {running}; its draft
or sprint file: {running_ref}. Slice: {slice}.
Draft ONLY {sid} (or its first part if it must be split, checklist 12). Follow `.claude/agents/drafter.md` and its
layer file exactly. Write only in {folder}/. Start with step 0: write confirm.md and reply with the `CONFIRM? <id>
<slice>` line, then stop and wait."""


def folder(sid):
    return DRAFTS / f"draft-{sid}"


def run(args, log, minutes):
    """One `opencode run`; waits until the session is idle; returns (session id, summary)."""
    sid, _, timed_out = sr.run_opencode(args, log, minutes)
    if not sid:
        sys.exit(f"opencode started no session; see {log}")
    data, outcome = sr.wait_idle(sid)
    info = sr.summarise(data)
    info["outcome"], info["timed_out"] = outcome, timed_out
    return sid, info


def model_ok(info):
    return info["models"] and all("deepseek-v4.1-flash" in m for m in info["models"])


def start(a):
    f = folder(a.sprint)
    f.mkdir(parents=True, exist_ok=True)
    ref = a.running_ref or next((str(p) for p in sorted(folder(a.running).glob(f"{a.running}-*.md"))), a.running)
    prompt = PROMPT.format(sid=a.sprint, running=a.running, running_ref=ref, slice=a.slice, folder=f.as_posix())
    before = set(sr.changed_paths())
    t0 = time.time()
    session, info = run(["--agent", "cc-drafter", "-m", MODEL, prompt], f / "ds-step0.log", STEP0_MIN)
    state = {"sprint": a.sprint, "session": session, "base": sr.head(), "before": sorted(before),
             "step0_min": round((time.time() - t0) / 60, 1), "step0": info}
    (f / "ds-state.json").write_text(json.dumps(state, indent=1), encoding="utf-8")
    m = CONFIRM_RE.search(info["report"] or "")
    print(f"session {session}, {state['step0_min']} min, models {info['models']}")
    if not model_ok(info):
        print(f"MODEL CHECK: FAIL {info['models']}")
        return 2
    if not m:
        print("NO CONFIRM? LINE. Reply:\n" + (info["report"] or "")[-1500:])
        return 2
    print(m.group(0))
    print(f"Check it, then: python tools/ds_draft.py confirm {a.sprint}")
    return 0


def confirm(a):
    f = folder(a.sprint)
    state = json.loads((f / "ds-state.json").read_text(encoding="utf-8"))
    reply = a.reply or f"CONFIRMED {a.sprint}"
    t0 = time.time()
    _, info = run(["--agent", "cc-drafter", "-m", MODEL, "--session", state["session"], reply], f / "ds-draft.log",
                  DRAFT_MIN)
    minutes = round((time.time() - t0) / 60, 1)
    leaked = sorted(set(sr.changed_paths()) - set(state["before"]))
    lint = subprocess.run([sys.executable, str(Path(__file__).with_name("draft_lint.py")), str(f)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    state.update({"draft_min": minutes, "draft": info, "repo_files_changed": leaked,
                  "lint": lint.stdout.strip().splitlines()[-1:] if lint.stdout else []})
    (f / "ds-state.json").write_text(json.dumps(state, indent=1), encoding="utf-8")
    t = info["tokens"]
    report = [f"# DeepSeek draft {a.sprint}", "",
              f"- Model: {', '.join(info['models'])} ({info.get('variant')}); check {'PASS' if model_ok(info) else 'FAIL'}",
              f"- Minutes: step 0 {state['step0_min']}, draft {minutes}; turns {info['turns']}; outcome {info['outcome']}",
              f"- Tokens: in {t['in']}, out {t['out']}, cache read {t['cache_read']}",
              f"- Repo files changed by the drafter: {', '.join(leaked) or 'none'}",
              "", "## Lint", "```", lint.stdout.strip(), "```", "", "## Final reply", info["report"] or "(none)"]
    (f / "ds-report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report[:7]))
    print(lint.stdout.strip().splitlines()[-1] if lint.stdout else "lint: no output")
    if leaked:
        print("WARNING: the drafter changed repo files; look at them before anything else (never delete blindly)")
    return 0 if model_ok(info) and not leaked else 2


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("sprint")
    s.add_argument("--running", required=True)
    s.add_argument("--running-ref", help="path of the running sprint's file or draft (default: its draft folder)")
    s.add_argument("--slice", required=True)
    c = sub.add_parser("confirm")
    c.add_argument("sprint")
    c.add_argument("--reply")
    a = ap.parse_args(argv)
    return start(a) if a.cmd == "start" else confirm(a)


if __name__ == "__main__":
    sys.exit(main())
