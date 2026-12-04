# Go-live check of the visual pass, 4 Dec 2026

## FINAL VERDICT: GO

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
