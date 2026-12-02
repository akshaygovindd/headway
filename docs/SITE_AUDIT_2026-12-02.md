# Site audit, 2 Dec 2026

Read-only audit of the live site `https://headway-boston.vercel.app` (the redesign, `main` at 10e3b5c, API
export 12:27 ET). Playwright (Chromium) at 375 and 1440 px, desktop mouse and keyboard, and a touch
context at 375 px. Nothing was fixed, deployed or pushed. Screenshots and raw results are in
`.local/audit/` (git-ignored): every route at both widths as `<route>-<width>.png` (for example
`home-1440.png`, `line-Orange-375.png`, `budget-Orange-pair-1440.png`), plus the evidence images named in
the findings, and `inventory.json`, `beh1.json`, `beh2.json`, `beh4.json`, `focus.json`.

Severity: **High** a visitor is misled or blocked; **Medium** a visitor is confused or an element does not do
what its label says, or an accessibility failure on a main control; **Low** polish, an edge case, or an
inconsistency a careful visitor would notice.

## 0. Summary

- **What works.** Every route returns 200 (404 for the 404) with data at both widths, no console errors. Of
  about 1,000 popover buttons sampled on 14 pages at both widths (every button on the short pages, about
  40 evenly spread on the long ones), 100% opened a dialog with a title, put focus inside it, closed on
  Escape, returned focus to the button, closed on a backdrop click; Enter and Space opened them; taps worked at
  375 px. All 34 disclosures (`<details>`) on the four pages tested at each width (home, Orange, Red, incidents) toggle by click, Enter and Space. Line cards open their line from any
  point on the card (8 of 8 at both widths, mouse and touch). The 24 h / 7 d control works by click and arrow
  keys and `#7d` deep links load the 7-day view (3 of 3 lines, both widths). CSV downloads
  (`headway-Orange.csv`, 308 data rows, columns and freshness included). The budget form validates, runs, and
  handles a same-station pair, a reversed pair, a no-data pair and invalid station ids with a message. All 23
  unique URLs linked from the site answer 200.
- **What is wrong, by severity.** 0 High. **Medium, 9 findings:** the 24 h / 7 d control has no visible
  keyboard focus (A1); "Metadata" downloads a file with no feedback and looks dead (A2); the Marey chart
  shows one direction only and, on three lines, its title names the wrong end of the line (A3); an incident
  card contradicts itself on its duration (A4); the About page is linked from nowhere (A5); three "as of"
  clocks with no legend (C4); the empty space above the hero (V1); the loud chevron pattern (V2); the diagram
  has no key next to it (V3). **Understandability gaps (section 2.3, U1-U7)** are rated Medium as a group: the
  home never says in plain words what "evenly spaced", "bunched" or "cov." mean, nor why the cards show two
  different headline metrics. **Low, 31 findings** (A6-A20, C1-C3 and C5-C10, V4-V10).
- **Numbers.** 13 values checked against the API this run, 13 match (10 SLO rows, "20 of 124 stations",
  the CSV freshness stamp, a Green-C incident's hours). The go-live check earlier today compared 46 more on the
  home and line pages; none changed in kind.

Coverage of the inventory: 20 route variants (home, 8 lines, 2 budget pages, pipeline, slow zones, accessibility,
incidents, forecast, how we measure, data, about, 404) x 2 widths. 3,055 interactive elements counted per width
(links, buttons, summaries, form fields, labels, scroll regions), 2,507 visible at 1440 and 2,663 at 375 (the phone shows the
segment lists the desktop hides). By kind at 1440: 1,968 popover buttons ("How this was measured" on figures),
483 links, 148 network segment buttons, 176 other buttons (cards' measure buttons, budget submit, CSV, Metadata,
the pill), 76 disclosure summaries, 46 labels (24 h / 7 d toggles, form labels), 30 selects, 16 radio inputs, 112
keyboard-focusable scroll regions (charts and tables). Per page (1440):

| Page | Elements | Visible | Disclosures | Forms |
|---|---|---|---|---|
| home | 364 | 208 | 10 | 0 |
| line (8 pages) | 183-328 | 141-278 | 7-8 | 1 (budget) |
| budget (2) | 21-22 | 21-22 | 0 | 1 |
| pipeline | 18 | 18 | 0 | 0 |
| slow zones | 14 | 14 | 0 | 0 |
| accessibility | 42 | 42 | 0 | 0 |
| incidents | 210 | 210 | 9 | 0 |
| forecast | 135 | 135 | 0 | 0 |
| how we measure / data / about / 404 | 25 / 78 / 15 / 13 | all | 0 | 0 |

## Resolutions (clarity pass, 2 Dec 2026)

Done in `web/` (commits after 3820a14; tests: `test/clarity.test.tsx`, `test/pipeline-links.test.tsx`, `test/direction.test.ts`, `e2e/console.spec.ts` stays green; before/after screenshots in `.local/clarity/`):
A1 toggle focus ring (blue, 3 px, offset); A2 "Download metadata (.txt)" under "Data for this page"; A3 Marey titled by the path's terminus and the other direction in a disclosure from the existing API rows; A4 note on open incidents that the sentence is rewritten every three hours (the cause is a stale stored summary, not the header); A5 footer links About, Slow zones, Elevators; A6 same-station message; A7 pill closes on an outside click; A8 skip link focuses `main`; A9 shared trunk drawn once, "not enough data" in words; A10 separators in the day heading and a neutral "Still open" chip; A11 SLO cards link `docs/SLO.md`; A12 "Lines" goes to `/#lines`; A13 24 px standalone links; A14 unique link names; A15 forecast baselines once per line and "baselines only, no model yet"; A16 slow-zones wording; A19 "24 hours / 7 days"; A20 SLO notes with a link to the coverage analysis; U1-U7, C4 (plain line under the diagram title, legend above the bars with "Bunched / Gap", coverage in words, one name for the withheld state, caption on spacing vs on-time, headway defined, glossary on /how-we-measure, "~20 s" note at first use and in the tile, Marey legend in plain words, the three-clocks key, toward instead of Direction 0/1 including the incidents CSV `toward` column); V1-V3, V5, V7-V9.

Not done: A17 (duplicate segment buttons on the phone: page weight); A18 (misread in this audit: the collapsed "How Headway works" holds the explanation paragraph and its label is right; the neighbouring heading "Our data, not the trains" was renamed "How healthy is Headway's own data?" instead); V4 (phone home length); V6 (phone Marey axis); V10 (not reproduced: cards in a row have equal heights); C1 (one percent rule), C2 (one line-name function), C5 (one date format), C6 (popovers on slow-zone figures): each needs a site-wide pass.

## 1. Interactive elements: does each do what its label says

### 1.1 Element by element

| Element | Where | Mouse | Keyboard | Touch (375) | Focus visible | Closes / returns focus |
|---|---|---|---|---|---|---|
| Skip link | every page | n/a | appears on focus; Enter jumps to `#main` | n/a | yes | focus stays on the body, not moved into `main` (A8) |
| Brand, nav links (Lines, Pipeline, Accuracy, Methodology, GitHub) | header | navigate; "Accuracy" scrolls to the section (`/#accuracy`, one hash) | yes | yes | yes | n/a. "Lines" leads to the home page (A12) |
| Status pill "Data N min ago FRESH" | header | not interactive (title shows the export time) | not a tab stop | n/a | n/a | n/a |
| Lines pill "7 of 8 ... ?" | home | opens a panel | Enter opens, Escape closes and returns focus | tap opens | yes | does not close on an outside click (A7) |
| Network segment (148) | home, 1440 | hover tooltip, click panel | arrow keys, Home/End, Escape | the phone uses the "Stretches of the <line>" list, 8 disclosures | yes | sheet and panel close on Escape and Close, focus returns |
| Line card (8) | home | whole card is one link, from any point | one tab stop per card plus its measure button | yes | ring on the card | n/a |
| "How this was measured" / "Why this is withheld" / every figure button | home, lines, pipeline, accessibility, incidents, forecast | ~1,000 sampled: 100% open | Enter and Space open | taps open | yes | Escape and backdrop close, focus returns |
| Disclosures (`<details>`) | home (10), lines (7-8), incidents (9) | 34 of 34 toggle (4 pages, per width) | Enter and Space toggle | yes | yes | n/a |
| 24 h / 7 d control | line pages | click toggles, `#7d` set | arrow keys switch | yes | **no visible ring (A1)** | n/a |
| Marey chart | line pages | scroll region | focusable scroll region | scroll | yes | n/a |
| Budget form (From, To, window, Show the budget) | line pages, budget pages | works | works | works | yes | n/a |
| Download CSV | line, incidents | downloads `headway-<line>.csv` | yes | yes | yes | n/a |
| Metadata | line, incidents | downloads `headway-<line>.metadata.txt`, no visible change | yes | yes | yes | n/a (A2) |
| Footer links | every page | 200 | yes | yes | yes | n/a |

Keyboard walk of every route (Tab until the order repeats; 260-stop cap): 13 route variants x 2 widths, **no
keyboard trap, no zero-size stop, no stop that is off-screen without scrolling to it**; the one apparent
"no ring" result (the 8 card links on the home) is a false positive, the ring is drawn on the whole card
(`.local/audit/focus-card-1440.png`). The only real missing ring is A1.

### 1.2 Findings: broken, dead, duplicated or surprising

Columns: ID, severity, page, viewport, evidence (screenshot in `.local/audit/`), finding, suggested fix.

**A1 | Medium | /lines/* (all 8) | 375 and 1440 | `focus-toggle-1440.png`, `focus-toggle24-1440.png`.**
Keyboard focus on the 24 h / 7 d control is invisible. The radio inputs are hidden and the selected label
(dark fill) takes a 3 px outline of `rgb(255,255,255)`, white on the white card. Tabbing to the group, or
arrowing between the two, shows no ring (WCAG 2.4.7). Fix: give the label ring the same dark/blue focus colour
the rest of the site uses (`--focus`), with an offset.

**A2 | Medium | /lines/*, /incidents | both | `metadata-click-1440.png`.**
"Metadata" looks like a disclosure but is a file download of a `.txt` (`CsvButton.tsx`). Pressing it changes
nothing on screen (no dialog, no `aria-expanded`, same page text), so it reads as a dead button; a visitor who
misses the browser's download bar never learns what happened. The label does not say "download" or the format.
Fix: label it "Download metadata (.txt)" and, ideally, put both buttons under a small caption "Data for this
page"; or show the metadata inline.

**A3 | Medium | /lines/Orange, Green-D, Green-E (all lines show one direction) | both | `line-Orange-1440.png`, `line-Green-E-1440.png`.**
(i) The "Trains over the last hour" chart draws direction 0 only (`mareyAll = rows.filter(direction_id === 0)`),
although the API has both (Orange: 153 and 147 rows) and nothing on the page says only one direction is shown.
(ii) Its title is "Trains toward <last stop that had data in the hour>", not the terminus: Orange says "toward
Green Street" (the line ends at Forest Hills), Green-D "toward Woodland" (ends at Riverside), Green-E "toward Back
of the Hill" (ends at Heath Street). Blue, Green-B, Green-C, Mattapan and Red's branches are right. A rider
reads the wrong destination. Fix: take the label from the path's terminus (`b.stops` / segment ends), not from
the rows that happened to have arrivals; add a direction switch (two tabs: one per direction), or at least the
sentence "One direction shown; the table lists both" (the slow-zones page already says "Direction 0 is drawn").

**A4 | Medium | /incidents | both | `incidents-fold-1440.png`.**
An incident card contradicts itself. Green-C, direction 0, 2 Dec: the header reads "Dec 2, 09:00 to Dec 2,
12:00", "Lasted 3 h" (the API: 14:00 to 17:00 UTC, `n_hours` 3, `is_open` true) and the sentence under it says
"incident from 09:00 to 11:00 (2 hours, still open)". The text counts evaluated hours, the header counts the
span. Fix: say the same thing twice, or "2 of 3 hours had enough data".

**A5 | Medium | /about | both | `about-1440.png`.**
The About page is linked from no page (nav, footer, home, or any other page; 20 route variants checked) and
exists only in the sitemap. It is the page that says who built the site, what is not affiliated and where the
source is; the redesign dropped its footer link. `/slow-zones` and `/accessibility` have one inbound link each, the two cards at
the bottom of the home page; no line page, nav or footer links them. Fix: add About to the footer and the two
data pages to the footer's second row.

**A6 | Low | /lines/*/budget | both | `budget-Orange-pair-1440.png`.**
Submitting with nothing chosen shows only the browser's native "please select" bubble (page unchanged,
nothing in the page's own words). A same-station pair says "No trip runs between those two stations in that
order", which is true but misleading for From = To. A full end-to-end Orange pair (Oak Grove to Forest Hills,
7 days) returns "No budget yet: not enough measured trips for any time of day" (correct), while mid-line
pairs work ("North Station to Back Bay, Midday: usually 8 min, leave 10 min"). Fix: "Choose two different
stations" for From = To; a short note that long pairs need more trips than short ones.

**A7 | Low | / | both | `inter` check, no image.** The lines pill panel does not close on an outside click
(Escape does). Native `<details>` behaviour; fine for a disclosure, but pills usually dismiss on outside click.

**A8 | Low | all | both.** Skip link: Enter scrolls to `#main` but `document.activeElement` stays the body, so the
next Tab starts in the header again in some browsers. Fix: `tabindex=-1` on `main` and focus it.

**A9 | Low | /slow-zones | both | `slow-zones-1440.png`.** The "Where, line by line" list shows "Andrew to
JFK/UMass: not flagged" twice (the Red trunk segment is shared by the Braintree and Ashmont branches and is
listed per branch). The same list names the flagged segment "Shawmut to Ashmont" while the table below calls
it "Ashmont to Shawmut" (the list draws direction 0, the table lists direction 1). Fix: list the shared
trunk once with a "both branches" note; use one direction and say which.

**A10 | Low | /incidents | both | `incidents-fold-1440.png`.** (i) The date heading and its count run together as
text for assistive technology and copy-paste ("Wed, Dec 26 incidents" for "Wed, Dec 2" and "6 incidents";
"Tue, Dec 114 incidents", "Mon, Nov 3020", "Sun, Nov 2911"); the screen shows a gap, text does not. (ii) The "Open"
chip uses the dashed orange outline and bus icon that mean "Service disruption" everywhere else, though an
open incident is not an alert. Fix: separate heading and count in markup (a comma, or `aria-label`); use a
neutral chip for "Open".

**A11 | Low | /pipeline | both.** Two "How this is measured" links on the pipeline cards point at
`docs/METRICS.md#release-2-slos`, an anchor that does not exist (METRICS.md has no such heading; the SLOs are
in `docs/SLO.md`), so they land at the top of METRICS.md. 14 other METRICS anchors resolve. Fix: link to
`docs/SLO.md`.

**A12 | Low | header | both.** "Lines" goes to the home page (and is marked current on every line page); a visitor
expects a list of lines. "Accuracy" goes to a section of the home, not a page. Fix: label them as what they
are ("Home", "Predictions"), or keep the labels and add a title attribute.

**A13 | Low | many | both.** Standalone text links shorter than 24 px (WCAG 2.2 target size, 2.5.8): "How
this is measured" (20 px, on slow zones, accessibility, budget, pipeline), "← Red Line" (17 px), "Definition
in METRICS.md" (17 px, how-we-measure), the dbt table names on /data (17 px), "the status table", "Back to all
lines". Inline links in running text are exempt; these stand alone. The card links on the home are 20 px
elements but the whole card is the target. Fix: `.tap` on the standalone ones.

**A14 | Low | /how-we-measure, /data | both.** Identical link names for different targets: "Definition in
METRICS.md" is the link text for 12 definitions; on /data twelve links are named "docs/METRICS.md#release-4-site-metrics". A
screen-reader link list is ambiguous. Fix: include the metric name in the link ("Definition: headways within the band").

**A15 | Low | /forecast | both | `forecast-1440.png`.** Every row of a line's table repeats the same
"Typical for this hour" and "Last 60 minutes" values (Red: 401 s and 821 s in all six rows; Orange: 155 s and 40 s),
which looks like a rendering bug although the baselines are per line, not per direction and horizon. The page also
shows the raw status code "baselines_only" and "Direction 0 / 1". Fix: show those two columns once per line, or
say they do not vary by direction or horizon; show "baselines only" in words.

**A16 | Low | /slow-zones | both.** "Official list not captured yet. Until someone copies the MBTA's list in by
hand ..." reads like a to-do left in the product. Fix: "The MBTA's official list is not loaded yet, so we cannot say
whether a stretch is on it."

**A17 | Low | home | 375.** The 148 segment buttons exist twice on the phone (the bars and the "Stretches of
the <line>" lists, 148 each in the DOM; the second set is hidden until the disclosure is opened). Functionally
fine; mention for page weight (home HTML is ~360 kB; see the earlier finding on heavy server HTML).

**A18 | Low | home | both.** The collapsed "How Headway works" summary hides the "Our data, not the trains" section
(captures, checks, stretch mix); the label does not match its content, and the content is data, not an
explanation of how Headway works. Fix: rename to "Our own data health" or split.

**A19 | Low | /lines/* | both.** The control label "7 d (7 days available)" reads oddly; the parenthesis
means "the API has 7 days of history" and is not a status. Fix: "7 days" only, with "(partial: 7 of 7 days)" only when it is.

**A20 | Low | /pipeline | both.** The SLO table says "Not met" for Arrival Coverage (76.87% against 80%) and
"Too few days to count" for two rows, without explaining them. It is honest and correct (see the arrival-coverage
note in MEASUREMENTS), but a first-time visitor reads "Not met" next to the figures on the home page without
context. Fix: a one-line explanation under the table (what arrival coverage is and why it is below target).

(The API numbers behind A4, A9 and A20 were read from `/v1/incidents`, `/v1/slow-zones` and `/v1/slo` at the same export.)

## 2. Understandability, as a first-time visitor with no transit or data background

### 2.1 One line per page: what a visitor would think it means

| Page | What a first-time visitor would think |
|---|---|
| Home | "A report card for the Boston subway. Some lines are good (blue boxes), some are bad (pink)." The hero says "measured from public feeds" but not what is measured (arrival spacing and prediction accuracy). The diagram looks like a heat map of quality; what "evenly spaced" is a measure of is never said. |
| Line page (e.g. Orange) | "Everything about one line: how regular the trains are, how accurate the countdown clocks are." The tiles "Evenly spaced 83%", "Bunched 7%", "Gaps 10%", "On time (secondary) 89%" read as five scores; the order of importance is explained only in one sentence ("Heavy rail runs to headways"). |
| Trains over the last hour | "A plot of trains moving along the line." The sentence "Each line is one train, time running across; the steeper the line, the faster the train" helps. "Observed / Estimated / Timetable" are not decoded. |
| Budget | "How much time to leave for a trip": clear. "Usually 8 min; leave 10 min to arrive on time 95% of the time" is plain. |
| Pipeline | "Is the website's own plumbing working?" (SLOs, runs, quarantined records). Not for riders; fine for the site's recruiter audience. "Not met" in red next to coverage is alarming without context. |
| Slow zones | "Places where trains crawl." The page explains it is Headway's own signal, not the MBTA list. |
| Accessibility | "Which elevators and escalators are broken." Clear. |
| Incidents | "A list of bad stretches." "Direction 0/1" and "cov." need decoding; the Experimental banner is clear. |
| Forecast | "A prediction of delays." The page says it is experimental and the learned model is not shown; the table of "Persistence / Typical for this hour / Last 60 minutes / MBTA reference" is for a data audience. |
| How we measure | "The rules." Opens well ("coverage rule", "what is verified") then becomes a list of 12 metric names with "Higher is worse"; no worked example. |
| Data | A table of table names (dbt model names) for engineers. |
| About | Clear and short. |
| 404 | "Page not found" and a link to all lines: fine. |

### 2.2 Terms and patterns that would confuse (with where an explanation is needed)

| Term / pattern | Where | What a visitor might think | Needed |
|---|---|---|---|
| **Evenly spaced 83%** | home cards, line page | "83% of trains are on time"? | One line on the card: "83% of gaps between trains were close to the timetable" (the popover says it, the card does not). |
| **Evenly spaced** vs **On time** on adjacent cards | home | Red/Orange/Blue show spacing, the Green lines and Mattapan show on-time. The cards look comparable and are not. | A caption under "Line by line": "Heavy rail (Red, Orange, Blue) is judged on spacing; light rail (Green, Mattapan) on on-time arrival." |
| **Headway** | line page ("runs to headways"), how-we-measure | Unknown word | Replace with "the gap between trains" or define once. |
| **Bunched, Gaps, Some bunching, Bunched or gaps** | home diagram, line tiles | "Bunched" = crowded? | Define in the legend: "Bunched: two trains arrive together; Gap: a long wait". |
| **Chevron/zig-zag and hatched patterns** | home diagram, legend at the bottom of the diagram card, repeated in "How to read Headway" at the very bottom of the page | Decoration; which is worse | Put the legend above the bars and say "pattern as well as colour, for colour-blind readers"; show "Evenly spaced" as the good one. |
| **cov. / coverage / 86% cov.** | everywhere (326 "cov.", 146 "coverage", 33 "Coverage") | A battery gauge? "cov." is an abbreviation | "86% of trips observed" (the hero says "how much data it rests on"); spell out "coverage" once, then use the gauge with "data" wording. |
| **partial** (amber dot) | cards, accuracy rows | Incomplete page? | The key at the bottom says "50 to 70% observed"; show the tooltip or move the key up. |
| **Withheld / Not enough data / reportable figure** | home | Three names for one state | Pick one: "Not enough data" on the figure, and say "withheld" only in the explanation. "Reportable" is jargon (the pill). |
| **? beside the pill** | home | A help icon that opens the list of omitted lines | Say "Why only 7?" or "See which line". |
| **~20 s** | home accuracy rows, line key tile | "About 20 seconds" | The popover now says "Below our ±20 s timing precision; the measured median was N s"; the row itself has the caption under the chart (far below the rows). Add a one-line "~20 s means 20 s or better" next to the first one. |
| **Median absolute error (s), dot and ring** | home accuracy chart | Axis with no unit story | "Typical miss between the countdown and the arrival: dot = 0-5 min before arrival, ring = 10-20 min before". Legend exists but at the bottom. |
| **Direction 0 / Direction 1** | incidents, forecast, slow zones, CSV | Compass directions? | Use "toward X" everywhere (the Marey does) or "inbound/outbound". |
| **Marey chart / "Trains over the last hour"** | line page | The title is friendly; the term "Marey" is not shown to visitors (only in code/docs) | Good as is; add "Observed / Estimated / Timetable" legend text: "solid = seen, dashed = interpolated, dotted = scheduled". |
| **Service disruption chip (bus icon, dashed outline)** | home cards and network | "Replacement buses" (the icon) | The legend says "An alert says service was disrupted"; add "(MBTA alert)" in the chip title. |
| **Trend: last 24 hours against 7 days; "Steady: within 1 point"** | line page | OK once read | Fine. Show the unit ("points", not "%") consistently. |
| **Time window "24 h / 7 d (7 days available)"** | line page | What is available? | "24 hours / 7 days". |
| **Quarantined records, Vehicle polls failed, SLO, Gold freshness, Transform success** | pipeline | Engineering terms | The page is for the data audience; add a one-line glossary or hide behind a disclosure on the home. |
| **Arrival coverage Not met 76.87%** | pipeline | "The site is failing" | Explain (A20). |
| **Heavy rail / light rail** | line page | Subway vs trolley | Name the lines ("Red, Orange, Blue are heavy rail"). |
| **Experimental** (incidents, forecast, lab) | footer "Lab:" | A lab = unfinished | Clear; "Forecast (not validated)" is honest. |
| **Data 46 min ago FRESH** | header | Fresh = ok | Good. A visitor may not know what "data" ("the export").  A title attribute shows the time. |

### 2.3 Where a one-line explanation, legend or better label is needed (ranked)

- **U1** Under the home diagram's title: what "evenly spaced" means and how bars map to trains.
- **U2** Move the key ("How to read Headway") above the first card or beside the diagram.
- **U3** "cov." to words ("86% of trips observed").
- **U4** "headway" and "bunched" defined in plain language on first use.
- **U5** A caption above the cards: why heavy and light rail show different headline numbers.
- **U6** "Direction 0/1" to "toward X".
- **U7** The pill wording and its "?".
- Also: how-we-measure needs one worked example.

The U-IDs in the suggestions table (section 5) map to these.

## 3. Consistency

| ID | Severity | Finding | Evidence | Fix |
|---|---|---|---|---|
| C1 | Low | Percent precision varies: cards "83%", the trend box "83.3%", the SLO table "76.87%", capture "100.0%", the CSV two decimals. On one line page "Evenly spaced 83%" sits above "Last 24 hours 83.3%". | text of `line-Orange-1440`, `pipeline-1440` (28 values with one decimal, 10 with two, 450 whole) | one rule: whole percent for headline figures, one decimal in tables and trends, state it in the definitions |
| C2 | Low | Line names: "Green Line B" (cards, pages, 32 uses) against "Green-B" (incidents, forecast, 19 uses), "Red"/"Orange" without "Line" in lists, "Mattapan Trolley" against "Mattapan". | `incidents-1440`, `forecast-1440` | one display name function everywhere |
| C3 | Low | Coverage written three ways: "cov." (326), "coverage" (146), "Coverage" (33), and as a gauge. | all texts | see U3 |
| C4 | Medium | Three "as of" clocks without a legend: the header "Data 46 min ago" (export time), "data to 12:00 ET" on the line banner and network (the last evaluated hour), and "exported 12:27 ET / newest data 09:50 ET" in popovers. A visitor sees 46 minutes, 12:00 and 09:50 for "now". | `line-Orange-1440`, popover text | one sentence under the banner: "Updated 12:27 ET; figures cover hours up to 12:00." |
| C5 | Low | Dates and times in four forms: "Dec 2, 2026, 10:00 to Dec 2, 2026, 12:00" (incidents), "Wed, Dec 2" (group heading), "2026-12-02" (pipeline table), "11:00-12:00 ET" (Marey); some with "ET", some without. | texts | one format: "Wed 2 Dec, 10:00-12:00 ET" |
| C6 | Low | Popovers exist on figures everywhere except /slow-zones and /how-we-measure (0 buttons on slow zones, which instead has a "How this is measured" link). | `beh1.json` | give the slow-zone figures the same button |
| C7 | Low | Same icon and dashed orange chip for "Service disruption" and an incident's "Open" status. | `incidents-fold-1440.png` | see A10 |
| C8 | Low | Withheld states: "Not enough data · 44% cov." on figures, "flagged, withheld (coverage 37.3% is below 50%)" on slow zones, "Not enough data" in tooltips, "withheld" in the popover, "reportable" in the pill. | texts | one phrase per context, defined once |
| C9 | Low | Direction labelling: "toward X" (Marey, budget), "Direction 0/1" (incidents, forecast, slow zones), "Toward X, Morning peak" (trip time). | texts | see U6 |
| C10 | Low | The hero says "Below 50%, we withhold it", the key says "Partial: 50 to 70%", the cards use "70% or more is shown": three thresholds in three places, all consistent but never stated together. | `home-1440.png` | one sentence with 50% and 70% |

Numbers spot-checked against the API this run (all match): SLO rows (arrival coverage 76.87/77.57, disrupted
16.10/24.72, capture 99.89/99.84, gold freshness 99.48/99.35, transform success 98.45/98.69: 10 of 10), stations out
now 20 of 124, the CSV `freshness` (2026-12-02T17:27:40Z = the API export), a Green-C incident's hours (3 h).
The earlier go-live check covered the cards, accuracy rows, Red 7-day tiles, countdown rows and 24 segment
tooltips (46 of 46).

## 4. Visual polish

| ID | Severity | Where | Finding | Evidence | Fix |
|---|---|---|---|---|---|
| V1 | Medium | home, 1440 and 375 | Empty space above the hero: the h1 starts 88 px below the header at 1440 (main padding 64 + hero 24) and 64 px at 375; the hero is left-aligned in a 720 px column, so the right 45% of the first screen is empty. The diagram starts 448 px down at 1440 (about half the first screen), 541 px at 375. | `home-fold-1440.png`, `home-fold-375.png`; measured: header bottom 64, h1 top 152, diagram section top 448 | halve the top padding (main `py-10` on the home, hero `pt-0`); put the pill and "How we measure" on the same row as a short subhead; start the diagram within the first 360 px |
| V2 | Medium | home | The chevron/zig-zag pattern: 148 tiles, two high-contrast patterns (purple, pink) plus hatching; at 1440 the Red, Green rows look like a noisy textile. The pattern carries information (not colour alone), which is right, but it is loud and the "good" state is flat blue. | `network-crop-1440.png`, `network-crop-375.png` | reduce pattern contrast to a thin stripe or a small corner mark; keep colour + pattern; use the tile height for the value |
| V3 | Medium | home | The legend is inside the card, under the last bar, and a second key sits at the very bottom of the page ("How to read Headway"). A visitor sees the diagram without a key. | `home-1440.png` | one legend directly under the section title |
| V4 | Low | home 375 | The page is 7,662 px (about 8.5 screens): lines appear three times (diagram list, cards, accuracy rows). | `home-375.png` | collapse the accuracy section by default on the phone, or fold the cards' content into the diagram rows |
| V5 | Low | home 1440 | 172 px between the end of the cards and the next section, because the collapsed "How Headway works" row sits between two 64 px section gaps. | measured: cards bottom 1832, next section 2004 | reduce the gap or make that disclosure part of the section above |
| V6 | Low | line pages 375 | The phone Marey chart (last 30 minutes) clips its station axis: rotated station names across the top, the chart tiny, the rest of the stations cut at the right ("State"). The link "Open full chart (last hour)" is the fix, but the chart as shown is hard to read. | `line-Orange-375.png` | show the full-width, horizontally scrollable chart with a fixed label column |
| V7 | Low | line pages | The key-number tiles are uneven: the first spans the row (xl), the others vary in height; "Bunched · gaps" combines two metrics with small sub-labels, "On time (secondary)" is a third. | `line-Orange-1440.png` | equal tiles; list bunched and gaps as two tiles |
| V8 | Low | footer, every page | "Lab:" sits above its two links on its own line and the links are indented relative to the row above. | `about-1440.png`, `404-1440.png` | align or inline "Lab: Incidents, Forecast" |
| V9 | Low | home | The "?" glyph beside the lines pill is the only affordance for the panel and looks like a help icon. | `home-fold-1440.png` | a chevron or "Why?" |
| V10 | Low | home cards | A withheld card (Red) shows a hatched block plus a chip plus a "Why this is withheld" link and is taller than its neighbours at 1440. | `home-1440.png` | reserve the same height for every card |

## 5. Suggestions within the scope freeze (no new chart types, map, animation, dark mode or data)

Ranked by value for effort. "Rename", "explain", "remove", "simplify" only.

| # | Do | Value | Effort | Covers |
|---|---|---|---|---|
| 1 | Add the one-line meaning of "evenly spaced" under the diagram title, define "bunched" and "gap" on first use, and move the key above the bars | very high | S | U1, U2, U4, V3 |
| 2 | Fix the Marey title (terminus, not last observed stop) and say which direction is shown | high | S | A3 |
| 3 | Make the 24 h / 7 d focus ring visible | high | XS | A1 |
| 4 | Rename "Metadata" to "Download metadata (.txt)" | medium | XS | A2 |
| 5 | Add a caption on why heavy and light rail show different headline figures | high | XS | U5 |
| 6 | Replace "cov." with "of trips observed" on cards (keep the gauge) | high | S | U3, C3 |
| 7 | Link About from the footer; link slow zones and accessibility from the footer | medium | XS | A5 |
| 8 | Incident card: one duration, in the header and the sentence | medium | S | A4 |
| 9 | Give the three "as of" clocks one explanatory line | medium | XS | C4 |
| 10 | Halve the hero's top padding; start the diagram inside the first 360 px | medium | S | V1 |
| 11 | Tone down the chevron contrast | medium | S | V2 |
| 12 | Replace "Direction 0/1" with "toward X" in incidents, forecast, slow zones | medium | S | U6, C9 |
| 13 | Reword the pill: "7 of 8 lines have a figure" (drop "reportable") and replace the "?" with a chevron | low | XS | U7, V9 |
| 14 | Point the two pipeline links to `docs/SLO.md`; make link names unique on how-we-measure and data | low | XS | A11, A14 |
| 15 | Fix the forecast table repetition or say it does not vary | low | XS | A15 |
| 16 | Remove the duplicate trunk row on slow zones; one direction naming | low | XS | A9 |
| 17 | Rename "How Headway works" (collapsed) to what it holds; drop "(7 days available)" | low | XS | A18, A19 |
| 18 | One percent rule and one line-name function | low | S | C1, C2 |
| 19 | Skip link focuses `main`; the pill closes on an outside click | low | XS | A7, A8 |
| 20 | Explain "Not met" and "Too few days" under the SLO table | low | XS | A20 |

Remove: the second key at the bottom (after moving the first), the "Built by" line from the first screen (it is on About), the
hero's "?" glyph. Simplify: the phone home (V4) and the key-number tiles (V7).

## 6. After the freeze: features worth adding

### 6.1 Without AI

- **Station and stop pages** (arrivals, delay by hour) and a "my commute" list saved in the browser (two lines, one pair of stations, no account).
- **Week-on-week trend per line** (a new chart type: why it needs the freeze lifted), and an annotated timeline of incidents.
- **Public changelog and a methodology notebook**: a worked example that reproduces one number from the raw feed (the strongest "show your working" artefact).
- **Embeddable badge/widget** for a line's current spacing, with coverage and freshness built in.
- **RSS/Atom feed of incidents and elevator outages**, and a weekly email digest (opt-in).
- **Per-station accessibility history** (how long outages last), and an alert when a favourite station's elevator goes out.
- **SLO storytelling**: a page that explains why arrival coverage is 77% against 80% (the structural reasons found in MEASUREMENTS) as a case study.

### 6.2 With AI, within the trust rules

Rules every idea below keeps (ADR-008, ADR-020, ADR-021, the existing `incident_numcheck`): the model sees only
the published numbers of one request (evidence JSON, or read-only tool results from the public API); every
number, unit and time in its text must equal an evidence value within display rounding; causal words are allowed
only inside a verbatim quote of an MBTA alert header; a figure whose coverage is under 50% is withheld before
the model sees it and so can never be stated; the output is stored with its evidence hash, a rejected or
failed generation falls back to a deterministic template (labelled "template used"), a daily cap bounds cost,
and the feature is labelled experimental until the evals pass.

| Idea | Value for a recruiter | Risk | How the existing number-verification applies |
|---|---|---|---|
| **1. "Ask Headway": the verified AI analyst on the site** (the Streamlit analyst, `src/headway_mcp`, as a small panel on each line page with 5 suggested questions and a free-text box) | Highest: a live demo of an LLM agent with tools, guardrails and a published eval report (`evals/`), not a chatbot. Shows retrieval limited to public tables, citations to the table and SQL, refusals. | Cost and abuse (rate limits, a daily cap, no free-text on the first release: suggested questions only), prompt injection through alert text (alert headers are quoted data, never instructions), latency on a serverless site, hosting a key. A wrong answer is the reputational risk. | Tool results carry anchor, tables, comparison period, coverage, freshness and SQL (ADR-020); the answer passes the number, causal and direction rules (ADR-008) before it is shown; values under 50% coverage are masked in the tool result, so they cannot be quoted; if the check fails the panel shows the tool tables and says "no verified answer". Evals (`evals/questions.yaml`) are the acceptance test and the public report. |
| **2. Daily plain-language summary** ("Today on the Boston subway": 3 sentences generated once per export from `/v1/lines`, incidents and elevators) | High and cheap: gives the home page a human sentence and a reason to return; shows the evidence-to-text pipeline end to end; one generation per export, not per visitor. | Lowest of the three: bounded input, one call per export. Risk is tone (no blame, no causes) and stale text if the export is late (show its age with the same pill rule). | The incident-summary path already exists: evidence JSON, blocking `incident_numcheck` on every number, template fallback, `evidence_hash` idempotency. Reuse it for a "network evidence" object (counts of lines withheld, incidents open, outages); withheld lines are listed as "not enough data", never with a number. |
| **3. Match slow segments and incidents to MBTA alert text** ("this slow stretch coincides with alert 'Speed restriction ...'") | High: a data-to-narrative join using the existing alert classifier (`docs/ALERT_CLASSIFIER.md`, `evals/ALERT_LABELLING.md`), a hard problem with a hand-labelled evaluation. | False matches imply causes; alert wording is free text and can be misleading. Needs the hand-labelled set to reach an acceptable precision before launch. | Only a verbatim quote of the alert header is shown, with its time overlap, and the causal-wording rule (ADR-008) holds because the cause comes from the quote inside quotation marks. Numbers shown (overlap hours, coverage) come from the evidence rows and are number-checked. A match below the labelled precision threshold is not shown. |
| **4. "Explain this number" in popovers** (a plain-English rewrite of the definition, generated once per metric, not per visitor) | Medium: improves understandability (U1-U4) with a controlled use of an LLM. | Low: static text, reviewed once, version-controlled. | The text contains no data, only definitions already in `METRICS.md`; if it quotes a number it is rejected. Prefer hand-written text; an LLM only drafts it. |
| **5. Weekly report as a PDF** (every line, trend and incident, generated from the weekly gold release) | Medium: a deliverable a reader can share. | Low: template-driven, the model writes only the narrative paragraph. | Same evidence-object and numeric check as idea 2, over weekly rows. |

Recommended order: 4 (hand-written, no model) now as part of section 5 above, then 2 (the evidence
pipeline already exists), then 1 with suggested questions only, then 3 once the alert-labelling precision is
published. Each stays behind an "Experimental" label until its eval or check report is on the site.

## 7. Limits of this audit

- 3,055 elements were inventoried and every element type was exercised; popovers (1,968 buttons) were sampled
  (all on the short pages, about 40 evenly spread per long page), not all pressed.
- Touch was tested with Playwright's touch emulation, not a real device; the iOS Safari and Firefox behaviour of the native `<details>` and
  `<dialog>` elements was not tested.
- Understandability sections are my reading of the text and screenshots, not user testing.
- Numbers compared this run: 13; the go-live check earlier today compared 46 on the same release.
