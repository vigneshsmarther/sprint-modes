"""Draft lint: the machine checks of a sprint draft, 0 tokens. The drafter runs it before hand-over, the
orchestrator before its draft check, so the model review only has to judge the slice, edge cases and design.

Usage (from the repo root):
  python tools/draft_lint.py D:/sprint-drafts/sadath/draft-W7c [--ref main]

Reads the draft folder (sprint file `<ID>-*.md`, `brief-<ID>-T<n>.md`, `notes.md`, `confirm.md`, the build
script) and the repo at --ref (default main) with read-only git. Prints `ERROR` / `WARN` lines and a summary;
exit 1 when there is an ERROR. Rules: `.claude/agents/drafter.md` (steps 3, 4, 6 and checklist 7, 11, 12, 13).
No dependencies.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_DIRS = ("restaurant_app/", "customer_app/", "backend/")
CHECKLIST = range(1, 23)  # 22: app usability (demo findings D0-D4)
MAX_TASKS = 8
MAX_TURNS = 45
MAX_TEST_LINES = 300
NEAR_CAP_LINES = 250  # G10 (S13b, W8c): new tests in a file near the cap pushed it past 300
TEST_LINE_MARGIN = 1.5  # plans ran 20-50% low (W8b 240->311, 237->361; W8b-2 255->303): estimate x 1.5 must fit
BRIEF_AIM, BRIEF_MAX = 18_000, 24_000
LESSON_FILES = ("docs/sprints/worker-lessons.md", "docs/sprints/app-worker-lessons.md")
SECTIONS = ("## 1. Plan", "## 2. Handoff", "### Follow-ups to add at closure")
LATER_SECTIONS = ("## 3. Report", "## 4. Review", "## 5. Closure")
BRIEF_LINES = ("When the tests are written", "At most 300 test lines")
MODEL_NAMES = re.compile(r"\b(Sonnet|Opus|Haiku|DeepSeek|Qoder|OpenCode|Muse Spark)\b")
PATH = r"[\w./-]+\.(?:dart|php|py|md|yml|yaml|json|arb|blade\.php|js|css|html|txt)"
LINE_REF = re.compile(r"`?(" + PATH + r")`?\s+L(\d+)(?:-(\d+))?")
TICK_PATH = re.compile(r"`(" + PATH + r")`")
TEST_FILE = re.compile(r"(?:^|[\s`\"'])((?:[\w.-]+/)*[\w.-]+(?:_test\.dart|Test\.php))")


class Repo:
    """Read-only view of the repo at one git ref."""

    def __init__(self, ref="main", root=ROOT):
        self.ref, self.root = ref, root
        out = self._git("ls-tree", "-r", "--name-only", ref)
        self.files = set(out.splitlines()) if out is not None else set()
        self.dirs = {p.rsplit("/", 1)[0] for p in self.files if "/" in p}
        self._cache = {}

    def _git(self, *args):
        r = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        return r.stdout if r.returncode == 0 else None

    def read(self, path):
        if path not in self._cache:
            self._cache[path] = self._git("show", f"{self.ref}:{path}") if path in self.files else None
        return self._cache[path]

    def has_commit(self, sha):
        return self._git("cat-file", "-e", f"{sha}^{{commit}}") is not None

    def behind(self, sha):
        out = self._git("rev-list", "--count", f"{sha}..{self.ref}")
        return int(out) if out and out.strip().isdigit() else None

    def resolve(self, path, prefix="", app=""):
        """The repo path a draft path names, or None. App-relative paths (`lib/...`, `core/api/x.dart`, a bare
        file name) are tried under each app folder; when two apps have the file, the sprint's app wins."""
        path = path.lstrip("./")
        for cand in ([prefix + path] if prefix else []) + [path] + [d + path for d in APP_DIRS]:
            if cand in self.files:
                return cand
        hits = [f for f in self.files if f.endswith("/" + path)]
        if len(hits) > 1 and app:
            hits = [f for f in hits if f.startswith(app)]
        return hits[0] if len(hits) == 1 else None


class Lint:
    def __init__(self, folder, repo):
        self.folder, self.repo = Path(folder), repo
        self.out = []

    def error(self, where, msg):
        self.out.append(("ERROR", where, msg))

    def warn(self, where, msg):
        self.out.append(("WARN", where, msg))

    # ---- draft parts -------------------------------------------------------------------------------------
    def run(self):
        f = self.folder
        m = re.match(r"draft-([SWBC]\d+[a-z]?(?:-\d+)?)$", f.name)
        if not f.is_dir() or not m:
            self.error("folder", f"not a draft folder (draft-<SPRINT>): {f}")
            return self.out
        self.sid = m.group(1)
        sprint = sorted(p for p in f.glob(f"{self.sid}-*.md"))
        if len(sprint) != 1:
            self.error("folder", f"expected one sprint file {self.sid}-<name>.md, found {len(sprint)}")
            return self.out
        self.text = sprint[0].read_text(encoding="utf-8")
        for name in ("confirm.md", "notes.md"):
            if not (f / name).is_file():
                self.error("folder", f"{name} is missing")
        self.app = ""
        self.tasks = self.split_tasks()
        self.allowed_all = set()
        for t in self.tasks.values():
            self.allowed_all |= t["allowed"]
        apps = [d for p in self.allowed_all for d in APP_DIRS if p.startswith(d)]
        self.app = max(set(apps), key=apps.count) if apps else ""
        self.check_head()
        self.check_ac_coverage()
        for n, t in self.tasks.items():
            self.check_task(n, t)
        self.check_line_refs(self.text, sprint[0].name)
        self.check_as_ids()
        notes = f / "notes.md"
        if notes.is_file():
            self.check_notes(notes.read_text(encoding="utf-8"))
        for p in [sprint[0], *f.glob("*.md")]:
            if "UNSURE:" in p.read_text(encoding="utf-8"):
                self.error(p.name, "an `UNSURE:` line is left (decide it, step 5)")
        return self.out

    def split_tasks(self):
        tasks = {}
        heads = list(re.finditer(r"^## T(\d+)\b.*$", self.text, re.M))
        for i, h in enumerate(heads):
            end = re.search(r"^## ", self.text[h.end():], re.M)
            body = self.text[h.start(): h.end() + end.start()] if end else self.text[h.start():]
            subs = {}
            parts = re.split(r"^#### (.+)$", body, flags=re.M)
            for title, sub in zip(parts[1::2], parts[2::2]):
                subs[title.strip()] = sub
            tasks[int(h.group(1))] = {"body": body.rstrip() + "\n", "subs": subs}
            tasks[int(h.group(1))].update(self.parse_allowed(subs))
        return tasks

    def sub(self, t, *starts):
        for title, body in t["subs"].items():
            if title.lower().startswith(tuple(s.lower() for s in starts)):
                return body
        return None

    def parse_allowed(self, subs):
        allowed, readonly, prefix = set(), set(), ""
        for title, body in subs.items():
            if not title.lower().startswith("allowed files"):
                continue
            m = re.search(r"under `([\w/.-]+/)`", title)
            prefix = m.group(1) if m else ""
            for line in body.splitlines():
                if not line.lstrip().startswith("- "):
                    continue
                paths = {self.norm(p, prefix) for p in TICK_PATH.findall(line)}
                (readonly if "read only" in line.lower() else allowed).update(paths)
        return {"allowed": allowed, "readonly": readonly, "prefix": prefix}

    def norm(self, path, prefix=""):
        return self.repo.resolve(path, prefix, self.app) or (prefix + path.lstrip("./") if prefix and not
                                                   path.startswith(APP_DIRS) else path.lstrip("./"))

    # ---- checks ------------------------------------------------------------------------------------------
    def check_head(self):
        t = self.text
        for s in SECTIONS:
            if s not in t:
                self.error("sprint", f"section `{s}` is missing")
        for s in LATER_SECTIONS:
            if s not in t:
                self.warn("sprint", f"section `{s}` is missing (empty heading from the README template)")
        head = t.split("## 1. Plan")[0]
        if "| Planned |" not in head:
            self.error("sprint", "header Status is not `Planned`")
        if "<set by the orchestrator>" not in head:
            self.error("sprint", "header Worker model is not `<set by the orchestrator>`")
        m = re.search(r"\*\*Draft:\*\*.*?base main ([0-9a-f]{7,40})", head)
        if not m:
            self.error("sprint", "no `**Draft:** ..., base main <hash>, <date>` line")
        elif not self.repo.has_commit(m.group(1)):
            self.error("sprint", f"base {m.group(1)} is not a commit in this repo")
        else:
            n = self.repo.behind(m.group(1))
            if n:
                self.warn("sprint", f"base {m.group(1)} is {n} commits behind {self.repo.ref}: re-check the files "
                                    f"changed since (`git diff --stat {m.group(1)} {self.repo.ref}`)")
        nums = sorted(self.tasks)
        if not nums:
            self.error("sprint", "no `## T<n>` task sections")
        elif nums != list(range(1, len(nums) + 1)):
            self.error("sprint", f"task numbers are not T1..T{len(nums)}: {nums}")
        if len(nums) > MAX_TASKS:
            self.error("sprint", f"{len(nums)} tasks; at most {MAX_TASKS} (checklist 12: split the slice)")

    def ac_defs(self):
        defs = {}
        for n, t in self.tasks.items():
            for ac in re.findall(r"\*\*(" + re.escape(self.sid) + r"-AC\d+[a-z]?)\b", t["body"]):
                if ac in defs:
                    self.error(f"T{n}", f"{ac} is defined twice (also in T{defs[ac]})")
                defs.setdefault(ac, n)
        return defs

    def test_names(self, t):
        body = self.sub(t, "Tests to write")
        if body is None:
            return None, None
        names = [re.sub(r"\s+\((?:in|dataset|file)\b[^)]*\)$", "", m.group(1).strip())
                 for m in re.finditer(r"^\s*\d+\.\s+(.+?)\s*$", body, re.M)]
        first = re.search(r"^\s*\d+\.\s", body, re.M)
        intro = body[: first.start()] if first else body
        counts = [int(c) for c in re.findall(r"(\d+)\s+(?:test|case)s?\b", intro)]
        return names, sum(counts) if counts else None

    def covered(self, names):
        """AC numbers (and number+letter) the test names cover; AC5..AC7 ranges included."""
        cov = set()
        for name in names:
            for a, b in re.findall(r"AC(\d+)[a-z]?\s*\.\.\s*(?:AC)?(\d+)", name):
                cov.update(str(i) for i in range(int(a), int(b) + 1))
            cov.update(re.findall(r"AC(\d+[a-z]?)\b", name))
            cov.update(re.findall(r"AC(\d+)[a-z]?\b", name))
        return cov

    def check_ac_coverage(self):
        defs = self.ac_defs()
        names = [nm for t in self.tasks.values() for nm in (self.test_names(t)[0] or [])]
        cov = self.covered(names)
        for ac, n in defs.items():
            num = ac.split("-AC")[1]
            if num not in cov and re.sub(r"[a-z]$", "", num) not in cov:
                self.error(f"T{n}", f"{ac} has no test name in any task's \"Tests to write\" (rule 6)")

    def check_task(self, n, t):
        w = f"T{n}"
        for need in ("Allowed files", "Acceptance criteria", "Tests to write", "VERIFY"):
            if self.sub(t, need) is None:
                self.error(w, f"no `#### {need}` section")
        names, declared = self.test_names(t)
        if names is not None:
            if not names:
                self.error(w, "\"Tests to write\" lists no numbered test names")
            if declared is not None and names and declared != len(names):
                self.error(w, f"\"Tests to write\" says {declared} tests but lists {len(names)}")
            if declared is None and names:
                self.warn(w, "\"Tests to write\" gives no test count")
        verify = self.sub(t, "VERIFY")
        if verify is not None:
            self.check_verify(w, t, verify, names or [])
        if not re.search(r"Commits?\b.*?" + re.escape(self.sid) + r": .+?\(F-\d+\)", t["body"], re.S):
            self.error(w, f"no commit message `{self.sid}: <what> (F-xx)`")
        m = re.search(r"about (\d+) worker turns", t["body"])
        if not m:
            self.warn(w, "no `about N worker turns` estimate")
        elif int(m.group(1)) > MAX_TURNS:
            self.warn(w, f"{m.group(1)} worker turns (> {MAX_TURNS}: split, checklist 12)")
        m = re.search(r"about (\d+) lines", t["body"])
        tests = [p for p in t["allowed"] if re.search(r"(_test\.dart|Test\.php)$", p)]
        if m and int(m.group(1)) * TEST_LINE_MARGIN > MAX_TEST_LINES * max(1, len(tests)):
            self.error(w, f"about {m.group(1)} test lines in {len(tests) or 1} test file(s): x {TEST_LINE_MARGIN} "
                          f"(plans run low) is over {MAX_TEST_LINES} per file; plan one more test file in Allowed "
                          f"files and VERIFY, or split the task")
        for p in tests:
            n_lines = (self.repo.read(p) or "").count("\n")
            if n_lines > NEAR_CAP_LINES:
                self.warn(w, f"`{p}` has {n_lines} lines on {self.repo.ref} (over {NEAR_CAP_LINES}; cap {MAX_TEST_LINES}): "
                             f"put the new tests in a new test file")
        self.check_step_paths(w, t)
        self.check_brief(n, t)

    def check_verify(self, w, t, verify, names):
        quoted = set(re.findall(r'"([^"]+)"', verify))
        for nm in names:
            if nm not in quoted:
                self.error(w, f"VERIFY has no name check for test \"{nm}\" (checklist 13)")
        for test in TEST_FILE.findall(verify):
            p = self.norm(test, t["prefix"] or self.app_of(t))
            if p not in t["allowed"] and p not in self.repo.files and p not in self.allowed_all:
                self.error(w, f"VERIFY runs `{test}`: not in Allowed files and not on {self.repo.ref}")
        for tok in re.findall(r"(?:flutter test|artisan test|pest|quiet_test\.py)[^\n`]*", verify):
            for arg in tok.split():
                a = arg.strip("`'\"")
                if "/" in a and not re.search(r"\.\w+$", a):
                    p = self.norm(a.rstrip("/"), t["prefix"] or self.app_of(t))
                    if a.endswith("/") or p in self.repo.dirs:
                        self.error(w, f"VERIFY runs the folder `{a}`: name test files (checklist 7)")

    def app_of(self, t):
        for p in t["allowed"]:
            for d in APP_DIRS:
                if p.startswith(d):
                    return d
        return ""

    def check_step_paths(self, w, t):
        """Files a task's steps name: a new file must be in its Allowed list (checklist 13, S12c)."""
        for title, body in t["subs"].items():
            low = title.lower()
            if low.startswith(("allowed files", "do not build", "verify", "tests to write")):
                continue
            edit = low.startswith(("what to build", "change", "old tests", "helpers"))
            for raw in set(TICK_PATH.findall(body)):
                p = self.norm(raw, t["prefix"])
                if p in t["allowed"] or p in t["readonly"]:
                    continue
                if p not in self.repo.files and p not in self.allowed_all and "/" in raw:
                    self.error(w, f"`{raw}` ({title}) is not on {self.repo.ref} and in no task's Allowed files")
                elif edit and p in self.repo.files and p not in self.allowed_all and "/" in raw:
                    self.warn(w, f"`{raw}` ({title}) is not in Allowed files: mark it `read only` or allow it")

    def check_line_refs(self, text, where):
        for raw, a, b in LINE_REF.findall(text):
            p = self.repo.resolve(raw, app=self.app)
            if p is None:
                if self.norm(raw) not in self.allowed_all and not any(x.endswith(raw) for x in self.allowed_all):
                    self.error(where, f"`{raw}` L{a}{'-' + b if b else ''}: file not on {self.repo.ref}")
                continue
            lines = (self.repo.read(p) or "").count("\n") + 1
            last = int(b or a)
            if int(a) > last:
                self.error(where, f"`{raw}` L{a}-{b}: range is backwards")
            elif last > lines:
                self.error(where, f"`{raw}` L{a}-{last}: file has {lines} lines on {self.repo.ref}")

    def check_brief(self, n, t):
        w = f"brief T{n}"
        p = self.folder / f"brief-{self.sid}-T{n}.md"
        if not p.is_file():
            self.error(w, f"{p.name} is missing")
            return
        raw = p.read_bytes()
        brief = raw.decode("utf-8")
        if len(raw) > BRIEF_MAX:
            self.error(w, f"{len(raw)} bytes; at most {BRIEF_MAX} (OpenCode command-line limit)")
        elif len(raw) > BRIEF_AIM:
            self.warn(w, f"{len(raw)} bytes; aim under {BRIEF_AIM}")
        if "EARLIER TASKS:" not in brief:
            self.error(w, "no `EARLIER TASKS:` line")
        norm = lambda s: "\n".join(x.rstrip() for x in s.strip().splitlines())
        if norm(t["body"]) not in norm(brief):
            self.error(w, f"does not hold the sprint file's `## T{n}` section word for word (rebuild the briefs)")
        for line in BRIEF_LINES:
            if line not in brief:
                self.error(w, f"no \"{line}…\" line")
        if len(self.tasks) > 1 and "Do not write tests for" not in brief:
            self.error(w, "no \"Do not write tests for …\" line (checklist 13)")
        m = MODEL_NAMES.search(re.split(r"^## Worker lessons", brief, flags=re.M)[0])
        if m:
            self.error(w, f"names a worker or model (`{m.group(1)}`); briefs are common to every worker")
        if "WHERE:" not in brief:
            self.warn(w, "no `WHERE:` lines (line ranges from REPO_MAP.md)")
        self.check_line_refs("\n".join(x for x in brief.splitlines() if x.startswith("WHERE:")), w)
        main_lines = set()
        for lf in LESSON_FILES:
            main_lines |= set((self.repo.read(lf) or "").splitlines())
        sec = re.search(r"^## Worker lessons.*?$(.*?)(?=^## |\Z)", brief, re.M | re.S)
        if sec:
            bad = [x for x in sec.group(1).splitlines() if x.strip() and x not in main_lines]
            if bad:
                self.error(w, f"{len(bad)} lesson line(s) differ from {self.repo.ref} (extract with grep -E, "
                              f"never retype): {bad[0][:70]}")
        else:
            self.warn(w, "no `## Worker lessons` section")

    def check_as_ids(self):
        fu = self.text.split("### Follow-ups to add at closure", 1)
        if len(fu) < 2:
            return
        new = re.findall(r"^\| AS-(\d+) \|", fu[1].split("\n## ", 1)[0], re.M)
        pending = self.repo.read("docs/plan/pending.md") or ""
        taken = set(re.findall(r"^\| AS-(\d+) \|", pending, re.M))
        for a in new:
            if a in taken:
                self.error("sprint", f"AS-{a} is already a row in pending.md on {self.repo.ref} (checklist 11)")
        if new and taken and min(map(int, new)) <= max(map(int, taken)):
            self.warn("sprint", f"new AS ids start at AS-{min(map(int, new))}; pending.md already has AS-"
                                f"{max(map(int, taken))}")

    def check_notes(self, notes):
        w = "notes.md"
        build = re.search(r"^Build: (.+)$", notes, re.M)
        if not build:
            self.error(w, "no `Build: <command>` line")
        else:
            m = re.search(r"([\w:/\\.-]+\.py)", build.group(1))
            if m and Path(m.group(1)).is_file():
                try:
                    compile(Path(m.group(1)).read_text(encoding="utf-8"), m.group(1), "exec")
                except SyntaxError as e:
                    self.error(w, f"build script does not compile: {e}")
        if not re.search(r"^Times:", notes, re.M):
            self.error(w, "no `Times:` line")
        risks = re.findall(r"^RISK:(.*)$", notes, re.M)
        if len(risks) < 2:
            self.error(w, f"{len(risks)} `RISK:` lines; 2 or 3 needed")
        for r in risks:
            if not re.search(r"AC-?\d+", r):
                self.warn(w, f"a RISK line names no AC id: {r.strip()[:60]}")
        if not re.search(r"unmatched", notes, re.I):
            self.error(w, "no build output (sizes and unmatched counts): run the Build command")
        elif re.search(r"unmatched[^\n]*?\b[1-9]\d*\b", notes, re.I) and not re.search(
                r"unmatched lesson lines total: 0", notes):
            self.error(w, "build output shows unmatched lesson lines")
        sec = notes.split("## Checklist", 1)
        if len(sec) < 2:
            self.error(w, "no `## Checklist` section")
            return
        seen = {}
        for m in re.finditer(r"^(\d+)\.?\s+(?:\[[^\]]+\]\s*)?(done|n/a)\b[:\s]*(.*)$", sec[1], re.M):
            seen[int(m.group(1))] = (m.group(2), m.group(3))
        for i in CHECKLIST:
            if i not in seen:
                self.error(w, f"checklist item {i} has no `done` / `n/a` line")
            elif seen[i][0] == "done" and len(seen[i][1]) < 25:
                self.warn(w, f"checklist item {i} is `done` with little evidence: {seen[i][1]!r}")
            elif seen[i][0] == "n/a" and not seen[i][1].strip():
                self.error(w, f"checklist item {i} is `n/a` without a reason")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder")
    ap.add_argument("--ref", default="main")
    a = ap.parse_args(argv)
    out = Lint(a.folder, Repo(a.ref)).run()
    for kind, where, msg in out:
        print(f"{kind:5} {where}: {msg}")
    errors = sum(1 for k, *_ in out if k == "ERROR")
    print(f"draft_lint: {errors} errors, {len(out) - errors} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
