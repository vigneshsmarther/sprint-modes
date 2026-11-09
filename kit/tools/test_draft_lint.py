"""Tests for tools/draft_lint.py: python -m pytest -q tools/test_draft_lint.py"""
import tempfile
import unittest
from pathlib import Path

import draft_lint as dl

LESSON = "4. Write the tests first."
SPRINT = """# W9a — sample

| Status | Phase | Features | Difficulty | Estimate | Worker model |
|---|---|---|---|---|---|
| Planned | D50-B | F-17 | Medium | 10 min | <set by the orchestrator> |

**Draft:** Sonnet, base main abc1234, 2026-10-26.

## 1. Plan (Orchestrator)
- **Goal:** x. Reads `restaurant_app/lib/a.dart` L1-3.

### Follow-ups to add at closure
| AS-300 | new | x | D50-B |

## T1 — Models (F-17)

#### Allowed files (all under `restaurant_app/`)
- `lib/b.dart` (new)
- `test/b_test.dart` (new)
- read only: `lib/a.dart`

#### What to build
Write `lib/b.dart`.

#### Acceptance criteria (tests first; exact values)
- **W9a-AC1 reads.** x
- **W9a-AC2 rejects.** y

#### Tests to write
2 test functions, about 60 lines:
1. W9a-AC1 reads an item
2. W9a-AC2 rejects a bad item

#### VERIFY
`flutter test --no-pub test/b_test.dart`
Name check: `for n in "W9a-AC1 reads an item" "W9a-AC2 rejects a bad item"; do grep -cF "$n" test/b_test.dart; done`

Commits: W9a: tests (F-17) then W9a: models (F-17). Estimate: 2 files, about 14 worker turns.

## 2. Handoff (Orchestrator)
x

## 3. Report (Worker)
## 4. Review (Reviewer / Tester)
## 5. Closure (Orchestrator)
"""
NOTES = """# notes
Build: python build.py
Times: step0 10:00
RISK: AC1 parsing.
RISK: AC2 guard.
unmatched lesson lines total: 0

## Checklist
""" + "".join(f"{i} [All] done: evidence line long enough for item {i}\n" for i in range(1, 23))


class FakeRepo(dl.Repo):
    def __init__(self):
        self.ref = "main"
        self.contents = {"restaurant_app/lib/a.dart": "1\n2\n3\n", "docs/sprints/worker-lessons.md": LESSON + "\n",
                         "docs/plan/pending.md": "| AS-299 | old | x | x |\n"}
        self.files = set(self.contents)
        self.dirs = {p.rsplit("/", 1)[0] for p in self.files}

    def read(self, path):
        return self.contents.get(path)

    def has_commit(self, sha):
        return sha == "abc1234"

    def behind(self, sha):
        return 0


def brief(task):
    return (f"# Task W9a-T1\nEARLIER TASKS: <filled by the orchestrator>\n\n{task}\n## WHERE\n"
            "WHERE: restaurant_app/lib/a.dart L1-3 (copy)\n\n- Do not write tests for AC3.\n"
            "- At most 300 test lines per test file.\n- When the tests are written, run VERIFY.\n\n"
            f"## Worker lessons (full lines)\n{LESSON}\n")


class DraftLintTest(unittest.TestCase):
    def lint(self, sprint=SPRINT, notes=NOTES, brief_text=None, files=None):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "draft-W9a"
            d.mkdir()
            (d / "W9a-sample.md").write_text(sprint, encoding="utf-8")
            (d / "notes.md").write_text(notes, encoding="utf-8")
            (d / "confirm.md").write_text("ok", encoding="utf-8")
            repo = FakeRepo()
            repo.contents.update(files or {})
            repo.files = set(repo.contents)
            lint = dl.Lint(d, repo)
            task = sprint.split("## T1", 1)[1].split("\n## 2.", 1)[0]
            (d / "brief-W9a-T1.md").write_text(brief_text or brief("## T1" + task), encoding="utf-8")
            return [f"{k} {w}: {m}" for k, w, m in lint.run()]

    def errors(self, out):
        return [x for x in out if x.startswith("ERROR")]

    def test_clean_draft_passes(self):
        self.assertEqual(self.errors(self.lint()), [])

    def test_ac_without_a_test_name(self):
        s = SPRINT.replace("- **W9a-AC2 rejects.** y", "- **W9a-AC2 rejects.** y\n- **W9a-AC3 new.** z")
        self.assertTrue(any("W9a-AC3 has no test name" in x for x in self.lint(sprint=s)))

    def test_count_and_name_check(self):
        s = SPRINT.replace("2 test functions", "3 test functions").replace('"W9a-AC2 rejects a bad item"; do',
                                                                           "; do")
        out = self.errors(self.lint(sprint=s))
        self.assertTrue(any("says 3 tests but lists 2" in x for x in out))
        self.assertTrue(any('no name check for test "W9a-AC2 rejects a bad item"' in x for x in out))

    def test_verify_folder_and_unknown_test_file(self):
        s = SPRINT.replace("flutter test --no-pub test/b_test.dart", "flutter test --no-pub lib/ test/c_test.dart")
        out = self.errors(self.lint(sprint=s))
        self.assertTrue(any("runs the folder `lib/`" in x for x in out))
        self.assertTrue(any("runs `test/c_test.dart`" in x for x in out))

    def test_new_file_not_allowed(self):
        s = SPRINT.replace("Write `lib/b.dart`.", "Write `lib/b.dart` and `lib/c.dart`.")
        self.assertTrue(any("`lib/c.dart` (What to build) is not on main" in x for x in self.lint(sprint=s)))

    def test_line_range_past_the_end(self):
        s = SPRINT.replace("L1-3.", "L1-9.")
        self.assertTrue(any("L1-9: file has 4 lines" in x for x in self.lint(sprint=s)))

    def test_brief_model_name_retyped_lesson_and_stale_section(self):
        task = SPRINT.split("## T1", 1)[1].split("\n## 2.", 1)[0]
        b = brief("## T1" + task.replace("2 test functions", "two")).replace("run VERIFY", "run VERIFY (Sonnet)")
        b = b.replace(LESSON, LESSON + " Always.")
        out = self.errors(self.lint(brief_text=b))
        self.assertTrue(any("word for word" in x for x in out))
        self.assertTrue(any("`Sonnet`" in x for x in out))
        self.assertTrue(any("lesson line(s) differ" in x for x in out))

    def test_taken_as_id_and_header(self):
        s = SPRINT.replace("| AS-300 |", "| AS-299 |").replace("<set by the orchestrator>", "Sonnet")
        out = self.errors(self.lint(sprint=s))
        self.assertTrue(any("AS-299 is already a row" in x for x in out))
        self.assertTrue(any("Worker model" in x for x in out))

    def test_notes_checklist_risk_and_unsure(self):
        n = NOTES.replace("RISK: AC2 guard.\n", "").replace("21 [All] done", "21 [All] skipped")
        out = self.errors(self.lint(notes=n + "UNSURE: x\n"))
        self.assertTrue(any("1 `RISK:` lines" in x for x in out))
        self.assertTrue(any("checklist item 21" in x for x in out))
        self.assertTrue(any("UNSURE" in x for x in out))

    def test_test_line_estimate_gets_a_margin(self):
        """Plans ran 20-50% low (W8b 240 -> 311, 237 -> 361): an estimate x 1.5 over 300 per test file is an error."""
        self.assertEqual(self.errors(self.lint(sprint=SPRINT.replace("about 60 lines", "about 200 lines"))), [])
        out = self.errors(self.lint(sprint=SPRINT.replace("about 60 lines", "about 240 lines")))
        self.assertTrue(any("about 240 test lines in 1 test file(s): x 1.5" in x for x in out), out)

    def test_a_test_file_near_the_cap_gets_a_warning(self):
        """G10 (S13b, W8c): new tests in a test file over 250 lines pushed it past the 300-line cap."""
        out = self.lint(files={"restaurant_app/test/b_test.dart": "x\n" * 260})
        self.assertTrue(any("WARN T1: `restaurant_app/test/b_test.dart` has 260 lines" in x for x in out), out)
        out = self.lint(files={"restaurant_app/test/b_test.dart": "x\n" * 200})
        self.assertFalse(any("cap 300" in x for x in out), out)

    def test_too_many_tasks(self):
        extra = "".join(f"\n## T{i} — x (F-17)\n" for i in range(2, 10))
        s = SPRINT.replace("\n## 2. Handoff", extra + "\n## 2. Handoff")
        self.assertTrue(any("9 tasks; at most 8" in x for x in self.lint(sprint=s)))


if __name__ == "__main__":
    unittest.main()
