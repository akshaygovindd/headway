# Redesign review, 2 Dec 2026

Replaces the earlier review of this redesign, which ran in a sandbox against main@1d9b055 (the old
design) with no access to the API and is void. This one was run on the local checkout, HEAD 9e7e8b2
(contains the redesign), built against the live API
(`https://zwapm6y771.execute-api.us-east-1.amazonaws.com`, release 7f97a6da, exported 10:26 ET,
newest data 09:50 ET) and served with `next start` on port 3977, against the live old site
`https://headway-boston.vercel.app` (commit 1d9b055). Chromium via Playwright, axe-core
(wcag2a/aa, wcag21a/aa, best-practice). Read-only: nothing was fixed, pushed or deployed.
Screenshots: `.local/redesign-review/old-*` and `new-*` (git-ignored), 375 and 1440 px. Raw results:
`shots.json`, `inter1.json`, `inter2.json`, `pop.json`, `red.json` in the same folder.

## Resolutions (after this review)

| Finding | Resolution |
|---|---|
| (a) Lines pill | Wording is now "7 of 8 lines with a reportable figure". The pill is a disclosure that says what counts and names each line left out with its reason ("Red Line: spacing figure withheld, 43% coverage, below 50%"). The count is still the primary figure's `shown()` rule, so it agrees with the cards. METRICS.md ("How the site shows them") records why it differs from the API line summary. `src/lib/reportable.ts`, tests in `test/reportable.test.ts` and `test/home.test.tsx`. |
| (b) "~20 s" | Every popover for a "~20 s" figure has a "Timing precision" section: "Below our ±20 s timing precision; the measured median was N s." N is the API's median (`data-floor`, rounded to one decimal for display only). Test in `test/popover.test.tsx`. |
| (c) 375 px header | Row 1: Headway and the pill; row 2: the five links in one row, each at least 44 x 44 px, none cut off; header 133 -> under 100 px. The pill always carries a word: fresh, delayed, stale, unknown, and "checking" in the server HTML until the browser has its clock. Tests in `e2e/keyboard.spec.ts`, `e2e/phone.spec.ts`, `test/asof.test.tsx`. |
| (d) Phone sheet focus | Closing the sheet (Escape or Close) returns focus to the tapped list row, or to the bar when it was a bar. Test in `e2e/keyboard.spec.ts`. |

Sections 1-9 below are the review as run on 9e7e8b2, before these fixes.

## Result

The redesign works against live data: 0 axe violations on 14 pages x 2 widths x 2 sites, no
horizontal scroll, no console errors, all numbers checked match the API. Three of the specific
items fail or only half pass: (a) the "N of 8 lines measured" pill is not the API's line-summary
field and its wording does not say what it counts; (b) popovers do not explain the "~20 s" floor;
(c) the 375 px header orphans "GitHub" on a third row and the pill has no status word when data is
fresh. Details and recommendations below.

## 1. Pages: screenshots, axe, scroll, console (old and new, 375 and 1440)

Pages: `/`, `/lines/{Red, Orange, Blue, Green-B, Green-C, Green-D, Green-E, Mattapan}`, `/pipeline`,
`/slow-zones`, `/accessibility`, `/how-we-measure`, and a 404 (`/no-such-page`). 14 pages x 2
widths x 2 sites = 56 loads.

| Check | Old | New |
|---|---|---|
| HTTP status | 200 (404 for the 404 page) | same |
| axe violations | 0 on all 28 | 0 on all 28 |
| Horizontal scroll | none on all 28 | none on all 28 (also none on the home with every disclosure open) |
| Exactly one `h1` | all | all |
| "Data unavailable" text | none | none |
| Console errors/warnings, failed requests | 0 (the 404 page logs the one expected 404 resource) | same |

Header height at 375 px: old 178 px (8 links, no pill), new 133 px (5 links + pill).

## 2. Home: network segments (1440 px, 8 lines, 24 segments: first, middle, last of each line)

| Check | Result |
|---|---|
| Hover shows a tooltip | 24 of 24 |
| Focus shows the same text | 24 of 24 identical to hover |
| Tooltip within the viewport | 24 of 24 |
| Escape closes the tooltip (hover and focus), focus stays | 24 of 24 |
| Enter and click open the detail panel with "Explore <line> ->" to the right line | 24 of 24 |
| Escape closes the panel and returns focus to the segment | 24 of 24 |
| `aria-describedby` and `aria-label` present | yes |

Phone sheet (375 px, touch, tap on one segment of each of the 8 lines, via the "Stretches of the
<line>" disclosure): 8 of 8 open a bottom sheet 375 px wide, 344-372 px tall at the bottom of an 800 px
screen with name, 24 h and 7 d figures, and "Explore <line> ->"; Escape closes it 8 of 8.
**Focus does not return to the tapped segment after Escape on the phone (0 of 8)** (keyboard
return works at 1440 px, 24 of 24). On the phone the bars themselves are not controls; the list is.

## 3. Tab stops on the home (1440 px, 67 stops in total)

- 0-8: skip link, brand, Lines, Pipeline, Accuracy, Methodology, GitHub, "How we measure", GitHub
  (hero). GitHub is a stop twice, 3 stops apart.
- 9-24: 8 line names, each followed by exactly one network stop (roving tabindex): 16 stops for the
  network, not 8 + 148 segments.
- 25-40: line cards, one link plus one button each: 8 links + 8 buttons (Red's says "Why this is
  withheld"). The link is 20 px tall as an element but its `::after` covers the card (card boxes
  were measured at 44 px or more by the e2e check; not re-measured here).
- Then "How Headway works" summary, 3 live-signal buttons, 14 accuracy buttons (7 lines x two
  horizons; Red's are withheld text, not buttons), Slow zones, Elevators, footer links.
- Every stop has a visible outline. Nav links 44 px tall; the brand link is 28 px.

## 4. Popovers (5 sampled at 1440 and 375 px; old site for comparison)

Sampled: Orange card "How this was measured", Red card "Why this is withheld", Orange "~20 s",
Orange "27 s", capture "100.0%".

- All 5 open at both widths, fit the viewport (375 px: full-width sheet, 626-718 px tall of 900),
  close on Escape, and return focus to the button.
- New popovers have the sections Meaning / How it is calculated / Data / Coverage, plus "Why
  withheld" on Red (reason text: "coverage 42.9% is below 50%"). The old site had no section
  headings and no withheld button.

### (b) "~20 s" timing floor: not explained in the popover

The "~20 s" popover (Orange, median error 0-5 min ahead) says "Difference between what the MBTA
predicted and when the train arrived", coverage 84 %, n 7609, and nothing about the 20 s floor. The
only explanation is the one-sentence caption under the accuracy chart on the home ("Our own timing is
only good to about +/-20 s, so smaller errors read ~20 s"; `AccuracyPlot.tsx`). The popover for a
"~20 s" figure, on the home and on the line pages' key tile and Predictions table, never says why
the figure is not a precise number. The API value for Orange 0-5 min is 11.0 s; Blue 12.0, Green-B
11.5, Green-C 14.0, Green-D 9.5, Green-E 12.5, Mattapan 5.5, so every "~20 s" on the home stands for a
true value between 5.5 and 14 s. Same on the old site.

## 5. /lines/Red (live)

- **Branches:** the Marey chart and the Station by station strips are split per branch. Braintree
  branch: 87 segments entries including North Quincy and Quincy Adams to Braintree, no Fields Corner.
  Ashmont branch: 82, includes Fields Corner and Shawmut to Ashmont, no North Quincy. The trunk
  (Alewife..JFK/UMass) is repeated in both strips by design. Labels are right (the earlier "Ashmont
  block carries the Braintree stretch" bug is gone).
- **Countdown table:** 88 rows on the page, 88 rows in the API (22 stations x 4 countdowns), none
  dropped (the old page cut at 40).
- **24 h / 7 d control:** 24 h shows Red's headway figures withheld (43 % cov.); 7 d shows 65 % / 9 %
  / 26 % at 61 % cov. "partial", the API's 65.38 / 9.03 / 25.59 at 61.0. The URL becomes `#7d`. The
  7 d button reads "7 d (7 days available)".
- **Marey table:** "Show these arrivals as a table" exists for each branch; 81 rows (Braintree) and
  99 (Ashmont) of arrivals, 180 in all; first row "Davis 77871395 09:14 Observed"; each Marey says
  "Observations only, not scored: too few of this line's trains were captured".
- 8 disclosures start closed; no horizontal scroll at 375 px; no console errors.

## 6. Cross-check against the API (all match; displayed value is the API value rounded half up)

| Page value | API |
|---|---|
| Orange evenly spaced 82 %, 84 % cov. | 82.35, 83.8 |
| Blue 82 %, 81 % cov. | 81.67, 80.8 |
| Green-B on time 48 % | 47.87 |
| Green-C 50 % | 50.07 |
| Green-D 53 % | 52.66 |
| Green-E 37 % | 37.24 |
| Mattapan 50 % | 49.5 |
| Blue countdown 10-20 min 50 s | 49.5 |
| Green-B 10-20 min 89 s | 88.5 |
| Orange 10-20 min 27 s | 26.5 |
| Green-E 74 s, Green-D 62 s, Green-C 76 s | 73.5, 62.0, 76.0 |
| Red 7 d within band 65 %, bunched 9 %, gaps 26 %, 61 % cov. | 65.38, 9.03, 25.59, 61.0 |
| Red countdown rows 88 | 88 |
| Red cards: evenly spaced withheld, 43 % cov. | null, 42.9, "coverage 42.9% is below 50%" |
| 24 segment tooltips (e.g. Alewife to Davis 64 %, 62 % cov., 146 gaps; Wonderland to Revere Beach 85 %, 77 %; Green Street to Forest Hills not enough data 0 %) | the `/segments` rows: 63.7 / 61.9, 85.37 / 77.0, withheld 0.0 |

Every one of the 24 segment values and the 20+ figures above matches. "~20 s" is the floor rule on
true values of 5.5 to 14 s (see 4b), which is the intended display and not a mismatch.

## 7. The three specific questions

### (a) "N of 8 lines measured": not the API's field; the wording does not say what is counted

The home shows **"7 of 8 lines measured"**. The count is computed in `web/src/app/page.tsx`: lines
whose primary figure (heavy rail: evenly spaced, light rail: on time) is shown by `shown(cell)`,
which withholds on the headway or on-time row's own `withheld_reason` or coverage under 50 %. It is
not the `/v1/lines` summary field. That summary (`withheld_last_24h`) says **8 of 8 not withheld**
(Red: coverage 68.1 %, withheld false), because it reflects the reliability table
(`predicted_deviation`, 68.1 %) while Red's primary figure is `agg_headway_window` (42.9 %, withheld)
and its on-time row is withheld too (46.8 %). So a reader comparing the pill with the API's line
summary sees 7 against 8 for the same line on the same day. Red's card on the page is withheld, so
the page is internally right; the pill is the figure that is ambiguous. Its words, "7 of 8 lines
measured", do not say which measure ("measured" for what?), over which window, or that it counts the
headline figure only; with Red's key tiles showing "Not enough data" the reader cannot tell what the
pill counted. Recommend: say it ("7 of 8 lines have a spacing or on-time figure, last 24 h"), or
count from the same field the API summary exposes, and document which.

### (b) "~20 s": see section 4; not explained in popovers. Fail.

### (c) 375 px header and the status word

- Header at 375 px is 133 px tall with three rows: brand and pill (row 1, no overlap; pill x
  209-359, inside the 375 viewport); Lines, Pipeline, Accuracy, Methodology (row 2); **GitHub alone
  on row 3**. The nav links are 44 px tall; no horizontal scroll. The five links wrap; there is no
  menu. It is shorter than the old 178 px but not the 64 px of desktop and leaves a one-word orphan row.
- **The pill does not always show a status word.** The fresh state (<= 90 min) shows only a green dot
  and "Data N min ago" (measured: "Data 52 min ago", `data-status="fresh"`). "DELAYED" and "STALE"
  appear as words from 90 min on (checked by advancing the browser clock: +60 min "Data 1 h ago
  DELAYED", +240 min "Data 4 h ago STALE" with the stale banner, +3000 min "Data 2 days ago STALE");
  the unknown state reads "Data time unknown" with a grey dot (code-reviewed, not simulated). The
  server HTML (before hydration) reads "Data exported 10:26 ET" with no status word in any state.
  Colour is not the only signal for delayed/stale, but a fresh pill relies on the dot colour alone for
  its state, unlike the word used in the other two.

## 8. Other findings

1. Phone: focus is not returned to the tapped segment after the bottom sheet closes (0 of 8).
2. The hero's "GitHub" link duplicates the header's GitHub (two tab stops three apart).
3. The brand link is 28 px tall (above the 24 px WCAG 2.2 minimum, under the 44 px used elsewhere).
4. Red's key tiles, trend box and Marey charts all say "not enough data / not scored" on 24 h; the
   primary tile is a full-width hatched box. Correct, but the page offers 7 d only as a toggle; there
   is no hint on the Red card on the home that the 7 d figure exists (65 %).
5. The live old site still reports commit 1d9b055, so the API and the deployed site stamp the old
   commit; the new build reads the same stamp from the API.

## 9. Not done / limits

- Lighthouse was not re-run here (measured before: `/` 99/100/100/100 on the mock API).
- The "unknown" pill state was not simulated against the live API (reviewed in code only).
- Only 3 segments per line (24) were hovered; the phone sheet was tapped on one segment per line.
- Card hit areas were not re-measured live (the e2e card check covers them).
