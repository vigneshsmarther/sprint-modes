"""Regression tests for tools/autosprint.py (no model calls, no network, ~1 s).

Run before every autosprint change, with python tools/test_ultrasprint.py (autosprint subclasses its Run):
    python tools/test_autosprint.py
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import autosprint as a  # noqa: E402
import sprint_runner  # noqa: E402
import ultrasprint as u  # noqa: E402

a.configure()


def make_run(tmp):
    args = argparse.Namespace(worker=a.WORKER, first="S30", last="S31", dry_run=False, no_inspect=True,
                              inspect_report=False, no_draft=False, no_merge=False, auto_merge=False, area=None)
    r = a.AutoRun(args)
    r.out, r.logfile = tmp, tmp / "log.md"
    r.worker, r.lines_seen = a.WORKER, []
    r.log = r.lines_seen.append
    r.git = lambda *x: "abc1234" if x and x[0] == "rev-parse" else ""
    r.rows = lambda: [("S29", 29, "Closed"), ("S30", 30, "Not planned")]
    return r


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.drafts, u.DRAFTS = u.DRAFTS, self.tmp / "drafts"
        self.r = make_run(self.tmp)

    def tearDown(self):
        u.DRAFTS = self.drafts

    def draft(self, sid, precheck=None):
        f = u.DRAFTS / f"draft-{sid}"
        f.mkdir(parents=True, exist_ok=True)
        (f / f"{sid}-x.md").write_text("plan", encoding="utf-8")
        if precheck is not None:
            (f / "precheck.md").write_text(precheck, encoding="utf-8")
        return f


class Config(Base):
    def test_roles_workers_and_fallbacks(self):
        self.assertEqual(u.ROLES["superior"], ("opus", "medium", "claude"))
        self.assertEqual(u.ROLES["close"], ("sonnet", "medium", "claude"))
        self.assertEqual(u.ROLES["tester"], ("haiku", "high", "claude"))
        self.assertEqual(u.ROLES["review"], ("sonnet", "low", "claude"))
        self.assertEqual(sprint_runner.WORKERS["sonnet2low"],
                         {"kind": "claude", "model": "sonnet", "effort": "low", "account": sprint_runner.ACCOUNT2})
        self.assertEqual(sprint_runner.WORKERS["haiku2xhigh"],
                         {"kind": "claude", "model": "haiku", "effort": "xhigh", "account": sprint_runner.ACCOUNT2})
        self.assertEqual(a.WORKER, "haiku2xhigh")
        self.assertEqual(sprint_runner.WORKERS["sonnetlow"]["account"], None)
        self.assertEqual((u.OPUS_FIXER, u.GATE_CHECK, u.PLAN_CHECK), (False, False, False))
        self.r.worker = "opencode"
        self.assertEqual(self.r.fallback(), "sonnetlow")
        self.r.worker = "sonnetlow"
        self.assertIsNone(self.r.fallback())

    def test_prompts_are_changed_and_still_format(self):
        self.assertIn("BIGFIX", u.FIX_PROMPT)
        self.assertIn("under about 20 lines (code and tests): fix them yourself", u.FIX_PROMPT)
        self.assertIn("No findings: write section 5 \"Fixes applied\" (`None.`)", u.FIX_PROMPT)
        self.assertIn("test first", u.FIX_PROMPT)
        self.assertIn("Muse Spark", u.REVIEW_CHECK_PROMPT)
        self.assertIn("Context for next sprint", u.CLOSE_PROMPT)
        self.assertIn("early CI", u.ULTRA_RULES)
        self.assertIn("do not apply them again", u.PLAN_PRECHECKED)
        self.r.cur = "S30"
        self.assertIn("Haiku 5.5 xhigh (Claude Code $20", self.r.rules())
        u.FIX_PROMPT.format(sn="S30", branch="b", findings_file="f", temp="t", worker="w")
        u.CLOSE_PROMPT.format(sn="S30", branch="b", worker="w")
        u.REVIEW_CHECK_PROMPT.format(root="r", sn="S30", sprint_file="s", branch="b", findings="x")

    def test_app_adapt_still_finds_its_fix_text(self):
        self.r.titles["W9"] = "| W9 | restaurant_app menu |"
        out = self.r.adapt(u.FIX_PROMPT.format(sn="W9", branch="b", findings_file="f", temp="t", worker="w"), "W9")
        self.assertIn("flutter analyze", out)
        self.assertIn("restaurant-app.yml", out)


class Precheck(Base):
    def test_prechecked_needs_status_approved(self):
        self.draft("S30", "Base: abc1234\nSprint: S30\nVerdict: APPROVE\n")
        self.assertIsNone(self.r.prechecked("S30"))
        self.draft("S30", "Base: abc1234\nSprint: S30\nVerdict: APPROVE\nStatus: APPROVED\n")
        self.assertEqual(self.r.prechecked("S30")["base"], "abc1234")

    def test_a_split_part_counts_for_its_slice(self):
        self.draft("S30a", "Base: abc1234\nSprint: S30a\nVerdict: FIXED\nStatus: APPROVED\n")
        self.assertEqual(self.r.draft_name("S30"), "S30a")
        self.assertTrue(self.r.prechecked("S30"))
        self.assertEqual(self.r.draft_id("S30"), "S30a")

    def checker_writes(self, verdict):
        calls = []

        def claude(role, prompt, minutes, **kw):
            calls.append((role, kw.get("agent")))
            self.checker_kw = kw
            (u.DRAFTS / "draft-S30" / "precheck.md").write_text(
                f"Base: abc1234\nSprint: S30\nVerdict: {verdict}\nFixes:\n1. x\n", encoding="utf-8")
            return {"text": "done", "sid": None, "error": None}
        self.r.claude = claude
        return calls

    def test_fixed_is_marked_approved_with_its_version(self):
        self.draft("S30")
        calls = self.checker_writes("FIXED")
        self.assertEqual(self.r.precheck("S30", "S29"), "FIXED")
        self.assertEqual(calls, [("superior-precheck", "draft-checker")])
        self.assertEqual(self.checker_kw["effort"], "high")  # W8a-W8b-2: medium passed the Plan errors
        for cmd in ("git diff:*", "git -C D:/tablebooking diff:*", "git -C /d/tablebooking show:*"):
            self.assertIn(f"Bash({cmd})", self.checker_kw["tools"])  # W8a-W8c: `git -C` was denied
        text = (u.DRAFTS / "draft-S30" / "precheck.md").read_text(encoding="utf-8")
        self.assertIn("Status: APPROVED\nVersion: abc1234 ", text)
        self.assertTrue(self.r.prechecked("S30"))

    def test_replan_is_not_approved(self):
        self.draft("S30")
        self.checker_writes("REPLAN")
        self.assertEqual(self.r.precheck("S30", None), "REPLAN")
        self.assertIsNone(self.r.prechecked("S30"))

    def test_ready_draft_skips_an_approved_draft(self):
        self.draft("S30", "Base: abc1234\nSprint: S30\nVerdict: APPROVE\nStatus: APPROVED\n")
        self.r.claude = self.r.opencode = lambda *x, **k: self.fail("no model call")
        self.r.ready_draft("S30")

    def approved_with_main_changes(self, changed):
        f = self.draft("S30", "Base: abc1234\nSprint: S30\nVerdict: APPROVE\nStatus: APPROVED\n")
        (f / "S30-x.md").write_text("T1 edits `restaurant_app/lib/features/menu/ui/menu_screen.dart` L10-40\n",
                                    encoding="utf-8")
        self.r.git = lambda *x: changed if x[0] == "diff" else "abc1234"
        return self.checker_writes("APPROVE")

    def test_an_approved_draft_is_checked_again_when_main_changed_a_file_it_names(self):
        calls = self.approved_with_main_changes("restaurant_app/lib/features/menu/ui/menu_screen.dart\nbackend/x.php")
        self.r.ready_draft("S30")
        self.assertEqual(calls, [("superior-precheck", "draft-checker")])
        self.assertTrue(any("main changed restaurant_app/lib/features/menu/ui/menu_screen.dart since" in x
                            for x in self.r.lines_seen))

    def test_docs_and_other_files_do_not_trigger_a_check(self):
        calls = self.approved_with_main_changes("docs/plan/progress.md\nrestaurant_app/AGENTS.md\nbackend/x.php")
        self.r.ready_draft("S30")
        self.assertEqual(calls, [])

    def test_an_unknown_base_is_checked_again(self):
        calls = self.approved_with_main_changes("")
        self.r.git = lambda *x: "" if x[0] == "rev-parse" else ""
        self.r.ready_draft("S30")
        self.assertEqual(len(calls), 1)

    def test_ready_draft_prechecks_a_saved_draft(self):
        self.draft("S30")
        self.r.opencode = lambda *x, **k: self.fail("a saved draft is not drafted again")
        calls = self.checker_writes("APPROVE")
        self.r.ready_draft("S30")
        self.assertEqual(len(calls), 1)
        self.assertTrue(self.r.prechecked("S30"))

    def test_ready_draft_drafts_then_prechecks(self):
        order = []

        def ds(sn, branch, target=None):
            order.append(("ds", sn, target))
            self.draft("S30")
            return "S30"
        self.r.ds_draft = ds
        calls = self.checker_writes("APPROVE")
        self.r.ready_draft("S30")
        self.assertEqual(order, [("ds", None, "S30")])
        self.assertEqual(len(calls), 1)


class Drafter(Base):
    def test_confirm_answer_for_the_planned_sprint_and_its_part(self):
        self.r.opus = lambda *x, **k: self.fail("no superior call")
        self.assertEqual(self.r.confirm_answer("S30", None, "S30"), "CONFIRMED S30")
        self.assertEqual(self.r.confirm_answer("S30a", None, "S30"), "CONFIRMED S30a")
        self.assertEqual(self.r.confirm_answer("S31", "S30"), "CONFIRMED S31")

    def test_an_unexpected_sprint_goes_to_the_superior(self):
        self.r.opus = lambda *x, **k: ("STOP", "blocked", "")
        self.assertEqual(self.r.confirm_answer("S32", None, "S30"), "STOP")

    def test_ds_draft_full_flow(self):
        replies = iter(["CONFIRM? S31 menu", "drafted", ])
        calls = []

        def oc(role, args, minutes, key):
            calls.append(args[-1][:20])
            if "CONFIRMED" in args[-1]:
                self.draft("S31")
            return "ses_1", {**sprint_runner.EMPTY_INFO, "report": next(replies)}, None
        self.r.opencode = oc
        self.r.build_draft = lambda f: []
        self.r.draft_problems = lambda sid, f, built: []
        self.assertEqual(self.r.ds_draft("S30", "sprint/S30-x"), "S31")
        self.assertEqual(calls[1], "CONFIRMED S31")

    def test_a_numbered_part_draft_is_found_checked_and_confirmed(self):
        """W8b-2 stopped the W8 run: its draft was read as W8b (Closed), so it was neither found nor started."""
        self.r.rows = lambda: [("W8a", 8, "Closed"), ("W8b", 8, "Closed")]
        self.draft("W8b-2", precheck="Base: abc1234\nSprint: W8b-2\nVerdict: FIXED\nStatus: APPROVED\n")
        self.assertEqual(self.r.drafted(), {"W8b-2": str(u.DRAFTS / "draft-W8b-2")})
        self.assertEqual(self.r.draft_id("W8b-2"), "W8b-2")
        self.assertEqual(self.r.prechecked("W8b-2")["base"], "abc1234")
        self.r.precheck = lambda *x: self.fail("an approved draft that main did not touch is not checked again")
        self.r.ready_draft("W8b-2")
        self.assertEqual(self.r.confirm_answer("W8b-2", "W8b"), "CONFIRMED W8b-2")
        self.assertEqual(self.r.confirm_answer("W8b-2", None, "W8b-2"), "CONFIRMED W8b-2")

    def test_draft_prompt_puts_the_planned_golden_refresh_in_the_last_task(self):
        prompt = a.DS_PROMPT
        self.assertIn('--update-goldens --plain-name "<test name>"', prompt)
        self.assertIn("must stay without `--update-goldens`", prompt)
        self.assertIn("anything more: `git checkout` the PNG and report it as a flag", prompt)

    def test_ds_draft_without_a_confirm_line_asks_once_more_then_skips(self):
        calls = []

        def oc(role, args, minutes, key):
            calls.append(args)
            return "ses_1", {**sprint_runner.EMPTY_INFO, "report": "no line"}, None
        self.r.opencode = oc
        self.r.fresh_confirm = lambda since: []
        self.assertIsNone(self.r.ds_draft("S30", "b"))
        self.assertEqual(len(calls), 2)

    def test_start_drafter_skips_when_the_next_sprint_has_a_draft(self):
        self.draft("S31", "Base: abc\nSprint: S31\nStatus: APPROVED\n")
        self.draft("S31", "Base: abc1234\nSprint: S31\nVerdict: APPROVE\nStatus: APPROVED\n")
        self.r.ds_draft = lambda *x: self.fail("not drafted again")
        self.r.precheck = lambda *x: self.fail("not checked again")
        self.r.start_drafter("S30", "b")
        self.r.drafter.join(5)
        self.assertTrue(any("drafter skipped: S31" in x for x in self.r.lines_seen))


class ReviewAndTest(Base):
    def test_muse_review_falls_back_to_sonnet_low(self):
        self.r.opencode = lambda *x, **k: (None, dict(sprint_runner.EMPTY_INFO), "no session")
        seen = []
        self.r.claude = lambda role, prompt, minutes, **kw: (seen.append((role, kw.get("agent"))),
                                                             {"text": "VERDICT: REPORT 0", "sid": None, "error": None})[1]
        self.r.sprint_file = lambda sn: "docs/sprints/S30-x.md"
        rv = self.r.run_review("S30", "b")
        self.assertEqual(seen, [("review", "reviewer")])
        self.assertEqual(rv["text"], "VERDICT: REPORT 0")

    def test_muse_review_is_used_when_it_reports(self):
        prompts = []
        self.r.opencode = lambda role, args, *x, **k: (prompts.append(args[-1]), (
            "ses", {**sprint_runner.EMPTY_INFO, "report": "F-1\nVERDICT: REPORT 1"}, None))[1]
        self.r.claude = lambda *x, **k: self.fail("no fallback")
        self.r.sprint_file = lambda sn: "docs/sprints/S30-x.md"
        self.assertIn("F-1", self.r.run_review("S30", "b")["text"])
        self.assertIn("These are not findings: Plan notes or wording", prompts[0])  # W8b, W8b-2: wrong findings

    def test_tester_falls_back_to_sonnet_low(self):
        seen = []

        def claude(role, prompt, minutes, **kw):
            seen.append((kw.get("model"), kw.get("effort"), kw.get("agent")))
            return {"text": "Result: ALL PASS" if kw.get("model") else "", "sid": None,
                    "error": None if kw.get("model") else "error: x"}
        self.r.claude = claude
        self.r.keep_tree_clean = lambda sn, before: None
        self.r.sprint_file = lambda sn: "docs/sprints/S30-x.md"
        self.assertEqual(self.r.run_tester("S30", "b"), "Result: ALL PASS")
        self.assertEqual(seen, [(None, None, "tester"), ("sonnet", "low", "tester")])

    def test_take_review_joins_reviewer_and_tester(self):
        order = []
        self.r.early_ci = lambda sn, b: order.append("ci")
        self.r.run_tester = lambda sn, b: "Result: FAILURES\nSURVIVED m1"
        u.Run.take_review, saved = (lambda s, sn, b: {"text": "F-1", "sid": None, "error": None}), u.Run.take_review
        try:
            text = self.r.take_review("S30", "b")["text"]
        finally:
            u.Run.take_review = saved
        self.assertEqual(order, ["ci"])
        self.assertIn("## Reviewer findings\nF-1", text)
        self.assertIn("## Tester report\nResult: FAILURES", text)


class TesterNextToReview(Base):
    def test_build_end_runs_ci_then_review_and_tester_together(self):
        order = []
        self.r.after_failed = lambda sn: False
        self.r.early_ci = lambda sn, b: order.append("ci")
        self.r.run_tester = lambda sn, b: (order.append("tester"), "Result: ALL PASS")[1]
        u.Run.start_review, saved = (lambda s, sn, b: order.append("review")), u.Run.start_review
        try:
            self.r.start_review("S30", "b")
        finally:
            u.Run.start_review = saved
        self.assertEqual(order, ["ci", "review", "tester"])  # the review thread starts first, then the tester runs
        self.assertEqual(self.r.tests["S30"], ("abc1234", "Result: ALL PASS"))

    def test_failed_after_build_check_starts_neither(self):
        self.r.after_failed = lambda sn: True
        self.r.early_ci = lambda *x: self.fail("no push before the Report")
        self.r.run_tester = lambda *x: self.fail("no tester before the Report")
        u.Run.start_review, saved = (lambda *x: self.fail("no review before the Report")), u.Run.start_review
        try:
            self.r.start_review("S30", "b")
        finally:
            u.Run.start_review = saved
        self.assertNotIn("S30", self.r.tests)

    def test_take_review_reuses_the_build_end_tester(self):
        self.r.tests["S30"] = ("abc1234", "Result: ALL PASS")
        self.r.run_tester = lambda *x: self.fail("no second tester run")
        self.r.early_ci = lambda *x: self.fail("no second push")
        u.Run.take_review, saved = (lambda s, sn, b: {"text": "F-1", "sid": None, "error": None}), u.Run.take_review
        try:
            text = self.r.take_review("S30", "b")["text"]
        finally:
            u.Run.take_review = saved
        self.assertIn("## Tester report\nResult: ALL PASS", text)

    def test_code_changed_after_the_tester_runs_it_again_next_to_the_review(self):
        self.r.tests["S30"] = ("old", "stale")
        self.r.git = lambda *x: "lib/a.dart" if x[0] == "diff" else "abc1234"
        tester_on, review_on = threading.Event(), threading.Event()

        def tester(sn, b):
            tester_on.set()
            self.assertTrue(review_on.wait(5), "the review did not run next to the tester")
            return "Result: FAILURES"

        def review(s, sn, b):
            review_on.set()
            self.assertTrue(tester_on.wait(5))
            return {"text": "x", "sid": None, "error": None}
        self.r.run_tester = tester
        u.Run.take_review, saved = review, u.Run.take_review
        try:
            text = self.r.take_review("S30", "b")["text"]
        finally:
            u.Run.take_review = saved
        self.assertIn("## Reviewer findings\nx", text)
        self.assertIn("Result: FAILURES", text)

    def test_a_golden_or_docs_only_change_keeps_the_build_end_tester(self):
        self.r.tests["S30"] = ("old", "Result: ALL PASS")
        seen = []
        self.r.git = lambda *x: (seen.append(x), "")[1] if x[0] == "diff" else "abc1234"
        self.r.run_tester = lambda *x: self.fail("no second tester run on a golden-only change")
        u.Run.take_review, saved = (lambda s, sn, b: {"text": "F-1", "sid": None, "error": None}), u.Run.take_review
        try:
            self.r.take_review("S30", "b")
        finally:
            u.Run.take_review = saved
        self.assertIn(":(exclude,glob)**/*.png", seen[0])

    def test_the_driver_starts_ci_on_a_head_with_new_goldens(self):
        started = []
        self.r.git = lambda *x: "customer_app/test/goldens/a.png" if x[0] == "diff" else "head"
        self.r.list_runs = lambda b: [{"headSha": "old", "status": "completed", "databaseId": 1}]
        self.r.early_ci = lambda sn, b, what="": started.append(what)
        with mock.patch.object(a.subprocess, "run", return_value=mock.Mock(returncode=0)),                 mock.patch.object(a.time, "sleep"), mock.patch.object(u.Run, "watch_ci", return_value=(True, "ok")):
            self.assertEqual(self.r.watch_ci("b"), (True, "ok"))
        self.assertEqual(started, ["CI for the head"])

    def test_no_new_run_after_a_docs_only_commit(self):
        self.r.git = lambda *x: "" if x[0] == "diff" else "head"
        self.r.list_runs = lambda b: [{"headSha": "old", "status": "completed", "databaseId": 1}]
        self.r.early_ci = lambda *x: self.fail("a docs-only head reuses the run")
        with mock.patch.object(a.subprocess, "run", return_value=mock.Mock(returncode=0)),                 mock.patch.object(u.Run, "watch_ci", return_value=(True, "ok")):
            self.r.watch_ci("b")

    def test_muse_reads_the_commits_not_the_tree(self):
        self.assertIn("git show <branch>:<path>", a.MUSE_SCOPE)


class PinnedFlutter(unittest.TestCase):
    @unittest.skipUnless(sprint_runner.FLUTTER_BIN.is_dir(), "the pinned Flutter is not on this PC")
    def test_plain_flutter_is_the_pinned_sdk(self):
        self.assertEqual(os.environ["PATH"].split(os.pathsep)[0], str(sprint_runner.FLUTTER_BIN))
        self.assertTrue(shutil.which("flutter").lower().startswith(str(sprint_runner.FLUTTER_BIN).lower()))


class ClaudeLimit(unittest.TestCase):
    def test_a_plan_limit_is_a_worker_that_cannot_run_now(self):
        saved = sprint_runner.run_process
        sprint_runner.run_process = lambda *x, **k: ({"is_error": True, "session_id": "s",
                                                      "result": "Claude AI usage limit reached|1761500000"}, False)
        try:
            _, _, _, outcome = sprint_runner.run_claude("brief", sprint_runner.WORKERS["sonnet2low"],
                                                        Path(tempfile.mkdtemp()) / "log", 5)
        finally:
            sprint_runner.run_process = saved
        self.assertIn("cannot run now", outcome)

    def test_the_worker_may_restore_and_run_flutter_but_not_checkout(self):
        saved, seen = sprint_runner.run_process, []
        sprint_runner.run_process = lambda cmd, *x, **k: (seen.append(cmd), ({"session_id": "s", "result": "ok"}, False))[1]
        try:
            sprint_runner.run_claude("brief", sprint_runner.WORKERS["haiku2xhigh"], Path(tempfile.mkdtemp()) / "log", 5)
        finally:
            sprint_runner.run_process = saved
        cmd = seen[0]
        allowed = cmd[cmd.index("--allowedTools") + 1:cmd.index("--disallowedTools")]
        self.assertIn("Bash(git restore:*)", allowed)
        self.assertIn("Bash(flutter pub get:*)", allowed)
        self.assertIn("Bash(flutter test:*)", allowed)
        self.assertIn("Bash(git checkout:*)", cmd[cmd.index("--disallowedTools") + 1:])
        self.assertEqual(cmd[cmd.index("--effort") + 1], "xhigh")

    def test_another_error_is_not(self):
        saved = sprint_runner.run_process
        sprint_runner.run_process = lambda *x, **k: ({"is_error": True, "session_id": "s", "result": "boom"}, False)
        try:
            _, _, _, outcome = sprint_runner.run_claude("brief", sprint_runner.WORKERS["sonnet2low"],
                                                        Path(tempfile.mkdtemp()) / "log", 5)
        finally:
            sprint_runner.run_process = saved
        self.assertEqual(outcome, "error: boom")


class Fixer(Base):
    def test_fix_plan_runs_the_fixer_and_a_fallback_switches_only_the_fixer(self):
        plan = self.tmp / "eatspot-oc-S30-fix.json"
        plan.write_text(json.dumps({"sprint": "S30-fix", "worker": a.WORKER, "tasks": []}), encoding="utf-8")
        seen = []

        def fake_runner(s, p, start_at=None, resume=False):
            seen.append(json.loads(p.read_text(encoding="utf-8"))["worker"])
            if len(seen) == 1:  # the fixer cannot run: ultrasprint's fallback path
                s.worker = s.fallback()
                s.set_worker(p)
                return s.runner(p, "F1")
            return 0
        saved, u.Run.runner = u.Run.runner, fake_runner
        try:
            self.r.set_worker(plan)
            self.assertEqual(self.r.runner(plan), 0)
        finally:
            u.Run.runner = saved
        self.assertEqual(seen, ["opencode", "sonnetlow"])
        self.assertEqual((self.r.worker, self.r.fixer), (a.WORKER, "sonnetlow"))
        self.assertNotIn("one_try", json.loads(plan.read_text(encoding="utf-8")))  # the fixer keeps its retry

    def test_the_build_runs_each_task_once_and_its_flags_reach_the_review_check(self):
        """User decision 2026-10-27: one try per task; the runner's flags become review findings."""
        plan = self.tmp / "eatspot-oc-S30-plan.json"
        plan.write_text(json.dumps({"sprint": "S30", "worker": a.WORKER, "tasks": []}), encoding="utf-8")
        saved, u.Run.runner = u.Run.runner, lambda s, p, start_at=None, resume=False: 0
        try:
            self.r.runner(plan)
        finally:
            u.Run.runner = saved
        self.assertTrue(json.loads(plan.read_text(encoding="utf-8"))["one_try"])
        old_temp, u.TEMP = u.TEMP, self.tmp
        try:
            (self.tmp / "S30-runner.md").write_text("# S30 runner: DONE\n\n## Runner flags (one try: not retried)\n"
                                                    "### T2\n- VERIFY failed:\n1 test failed\n\n## Worker reports\n"
                                                    "### T1\nok\n", encoding="utf-8")
            self.r.opencode = lambda *x, **k: ("ses", {**sprint_runner.EMPTY_INFO, "report": "VERDICT: REPORT 0"}, None)
            self.r.sprint_file = lambda sn: "docs/sprints/S30-x.md"
            text = self.r.run_review("S30", "b")["text"]
        finally:
            u.TEMP = old_temp
        self.assertIn("RUNNER FLAGS (one try: the runner did not retry these failed checks; each is a finding unless "
                      "the branch code shows it fixed):\n### T2\n- VERIFY failed:\n1 test failed", text)
        self.assertNotIn("Worker reports", text)

    def test_build_plan_keeps_the_worker(self):
        plan = self.tmp / "eatspot-oc-S30-plan.json"
        plan.write_text(json.dumps({"sprint": "S30", "worker": "x", "tasks": []}), encoding="utf-8")
        self.r.set_worker(plan)
        self.assertEqual(json.loads(plan.read_text(encoding="utf-8"))["worker"], a.WORKER)

    def test_bigfix_goes_to_the_superior(self):
        u.Run.orchestrate, saved = (lambda s, *x, **k: {"text": "sec 4\nULTRA: BLOCKED S30 BIGFIX design change",
                                                        "sid": "s1", "error": None}), u.Run.orchestrate
        seen = []
        self.r.step_in = lambda sn, branch, why, task, push=False: (seen.append((sn, why, push)), "fixed all")[1]
        self.r.sprint_branch = lambda sn: "sprint/S30-x"
        try:
            r = self.r.orchestrate("Phase FIX for S30", "Fix brief")
        finally:
            u.Run.orchestrate = saved
        self.assertEqual(seen, [("S30", "the fix is too big for the fixer: design change", True)])
        self.assertTrue(r["text"].endswith("ULTRA: READY S30"))


class ModeRating(Base):
    def setUp(self):
        super().setUp()
        self.saved, a.GAPS = a.GAPS, self.tmp / "GAPS.md"

    def tearDown(self):
        a.GAPS = self.saved
        super().tearDown()

    def test_the_inspector_is_asked_to_rate_the_mode(self):
        self.assertIn("MODE RATING START", u.INSPECT_PROMPT)
        self.assertIn("GAPS.md", u.INSPECT_PROMPT)
        self.assertIn("GAPS START", u.INSPECT_PROMPT)
        self.assertIn("Merge gate, Close, Driver", u.INSPECT_PROMPT)

    def rate(self, sn, text, d):
        (self.tmp / f"{self.r.stamp}-inspect-{sn}.md").write_text(text, encoding="utf-8")
        done = threading.Thread(target=lambda: None)
        done.start()
        self.r.record_rating(sn, done, d)

    def test_gaps_go_to_pending_then_fixed_and_ratings_are_averaged_in_the_report(self):
        d1 = {"sn": "S30", "worker": "sonnet2low", "min": 50, "fixes": 1, "recoveries": 0}
        d2 = {**d1, "sn": "S31"}
        self.rate("S30", "report\nMODE RATING START\nOverall: 7\n| Plan | x | 8 | - |\nMODE RATING END\nGAPS START\n"
                         "NEW | Driver | Gate misses bold label | ultrasprint.py gate_gaps | 0.5\n"
                         "NEW | Worker | Restore denied | allow git restore | 2\nGAPS END\nVERDICT: REPORT", d1)
        self.rate("S31", "report\nMODE RATING START\nOverall: **8**\nFlow gaps open: None.\nMODE RATING END\nGAPS START\n"
                         "SEEN | G1 | 1\nFIXED | G2 | runner allows git restore\nSEEN | G9 | 5\nGAPS END", d2)
        pending, fixed = a.GAPS.read_text(encoding="utf-8").split("## Fixed")
        self.assertIn("| G1 | S30 | S31 | Driver | Gate misses bold label | ultrasprint.py gate_gaps | 1.5 |", pending)
        self.assertNotIn("G2", pending)
        self.assertIn("| G2 | S30 | Restore denied | allow git restore | S31: runner allows git restore |", fixed)
        self.assertNotIn("Plan | x", pending + fixed)
        self.assertEqual((d1["mode"], d2["mode"]), (7.0, 8.0))
        self.r.done = [d1, d2]
        u.Run.report, saved = (lambda s: "# report"), u.Run.report
        try:
            out = self.r.report()
        finally:
            u.Run.report = saved
        self.assertIn("Autosprint mode rating: S30 7, S31 8; run average 7.5/10", out)

    def test_the_summary_row_is_committed_on_a_clean_main(self):
        summary, a.SUMMARY = a.SUMMARY, self.tmp / "docs" / "sprints" / "autosprint-ratings.md"
        root, a.ROOT = a.ROOT, self.tmp
        a.SUMMARY.parent.mkdir(parents=True)
        calls = []
        self.r.git = lambda *x: (calls.append(x), "")[1]
        self.r.branch = lambda: "sprint/S31-x"
        try:
            d = {"sn": "S30", "worker": "sonnet2low", "min": 50, "fixes": 0, "recoveries": 0}
            self.rate("S30", "MODE RATING START\nOverall: 6.5\nFlow gaps open:\n- Tester waits 40 min | slow\n"
                             "- other\nMODE RATING END", d)
            self.r.commit_ratings()  # not on main: kept for later
            self.assertFalse(a.SUMMARY.exists())
            self.r.branch = lambda: "main"
            self.r.commit_ratings()
        finally:
            a.SUMMARY, a.ROOT = summary, root
        text = (self.tmp / "docs" / "sprints" / "autosprint-ratings.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Autosprint mode ratings (summary)"))
        self.assertRegex(text, r"\n\| \d{4}-\d\d-\d\d \| S30 \| sonnet2low \| 50 \| 6.5 \| Tester waits 40 min / slow \|\n$")
        self.assertIn(("add", "--", "docs/sprints/autosprint-ratings.md"), calls)
        self.assertTrue(any(c[0] == "commit" and "[skip ci]" in c[2] for c in calls))
        self.assertEqual(self.r.summary_rows, [])

    def test_a_missing_rating_is_recorded_as_none(self):
        d = {"sn": "S30", "worker": "w", "min": 1, "fixes": 0, "recoveries": 0}
        self.rate("S30", "no block", d)
        self.assertIsNone(d["mode"])
        self.assertFalse(a.GAPS.exists())


class Area(Base):
    def test_a_sprint_without_an_index_row_takes_its_app_from_the_draft(self):
        f = self.draft("W7e")
        (f / "W7e-x.md").write_text("# W7e — Restaurant app: submit\n\nPlan text that also names the Customer app.\n",
                                    encoding="utf-8")
        self.r.sprint_file = lambda sn: "docs/sprints/W7e-*.md"
        self.assertEqual(self.r.area("W7e"), "restaurant_app")

    def test_no_draft_still_stops(self):
        self.r.sprint_file = lambda sn: "docs/sprints/W9-*.md"
        with self.assertRaises(u.Stop):
            self.r.area("W9")


class Plan(Base):
    def test_sprint_prepares_the_draft_only_before_planning(self):
        seen = []
        self.r.ready_draft = lambda sn: seen.append(sn)
        u.Run.sprint, saved = (lambda s, row: seen.append("super")), u.Run.sprint
        self.r.branch = lambda: "main"
        self.r.load_state = lambda sn: None
        try:
            self.r.sprint(("S30", 30, "Not planned"))
            self.r.sprint(("S30", 30, "In review"))
            self.r.load_state = lambda sn: {"state": "PLANNED"}
            self.r.sprint(("S30", 30, "Planned"))
        finally:
            u.Run.sprint = saved
        self.assertEqual(seen, ["S30", "super", "super", "super"])


if __name__ == "__main__":
    t0 = time.time()
    unittest.main(verbosity=1, exit=False)
    print(f"{time.time() - t0:.1f} s")
