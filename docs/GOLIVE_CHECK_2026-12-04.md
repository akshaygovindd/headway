# Go-live check of the visual pass, 4 Dec 2026

## FINAL VERDICT on 188fa24 (second check, evening of 4 Dec): GO

Nothing blocks. All 40 route loads are clean, the heavy/light split, the "5 of 8 lines shown" pill, the Green outlines
and the one-sentence banner behave as specified, and **83 of 83 numbers match the API**. Three things to know, none of
them a blocker: the verdict strip cuts the name "Mattapan Trolley" ("Mattapan T…") at 1280, 1440 and 1920 px and on a
phone (F1, a one-line fix, worth doing before it is looked at on a laptop); the Red banner line reads
"Andrew to North Quincy (6)" for a set of stretches that includes the Ashmont branch (F2); and the home page scrolls
sideways at 700 to 800 px, which the live site does too and 188fa24 did not cause (F3).

Checked: the Vercel preview `https://headway-boston-git-redesign-akshaygovindds-projects.vercel.app`
(`origin/redesign` = 188fa24 = local `main`; identified by content, since the preview prints no SHA: its HTML has the
`banner-sentence` and `banner-details` elements and "lines shown"), against the live API
`https://zwapm6y771.execute-api.us-east-1.amazonaws.com` (export 17:28 ET, 22:28:23Z; the page says "Exported 17:28 ET",
the same export). Playwright (Chromium) at 375 and 1440 px, axe-core (wcag2a/aa, wcag21a/aa, best-practice).
Read-only: nothing changed, deployed or pushed; no AWS calls. Scripts, JSON and screenshots are in `.local/golive5/`
(git-ignored).

**One correction to the request:** there is no `/v1/disruptions` route (it answers 404). The list is per line,
`/v1/lines/{line}/disruptions`, and that is what the outlines were checked against.

| Check | Result |
|---|---|
| Every route | 20 routes (`/`, 8 lines, two budget pages, `/slow-zones`, `/accessibility`, `/incidents`, `/forecast`, `/pipeline`, `/how-we-measure`, `/about`, `/data`, a 404) x 375 and 1440 = **40 loads**. All 200 (the 404 is 404); one h1 on each; **no horizontal scroll**; no "Data unavailable" text. **0 console errors, warnings or hydration messages on 38 of 40**; the other two are the 404 route's own "Failed to load resource: 404" line. **axe: 40 of 40 clean**. The home page also loaded with no console output in the interaction runs below |
| Verdict strip, heavy and light | Four cells, **88 px** tall at 1440 (269 px stacked at 375). **Heavy rail · evenly spaced**: Best Orange Line 83% (81% observed), Lowest Red Line 67% (61% observed). **Light rail · on time**: Best Mattapan Trolley 44% (81% observed), Lowest Green Line E 42% (54% observed). Third cell "Median share of planned trips observed" 77%. Heavy holds only Red, Orange and Blue and light only Green and Mattapan; each pair is in its own measure and never mixed. Recomputed from `/headways`, `/reliability` and `/accuracy` of the 5 lines at or above 50% coverage: same lines, values, coverage and links; median of 54.3, 61.2, 76.6, 80.9, 81.1 = 76.6 = 77% |
| "N of 8 lines shown" pill | Reads **"5 of 8 lines shown  Why not all? ▾"** (text confirmed in the DOM, one line at both widths). Enter opens the panel ("5 of 8 lines above the 50% display threshold", the rule, the note that this is the display threshold and not the 80% objective, and the three withheld lines: Green Line B 42%, C 41%, D 35% coverage, matching the API); the panel is inside the viewport (left 944 to right 1264 at 1440; 32 to 352 at 375); **Escape closes it and focus returns to the pill** at both widths |
| Green outlines against the alert list | Alert 1045514 (active, Dec 4 to 7, `REDUCED_SERVICE`) lists **24, 16, 28 and 36 segment keys** on Green B, C, D, E = **12, 8, 14 and 18 per direction**. The page outlines **12, 8, 14 and 18** stretches, **the same stretches by station name on all four** (none missing, none extra), at 375 as well as 1440; **one dashed outline box per line**. The API's own `disrupted` flag marks only 2, 2, 4, 2 of those rows (the 10 more on B, 6 on C, 10 on D and 16 on E are what 188fa24 adds), and every flagged row is inside the alert's list. Red (alert 1049073, `DETOUR`, JFK/UMass to Ashmont) lists 14 keys = 6 distinct stretches by name; the page outlines those 6 and no stretch on Orange, Blue or Mattapan |
| One-sentence banner and Details | Two banners (Red; Green), each a single sentence at 16 px (the page's body size): "Service disruption on Red Line: 6 stretches are outlined below." and "Service disruption on Green Line B, C, D and E: 52 stretches are outlined below." (52 = 12 + 8 + 14 + 18, summed over the four branches, so the shared trunk counts once per branch). Closed, each shows only the sentence and a "Details" link; Enter opens it (also at 375): the alert's text word for word as the API publishes it, a line per branch ("Green Line B: Government Center to Packard's Corner (12)", C Hawes Street (8), D Science Park/West End to Beaconsfield (14), E Heath Street (18)) and a one-line note on where the outlines come from. No horizontal scroll with Details open at either width |
| Numbers against the API | **83 of 83 match**: 16 line-card figures and coverage badges at 1440 and again at 375 (32), 16 accuracy coverage cells and 16 values or "Not enough data" for the withheld ones (the ~20 s limit shown as "~20 s"), 16 verdict-strip values (line, value, observed, link for four rows), the median, the pill count and its list of withheld lines (19 in all for the strip and pill). Examples: Red 67% / 61% of gaps, Orange 83% / 81%, Blue 75% / 77%, Green Line E 42% / 54% of arrivals, Mattapan 44% / 81%; accuracy Orange 10 to 20 min "28 s", Red "56 s", Mattapan "86 s"; Green Line B, C, D withheld at 42, 41 and 35% |

## Findings (none blocks)

**F1. The verdict strip cuts "Mattapan Trolley".** The name is truncated with an ellipsis in the light-rail Best row:
"Mattapan T…" at 1280, 1440 and 1920 px, "Mattapan Tr…" at 375 (and, narrower, "Orange Line", "Red Line" and
"Green Line E" at 320, 768 and 1024). Nothing is wrong in the data and the link works, but it is the headline element and
every other name on the page is whole. The row gives the name `min-w-0 truncate` while the word, the value and the
"observed" text are `shrink-0`; letting the name wrap or dropping "observed" to "obs." at narrow cell widths, or
giving the light-rail cell more of the row (it is 329 px of 1,120, the same as the heavy cell), fixes it.

**F2. The Red detail line reads "Andrew to North Quincy (6)".** The six outlined stretches are Andrew to JFK/UMass, the
four stretches of the Ashmont branch to Ashmont, and JFK/UMass to North Quincy, as the alert's own list says; the
label takes the first and last station of the run in the row's order, so it names neither Ashmont (where the alert is)
nor describes a single contiguous stretch. The alert text two lines above (JFK/UMass and Ashmont) is right. Also, the
API's list includes the two stretches next to the named ones (Andrew to JFK/UMass, JFK/UMass to North Quincy), and Green B's
list runs one stretch past the "Babcock St" in the alert text (to Packard's Corner); the page follows the API, which is
what it says it does. Worth listing each branch's run on its own line for Red, or saying "6 stretches" without ends.

**F3. Sideways scroll at 700 to 800 px (not caused by this commit).** The home page's accuracy grid keeps its four fixed
columns between the phone and desktop layouts: the page is 92 px wider than the window at 700 px and 24 px at 768 px
(0 at 600 and at 820 and above). The live site, `headway-boston.vercel.app`, does the same at the same widths, and the
first check of this visual pass (bf51940) only looked at 375 and 1440. Tablet portrait is the case.

Also seen, not findings: the status pill reads "Updated 23 min ago FRESH"; the disruption banners are body size and
the line cards' secondary text is 11 px as before; the 404 route's own console line is unchanged.

Not checked: Details and the pill with a screen reader (only keyboard and axe); the banner when no alert is active
(unit-tested in `test/home-disruption.test.tsx`, not seen live because two are active); a cold load of the preview.

---

## Earlier check of bf51940 (same day, morning): GO

Nothing blocks. Every route is clean at both widths, the nine visual items are on the preview as built (one is
about 25% taller than its target, below), the "Headway" wordmark is Overpass, and 49 of 49 numbers checked match the
API. Four notes follow; none needs a fix before launch.

Checked: the Vercel preview `https://headway-boston-git-redesign-akshaygovindds-projects.vercel.app`
(`origin/redesign` = bf51940; identified by content, since the preview prints no SHA: its HTML has the verdict strip,
the `font-display` wordmark in the header, "~20 s — our timing limit" and the 264 px card class), against the live API
`https://zwapm6y771.execute-api.us-east-1.amazonaws.com` (data 11:00 ET, 4 Dec). Playwright (Chromium) at 375 and
1440 px; axe-core (wcag2a/aa, wcag21a/aa, best-practice) in a real browser, so colour contrast is included. Read-only:
nothing changed, deployed or pushed; no AWS calls beyond reading the API's public URL from Terraform's outputs.
Scripts and raw results are in `.local/golive4/` (git-ignored).

## Every route

| Check | Result |
|---|---|
| Routes | 20 (`/`, 8 lines, two budget pages, `/slow-zones`, `/accessibility`, `/incidents`, `/forecast`, `/pipeline`, `/how-we-measure`, `/about`, `/data`, a 404) x 375 and 1440 = **40 loads** |
| Status, h1, layout | All 200 (the 404 is 404); exactly one h1 on each; **no horizontal scroll** at either width |
| Console and hydration | **0 errors or warnings and no hydration message on 38 of 40 loads.** The two others are the 404 route's own "Failed to load resource: 404" line |
| axe | **40 of 40 clean** (including the 404 page) |
| Data present | No "Data unavailable" or "not in the current export" text on any route |

## The nine items as deployed

| # | Item | As deployed |
|---|---|---|
| 1 | Verdict strip | Under the subhead. **88 px** tall at 1440, four cells in a row; at 375 stacked, one compact row each (245 px). Best Orange Line 81% (evenly spaced, 77% observed), lowest Green Line E 40% (on time, 68% observed), median coverage 65%, "8 of 8 shown"; both lines link to their pages |
| 2 | Spacing strips | Bars **24 px**, hit area **44 px** (at 375 too), rows **44 px** apart at 1440 (44, 44, 44, 44), gaps **2 px**. Zigzags: fine `12px 6px` tile, `M0 3 L3 1 L9 5 L12 3` (amplitude 2), stroke 1; dense `8px 6px`, `M0 3 L2 1 L6 5 L8 3`, stroke 1.25, with a `#8A1A4E` inset stroke. Lighter hatch. First and last station under every row, **11 px mono** ("Alewife / Braintree"). Intro text as specified. Tooltip: white card (`rgb(255,255,255)`, ink text) **below** the row. One disruption **banner** (the Green Line Dec 4–7 alert, said once, naming Green B, C, D, E) above the rows, and the **5 affected stretches outlined** (B 1, C 1, D 2, E 1). At 375 the row pitch is 140 px because the name and strip stack, as designed |
| 3 | Line cards | Colour bar 4 px; figure `rgb(16,20,26)` (ink, never performance-coloured); coverage track and "77% of gaps observed"; "How this was measured" directly under the content (0 px gap); the disruption is a one-line `<details>` pill: closed it is one line and truncated, open it shows the whole alert (180 px at 1440, 126 px at 375, nothing cut); the secondary row "Countdown error, 10–20 min 30 s" on one line. **Height is not ~264 px** (note 1). No card is withheld right now (Red is shown, 58.9% coverage), so the "—" and badge variant was not seen live; it is unit-tested |
| 4 | Colour ramp | Computed fills **`rgb(47,75,215)`** even, **`rgb(154,123,234)`** some bunching, **`rgb(194,39,107)`** bunched, as specified; no text on the lighter two (axe contrast clean) |
| 5 | Accuracy | Fixed grid `176px 240px 304px 304px` at 1440 (identical on every row), 10–20 min then 0–5 min, tabular figures (`tabular-nums`); "~20 s — our timing limit" under the 0–5 header; at 375 each cell carries its own horizon label |
| 6 | Line page | Verdict sentence in the primary tile ("Of the gaps between trains in the last 24 hours, 67% were evenly spaced, 7% bunched and 26% were gaps."); coverage badge in the primary tile only (1, 0, 0, 0, 0) plus the other two families once; Marey legend above the chart (also at 375, where the phone chart is the visible one); annotations numbered 1 to 4 per chart with matching ring markers (all fill `#fff`, no white text); "How much time should I budget?" open, the five other sections closed, each with a one-line summary; grey skeleton styles shipped (`#e3e6eb`, `animate-pulse`) and the skeleton is in `/lines/Red`'s streamed HTML |
| 7 | Pipeline | Four summary cards ("100.0%", "5 of 8", "2 to look at", "4,007"); columns Objective, Target, Actual, Based on, Status (Window merged: "Nov 22–Dec 4, 13 days of data (not yet 30)" under the name); pills Met 5, Not met 3, Too few days 2; 7 quarantine rows, closed, each expands to its reasons; four day strips with **7 bars** each, equal to the 7 rows of data |
| 8 | Slow zones, elevators | Slow zones: "No stretch can be flagged yet", **0 stretches flagged**, why (13 days of data, one stretch withheld), what will appear, "official list is not loaded yet", and a **one-row** table for the withheld Red Line stretch with no hatch. Elevators: three summary cards (19 of 124 stations out now; 27 stations listed; longest open 4.7 years at Bowdoin) and 27 list rows, no table |
| 9 | Type tokens, source lines | h1 and h2 Overpass; h3, figures, labels Inter (labels 11 px uppercase); every numeric element Inter (0 exceptions on 14 routes); Overpass outside h1/h2 only on the wordmark. Mono only on timestamps and the specified terminus labels (note 3). A source line with real dates under every chart and table on the data pages (e.g. "Source: Headway API /v1/lines/{line}/segments · Dec 3, 11:00 to Dec 4, 11:00 ET", "… /v1/slo · Nov 22–Dec 4 ET (13 days of data, not yet 30)") |

**The Overpass wordmark.** "Headway" in the header: `font-family: overpass`, weight 800, 20 px, the font loaded
(`document.fonts.check` true); the only element outside h1/h2 using Overpass on every route checked.

## Numbers against the API

**49 of 49 match** (the independent recomputation below used the API only, never the page).

- **Cards**, 8 lines x value and coverage (16): e.g. Orange 81% / 77% of gaps; Green Line E 40% / 68% of arrivals.
- **Accuracy grid**, 8 lines x 10–20 min coverage, 10–20 min value, 0–5 min value (22 values; the Green Line C and D 10–20 min cells are withheld, with no number to compare): e.g. Orange "30 s", "~20 s".
- **Verdict strip** (6): best Orange 81% and its line; lowest Green Line E 40% and its line; median coverage 65%; shown 8 of 8. Best, lowest and the median of the shown lines' coverage were recomputed from `/headways`, `/reliability` and `/accuracy`.
- **Pipeline and elevators** (5): objectives met 5 of 8 and the 30-day arrival coverage `76.30%` against `/slo`; 4,007 records set aside against the sum of `/pipeline/health?days=7`; 19 of 124 stations out now and 27 listed against `/accessibility`.

(The comparison script flagged `76.30%` against `76.3%`; the page prints two decimals by design, so it is a match.)

## Notes (none blocks)

1. **Line cards are 274 to 335 px tall, not about 264** (301 to 335 at 1440 as laid out: the card's own content is
   about 247 px, plus the measured button 52 px, plus a pill 34 px where there is one). The cards in a row stretch to the
   tallest. The design asked for about 264; the secondary row and the pill are what push it. Either shorten it (drop the
   secondary row's top rule and tighten padding) or accept about 300.
2. **The strip's "best" and "lowest" compare different measures.** Orange 81% is spacing; Green Line E 40% is on time.
   Each carries its own measure in words, as asked, but a reader may still read them as one scale. A caption saying
   "spacing for Red, Orange and Blue; on time for Green and Mattapan" would remove the doubt.
3. **Two reads of "mono only for timestamps".** The terminus labels (11 px mono, specified in item 2) and, on `/data`,
   code identifiers (`manifest.json`, `run_id`, `/v1/meta`) are monospace. The first is the specified exception; the
   second is code in documentation. The font scan test lists the first.
4. **`/data` has 22 schema tables ("Columns of agg_…") with no source line.** They document columns, not figures, so
   there is no date window to give; if "every table" is meant literally, a one-line source ("from manifest.json,
   exported at …") would close it.

Not observed live: the withheld card ("—" with the badge), because every line is shown right now (unit-tested); the
skeleton as a rendered frame (it ships and streams, but a warm preview never shows it); and a hover tooltip at 375
(none, by design, on touch).

---

## Quick check of cc49f7d (the F1 to F3 fixes), late 4 Dec: NO-GO, one regression

**Verdict on cc49f7d: NO-GO.** The three fixes work, but the F1 change introduced a visible defect in the same strip: the word
**"LOWEST" wraps to "LOWES" over "T"** in both rail cells, at every width from 320 to 1920 px (R1 below). It is a one-line fix
(the word column is a fixed 48 px, `w-12`, and "LOWEST" is wider; the old `shrink-0` hid it by never letting it wrap). After
that fix the check needs only the home page repeated; everything else here passed.

Checked: the Vercel preview `https://headway-boston-git-redesign-akshaygovindds-projects.vercel.app` (`origin/redesign` = HEAD =
cc49f7d; its HTML carries the new `lg:grid-cols-[11rem…]` accuracy grid), against the live API (export 18:28 ET, 23:28Z).
Playwright (Chromium), axe-core. Read-only: nothing deployed or pushed. Raw results: `.local/golive5/` (git-ignored).

| Check | Result |
|---|---|
| Verdict-strip names | At **375, 768, 1024, 1100, 1280 and 1440 px**: **no name is cut or wrapped** ("Orange Line", "Red Line", "Mattapan Trolley", "Green Line E" whole; no ellipsis, no row or cell overflow, every cell inside the strip). Layout as designed: 4 cells at 88 px from 1100 px (88 at 1100, 1280, 1440), 2 x 2 at 768 and 1024 (177 px), stacked at 375 (317 px) |
| Horizontal scroll | **0** on the home page at 375, 768, 1024, 1100, 1280 and 1440 px. The accuracy grid is the four-column grid at 1024 and above (`176 240 240 240` at 1024, `176 240 304 304` at 1440; nothing past the window) and the stacked layout at 375 and 768; none of its elements passes the window edge |
| Disruption details per branch | Red: "Red Line, trunk: Andrew to JFK/UMass (1)", "Red Line, Ashmont branch: JFK/UMass to Ashmont (4)", "Red Line, Braintree branch: JFK/UMass to North Quincy (1)" (sentence still "6 stretches"; 1 + 4 + 1). Green: one line per branch, "Government Center to Packard's Corner (12)", Hawes Street (8), Beaconsfield (14), Heath Street (18); sentence "52 stretches". Outlines unchanged: 12, 8, 14, 18 on Green B, C, D, E and 6 on Red, equal to the alert lists in `/v1/lines/{line}/disruptions` stretch by stretch (names compared), at 375 and 1440; nothing outlined on Orange, Blue or Mattapan |
| Every route | 20 routes x 375 and 1440 = **40 loads**: all 200 (404 for the 404 page); one h1 each; no horizontal scroll; no "Data unavailable" text; **0 console errors, warnings or hydration messages on 38 of 40** (the other two are the 404 route's own "Failed to load resource: 404" line); **axe 40 of 40 clean** |
| Numbers against the API | **83 of 83 match** (line cards and coverage at both widths, accuracy cells, the heavy and light best and lowest with value, observed share and link, the median 72% = middle of 51.6, 59.0, 71.7, 79.3, 80.9, and the "5 of 8 lines shown" pill with its three withheld lines). Examples: Orange 83% / 81% of gaps, Red 66% / 59%, Mattapan 40% / 79%, Green Line E 40% / 52% of arrivals |

**R1 (blocker). "LOWEST" breaks into "LOWES" and "T".** In every verdict row labelled Lowest, the label column (`caps w-12`,
48 px, at the strip's 11 px caps) is too narrow, so the last letter wraps: the Lowest rows are 38 px tall instead of 24 and
at 1100 to 1920 px the "T" sits on the strip's bottom edge, which is fixed at 88 px (at 375 the Lowest rows are 36 px and at 320 px
52 px). "BEST" is fine. Seen in the screenshots `h2-1440.png` and `h2-768.png`; measured on every width (the label's height is 32 px
for two lines against 16 px for one). Cause: the fix for F1 removed `shrink-0` from the label and the row now wraps
(`flex-wrap`), so the fixed-width label wraps its own text; before it, the label overflowed its box instead of breaking. Fix:
give the label `whitespace-nowrap` and a width that fits "LOWEST" (about 3.5rem), or `min-w-[3.5rem]` without a fixed width, and add to
`e2e/layout.spec.ts` that every `.verdict-row` label is one line (height under 20 px) and the strip's content stays inside it. The
new layout test did not catch it because it checked the names, not the label.

Not new and not blocking: the API lists **two active Red alerts** (1049079 "Update: a shuttle train will operate…" and 1049073
"Shuttle buses are replacing service…") with the same 14 segments; the banner quotes one of them (the first), which is fine
while they cover the same stretches.

---

## Re-check of 30d4053 (the label fix), home page only, 4 to 5 Dec: GO

**Verdict on 30d4053: GO.** R1 is fixed: "BEST", "LOWEST" and the strip headings are one line at all six widths, no
line name is cut, the page does not scroll sideways, and the console and axe are clean.

Checked: the preview `https://headway-boston-git-redesign-akshaygovindds-projects.vercel.app` (`origin/redesign` = HEAD =
30d4053; its HTML carries `data-testid="verdict-label"`), home page only, Chromium at **320, 375, 768, 1024, 1440 and 1920 px**,
axe-core in a real browser (wcag2a/aa, wcag21a/aa, best-practice), against the live API. Read-only; nothing deployed or pushed.
Raw results and screenshots: `.local/golive5/final.json`, `f-*.png` (git-ignored).

| Check | Result (same at every width unless stated) |
|---|---|
| Labels on one line | The 6 labels and headings ("HEAVY RAIL · evenly spaced", "BEST", "LOWEST", "LIGHT RAIL · on time", "BEST", "LINES"): **one line each** (16 px tall, measured by their text rectangles), none wider than its box, none outside the strip, at 320, 375, 768, 1024, 1440 and 1920. R1 was 32 px (two lines) on every Lowest label |
| Names | "Orange Line", "Red Line", "Mattapan Trolley" whole: no ellipsis, no row or cell overflow, content inside the strip. Layout as designed: 88 px with four cells at 1440 and 1920, 2 x 2 (163 px) at 768 and 1024, stacked at 375 (281 px) and 320 (329 px, where "81% observed" wraps under the name in the stacked rows) |
| Horizontal scroll | **0** at all six widths |
| Console and hydration | **0 errors or warnings, no hydration message** at all six widths |
| axe | **Clean** at all six widths (0 violations) |
| Page | One h1, no "Data unavailable" text |
| Numbers against the API | **80 of 80 match** (cards and coverage at 1440 and 375, accuracy cells, the verdict strip's best and lowest with value, observed share and link, the median 72% = middle of 57.9, 65.7, 77.9, 80.8, the pill "4 of 8 lines shown" and its four withheld lines). Examples: Orange 83% / 81%, Red 64% / 58%, Mattapan 37% / 78% |

The data moved since the last check (a new export, "Updated 1 min ago"): only four lines clear 50% now (Green Line E fell to 48%),
so the light-rail cell shows Mattapan alone with "Only this line has a shown figure." and no LOWEST row. The LOWEST label is
therefore seen live in the heavy-rail cell (Red Line 64%); the light-rail one is covered by the layout test, which puts the
longest names and both labels in every cell at 11 widths and fails on the cc49f7d styling (and, with the test ids but the old
`w-12` label, at all 11).

Not blocking, not new: at **320 px** the five header links touch each other (0 px between "Lines", "Pipeline", "Accuracy",
"Methodology" and "GitHub"; each link is at least 44 px wide). The live site is identical at 320, and 375 is the narrowest width
the earlier checks used.
