# Autosprint mode ratings

The Inspector (Opus medium) rates the whole flow after every sprint (tools/autosprint.py). Newest last.

## 2026-10-27 01:11 run S-20261027-0016, W7e (worker sonnet2low, 53 min, 0 fix notes, 0 recoveries)
Overall: 8 (one fix round of about 6.6 min; no retries, recoveries or CI reruns)

| Step | Role and model | Score 0-10 | Gap (one line, with evidence; or -) |
|---|---|---|---|
| Plan | DeepSeek drafter (earlier run) | 7 | No outer-gate case and no refusal row per error kind (F-1, F-2) |
| Pre-check | Opus medium | 7 | 5.8 min, FIXED, but missed the same two gaps |
| Build | Sonnet low ($20) | 8 | 19.4 min, 5/5 on try 1; mutation scripts denied in T2–T4 |
| Next draft | DeepSeek drafter | 9 | W8a was drafted already and the pre-check ran alongside the build; no time lost |
| Review | Muse Spark xhigh | 8 | 3.8 min, ran next to the Report; Opus added 1 finding and removed 1 |
| Test | Haiku high | 8 | 7.8 min; caught M2 surviving; golden diffs correctly labelled as planned changes |
| Review check | Opus medium | 9 | 1.6 min; made sure F-5 is committed, not reverted |
| Fix | DeepSeek Flash (opencode) | 9 | 3.9 min, 5/5 red→green, M2 now caught |
| Merge gate | driver, 0 tokens | 9 | CI wait of 9 min is most of the idle time; CI was started early |
| Close | Sonnet medium | 8 | 2.2 min; golden refresh done here instead of in the build |
| Driver | autosprint.py | 8 | Gave the worker guard lists its classifier blocks; resume from PLANNED worked |

Flow gaps open:
- Headless Claude workers can't run mutation scripts, so mutation checking belongs only to the tester (new, W7e; fixed by #2).
- The drafter and pre-check miss test cases for twice-gated controls and refusal-text tables (new, W7e; fixed by #1).
- Planned golden refreshes happen at close instead of in the build, so the review sees stale PNGs (new, W7e).

The ratings file `review/ultra/autosprint-ratings.md` was not found, so I couldn't compare with earlier sprints. worker-lessons.md is at 40 rules, so I added no new rule there.

## 2026-10-27 02:22 run S-20261027-0120, W8a (worker sonnet2low, 53 min, 0 fix notes, 0 recoveries)
Overall: 6 (about 18 min lost: 3 failed worker tries and 2 runner stops, plus a 7 min fix round for a major miss; no recoveries)

| Step | Role and model | Score 0-10 | Gap (one line, with evidence; or -) |
|---|---|---|---|
| Plan | Sonnet medium orchestrator (DeepSeek draft) | 6 | 1.2 min, fast. The T3 Allowed list missed a test file, and the empty-state rule was prose, not code (F-2). |
| Pre-check | Opus medium (draft W8a, earlier run) | 6 | Missed both Plan gaps. In this run the W8b pre-check (4.3 min) ran without git. |
| Build | Sonnet low ($20) | 5 | 4 tries over 3 tasks. T1 PASS left files uncommitted. The worker missed F-2. |
| Next draft | DeepSeek Flash drafter | 8 | W8b was drafted in 12.1 min, in parallel; confirmed on the first try; pre-check score 8/10. |
| Review | Muse Spark xhigh | 8 | 3.7 min; found F-2 [major]. Opus removed 2 of 5 (F-1 scope, F-3 exhaustive switch). |
| Test | Haiku high | 8 | 4.7 min; 4/4 mutations caught; 190 tests. Missed F-5 (the menu target). |
| Review check | Opus medium | 9 | 1.1 min; removed both wrong findings with reasons. |
| Fix | Sonnet medium orchestrator | 7 | 7.3 min, red→green, and found the quiet-fake root cause. A wrong `sed` was reverted and a folder run timed out. |
| Merge gate | Opus medium | 8 | 0.6 min. The pending.md gap check was a false alarm that cost nothing. |
| Close | Sonnet medium | 9 | 1.6 min. Clear retro and a rule-change line. |
| Driver | autosprint.py | 6 | Accepted T1 PASS with untracked files. Pre-check had no git. Started CI early (good). |

Flow gaps open:
- The runner accepts a PASS with uncommitted task files (new, W8a; fixed by #1 for the worker, the runner check is for the user).
- Allowed lists miss old test files a task's change breaks (new, W8a; fixed by #2).
- The Plan states screen-state rules as prose, so the worker picks the wrong condition (new, W8a; fixed by #3).
- The superior pre-check runs without git, so it can't read `main` or check drift (new, W8a; for the user).
- Headless workers still don't run mutation checks; the tester covers them (seen since W7e, accepted).

Earlier gaps: the golden refresh now happens in the build (T3), so the W7e gap is closed. The twice-gated-control gap from W7e didn't come up here. The mutation-check gap is still there, and handled by the tester.

## 2026-10-27 03:27 run S-20261027-0120, W8b (worker sonnet2low, 61 min, 0 fix notes, 0 recoveries)
Overall: 6 (about 28 min lost: 4 failed worker tries and 1 runner stop, ~21 min, plus a 7.5 min fix round for 1 blocker and 1 major; no recoveries)

| Step | Role and model | Score 0-10 | Gap (one line, with evidence; or -) |
|---|---|---|---|
| Plan | Sonnet medium orchestrator (DeepSeek draft) | 5 | 1.7 min, but test-line estimates were low (240→311, 237→361), golden 18 was wrong ("byte-identical") and "no retry:" was wrong. |
| Pre-check | Opus medium (W8b draft, earlier run) | 5 | Missed all three Plan errors above. |
| Build | Sonnet low ($20) | 5 | 6 tries over 3 tasks; T3 try 1 ran 10.5 min to 361 lines even though rule 34 says `wc -l` before the first run. The Report was honest (it flagged golden 18). |
| Next draft | DeepSeek Flash drafter | 7 | 2.0 min; correctly skipped because W8b-2 is the next run's draft. No new draft for the next run. |
| Review | Muse Spark xhigh | 7 | 3.7 min; found F-1/F-2/F-3, but 3 of 6 findings were wrong (unawaited `expect`, split files, invalidate). |
| Test | Haiku high | 6 | 5.6 min; measured the golden diff (781 px), but its Result and mutation counts never reached section 4. |
| Review check | Opus medium | 9 | 1.9 min; removed 3 wrong findings with reasons and kept the blocker. |
| Fix | DeepSeek Flash (opencode) + Sonnet brief/check | 8 | 7.5 min in total, 1 try, red→green and 3 mutation checks; did not look at the refreshed 18 PNG. |
| Merge gate | driver gate (0 tokens) | 8 | CI green, sections filled, pending rows in. |
| Close | Sonnet medium | 9 | 1.9 min; clear retro, lesson 40 extended, rule changes listed. |
| Driver | autosprint.py | 6 | Early CI was good. The run-2 summary overwrote run 1's failure reasons. The tester result was not carried through. |

Flow gaps open:
- The Plan under-estimates widget-test lines, so the 300-line cap is found by the runner (seen S13b, S17a; twice in W8b; fixed by #1).
- The Plan misjudges which goldens an AS decision changes (golden timing since W7e; W8b: wrong "byte-identical"; fixed by #2).
- ACs miss one row per branch of a mapped rule or side effect (W7e, W8b; extended by #3).
- The runner accepts a PASS with uncommitted files, and the pre-check runs without git (since W8a; for the user).
- Runner summaries are overwritten on `--from`, and tester results are dropped (new, W8b; for the user).

Earlier gaps: the W8a Allowed-list and screen-state gaps did not come back (fixed). The W8a uncommitted-file gap did not come back in W8b. Headless workers still don't run mutation checks reliably (one T3 guard survived; accepted, the tester covers it).

## 2026-10-27 09:44 run S-20261027-0834, W8b-2 (worker sonnet2low, 44 min, 0 fix notes, 0 recoveries)
Overall: 7 (about 20 min lost: one worker retry from the 300-line cap (~6 min), a fix round plus a second CI run for the 19b golden offset (~10 min), and the review waiting for the tester (~4 min). No recoveries.)

| Step | Role and model | Score 0-10 | Gap (one line, with evidence; or -) |
|---|---|---|---|
| Plan | Sonnet medium orchestrator (DeepSeek draft) | 7 | 1.0 min, fast. Test lines estimated about 20% low (255→303). The AC7 date was wrong (Sun 18 instead of Sat 17), the AC4d text was wrong, and no scroll offset was named for 19b. |
| Pre-check | Opus medium (W8b-2 draft, earlier run) | 6 | Missed the AC7 date, the line under-estimate and the strip offset. |
| Build | Sonnet low ($20) | 8 | 16.6 min, one retry (cap). The Report was honest, but the worker refreshed 19b even though the brief said a further difference is a finding. |
| Next draft | DeepSeek Flash drafter | 8 | W8c confirmed on the first try and drafted in 12.5 min alongside the build. The pre-check had to fix it (FIXED, then APPROVED). |
| Review | Muse Spark xhigh | 7 | 3.7 min. Found F1 and F2, but Opus removed 6 findings that were Plan notes, not defects. |
| Test | Haiku high | 7 | 6.0 min, $0.04. Flagged "MISSING AC7a", which came from the wrong Plan value. The result did reach section 4. |
| Review check | Opus medium | 9 | 1.4 min. Removed the 6 non-defects with reasons and kept F1 as major. |
| Fix | Sonnet medium orchestrator | 8 | 2.6 min. Both fixes went red then green, with a mutation check on F2. |
| Merge gate | driver gate (0 tokens) | 8 | CI green. The 7 min wait was forced by the code fix. |
| Close | Sonnet medium | 9 | 2.4 min. Lesson 40 extended, Plan corrections and rule changes listed. |
| Driver | autosprint.py | 7 | Early CI was good. The review waits for the tester, and the split test file was missing from the after run. |

Flow gaps open:
- The Plan under-estimates widget-test lines, so the runner finds the 300-line cap (since S13b; W8b ×2, W8b-2; fixed by #1).
- Golden steps don't name the scroll or offset state, and workers refresh goldens that differ beyond the named change (golden timing since W7e; W8b, W8b-2; fixed by #2, plus a `drafter-app.md` line for the user).
- The review runs after the tester instead of next to it (new, W8b-2; for the user).
- The runner accepts a PASS with uncommitted files, the pre-check runs without git, and the `after` run misses split files (since W8a; for the user).
- The pre-check misses date and time-zone errors in ACs (new, W8b-2: AC7 Sun/Sat).

Earlier gaps: the W8b tester-result drop did not come back, because section 4 has the result. The 300-line and golden gaps came back even after the W8b fixes, so the margins need tightening (#1 and #2). The mutation-check gap is still there, accepted and covered by the tester.

## 2026-10-27 11:06 run S-20261027-0834, W8c (worker sonnet2low, 76 min, 0 fix notes, 0 recoveries)
Overall: 6 (about 34 min lost: 3 worker retries (~8 min), a fix round plus a second CI run for one Plan id error (~21 min), and the review waiting for the tester (~5 min). No recoveries, no fix notes.)

| Step | Role and model | Score 0-10 | Gap (one line, with evidence; or -) |
|---|---|---|---|
| Plan | Sonnet medium orchestrator (DeepSeek draft) | 5 | 0.8 min, fast. But AC10a used table id = number, AC9f named the wrong booking, T3 was planned at 225 lines (368 written), and T5 missed the disabled colour. |
| Pre-check | Opus medium (W8c draft, earlier run) | 5 | Approved a draft whose id values didn't match the fake and whose T3 estimate was over the cap. |
| Build | Sonnet low ($20) | 7 | About 37 min with 3 retries. Honest Report (it flagged the fake ids, the unchecked golden and the skipped mutation checks). No mutation checks ran. |
| Next draft | DeepSeek Flash drafter | 7 | W8d confirmed, then drafted in 24 min / 187 turns alongside the build. The pre-check had to make 9 fixes (FIXED, then APPROVED). |
| Review | Muse Spark xhigh | 7 | 5.1 min. Found F-1 (major) and F-5. Opus removed 3 findings. |
| Test | Haiku high | 7 | 10.3 min, $0.04. Found the surviving complete/no-show guard, but its Result line did not reach section 4. |
| Review check | Opus medium | 9 | 1.8 min. Kept 6 findings and removed 3, with reasons. |
| Fix | DeepSeek Flash (opencode) + Sonnet brief/check | 8 | 8.0 min, 1 try, six findings red then green with mutation checks caught. The fake's new 404 `orElse` has no test. |
| Merge gate | driver gate (0 tokens) | 8 | CI green. The 9 min wait was forced by the code fix. |
| Close | Sonnet medium | 9 | 1.2 min. Lesson 40 extended, rule changes listed, worst first. |
| Driver | autosprint.py | 6 | Early CI was good. The review still waits for the tester, the tester result was dropped, and the W8b-2 Inspector edits were rejected (stale OLD text). |

Flow gaps open:
- Plan AC values don't match the fake (ids, booking rows), so a major finding needs a fix round (new, W8c; fixed by #1).
- Headless workers never run mutation checks, because lesson 19's `git checkout` restore is denied (since W7e, until now accepted; fixed by #2, needs a sandbox check).
- The review runs after the tester, and the tester's Result is dropped from section 4 (since W8b-2 / W8b; for the user).
- Inspector edits are all-or-none, so one stale OLD drops every fix (new, W8c; for the user).
- The runner's `after` command and the Plan miss split test files (since W8a; for the user).

Earlier gaps: the 300-line cap came back in T3, but only because this draft is older than the draft_lint ×1.5 check. Watch W8d. The golden-offset gap did not come back in W8c (the T5 golden matched at review), but its fix never landed, so it is applied again in #3. The pre-check still misses data errors in ACs (the W8b-2 dates, now W8c ids).

## 2026-10-27 12:45 run S-20261027-1109, W8d (worker sonnet2low, 94 min, 0 fix notes, 0 recoveries)
Overall: 7 (about 13 min lost: the analyze failure from a missed interface implementer forced a second tester run (~8 min), a skipped mutation check left a guard for the fix round (~2 min), and the review waited for the tester (~3 min). No retries, recoveries or fix notes.)

| Step | Role and model | Score 0-10 | Gap (one line, with evidence; or -) |
|---|---|---|---|
| Plan | Sonnet medium orchestrator (DeepSeek draft) | 7 | 1.2 min. T4 left `_FlakyAuthRepository` out of Allowed files, briefs prescribed `git checkout --` mutation checks that the worker shell denies, and T5's test went into a ~400-line file. |
| Pre-check | Opus (W8d draft earlier; W8e now 12.7 min, $3.51) | 6 | The W8d pre-check missed the interface implementer and the test-file cap. The W8e pre-check made fixes (FIXED, then APPROVED) but was costly at 135 turns. |
| Build | Sonnet low ($20) | 7 | 44.5 min, 5/5 tasks on try 1, honest Report. Missed the stub, skipped mutations in 3 tasks, one commit per task. |
| Next draft | DeepSeek Flash drafter | 7 | W8e confirmed and drafted in 15 min / 90 turns alongside the build; the pre-check still had to fix it. |
| Review | Muse Spark xhigh | 8 | 2.9 min; found F1 to F3, all real. |
| Test | Haiku high | 6 | 14.4 + 7.3 min (ran twice). Caught the surviving `_logoutBusy` mutation, but flagged a wrong "MISSING AC7". |
| Review check | Opus medium | 9 | 1.4 min; removed the wrong AC7 finding with a reason and kept F2 as major. |
| Fix | Sonnet medium orchestrator | 9 | 4.8 min; all three findings went red then green, with restores verified. |
| Merge gate | driver gate (0 tokens) | 8 | CI green on the first run; the 9 min wait was forced by the code fix. |
| Close | Sonnet medium | 9 | 2.3 min; lesson 40 extended, retro ordered worst first. |
| Driver | autosprint.py | 6 | Early CI was good. The review still waits for the tester, and the tester re-ran in full after a test-only stub. |

Flow gaps open:
- Headless $20 workers skip mutation checks because the `git checkout` restore is denied (since W7e; W8c's fix never landed in rule 19; fixed by #2).
- The review runs after the tester, and an after-build failure re-runs the whole tester (since W8b-2; for the user).
- Plan Allowed lists miss files a change forces (now interface implementers) (new, W8d; fixed by #1).
- A brief adds tests to an existing file already near or over the 300-line cap (since S13b; now as an existing-file case; for the user, a `draft_lint` check).
- Inspector edits are all-or-none, so one stale OLD drops every fix (since W8c; likely why W8c #2 is missing; for the user).

Earlier gaps:
- Fixed: the tester-result drop (section 4 has it now) and the AC-vs-fake data errors from W8c.
- Did not come back: the golden-offset gap (24-more and 27-profile matched).
- Still seen: the mutation-check gap and the review waiting for the tester.

## 2026-10-27 13:52 run S-20261027-1109, W8e (worker sonnet2low, 62 min, 0 fix notes, 0 recoveries)
Overall: 7 (about 10 min lost: the T5 golden task can't be done in the worker shell (~5 min of runner stop and orchestrator rework), a failed APK build attempt (~3 min), the review waiting for the tester (~1.5 min) and a false gate gap (~0.5 min). No fix notes, no recoveries, CI green on the first run.)

| Step | Role and model | Score 0-10 | Gap (one line, with evidence; or -) |
|---|---|---|---|
| Plan | Sonnet medium orchestrator (DeepSeek draft) | 8 | 2.6 min, 9 turns. It kept T5 as a worker golden task that the shell can't run. |
| Pre-check | Opus high (S28 now) | 7 | S28: FIXED, then APPROVED, 11 min / 84 turns / $2.23, alongside the build. The W8e pre-check missed the T5 shell problem. |
| Build | Sonnet low ($20) | 7 | T1–T4 passed on try 1 (15 min). T5 failed ×2 on shell denials. Mutation checks were skipped in T1–T4, and T2/T3 tests were never seen red. |
| Next draft | DeepSeek Flash drafter | 7 | S28 confirmed and drafted (4.7 + 14.6 min, 97 turns); the pre-check still had to fix it. |
| Review | Muse Spark xhigh | 8 | 1.3 min. Found the real low F1 (missing `Change categories` absence assert). |
| Test | Haiku high | 7 | 6.2 min, caught 4/4 mutations. Flagged a wrong "MISSING takeException". |
| Review check | Opus medium | 9 | 0.8 min. Removed the wrong finding with a reason. |
| Fix | Sonnet medium orchestrator | 9 | 4.1 min. F1 went red then green, with the restore verified; CI was started by hand. |
| Merge gate | Opus medium + CI | 7 | CI green on the first run (10 min). The superior gate was set off by a false "Fixes applied is empty". |
| Close | Sonnet medium | 9 | 1.7 min. Filled the Inspector rule item and the next-sprint context. |
| Driver | autosprint.py | 6 | The review still waits for the tester, and the gate parser misread the bold "Fixes applied" label. |

Flow gaps open:
- Headless $20 workers can't run some commands (`git checkout --`, `--update-goldens`, `flutter pub get`): mutation checks are skipped (since W7e; the W8d rule 19 fix lands from S28), and golden tasks fail (new, W8e; fixed by #1).
- The review runs after the tester (since W8b-2; for the user).
- Inspector edits are all-or-none, so one stale OLD drops every fix (since W8c; for the user).
- A brief adds tests to an existing file near the 300-line cap (since S13b; for the user, a `draft_lint` check; it did not come back in W8e).
- The driver's gate parser misses the bold "Fixes applied" label (new, W8e; for the user).

Earlier gaps:
- Did not come back: the missed interface implementer (W8d), golden offsets (W8b-2) and AC-vs-fake data (W8c).
- Still seen: mutation checks skipped, and the review waiting for the tester.

## 2026-10-27 22:50 run S-20261027-2141, W9r (worker sonnet2low, 39 min, 0 fix notes, 0 recoveries)
Overall: 9 (about 5 min lost: the T4 cmd/grep VERIFY flag and its manual recheck (~1.5 min), T2/T3 pending-timer turns (~3 min), and a false gate gap (~0.6 min). No retries, no fix round, CI green on the first run, 0 findings.)

| Step | Role and model | Score 0-10 | Gap (one line, with evidence; or -) |
|---|---|---|---|
| Plan | Sonnet medium orchestrator (DeepSeek draft) | 8 | 1.2 min + 0.3 min plan fix. The "after" list missed T1's files and pint/phpstan, and T4's VERIFY was not runnable in cmd. |
| Pre-check | Opus high (W9b now) | 7 | FIXED, then APPROVED, but 11.4 min / 117 turns / $3.25, the costliest call of the sprint (off the critical path). |
| Build | Sonnet low ($20) | 9 | 19 min, 4/4 tasks on try 1, mutation checks ran in T2/T3 (via Edit). T1 had no red run or name check, and T2 took 54 turns. |
| Next draft | DeepSeek Flash drafter | 7 | W9b confirmed and drafted (3.7 + 15.2 min, 101 turns), but the pre-check still had to fix it. |
| Review | Muse Spark xhigh | 8 | 4.8 min, in parallel with the tester. Its only flag (T4 grep) was a runner artifact. |
| Test | Haiku high | 9 | 6.5 min, $0.02, 4/4 mutations caught, no wrong MISSING items. |
| Review check | Opus medium | 9 | 0.5 min. Removed the T4 flag after recounting all 8 numbers on the branch. |
| Fix | Sonnet medium orchestrator | 8 | No findings. 1.4 min went on closure docs, which is fine. |
| Merge gate | Opus medium + CI | 7 | CI green. The Opus gate ran only because of a false "Fixes applied is empty". |
| Close | Sonnet medium | 9 | 1.9 min. Inspector rule and follow-ups filed. |
| Driver | autosprint.py | 8 | Review and tester now run in parallel (fixed). The gate parser still misreads `None.`, and VERIFY runs in cmd with no warning for bash commands. |

Flow gaps open:
- The driver's gate parser flags a filled "Fixes applied" (`None.`) as empty (since W8e, seen again in W9r; for the user).
- Runner VERIFY runs in cmd, but drafts write Git Bash commands (new, W9r; fixed by #1).
- Container disposal in `addTearDown` leaves pending timers in Flutter tests (new, W9r T2/T3; fixed by #2).
- The draft pre-check costs about $3 and over 100 turns per sprint (since W8d; for the user: a turn cap or medium effort).
- Inspector edits are all-or-none (since W8c; for the user).

Earlier gaps: these are fixed in W9r:
- The review no longer waits for the tester; both run in parallel.
- Headless workers ran mutation checks (T2/T3 used Edit to restore).

These did not come back: the 300-line cap (T3 is at about 290), the interface implementer, golden offsets and AC-vs-fake data.
