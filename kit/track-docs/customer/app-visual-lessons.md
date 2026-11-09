# Visual lessons — Tracks B and C (what the pixel review caught)

Mistakes DeepSeek made that the visual review (`tools/pixel_review.py`) found and a fixer had to correct. Every worker brief includes the rules that apply, and every fixer prompt (`pixel_review.py`) includes this whole file. General Flutter build rules stay in [app-worker-lessons.md](app-worker-lessons.md); do not repeat them here.

The B or C orchestrator updates it at each closure (`/run-pixel-sprint` step 8): read only the FAIL review notes and the fixer replies, skip anti-aliasing and moves under 2 px (noise, not mistakes), and add each real mistake as one rule with the sprint id. **At most 30 rules**, one line each; merge similar rules; remove a rule after about 10 sprints without the mistake.

## Rules
1. Size every icon from the artboard's own class (`.icon--md` 20, `.icon--lg` 24, `.iconbtn .icon` 24), not the shared widget's default; add a size parameter to the widget if it lacks one (B6).
2. Build the component the artboard uses, not a look-alike: a `.input` stand-in is `--input-h` 52, a `.searchbar` is `--control-h` 48 (B6).
3. Use the icon the artboard draws (its `<use href>` / `ICONS.md` name), not the widget's tone or status default (B6).
4. A screen's root is `Scaffold` or `Material`, never a bare `ColoredBox`: without it every `Text` gets the red monospace fallback with a yellow double underline (B6).
5. A CSS focus or error ring sits outside the border box: stroke it with `BorderSide.strokeAlignOutside`, or it covers the field's own hairline (B5a).
6. Links inside body text (`.link`) are `primaryText`, semibold and underlined with an explicit `decorationColor`; build them as their own spans, never as plain text (B5a).
7. A negative CSS margin is an `OverflowBox` (or a matching negative padding of the parent), not `Transform.translate`: translate keeps the layout width (B3a).
8. A fixed-height row or title (`min-height`, line-height × font-size) gets its height from the tokens, so the elements under it start at the design's y (B6).
9. A `%` width inside a padded rail (`.offer`, `.skel-offer`: `calc(100% - --offer-peek)`) is a share of the rail's track (screen − 2 × `--gutter`), not of the screen: the next slide must peek at the right edge as in the artboard (B7a).
10. Fixer: if you reach your step limit before a fix is tested, commit nothing and say "no fix"; never blame the design export without checking its date against the HTML (B7a).
11. An inline flex child with no `flex-grow` in the CSS (`.rcard__cuisine`) is `Flexible`, not `Expanded`: the next item follows it instead of sitting at the edge (B7a).
12. A CSS container `gap` sits between every pair of children: count them all, also the last one before the foot (`.rcard__body`, B7a); take each gap from the element's real parent in the HTML, not the spec's grouping: a `.slots` rail that is a sibling of its heading's `.section` gets `.screen__body`'s `--gap-section` 32, not the section's 12 (B12c-1).
13. CSS `linear-gradient(135deg)` is a 45° line of length `(w+h)/√2` through the centre; use a `GradientTransform`, not `topLeft`→`bottomRight` (B7a).
14. A foot button takes every rule of its parent selector: `flex: 1` (`.btn--primary` next to a text button) is `block: true` and always gets a callback, or it renders disabled (B7e); `.sheet-panel__foot > .btn--primary { padding: 6px 12px }` replaces the 20 px `.btn` side padding, so pass `AppButton(padding:)` or a split label/price sits 8 px inward (B12a-2).
15. On a long page, do not chase half-pixel line-height drift (19.5/22.5 px rounds differently in Flutter and Chrome): fix real defects (sizes, clips, fills) and accept a few px at the page end (B8a).
16. `AppBottomSheet(bleedBody: true)` sized to the screen: the bleed `OverflowBox` needs `fit: OverflowBoxFit.deferToChild`, or the sheet fills the cap with empty white (B9a, fixed in the shared widget).
17. Copy the artboard's markup, not the spec's guess: `.btn-reason` under Continue has no icon in 13c; open the HTML line before adding an icon (B9a).
18. A flex label row's height follows the inherited line-height (1.5 body), so a 3 px shortfall in a label shifts every row under it (B9a); a title token reused for a row whose CSS sets no line-height (`.sumrow--total` on `AppText.title3` 1.3) needs `height: AppText.body.height` (B12b-1).
19. A text token (`AppText.footnote`, `.caption`) keeps its CSS letter spacing; when the artboard class sets none (`.btn-reason`), add `letterSpacing: 0` (B9b, C7 plans footer hint wrapped to 3 lines; B12b-1 `.sumrow__note` GST note on footnote).
20. When a design-reader spec gives a px value that differs from `components.css` (`.badge--lg` 13 vs 15), build the CSS value and flag it; the reviewer measures the artboard (B10c).
21. `.chip` sets no letter spacing: `AppChip` label uses `letterSpacing: 0`, or chip rows run 2-3 px wide and wrap early (C8).
22. A Flutter `TextField` reserves ~3 px at the line end for the caret; `AppInputBox` area uses right padding 13 so text wraps where the browser does (C8).
23. An inline tag or icon in a text line uses `PlaceholderAlignment.baseline` with `TextBaseline.alphabetic`, and a text on the caption token sets weight and `letterSpacing` from its CSS rule, or it sits 1 px off or looks heavier (C8b).
24. A list row with a hairline divider is 56 px including the hairline (`min-height` 56 minus 1 on divided rows); a plain 56 min-height plus the border makes 57 and every row below drifts (C10b).
25. A row holding a shared control with a larger hit area (`AppSwitch` 52 x 48) is sized by the design, not the control: give the control a slot of its design height (32 px, `OverflowBox` with an explicit width) and a row/heading `minHeight` from CSS line-height arithmetic (C11).
26. A shared button icon (20 vs CSS 24) or dialog body line rounding (3 lines 69 vs 67.5) moves labels 2-3 px; do not fix per screen: add a Track A request and accept it under 3 px (C11b).
27. Copy the artboard's exact characters (straight `'` vs curly `’`) into the brief and the tests; a state badge that is white on a tinted panel needs a `background` override on `AppBadge`, not the tone container (C12).
28. A row list in a 402 px frame follows the shared `AppDenseRow` breakpoint (390 px): never force `narrow: false`; and pump the golden at the artboard's page height (917 px), not the canvas default, or the size check fails (C12b).
29. An app bar title (and its subtitle) sits where the app bar's title slot puts it: add no left padding of your own, and check the sibling state screen (loading, empty) for the same copy; a 12 px indent shifted the title on 15 and 15d (B12a-1).

## First-pass score
One row per sprint, from `review/<sprint>/review-summary.md` ("First pass"). If the FAIL share does not fall over sprints, the rules are not working: rewrite the vague ones.

| Sprint | First pass FAIL | Screens | Note |
|---|---|---|---|
| B5a | 2 | 3 | old diff (text noise counted) |
| B6 | 5 | 5 | old diff (text noise counted) |
| B7e | 1 | 5 | Opus reviewer; button state (disabled look, not full width) |
| B7a | 3 | 3 | new diff; summary said 1/3 (second run); real catches: missing near label, banner width (orchestrator) |
| B7b | 2 | 2 | no DeepSeek mistake: page 2 px longer and 0.5 px/card line-height drift (both now ignored by the tools) |
| B7c | 0 | 2 | 09c and 09d matched 0.0% on the first pass |
| B7d | 0 | 1 | Opus reviewer; no fixer needed |
| B8a | 1 | 1 | Opus; line-height drift over long page, 1 fixer round |
| B8b | 0 | 1 | Opus; 11-gallery 0.0% on the first pass, no fixer |
| B8c | 0/2 | 10b, 11b | Haiku 5.5 team; 10b 0.4%, 11b 0.03%, no fixer |
| B8d | 0/1 | 10c | Haiku 5.5 team; 10c 0.11%, no fixer |
| B9a | 3/3 | 13, 13b, 13c | Haiku 5.5 team; 13 slot label height, 13b shared sheet fills screen, 13c extra icon; 1 Sonnet fixer round each, all PASS |
| B9b | 1/3 | 14, 14b, 14c | Haiku 5.5 team; 14c reason line letter spacing (shared `AppButton`), orchestrator one-line fix, all PASS |
| B10a | 1/3 | 19, 19b, 19c | Haiku 5.5 team; 19b negative badge icon stroke 1.75 vs 2 (Track A icon, not a build mistake); no fixer |
| B10b | 1/3 | 20, 20b, 20c | Haiku 5.5 team; 20c 2 px line-height rounding in the proposal times row, accepted; no fixer |
| B10c | 2/3 | 20d, 20e, 20f | Haiku 5.5 team; 20e failed-step cross stroke 2.5 (Track A icon), 20d 8 px line-height band; 20f PASS; no fixer |
| B11 | 0/4 | 27, 27b, 27c, 32 | DeepSeek-Flash high (Qoder); 27 0.24%, 27b 2.70%, 27c 4.49%, 32 0.00%, no fixer |
| C6 | 2/4 | 01, 02, 03, 03b | DeepSeek-Flash high (Qoder); 03 0.14%, 03b 0.16% consent-link underline offset (Flutter has none), accepted; fixer round reverted |
| C6b | 0/4 | 04, 05, 05b, 05c | DeepSeek-Flash high (Qoder); all 0.0-0.01% on the first pass, no fixer |
| C7 | 2/4 | 07, 07b, 09, 09b | DeepSeek-Flash high (Qoder); 07/07b hint wrapped (letter spacing), fixed round 1; 09b 1.95% shared `AppCheckItem` drift, accepted |
| C8 | 2/2 | 10, 10d | DeepSeek-Flash high (Qoder); chip label letter spacing and text-area caret reserve (shared widgets), fixed round 1 |
| C8b | 2/2 | 10b, 10c | DeepSeek-Flash high (Qoder); 10b Cover tag 1 px off baseline, 10c credit chip weight and tracking, fixed round 1 |
| C9 | 0/2 | 11, 11b | DeepSeek-Flash high (Qoder); both PASS first pass, no fixer round |
| C9b | 0/2 | 11c, 11d | DeepSeek-Flash high (Qoder); both PASS first pass (0.0% and 0.09%), no fixer round |
| C10 | 0/3 | 12, 12b, 12c | DeepSeek-Flash high (Qoder); 0.04%, 0.0%, 0.14%, all PASS first pass, no fixer |
| C10b | 1/2 | 13b, 13 | DeepSeek-Flash high (Qoder); 13b 0.05% PASS; 13 rows 57 px instead of 56 (hairline), fixed round 1 |
| C11 | 1/2 | 14, 14b | DeepSeek-Flash high (Qoder); 14 rows 94 px (switch hit area) and 1 px line-height drift, fixed round 1; 14b 0.00% |
| C11b | 2/2 | 15, 15b | Haiku 5.5 (Claude-only team); 15 0.27% shared `AppButton` icon 20 vs 24; 15b 2.05% shared `AppDialog` body rounding, hint hidden behind dialog; both open as Track A requests |
| C12 | 3/3 | 16, 16b, 16c | DeepSeek-Flash high (Qoder); badge background (tone container instead of white) and curly vs straight apostrophe in titles; 0.03%, 0.04%, 0.01% after fixes |
| C12b | 1/2 | 17, 17b | DeepSeek-Flash medium (Qoder); 17 forced wide row layout (page 874 px vs 917) and golden pumped at 874 px, fixed round 1 + own fix, 0.24%; 17b 0.03% |
| C13 | 0/4 | 18, 18b, 19, 19b | DeepSeek-Flash high (Qoder); 18 3.0% shared `AppRequestCard` inside border, accepted; others 0.0-0.02%, no fixer |
| C13b | 0/3 | 18c, 18b, 18 | DeepSeek-Flash high (Qoder); all PASS, 0.0%; 18 3.0% shared `AppRequestCard` border accepted, no fixer |
| C14 | 0/2 | 24, 20 | DeepSeek-Flash high (Qoder); both PASS, 0.01% and 0.13%, no fixer |
| C15 | 0/3 | 27, 28, 30 | DeepSeek-Flash high (Qoder); all PASS, 0.06%, 0.07%, 0.29% (text/edge drift), no fixer |
| B12a-1 | 2/2 FAIL | 15, 15d | Haiku 5.5 high (manual trial; 12 px app bar title indent on both) |
| B12a-2 | 1/2 FAIL | 15b, 15c | Muse Spark 1.3 Contributor xhigh |
| B12b-1 | 1/1 FAIL | 16 | GPT 6 Luna high (Deep AI Code) |
| B12b-2 | 0/1 FAIL | 16b | Haiku 5.5 high (claude2) |
| B12b-3 | 0/1 FAIL | 16c | Haiku 5.5 high (claude2) |
| B12c-1 | 1/1 FAIL | 17 | Sonnet 5.5 high (claude2) |
