"""Regression tests for tools/ultrasprint.py and tools/sprint_runner.py (no model calls, no network, ~5 s).

Run before every driver change: python tools/test_ultrasprint.py
Each sprint test fakes the model calls, the runner, CI and git, and checks the order of the steps the driver takes.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprint_runner  # noqa: E402
import ultrasprint as u  # noqa: E402

A, F = ("APPROVE", "", ""), ("FIX", "(1) fix x", "")


class Fake:
    """A Run whose model calls, runner, CI and git are scripted; .log holds what happened."""

    def __init__(self, tmp, rng="S09", plan_v=(A,), ci=((True, "ok"),), gate=(A,), step_v="RESUME",
                 report="ULTRA: REVIEW {sn}", rows=None, plan_reply="ULTRA: PLANNED {sn}", branch_after_plan=None,
                 no_merge=False, area=None):
        first, last = u.parse_range(rng)
        self.r = r = u.Run(argparse.Namespace(worker="qoder", first=first, last=last, dry_run=False, no_inspect=False,
                                              inspect_report=False, no_draft=no_merge, no_merge=no_merge, area=area))
        r.out, r.logfile = tmp, tmp / "log.md"
        r.worker = "qoder"
        self.log, self.st = [], {"branch": "main", "closed": set(), "sn": None}
        self.plan_v, self.ci, self.gate = iter(plan_v), iter(ci), iter(gate)
        self.step_v, self.report, self.plan_reply = step_v, report, plan_reply
        self.branch_after_plan = branch_after_plan
        self.rows = rows
        r.log = self.log.append
        r.orchestrate = self.orchestrate
        r.claude = self.claude
        r.opus = self.opus
        r.runner = self.runner
        r.watch_ci = lambda b: (self.log.append("CI"), next(self.ci))[1]
        r.branch = lambda: self.st["branch"]
        r.git = lambda *x: "abc" if x and x[0] == "rev-parse" else ""
        r.status_of = lambda sn: "Closed" if sn in self.st["closed"] else "In progress"
        r.draft = lambda sn, b: self.log.append("DRAFT")
        r.apply_edits = lambda sn, t: self.log.append(f"APPLY {sn}")
        r.preflight = lambda: None
        r.sprint_file = lambda sn: f"docs/sprints/{sn}-x.md"
        r.covers = lambda sn: "-"

    def orchestrate(self, prompt, phase, resume=None, model=None, effort=None):
        self.log.append(f"ORCH {phase}" + (f" {model} {effort}" if model else ""))
        sn = self.st["sn"]
        if phase == "Planning":
            self.st["branch"] = self.branch_after_plan or f"sprint/{sn}-x"
            return {"text": self.plan_reply.format(sn=sn), "sid": "s1", "error": None}
        if phase == "Plan fix":
            return {"text": f"done\nULTRA: PLANNED {sn}", "sid": "s1", "error": None}
        if phase == "Report":
            return {"text": self.report.format(sn=sn), "sid": "s2", "error": None}
        return {"text": f"ULTRA: READY {sn}", "sid": "s3", "error": None}

    def claude(self, role, prompt, minutes, **kw):
        self.log.append(f"CLAUDE {role}")
        if role == "close":
            self.st["branch"] = "main"
            self.st["closed"].add(self.r.cur)
            return {"text": f"ULTRA: CLOSED {self.r.cur}", "sid": None, "error": None}
        if role == "superior-step-in":
            return {"text": f"did it\nVERDICT: {self.step_v} done", "sid": None, "error": None}
        if role == "inspect":
            return {"text": "report\nVERDICT: REPORT 1 gaps, about 1 min lost, 1 applied", "sid": None, "error": None}
        return {"text": "F-1 x\nVERDICT: REPORT 1 findings", "sid": None, "error": None}

    def opus(self, role, prompt, tools=u.READ_TOOLS, deny=u.ALL_PUSH, add_dir=None, effort=None):
        if role == "superior-step-in":
            return u.Run.opus(self.r, role, prompt, tools, deny, add_dir)
        self.log.append(f"OPUS {role}")
        if role == "superior-plan":
            return next(self.plan_v)
        if role == "superior-review":
            return "REPORT", "1 findings", "## Findings\nF-1"
        if role == "superior-gate":
            return next(self.gate)
        return "STOP", "unexpected", ""

    def runner(self, plan, start_at=None, resume=False):
        self.log.append(f"RUNNER{' resume' if resume else ''}{' --from ' + start_at if start_at else ''}")
        return 0

    def sprint(self, row):
        self.st["sn"] = row[0]
        self.r.cur = row[0]
        try:
            self.r.sprint(row)
            self.log.append("=> CLOSED")
        except u.Stop as e:
            self.log.append(f"=> STOP {e}")
        if self.r.inspector:
            self.r.inspector.join(5)
        return self.log

    def has(self, *parts):
        """The steps happened in this order (each part matches one log line by substring)."""
        i = 0
        for line in self.log:
            if i < len(parts) and parts[i] in line:
                i += 1
        return i == len(parts)


class SprintFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.old_temp, u.TEMP = u.TEMP, self.tmp
        self.old_drafts, u.DRAFTS = u.DRAFTS, self.tmp / "drafts"  # the real drafts would change the drafter steps
        u.DRAFTS.mkdir()
        self.old_check, u.PLAN_CHECK = u.PLAN_CHECK, True  # these tests cover the plan check; see test_opus_plans_*
        for sn in ("S09", "S08a"):
            (self.tmp / f"eatspot-oc-{sn}-plan.json").write_text(json.dumps({"sprint": sn, "worker": "qoder", "tasks": []}))

    def tearDown(self):
        u.TEMP, u.DRAFTS, u.PLAN_CHECK = self.old_temp, self.old_drafts, self.old_check

    def test_opus_plans_without_a_draft_and_no_plan_check_runs(self):
        u.PLAN_CHECK = False
        f = Fake(self.tmp)
        f.sprint(("S09", 9, "Not planned"))
        self.assertTrue(f.has("ORCH Planning opus medium", "build without an Opus plan check", "DRAFT", "RUNNER",
                              "=> CLOSED"), f.log)
        self.assertFalse(any("superior-plan" in x for x in f.log), f.log)

    def test_sonnet_copies_a_checked_draft_without_a_plan_check(self):
        u.PLAN_CHECK = False
        (u.DRAFTS / "draft-S09").mkdir()
        (u.DRAFTS / "draft-S09" / "precheck.md").write_text("Base: abc\nSprint: S09\nVerdict: APPROVE\n")
        f = Fake(self.tmp)
        f.sprint(("S09", 9, "Not planned"))
        self.assertTrue(f.has("ORCH Planning", "RUNNER", "=> CLOSED"), f.log)
        self.assertFalse(any("ORCH Planning opus" in x or "superior-plan" in x for x in f.log), f.log)

    def test_gate_check_without_gaps_closes_without_the_opus_gate(self):
        f = Fake(self.tmp)
        f.r.gate_gaps = lambda sn, b: []
        f.sprint(("S09", 9, "Not planned"))
        self.assertTrue(f.has("ORCH Opus fix", "CI", "gate check (driver, 0 tokens)", "CLAUDE close", "=> CLOSED"), f.log)
        self.assertFalse(any("superior-gate" in x for x in f.log), f.log)

    def test_old_review_check_and_worker_fix_when_opus_fixer_is_off(self):
        old, u.OPUS_FIXER = u.OPUS_FIXER, False
        try:
            f = Fake(self.tmp)
            f.sprint(("S09", 9, "Not planned"))
            self.assertTrue(f.has("OPUS superior-review", "ORCH Fix brief", "CI", "=> CLOSED"), f.log)
        finally:
            u.OPUS_FIXER = old

    def test_gate_gaps_lists_empty_sections_and_missing_pending_rows(self):
        r = u.Run(argparse.Namespace(worker="qoder", first="S09", last="S09", dry_run=True, no_inspect=True,
                                     inspect_report=False, no_draft=True))
        r.sprint_file = lambda sn: "F"
        full = ("## 1. Plan\nAI-ASSUMPTION: x\n## 2. Handoff\n## 4. Review\nVerdict: pass, F-1 minor fixed in a.php\n"
                "## 5. Closure\n### Fixes applied\nF-1: guard added, test FooTest fails on the old code\n### Muse rating\n")
        r.git = lambda *a: full if a[0] == "show" else "docs/plan/pending.md\n"
        self.assertEqual(r.gate_gaps("S09", "b"), [])
        r.git = lambda *a: full.replace("F-1: guard added, test FooTest fails on the old code", "") if a[0] == "show" else ""
        self.assertEqual(len(r.gate_gaps("S09", "b")), 2, "empty Fixes applied, no pending.md change")
        r.git = lambda *a: full.replace("F-1: guard added, test FooTest fails on the old code", "None.") if a[0] == "show" \
            else "docs/plan/pending.md\n"
        self.assertEqual(r.gate_gaps("S09", "b"), [], "W9r: `None.` is a filled Fixes applied")
        bold = full.replace("### Fixes applied\n", "**Fixes applied**\n").replace("### Muse rating", "**Closure docs:** x")
        r.git = lambda *a: bold if a[0] == "show" else "docs/plan/pending.md\n"
        self.assertEqual(r.gate_gaps("S09", "b"), [], "W8e: the bold label counts")
        r.git = lambda *a: bold.replace("F-1: guard added, test FooTest fails on the old code", "") if a[0] == "show" \
            else "docs/plan/pending.md\n"
        self.assertEqual(r.gate_gaps("S09", "b"), ["Fixes applied is empty"])

    def test_full_sprint_runs_the_parallel_steps(self):
        f = Fake(self.tmp)
        f.sprint(("S09", 9, "Not planned"))
        self.assertTrue(f.has("ORCH Planning", "OPUS superior-plan", "RUNNER", "review started next to the Report",
                              "ORCH Report", "using the review that ran next to the Report", "ORCH Opus fix opus high",
                              "CI", "gate check found gaps", "OPUS superior-gate", "CLAUDE close", "=> CLOSED"), f.log)
        self.assertFalse(any("superior-review" in x or "Fix brief" in x for x in f.log), f.log)
        self.assertTrue(f.has("OPUS superior-plan", "DRAFT", "RUNNER"), "the drafter starts when the plan is approved")

    def test_split_part_from_the_status_line(self):
        f = Fake(self.tmp, rng="S08a", plan_reply="ULTRA: PLANNED S08a", branch_after_plan="sprint/S08a-x")
        f.sprint(("S08", 8, "Not planned"))
        self.assertTrue(f.has("S08 is split: this run does S08a", "OPUS superior-plan", "=> CLOSED"), f.log)

    def test_split_part_from_the_branch(self):
        f = Fake(self.tmp, rng="S08a", plan_reply="ULTRA: PLANNED S08", branch_after_plan="sprint/S08a-x")
        f.sprint(("S08", 8, "Not planned"))
        self.assertTrue(f.has("S08 is split: the branch is sprint/S08a-x", "OPUS superior-plan", "=> CLOSED"), f.log)

    def test_a_brief_without_where_lines_goes_back_once(self):
        brief = self.tmp / "b1.md"
        brief.write_text("no map lines here")
        (self.tmp / "eatspot-oc-S09-plan.json").write_text(json.dumps({"sprint": "S09", "worker": "qoder",
                                                                      "tasks": [{"id": "T1", "brief": str(brief)}]}))
        f = Fake(self.tmp)
        f.sprint(("S09", 9, "Not planned"))
        self.assertTrue(f.has("briefs without WHERE lines: T1", "ORCH Plan fix", "OPUS superior-plan", "RUNNER",
                              "=> CLOSED"), f.log)
        self.assertEqual(sum("briefs without WHERE" in x for x in f.log), 1, "asked once only")
        brief.write_text("WHERE (from REPO_MAP.md):\n- x L1-9\n")
        self.assertEqual(u.Run.briefs_without_where(self.tmp / "eatspot-oc-S09-plan.json"), [])

    def test_last_plan_round_is_applied_by_opus_then_built(self):
        f = Fake(self.tmp, plan_v=(F, F))
        f.sprint(("S09", 9, "Not planned"))
        self.assertTrue(f.has("OPUS superior-plan", "ORCH Plan fix", "OPUS superior-plan", "CLAUDE superior-step-in",
                              "RUNNER", "=> CLOSED"), f.log)
        self.assertEqual(sum("OPUS superior-plan" in x for x in f.log), 2, "no third plan check")

    def test_ci_still_red_after_three_notes_gets_a_step_in(self):
        f = Fake(self.tmp, ci=[(False, "red")] * 4 + [(True, "ok")])
        f.sprint(("S09", 9, "Not planned"))
        self.assertEqual(sum("ORCH CI fix" in x for x in f.log), 3)
        self.assertTrue(f.has("CLAUDE superior-step-in", "CI", "OPUS superior-gate", "=> CLOSED"), f.log)

    def test_gate_fix_past_the_limit_gets_a_step_in(self):
        f = Fake(self.tmp, ci=[(True, "ok")] * 6, gate=(F, F, F, F, A))
        f.sprint(("S09", 9, "Not planned"))
        self.assertTrue(f.has("CLAUDE superior-step-in", "OPUS superior-gate", "=> CLOSED"), f.log)

    def test_step_ins_stop_after_three(self):
        f = Fake(self.tmp, plan_v=(F, F), ci=[(False, "red")] * 4 + [(True, "ok")] * 4, gate=(F,) * 6)
        f.sprint(("S09", 9, "Not planned"))
        self.assertEqual(sum("CLAUDE superior-step-in" in x for x in f.log), 3)
        self.assertIn("superior already stepped in 3 times", f.log[-1])

    def test_opus_stop_stops_the_run(self):
        f = Fake(self.tmp, ci=[(False, "red")] * 4, step_v="STOP")
        f.sprint(("S09", 9, "Not planned"))
        self.assertTrue(f.log[-1].startswith("=> STOP S09"), f.log)

    def test_resume_after_approval_builds_without_a_plan_check(self):
        f = Fake(self.tmp)
        f.st.update(branch="sprint/S09-x", sn="S09")
        f.r.save_state("S09", state="PLANNED", approved=True, built=None, sid="s1", fixes=0, recoveries=0,
                       rebuilds=0, plan_fixes=1, plan_final=False, plan_note="(1) x", findings="-", step_ins=0,
                       worker="qoder")
        f.sprint(("S09", 9, "In progress"))
        self.assertTrue(f.has("resuming S09 from its state file: PLANNED", "RUNNER resume", "ORCH Report",
                              "=> CLOSED"), f.log)
        self.assertFalse(any("OPUS superior-plan" in x or "ORCH Continue" in x for x in f.log), f.log)
        self.assertFalse(f.r.state_file("S09").exists(), "the state file goes at the close")

    def test_resume_at_ready_waits_for_ci_first(self):
        f = Fake(self.tmp)
        f.st.update(branch="sprint/S09-x", sn="S09")
        f.r.save_state("S09", state="READY", sid="s3", fixes=1, recoveries=0, rebuilds=0, plan_fixes=0,
                       plan_final=False, plan_note=None, findings="2 findings", step_ins=0, worker="qoder")
        f.sprint(("S09", 9, "In progress"))
        self.assertTrue(f.log[1] == "CI" or f.has("resuming S09", "CI", "OPUS superior-gate"), f.log)
        self.assertFalse(any(x.startswith("ORCH") for x in f.log), f.log)


class Parts(unittest.TestCase):
    def test_verify_line_counts_as_a_verdict(self):
        # S11a: Opus ended the review check twice with "VERIFY: REPORT ..." and the run stopped
        self.assertEqual(u.VERDICT_RE.findall("x\nVERIFY: REPORT 3 findings, 0 added, 1 removed"),
                         [("REPORT", "3 findings, 0 added, 1 removed")])

    def test_parse_range(self):
        self.assertEqual(u.parse_range("S07-S09"), ("S07", "S09"))
        self.assertEqual(u.parse_range("s08A"), ("S08a", "S08a"))
        self.assertEqual(u.parse_range("S08a-S08b"), ("S08a", "S08b"))
        self.assertEqual(u.parse_range("S08"), ("S08", "S08"))
        with self.assertRaises(ValueError):
            u.parse_range("X08")

    def test_fallback_chain(self):
        r = u.Run(argparse.Namespace(worker="qoder", first="S08", last="S08", dry_run=True, no_inspect=True,
                                     inspect_report=False, no_draft=True))
        chain = {}
        for w in ("qoder", "opencode", "haiku", "sonnet", "sonnet2", "haiku2"):
            r.worker = w
            chain[w] = r.fallback()
        self.assertEqual(chain, {"qoder": "opencode", "opencode": "haiku", "haiku": None, "sonnet": "haiku",
                                 "sonnet2": "haiku", "haiku2": "haiku"})

    def test_drafter_skips_a_drafted_sprint(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "draft-S08").mkdir()
        (tmp / "draft-S08" / "S08b-lists.md").write_text("x")
        (tmp / "draft-S09").mkdir()
        old, u.DRAFTS = u.DRAFTS, tmp
        try:
            r = u.Run(argparse.Namespace(worker="qoder", first="S08a", last="S08a", dry_run=True, no_inspect=True,
                                         inspect_report=False, no_draft=False))
            log = []
            r.log, r.rows, r.sprint_file = log.append, lambda: [("S08a", 8, "In progress")], lambda sn: "F"
            replies = iter(["CONFIRM? S08b lists", "CONFIRM? S09 next", "drafted"])
            prompts = []
            r.claude = lambda role, p, m, **kw: (prompts.append(p), {"text": next(replies), "sid": "d", "error": None})[1]
            r.draft("S08a", "sprint/S08a-x")  # the next sprint has a draft: stop, never draft further (2026-10-22)
            self.assertIn("never draft them again: S08b", prompts[0])
            self.assertEqual(len(prompts), 1, prompts)
            self.assertIn("draft skipped", log[-1])
            prompts.clear()
            r.draft_problems = lambda *a: []  # a complete draft
            r.draft("S08a", "sprint/S08a-x")
            # Opus drafted it, so no pre-check call: the driver marks it checked; the next plan reads it
            self.assertEqual("CONFIRMED S09", prompts[-1])
            pre = r.prechecked("S09")
            self.assertIsNotNone(pre)
            self.assertIn("drafted by Opus", pre["text"])
            self.assertIsNone(r.prechecked("S09b"))  # a pre-check is for one sprint id only
            self.assertIn("precheck.md", u.PLAN_PROMPT.format(sn="S09", drafts=tmp, temp="T", worker="w", draft="S09",
                                                               precheck=u.PLAN_PRECHECKED.format(drafts=tmp, draft="S09")))
        finally:
            u.DRAFTS = old

    def test_drafter_without_confirm_line_uses_its_confirm_md(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "draft-S11").mkdir()
        old, u.DRAFTS = u.DRAFTS, tmp
        try:
            r = u.Run(argparse.Namespace(worker="qoder", first="S09b", last="S09b", dry_run=True, no_inspect=True,
                                         inspect_report=False, no_draft=False))
            log, prompts = [], []
            r.log, r.rows, r.sprint_file = log.append, lambda: [("S09b", 9, "In progress")], lambda sn: "F"
            r.precheck = lambda *a: prompts.append("precheck " + a[0])
            r.draft_problems = lambda *a: []

            def drafter(role, p, m, **kw):  # S09b: drafted for 20 min and replied without the CONFIRM? line
                prompts.append(p)
                if len(prompts) == 1:
                    f = tmp / "draft-S11" / "confirm.md"
                    f.write_text("# S11 confirm\n\nCONFIRM? S11 Opening hours\n")
                    os.utime(f, (time.time() + 60, time.time() + 60))  # never older than the drafter's start (mtime grain)
                    return {"text": "Draft written.", "sid": "d", "error": None}
                return {"text": "done", "sid": "d", "error": None}
            r.claude = drafter
            r.draft("S09b", "sprint/S09b-x")
            self.assertIn("CONFIRMED S11", prompts)
            self.assertNotIn("precheck S11", prompts)
            self.assertIsNotNone(r.prechecked("S11"))
            self.assertTrue(any("using S11 from its confirm.md" in x for x in log), log)
        finally:
            u.DRAFTS = old

    def test_plan_problems_lists_mechanical_gaps(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "b1.md").write_text("x" * 100)
        (tmp / "b2.md").write_text("x" * 24001)
        plan = tmp / "plan.json"
        tasks = [{"id": "T1", "brief": str(tmp / "b1.md"), "verify": "php artisan test tests/Feature/ATest.php",
                  "verify_cwd": "backend"},
                 {"id": "T2", "brief": str(tmp / "b2.md"), "verify": "php artisan test tests/Feature/BTest.php",
                  "verify_cwd": "backend"}]
        plan.write_text(json.dumps({"worker": "qoder", "tasks": tasks,
                                    "after": [{"cmd": "php artisan test tests/Feature/ATest.php"}]}))
        self.assertEqual(u.Run.plan_problems(plan, "qoder"), [
            "T2 brief is 24001 bytes (limit 24,000)", 'T2 VERIFY file tests/Feature/BTest.php is not in the "after" tests',
            '"after" has no pint check', '"after" has no phpstan check'])
        plan.write_text(json.dumps({"worker": "qoder", "tasks": tasks[:1], "after": [
            {"cmd": "php artisan test tests/Feature/ATest.php"}, {"cmd": "pint-changed"},
            {"cmd": "php vendor/bin/phpstan analyse"}]}))
        self.assertEqual(u.Run.plan_problems(plan, "qoder"), [])
        self.assertEqual(u.Run.plan_problems(plan, "sonnet"), ["\"worker\" is 'qoder', not 'sonnet'"])

    def test_failed_precheck_writes_no_file(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "draft-S09").mkdir()
        r = u.Run(argparse.Namespace(worker="qoder", first="S08a", last="S08a", dry_run=True, no_inspect=True,
                                     inspect_report=False, no_draft=False))
        r.log = lambda m: None
        r.opus = lambda *a, **kw: ("STOP", "pick a price", "")
        r.precheck("S09", "S08a", tmp / "draft-S09")
        self.assertFalse((tmp / "draft-S09" / "precheck.md").exists())

    def test_docs_only_change_reuses_green_ci(self):
        repo = Path(tempfile.mkdtemp())
        git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=repo,
                                        capture_output=True, text=True).stdout.strip()
        git("init", "-q")
        (repo / "app.php").write_text("1")
        git("add", ".")
        git("commit", "-qm", "code")
        green = git("rev-parse", "HEAD")
        (repo / "docs").mkdir()
        (repo / "docs" / "a.md").write_text("d")
        (repo / "AGENTS.md").write_text("d")
        git("add", ".")
        git("commit", "-qm", "docs")
        docs = git("rev-parse", "HEAD")
        (repo / "app.php").write_text("2")
        git("commit", "-qam", "code 2")
        code = git("rev-parse", "HEAD")
        old, u.ROOT = u.ROOT, repo
        try:
            r = u.Run(argparse.Namespace(worker="qoder", first="S08", last="S08", dry_run=True, no_inspect=True,
                                         inspect_report=False, no_draft=True))
            ok = [{"headSha": green, "status": "completed", "conclusion": "success"}]
            self.assertEqual(r.docs_only_green(ok, docs), green[:7])
            self.assertIsNone(r.docs_only_green(ok, code))
            self.assertIsNone(r.docs_only_green([{**ok[0], "conclusion": "failure"}], docs))
        finally:
            u.ROOT = old

    def test_live_tail_logs_the_tool_steps_of_its_own_transcript(self):
        tmp = Path(tempfile.mkdtemp())
        log = []
        run = type("R", (), {"log": staticmethod(log.append)})()
        old = u.ultrawatch.project_dir
        u.ultrawatch.project_dir = lambda account: tmp
        try:
            tail = u.LiveTail(run, "orchestrator", "Planning", "claude", "[ultrasprint call X-01]", True)
            other = {"type": "user", "message": {"content": "other session"}}
            (tmp / "a.jsonl").write_text(json.dumps(other) + "\n")
            mine = [{"type": "user", "message": {"content": "plan it\n\n[ultrasprint call X-01]"}},
                    {"type": "assistant", "message": {"content": [
                        {"type": "tool_use", "name": "Read", "input": {"file_path": str(u.ROOT / "docs" / "x.md")}},
                        {"type": "tool_use", "name": "Bash", "input": {"command": "git status"}}]}}]
            (tmp / "b.jsonl").write_text("".join(json.dumps(x) + "\n" for x in mine))
            self.assertEqual(tail.lines(), ["Read docs\\x.md" if "\\" in str(u.ROOT) else "Read docs/x.md",
                                            "Bash git status"])
            self.assertEqual(tail.lines(), [], "each step once")
        finally:
            u.ultrawatch.project_dir = old

    def test_driver_runs_the_draft_build_line(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "notes.md").write_text("# notes\n\nBuild: python -c \"print('brief-S09a-T1.md: 100 bytes')\"   (note)\n")
        r = u.Run(argparse.Namespace(worker="qoder", first="S09", last="S09", dry_run=True, no_inspect=True,
                                     inspect_report=False, no_draft=True))
        log = []
        r.log = log.append
        r.build_draft(tmp)
        self.assertEqual(log, ["draft build: exit 0, 1 lines"])

    def test_incomplete_draft_gets_one_fix_round_and_a_lost_confirm_one_retry(self):
        tmp = Path(tempfile.mkdtemp())
        old, u.DRAFTS = u.DRAFTS, tmp
        try:
            r = u.Run(argparse.Namespace(worker="qoder", first="S13a", last="S13a", dry_run=True, no_inspect=True,
                                         inspect_report=False, no_draft=False))
            log, prompts = [], []
            r.log, r.rows, r.sprint_file = log.append, lambda: [("S13a", 13, "In progress")], lambda sn: "F"
            r.git = lambda *a: "abc1234"
            folder = tmp / "draft-S13b"
            replies = iter(["thinking", "CONFIRM? S13b items API", "drafted", "DONE S13b"])

            def drafter(role, p, m, **kw):
                prompts.append(p)
                text = next(replies)
                if text == "DONE S13b":  # the fix round writes what was missing
                    (folder / "notes.md").write_text("Build: python build.py\n")
                    (folder / "S13b-items-api.md").write_text("x")
                    (folder / "brief-S13b-T1.md").write_text("WHERE: x L1-9\n## Allowed files\n- a.php\n")
                return {"text": text, "sid": "d", "error": None}
            r.claude = drafter
            r.build_draft = lambda f: [] if (f / "notes.md").exists() else ["notes.md has no `Build: <command>` line"]
            folder.mkdir()
            r.draft("S13a", "sprint/S13a-x")
            self.assertIn("asking once more", " ".join(log))
            self.assertIn("The driver checked your S13b draft", prompts[-1])
            self.assertIn("draft S13b ready", log[-1])
            self.assertIsNotNone(r.prechecked("S13b"))
            (folder / "precheck.md").unlink()
            (folder / "brief-S13b-T1.md").write_text("no map lines")
            self.assertEqual(len(r.draft_problems("S13b", folder, [])), 2, "no WHERE, no Allowed files")
        finally:
            u.DRAFTS = old

    def test_draft_name_finds_a_one_part_folder(self):
        tmp = Path(tempfile.mkdtemp())
        old, u.DRAFTS = u.DRAFTS, tmp
        try:
            (tmp / "draft-S12").mkdir()
            (tmp / "draft-S13a").mkdir()
            self.assertEqual(u.Run.draft_name("S12c"), "S12")  # the old folder holds every part
            self.assertEqual(u.Run.draft_name("S13a"), "S13a")  # S12c's drafter wrote draft-S13a
            (tmp / "draft-S13a" / "precheck.md").write_text("Base: abc\nSprint: S13a\nVerdict: APPROVE\n")
            r = u.Run(argparse.Namespace(worker="qoder", first="S13a", last="S13a", dry_run=True, no_inspect=True,
                                         inspect_report=False, no_draft=True))
            self.assertIsNotNone(r.prechecked("S13a"))
        finally:
            u.DRAFTS = old

    def test_no_drafter_when_the_next_sprint_has_a_draft(self):
        tmp = Path(tempfile.mkdtemp())
        for folder, name in (("draft-S09", "S09b-x.md"),):
            (tmp / folder).mkdir()
            (tmp / folder / name).write_text("x")
        old, u.DRAFTS = u.DRAFTS, tmp
        try:
            r = u.Run(argparse.Namespace(worker="qoder", first="S09a", last="S09a", dry_run=True, no_inspect=True,
                                         inspect_report=False, no_draft=False))
            log = []
            r.log, r.rows = log.append, lambda: [("S09a", 9, "In progress")]
            r.draft = lambda sn, b: log.append("DRAFT")
            r.git = lambda *a: "abc1234"
            (tmp / "draft-S09" / "precheck.md").write_text("Base: abc1234\nSprint: S09b\nVerdict: APPROVE\n")
            r.start_drafter("S09a", "b")
            self.assertEqual(log, ["drafter skipped: S09b (the next sprint) has its draft already"])
        finally:
            u.DRAFTS = old

    def test_stale_draft_precheck_runs_again_when_main_moved(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "draft-S12").mkdir()
        (tmp / "draft-S12" / "S12b-x.md").write_text("x")
        (tmp / "draft-S12" / "precheck.md").write_text("Base: old1111\nSprint: S12b\nVerdict: FIX\n")
        old, u.DRAFTS = u.DRAFTS, tmp
        try:
            r = u.Run(argparse.Namespace(worker="muse", first="S12a", last="S12a", dry_run=True, no_inspect=True,
                                         inspect_report=False, no_draft=False))
            log, checked = [], []
            r.log, r.rows = log.append, lambda: [("S12a", 12, "In progress")]
            r.git = lambda *a: "new2222"
            self.assertEqual(r.stale_draft("S12a")[0], "S12b")
            r.precheck = lambda s, sn, f: checked.append((s, sn))
            r.draft = lambda sn, b: log.append("DRAFT")
            r.start_drafter("S12a", "b")
            r.drafter.join(5)
            self.assertEqual(checked, [("S12b", "S12a")])
            self.assertNotIn("DRAFT", log)  # S12b is the next sprint and has its draft: nothing further
            r.git = lambda *a: "old1111"
            self.assertIsNone(r.stale_draft("S12a"))  # pre-check on the current main: nothing to do
        finally:
            u.DRAFTS = old

    def test_runner_starts_the_test_db_when_its_port_is_closed(self):
        calls = []
        old_conn, old_sh, old_start = sprint_runner.socket.create_connection, sprint_runner.sh, sprint_runner.TEST_DB_START
        def closed(*a, **k):
            raise OSError("refused")
        sprint_runner.socket.create_connection = closed
        sprint_runner.sh = lambda cmd, **k: (calls.append(cmd), subprocess.CompletedProcess(cmd, 0, "MySQL 8.4 started", ""))[1]
        sprint_runner.TEST_DB_START = Path(__file__)  # any file that exists
        try:
            sprint_runner.ensure_test_db()
        finally:
            sprint_runner.socket.create_connection, sprint_runner.sh = old_conn, old_sh
            sprint_runner.TEST_DB_START = old_start
        self.assertEqual(len(calls), 1)
        self.assertIn("-File", calls[0])

    def test_claude_call_logs_the_run_cost_so_far(self):
        class Proc:
            pid = 0

            def __init__(self, *a, **k):
                pass

            def communicate(self, prompt=None, timeout=None):
                return json.dumps({"result": "ok", "session_id": "x", "total_cost_usd": 0.25, "num_turns": 2}), ""
        r = u.Run(argparse.Namespace(worker="qoder", first="S08", last="S08", dry_run=True, no_inspect=True,
                                     inspect_report=False, no_draft=True))
        tmp = Path(tempfile.mkdtemp())
        r.out, r.logfile, log = tmp, tmp / "log.md", []
        r.log = log.append
        old = u.subprocess.Popen
        u.subprocess.Popen = Proc
        try:
            r.claude("review", "p", 1, persist=False)
            r.claude("review", "p", 1, persist=False)
        finally:
            u.subprocess.Popen = old
        self.assertIn("(run so far $0.50)", log[-1])

    def test_account_error_is_waited_on_then_retried(self):
        replies = iter([{"is_error": True, "result": "Your organization has disabled Claude subscription access"},
                        {"result": "ok", "session_id": "x"}])

        class Proc:
            pid = 0

            def __init__(self, *a, **k):
                pass

            def communicate(self, prompt=None, timeout=None):
                return json.dumps(next(replies)), ""
        r = u.Run(argparse.Namespace(worker="qoder", first="S08", last="S08", dry_run=True, no_inspect=True,
                                     inspect_report=False, no_draft=True))
        tmp = Path(tempfile.mkdtemp())
        r.out, r.logfile, log = tmp, tmp / "log.md", []
        r.log = log.append
        old, old_sleep = u.subprocess.Popen, u.time.sleep
        u.subprocess.Popen, u.time.sleep = Proc, lambda s: None
        try:
            d = r.claude("review", "p", 1, persist=False)
        finally:
            u.subprocess.Popen, u.time.sleep = old, old_sleep
        self.assertIsNone(d["error"])
        self.assertTrue(any("account error: waiting" in line for line in log))


class Runner(unittest.TestCase):
    def test_passed_tasks_are_saved_for_resume(self):
        tmp = Path(tempfile.mkdtemp())
        brief = tmp / "b.md"
        brief.write_text("EARLIER TASKS:\nx")
        old_run, old_check, old_head = sprint_runner.run_claude, sprint_runner.check, sprint_runner.head
        sprint_runner.run_claude = lambda prompt, w, log, minutes: ("sid", False, {
            "report": "did it", "models": ["haiku"], "tokens": {}, "turns": 1, "minutes": 0.1,
            "model_problem": None}, "succeeded")
        sprint_runner.check = lambda task, before, info, model, dirty=(): []
        sprint_runner.head = lambda: "abc"
        try:
            done, results = [], []
            stopped = sprint_runner.run_tasks([{"id": "T1", "brief": str(brief)}, {"id": "T2", "brief": str(brief)}],
                                              done, results, "haiku", tmp, "S99", {"current": "T1"}, None, "haiku")
        finally:
            sprint_runner.run_claude, sprint_runner.check, sprint_runner.head = old_run, old_check, old_head
        self.assertIsNone(stopped)
        saved = json.loads((tmp / "S99-progress.json").read_text(encoding="utf-8"))
        self.assertEqual([t["id"] for t in saved["done"]], ["T1", "T2"])

    def test_next_sprint_line_naming_a_closed_sprint_stops(self):
        tmp = Path(tempfile.mkdtemp())
        prog = tmp / "progress.md"
        old = u.PROGRESS
        u.PROGRESS = prog
        try:
            r = Fake(tmp).r
            del r.status_of  # use the real index parser
            index = ("## Sprint index\n| Sprint | Phase | Slice | Status | a | b |\n|---|---|---|---|---|---|\n"
                     "| S09a | D50-A | plans | Closed | x | y |\n")
            prog.write_text("- **Next sprint:** S09a (stale)\n\n" + index, encoding="utf-8")
            r.drafted = lambda: {}
            with self.assertRaises(u.Stop):
                r.next_sprint()
            r.drafted = lambda: {"S08": "d", "S09b": "d", "S10": "d", "W9": "d"}  # the nearest later draft goes on
            self.assertEqual(r.next_sprint(), ("S09b", 9, "Not planned"))
            prog.write_text("- **Next sprint:** S09b (owner trial)\n\n" + index, encoding="utf-8")
            self.assertEqual(r.next_sprint(), ("S09b", 9, "Not planned"))
        finally:
            u.PROGRESS = old

    def test_pipe_inside_backticks_does_not_split_the_index_row(self):
        tmp = Path(tempfile.mkdtemp())
        prog = tmp / "progress.md"
        old = u.PROGRESS
        u.PROGRESS = prog
        try:
            r = Fake(tmp).r
            prog.write_text("## Sprint index\n| Sprint | Phase | Slice | Status | a | b |\n|---|---|---|---|---|---|\n"
                            "| S10b | D50-A | API `GET|PUT /owner/restaurant` | Closed | x | y |\n", encoding="utf-8")
            self.assertEqual(r.rows(), [("S10b", 10, "Closed")])
        finally:
            u.PROGRESS = old

    def test_no_early_review_when_an_after_build_check_failed(self):
        tmp = Path(tempfile.mkdtemp())
        old, u.TEMP = u.TEMP, tmp
        try:
            f = Fake(tmp)
            (tmp / "S10b-runner.json").write_text(json.dumps({"after": [{"cmd": "php artisan test", "ok": False}]}))
            f.r.start_review("S10b", "sprint/S10b-x")
            self.assertIsNone(f.r.review)
            self.assertTrue(f.has("review waits for the Report"))
            (tmp / "S10b-runner.json").write_text(json.dumps({"after": [{"cmd": "php artisan test", "ok": True}]}))
            f.r.start_review("S10b", "sprint/S10b-x")
            f.r.review["thread"].join(5)
            self.assertTrue(f.has("CLAUDE review", "review started next to the Report"))
        finally:
            u.TEMP = old

    def test_vendor_bin_checks_start_with_php(self):
        seen = []
        old = sprint_runner.subprocess.Popen

        class Proc:
            returncode, pid = 0, 0

            def __init__(self, cmd, **k):
                seen.append(cmd)

            def communicate(self, timeout=None):
                return "ok", None
        sprint_runner.subprocess.Popen = Proc
        try:
            sprint_runner.run_quiet("vendor/bin/pint --test", ".", raw=True)
        finally:
            sprint_runner.subprocess.Popen = old
        self.assertEqual(seen, ["php vendor/bin/pint --test"])


APP_ROWS = """## Sprint index
| ID | Title | Branch | Status | x | y |
|---|---|---|---|---|---|
| S09 | Backend thing | `sprint/S09-x` | Closed | a | b |
| W5 | Restaurant app wiring: auth `GET|PUT` | | Not planned | a | b |
| W6 | Restaurant app wiring: menu | | Not planned | a | b |
| [W4](x) | Customer app wiring | | Closed | a | b |

## Next
"""


class NoMerge(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.old = (u.TEMP, u.DRAFTS, u.PROGRESS)
        u.TEMP, u.DRAFTS = self.tmp, self.tmp / "drafts"
        u.DRAFTS.mkdir()
        u.PROGRESS = self.tmp / "progress.md"
        u.PROGRESS.write_text(APP_ROWS, encoding="utf-8")
        (self.tmp / "eatspot-oc-W5-plan.json").write_text(json.dumps({"sprint": "W5", "worker": "qoder", "tasks": []}))

    def tearDown(self):
        u.TEMP, u.DRAFTS, u.PROGRESS = self.old

    def test_ids_ranges_and_numbers_accept_w_and_c(self):
        self.assertEqual(u.parse_range("W5-W6"), ("W5", "W6"))
        self.assertEqual(u.parse_range("w5"), ("W5", "W5"))
        self.assertEqual(u.parse_range("C2a-2b"), ("C2a", "C2b"))
        with self.assertRaises(ValueError):
            u.parse_range("W5-S6")
        self.assertEqual(u.ULTRA_RE.findall("ULTRA: PLANNED W5 x")[0][1], "W5")
        self.assertEqual(u.ULTRA_RE.findall("ULTRA: REVIEW C2a")[0][1], "C2a")
        self.assertEqual(u.CONFIRM_RE.findall("CONFIRM? W6a menu")[0][0], "W6a")
        self.assertEqual(u.Run.num("W5b"), (5, "b"))
        self.assertEqual(u.Run.num("S09"), (9, ""))

    def test_a_numbered_part_is_its_own_sprint(self):
        """W8b-2 (the drafter's second part of W8b) stopped the W8 run: every id reader took it for W8b, Closed."""
        self.assertEqual(u.parse_range("W8b-2"), ("W8b-2", "W8b-2"))
        self.assertEqual(u.parse_range("w8B-2-W8d"), ("W8b-2", "W8d"))
        self.assertEqual(u.parse_range("W8a-W8b-2"), ("W8a", "W8b-2"))
        self.assertEqual(u.parse_range("S07-09"), ("S07", "S09"))
        with self.assertRaises(ValueError):
            u.parse_range("W8c-W8b")
        order = ["W8a", "W8b", "W8b-1", "W8b-2", "W8b-10", "W8c", "W9"]
        self.assertEqual(sorted(reversed(order), key=u.Run.num), order)
        self.assertEqual(u.Run.num("W8b-2")[0], 8)
        self.assertEqual(u.ULTRA_RE.findall("ULTRA: PLANNED W8b-2 x")[0][1:], ("W8b-2", "x"))
        self.assertEqual(u.ULTRA_RE.findall("ULTRA: CLOSED W8b - done")[0][1], "W8b")
        self.assertEqual(u.CONFIRM_RE.findall("CONFIRM? W8b-2 bookings day list")[0], ("W8b-2", "bookings day list"))
        for name, sid in [("W8b-2-bookings.md", "W8b-2"), ("W8b-requests.md", "W8b"), ("sprint/W8b-2-days", "W8b-2"),
                          ("sprint/S08-2fa-login", "S08"), ("S19b-1-assign-table.md", "S19b-1"), ("W8b.md", "W8b"),
                          ("brief-W8b-T1.md", None), ("main", None)]:
            self.assertEqual(u.sprint_id(name), sid, name)
        rows = APP_ROWS.replace("| W6 |", "| W6b-2 |")
        self.assertIn(("W6b-2", 6, "Not planned"), u.Run.parse_rows(rows, "W"))

    def test_the_next_line_and_branches_find_a_numbered_part(self):
        f = Fake(self.tmp, rng="W8")
        r = f.r
        del r.status_of
        u.PROGRESS.write_text("- **Next sprint:** W8b-2 (bookings day list). W8b closed\n\n## Sprint index\n"
                              "| Sprint | Phase | Slice | Status | a | b |\n|---|---|---|---|---|---|\n"
                              "| W8b | D50-B | requests | Closed | x | y |\n", encoding="utf-8")
        self.assertEqual(r.next_sprint(), ("W8b-2", 8, "Not planned"))
        r.git = lambda *a: "sprint/W8b-requests\nsprint/W8b-2-days" if a[0] == "branch" else ""
        self.assertEqual(r.branches("W8b"), ["sprint/W8b-requests"])
        self.assertEqual(r.branches("W8b-2"), ["sprint/W8b-2-days"])
        r.branch = lambda: "sprint/W8b-2-days"
        self.assertTrue(r.on_branch("W8b-2"))
        self.assertFalse(r.on_branch("W8b"))
        self.assertEqual(r.sprint_branch("W8b"), "sprint/W8b-requests")
        del r.__dict__["sprint_file"]
        self.assertEqual(r.sprint_file("W2b"), "docs/sprints/W2b-*.md")  # not W2b-1-... or W2b-2-...
        self.assertEqual(r.sprint_file("W2b-2"), "docs/sprints/W2b-2-customer-menu-gallery.md")

    def test_a_range_holds_the_numbered_parts_of_its_last_sprint(self):
        for rng, inside, outside in [("W8", ["W8a", "W8b-2", "W8d"], ["W9", "W9a"]),
                                     ("W8b", ["W8b", "W8b-2", "W8b-10"], ["W8c", "W9"]),
                                     ("W8a-W8b-2", ["W8b", "W8b-2"], ["W8b-3", "W8c"]),
                                     ("W8b-2", ["W8b-2"], ["W8b-3", "W8c"])]:
            f = Fake(self.tmp, rng=rng)
            seen = {}
            f.r.next_sprint = lambda skip=None: seen.setdefault("skip", skip) and None
            f.r.main()
            for sn in inside:
                self.assertFalse(seen["skip"](sn), f"{sn} in {rng}")
            for sn in outside:
                self.assertTrue(seen["skip"](sn), f"{sn} not in {rng}")

    def test_index_rows_are_read_per_kind(self):
        titles = {}
        self.assertEqual(u.Run.parse_rows(APP_ROWS, "W", titles),
                         [("W5", 5, "Not planned"), ("W6", 6, "Not planned"), ("W4", 4, "Closed")])
        self.assertIn("Restaurant app", titles["W5"])
        self.assertEqual(u.Run.parse_rows(APP_ROWS, "S"), [("S09", 9, "Closed")])

    def test_rows_in_a_worktree_take_main_status_and_the_own_branch_row(self):
        f = Fake(self.tmp, rng="W5", no_merge=True)
        r = f.r
        del r.__dict__["git"], r.__dict__["branch"]
        main_text = APP_ROWS.replace("| W5 | Restaurant app wiring: auth `GET|PUT` | | Not planned", "| W5 | x | | Closed")
        r.git = lambda *a: main_text if a[0] == "show" else ""
        r.branch = lambda: "wiring"
        self.assertEqual(r.rows()[0], ("W5", 5, "Closed"))
        r.branch = lambda: "sprint/W5-auth"  # the branch file knows its own sprint's state
        self.assertEqual(r.rows()[0], ("W5", 5, "Not planned"))

    def test_area_comes_from_the_row_or_the_flag(self):
        f = Fake(self.tmp, rng="W5", no_merge=True)
        del f.r.__dict__["sprint_file"]
        f.r.git = lambda *a: APP_ROWS
        f.r.rows()
        self.assertEqual(f.r.area("W5"), "restaurant_app")
        self.assertEqual(f.r.area("W4"), "customer_app")
        self.assertEqual(f.r.area("S09"), "backend")
        f.r.args.area = "customer_app"
        self.assertEqual(f.r.area("W5"), "customer_app")
        f.r.args.area = None
        with self.assertRaises(u.Stop):
            f.r.area("W9")

    def test_prompts_use_flutter_and_the_sprint_branch_not_main(self):
        f = Fake(self.tmp, rng="W5", no_merge=True, area="restaurant_app")
        plan = f.r.adapt(u.PLAN_PROMPT.format(sn="W5", drafts="D", temp="T", worker="w", draft="W5", precheck=""), "W5")
        self.assertIn("flutter analyze", plan)
        self.assertIn("git switch -c sprint/W5-<short-name> main", plan)
        self.assertNotIn("pint-changed", plan)
        self.assertNotIn("phpstan", plan)
        self.assertNotIn("check the test database", plan)
        self.assertNotIn("Commit on main", plan)
        fix = f.r.adapt(u.FIX_PROMPT.format(sn="W5", branch="b", findings_file="f", temp="T", worker="w"), "W5")
        self.assertIn("gh workflow run restaurant-app.yml", fix)
        self.assertNotIn("PHPStan", fix)
        f.r.cur = "W5"
        rules = f.r.rules()
        self.assertIn("NO-MERGE", rules)
        self.assertIn("restaurant-app.yml", rules)

    def test_every_prompt_changes_as_declared_and_drift_stops(self):
        f = Fake(self.tmp, rng="W5", no_merge=True, area="restaurant_app")
        plan_fix = ("The driver checked the runner plan and briefs: x. Fix each one (write lint as `pint-changed` and "
                    "`php vendor/bin/phpstan analyse`, cwd backend), commit")
        plan = u.PLAN_PROMPT.format(sn="W5", drafts="D", temp="T", worker="w", draft="W5", precheck="")
        cases = [(plan, ("flutter analyze", "git switch -c sprint/W5-", "never touch main"), ("phpstan", "check the test database")),
                 (u.FIX_PROMPT.format(sn="W5", branch="b", findings_file="f", temp="T", worker="w"),
                  ("restaurant-app.yml", "flutter analyze"), ("PHPStan", "<workflow>")),
                 (u.AFTER_FIX_PROMPT.format(sn="W5", temp="T", code=0, worker="w"),
                  ("flutter test and flutter analyze results",), ("PHPStan",)),
                 (plan_fix, ("`flutter analyze`, cwd restaurant_app",), ("phpstan",))]
        for text, has, hasnt in cases:
            out = f.r.adapt(text, "W5")
            for x in has:
                self.assertIn(x, out)
            for x in hasnt:
                self.assertNotIn(x, out)
        with self.assertRaises(u.Stop):  # a template that lost a declared text must not pass silently
            f.r.adapt(plan.replace("check the test database, create", "create"), "W5")

    def test_no_merge_needs_main_progress_and_reads_its_next_sprint_line(self):
        f = Fake(self.tmp, rng="W5", no_merge=True)
        del f.r.__dict__["git"]
        f.r.git = lambda *a: ""
        with self.assertRaises(u.Stop):
            f.r.rows()
        closed = APP_ROWS.replace("Not planned", "Closed")
        f.r.git = lambda *a: closed + "\n**Next sprint:** W7\n"
        f.r.branch = lambda: "wiring"
        self.assertEqual(f.r.next_sprint(), ("W7", 7, "Not planned"))

    def test_a_backend_run_keeps_its_prompts(self):
        f = Fake(self.tmp)
        text = u.PLAN_PROMPT.format(sn="S09", drafts="D", temp="T", worker="w", draft="S09", precheck="")
        self.assertEqual(f.r.adapt(text, "S09"), text)
        f.r.cur = "S09"
        self.assertNotIn("NO-MERGE", f.r.rules())

    def test_plan_problems_ask_for_flutter_analyze_on_app_tasks(self):
        brief = self.tmp / "b.md"
        brief.write_text("WHERE")
        plan = self.tmp / "p.json"
        task = {"id": "T1", "brief": str(brief), "verify": "flutter test test/a_test.dart", "verify_cwd": "restaurant_app"}
        plan.write_text(json.dumps({"worker": "qoder", "tasks": [task],
                                    "after": [{"cmd": "flutter test test/a_test.dart", "cwd": "restaurant_app"}]}))
        self.assertEqual(u.Run.plan_problems(plan, "qoder"), ['"after" has no flutter analyze check'])
        plan.write_text(json.dumps({"worker": "qoder", "tasks": [task], "after": [
            {"cmd": "flutter test test/a_test.dart", "cwd": "restaurant_app"},
            {"cmd": "flutter analyze", "cwd": "restaurant_app"}]}))
        self.assertEqual(u.Run.plan_problems(plan, "qoder"), [])

    def test_w_sprint_stops_ready_to_merge_without_touching_main(self):
        f = Fake(self.tmp, rng="W5", no_merge=True, area="restaurant_app")
        f.st["branch"] = "wiring"
        f.sprint(("W5", 5, "Not planned"))
        self.assertTrue(f.has("ORCH Planning", "RUNNER", "ORCH Report", "ORCH Opus fix",
                              "CI", "OPUS superior-gate", "READY TO MERGE", "=> CLOSED"), f.log)
        self.assertFalse(any("CLAUDE close" in x for x in f.log), f.log)
        self.assertFalse(any("APPLY" in x or "DRAFT" in x for x in f.log), f.log)
        self.assertTrue(any("git merge --no-ff sprint/W5-x" in x and "[skip ci]" in x for x in f.log), f.log)
        self.assertTrue(any("git rebase main" in x for x in f.log), f.log)
        self.assertEqual(f.r.load_state("W5")["state"], "APPROVED")
        self.assertEqual(f.st["branch"], "sprint/W5-x", "main was never checked out")
        self.assertTrue(f.r.done[-1]["ready"])

    def test_rerun_after_approval_only_repeats_the_merge_steps(self):
        f = Fake(self.tmp, rng="W5", no_merge=True, area="restaurant_app")
        f.st.update(branch="sprint/W5-x", sn="W5")
        f.r.save_state("W5", state="APPROVED", findings="1 findings")
        f.sprint(("W5", 5, "In progress"))
        self.assertTrue(f.has("READY TO MERGE (still)", "=> CLOSED"), f.log)
        self.assertFalse(any(x.startswith(("ORCH", "CLAUDE", "OPUS")) for x in f.log), f.log)

    def test_inspector_edits_are_not_applied(self):
        f = Fake(self.tmp, rng="W5", no_merge=True)
        calls = []
        f.r.git = lambda *a: calls.append(a) or ""
        text = "EDIT docs/sprints/worker-lessons.md\n<<<OLD\na\n===\nb\n>>>NEW"
        u.Run.apply_edits(f.r, "W5", text)
        self.assertEqual(calls, [])

    def test_a_stale_inspector_edit_is_skipped_and_the_good_one_applied(self):
        f = Fake(self.tmp)
        rules = Path(self.tmp) / "docs" / "sprints" / "worker-lessons.md"
        rules.parent.mkdir(parents=True, exist_ok=True)
        rules.write_text("1. keep a\n2. keep b\n", encoding="utf-8")
        calls = []
        f.r.git = lambda *a: calls.append(a) or ""
        f.r.branch = lambda: "main"
        text = ("EDIT docs/sprints/worker-lessons.md\n<<<OLD\n1. keep a\n===\n1. keep a [W9r]\n>>>NEW\n"
                "EDIT docs/sprints/worker-lessons.md\n<<<OLD\n9. gone\n===\n9. new\n>>>NEW")
        old, u.ROOT = u.ROOT, Path(self.tmp)
        try:
            u.Run.apply_edits(f.r, "W9r", text)
        finally:
            u.ROOT = old
        self.assertEqual(rules.read_text(encoding="utf-8"), "1. keep a [W9r]\n2. keep b\n")
        self.assertTrue(any(c[0] == "commit" for c in calls), "W8c: one stale OLD no longer drops every fix")

    def test_names_differ_between_a_worktree_and_the_main_folder(self):
        self.assertNotEqual(u.worktree_tag("D:/tablebooking-wiring"), u.worktree_tag("D:/tablebooking"))
        w = Fake(self.tmp, rng="W5", no_merge=True).r
        s = Fake(self.tmp).r
        self.assertIn(w.tag, w.stamp)
        self.assertNotIn(s.tag + "-", s.stamp)

    def test_linked_worktree_is_detected(self):
        main = Path(tempfile.mkdtemp())
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "init", "-q", "-b", "main"], cwd=main, check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], cwd=main, check=True)
        wt = main.parent / (main.name + "-wt")
        subprocess.run([*git, "worktree", "add", "-q", "-b", "other", str(wt)], cwd=main, check=True)
        self.assertFalse(u.is_linked_worktree(main))
        self.assertTrue(u.is_linked_worktree(wt))


if __name__ == "__main__":
    t0 = time.time()
    unittest.main(verbosity=1, exit=False)
    print(f"{time.time() - t0:.1f} s")
