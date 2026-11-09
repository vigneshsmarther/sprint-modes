"""Smoke tests for the /autopixel driver (no model calls): python tools/test_autopixel.py"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import autopixel as ap  # noqa: E402

SKILL = REPO / ".claude" / "skills" / "autopixel" / "SKILL.md"

# user decision 2026-11-09: step -> (model text in the SKILL table, effort)
EXPECTED = {
    1: ("Sonnet 5.5", "medium"),
    2: ("Beam Free", "max"),
    3: ("Sonnet 5.5", "medium"),
    4: ("Sonnet 5.5", "high"),
    5: ("Opus 5.5", "high"),
    6: ("Haiku 5.5", "high"),
    7: ("Opus 5.5", "high"),
    8: ("Opus 5.5", "high"),
}

PLAN = """# B12a-2 — Item sheet and clear cart

## Goal
Static screens.

## Acceptance criteria
- AC-B12a-2.1: title `Butter chicken`.

## Tasks

### T1 — Item sheet
- Files: `customer_app/lib/features/takeaway/ui/item_sheet.dart`
- Test file: `customer_app/test/features/takeaway/item_sheet_test.dart`
- VERIFY: `flutter test --no-pub test/features/takeaway/item_sheet_test.dart`
- Commit: `B12a-2: item sheet (CA-10)`
- ACs: AC-B12a-2.1

### T2 — Goldens
- Files: `customer_app/test/screens/takeaway_sheet_golden_test.dart`, `customer_app/test/goldens/15b-item-sheet.png`
- Test file: `customer_app/test/screens/takeaway_sheet_golden_test.dart`
- VERIFY: `flutter test --no-pub --tags golden customer_app/test/screens/takeaway_sheet_golden_test.dart`
- Commit: `B12a-2: goldens (CA-10)`

## Do not build
- Status bar.
"""

PROGRESS = """# Progress
| Sprint | Title | Screens | Worker model | Status |
|---|---|---|---|---|
| [B11](../sprints/B11-x.md) | Profile | 27, 27b | DeepSeek | Closed |
| B12a-2 | Item sheet and clear-cart dialog | 15b, 15c | Pick at plan (demo 80%) | Planned |
| B12b | Cart | 16 | Pick at plan | Planned |
"""


def git(cwd, *a):
    subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)


class SkillTable(unittest.TestCase):
    def test_models_match_the_user_plan(self):
        rows = {}
        for line in SKILL.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\|\s*(\d)\s*\|([^|]*)\|([^|]*)\|", line)
            if m:
                rows[int(m.group(1))] = m.group(3)
        for step, (model, effort) in EXPECTED.items():
            self.assertIn(model, rows.get(step, ""), f"step {step}")
            self.assertIn(effort, rows[step].lower(), f"step {step}")

    def test_driver_constants_match(self):
        import pixel_review as pr
        import sprint_runner as sr
        self.assertEqual(ap.SPEC_MODEL, "opencode-go/beam-free#max")
        self.assertEqual(ap.PLAN_MODEL, "opencode-go/deepseek-v4.1-flash#high")
        self.assertEqual(sr.WORKERS[ap.BUILD_WORKER]["model"], "opencode-go/beam-free#max")
        self.assertEqual((pr.REVIEW_MODEL, pr.REVIEW_EFFORT), ("opus", "high"))
        self.assertEqual(pr.FIX_MODEL, "opencode-go/beam-free#max")
        self.assertEqual((ap.INSPECT_MODEL, ap.INSPECT_EFFORT), ("opus", "high"))


class TrackFixture(unittest.TestCase):
    """A fake track folder: a git repo with a progress file, design screens and lessons."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.track = self.tmp / "track"
        (self.track / "docs" / "plan").mkdir(parents=True)
        (self.track / "docs" / "sprints").mkdir(parents=True)
        (self.track / "docs" / "plan" / "progress-customer.md").write_text(PROGRESS, encoding="utf-8")
        for f in ("app-worker-lessons.md", "app-visual-lessons.md"):
            (self.track / "docs" / "sprints" / f).write_text("# lessons\n1. rule (B1).\n", encoding="utf-8")
        screens = self.track / "design" / "customer" / "screens"
        screens.mkdir(parents=True)
        for n in ("15-takeaway-menu", "15b-item-sheet", "15c-clear-cart", "16-cart"):
            (screens / f"{n}.html").write_text("<html></html>", encoding="utf-8")
        (self.track / "customer_app").mkdir()
        (self.track / "customer_app" / "pubspec.lock").write_text("lock 1\n", encoding="utf-8")
        git(self.track, "init", "-q", "-b", "track/customer-ui")
        git(self.track, "config", "user.email", "t@t")
        git(self.track, "config", "user.name", "t")
        git(self.track, "add", "-A")
        git(self.track, "commit", "-qm", "base")
        self.orig = dict(ap.TRACKS["B"])
        ap.TRACKS["B"]["folder"] = self.track

    def tearDown(self):
        ap.TRACKS["B"].clear()
        ap.TRACKS["B"].update(self.orig)

    def rd(self, sid="B12a-2"):
        return self.track / "review" / sid


class StepOne(TrackFixture):
    def test_preflight_asks_for_a_split_over_three_screens(self):
        p = self.track / "docs" / "plan" / "progress-customer.md"
        p.write_text(PROGRESS.replace("| 15b, 15c |", "| 15b, 15c, 15, 16 |"), encoding="utf-8")
        problems = ap.preflight("B12a-2")
        self.assertTrue(any("has 4 screens" in x and "split" in x for x in problems), problems)
        p.write_text(PROGRESS, encoding="utf-8")
        self.assertFalse(any("screens" in x for x in ap.preflight("B12a-2")))

    def test_brief_forbids_widening_a_tolerance(self):
        self.assertIn("never wider than the AC or spec value", Path(ap.__file__).read_text(encoding="utf-8"))

    def test_ids(self):
        self.assertEqual(ap.track_of("B12a-1")["app"], "customer_app")
        self.assertEqual(ap.track_of("C16")["app"], "restaurant_app")
        with self.assertRaises(ap.Stop):
            ap.track_of("A12")

    def test_next_sprint_and_screen_names(self):
        self.assertEqual(ap.next_sprint("B"), ("B12a-2", ["15b-item-sheet", "15c-clear-cart"]))

    def test_unknown_screen_stops(self):
        p = self.track / "docs" / "plan" / "progress-customer.md"
        p.write_text(PROGRESS.replace("15b, 15c", "15b, 99"), encoding="utf-8")
        with self.assertRaises(ap.Stop):
            ap.screens_of("B12a-2")


class PlanAndBuild(TrackFixture):
    def test_parse_plan(self):
        tasks = ap.parse_plan(PLAN)
        self.assertEqual([t["id"] for t in tasks], ["T1", "T2"])
        self.assertEqual(tasks[0]["commit"], "B12a-2: item sheet (CA-10)")
        self.assertNotIn("Do not build", tasks[1]["body"])  # a task stops at the next ## section
        self.assertIn("AC-B12a-2.1", ap.acceptance_criteria(PLAN))

    def test_build_writes_branch_sprint_file_briefs_and_runner_plan(self):
        (self.rd() / "spec").mkdir(parents=True)
        (self.rd() / "spec" / "15b-item-sheet.md").write_text("SPEC 15b\n", encoding="utf-8")
        (self.rd() / "plan.md").write_text(PLAN, encoding="utf-8")
        print(ap.build("B12a-2", run=False))
        branch = subprocess.run(["git", "branch", "--show-current"], cwd=self.track, capture_output=True, text=True).stdout
        self.assertEqual(branch.strip(), "sprint/B12a-2-item-sheet-clear-cart")
        sf = self.track / "docs" / "sprints" / "B12a-2-item-sheet-clear-cart.md"
        self.assertIn("## 1. Plan", sf.read_text(encoding="utf-8"))
        data = json.loads((self.rd() / "build" / "runner-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(data["worker"], "beam")
        self.assertEqual(data["tasks"][1]["verify"],
                         "flutter test --no-pub --tags golden test/screens/takeaway_sheet_golden_test.dart")
        self.assertIn("customer_app/lib/features/takeaway/**", data["tasks"][0]["allowed"])
        brief = (self.rd() / "build" / "T1.md").read_text(encoding="utf-8")
        self.assertIn("review/B12a-2/build/specs.md", brief)  # specs by path: short command line
        self.assertNotIn("SPEC 15b", brief)
        self.assertIn("the moment VERIFY passes", brief)  # B12b-1: commit before polishing
        self.assertIn("never in a feature test", brief)  # B12b-1: one golden writer per screen
        self.assertIn("never draw an icon by hand", brief)
        self.assertIn("SPEC 15b", (self.rd() / "build" / "specs.md").read_text(encoding="utf-8"))
        self.assertEqual(ap.golden_files("B12a-2"), ["test/screens/takeaway_sheet_golden_test.dart"])

    def test_after_build_check_fail_stops_the_build(self):
        (self.rd() / "spec").mkdir(parents=True)
        (self.rd() / "spec" / "15b-item-sheet.md").write_text("SPEC 15b\n", encoding="utf-8")
        (self.rd() / "plan.md").write_text(PLAN, encoding="utf-8")
        md = self.rd() / "build" / "B12a-2-runner.md"
        md.parent.mkdir(parents=True)
        test = self.track / "customer_app" / "test" / "features" / "takeaway" / "item_sheet_test.dart"
        test.parent.mkdir(parents=True)
        test.write_text("testWidgets('AC-B12a-2.1 title', ...);\n", encoding="utf-8")
        done = subprocess.CompletedProcess([], 0, "", "")
        for line, stops in (("- FAIL: `flutter test --no-pub test/features/cart`\n  x", True),
                            ("- pass: `flutter analyze`\n  ok", False)):
            md.write_text(f"# runner\n## After-build checks\n- pass: `dart format .`\n{line}\n", encoding="utf-8")
            with mock.patch.object(ap, "stream", return_value=done):
                if stops:
                    with self.assertRaises(ap.Stop) as cm:
                        ap.build("B12a-2")
                    self.assertEqual(str(cm.exception),
                                     "build: after-build check failed: flutter test --no-pub test/features/cart")
                else:
                    self.assertIn("build done", ap.build("B12a-2"))

    def test_worker_flag_is_logged_and_does_not_stop_the_build(self):
        (self.rd() / "spec").mkdir(parents=True)
        (self.rd() / "spec" / "15b-item-sheet.md").write_text("SPEC 15b\n", encoding="utf-8")
        (self.rd() / "plan.md").write_text(PLAN, encoding="utf-8")
        md = self.rd() / "build" / "B12a-2-runner.md"
        md.parent.mkdir(parents=True)
        test = self.track / "customer_app" / "test" / "features" / "takeaway" / "item_sheet_test.dart"
        test.parent.mkdir(parents=True)
        test.write_text("testWidgets('AC-B12a-2.1 title', ...);\n", encoding="utf-8")
        md.write_text("# runner\n\n## Worker reports\n### T1\nAll 9 tests pass. One AC could not be met as written: "
                      "AC-17.4 says seven slots start at x < 402; five do. The Plan's AC needs correcting.\n"
                      "### T2\nAll pass.\n### T3\nGolden written; ACs all pass.\n\n"
                      "## After-build checks\n- pass: `flutter analyze`\n", encoding="utf-8")
        with mock.patch.object(ap, "stream", return_value=subprocess.CompletedProcess([], 0, "", "")):
            self.assertIn("build done", ap.build("B12a-2"))
        text = md.read_text(encoding="utf-8")
        flags = re.findall(r"^- FLAG: (T\d+): (.*)$", text, re.M)
        self.assertEqual([k for k, _ in flags], ["T1"])
        self.assertIn("One AC could not be met as written", flags[0][1])
        self.assertIn("The Plan's AC needs correcting.", flags[0][1])
        self.assertTrue(text.split("## After-build checks")[1].rstrip().endswith("needs correcting."))
        self.assertIn(" build: flag T1\n", (self.rd() / "models.txt").read_text(encoding="utf-8"))

    def test_expand_acs(self):
        self.assertEqual(ap.expand_acs("AC-16C.1 to AC-16C.3, AC-16C.7"), ["AC-16C.1", "AC-16C.2", "AC-16C.3", "AC-16C.7"])
        self.assertEqual(ap.expand_acs("AC-B12a-2.1–AC-B12a-2.2"), ["AC-B12a-2.1", "AC-B12a-2.2"])
        self.assertEqual(ap.expand_acs("AC-16C.14 to .15"), ["AC-16C.14", "AC-16C.15"])
        self.assertEqual(ap.parse_plan(PLAN)[0]["test_file"], "customer_app/test/features/takeaway/item_sheet_test.dart")
        self.assertEqual(ap.parse_plan(PLAN)[1]["acs"], [])  # the golden task has no ACs line

    def test_ac_coverage_stops_the_build_for_an_untested_ac(self):
        (self.rd() / "spec").mkdir(parents=True)
        (self.rd() / "spec" / "15b-item-sheet.md").write_text("SPEC 15b\n", encoding="utf-8")
        (self.rd() / "plan.md").write_text(PLAN.replace("- ACs: AC-B12a-2.1", "- ACs: AC-16C.1 to AC-16C.3"),
                                           encoding="utf-8")
        md = self.rd() / "build" / "B12a-2-runner.md"
        md.parent.mkdir(parents=True)
        test = self.track / "customer_app" / "test" / "features" / "takeaway" / "item_sheet_test.dart"
        test.parent.mkdir(parents=True)
        done = subprocess.CompletedProcess([], 0, "", "")
        for named, missing in (("AC-16C.1 AC-16C.10", "AC-16C.2, AC-16C.3"), ("AC-16C.1 AC-16C.2 AC-16C.3", None)):
            test.write_text(f"// {named}\n", encoding="utf-8")
            md.write_text("# runner\n## After-build checks\n- pass: `flutter analyze`\n", encoding="utf-8")
            with mock.patch.object(ap, "stream", return_value=done):
                if missing:
                    with self.assertRaises(ap.Stop) as cm:
                        ap.build("B12a-2")
                    self.assertTrue(str(cm.exception).startswith("ac coverage: T1"), str(cm.exception))
                    self.assertIn(f"- FAIL: ac coverage T1: {missing}\n", md.read_text(encoding="utf-8"))
                else:
                    self.assertIn("build done", ap.build("B12a-2"))
        with mock.patch.object(ap, "build", side_effect=ap.Stop("ac coverage: T1")), \
                mock.patch.object(ap, "sprint_branch", return_value="sprint/B12a-2-x"), \
                mock.patch.object(ap, "say"), self.assertRaises(ap.Stop) as cm:
            ap.run("B12a-2", "build", drafting=False)
        self.assertTrue(str(cm.exception).endswith("run B12a-2 --from build"), str(cm.exception))

    def test_plan_icon_not_in_the_design_stops_but_a_missing_svg_does_not(self):
        self.rd().mkdir(parents=True)
        out = self.rd() / "plan.md"
        out.write_text(PLAN.replace("title `Butter chicken`", "minus icon `one-less-butter-chicken`"), encoding="utf-8")
        icons_md = self.track / "design" / "customer" / "ICONS.md"
        icons_md.write_text("add-address <svg/>\n", encoding="utf-8")
        with self.assertRaises(ap.Stop) as cm:  # the plan names an icon the design does not have
            ap.plan("B12a-2", ["15b-item-sheet"])
        self.assertIn("plan: icon not in the design: one-less-butter-chicken", str(cm.exception))
        # In ICONS.md but no SVG yet: no stop; the worker adds the SVG from ICONS.md (brief rule)
        icons_md.write_text("one-less-butter-chicken <svg/>\n", encoding="utf-8")
        self.assertIn("draft reused (2 tasks)", ap.plan("B12a-2", ["15b-item-sheet"]))

    def test_plan_prompt_asks_for_parent_overrides_and_icon_names(self):
        prompt = ap.plan_prompt("B12a-2", ["15b-item-sheet"], ap.track_of("B12a-2"), "out.md")
        self.assertIn("parent-scoped override", prompt)
        self.assertIn("<use href>", prompt)
        self.assertIn("`customer_app/test/goldens/<NN-name>.png`", prompt)  # B12b-2
        self.assertIn("Open items as a Track A request", prompt)
        self.assertIn("names everything its `ACs:` line covers", prompt)  # B12b-3

    def test_golden_task_must_name_each_screen_png(self):
        self.rd().mkdir(parents=True)
        out = self.rd() / "plan.md"
        out.write_text(PLAN.replace(", `customer_app/test/goldens/15b-item-sheet.png`", ""), encoding="utf-8")
        with self.assertRaises(ap.Stop) as cm:
            ap.plan_problems(out, "customer_app", ["15b-item-sheet"])
        self.assertIn("do not name customer_app/test/goldens/15b-item-sheet.png", str(cm.exception))
        out.write_text(PLAN, encoding="utf-8")
        self.assertEqual(len(ap.plan_problems(out, "customer_app", ["15b-item-sheet"])), 2)

    def test_spec_logs_each_try_and_a_reused_draft(self):
        out = self.rd() / "spec" / "15b-item-sheet.md"
        calls = []

        def fake(sid, step, *a):
            calls.append(step)
            ap.record(sid, step, "beam")
            if len(calls) == 2:
                out.write_text("x" * 300, encoding="utf-8")
            return {}, False
        with mock.patch.object(ap, "opencode_call", side_effect=fake):
            ap.spec("B12a-2", ["15b-item-sheet"])
        self.assertEqual(calls, ["spec 15b-item-sheet try 1", "spec 15b-item-sheet try 2 (no spec file after try 1)"])
        with mock.patch.object(ap, "opencode_call") as call:
            ap.spec("B12a-2", ["15b-item-sheet"])
            call.assert_not_called()
        self.assertIn("spec 15b-item-sheet: reused draft", (self.rd() / "models.txt").read_text(encoding="utf-8"))

    def test_suite_excerpt_names_failing_tests_first(self):
        import pixel_review as pr
        name = "test/features/takeaway/takeaway_item_sheet_test.dart: ... split primary button fills the row"
        log = ("FAIL exit 1\n" + "Warning: A call to tap() would not hit test on the specified widget.\n"
               "#0 WidgetController._getElementPoint (package:flutter_test/src/controller.dart:2010:25)\n" * 60
               + f"07:11 +1433 -1: {name} [E]\n" + "Some tests failed.\n")
        out = pr.suite_excerpt(log)
        self.assertEqual(out[:2], ["Failing tests:", f"- {name}"])
        tail = out[out.index("```") + 1]
        self.assertIn(tail.splitlines()[0], log.splitlines())  # cut at a line start, not mid-line
        self.assertLessEqual(len(tail), 2500)

    def test_plan_without_golden_task_stops(self):
        out = self.rd() / "plan.md"

        def fake_claude(*a, **k):
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(PLAN.split("### T2")[0] + "x" * 600, encoding="utf-8")
            return {}, False
        with mock.patch.object(ap, "opencode_call", side_effect=fake_claude):
            with self.assertRaises(ap.Stop):
                ap.plan("B12a-2", ["15b-item-sheet"])


class GateAndClose(TrackFixture):
    SUMMARY = "| Screen | Verdict | Fix rounds |\n|---|---|---|\n| 15b-item-sheet | {v} | 1 |\n"

    def test_gate(self):
        self.rd().mkdir(parents=True)
        s = self.rd() / "review-summary.md"
        s.write_text(self.SUMMARY.format(v="FAIL"), encoding="utf-8")
        self.assertIn("15b-item-sheet FAIL", ap.gate("B12a-2"))
        s.write_text(self.SUMMARY.format(v="PASS"), encoding="utf-8")
        self.assertEqual(ap.gate("B12a-2"), [])
        s.write_text(self.SUMMARY.format(v="PASS") + "\nFull test suite after the fixes: FAIL\n", encoding="utf-8")
        self.assertTrue(ap.gate("B12a-2"))
        (self.rd() / "baseline-ok.txt").write_text("x\n", encoding="utf-8")
        self.assertEqual(ap.gate("B12a-2"), [])

    def test_close_fills_sprint_file_progress_ratings_and_merges(self):
        (self.rd() / "spec").mkdir(parents=True)
        (self.rd() / "spec" / "15b-item-sheet.md").write_text("SPEC\n", encoding="utf-8")
        (self.rd() / "plan.md").write_text(PLAN, encoding="utf-8")
        ap.build("B12a-2", run=False)
        (self.rd() / "review-summary.md").write_text(self.SUMMARY.format(v="PASS"), encoding="utf-8")
        (self.rd() / "inspect.md").write_text("Driver: 7/10 — gate path\nBuilder: 8/10 — none\n", encoding="utf-8")
        (self.track / "customer_app" / "pubspec.lock").write_text("lock 2\n", encoding="utf-8")  # a tool rewrite
        (self.rd() / "build" / "B12a-2-runner.md").write_text(
            "# runner\n## After-build checks\n- FLAG: T1: The Plan's AC needs correcting.\n", encoding="utf-8")
        print(ap.close("B12a-2"))
        run = lambda *a: subprocess.run(["git", *a], cwd=self.track, capture_output=True, text=True).stdout
        self.assertEqual(run("branch", "--show-current").strip(), "track/customer-ui")
        self.assertIn("Merge sprint/B12a-2-item-sheet-clear-cart", run("log", "-1", "--format=%s"))
        self.assertEqual((self.track / "customer_app" / "pubspec.lock").read_text(encoding="utf-8"), "lock 1\n")
        sf = (self.track / "docs" / "sprints" / "B12a-2-item-sheet-clear-cart.md").read_text(encoding="utf-8")
        self.assertIn("**Status:** Closed", sf)
        self.assertIn("Driver 7/10", sf)
        self.assertIn("Driver repair (Opus): not run", sf)
        self.assertIn("## 5. Closure (Orchestrator)\n", sf)
        self.assertIn("- FLAG: T1: The Plan's AC needs correcting.\n", sf.split("## 5. Closure")[1])  # B12c-1
        progress = (self.track / "docs" / "plan" / "progress-customer.md").read_text(encoding="utf-8")
        self.assertIn("| [B12a-2](../sprints/B12a-2-item-sheet-clear-cart.md) |", progress)
        self.assertIn("| Beam Free max (autopixel) | Closed |", progress)
        self.assertIn("| B12a-2 | 8 | 7 |", (self.track / "docs" / "sprints" / "autopixel-ratings.md").read_text(encoding="utf-8"))
        self.assertEqual(ap.next_sprint("B")[0], "B12b")

    def test_close_refuses_on_gate_fail(self):
        self.rd().mkdir(parents=True)
        (self.rd() / "review-summary.md").write_text(self.SUMMARY.format(v="FAIL"), encoding="utf-8")
        with self.assertRaises(ap.Stop):
            ap.close("B12a-2")


INSPECT = """Driver: 5/10 — x
Builder: 6/10 — y

## Driver fixes
1. `tools/autopixel.py`: change A.
2. `tools/sprint_runner.py`: change B.
"""


class Repair(TrackFixture):
    """Opus applies the inspector's driver fixes in a worktree of main; the driver keeps only safe, tested ones."""

    def setUp(self):
        super().setUp()
        self.main = self.tmp / "main"
        (self.main / "tools").mkdir(parents=True)
        (self.main / "tools" / "autopixel.py").write_text("x = 1\n", encoding="utf-8")
        (self.main / "tools" / "sprint_runner.py").write_text("y = 1\n", encoding="utf-8")
        (self.main / ".gitignore").write_text("/review/\n", encoding="utf-8")
        git(self.main, "init", "-q", "-b", "main")
        git(self.main, "config", "user.email", "t@t")
        git(self.main, "config", "user.name", "t")
        git(self.main, "add", "-A")
        git(self.main, "commit", "-qm", "base")
        self.rd().mkdir(parents=True)
        (self.rd() / "inspect.md").write_text(INSPECT, encoding="utf-8")
        self.patches = [mock.patch.object(ap, "REPO", self.main),
                        mock.patch.object(ap, "REPAIR_TESTS", [[sys.executable, "-c", "pass"]])]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        super().tearDown()

    def fake(self, path, text):
        def call(sprint_id, step, prompt, cwd, *a):
            self.assertTrue((Path(cwd) / "review" / sprint_id / "inspect.md").exists())
            (Path(cwd) / path).write_text(text, encoding="utf-8")
            return {"result": "APPLIED 1: change A\nSKIPPED 2: shared file"}, False
        return mock.patch.object(ap, "claude_call", side_effect=call)

    def log(self, *a):
        return subprocess.run(["git", *a], cwd=self.main, capture_output=True, text=True).stdout

    def test_driver_fixes_parse(self):
        self.assertEqual(len(ap.driver_fixes(INSPECT)), 2)
        self.assertEqual(ap.driver_fixes("## Driver fixes\n- none\n"), [])

    def test_skill_md_new_is_installed_by_the_driver(self):
        skill = self.main / ".claude" / "skills" / "autopixel" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: autopixel\n---\nold\n", encoding="utf-8")
        git(self.main, "add", "-A")
        git(self.main, "commit", "-qm", "skill")
        new = "---\nname: autopixel\n---\n" + "new line with enough text to pass the size floor\n" * 30

        def call(sprint_id, step, prompt, cwd, *a):
            self.assertIn("SKILL.md.new", prompt)
            (Path(cwd) / "review" / sprint_id / "SKILL.md.new").write_text(new, encoding="utf-8")
            return {"result": "APPLIED 1"}, False
        with mock.patch.object(ap, "claude_call", side_effect=call):
            msg = ap.repair("B12a-2")
        self.assertIn("merged", msg)
        self.assertEqual(skill.read_text(encoding="utf-8"), new)

    def test_good_fix_merges_into_main(self):
        with self.fake("tools/autopixel.py", "x = 2\n"):
            msg = ap.repair("B12a-2")
        self.assertIn("merged autopixel/driver-B12a-2 into main", msg)
        self.assertEqual((self.main / "tools" / "autopixel.py").read_text(encoding="utf-8"), "x = 2\n")
        self.assertIn("Merge autopixel/driver-B12a-2", self.log("log", "-1", "--format=%s"))
        self.assertEqual(self.log("branch", "--list", "autopixel/*").strip(), "")
        self.assertEqual(self.log("worktree", "list").count("\n"), 1)
        self.assertIn("SKIPPED 2", (self.rd() / "driver-fix.md").read_text(encoding="utf-8"))

    def test_shared_file_change_is_rejected(self):
        with self.fake("tools/sprint_runner.py", "y = 2\n"):
            msg = ap.repair("B12a-2")
        self.assertIn("rejected, changed files outside the driver: tools/sprint_runner.py", msg)
        self.assertEqual((self.main / "tools" / "sprint_runner.py").read_text(encoding="utf-8"), "y = 1\n")
        self.assertEqual(self.log("branch", "--list", "autopixel/*").strip(), "")

    def test_failing_tests_reject_the_fix(self):
        with mock.patch.object(ap, "REPAIR_TESTS", [[sys.executable, "-c", "raise SystemExit(1)"]]), \
                self.fake("tools/autopixel.py", "x = 2\n"):
            msg = ap.repair("B12a-2")
        self.assertIn("rejected, tests fail", msg)
        self.assertEqual((self.main / "tools" / "autopixel.py").read_text(encoding="utf-8"), "x = 1\n")

    def test_main_busy_keeps_the_branch(self):
        git(self.main, "checkout", "-q", "-b", "sprint/S99-x")
        with self.fake("tools/autopixel.py", "x = 2\n"):
            msg = ap.repair("B12a-2")
        self.assertIn("committed on autopixel/driver-B12a-2, not merged", msg)
        self.assertIn("autopixel/driver-B12a-2", self.log("branch", "--list", "autopixel/*"))

    def test_no_fixes_no_call(self):
        (self.rd() / "inspect.md").write_text("## Driver fixes\n- none\n", encoding="utf-8")
        with mock.patch.object(ap, "claude_call") as call:
            self.assertEqual(ap.repair("B12a-2"), "repair: no driver fixes")
            call.assert_not_called()


class RunLines(TrackFixture):
    def test_each_step_line_names_sprint_step_and_model(self):
        import contextlib
        import io
        names = ("sync", "spec", "plan", "build", "check", "inspect", "repair", "close")
        patches = [mock.patch.object(ap, n, return_value=f"{n} ok") for n in names] + [
            mock.patch.object(ap, "preflight", return_value=[]), mock.patch.object(ap, "gate", return_value=[])]
        self.rd().mkdir(parents=True)
        (self.rd() / "review-summary.md").write_text("all PASS\n", encoding="utf-8")
        out = io.StringIO()
        with contextlib.ExitStack() as st, contextlib.redirect_stdout(out):
            for p in patches:
                st.enter_context(p)
            ap.run("B12a-2")
        text = out.getvalue()
        self.assertRegex(text, r"\d\d:\d\d B12a-2 spec \| Beam Free max \(OpenCode\) \.\.\.")
        self.assertRegex(text, r"\d\d:\d\d B12a-2 build \| Beam Free max \(OpenCode\)")
        self.assertRegex(text, r"B12a-2 plan \| \d+ min \| plan ok")
        self.assertIn("B12a-2 repair | Opus 5.5 high (claude) ...", text)
        self.assertIn("B12a-2 gate | Opus verdicts | PASS", text)

    def test_from_baseline_resumes_without_earlier_steps(self):
        import contextlib
        import io
        self.rd().mkdir(parents=True)
        (self.rd() / "review-summary.md").write_text("Full test suite after the fixes: FAIL\n", encoding="utf-8")
        git(self.track, "branch", "sprint/B12a-2-x")
        early = ("sync", "spec", "plan", "build", "check")
        later = ("baseline", "inspect", "repair", "close")
        mocks = {n: mock.patch.object(ap, n, return_value=f"{n} ok") for n in early + later}
        with contextlib.ExitStack() as st, contextlib.redirect_stdout(io.StringIO()):
            got = {n: st.enter_context(p) for n, p in mocks.items()}
            st.enter_context(mock.patch.object(ap, "gate", return_value=[]))
            ap.run("B12a-2", "baseline")
        for n in early:
            got[n].assert_not_called()
        for n in later:
            got[n].assert_called_once()

    def test_stop_names_the_step_to_resume(self):
        import contextlib
        import io
        self.rd().mkdir(parents=True)
        (self.rd() / "review-summary.md").write_text("Full test suite after the fixes: FAIL\n", encoding="utf-8")
        git(self.track, "branch", "sprint/B12a-2-x")
        with mock.patch.object(ap, "baseline", side_effect=ap.Stop("1 test(s) fail only on the sprint head")), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ap.Stop) as cm:
            ap.run("B12a-2", "baseline")
        self.assertIn("run B12a-2 --from baseline", str(cm.exception))

    def test_screen_fail_names_recheck_then_resume(self):
        import contextlib
        import io
        self.rd().mkdir(parents=True)
        (self.rd() / "review-summary.md").write_text("| 16-cart | FAIL | 1 |\n", encoding="utf-8")
        git(self.track, "branch", "sprint/B12a-2-x")
        with mock.patch.object(ap, "check", return_value="check: some screens still FAIL"), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ap.Stop) as cm:
            ap.run("B12a-2", "check", drafting=False)
        msg = str(cm.exception)
        self.assertIn("python tools/autopixel.py recheck B12a-2", msg)
        self.assertIn("run B12a-2 --from baseline", msg)

    def test_recheck_runs_pixel_review_without_a_fixer(self):
        with mock.patch.object(ap, "check", return_value="ok") as chk:
            ap.recheck("B12a-2")
        chk.assert_called_once_with("B12a-2", recheck=True)

    def test_recheck_logs_each_screen_in_models_txt(self):
        self.rd().mkdir(parents=True)
        (self.rd() / "plan.md").write_text(PLAN, encoding="utf-8")
        res = subprocess.CompletedProcess([], 0, "recheck: 16-cart PASS\n", "")
        with mock.patch.object(ap, "stream", return_value=res) as st, \
                mock.patch.object(ap.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")):
            ap.check("B12a-2", recheck=True)
        self.assertIn("--recheck", st.call_args[0][2])
        last = (self.rd() / "models.txt").read_text(encoding="utf-8").splitlines()[-1]
        self.assertTrue(last.endswith("check: recheck: 16-cart PASS"), last)

    def test_check_logs_each_reviewer_and_fixer_model(self):
        d = self.rd()
        d.mkdir(parents=True)
        (d / "17-checkout-review-r0.txt").write_text(
            "=== 17-checkout\nVERDICT: FAIL\n[reviewer claude-opus-5-5: 3.1 min, 9 turns]\n", encoding="utf-8")
        (d / "17-checkout-fix.txt").write_text(
            "Fixed the gap.\n[fixer 17-checkout haiku high (claude2) claude-haiku-5-5: 1.2 min, 7 turns]\n", encoding="utf-8")
        (d / "17-checkout-review-r1.txt").write_text(
            "=== 17-checkout\nVERDICT: PASS\n[reviewer claude-opus-5-5 (claude): 2.0 min, 5 turns]\n", encoding="utf-8")
        (d / "16-cart-review-r0.txt").write_text("VERDICT: PASS\nREASON: images match.\n", encoding="utf-8")  # no call
        self.assertEqual(ap.review_model_calls(d), [
            ("check", "round 0 reviewer 17-checkout -> claude-opus-5-5"),
            ("fix", "17-checkout haiku high (claude2) -> claude-haiku-5-5"),
            ("check", "round 1 reviewer 17-checkout -> claude-opus-5-5")])
        self.assertEqual(ap.review_model_calls(d, since=datetime.now().timestamp() + 60), [])  # older runs' files
        (d / "plan.md").write_text(PLAN, encoding="utf-8")
        res = subprocess.CompletedProcess([], 0, "round 0: 17-checkout FAIL\n", "")
        with mock.patch.object(ap, "stream", return_value=res), mock.patch.object(ap, "review_model_calls",
                                                                                  return_value=[("fix", "x -> m")]), \
                mock.patch.object(ap.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")):
            ap.check("B12a-2")
        self.assertTrue((d / "models.txt").read_text(encoding="utf-8").endswith(" fix: x -> m\n"))

    def test_stop_before_the_build_resumes_with_a_plain_run(self):
        import contextlib
        import io
        with mock.patch.object(ap, "sync", return_value="ok"), mock.patch.object(ap, "preflight", return_value=[]), \
                mock.patch.object(ap, "spec", return_value="ok"), \
                mock.patch.object(ap, "plan", side_effect=ap.Stop("plan: missing icon asset: x")), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ap.Stop) as cm:
            ap.run("B12a-2", drafting=False)
        self.assertTrue(str(cm.exception).endswith("python tools/autopixel.py run B12a-2"), str(cm.exception))

    def test_plan_is_reused_once_the_sprint_branch_exists(self):
        self.rd().mkdir(parents=True)
        (self.rd() / "plan.md").write_text(PLAN, encoding="utf-8")
        git(self.track, "branch", "sprint/B12a-2-x")
        with mock.patch.object(ap, "opencode_call") as call:
            self.assertIn("reused", ap.plan("B12a-2", ["15b-item-sheet"]))
            call.assert_not_called()

    def test_stream_echoes_task_lines_only(self):
        import contextlib
        import io
        code = "print('T1 started (try 1, worker muse)'); print('noise'); print('T1 done (try 1): PASS'); raise SystemExit(2)"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            res = ap.stream("B12a-2", "build", [sys.executable, "-c", code], self.track, ap.RUNNER_LINES)
        self.assertEqual(res.returncode, 2)
        self.assertIn("noise", res.stdout)
        self.assertRegex(out.getvalue(), r"\d\d:\d\d B12a-2 build \| T1 started \(try 1, worker muse\)")
        self.assertIn("B12a-2 build | T1 done (try 1): PASS", out.getvalue())
        self.assertNotIn("noise", out.getvalue())


class Draft(TrackFixture):
    def test_following_skips_the_running_sprint(self):
        self.assertEqual(ap.following("B12a-2"), "B12b")
        self.assertIsNone(ap.following("B12b"))

    def test_draft_writes_next_specs_and_plan_once(self):
        with mock.patch.object(ap, "spec") as spec, mock.patch.object(ap, "plan") as plan:
            self.assertIn("B12b specs and plan ready (16-cart)", ap.draft("B12a-2"))
            spec.assert_called_once_with("B12b", ["16-cart"])
            plan.assert_called_once_with("B12b", ["16-cart"])
        (self.rd("B12b") / "plan.md").write_text(PLAN, encoding="utf-8")
        with mock.patch.object(ap, "spec") as spec:
            self.assertIn("has a plan already", ap.draft("B12a-2"))
            spec.assert_not_called()

    def test_draft_failure_does_not_raise(self):
        with mock.patch.object(ap, "spec", side_effect=ap.Stop("no spec")):
            self.assertIn("not drafted", ap.draft("B12a-2"))

    def test_plan_reuses_a_valid_draft_and_replans_a_bad_one(self):
        self.rd().mkdir(parents=True)
        (self.rd() / "plan.md").write_text(PLAN, encoding="utf-8")
        with mock.patch.object(ap, "opencode_call") as call:
            self.assertIn("draft reused (2 tasks)", ap.plan("B12a-2", ["15b-item-sheet"]))
            call.assert_not_called()
        (self.rd() / "plan.md").write_text(PLAN.split("### T2")[0], encoding="utf-8")  # no golden task

        def replan(*a, **k):
            (self.rd() / "plan.md").write_text(PLAN, encoding="utf-8")
            return {}, False
        with mock.patch.object(ap, "opencode_call", side_effect=replan) as call:
            self.assertEqual(ap.plan("B12a-2", ["15b-item-sheet"]), "plan: 2 tasks")
            call.assert_called_once()
        models = (self.rd() / "models.txt").read_text(encoding="utf-8")
        self.assertIn(" plan: draft reused\n", models)  # B12b-3
        self.assertIn(" plan: draft rejected: plan: the last task is not the golden-test task\n", models)

    def test_draft_with_four_tasks_logs_the_rejected_rule(self):
        self.rd().mkdir(parents=True)
        four = PLAN.replace("### T2", "### T2 — a\n\n### T3 — b\n\n### T4")
        (self.rd() / "plan.md").write_text(four, encoding="utf-8")
        with mock.patch.object(ap, "opencode_call", side_effect=ap.Stop("stop here")):
            with self.assertRaises(ap.Stop):
                ap.plan("B12a-2", ["15b-item-sheet"])
        self.assertIn("plan: draft rejected: plan has 4 tasks: need 1 to 3",
                      (self.rd() / "models.txt").read_text(encoding="utf-8"))

    def test_draft_thread_tags_its_model_calls(self):
        def fake(sid, screens):
            ap.record(sid, "plan", "claude sonnet medium")
        with mock.patch.object(ap, "spec"), mock.patch.object(ap, "plan", side_effect=fake):
            ap.draft("B12a-2")
        ap.record("B12b", "plan", "claude sonnet medium")  # the run itself: no tag
        lines = (self.rd("B12b") / "models.txt").read_text(encoding="utf-8").splitlines()
        self.assertTrue(lines[0].endswith(" plan (draft): claude sonnet medium"), lines[0])
        self.assertTrue(lines[1].endswith(" plan: claude sonnet medium"), lines[1])

    def test_run_drafts_in_the_background_unless_disabled(self):
        import contextlib
        import io
        names = ("sync", "spec", "plan", "build", "check", "inspect", "repair", "close")
        self.rd().mkdir(parents=True)
        (self.rd() / "review-summary.md").write_text("all PASS\n", encoding="utf-8")
        for drafting, calls in ((True, 1), (False, 0)):
            out = io.StringIO()
            with contextlib.ExitStack() as st, contextlib.redirect_stdout(out):
                for n in names:
                    st.enter_context(mock.patch.object(ap, n, return_value=f"{n} ok"))
                st.enter_context(mock.patch.object(ap, "preflight", return_value=[]))
                st.enter_context(mock.patch.object(ap, "gate", return_value=[]))
                d = st.enter_context(mock.patch.object(ap, "draft", return_value="draft: B12b specs and plan ready"))
                ap.run("B12a-2", drafting=drafting)
            self.assertEqual(d.call_count, calls)
            if drafting:
                self.assertIn("B12a-2 draft next | draft: B12b specs and plan ready", out.getvalue())


class PixelReview(unittest.TestCase):
    """pixel_review.py with the reviewer, fixer, shots and git stubbed."""

    def setUp(self):
        import pixel_review as pr
        self.pr = pr
        self.tmp = Path(tempfile.mkdtemp())
        self.out = self.tmp / "review" / "B12b-1"
        self.out.mkdir(parents=True)

    def test_recheck_writes_the_next_round_file_and_keeps_fix_rounds(self):
        import io
        pr, out = self.pr, self.out
        (out / "16-cart-report.txt").write_text("report\n", encoding="utf-8")
        (out / "16-cart-review-r0.txt").write_text("FAIL A\n", encoding="utf-8")
        (out / "16-cart-review-r1.txt").write_text("FAIL B\n", encoding="utf-8")
        (out / "first-pass.txt").write_text("1/1\n", encoding="utf-8")
        (out / "review-summary.md").write_text("| Screen | Verdict | Fix rounds |\n|---|---|---|\n| 16-cart | FAIL | 1 |\n",
                                               encoding="utf-8")

        def review(o, sprint, names):
            (o / "16-cart-review.txt").write_text("=== 16-cart\nVERDICT: PASS\n", encoding="utf-8")
            return {"16-cart": "PASS"}
        stdout = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        argv = ["pixel_review.py", "B12b-1", "test/screens/cart_golden_test.dart", "--recheck"]
        with mock.patch.object(pr, "ROOT", self.tmp), mock.patch.object(pr, "review_all", side_effect=review), \
                mock.patch.object(pr, "fix") as fix, mock.patch.object(pr, "git", return_value="abc"), \
                mock.patch.object(pr.review_shots, "set_track"), \
                mock.patch.object(pr.review_shots, "golden_names", return_value=["16-cart"]), \
                mock.patch.object(pr.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")), \
                mock.patch.object(sys, "argv", argv), mock.patch.object(sys, "stdout", stdout), \
                self.assertRaises(SystemExit) as cm:
            pr.main()
        stdout.flush()
        self.assertEqual(cm.exception.code, 0)
        fix.assert_not_called()
        self.assertIn("recheck: 16-cart PASS", stdout.buffer.getvalue().decode("utf-8"))
        self.assertIn("VERDICT: PASS", (out / "16-cart-review-r2.txt").read_text(encoding="utf-8"))
        self.assertEqual((out / "16-cart-review-r0.txt").read_text(encoding="utf-8"), "FAIL A\n")
        self.assertEqual((out / "16-cart-review-r1.txt").read_text(encoding="utf-8"), "FAIL B\n")
        self.assertIn("| 16-cart | PASS | 1 + recheck |", (out / "review-summary.md").read_text(encoding="utf-8"))
        self.assertIn("\nModel use:\n", (out / "review-summary.md").read_text(encoding="utf-8"))  # B12c-1
        self.assertNotIn("Main Claude account", (out / "review-summary.md").read_text(encoding="utf-8"))

    def test_usage_line_names_the_account(self):
        reply = json.dumps({"result": "ok", "modelUsage": {"claude-opus-5-5": {}}, "duration_ms": 60000, "num_turns": 3})
        done = subprocess.CompletedProcess([], 0, reply, "")
        with mock.patch.object(self.pr.subprocess, "run", return_value=done), mock.patch.object(self.pr, "USAGE", []) as u:
            self.pr.claude_run("p", self.out / "r.log", "opus", "high", [], 1, "reviewer")
            self.pr.claude_run("p", self.out / "f.log", "haiku", "high", [], 1, "fixer 16-cart haiku high (claude2)",
                               account="C:/claude2")
        self.assertTrue(u[0].startswith("reviewer claude-opus-5-5 (claude): 1.0 min"), u[0])
        self.assertTrue(u[1].startswith("fixer 16-cart haiku high (claude2) claude-opus-5-5: "), u[1])

    def test_fixer_prompt_forbids_loosened_tests_and_drawn_icons(self):
        import sprint_runner as sr
        with mock.patch.object(sr, "run_opencode", return_value=("", "", False)) as run, \
                mock.patch.object(self.pr, "sprint_files", return_value=[]), \
                mock.patch.object(self.pr, "test_file_of", return_value="test/screens/cart_golden_test.dart"):
            self.pr.fix(self.out, "B12b-1", "16-cart", [], note="USER NOTE: x")
        args = run.call_args[0][0]
        prompt = args[-1]
        self.assertIn("opencode-go/beam-free#max", args)  # 2026-11-10: Beam Free max fixer in OpenCode
        self.assertIn("Never change or loosen a test expectation to fit your layout", prompt)
        self.assertIn("say so and commit nothing", prompt)
        self.assertIn("never draw an icon by hand", prompt)


class DeepAIBridge(unittest.TestCase):
    def test_no_deepai_model_no_check(self):
        with mock.patch("urllib.request.urlopen") as op:
            self.assertEqual(ap.deepai_problems(["opencode-go/beam-free#max"]), [])
            op.assert_not_called()

    def test_bridge_down_is_a_preflight_problem(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("refused")):
            problems = ap.deepai_problems(["deepai/gpt-6-luna#high"])
        self.assertEqual(len(problems), 1)
        self.assertIn("deepai_bridge.py", problems[0])

    def test_bridge_healthy_passes(self):
        resp = mock.MagicMock()
        resp.__enter__.return_value.read.return_value = b'{"healthy": true}'
        with mock.patch("urllib.request.urlopen", return_value=resp):
            self.assertEqual(ap.deepai_problems(["deepai/gpt-6-luna#high"]), [])


class OpenCodeFolder(unittest.TestCase):
    def test_session_folder_is_the_track_not_the_shell_pwd(self):
        sr = ap.runner()
        with tempfile.TemporaryDirectory() as d, mock.patch.dict("os.environ", {"PWD": "D:/tablebooking"}), \
                mock.patch.object(sr.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run, \
                mock.patch.object(sr, "REPO", Path(d)):
            sr.run_opencode(["x"], Path(d) / "x.log")
        self.assertEqual(run.call_args.kwargs["cwd"], Path(d))
        self.assertEqual(run.call_args.kwargs["env"]["PWD"], d)


class OpenCodeWaits(unittest.TestCase):
    def test_opencode_call_waits_for_idle_and_logs_the_reported_model(self):
        sr = ap.runner()
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(sr, "run_opencode", return_value=("ses_1", "", False)) as run, \
                mock.patch.object(sr, "wait_idle", return_value=({"messages": []}, "done")) as wait, \
                mock.patch.object(sr, "summarise", return_value={"models": ["opencode-go/beam-free"], "variant": "max"}), \
                mock.patch.object(ap, "record") as rec:
            ap.opencode_call("B12a-2", "spec x", ap.SPEC_MODEL, "p", d, Path(d) / "x.log", 1)
            run.assert_called_once()
            wait.assert_called_once_with("ses_1")
            self.assertIn("beam-free", rec.call_args[0][2])
            self.assertIn("variant max", rec.call_args[0][2])


if __name__ == "__main__":
    unittest.main(verbosity=1)
