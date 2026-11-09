# Autopixel ratings

One row per `/autopixel` sprint, written by `tools/autopixel.py close` from the Opus inspector's `inspect.md` (`<track>/review/<id>/inspect.md` has the score per step).

| Date | Sprint | Builder 0-10 | Driver 0-10 | Main miss | Driver gap |
|---|---|---|---|---|---|
| 2026-11-09 | B12a-1 | 6 (Haiku 5.5, manual trial run before the mode existed) | 5 | test files over 300 lines (2 retries each); app-bar title indent failed the visual review | plan had no golden task; gate read main not the track; split ids rejected; OpenCode calls did not wait for the session (all fixed 2026-11-09) |
| 2026-11-09 | B12a-2 | 8 | 7 | ignored the parent-scoped `.sheet-panel__foot > .btn--primary` padding (6/12), so the Add-to-cart label and price sat 8 px inside the design. | the fix step committed an untested change to a shared widget, so the run stopped at baseline and needed a manual test fix (fix_finish was fixed in e6205bd2); the suite-failure excerpt in review-summary.md still names the wrong test. |
