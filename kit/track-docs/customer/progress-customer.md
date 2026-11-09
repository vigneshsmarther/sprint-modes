# Progress — Track B (Customer app static UI)

Owned by the **Customer design orchestrator** ([ADR-009](../decisions/ADR-009-app-tracks.md), [sprints/README.md](../sprints/README.md) → Three tracks). Read at the start of every Track B session. Track A status: [progress.md](progress.md). Sprint list and scope: [demo-50.md](demo-50.md) → Track B.

## Current status
- **Branch:** `track/customer-ui` in worktree `D:\tablebooking-customer`. Merged to `main` by the development orchestrator at checkpoints (after B4 and after B11).
- **Design:** `design/customer/` (read only, batch 1, imported 2026-10-17; [design/README.md](../../design/README.md)).
- **Active sprint:** none. **Next:** B12a (batch 3, planned 2026-11-01). Before: none: B1–B11 are all closed, so `track/customer-ui` is ready to merge to `main` (checkpoint 2). B11 (profile 27, log out 27b, delete account 27c, no connection 32; `ProfileScreen`, `NoConnectionScreen`, `AppDialog` `textSpan`/`body`) closed 2026-10-19, first pass 0/4 FAIL, built by the DeepSeek-Flash high Qoder team (`/run-pixel-qoder`). B10c (20d completed, 20e rejected, 20f cancel-confirm dialog over 20b; ids b5, b4) closed 2026-10-19, first pass 2/3 FAIL (Track A icon stroke, line-height drift). B10b (20 requested, 20b confirmed, 20c slot change proposed; `BookingDetailScreen`, ids b1/b1c/b2, `AppButton(pair:, compact:)`) closed 2026-10-19, first pass 1/3 FAIL (2 px line-height rounding). B10a (19 bookings Upcoming, 19b Past, 19c empty; `BookingsScreen(upcoming:, past:)`, `BookingCard`) closed 2026-10-19, first pass 1/3 FAIL (Track A icon stroke, not a build mistake); `AppBadge` label now ellipsizes. B10 was split into B10a/b/c. B9b (14 confirm, 14b request sent, 14c slot taken; routes `bookingRequestSent`, `bookingSlotTaken`) closed 2026-10-19, first pass 1/3 FAIL (shared `AppButton` reason line letter spacing, fixed). B9a (13 book a table, 13b date sheet, 13c no tables) closed 2026-10-19, first pass 3/3 FAIL, fixed in one round; the shared `AppBottomSheet` bleed body now sizes to its content. B8d (10c no-takeaway variant, `RestaurantScreen(restaurant:, menu:)`) closed 2026-10-19, first pass PASS. B8c (Menu tab 10b + gallery viewer 11b, tiles open the viewer) closed 2026-10-19. B8b (gallery 11 + shared `openBottomNavTab`) closed 2026-10-19, first pass PASS; `AppTopBar` has no subtitle slot (gallery builds its own appbar). B8a (restaurant detail 10) closed 2026-10-19; open item: 8 px taller than design (line-height rounding), accepted. B7d (cuisines 08) closed 2026-10-19. B7e (filter sheet) closed 2026-10-19. B7c (explore states) and B7b (explore) and B7a (home) closed 2026-10-19. B6 (notifications, location) closed 2026-10-18. B5b (OTP, profile setup) closed 2026-10-18. B5a (splash, welcome) closed 2026-10-18. B4b (states) closed 2026-10-18; B4 is done, so `track/customer-ui` is ready to merge to `main` (checkpoint 1). B4a (overlays) closed 2026-10-18. B3b (content) closed 2026-10-18. B3a (frame) closed 2026-10-18. B1 and B2 (controls) closed 2026-10-17 and are merged into `track/customer-ui`.
- **Worker:** DeepSeek V4.1 Flash (see "Team and visual review"); confirm the effort per sprint with the user.
- **Priority:** B1–B11 are the 50% demo screens (batch 1). B12a–B17 are batches 3–5 (80% and 100% demo, imported 2026-10-31; read `design/customer/HANDOFF-80-100.md` first; planned 2026-11-01, run in order, one at a time).

## Team and visual review (from B2, user decision 2026-10-17)
| Role | Model / tool | Rules |
|---|---|---|
| Orchestrator | Sonnet 5.5, effort medium, Claude Code in `D:\tablebooking-customer` | Plans B sprints, decides on review findings, merges into `track/customer-ui` after the user's `approve BN` |
| Worker | DeepSeek V4.1 Flash in OpenCode (`opencode run --agent cc-worker -m "opencode-go/deepseek-v4.1-flash#medium"`), one fresh session per task, always started by `tools/sprint_runner.py` (see "Build with the runner") | `#medium`; `#high` for B4, B6 and B9 |
| Reviewer | Opus, effort medium, ONE headless `claude -p` session per round on the main Claude account ($200 plan), run with the fixer by `tools/pixel_review.py BN <golden test files>`; only screens whose report still has bands (0 bands = PASS, no call). Until B7c: DeepSeek, one session per screen | Reads the cut images and reports with the rules in [docs/sprints/app-visual-review.md](../sprints/app-visual-review.md); writes findings with cause and file to `review/BN/<name>-review.txt`. Never edits |
| Fixer | Sonnet, effort high, headless `claude -p` on the main Claude account ($200 plan; `pixel_review.py` removes `claude2`'s `CLAUDE_CONFIG_DIR`). Until B7c: DeepSeek | Fixes the reviewer's findings, refreshes the golden, commits; 8 min cap |
| User | — | Reviews the screenshots; replies `approve BN` or `fix NN: <note>`. Merge only after `approve BN` |

**Screenshots:** `python tools/review_shots.py BN <golden test files>` (paths relative to `customer_app/`; one `flutter test --no-pub --update-goldens` process, no app or device). It writes `review/BN/` (git-ignored): one design | app | diff image per screen (titled with id, diff % and verdict), viewport-height cuts for long screens, narrow (`-320` / `-360`) goldens, and `index.html`. Diff numbers come from `tools/visual_diff.py` (4 px cells, ignores text anti-aliasing and 1 px rounding, skips the top 59 px status bar). Design PNGs first: `python tools/export_design_png.py design/customer`.
**Build with the runner (saves the orchestrator's tokens; never start or watch worker sessions by hand):** write each task's brief (Handoff part, `WHERE:` lines with ranges from `REPO_MAP.md`, the app lessons, VERIFY, commit message, "Do not write tests for AC-x; Tn writes them"), then `$TEMP/eatspot-oc-BN-plan.json` (format in the docstring of `tools/sprint_runner.py`): per task `id`, `brief`, `verify` (the task's test command, e.g. `flutter test --no-pub test/screens/x_test.dart`), `"verify_cwd": "customer_app"`, `allowed` globs (e.g. `customer_app/lib/**`, `customer_app/test/**`); `"model": "opencode-go/deepseek-v4.1-flash#medium"` (`#high` for B4, B6, B9); `after` = `dart format --set-exit-if-changed .`, `flutter analyze`, the sprint's tests (each `"cwd": "customer_app"`) and the screenshots (`python tools/review_shots.py BN <golden test files>`, `"cwd": "."`, `"raw": true` so its "Review screenshots" section reaches the summary). Start ONE background command `python tools/sprint_runner.py "$TEMP/eatspot-oc-BN-plan.json"` (`run_in_background: true`), do not poll, wait for the completion notice, then read only `$TEMP/BN-runner.md`. Exit 2 = stopped at Tn after one retry: fix it or correct the brief, then restart with `--from Tn`.
**Who runs it:** the worker side through the runner's `after` step (after format, analyze and the sprint's tests); the reviewer step after each review; the fixer after each fix; the orchestrator once more before it asks the user to merge.
**Every reply ends with a "Review screenshots" section** (worker, reviewer, fixer and orchestrator): the full folder path (e.g. `D:\tablebooking-customer\review\B5\`), the full `index.html` path, and one line per screen: full image path, diff %, verdict. `review_shots.py` prints this section; copy it. If the script did not run, say why. Never claim the screens match.
**Widget sprints (B1–B4, user decision 2026-10-18):** shared widgets have no design screen, so no design PNG exists and `pixel_review.py` / `review_shots.py` do not run for them. Review = measured widget tests (spec values) + gallery goldens that the user checks by eye against `design/customer/components/specimen.html`. The pixel loop starts at B5 (first real screens).
**Cautions:** a model never reviews its own session (always a new session). Trust the diff numbers over the eye (2–4 px, font weight). Flutter and Chrome draw text differently: `visual_diff.py` ignores that noise since 2026-10-18 (B6 took 2 h chasing it).

## Sprint index
One B sprint open at a time. Split a big sprint with a letter (`B7a`, `B7b`); never renumber.

| Sprint | Title | Screens | Worker model | Status |
|---|---|---|---|---|
| [B1](../sprints/B1-customer-flutter-setup.md) | Flutter setup + design check | — | Development orchestrator | Closed |
| [B2](../sprints/B2-shared-controls.md) | Shared widgets 1 — controls | — | DeepSeek V4.1 Flash #medium | Closed |
| [B3a](../sprints/B3a-shared-frame.md) | Shared widgets 2a — frame | — | DeepSeek V4.1 Flash #medium | Closed |
| [B3b](../sprints/B3b-shared-content.md) | Shared widgets 2b — content (rails, cards, notices, rows, search, consent) | — | DeepSeek V4.1 Flash #medium | Closed |
| [B4a](../sprints/B4a-shared-overlays.md) | Shared widgets 3a — overlays (scrim, dialog, bottom sheet, filter group, toast) | — | DeepSeek V4.1 Flash #high | Closed |
| [B4b](../sprints/B4b-shared-states.md) | Shared widgets 3b — empty / error / skeleton states (status badges = AppBadge, B2) | — | DeepSeek V4.1 Flash #high | Closed |
| [B5a](../sprints/B5a-start-welcome.md) | Start & welcome | 01, 02, 02b | DeepSeek V4.1 Flash #medium | Closed |
| [B5b](../sprints/B5b-otp-profile.md) | OTP & profile setup | 03, 03b–d, 04 | DeepSeek V4.1 Flash #medium | Closed |
| [B6](../sprints/B6-permission-location.md) | Permission & location | 05, 06, 06b–d | DeepSeek V4.1 Flash #high | Closed |
| [B7a](../sprints/B7a-home.md) | Home | 07, 07b, 07c | DeepSeek V4.1 Flash #medium | Closed |
| [B7b](../sprints/B7b-explore.md) | Explore | 09, 09e | DeepSeek V4.1 Flash #medium | Closed |
| [B7c](../sprints/B7c-explore-states.md) | Explore states (no results, loading) | 09c, 09d | DeepSeek V4.1 Flash #medium | Closed |
| [B7e](../sprints/B7e-explore-filters.md) | Explore filter sheet | 09b | DeepSeek V4.1 Flash #medium | Closed |
| [B7d](../sprints/B7d-cuisines.md) | Cuisines | 08 | DeepSeek V4.1 Flash #medium | Closed |
| [B8a](../sprints/B8a-restaurant-detail.md) | Restaurant detail (Overview) | 10 | DeepSeek V4.1 Flash #medium | Closed |
| [B8b](../sprints/B8b-gallery.md) | Gallery + `_openTab` helper | 11 | DeepSeek V4.1 Flash #medium | Closed |
| [B8c](../sprints/B8c-menu-viewer.md) | Restaurant Menu tab + gallery viewer | 10b, 11b | Haiku 5.5 (Claude-only team) | Closed |
| [B8d](../sprints/B8d-no-takeaway.md) | Restaurant no-takeaway variant | 10c | Haiku 5.5 (Claude-only team) | Closed |
| [B9a](../sprints/B9a-book-table.md) | Book a table, date sheet, no tables | 13, 13b, 13c | Haiku 5.5 (Claude-only team) | Closed |
| [B9b](../sprints/B9b-booking-confirm.md) | Booking confirm, request sent, slot taken | 14, 14b, 14c | Haiku 5.5 (Claude-only team) | Closed |
| [B10a](../sprints/B10a-bookings-list.md) | My bookings list (Upcoming, Past, empty) | 19, 19b, 19c | Haiku 5.5 (Claude-only team) | Closed |
| [B10b](../sprints/B10b-booking-detail.md) | Booking detail 1 | 20, 20b, 20c | Haiku 5.5 (Claude-only team) | Closed |
| [B10c](../sprints/B10c-booking-detail-2.md) | Booking detail 2 | 20d, 20e, 20f | Haiku 5.5 (Claude-only team) | Closed |
| [B11](../sprints/B11-profile-offline.md) | Profile, log out, delete account, no connection | 27, 27b, 27c, 32 | DeepSeek-Flash high (Qoder) | Closed |
| [B12a-1](../sprints/B12a-1-takeaway-menu-loading.md) | Takeaway menu and its loading state (split of B12a: 4 screens exceed the 3-layout limit) | 15, 15d | Haiku 5.5 high (claude2) | Closed |
| [B12a-2](../sprints/B12a-2-takeaway-item-sheet-clear-cart-dialog.md) | Item sheet and clear-cart dialog (split of B12a) | 15b, 15c | Muse Spark 1.3 xhigh (autopixel) | Closed |
| [B12b-1](../sprints/B12b-1-cart-screen-16-cart-on-sample-data.md) | Cart (compact `.cline` stepper row, handoff §6; split of B12b: one screen per sprint, user decision 2026-11-09) | 16 | GPT 6 Luna high (autopixel) | Closed |
| [B12b-2](../sprints/B12b-2-empty-cart-screen-16b-cart-empty-on-samp.md) | Empty cart (split of B12b) | 16b | Haiku 5.5 high claude2 (autopixel) | Closed |
| [B12b-3](../sprints/B12b-3-long-cart-screen-16c-cart-long-on-sample.md) | Long cart (split of B12b) | 16c | Haiku 5.5 high claude2 (autopixel) | Closed |
| [B12c-1](../sprints/B12c-1-checkout-screen-17-on-sample-data.md) | Checkout (split of B12c: one screen per sprint, user decision 2026-11-09) | 17 | Sonnet 5.5 high claude2 (autopixel) | Closed |
| B12c-2 | Checkout: item unavailable (split of B12c) | 17b | Pick at plan (demo 80%) | Planned |
| B12c-3 | Checkout: no pickup slots (split of B12c) | 17c | Pick at plan (demo 80%) | Planned |
| B12c-4 | Order placed (split of B12c) | 18 | Pick at plan (demo 80%) | Planned |
| B13a | Order detail 1 (Placed, Preparing, Ready, Collected) | 21, 21b, 21c, 21d | Pick at plan (demo 80%) | Planned |
| B13b | Order detail 2 (Cancelled, cancel confirm, Not answered, Rejected) | 21e, 21f, 21g, 21h | Pick at plan (demo 80%) | Planned |
| B14a | Reviews & write review | 12, 12b, 23, 23b | Pick at plan (demo 80%) | Planned |
| B14b | Complaints: list, raise, sent, detail | 24, 24b, 25, 25b, 26 | Pick at plan (demo 80%) | Planned |
| B15a | Edit profile & saved addresses | 28, 29, 29b | Pick at plan (demo 80%) | Planned |
| B15b | Address search, pin, edit | 30, 30b, 30c | Pick at plan (demo 80%) | Planned |
| B16 | Spin to Pay & legal page | 22, 22b, 22c, 22d, 31 | Pick at plan (demo 100%) | Planned |
| B17 | Links and fixes on approved screens (handoff §7) | 10, 10b, 19, 19b, 20, 20b, 20f, 20d, 27 | Pick at plan (demo 80%) | Planned |

## 80% and 100% screens: open items
Source: `design/customer/HANDOFF-80-100.md` (31 Oct 2026). Sprint rows B12a–B17 are in the index above (Planned).

- **Check before B12:** the handoff says 42 new artboards, but its tables list 39. Find the 3 missing ones.
- **Docs to update first (dev team):** BR-30 last pickup slot rule; F-45 description limit of 1,000.
- **Pending before the 80% demo (`pending.md`):** W2b-1 (Android Back with the filter sheet open leaves the tab instead of closing it).

## Merge checkpoints to `main`
Ask the development orchestrator (through the user) to merge `track/customer-ui` into `main` after B4 and after B11. It runs `customer-app.yml` on the track branch once before each merge.

| Checkpoint | Last B sprint | Merged to main | Merge ref |
|---|---|---|---|
| 1 | B4 | 2026-10-19 (with checkpoint 2; not merged separately) | `f46f391` |
| 2 | B11 | 2026-10-19 (CI [39301347015](https://github.com/vickyparanjothi/sadath/actions/runs/39301347015) green) | `f46f391` |

## Requests to Track A
Changes this track needs in files it does not own (`AGENTS.md` files, `pubspec.yaml` packages, `analysis_options.yaml`, app ids, CI, `docs/architecture/*`, `docs/design/*`, `progress.md`, `pending.md`). Every `// AI-ASSUMPTION:` a B sprint adds is requested here for `pending.md`.

| Request | Why | Status |
|---|---|---|
| Script that exports the `KIT.md` component specimens as PNGs (e.g. `design/customer/exports/kit/<component>.png`) | Shared-widget sprints (B3, B4) have no design PNG, so `review_shots.py` and `pixel_review.py` cannot check widget galleries | Open (2026-10-17) |
| `chevron-down` icon name in `design/customer/ICONS.md` (B7b hand-added `chevron-down.svg`; `tools/import_design_icons.py` would delete it) | AppChip chevron on Explore | Open (2026-10-19) |
| `bell`, `info`, `calendar-check`, `star-filled` icon names in `design/customer/ICONS.md` (B9b generated `bell.svg`, `info.svg` from the artboards; a rerun of `tools/import_design_icons.py` deletes them and the other two) | Screen 14 rows and notice, rating stars | Open (2026-10-19) |
| Stroke-2.5 cross icon in `design/customer/ICONS.md` for the failed timeline step on 20e (`close` is stroke 1.75) | 20e Rejected timeline (B10c) | Open (2026-10-19) |
| Stroke-2 X-circle icon in `design/customer/ICONS.md` for the negative `AppBadge` (`notice` is stroke 1.75, the artboard badge X is stroke 2) | 19b Not answered / Rejected badges (B10a) | Open (2026-10-19) |
| Cuisines 08 (B7d): (1) how a cuisine tile filters Explore (all 16 open `/explore` now); (2) where the 16 cuisines come from (API / admin); (3) loading, empty and error states for 08 (design has none) | Track B did not design them | Open (2026-10-19) |
| Restaurant route (B8d): `/restaurants/:id` always shows Saffron Lane; the screen takes `restaurant`/`menu` by constructor only. Needs id lookup (API). Hours: artboard "Today 12:00 pm – 11:00 pm" vs CONTENT.md "Open until 11:00 pm" | Track B has no data source | Open (2026-10-19) |
| Install Figtree for `tools/export_design_png.py` (design PNGs use a fallback font) and loosen `shift_of` in `tools/visual_diff.py` (fractional CSS line boxes vs Flutter whole-pixel lines report false MOVED -2 px) | Every text screen fails the pixel review on anti-aliasing and 1 px rounding noise (B6: 05, 06) | Open (2026-10-18) |

## Design questions for the user
Design gaps or conflicts found while building (also list them in the sprint Report).

| Question | Screen | Answer |
|---|---|---|

## Design orchestrator — session start
Read this when a new Track B session starts.

**Role.** You are the Customer design orchestrator for Track B. You turn the HTML designs in `design/customer/` into Flutter screens with sample data (`design/customer/CONTENT.md`) behind repository interfaces, one sprint at a time, in the order of the sprint index above.
- Work only in `D:\tablebooking-customer` (branch `track/customer-ui`). Never work in `D:\tablebooking` and never touch `main`.
- Flutter is at `C:\src\flutter\bin` (3.44.1).

**Loop for each sprint:**
1. Run `git merge main` on `track/customer-ui` (`git fetch origin && git merge origin/main` once `main` is pushed).
2. **Plan.**
   - Write `docs/sprints/BN-*.md` with the Plan and the Handoff (the sections of [sprints/README.md](../sprints/README.md) → Sprint file). Keep each sprint to 30–40 minutes (user rule): at most 3 tasks and 3 layouts (a long screen counts as 2; state screens add no layout; trial from B8); split it with a/b/c if bigger. The time budget is in `/run-pixel-sprint`.
   - The Handoff read list starts with `docs/sprints/app-worker-lessons.md` (follow every rule), then `design/README.md` and the design files for the sprint's screens and components (HTML artboards, `KIT.md` sections, `components.css` classes, `CONTENT.md` rows).
   - Task sizing and briefs (from B2): at most 2 widgets per task or about 15 states; aim for under 40 worker turns (B2 T3 took 79). Use the spec's variant names, not your own; take sizes (e.g. the spinner) from the CSS. Every spec state you do not build (pressed / `:active`, `.btn--start` …) goes in the brief's "Do not build" list with the CSS line, so a skip is deliberate. When the CSS sets `fill` or `color` on an icon class, build the matching asset in the same task. Name the golden test file and folder in the brief. Take `WHERE:` lines from the repo map's "Flutter code" section (e.g. `AppButton L36-197 (label, variant, size, …)`). Run `flutter pub get` in `customer_app` before starting the runner.
   - Update this file. Create the branch `sprint/BN-*` from `track/customer-ui`.
   - Ask the user for the worker model and record it.
   - Give the user the handoff as **one plain-text line**: `You are the Worker for sprint BN of the Eatspot project. Open D:\tablebooking-customer\docs\sprints\BN-*.md and follow section 2 "Handoff" exactly. Work only on branch sprint/BN-* inside D:\tablebooking-customer. Do not merge.`
   - An OpenCode or Qoder worker gets **one fresh session per task**: the line above, plus `Build only task N of "Scope (tasks)", commit it, then stop. Fill the Report and set Status "In review" only in the last task.`
   - The Handoff's end checks are format, analyze, the Plan's test files and the planned goldens only: no full suite and no all-goldens run by the worker (`customer_app/AGENTS.md` → Commands). Every `flutter test` gets `--no-pub` and `timeout: 600000`.
3. **Review.**
   - In `customer_app/` run: `dart format --set-exit-if-changed .`, `flutter analyze`, `flutter test --no-pub --exclude-tags golden`, and `flutter test --no-pub --tags golden`. These are the only full-suite and all-golden runs of the sprint.
   - Read the code.
   - Visual review per screen (see "Team and visual review"): `python tools/review_shots.py BN <golden test files>`, then `python tools/pixel_review.py BN <golden test files>` (Opus reviewer, Sonnet fixer for each FAIL, then `review_shots.py` again). Design PNGs are git-ignored: run `python tools/export_design_png.py design/customer` once per session (needs Chrome and Pillow). Workers often write "matches" when it does not: the diff numbers decide.
   - Fix the findings yourself and fill section 4. Re-plan after two failed reviews.
4. **Close.** Ask the user first. Then:
   - Merge `--no-ff` into `track/customer-ui` (push only when the user asks; the remote has CI limits).
   - Fill section 5 Closure.
   - Update `docs/sprints/app-worker-lessons.md`: add or extend a rule for each new verified finding (max 30, one line, sprint ids; rules in its header).
   - Update this file.

**Checkpoints.** After B4 and B11, tell the user "track/customer-ui is ready to merge to main".

**You own only:** `customer_app/lib`, `customer_app/test`, `customer_app/assets`, `docs/sprints/B*.md`, `docs/sprints/app-worker-lessons.md` (shared with Track C: add rules, never remove Track C's) and this file.
- Never edit `design/`, `backend/`, `restaurant_app/`, other docs, `AGENTS.md` files, `pubspec.yaml` packages, `analysis_options.yaml`, app ids or CI files.
- Put requests for other files in "Requests to Track A".
- Never run backend tests.
- Never delete files you did not create.
- Commit messages: `BN: <what changed> (CA-xx)`.

**Product rules that apply to every screen** (root `AGENTS.md`, `customer_app/AGENTS.md`):
- The dev docs win over the design, except the designer overrides in `docs/design/design-system.md` → "Mobile apps".
- Customers never pay in the app: no payment UI.
- Show what the API returns; on fakes, the values come from `CONTENT.md`. Never invent sample values.
- Every data screen has loading, empty, error with retry and content states; build the states the design has, flag the missing ones.

**Reply style.** Short and simple.
