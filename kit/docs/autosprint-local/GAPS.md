# Autosprint gaps

One line per flow gap; tools/autosprint.py updates it from the Inspector after every sprint. Full reports: review/ultra/*-inspect-*.md.

## Pending
| # | Since | Last seen | Role | Gap | Fix | Min lost |
|---|---|---|---|---|---|---|
| G12 | W9r | W9r | Worker | addTearDown container dispose leaves pending timers | worker-lessons rule 40 (Inspector W9r applied; confirm) | 3 |
| G17 | W9c | W9c | Drafter | Brief mutation line lacks commit-first; T1 mutation wiped uncommitted code | drafter.md lesson: mutation lines start "After the code commit" (W9c) | 1 |
| G18 | W9d | W9d | Tester | Mutations run on a 68-file scoped set; slowest step, 3 guards skipped | tester.md item 5: mutations only against the sprint's own test files (W9d) | 3.5 |
| G19 | W9d | W9d | Drafter | Tests-only brief on code already built asks for an impossible red run | drafter.md lesson: say code exists, drop red run, list mutations (W9d) | 0.5 |

## Fixed
| # | Since | Gap | Fix | Fixed in |
|---|---|---|---|---|
| G1 | W8b-2 | Review waits for the tester | tester and review run in parallel | W9r: f3090452 |
| G2 | W8e | Gate check misses bold "Fixes applied" and "None." | ultrasprint.py gate_gaps accepts both | tools/autosprint-gap-fixes |
| G3 | W7e | Worker shell denies mutation restore, pub get, goldens | sprint_runner allows git restore, flutter pub get, flutter test | tools/autosprint-gap-fixes |
| G4 | W8e | drafter-app.md prescribes denied git checkout | drafter-app.md and rule 19 use git restore | tools/autosprint-gap-fixes |
| G5 | W8e | APK build fails: Gradle -Xmx8G on 12 GB laptop | both apps' gradle.properties -Xmx3G | tools/autosprint-gap-fixes |
| G6 | W8c | Inspector edits all-or-none; one stale OLD drops all | apply_edits skips only the bad block | tools/autosprint-gap-fixes |
| G7 | W8e | Golden refresh as a worker task fails in the shell | drafter.md: goldens in orchestrator Finish | W8e: 9db62314 |
| G11 | W9r | First VERIFY line runs in cmd; grep fails | drafter.md item 7 (Inspector W9r applied; confirm) | W9c: drafter.md item 7 applied; W9c VERIFY ran clean |
| G13 | W9b | Uncaught listed mutation flagged in the Report, not fixed in the task | worker-lessons rule 19: add the assertion, re-run the mutation (W9b) | W9d: rule 19 worked: T1 added the assertion, re-ran it |
| G14 | W9b | Full review and test re-run after the Report commits only golden PNGs | autosprint.py: skip the re-run when the diff is only png or docs | tools/autosprint-g14-g16 |
| G16 | W9c | Fix step skips CI after golden PNG commit; driver needs LLM call to start it | autosprint.py watch_ci starts the missing run; PNG counts as code | tools/autosprint-g14-g16 |
| G8 | W8d | Draft pre-check costs about $3 and 100+ turns per sprint | draft-checker turn cap about 60 or effort medium | tools/precheck-gaps |
| G9 | W8c | Pre-check misses data errors in ACs (dates, ids) | draft-checker: check AC values against the fakes | tools/precheck-gaps |
| G10 | S13b | Brief adds tests to a file near the 300-line cap | draft_lint warns when a test file passes ~250 lines | tools/precheck-gaps |
| G15 | W9b | Approved a draft whose runner plan still needed two Plan fix calls | draft-checker.md: run the runner-plan lint before APPROVED | tools/precheck-gaps |
