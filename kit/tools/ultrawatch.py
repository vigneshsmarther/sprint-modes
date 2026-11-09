"""Live progress lines for an Ultrapixel run, from files only (no model calls, no tokens).

Usage: python tools/ultrawatch.py [--account claude2|claude] [--root <track folder>]     (Ctrl+C stops)
tools/ultrapixel.py starts the same watcher itself for every run.

It follows the newest headless orchestrator session (first prompt holds "ULTRAPIXEL MODE") in the
account's transcript folder and prints one line per step: subagents started and finished, build,
review and fixer commands, background tasks finished, and every new commit on the current branch.
"""
import argparse
import json
import re
import subprocess
import threading
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ACCOUNTS = {"claude": Path.home() / ".claude", "claude2": Path.home() / ".claude-account2"}
POLL_S = 10
# Bash commands worth a line: (pattern, label)
STEPS = [(r"tools/sprint_runner\.py", "Build started (sprint_runner)"),
         (r"qoder-run\.sh\s+\S+\s+(\d+)", "Qoder task T{0} started"),
         (r"qoder-result\.py\s+\S+\s+(\d+)", "Qoder task T{0} checked"),
         (r"tools/pixel_review\.py.*--fix\s+(\S+)", "Fixer started: {0}"),
         (r"tools/pixel_review\.py(?!.*--fix\s)", "Review started (pixel_review)"),
         (r"tools/review_shots\.py", "Screenshots (review_shots)"),
         (r"tools/export_design_png\.py", "Design PNG export"),
         (r"git merge main", "Sync: git merge main"),
         (r"git merge .*--no-ff|--no-ff", "Close: merge into the track branch"),
         (r"dart format", "Check: dart format"),
         (r"flutter analyze", "Check: flutter analyze"),
         (r"quiet_test\.py flutter test --no-pub((?:\s+[\w/.-]+\.dart)*)", "Tests: {0}")]  # no files = full suite


def when(d):
    """Local HH:MM of a transcript record (its timestamp is UTC), or now."""
    try:
        return datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).astimezone().strftime("%H:%M")
    except (KeyError, ValueError):
        return datetime.now().strftime("%H:%M")


def project_dir(account):
    return ACCOUNTS[account] / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(ROOT))


class Watcher(threading.Thread):
    def __init__(self, account, say, new_only=True):
        """say(text, when): when is the event's local HH:MM. new_only: ignore sessions that already exist."""
        super().__init__(daemon=True)
        self.dir, self.say, self.stop = project_dir(account), say, threading.Event()
        self.file, self.pos, self.seen, self.agents = None, 0, set(), {}
        self.head, self.head_time = self.git_head()
        self.skip = set(self.dir.glob("*.jsonl")) if new_only else set()  # not orchestrator sessions

    def git_head(self):
        """(hash and subject, commit time) of HEAD."""
        out = subprocess.run(["git", "log", "-1", "--format=%ct %h %s"], cwd=ROOT, capture_output=True, text=True,
                             encoding="utf-8", errors="replace").stdout.strip()
        t, _, head = out.partition(" ")
        return head, int(t) if t.isdigit() else 0

    def find(self):
        """Switch to the newest headless orchestrator session (its first prompt holds ULTRAPIXEL MODE)."""
        for p in sorted(self.dir.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:5]:
            if p == self.file:
                return
            if p in self.skip:
                continue
            try:
                with p.open(encoding="utf-8", errors="replace") as f:
                    for line in f:
                        d = json.loads(line)
                        if d.get("type") == "user":
                            break
                    else:
                        continue  # no prompt yet; look again next time
            except (OSError, ValueError):
                continue
            if "ULTRAPIXEL MODE" in json.dumps((d.get("message") or {}).get("content")):
                self.file, self.pos = p, 0
                self.say(f"watching orchestrator session {p.stem[:8]}", datetime.now().strftime("%H:%M"))
                return
            self.skip.add(p)  # an interactive session

    def event(self, d):
        if d.get("type") == "queue-operation" and d.get("operation") == "enqueue":
            m = re.search(r"<task-id>(.*?)</task-id>.*?<summary>(.*?)</summary>", d.get("content") or "", re.S)
            if m and m.groups() not in self.seen:
                self.seen.add(m.groups())
                return m[2].replace("Agent ", "").replace('"', "")
            return None
        c = (d.get("message") or {}).get("content")
        if not isinstance(c, list):
            return None
        out = []
        for b in c:
            if b.get("type") == "tool_result" and b.get("tool_use_id") in self.agents:  # a subagent run in the foreground
                desc = self.agents.pop(b["tool_use_id"])
                if "Async agent launched" not in json.dumps(b.get("content"))[:300]:
                    out.append(f"{desc} finished")
            if b.get("type") != "tool_use" or b.get("id") in self.seen or d.get("type") != "assistant":
                continue
            self.seen.add(b.get("id"))
            i = b.get("input") or {}
            if b["name"] == "Agent":
                self.agents[b["id"]] = i.get("description", "agent")
                out.append(f"{i.get('subagent_type', 'agent')} started: {i.get('description', '')}")
            elif b["name"] == "Bash":
                for pat, label in STEPS:  # a chained command can hold several steps
                    m = re.search(pat, i.get("command", ""))
                    if m:
                        out.append(label.format(*[(g or "").strip() or "full suite" for g in m.groups()]))
        return "; ".join(out) or None

    def tick(self):
        self.find()
        if self.file:
            try:
                with self.file.open(encoding="utf-8", errors="replace") as f:
                    f.seek(self.pos)
                    for line in f:
                        if not line.endswith("\n"):
                            break  # half-written line; read it next time
                        self.pos += len(line.encode("utf-8"))
                        try:
                            d = json.loads(line)
                        except ValueError:
                            continue
                        msg = self.event(d)
                        if msg:
                            self.say(msg, when(d))
            except OSError:
                pass
        head, t = self.git_head()
        if head and head != self.head:
            self.head = head
            if t >= self.head_time:  # a checkout of an older branch tip is no new commit (C11b logged C11's merge)
                self.head_time = t
                self.say(f"commit {head}", datetime.now().strftime("%H:%M"))

    def run(self):
        while not self.stop.wait(POLL_S):
            self.tick()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--account", choices=ACCOUNTS, default="claude2", help="orchestrator account")
    ap.add_argument("--root", help="track folder to watch (default: the folder this script is in)")
    args = ap.parse_args()
    if args.root:
        global ROOT
        ROOT = Path(args.root).resolve()
    w = Watcher(args.account, lambda text, t: print(f"{t} {text}", flush=True), new_only=False)
    print(f"Watching {w.dir} (Ctrl+C stops)", flush=True)
    try:
        w.tick()  # catch up on a session that is already running
        w.run()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
