# Autopixel ratings

One row per `/autopixel` sprint, written by `tools/autopixel.py close` from the Opus inspector's `inspect.md` (`<track>/review/<id>/inspect.md` has the score per step).

| Date | Sprint | Builder 0-10 | Driver 0-10 | Main miss | Driver gap |
|---|---|---|---|---|---|
| 2026-11-09 | B12a-1 | 6 (Haiku 5.5, manual trial run before the mode existed) | 5 | test files over 300 lines (2 retries each); app-bar title indent failed the visual review | plan had no golden task; gate read main not the track; split ids rejected; OpenCode calls did not wait for the session (all fixed 2026-11-09) |
| 2026-11-09 | B12a-2 | 8 | 7 | ignored the parent-scoped `.sheet-panel__foot > .btn--primary` padding (6/12), so the Add-to-cart label and price sat 8 px inside the design. | the fix step committed an untested change to a shared widget, so the run stopped at baseline and needed a manual test fix (fix_finish was fixed in e6205bd2); the suite-failure excerpt in review-summary.md still names the wrong test. |
| 2026-11-10 | B12b-1 | 4 | 5 | T1 burned 150 turns and wrote an out-of-scope golden test; the Luna fixer drew the icon in code, loosened tests and committed nothing. | the build step passed with a FAILing after-build cart test (duplicate golden), and `recheck` overwrote the round-0 review and reset the summary. |
| 2026-11-10 | B12b-2 | 8 | 8 | first-pass PASS, but the pressed states of AC-16B.2 and AC-16B.8 were not built or tested, and the 874 shell first overran by the top inset. | the plan step let the golden task omit its PNG from Files and let ACs require shared-widget pressed states that the allowed files cannot deliver. |
| 2026-11-10 | B12b-3 | 6 | 7 | T1 tested only AC-16C.1–2 of its 15 ACs, and T2 widened the scroll tolerance to 32 px instead of 1.5. | the gate has no AC-coverage check, so T1 passed with 13 of its 15 ACs untested. |
| 2026-11-10 | B12c-1 | 8 | 8 | copied the plan's 12 px heading-to-rail gap without checking the HTML parent (the only FAIL), and dropped the Plan's `874 - topInset` shell min-height instead of making its test fail-able. | clean run with no stop, but models.txt logs no reviewer/fixer model calls, the review summary files the claude2 fixer under "Main Claude account ($200)", and the worker's "Plan's AC needs correcting" flag is not raised anywhere. |
