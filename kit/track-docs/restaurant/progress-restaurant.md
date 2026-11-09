# Progress — Track C (Restaurant app static UI)

Owned by the **Restaurant design orchestrator** ([ADR-009](../decisions/ADR-009-app-tracks.md), [sprints/README.md](../sprints/README.md) → Three tracks). Track A status: [progress.md](progress.md). Track B (Customer app), whose loop this track copies: [progress-customer.md](progress-customer.md).

## Current status
- **Branch:** `track/restaurant-ui` in worktree `D:\tablebooking-restaurant` (created 2026-10-17; C1 merged in 2026-10-18).
- **Design:** imported read only into `design/restaurant/` on 2026-10-18 (batch 1: 22 screens, 47 artboards, RA-xx). C sprints planned in [demo-50.md](demo-50.md) → Track C; C1 (Flutter setup) built by Track A and closed.
- **Active sprint:** none. **Next:** C16. C16–C21 are batch F (80% and 100% demo, imported 2026-10-31; read `design/restaurant/HANDOFF-80-100.md` first; planned 2026-11-01, run in order). **Blocked by:** nothing.
- The Restaurant design reuses the Customer design system (`design/customer/design-tokens.css`, `KIT.md`); C sprints copy Customer widgets only after an ADR allows a shared Dart package (`restaurant_app/AGENTS.md`), otherwise they rebuild them in `restaurant_app/`.

## Team, visual review and the runner
Run each C sprint with `/run-pixel-sprint` in `D:\tablebooking-restaurant` (the skill picks Track C from the folder). Same team, screenshots, runner and cautions as [progress-customer.md](progress-customer.md) → "Team and visual review", with these changes:
- Orchestrator: Sonnet 5.5, effort medium, Claude Code in `D:\tablebooking-restaurant`; merges into `track/restaurant-ui` after the user's `approve CN`.
- Worker: the same DeepSeek model string as Track B uses. Reviewer (Opus medium) and fixer (Sonnet high): headless on the main Claude account, as in Track B (`pixel_review.py`). Worker `#medium`; the orchestrator writes `#high` in the Sprint index "Worker model" column when it plans a big sprint.
- Paths: `tools/review_shots.py CN …` and `tools/pixel_review.py CN …` use `restaurant_app/` and `design/restaurant/` (the C letter picks them). Test paths are relative to `restaurant_app/`. Design PNGs first: `python tools/export_design_png.py design/restaurant`. Review images go to `review/CN/`.
- Runner plan `$TEMP/eatspot-oc-CN-plan.json`: `"verify_cwd": "restaurant_app"`, `allowed` globs `restaurant_app/lib/**`, `restaurant_app/test/**`, `after` steps with `"cwd": "restaurant_app"`.
- Widget sprints C2–C5 have no screens: no PNG export, `review_shots.py` or `pixel_review.py`; the user compares the gallery goldens with `design/restaurant/components/specimen.html`.

**Planning rules (from B2 and B3a):**
- Max 2 widgets or 15 states per task (~40 worker turns). B2 T3 had 3 form fields and took 81 turns.
- A sprint runs 30–40 minutes at most (user rule): max 3 tasks and 3 layouts (a long screen counts as 2; state screens add no layout; trial from B8). Split bigger C rows into a/b when planning. Time budget: `/run-pixel-sprint`.
- Gallery goldens go in `test/shared/*_golden_test.dart`, not a new folder (`expectScreenGolden` resolves `../goldens/` from the test file).
- Run `flutter pub get` once before the first `--no-pub` test run of a sprint.
- List intentional skips (`:active`, a state the design does not show) in the brief's "Do not build", with the CSS line.
- A CSS fill or colour override on an icon means the icon asset is built in the same task.
- A negative CSS margin is an `OverflowBox` (or a matching negative padding of the parent), not `Transform.translate`: translate keeps the layout width.
- Every task's Report has the red run, the mutation count, `VERIFY:` as the last line and start / end times.

## Sprint index
| Sprint | Title | Screens | Worker model | Status |
|---|---|---|---|---|
| [C1](../sprints/C1-restaurant-flutter-setup.md) | Flutter setup + design check (built by Track A) | — | Development orchestrator | Closed |
| [C2a](../sprints/C2a-shared-controls-1.md) | Shared widgets 1a — buttons, tags, chips, switch | — | DeepSeek-Flash high (Qoder) | Closed |
| [C2b](../sprints/C2b-shared-controls-2.md) | Shared widgets 1b — text, phone, OTP, ABN fields | — | Haiku 5.5 (Claude-only team) | Closed |
| [C3](../sprints/C3-shared-frame-content.md) | Shared widgets 2 — frame, content, dense rows, stat tile | — | Haiku 5.5 (Claude-only team) | Closed |
| [C3b](../sprints/C3b-shared-frame-content-2.md) | Shared widgets 2b — hours, holiday, table, stock, reorder rows, suspended card, list box, profile header | — | Haiku 5.5 (Claude-only team) | Closed |
| [C4](../sprints/C4-shared-overlays-states.md) | Shared widgets 3 — overlays and states | — | DeepSeek-Flash high (Qoder) | Closed |
| [C5](../sprints/C5-owner-widgets.md) | Owner widgets | — | DeepSeek-Flash high (Qoder) | Closed |
| [C6](../sprints/C6-start-welcome-register.md) | Start, welcome & register (04 login, 05 OTP: C6b) | 01, 02, 03 | DeepSeek-Flash high (Qoder) | Closed |
| [C6b](../sprints/C6b-login-otp.md) | Login & OTP | 04, 05, 05b, 05c | DeepSeek-Flash high (Qoder) | Closed |
| [C7](../sprints/C7-plans-setup.md) | Choose plan & setup checklist | 07, 07b, 09, 09b | DeepSeek-Flash high (Qoder) | Closed |
| [C8](../sprints/C8-profile-details-cuisines.md) | Restaurant profile: details & cuisines | 10, 10d | DeepSeek-Flash high (Qoder) | Closed |
| [C8b](../sprints/C8b-profile-photos-address.md) | Restaurant profile: photos & address | 10b, 10c | DeepSeek-Flash high (Qoder) | Closed |
| [C9](../sprints/C9-hours-edit-day.md) | Opening hours & edit-day sheet | 11, 11b | DeepSeek-Flash high (Qoder) | Closed |
| [C9b](../sprints/C9b-holidays-booking-settings.md) | Holidays & booking settings | 11c, 11d | DeepSeek-Flash high (Qoder) | Closed |
| [C10](../sprints/C10-tables.md) | Tables | 12, 12b, 12c | DeepSeek-Flash high (Qoder) | Closed |
| [C10b](../sprints/C10b-categories.md) | Menu categories | 13, 13b | DeepSeek-Flash high (Qoder) | Closed |
| [C11](../sprints/C11-menu-items.md) | Menu items | 14, 14b | DeepSeek-Flash high (Qoder) | Closed |
| [C11b](../sprints/C11b-item-form.md) | Item form & delete | 15, 15b | Haiku 5.5 (Claude-only team) | Closed |
| [C12](../sprints/C12-approval-status.md) | Approval status | 16, 16b, 16c | DeepSeek-Flash high (Qoder) | Closed |
| [C12b](../sprints/C12b-dashboard.md) | Dashboard | 17, 17b | DeepSeek-Flash medium (Qoder) | Closed |
| [C13](../sprints/C13-requests-bookings.md) | Booking requests & bookings | 18, 18b, 19, 19b | DeepSeek-Flash high (Qoder) | Closed |
| [C13b](../sprints/C13b-reject-sheet.md) | Reject sheet | 18c | DeepSeek-Flash high (Qoder) | Closed |
| [C14](../sprints/C14-detail-more.md) | Booking detail & More | 20, 24 | DeepSeek-Flash high (Qoder) | Closed |
| [C15](../sprints/C15-profile-offline.md) | Profile, edit profile & no connection | 27, 28, 30 | DeepSeek-Flash high (Qoder) | Closed |
| C16 | Notifications permission & payment result (+ 05 Verify → 06) | 06, 08, 08b, 08c | Pick at plan (demo 80%) | Planned |
| C17a | Order requests, reject sheet & orders list | 21, 21b, 21c, 22, 22b | Pick at plan (demo 80%) | Planned |
| C17b | Order detail, ready, cancel sheet (`.btn--text-danger`, handoff §6) | 23, 23b, 23c, 23d | Pick at plan (demo 80%) | Planned |
| C18a | Booking sheets: change slot & cancel reason (+ 20 links) | 20d, 20e | Pick at plan (demo 80%) | Planned |
| C18b | Subscription & change plan sheet | 25, 25b, 25c, 25d | Pick at plan (demo 80%) | Planned |
| C19 | Payment history & dashboard expired / suspended | 26, 26b, 17c, 17d | Pick at plan (demo 80% (17c, 17d: 100%)) | Planned |
| C20 | Delete account & legal page | 27c, 29 | Pick at plan (demo 100%) | Planned |
| C21 | Edits to approved screens (handoff §7); 18c reject sheet to a typed reason (user decision 2026-10-31) | 05, 07, 17, 17b, 18, 18b, 18c, 19, 19b, 24, 27 | Pick at plan (demo 80%) | Planned |

## 80% and 100% screens: open items
Source: `design/restaurant/HANDOFF-80-100.md` (batch F, 31 Oct 2026). Sprint rows C16–C21 are in the index above (Planned).

- **Decided (C21):** 18c reject sheet uses a typed reason (user decision 2026-10-31).
- **Open before building:** suspended dashboard text (no reason in the docs); delete account destination (Welcome, as Log out); plan prices stay pending (P-02).
- **Pending before the 80% demo (`pending.md`):** W6a (signed-in owner sent to `/plans` gets Back to `/otp` and no Log out); W6c, W6e (unsaved edits lost when leaving a page); W6d (photos with no cache, `cached_network_image`); W8d (More's Subscription row has no destination).

## Merge checkpoints to `main`
After C5 and after C15 (Track A merges `track/restaurant-ui` into `main`, after asking the user).

| Checkpoint | Last C sprint | Merged to main | Merge ref |
|---|---|---|---|
| 1 | C5 | 2026-10-20 (CI [restaurant-app](https://github.com/vickyparanjothi/sadath/actions/runs/39386307781) and [customer-app](https://github.com/vickyparanjothi/sadath/actions/runs/39386311666) green on `main`) | `fdb4c08` |
| 2 | C15 | 2026-10-21 (CI [restaurant-app](https://github.com/vickyparanjothi/sadath/actions/runs/39543603716) and [customer-app](https://github.com/vickyparanjothi/sadath/actions/runs/39543607968) green on `main`) | `9583288` |
| 2 | C15 | — | — |

## Requests to Track A
| Request | Why | Status |
|---|---|---|
| Redraw icons `clock`, `notice`, `lochead-place` at stroke 2 (now 1.75) | `specimen.html` draws badge and chip icons at stroke 2 (C2a flags) | Done 2026-10-20: hand-made `clock-s2`, `notice-s2`, `lochead-place-s2` (stroke 2) used by `AppBadge`, `AppStatusBadge`, `AppChip`; `valid-check` (stroke 1.75, C2b) used by the text and ABN fields' valid icon; goldens c2a-chip-switch, c2a-tags, c2b-fields, c2b-phone-abn, c4-skeleton-badges refreshed. `tools/import_design_icons.py` wipes the folder, so a re-import deletes these four |
| "Propose new time" is cut at 320 in `AppStatusActionBar` (134 px button, label needs 133.5 px + padding): pick a shorter label or let the pair wrap | C5 open item; the design's under-300 px rule does not fit either | Decided 2026-10-21 (AS-41): label "New time"; W8 builds it |
| `AppCheckItem` rows run about 0.4 px short each (3 px over six rows; 09b 1.95% diff): check the row height / line-height against `.checkitem` | C7 flag; reviewer PASS, sub-2 px per row | Open |
| `AppAppBar` back spoken label is hard-coded "Back"; 11-hours design says "Back to setup" (add a `backLabel` option) | C9 flag; minor accessibility text | Done 2026-10-20: `AppAppBar(backLabel:)`, default "Back"; 11-hours says "Back to setup" |
| Rename `assets/icons/add-address.svg` to a plain `plus` (the glyph is used for "Add time range" in 11b, "Add holiday" in 11c and the stepper plus in 11d; the stepper wants stroke 2) | C9 flag; `tools/import_design_icons.py` owns the folder | Open |
| Stepper ranges (prep 10 to 60 step 5, booking length 30 to 180 step 15) are marked "invented" in the 11d artboard: confirm real limits | C9b open item | Decided 2026-10-21 (AS-39): keep the design ranges as server settings; W6 |
| `AppAppBar` back label "Back to opening hours" for 11c/11d (same `backLabel` request as 11-hours) | C9b flag | Done 2026-10-20: `backLabel: 'Back to opening hours'` on 11c and 11d |
| `AppAppBar` back label "Back to setup" for 12 and 12b (same `backLabel` request) | C10 flag | Done 2026-10-20: `backLabel: 'Back to setup'` on 12 and 12b |
| "Change categories" is cut at 320 in the 13b action bar pair (label 141 px natural, 110 px content; the 300 px container rule does not fit either): pick a shorter label or let the pair wrap | C10b flag | Decided 2026-10-21 (AS-41): label "Categories"; W8 builds it |
| `AppAppBar` back label "Back to setup" for 13b (same `backLabel` request) | C10b flag | Done 2026-10-20: `backLabel: 'Back to setup'` on 13 and 13b (one screen) |
| `AppListBox(label:)` draws the label flush against the box; the `.stack--tight` 8 px gap is missing (MoreScreen composes its own label) | C14 flag | Open |
| `AppListRow` has no button semantics (`Semantics(button: true)`) for tappable rows | C14 flag | Open |
| `AppButton` has no `pair` / `compact` option (15 px, 0 tracking under 300 px) for `.btn-row` pairs | C14 flag (B10b rule) | Open |
| `AppBottomNav` Menu tab uses ICONS.md `menu`; the 24-more artboard nav draws a different Menu path (not visible in the review) | C14 flag | Open |
| `core/format/` has no combined "Thu 15 Oct, 8:05 pm" day + time helper | C14 flag | Open |
| `AppTextField` has no `autofillHints` option (artboard 28 sets `autocomplete=name/email`) | C15 flag | Open |
| Log out (27b confirm), Delete account confirm, Terms of use and Privacy policy pages have no screens or destinations yet | C15 open item | Decided 2026-10-21 (AS-43): copy Customer 27b / 27c dialogs; Terms and Privacy open a web page; W8 builds and wires them |
| DESIGN.md names the offline screen CA-32; artboard and SCREEN_INDEX say RA-28; the CA id of 27 Account is missing | C15 open item | Decided 2026-10-21 (AS-42): RA-28; designer to confirm |
| `AppSheet` has no fixed lede slot: the lede of the 13 sheet scrolls with the list, the design keeps it fixed | C10b flag | Open |
| Seat range 1 to 20 of the table sheet stepper is not designed: confirm real limits | C10 open item | Decided 2026-10-21 (AS-39): seats 1–20 as a server setting; W7 |
| Add the `table` glyph (used by `assets/icons/table.svg`, 12b empty state) to ICONS.md | C10 flag; the import tool does not know it | Open |
| `AppAppBar` back label "Back to setup" for 14 and 14b (same `backLabel` request) | C11 flag | Done 2026-10-20: `backLabel: 'Back to setup'` on 14 and 14b |
| `AppListRow` chevron is 20 px (`iconMd`) but `.row__chev` is a plain `.icon` = 24 px (components.css l.1271): confirm which the design means | C11 flag (Menu categories row); reviewer PASS | Done 2026-10-20: the KIT specimen and 24/27 draw `.icon--md row__chev` (20), screens 10, 11, 11b and 14 a plain `.icon` (24): new `chevronSize` (default 20), 24 on 10 and 14; goldens 10, 14 |
| `AppButton` leading/trailing icons draw at `iconMd` (20) but `.btn .icon` is 24 px: labels of 'Change photo' and 'Delete item' sit about 3 px left (15). Changing it globally breaks 13 goldens of C9/C10 screens, so each needs a per-button size option | C11b review FAIL 15 | Done 2026-10-20: new `iconSize` (default 20), 24 on 15's Change photo and Delete item; golden 15 |
| `AppListRow` titles/subs round down (22.4, 18.2): switch rows 62/63/63/63 vs design pitch 63.5, switches up to 1.5 px high by row 4 (15) | C11b flag | Done 2026-10-20: Flutter rounds every line to a whole px; one-line titles and subs get a min height of 22.4 / 18.2, so rows are 62.6 (+1 hairline); goldens 10, 11, 11d, 12c, 14, 15, c3-content, c3b-cards |
| `AppDialog` body text of 3 lines is 69 px vs design 67.5 (line rounding): buttons about 2 px low (15b) | C11b review FAIL 15b | Done 2026-10-20: the text box is lines x 22.5 and the 23 px Flutter lines overflow it evenly; panel and buttons at the design's y; goldens 15b, c4-overlays |
| `AppAppBar` back label "Back to menu" for 15 (same `backLabel` request) | C11b flag | Done 2026-10-20: `backLabel: 'Back to menu'` on 15 |
| `AppSwitch` reserves a 48 px hit area, so `AppMenuRow` is 94 px instead of the design's 89.4: give `AppSwitch` a compact option (C11 works around it in the screen) | C11 flag | Done 2026-10-20: `AppSwitch(compact: true)` lays out 52 x 32; 14 uses it instead of the OverflowBox slot (golden unchanged); 12c and 15 still have the slot |
| Menu 14: artboard shows 10 items in 5 groups but the header says 38 items in 8 categories; item rows and Add item have no designed destination except Butter chicken; empty-state trigger (zero items vs zero active) and `max-width: 32ch` px are undecided | C11 open items | Decided 2026-10-21 (AS-40): API counts, full grouped list, item tap opens Edit item, empty at 0 items; W7 |

## Design questions for the user
| Question | Screen | Answer |
|---|---|---|

## Design orchestrator — session start
Same loop and ownership as [progress-customer.md](progress-customer.md) → "Design orchestrator — session start", with: worktree `D:\tablebooking-restaurant`, branch `track/restaurant-ui`, sprints `docs/sprints/CN-*.md` on `sprint/CN-*`, app folder `restaurant_app/`, design `design/restaurant/`, workflow `restaurant-app.yml`, commit messages `CN: <what changed> (RA-xx)`.
