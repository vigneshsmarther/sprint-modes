---
name: plan-sprint
description: Plan the next micro-sprint — check the previous sprint is closed, pick the next ~30-minute slice from the roadmap, write the sprint file (Plan + Handoff), add it to the progress index, suggest a worker model and ask the user to confirm it. Use when the user says "plan the next sprint", "next sprint", or after a sprint is closed.
---

# plan-sprint

You are the **orchestrator**. Rules: `docs/sprints/README.md`. You plan; you do not build.

## Steps
1. **Previous sprint closed?** Read `docs/plan/progress.md`. If any sprint is not Closed, stop and tell the user which one (offer `review-sprint` or `close-sprint`). If a worker stopped midway, write a **continuation handoff** for that sprint instead (see "Continuing half-finished work" in the sprint rules): inspect `git log`, `git status`, `git diff main...sprint/SNN-*` first.
2. **Pending reminders.** Read `docs/plan/pending.md`. If the next sprint's phase is the reminder phase of any P-xx or AS-xx not yet raised, ask the user about them now (AskUserQuestion, max 4 per batch, recommended option first). Apply answers with the `update-docs` skill before planning.
3. **Pick the scope.** From `docs/plan/roadmap.md` take the next unfinished feature layer in the current phase. Size it with the sprint size rule (one layer of one feature, ~6–8 files, ~8–10 tests, 3–5 docs). Estimate in minutes; if over ~30, split and plan only the first part.
4. **Gather exact references:** AC ids from the module file, BR-xx / SEC-xx rules, the data-model and API-convention sections needed, and the area `AGENTS.md` files for every folder the sprint touches.
5. **Write** `docs/sprints/SNN-short-name.md` (next number) from the template in the sprint rules. Fill the header table, **section 1 Plan** and **section 2 Handoff** only. The Handoff must be self-contained: branch, exact read list with sections, numbered build steps, allowed files, do-not-build list with reasons, check commands, the never-delete rule, and the Report format.
6. **Suggest the worker model** from the difficulty table and ask the user to confirm (AskUserQuestion: suggested model marked Recommended, plus alternatives). Write the confirmed model in the header.
7. **Update** `docs/plan/progress.md`: add the sprint row (status Planned), set "Next sprint".
8. **Report** to the user in 3–5 lines: sprint id, goal, features, estimate, model, file path. Ask whether to start the worker now. Do not start building without their go-ahead.

## Don't
- Don't plan two sprints at once.
- Don't include work from a later phase, or anything blocked by an undecided pending item.
- Don't write sections 3–5.
