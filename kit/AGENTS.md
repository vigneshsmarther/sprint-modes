# Eatspot — Agent Rules

Main rule file for every AI tool. Part rules: `backend/AGENTS.md` (+ `backend/database/`, `backend/tests/`), `restaurant_app/AGENTS.md`, `customer_app/AGENTS.md`; app designs: `design/README.md`. Always read the part rules for every folder you touch.

## Summary
**Eatspot** is a restaurant table & takeaway booking platform for Australia: diners find nearby restaurants, **book a table** or **order takeaway for pickup** and pay at the restaurant. Restaurants pay a **subscription** (the only payment in the system, Stripe). Parts: Customer app (Flutter), Restaurant app (Flutter), Admin panel (Laravel + Tabler), Laravel API + MySQL on a Sydney VPS. Integrations: Stripe, ClickSend SMS (OTP), Firebase push, Google Maps.

## Build order
Three client demos, 50% → 80% → 100% (ADR-008): D50-A API + admin → D50-B apps → 50% demo → D80-A → D80-B → 80% demo → D100 completion + launch. **Three tracks** (ADR-009): Track A builds the API, admin and the app wiring (S and W sprints) in `D:\tablebooking`; Track B builds the Customer app screens from `design/customer/` on sample data (B sprints, worktree `D:\tablebooking-customer`); Track C does the same for the Restaurant app (C sprints, worktree `D:\tablebooking-restaurant`, starts when its design arrives). Details: `docs/plan/roadmap.md`; 50% scope and sprint list: `docs/plan/demo-50.md`. Current status: `docs/plan/progress.md`.

## Sprint method (summary)
- Work is done in **micro-sprints, one at a time per track** (~30 min each, one layer of one feature). Full rules: `docs/sprints/README.md`.
- One file per sprint: `docs/sprints/SNN-short-name.md` with sections Plan · Handoff (orchestrator) · Report (worker) · Review (reviewer/tester) · Closure (orchestrator). Write only your own section.
- Status: Planned → In progress → In review → Fixing → Closed.
- Loop: Plan → Handoff → Build → Review → Fix → Verify → Close → next. A sprint failing review twice is re-planned or split.
- Size: ~6–8 files changed, ~8–10 new tests, 3–5 docs to read; over ~30 min → split before handoff.
- Workers build only the sprint scope on branch `sprint/SNN-name`, follow `docs/sprints/worker-lessons.md`, do the 9-point **worker self-check** (sprint rules) before the Report, and never merge. Only the orchestrator merges, after the user approves.
- Automated runs: `/run-sprint` (Sonnet worker), `/run-sprint-oc` (DeepSeek, OpenCode), `/run-sprint-qoder` (DeepSeek-Flash in Qoder CLI, Sonnet orchestrator, Opus checks, Haiku fixes); a Sonnet `drafter` drafts the next sprint meanwhile. Workers never push; the orchestrator pushes when the Report is in and starts CI by hand during the review (CI budget, ADR-007).
- The orchestrator suggests a worker model per sprint; the user confirms it.
- Skills: `plan-sprint`, `review-sprint`, `close-sprint`, `update-docs`, `manual-qa`, `run-sprint`, `run-sprint-oc`, `run-sprint-qoder`. Agents: `reviewer`, `tester`, `drafter`. Decisions: ADR-006, ADR-007.

## Session workflow
1. Read this file, `docs/plan/progress.md`, and your sprint file.
2. Read only the docs in the sprint's read list and the part `AGENTS.md` files for folders you touch.
3. Work only on the sprint's allowed files. Run related tests while working; run the full checks once at the end.
4. Fill your section of the sprint file. Stop. Don't start another sprint.

## Golden rules
1. **Never delete, move or "clean up" files you didn't create**, including untracked ones — they may belong to the user. Report them instead.
2. Stay in scope: only the sprint's allowed files; nothing from its "Do not build" list; no unplanned packages.
3. Never invent prices, versions, legal rules or facts. Write "verify" and flag it.
4. If anything is unclear or the docs contradict each other, stop and ask. Don't guess silently.
5. The server enforces every rule (BR-xx, SEC-xx); apps display what the API returns.
6. Every acceptance criterion gets a test with exact values; tests never call real external services.
7. No secrets in code, logs or commits. Settings values come from the settings service, never hard-coded.
8. Mobile visual design comes only from the HTML designs in `design/` (ADR-009). Don't invent colours, fonts or layouts.
9. Never edit `plan.md` or `project-Overview.pdf` (user files).
10. Customers never pay in the app (ADR-005).

## Change rule
When a requirement or decision changes: update the **one doc that owns it** in the same task as the code, add or update an ADR for major decisions, and add a line to the change log in `docs/plan/progress.md`. Use the `update-docs` skill. Once code exists, code is the truth for exact details (schema, endpoints, configs); docs keep intent and rules.

## Glossary
| Term | Meaning |
|---|---|
| Customer | Diner using the Customer app |
| Owner | Restaurant owner using the Restaurant app (one restaurant per owner) |
| Admin | Platform operator using the web admin panel |
| Live | Restaurant is Approved **and** has an active/trial plan; only Live restaurants are visible (BR-11) |
| Plan / Subscription | Paid or trial package an owner buys / the owner's current instance of it |
| Booking | Table reservation for a slot and party size |
| Slot | Bookable start time; pickup slot = takeaway pickup time |
| Order | Takeaway order, paid at the store on pickup |
| Respond-by | Deadline for the owner to accept; then auto-rejected |
| Strike | One takeaway no-show; at the limit the customer is blocked from takeaway |
| Covers | Number of guests across bookings |
| F-xx / AC-xx.y | Feature ID / acceptance criterion (in `docs/modules/`) |
| BR-xx / SEC-xx | Business rule / security rule |
| AS-xx / P-xx | AI assumption to confirm / pending decision (`docs/plan/pending.md`) |
| C/R/A/S/T/O-xx | Requirement points from the PDF (`docs/product/traceability.md`) |
| ADR | Architecture decision record (`docs/decisions/`) |
| Orchestrator / Worker / Reviewer / Tester | Sprint roles (see sprint method) |
| Track A / B / C | API + admin + wiring / Customer app UI / Restaurant app UI (ADR-009) |
| S / W / B / C sprint | Track A backend or admin / Track A app wiring / Track B / Track C |

## Doc map
| Need | File |
|---|---|
| Where code lives: routes → controllers → services, config values, settings, Flutter screens and API paths per app | `REPO_MAP.md` (generated, git-ignored; git hooks rebuild it, or run `python tools/repomap.py . --lines`). Read it before you grep. Its `L44-97` ranges are method lines: read only those (offset/limit) unless you edit the file. |
| Where a planning fact is defined: F-xx, AC-xx.y, BR-xx, SEC-xx, AS-xx, P-xx, ADR-xxx, worker lessons (WL-39, AL-26), and a sprint id's open `pending.md` rows and Closure | `PLAN_INDEX.md` (generated, git-ignored; the git hooks rebuild it, or run `python tools/plan_index.py build`). Print only the defining lines with `python tools/plan_index.py show F-04 AS-219 W4a`; every mention: `python tools/plan_index.py refs AS-219`. Use it before you grep or read a whole doc. |
| Goals, scope, users | `docs/product/overview.md` |
| Roles & permissions | `docs/product/roles-permissions.md` |
| Business rules, lifecycles, settings defaults | `docs/product/business-rules.md` |
| Requirement → feature map | `docs/product/traceability.md` |
| Design system (Tabler; mobile from `design/`) | `docs/design/design-system.md` |
| Admin UI consistency rules (read before any admin page work) | `docs/design/admin-ui-guide.md` |
| App designs (HTML, read only) | `design/README.md`, `design/customer/` |
| Track B / C status and rules | `docs/plan/progress-customer.md`, `docs/plan/progress-restaurant.md`; worker lessons `docs/sprints/app-worker-lessons.md` |
| Screen list | `docs/design/screens.md` |
| Architecture, layers, jobs | `docs/architecture/overview.md` |
| Data model | `docs/architecture/data-model.md` |
| API conventions | `docs/architecture/api-conventions.md` |
| Stack & packages | `docs/architecture/tech-stack.md` |
| Environments, deploy, backups | `docs/architecture/infrastructure.md` |
| Features + ACs | `docs/modules/{auth, subscriptions, restaurant-setup, discovery, table-booking, takeaway, engagement, admin-reports}.md` |
| Testing / security / release | `docs/quality/{testing, security, release-checklist}.md` |
| Manual QA checklist before a build (UX-xx rows; skill `manual-qa`) | `docs/quality/ux-defect-register.md` |
| Decisions | `docs/decisions/ADR-*.md` |
| Roadmap / progress / pending / later | `docs/plan/{roadmap, progress, pending, future-scope}.md` |
| Demo scope and sprint list (50%) | `docs/plan/demo-50.md` (client PDFs `demo-{50,80,100}-scope.pdf`) |
| Sprint rules + sprint files | `docs/sprints/` |

## Git rules
- Remote: `https://github.com/vickyparanjothi/sadath` (private; owner vickyparanjothi, contributor vigneshsmarther). The local repo is initialised in sprint S01.
- `main` always builds and passes CI. Never commit directly to `main`; never force-push it.
- One branch per sprint: `sprint/SNN-short-name`, created from the latest `main`, pushed when the worker's Report is in, so CI runs during the review (again only if a review fix changes code). CI runs by hand on the branch for the changed areas only; merge commits and docs-only commits on `main` carry `[skip ci]` (`docs/sprints/README.md` → "CI budget").
- Commit messages: `SNN: <what changed> (F-xx)`. Small commits; no unrelated changes.
- Never commit `.env`, keys, build outputs or IDE files.
- Only the orchestrator merges, after review passes and the user approves.

## Commands
```
# backend/
php artisan test --parallel | vendor/bin/pint --test | vendor/bin/phpstan analyse | composer audit
php artisan demo:check   # demo laptop readiness, read only (W9q)
# restaurant_app/ and customer_app/
flutter analyze | flutter test
```
More: `docs/quality/testing.md`.
Run test commands through `tools/quiet_test.py`, from `backend/` or an app folder: `python ../tools/quiet_test.py php artisan test tests/Feature/XTest.php`. It prints only the summary and the failures, and names the full log in `backend/storage/logs/quiet-test/`.
