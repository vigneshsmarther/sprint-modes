"""Finish a visual-review fix: format, analyze, refresh the screen's golden, commit. Run by the Sonnet fixer.

Usage (from the repo root): python tools/fix_finish.py <sprint> <screen> <golden test file> <changed files ...>
    e.g. python tools/fix_finish.py B8 10-booking test/screens/booking_test.dart customer_app/lib/x.dart

The changed files are repo-relative. The test file is relative to the app folder (picked from the sprint id).
Steps, stopping at the first failure: dart format the changed .dart files; flutter analyze (no issues);
flutter test --update-goldens <test file>; when a changed file is a shared widget, also its own tests and gallery
goldens under test/shared/; every other test that imports a changed lib file (B12a-2); git add the changed files and that file's goldens by name;
git commit "<sprint>: fix <screen> (visual review)". The fixer gets only this command (B7e: its own
PowerShell and piped Bash calls were denied, and it skipped format, analyze and the commit).
Exit 0 = committed, 1 = a step failed (its output is printed; fix it and run again).
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import review_shots  # noqa: E402


def run(cmd, cwd, label):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       shell=isinstance(cmd, str))
    if r.returncode:
        print(f"FAILED: {label}\n{(r.stdout + r.stderr)[-3000:]}")
        sys.exit(1)
    print(f"ok: {label}")
    return r.stdout


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) < 5:
        sys.exit(__doc__)
    sprint, screen, test, files = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
    review_shots.set_track(sprint)
    app = review_shots.APP
    missing = [f for f in files if not (ROOT / f).exists()]
    if missing:
        print(f"FAILED: not found (give repo-relative paths): {', '.join(missing)}")
        sys.exit(1)
    dart = [str((ROOT / f).relative_to(app)) for f in files if f.endswith(".dart") and (ROOT / f).is_relative_to(app)]
    if dart:
        run(subprocess.list2cmdline(["dart", "format", *dart]), app, "dart format")  # str: dart.bat needs a shell
    run("flutter analyze", app, "flutter analyze")
    run(f"flutter test --no-pub --update-goldens {test}", app, f"flutter test --update-goldens {test}")
    # A shared widget fix also runs that widget's own tests and gallery goldens (C8: a fix broke the chip tests and
    # the suite re-runs cost 11 min); a red test prints FAILED so the fixer repairs it in the same round.
    shared = [str((ROOT / f).relative_to(app / "lib")).replace("\\", "/") for f in files
              if (ROOT / f).is_relative_to(app / "lib" / "shared")]
    widget_tests = sorted({str(t.relative_to(app)).replace("\\", "/") for t in (app / "test" / "shared").rglob("*.dart")
                           if any(s in t.read_text(encoding="utf-8") for s in shared)} - {test})
    if widget_tests:
        run(f"flutter test --no-pub --update-goldens {' '.join(widget_tests)}", app,
            f"shared widget tests {' '.join(widget_tests)}")
    # B12a-2: a padding fix broke the screen's unit test (it pinned the old value) and only the suite after the fix
    # round saw it. Run every other test that imports a changed lib file, so the fixer repairs it in the same round.
    libs = [str((ROOT / f).relative_to(app / "lib")).replace("\\", "/") for f in files
            if f.endswith(".dart") and (ROOT / f).is_relative_to(app / "lib")]
    unit_tests = sorted({str(t.relative_to(app)).replace("\\", "/") for t in (app / "test").rglob("*_test.dart")
                         if not t.is_relative_to(app / "test" / "shared")
                         and any(f"/{p}'" in t.read_text(encoding="utf-8") for p in libs)} - {test})
    # B12b-1: a feature test that writes the same golden as the screen's golden test fails by a few pixels after
    # every fix; say so, so the fixer removes the duplicate instead of retrying.
    names = review_shots.golden_names([test])
    dup = [u for u in unit_tests if any(f"/{n}.png'" in (app / u).read_text(encoding="utf-8")
                                        or f"'{n}'" in (app / u).read_text(encoding="utf-8") for n in names)]
    if dup:
        print(f"FAILED: {', '.join(dup)} also writes the golden of {test}. Two tests writing one golden disagree by a "
              f"few pixels. Remove that golden test case from the file outside test/screens/, then run this again.")
        sys.exit(1)
    if unit_tests:
        run(f"flutter test --no-pub {' '.join(unit_tests)}", app, f"tests that import the changed files "
                                                                  f"{' '.join(unit_tests)}")
    goldens = [str((review_shots.GOLDENS / f"{n}.png").relative_to(ROOT))
               for n in review_shots.golden_names([test, *widget_tests]) if (review_shots.GOLDENS / f"{n}.png").exists()]
    run(["git", "add", "--", *files, *goldens], ROOT, "git add " + " ".join(files + goldens))
    if not subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT).returncode:
        print("FAILED: nothing to commit (no change in the given files)")
        sys.exit(1)
    run(["git", "commit", "-m", f"{sprint}: fix {screen} (visual review)"], ROOT, "git commit")
    print(run(["git", "show", "--stat", "--oneline", "HEAD"], ROOT, "git show --stat").strip())


if __name__ == "__main__":
    main()
