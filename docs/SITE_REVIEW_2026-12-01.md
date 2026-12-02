# Live site review, 2026-12-01

Read-only review of https://headway-boston.vercel.app against the live API
https://zwapm6y771.execute-api.us-east-1.amazonaws.com (nothing deployed, nothing fixed). Run with
Playwright (Chromium) between 19:55Z and 21:05Z; the API export moved from `19:26:40Z` to
`20:25:47Z` (as of 15:00 ET) during the run, so numbers are compared only against the export the
page was rendered from.

Scope: 21 routes (home, 8 lines, 2 budget URLs, pipeline, slow zones, accessibility, incidents,
forecast, how-we-measure, data, about, sitemap, robots, a 404) at 375 px and 1440 px: full-page
screenshots, axe (WCAG 2.0/2.1 A and AA plus best-practice), horizontal scroll, off-screen and
clipped elements, console errors and failed requests, headings, titles, og/twitter tags, raw server
HTML. On `/lines/Red`: metric popovers (14 of the 154 buttons, every 11th, at both widths) with the
lineage panel opened in each, the 24 h / 7 d toggle, the budget form, one CSV download.

Screenshots are in `.local/site-review/` (git-ignored, local only), named
`<route>-<width>.png`: `home-375.png`, `lines_Red-1440.png`, `pipeline-375.png`,
`accessibility-1440.png`, `incidents-1440.png`, `popover-375-0.png`, `budget-submitted-375.png`
and so on. Page texts (`*.txt`), `results.json`, `interactions.json`, the API responses used and
the downloaded CSV are next to them.

## What passed

- No horizontal page scroll and no element past the viewport on any route at either width.
- axe: zero violations on all 42 route/width pairs, and with a popover open at both widths.
- No console errors or failed requests, except the 404 page's own 404 resource.
- Every route has a title, description, canonical, `og:*` and `twitter:*` tags (`og:image` and
  `twitter:image` resolve with 200); budget pages and the 404 are `noindex`.
- Withheld and partial states follow the rule: below 50% coverage the number is replaced by "Not
  enough data · N% cov." (Red Andrew to JFK/UMass 18%, Shawmut to Ashmont 39%, forecast 8% and 0%,
  budget Alewife to Braintree "No budget yet"); 50 to 70% is badged "partial" (Red 58%, 64%);
  70% and over has no badge. Spot-checked across the pages.
- Every metric opens a popover with meaning, n, coverage, freshness, window and what was left out;
  the lineage panel opens inside it; 10 of the 14 sampled opened and closed with Escape, all within
  the viewport at 375 px.
- The budget form works end to end (Davis to Harvard: "Usually 5 min, leave 6 min to arrive on
  time 95% of the time", 81% cov.), and the CSV downloads (`headway-Red.csv`, 27,700 bytes, one
  row per number with `coverage_pct`, `withheld_reason`, `freshness`).
- Every number checked against the API matches (table below).

## Findings, ranked

### 1. High: elevator "21 h · 88% cov." on every long outage; coverage there is not capture completeness

- **Page, viewport:** `/accessibility`, both. Screenshot `.local/site-review/accessibility-1440.png`.
- **Evidence:** 17 of the 18 stations out now show exactly `21 h` and `88% cov.` (the 18th, Kenmore, was out 16 h;
  17 API rows have `outage_hours = 21.0`, and every row has `coverage_pct = 87.5`,
  `coverage_numerator 21`, `coverage_denominator 24`), including an escalator out for 3.7 years. The
  home page says captures are 100.0% and the SLO says capture completeness 99.88%.
- **Cause (from `agg_accessibility_outages.sql` and the gold data):** `coverage_pct` is the window
  hours that count (`int_window_hours` minus `data_outage` hours) over a fixed 24. Two things make
  the numerator 21: (a) `int_window_hours` only has hours that exist in
  `agg_line_reliability_hourly`, so the overnight hours with no service (ET hours 0 to 3, hour 4
  has 3 lines) are missing: the window has 22 service hours (the home page's own "1 of 22 hours");
  (b) the hour in progress is flagged `data_outage`: `/v1/pipeline/heartbeat` ends with
  `2026-12-01T19:00:00Z expected_runs 10, missed_runs 0, data_outage true` (`int_hour_flags` flags an
  hour with fewer than 55 capture minutes, which is every hour that has not finished). 22 − 1 = 21;
  21 / 24 = 87.5%. So "88% cov." is service hours over wall-clock hours less the current partial
  hour, not data we failed to capture, and "21 h" is the most any outage can show.
- **Same cause elsewhere (consistent with, not proven):** the popover on every Red number says
  "Left out: 28 headways in hours when our own capture had a gap (not evaluated)" while capture is
  100%, and the home checks "Late data" and "Predictions seen" fail for exactly "1 of 22 hours".
- **Severity reason:** a systematically wrong-looking number on a page whose purpose is trust; the
  "partial" band logic is not reached (88%) so nothing warns.
- **Suggested fix:** exclude the in-progress hour from the window (end windows at the last complete
  hour) or do not flag it as an outage; take the coverage denominator from the window's service
  hours, not 24; show an outage that covers the whole window as "all 22 service hours" (or "all of
  the last 24 h") rather than a capped number.

### 2. Medium: at 375 px the deciding columns of the tables are off-screen

- **Pages, viewport:** `/pipeline`, `/accessibility`, `/slow-zones`, `/forecast`, `/data`, budget
  results, and `/lines/*` trip-time and accuracy tables; 375 px. Screenshots
  `pipeline-375.png`, `accessibility-375.png`.
- **Evidence:** each table sits in a labelled, focusable scroll region (good) but the hidden
  columns are the answer: SLO "Based on" and "Status" (Met / Not met), pipeline "Duplicate
  deliveries" and "Quarantined records" (the 1,557 is never seen on a phone without scrolling),
  accessibility "Outage hours", "Outages", "Longest open outage", slow zones "Severity", "Seen",
  "Trips", forecast "Last 60 minutes" and "MBTA reference", budget "Buffer". The first visible
  column is cut mid-number ("77.27" at the edge of the SLO table). No visual cue other than the cut
  number.
- **Suggested fix:** stack rows as cards below 640 px (label: value), or at least put the status or
  the number column first and add a fade or "scroll" hint.

### 3. Medium: the main navigation is clipped at 375 px

- **Page, viewport:** all pages, 375 px (`home-375.png`, `popover-375-0.png`).
- **Evidence:** `ul.nav-tabs` is 343 px wide with 521 px of content: "Pipelir" is cut, Methodology and
  GitHub are off-screen. It is scrollable but not focusable and has no label or cue.
- **Suggested fix:** wrap to two rows or a menu button; if it scrolls, add a cue and `tabindex=0`.

### 4. Medium: the server HTML has two h1s, the first one "Loading"

- **Pages:** `/`, `/lines/*`, budget, `/pipeline`, `/slow-zones`, `/accessibility`, `/incidents`,
  `/forecast`, `/data` (9 of 12 HTML routes; `/how-we-measure`, `/about`, the 404 are clean).
- **Evidence:** `curl` of each page returns `<h1 class="sr-only">Loading</h1>` ahead of the real h1
  (Red page: 5 occurrences of "Loading"). After hydration the DOM has one h1 and axe passes, so only
  non-JS readers, crawlers and unfurlers see it.
- **Cause:** `src/app/loading.tsx` renders an sr-only h1.
- **Suggested fix:** render a `<div role="status">` with "Loading" instead of an h1.

### 5. Medium: `/incidents` is 20,218 px tall and its headings are run together

- **Page, viewport:** `/incidents`, both. Screenshot `incidents-1440.png`.
- **Evidence:** 110 incidents on one page; each `h2` has no separators, so the heading text is
  "Green-BDirection 0Dec 1, 2026, 12:00 to Dec 1, 2026, 14:00Open" (screen-reader heading list and
  document outline). Four Green Line and Red incidents show "Open" for the same 12:00 to 14:00
  hours, the same 2-hour minimum, at 57 to 67% coverage; the page says the rule is not validated.
  HTML weight 420 KB.
- **Suggested fix:** separate the parts of the heading (line as the h2, the rest in a `p` or
  visually-hidden spaces); paginate or group by day; collapse repeats.

### 6. Low: duplicated names and rows in the station lists

- **Pages:** `/lines/Red` (and the other lines), `/`, `/slow-zones`; both viewports.
- **Evidence:** accessible names repeat: "Alewife to Davis: Alewife to Davis: some bunching, 70% within
  the band, 71% cov."; Red lists "Andrew to JFK/UMass" twice and the station axis "JFK/UMass" twice
  (the two branches); slow zones lists "Andrew to JFK/UMass: not flagged" twice.
- **Suggested fix:** one name per row; label the branch ("toward Ashmont"/"toward Braintree") or
  list the shared segment once.

### 7. Low: slow zones summary contradicts its table; no coverage on the headline count

- **Page, viewport:** `/slow-zones`, both. Screenshot `slow-zones-1440.png`.
- **Evidence:** "Where, line by line: Red Line: every segment not flagged" while the table lists Red
  Ashmont to Shawmut as slow (85 s, evening, "Moderate") and another at 39% cov.; the lines list
  draws direction 0 only (stated in small print). "Slow in our data: 2" has no coverage or window
  badge beside it.
- **Suggested fix:** flag a segment in the list if either direction is flagged, or draw both; give
  the count its window and coverage.

### 8. Low: the pipeline page gives the quarantine total with no reason

- **Page, viewport:** `/pipeline`, both.
- **Investigation (30 Nov, 1,557 records):** all are correct rejections, no fault in the pipeline.
  `agg_quarantine_reasons` and the raw `quarantine/` objects: 1,370 `invalid_coordinates` in
  `vehicle_positions`, 1,366 of them route `Shuttle-Generic` (vehicle ids `ynk205` to `ynk345`, trip ids
  like `BL-117920003`) reporting positions in New York (about 40.76, -73.98) and Newark (40.65, -74.18),
  outside the city bounding box, between 14:45Z and about 16:00Z, plus 4 on route 59; and 187
  `timestamp_out_of_range` in `trip_updates`, all Green-B (140 raw records in the UTC day, 05:00 to 08:00Z; 187 for the 30 Nov local date),
  predicted arrival more than 6 h before it was fetched. The earlier spikes are the same two kinds
  (28 Nov: 235 and 204).
- **Gap:** the page shows only the total, so 1,557 reads like a fault; the reason breakdown is
  already in gold (`agg_quarantine_reasons`).
- **Suggested fix:** a second column or a row note with the top reason; say that a shuttle fleet
  reporting out-of-area positions is expected to be rejected.

### 9. Low: pipeline "polls failed" denominators change without explanation

- **Page:** `/pipeline`, daily runs. 25 Nov "0 of 1440", 26 Nov "0 of 3419", 27 Nov "0 of 5733",
  28 Nov "0 of 5759", 29 Nov "60 of 5759", 30 Nov "0 of 5105" against 1,440 runs a day: vehicle
  poll spacing changed (stated only in the lineage text: "about three times a minute since 30 Nov").
- **Suggested fix:** a one-line note under the table, or "polls" renamed so the denominator is clear.

### 10. Low: forecast baselines show "100% cov." on 4 of 21 service days

- **Page:** `/forecast`, Red: "Typical for this hour 299 s, 100% cov." and persistence "447 s, 100% cov."
  while the status line says "Gate: 4 of 21 service days". Coverage here is the share of the
  baseline's own rows, not history depth; a reader will take 100% as strong evidence.
- **Suggested fix:** label the baseline's n of days beside the badge, or cap the badge to
  "partial" until the gate.

### 11. Low: an unknown station in the budget URL is ignored silently

- **Page:** `/lines/Red/budget?from=place-davis&to=place-harvard` (ids copied from the repo's test
  fixtures; the live ids are `place-harsq` and so on). Returns 200 with an empty form, no message.
  `.local/site-review/lines_Red_budget_from_place-davis_to_place-harvard-1440.png`.
- **Suggested fix:** "Harvard is not a station on this line" with the valid list, and 422/404 or
  `noindex` as now.

### 12. Low: the 24 h / 7 d choice is not in the URL

- **Page:** `/lines/Red`. Choosing 7 d changes the numbers (Red evenly spaced 67%, 63% cov., matches
  the API's 66.59%) but the URL stays `/lines/Red`, so a 7 d view cannot be shared or reloaded.

### 13. Low: the sitemap omits two nav pages

- **Evidence:** `sitemap.xml` has 15 URLs: no `/slow-zones` and no `/accessibility` (both in the
  main nav). Cause: `PATHS` in `src/app/sitemap.ts`.

### 14. Low: titles and previews

- Line titles use the raw id ("Green-B line | Headway", "Mattapan trolley | Headway") against the h1
  "Green Line B"; every page shares one generic `og:image` (`/opengraph-image`); the 404's title is
  the site default, not "Page not found". No broken previews.

### 15. Low: heavy server HTML

- `/lines/Red` 795 KB, `/data` 510 KB, `/incidents` 420 KB, `/forecast` 366 KB, `/` 240 KB (HTML
  plus the inline data payload), against 20 to 50 KB for the text pages.

### 16. Info: first visitor after the cache expires sees the previous export; pages refresh independently

- Pages revalidate on request (`x-nextjs-stale-time: 300`, `age` up to 230 s on the home page). At
  20:52Z the home page showed the 15:25 ET export while `/lines/Red` was still on the older one:
  home "60%" and line page "61%" for Red evenly spaced, "30%" vs "31%" gaps, "40%" vs "41%" on time,
  all resolved on the next request. Each page labels its own as-of time and hydration refreshes the
  "updated N min ago" label (checked: 34 min at 21:00Z for a 20:25:47Z export), so nothing is
  mislabelled.

### 17. Info: 4 of the 14 sampled popover buttons could not be scrolled into view

- On `/lines/Red`, buttons 44, 55, 66 and 77 of 154 (values "37.0 min", "281 s", "36 s", "37.7 min",
  trip-time cells) time out on `scrollIntoViewIfNeeded` at both widths.
- **Root cause (2 Dec, read-only on the live page):** not a defect. The page renders both windows and the
  24 h / 7 d radios hide the one not chosen (`.win-7` or `.win-24` is `display:none`). My script counted
  the buttons of both windows; the ones it could not scroll to are the 7-day copies (`getBoundingClientRect`
  is 0 x 0 and every hidden button has `.win-7` as an ancestor: 33 hidden on load, none outside the 7-day
  panel; with `#7d` chosen the 37 hidden are all in `.win-24`). Every button is reachable in the window
  that shows it, and a hidden one is out of the tab order. Fix: a Playwright check that each metric
  button is visible in exactly one window (`e2e/polish.spec.ts`); no site change.

## Number cross-check (site vs API, same export `20:25:47Z`, as of 15:00 ET)

Every comparison agrees after rounding (the site rounds to a whole percent; SLOs to two decimals).

| # | Page | Number | Site | API | Match |
|---|---|---|---|---|---|
| 1 | `/` | Red evenly spaced / coverage | 60% / 58% | 60.27 / 57.5 | yes |
| 2 | `/` | Orange evenly spaced / coverage | 82% / 77% | 81.78 / 76.9 | yes |
| 3 | `/` | Blue evenly spaced / coverage | 85% / 88% | 85.35 / 88.0 | yes |
| 4 | `/` | Green B on time / coverage | 48% / 76% | 48.4 / 76.2 | yes |
| 5 | `/` | Green C on time / coverage | 46% / 75% | 46.44 / 75.1 | yes |
| 6 | `/` | Green D on time / coverage | 50% / 72% | 50.43 / 72.0 | yes |
| 7 | `/` | Green E on time / coverage | 41% / 74% | 41.3 / 73.7 | yes |
| 8 | `/` | Mattapan on time / coverage | 52% / 81% | 51.59 / 81.2 | yes |
| 9 | `/` | Captures, last 24 h | 100.0% | heartbeat: 0 missed of 1,390 runs | yes |
| 10 | `/pipeline` | SLO arrival coverage 30 d | 77.23%, 305,809 of 395,962, 10 days, Not met | 77.23, same counts, met false | yes |
| 11 | `/pipeline` | SLO arrival coverage 7 d | 77.70%, 215,345 of 277,148 | 77.7, same | yes |
| 12 | `/pipeline` | SLO arrival coverage, disrupted 30 d / 7 d | 16.10% (689 of 4,280) / 24.72% (288 of 1,165), "Too few days" | same, counts_toward_slo false | yes |
| 13 | `/pipeline` | SLO capture completeness 30 d / 7 d | 99.88% (13,140 of 13,156) / 99.84% (9,336 of 9,351), Met | same | yes |
| 14 | `/pipeline` | SLO gold freshness 30 d / 7 d | 99.42% (170 of 171) / 99.36% (155 of 156), Met | same | yes |
| 15 | `/pipeline` | SLO transform success 30 d / 7 d | 98.26% (169 of 172) / 98.72% (154 of 156), Not met | same | yes |
| 16 | `/pipeline` | Daily runs 25 Nov to 1 Dec | 1440 ×6, 910 | `runs` 1440 ×6, 910 | yes |
| 17 | `/pipeline` | Vehicle polls failed 29 Nov | 60 of 5759 | error 60, ok 5699 | yes |
| 18 | `/pipeline` | Trip update failures 29 Nov | 15 of 1440 | 15 | yes |
| 19 | `/pipeline` | Quarantined 30 Nov | 1,557 | 1,557 (and = 1,370 + 187 in `agg_quarantine_reasons`) | yes |
| 20 | `/pipeline` | Quarantined 28 Nov | 439 | 439 (235 + 204) | yes |
| 21 | `/accessibility` | Stations out now | 18 of 124 | 18 of 124 | yes |
| 22 | `/accessibility` | Alewife, Arlington, Beachmont outage hours | 21 h | 21.0 | yes (see finding 1) |
| 23 | `/accessibility` | Coverage on those rows | 88% | 87.5 | yes (see finding 1) |
| 24 | `/lines/Red` | Evenly spaced, bunched, gaps | 60% (58% cov.), 9%, 31% | 60.27 (57.5), 8.69, 31.04 | yes |
| 25 | `/lines/Red` | On time (secondary) | 41% | 41.05 (cov 62.1) | yes |
| 26 | `/lines/Red`, 7 d | Evenly spaced, coverage | 67%, 63% | 66.59, 63.4 | yes |
| 27 | `/lines/Red/budget` | Davis to Harvard usual / leave, coverage | 5 min / 6 min, 81% | n/a: read from the page and CSV; CSV row Alewife to Davis 69.23% / 70 | consistent |

An earlier pass at 20:52Z showed apparent mismatches on `/lines/Red` (61% vs 60.27, 30% vs 31.04,
40% vs 41.05): that page was rendered from the previous export (finding 16), and agreed once it
refreshed. Three of the first-pass SLO values (77.27%, 77.76%, 99.88%) were the 19:26Z export's and
matched it exactly.

## Not covered

Lighthouse/performance timings, keyboard-only walkthrough beyond axe, screen-reader output,
Safari/Firefox, the Streamlit app, the 375 px popover for all 154 buttons, and `from == to` in
the budget form.

## Status after the fixes (2 Dec)

Fixed in the repository, not deployed (`make deploy` and a site deploy are pending): 1 (hour in
progress, accessibility coverage, "all N service hours"), 2 and 3 (phone tables as cards, wrapping
nav), 4 (loading is a status region), 5 (incidents grouped by day, heading is line and direction),
6 (names once, trunk once), 7 (slow zones match by station name: the real cause was platform ids that
differ by direction), 8 and 9 (quarantine reasons, notes), 10 (forecast note), 11 (unknown station
message), 12 (`#7d`), 13 (sitemap), 14 (titles, 404). Not done: 15 (HTML weight). 17 was root-caused afterwards: hidden 7-day copies, not a defect (see its entry). The 04:00 checks question was settled afterwards: it is the start-of-service hour (25 trip-stops, first trip 04:45), and the quality checks now read `no_service` for an hour under 3 % of the busiest hour (METRICS, No service); no other hour's status changed on the production copy. New cause found for the
5xx of the review (INCIDENTS, 1 Dec 21:06Z): page regenerations in parallel, saturated reservation,
cold starts, and failed renders cached.
