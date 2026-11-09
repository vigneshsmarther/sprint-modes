"""Tests for the worker checks in tools/sprint_runner.py: python -m pytest -q tools/test_sprint_runner.py"""
import subprocess
import tempfile
import unittest
from pathlib import Path

import sprint_runner as sr


def git(cwd, *a):
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)


class CommitProblems(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@t")
        git(self.repo, "config", "user.name", "t")
        (self.repo / "a.txt").write_text("a")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "base")
        self.before = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, capture_output=True,
                                     text=True).stdout.strip()

    def commit(self, path, lines, msg):
        f = self.repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("\n".join(["x"] * lines) + "\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", msg)

    def test_a_clean_task_has_no_problems(self):
        self.commit("tests/Feature/MenuTest.php", 300, "S13a: menu tests (F-17)")
        self.assertEqual(sr.commit_problems(self.before, self.repo), [])

    def test_an_empty_subject_and_a_long_new_test_file_fail(self):
        self.commit("tests/Feature/MenuTest.php", 301, "S13a:")
        reasons = sr.commit_problems(self.before, self.repo)
        self.assertEqual(len(reasons), 2, reasons)
        self.assertIn("'S13a:' has no text", reasons[0])
        self.assertIn("tests/Feature/MenuTest.php has 301 lines (cap 300)", reasons[1])

    def test_a_split_test_file_stays_inside_allowed(self):
        allowed = ["backend/tests/Feature/Menu/MenuItemTest.php", "backend/app/X.php"]
        self.assertTrue(sr.split_of_allowed("backend/tests/Feature/Menu/MenuItemListTest.php", allowed))
        self.assertFalse(sr.split_of_allowed("backend/tests/Feature/Other/MenuItemListTest.php", allowed))
        self.assertFalse(sr.split_of_allowed("backend/tests/Feature/Menu/CategoryTest.php", allowed))
        self.assertFalse(sr.split_of_allowed("backend/app/XY.php", allowed))

    def test_a_task_file_left_uncommitted_is_found(self):
        """W8a T1 passed with its files uncommitted; files dirty before the task and files outside Allowed don't count."""
        task = {"allowed": ["lib/*.dart", "test/a_test.dart"]}
        (self.repo / "lib").mkdir()
        (self.repo / "old.txt").write_text("dirty before")
        before = set(sr.changed_paths(self.repo))
        self.assertEqual(sr.uncommitted(task, before, self.repo), [])
        (self.repo / "lib" / "x.dart").write_text("new")
        (self.repo / "test").mkdir()
        (self.repo / "test" / "a_b_test.dart").write_text("split of a_test")
        (self.repo / "notes.txt").write_text("not a task file")
        (self.repo / "a.txt").write_text("changed, not in Allowed")
        self.assertEqual(sorted(sr.uncommitted(task, before, self.repo)), ["lib/x.dart", "test/a_b_test.dart"])
        self.assertIn("notes.txt", sr.uncommitted({}, before, self.repo))  # no Allowed list: any new file
        self.assertNotIn("old.txt", sr.uncommitted({}, before, self.repo))

    def test_a_from_run_keeps_the_earlier_tries(self):
        out = Path(tempfile.mkdtemp())
        self.assertEqual(sr.earlier_results(out, "W8b"), [])
        row = {"task": "T3", "attempt": 1, "ok": False, "reasons": ["test file x has 361 lines (cap 300)"],
               "minutes": 10.5, "turns": 40, "session": "s1", "report": ""}
        sr.write_summary(out, "W8b", [row], [], "T3")
        rows = sr.earlier_results(out, "W8b")
        self.assertTrue(rows[0]["earlier"])
        sr.write_summary(out, "W8b", rows + [{**row, "ok": True, "reasons": [], "report": "done"}], [], None)
        md = (out / "W8b-runner.md").read_text(encoding="utf-8")
        self.assertIn("## T3 try 1 (earlier run) failed\n- test file x has 361 lines (cap 300)", md)
        self.assertIn("| T3 | 1 | pass |", md)

    def test_one_try_commits_the_leftover_task_files(self):
        (self.repo / "lib").mkdir()
        (self.repo / "lib" / "x.dart").write_text("new")
        left = sr.commit_leftovers({"id": "T1", "allowed": ["lib/*.dart"]}, set(), "W8d", self.repo)
        self.assertEqual(left, ["lib/x.dart"])
        self.assertEqual(sr.changed_paths(self.repo), [])
        log = subprocess.run(["git", "log", "-1", "--format=%s"], cwd=self.repo, capture_output=True, text=True).stdout
        self.assertEqual(log.strip(), "W8d: T1 files the worker left uncommitted (runner)")


class OneTry(unittest.TestCase):
    """User decision 2026-10-27: under /autosprint the worker runs each task once; a failed check is a flag for the
    review and the fix round, not a retry. Only a hard failure (no run, cap, no commit) stops the build."""

    def run_tasks(self, reasons, one_try=True):
        tmp = Path(tempfile.mkdtemp())
        brief = tmp / "b.md"
        brief.write_text("EARLIER TASKS:\nx")
        prompts = []
        old = sr.run_claude, sr.check, sr.head, sr.changed_paths
        sr.run_claude = lambda prompt, w, log, minutes: (prompts.append(prompt), ("sid", False, {
            "report": "did it", "models": ["haiku"], "tokens": {}, "turns": 1, "minutes": 0.1,
            "model_problem": None}, "succeeded"))[1]
        sr.check = lambda task, before, info, model, dirty=(): list(reasons) if task["id"] == "T1" else []
        sr.head = lambda: "abc"
        sr.changed_paths = lambda cwd=None: []
        try:
            done, results = [], []
            stopped = sr.run_tasks([{"id": "T1", "brief": str(brief)}, {"id": "T2", "brief": str(brief)}], done,
                                   results, "haiku", tmp, "W8d", {"current": "T1"}, None, "haiku", one_try)
        finally:
            sr.run_claude, sr.check, sr.head, sr.changed_paths = old
        return stopped, results, prompts, tmp

    def test_a_failed_check_is_a_flag_not_a_retry(self):
        stopped, results, prompts, tmp = self.run_tasks(["VERIFY failed:\n1 test failed", "test file x has 361 lines"])
        self.assertIsNone(stopped)
        self.assertEqual([(r["task"], r["attempt"], r["ok"]) for r in results], [("T1", 1, True), ("T2", 1, True)])
        self.assertEqual(len(prompts), 2, "one session per task")
        self.assertIn("RUNNER FLAGS (not retried; the fix round repairs them; do not build on what they name): "
                      "VERIFY failed:; test file x has 361 lines", prompts[1])
        sr.write_summary(tmp, "W8d", results, [], None)
        md = (tmp / "W8d-runner.md").read_text(encoding="utf-8")
        self.assertIn("## Runner flags (one try: not retried", md)
        self.assertIn("- VERIFY failed:\n1 test failed", md)

    def test_a_hard_failure_still_stops_after_one_try(self):
        stopped, results, prompts, _ = self.run_tasks(["no new commit"])
        self.assertEqual(stopped, "T1")
        self.assertEqual(len(prompts), 1)
        self.assertFalse(results[0]["ok"])

    def test_without_one_try_a_failed_check_is_retried(self):
        stopped, results, prompts, _ = self.run_tasks(["VERIFY failed:\nx"], one_try=False)
        self.assertEqual(stopped, "T1")
        self.assertEqual(len(prompts), 2)
        self.assertIn("## PREVIOUS ATTEMPT FAILED", prompts[1])


if __name__ == "__main__":
    unittest.main()
