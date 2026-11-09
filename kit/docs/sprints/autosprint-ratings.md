# Autosprint mode ratings (summary)

One row per sprint, written by tools/autosprint.py from the Inspector's mode rating and committed on main after the close. Details (local): review/ultra/autosprint-ratings.md.

| Date | Sprint | Worker | Min | Overall /10 | Top open flow gap |
|---|---|---|---|---|---|
| 2026-10-27 | W7e | sonnet2low | 53 | 8 | Headless Claude workers can't run mutation scripts, so mutation checking belongs only to the tester (new, W7e; fixed by #2). |
| 2026-10-27 | W8a | sonnet2low | 53 | 6 | The runner accepts a PASS with uncommitted task files (new, W8a; fixed by #1 for the worker, the runner check is for the user). |
| 2026-10-27 | W8b | sonnet2low | 61 | 6 | The Plan under-estimates widget-test lines, so the 300-line cap is found by the runner (seen S13b, S17a; twice in W8b; fixed by #1). |
| 2026-10-27 | W8b-2 | sonnet2low | 44 | 7 | The Plan under-estimates widget-test lines, so the runner finds the 300-line cap (since S13b; W8b ×2, W8b-2; fixed by #1). |
| 2026-10-27 | W8d | sonnet2low | 94 | 7 | Headless $20 workers skip mutation checks because the `git checkout` restore is denied (since W7e; W8c's fix never landed in rule 19; fixed  |
| 2026-10-27 | W8e | sonnet2low | 62 | 7 | Headless $20 workers can't run some commands (`git checkout --`, `--update-goldens`, `flutter pub get`): mutation checks are skipped (since  |
| 2026-10-27 | W9r | sonnet2low | 39 | 9 | The driver's gate parser flags a filled "Fixes applied" (`None.`) as empty (since W8e, seen again in W9r; for the user). |
| 2026-10-28 | W9b | haiku2med | 57 | 8 | G8 pre-check cost (since W8d); G11 cmd grep in the runner VERIFY (since W9r; the W9r fix is missing from drafter.md); new: re-review on a go |
| 2026-10-28 | W9c | haiku2med | 49 | 8 | G8 pre-check cost (since W8d); G14 re-review after a golden-only commit (since W9b, now a pattern); G15 pre-check passes runner-plan errors  |
| 2026-10-28 | W9d | haiku2med | 32 | 9 | G8 pre-check cost (since W8d). G15 WHERE lines (since W9b; the fix landed after this draft, so confirm on W9q). G14 and G16 (since W9b and W |
