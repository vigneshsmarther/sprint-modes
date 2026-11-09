"""Planning index: every planning id points to the file and lines that define it.

Usage (from the repo root):
  python tools/plan_index.py build              write PLAN_INDEX.md (git-ignored; the git hooks rebuild it)
  python tools/plan_index.py show ID [ID ...]   print only the lines that define each id
  python tools/plan_index.py refs ID            list every file:line that mentions the id

Ids: F-04, AC-04.1, BR-21, SEC-23, AS-219, P-02, ADR-008, WL-39 / AL-26 (lines of worker-lessons.md /
app-worker-lessons.md), and sprint ids (S20a, W4a, B10a, C12): a sprint id gives its open
`pending.md` rows and the Closure of its sprint file. No dependencies: regex over the docs.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = "PLAN_INDEX.md"

ID = r"(?:F-\d+|AC-\d+\.\d+|BR-\d+|SEC-\d+|AS-\d+|P-\d+|ADR-\d+|[SWBC]\d+[a-z]?(?:-\d+)?)"
HEADING = re.compile(r"^(#{1,6}) (" + ID + r")\b")
BULLET = re.compile(r"^\s*- (?:\*\*)?(" + ID + r")\b")
ROW = re.compile(r"^\| (" + ID + r")(?: \([^)|]*\))? \|")
LESSON = re.compile(r"^(\d+)\. ")
SPRINT_FILE = re.compile(r"^([SWBC]\d+[a-z]?(?:-\d+)?)-[a-z0-9-]+\.md$")
SPRINT_ID = re.compile(r"^[SWBC]\d+[a-z]?(?:-\d+)?$")
LESSON_FILES = {"docs/sprints/worker-lessons.md": "WL", "docs/sprints/app-worker-lessons.md": "AL"}


def doc_files(root):
    files = sorted((root / "docs").rglob("*.md"))
    files += sorted(p for p in root.rglob("AGENTS.md") if "node_modules" not in p.parts and ".dart_tool" not in p.parts)
    return files


def rel(root, p):
    return p.relative_to(root).as_posix()


def section_end(lines, start, level):
    """Last line (0-based) of the section that starts at `start` with a heading of `level` hashes,
    without its trailing blank lines."""
    end = len(lines) - 1
    for i in range(start + 1, len(lines)):
        m = re.match(r"^(#{1,6}) ", lines[i])
        if m and len(m.group(1)) <= level:
            end = i - 1
            break
    while end > start and not lines[end].strip():
        end -= 1
    return end


def bullet_end(lines, start):
    """A bullet runs on over its indented continuation lines."""
    i = start
    while i + 1 < len(lines) and lines[i + 1].startswith("  ") and not BULLET.match(lines[i + 1]):
        i += 1
    return i


def build_index(root=ROOT):
    """{id: [(path, first, last, summary)]} with 1-based line numbers; an id may be defined in several places."""
    index = {}

    def add(key, path, a, b, text):
        index.setdefault(key, []).append((path, a + 1, b + 1, text.strip()[:110]))

    for p in doc_files(root):
        path = rel(root, p)
        lines = p.read_text(encoding="utf-8", errors="replace").split("\n")
        prefix = LESSON_FILES.get(path)
        m = SPRINT_FILE.match(p.name)
        if p.parent.name == "sprints" and m:
            # A sprint file counts as one id; its own rows (W4a-AC31, draft follow-ups) would only add noise.
            add(m.group(1), path, 0, len(lines) - 1, lines[0])
            continue
        if p.parent.name == "decisions" and p.name.startswith("ADR-"):
            add(p.name[:7], path, 0, len(lines) - 1, lines[0])
        in_code = False
        for i, line in enumerate(lines):
            if line.startswith("```"):
                in_code = not in_code
            if in_code:
                continue
            if prefix and (lm := LESSON.match(line)):
                add(f"{prefix}-{lm.group(1)}", path, i, i, line)
            elif hm := HEADING.match(line):
                add(hm.group(2), path, i, section_end(lines, i, len(hm.group(1))), line)
            elif bm := BULLET.match(line):
                add(bm.group(1), path, i, bullet_end(lines, i), line)
            elif rm := ROW.match(line):
                add(rm.group(1), path, i, i, line)
    return index


def closure(root, path):
    """The Closure section of a sprint file, (first, last) 1-based, or None."""
    lines = (root / path).read_text(encoding="utf-8", errors="replace").split("\n")
    for i, line in enumerate(lines):
        if line.startswith("## 5. Closure"):
            return i + 1, section_end(lines, i, 2) + 1
    return None


def show(ids, root=ROOT, out=sys.stdout):
    index = build_index(root)
    cache = {}
    for key in ids:
        hits = index.get(key, [])
        if not hits:
            out.write(f"== {key}: not defined (try: refs {key})\n\n")
            continue
        for path, a, b, _ in hits:
            if SPRINT_ID.match(key) and a == 1 and path.startswith("docs/sprints/"):
                c = closure(root, path)
                if c is None:
                    out.write(f"== {key} {path} (no Closure yet)\n\n")
                    continue
                a, b = c
            lines = cache.setdefault(path, (root / path).read_text(encoding="utf-8", errors="replace").split("\n"))
            out.write(f"== {key} {path}:L{a}-{b}\n" + "\n".join(lines[a - 1:b]).rstrip() + "\n\n")


def refs(key, root=ROOT, out=sys.stdout):
    pat = re.compile(r"(?<![\w-])" + re.escape(key) + r"(?![\w.]|-\d)")
    for p in doc_files(root):
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").split("\n"), 1):
            if pat.search(line):
                out.write(f"{rel(root, p)}:{n}\n")


def write_index(root=ROOT):
    index = build_index(root)
    groups = [("Features", r"F-"), ("Acceptance criteria", r"AC-"), ("Business rules", r"BR-"),
              ("Security rules", r"SEC-"), ("Pending decisions", r"P-"), ("AI assumptions", r"AS-"),
              ("ADRs", r"ADR-"), ("Worker lessons", r"WL-"), ("App worker lessons", r"AL-"),
              ("Sprints and follow-up rows", r"[SWBC]\d")]

    def order(k):
        return [int(n) if n.isdigit() else n for n in re.split(r"(\d+)", k)]

    out = ["# PLAN_INDEX (generated by tools/plan_index.py; do not edit)",
           "Each id gives the file and lines that define it. Print them with `python tools/plan_index.py show <ID>`.", ""]
    for title, pre in groups:
        keys = sorted((k for k in index if re.match(pre, k)), key=order)
        if not keys:
            continue
        out.append(f"## {title}")
        for k in keys:
            for path, a, b, text in index[k]:
                where = f"{path}:L{a}" + (f"-{b}" if b != a else "")
                out.append(f"- {k} {where} — {text.lstrip('#|-* ').replace('|', '/')[:90]}")
        out.append("")
    (root / OUT).write_text("\n".join(out), encoding="utf-8")
    return len(index)


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    if not argv or argv[0] not in ("build", "show", "refs") or (argv[0] != "build" and len(argv) < 2):
        print(__doc__)
        return 2
    if argv[0] == "build":
        print(f"{OUT}: {write_index()} ids")
    elif argv[0] == "show":
        show(argv[1:])
    else:
        refs(argv[1])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
