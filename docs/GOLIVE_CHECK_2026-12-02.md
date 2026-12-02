# Go-live check of the redesign, 2 Dec 2026

## FINAL VERDICT: GO (re-check of 067f375, 2 Dec, 12:27 ET export)

The first check (933b8f7) was NO-GO on one blocker, React #418 on the home page. 067f375 fixes it and the
re-check below finds no blocker. The first check follows unchanged after this section, as the record of
what was found and fixed.

### Re-check of the preview at 067f375 (read-only; nothing pushed or deployed)

Preview `https://headway-boston-git-redesign-akshaygovindds-projects.vercel.app`; `origin/redesign` =
067f375; its server HTML has the fix (the pill's wrapper is a `<div>`, one GitHub link). Same tools as
below (Playwright, axe, the live API, one read-only `describe-alarms`). Raw results and screenshots in
`.local/golive/` (git-ignored).

| Check | Result |
|---|---|
| Home, hydration (#418) | `/` loaded 6 times (America/New_York, UTC, Asia/Tokyo, twice each): **clean, 6 of 6** (was 6 of 6 failing) |
| Console sweep, every route | 18 routes (`/`, 8 lines, `/pipeline`, `/slow-zones`, `/accessibility`, `/how-we-measure`, `/data`, `/about`, `/incidents`, `/forecast`, a 404) x 375 and 1440 px = **36 loads: 0 console errors or warnings, 0 uncaught errors, 0 failed requests** (the 404 page's own 404 resource excepted); all 200 (404 for the 404); axe 0 violations on all 36; no horizontal scroll; one h1 on each; no "Data unavailable" or error text. Live site, same sweep: also clean |
| Lines pill and Escape | Reads "7 of 8 lines with a reportable figure"; Enter opens the panel ("Red Line: spacing figure withheld, 44% coverage, below 50%", inside the viewport at both widths); **Escape closes it and focus returns to the pill (1440 and 375 px)**; no console output |
| Small findings | One GitHub link on the page (the header's); brand link 44 px tall; 375 px header 97 px, two rows, five links in one row at 44 x 44+ px, pill "Data 30 min ago FRESH" |
| Network interactions (1440 px) | 24 segments (first, middle, last of 8 lines): hover and focus tooltips identical and in the viewport, Escape closes both and keeps focus, Enter and click open the panel with the right "Explore" link, Escape returns focus: **24 of 24 on every check** |
| Phone sheet (375 px, touch) | 8 of 8 lines: opens, Escape closes, **focus returns to the tapped row 8 of 8**; no horizontal scroll with every disclosure open |
| Numbers vs API, same export | Preview and API `exported_at` both 12:27 ET (2026-12-02T17:27:40Z). **24 segment tooltips (value, coverage and gap count) and 22 card and accuracy figures match, 46 of 46**: e.g. Orange 83% (83.32) 86% cov. (85.9), Blue 82% (82.49), Green-B on time 47% (47.06), Green-E 38% (37.72), Mattapan 50% (50.41), Red withheld at 44% cov. (api 44), Orange 10-20 min 27 s (27.0), Green-B 90 s (89.5), Mattapan 93 s (92.65), Red 7 d 65% / 9% / 26% at 61% (65.39 / 9.07 / 25.53 at 60.9), Red countdown rows 88 (api 88) |
| "~20 s" popovers | All 7 on the home at 1440 and 375 px (and on `/lines/Orange`) state "Below our ±20 s timing precision; the measured median was N s" with N equal to the API (11, 11.5, 11.5, 13.5, 9.5, 12.5, 5.5; Orange 5-10 min 17) |
| Status pill word | Fresh at 31 min; with the clock advanced: +60 and +120 min DELAYED, +240 and +3000 min STALE (banner shown) |
| /lines/Red | Per-branch Marey and strips; countdown table 88 rows; arrival tables 68 (Braintree) and 96 (Ashmont) rows; 7 d shows 65% / 9% / 26% at 61% cov. "partial"; URL `#7d`; no console errors; no horizontal scroll at either width |
| Load | All 18 routes at once, twice: **0 5xx**, no error pages, 553 and 550 ms for all 18; alarm `headway-api-5xx` **OK** (state unchanged since 1 Dec 17:15 ET). Still warm: the edge serves cached ISR pages, so this is not a cold test and does not exercise the API |
| SEO | 18 routes: one distinct title, one h1 (none "Loading"), og:title, og:description, og:image and twitter:card on every one |

Unchanged caveats: canonical and og:url point at the production host by design; the load check cannot be
cold from here; the preview is identified by its content and Vercel's Ready state, not a printed SHA.

**Nothing blocks the go-live.** Remaining nits are the non-blocking ones already listed (F4, F5 below).

---

**Verdict on the 933b8f7 preview: NO-GO, one blocker (a React hydration error on the home page). Everything else passed. Superseded by the GO above.**
The blocker is a one-line fix (the pill's `<details>` sits inside a `<p>`); after it, this check should
be repeated for the home page only (section 1, console column) and the result would be GO.

Checked: the Vercel preview `https://headway-boston-git-redesign-akshaygovindds-projects.vercel.app`
(branch `redesign`; `origin/redesign` = 933b8f7; Vercel's commit status for 933b8f7 reads "Deployment has
completed"; the page carries the new code, "lines with a reportable figure"), against the live API
`https://zwapm6y771.execute-api.us-east-1.amazonaws.com`, and the current live site
`https://headway-boston.vercel.app` for comparison. Playwright (Chromium) at 375 and 1440 px, axe-core
(wcag2a/aa, wcag21a/aa, best-practice). Read-only: no fixes, no deploys, nothing pushed. The only AWS call
was one read-only `cloudwatch describe-alarms`. The preview was identified by its content, not by a
commit SHA (the site does not print one; the API's provenance commit, 1d9b055, is the API's).
Screenshots and raw results: `.local/golive/` (git-ignored; `live-*` and `preview-*` PNGs, `g_shots.json`,
`inter1.json`, `inter2.json`, `pop.json`, `floor.json`, `red.json`, `x.json`).

## Resolutions (after this check)

| Item | Resolution |
|---|---|
| B1, React #418 on `/` | The hero's `<p>` around the lines pill is a `<div>` (the pill is now `components/home/LinesPill.tsx`). Audit of the whole tree: `test/nesting.test.tsx` renders all 17 page variants (home, 5 line pages, 3 budget states, and every other route) in React's dev build and fails on any "cannot be a descendant" / "cannot contain" / hydration warning (a block inside `<p>`, `<a>` or `<button>`). Before the fix it failed on exactly one page, `/` (details/summary in `<p>`); the other 16 are clean. Conditional branches that no fixture renders are not covered by this audit. |
| The gap | `e2e/console.spec.ts`: every route in `e2e/pages.ts` plus a 404, at 375 and 1440 px, against the production build (`next start` over the mock API, as the whole e2e suite runs), fails on any console error or warning, `pageerror` (hydration errors are `pageerror`s in production: React #418/#423/#425) or failed request, after opening every disclosure. Run against the unfixed build it failed on `/` at both widths (the #418) and passed the other 42; on the fixed build all 44 pass. |
| F1, pill and Escape | Escape closes the panel and returns focus to the pill (small client component, `e2e/keyboard.spec.ts`; the client-JS list in `test/client-js.test.ts` names it). |
| F2, duplicate GitHub | The hero builder line has no GitHub link; the header's is the only one (tested in `test/home.test.tsx` and `e2e/keyboard.spec.ts`). |
| F3, brand tap target | The brand link is at least 44 px tall (`tap`), tested in `e2e/keyboard.spec.ts`. The 375 px header stays under 100 px. |

The verdict below is as written on the 933b8f7 preview: GO needs these fixes deployed and the home page
re-checked on the redeployed preview.

## Blocker

**B1. React error #418 (hydration mismatch) on `/` of the preview, every load, both widths, every
timezone tried (America/New_York, UTC, Asia/Tokyo; 6 of 6 loads).** The live site does not have it; no
other preview route has it. Cause, confirmed from the server HTML: fix (a) put the new lines pill
(`<details>` with a `<div>` panel) inside the hero's `<p class="mt-5 flex ...">`. A `<details>` is not
allowed in a `<p>`; the browser's HTML parser closes the `<p>` before it (in the server HTML as parsed,
`details.parentElement` is the `<section>`, and the "How we measure" link ends up outside the paragraph),
so React's tree and the DOM differ and React discards the server render for the root and re-renders on the
client. The page works (all checks below pass after hydration) but it logs an uncaught error on every home
visit, makes the first paint get replaced, and fails "no console errors". It did not appear in the earlier
local review (9e7e8b2) because the pill was a `<span>` then. The vitest and Playwright suites did not catch
it because they do not fail on console errors or on the parser's re-nesting. Recommendation: make the
wrapper a `<div>` (not a `<p>`), add a test that fails on any `pageerror`/console error on `/`.

## 1. Every route loads with data (preview and live, 375 and 1440 px; 18 routes x 2 widths x 2 sites = 72 loads)

Routes: `/`, `/lines/{Red, Orange, Blue, Green-B, Green-C, Green-D, Green-E, Mattapan}`, `/pipeline`,
`/slow-zones`, `/accessibility`, `/how-we-measure`, `/data`, `/about`, `/incidents`, `/forecast`, and a 404
(`/no-such-page`).

| Check | Live site | Preview |
|---|---|---|
| HTTP status | 200 everywhere, 404 for the 404 | same |
| "Data unavailable" or error text | none | none |
| axe violations | 0 of 36 loads | 0 of 36 loads |
| Horizontal scroll | none | none |
| Exactly one `h1` | all | all |
| Console errors or warnings | none (404 page: the one expected 404 resource) | **`/` at 375 and 1440: React #418 (B1)**; everything else none (404 page: the expected resource) |
| Failed requests | 0 | 0 |

## 2. The four fixes as deployed (preview)

| Fix | Result |
|---|---|
| (a) Lines pill | Reads "7 of 8 lines with a reportable figure". Opening it (1440 and 375 px, panel fully inside the viewport, no horizontal scroll) shows: "A line counts when its main figure (spacing for heavy rail, on time for light rail) is shown: at least 50% of what could be observed was observed. **Red Line: spacing figure withheld, 43% coverage, below 50%**". The API says Red's headway coverage is 43.0 (withheld). The pill is a native disclosure: it opens by tap or Enter and does not close on Escape (finding F1). It carries the blocker B1. |
| (b) "~20 s" popovers | All 7 "~20 s" buttons on the home (1440 and 375 px = 14 popovers) and 3 on `/lines/Orange` say "Below our ±20 s timing precision; the measured median was N s": Orange 11, Blue 11.5, Green-B 11.5, Green-C 14, Green-D 9.5, Green-E 12.5, Mattapan 5.5 (0-5 min), and on the Orange page 11, 11 and 17 (5-10 min). Each N equals the API's `median_abs_error_s` for the same row (cross-check, section 4). The "27 s" popover has no such note. |
| (c) 375 px header | Two rows: row 1 Headway and the pill (pill x 161-359, inside 375), row 2 the five links in one row (y 41 for all five): Lines 44 x 44, Pipeline 53 x 44, Accuracy 64 x 44, Methodology 88 x 44, GitHub 46 x 44, last right edge 359. Header height 85 px (was 133 before the fix, 178 on the old site). The pill word: "Data 44 min ago FRESH" at 44 min. With the browser clock advanced: +60 min "Data 1 h ago DELAYED", +120 min DELAYED, +240 min "Data 4 h ago STALE" with the stale banner, +3000 min "Data 2 days ago STALE". The server HTML says "checking" until the browser has its clock. The brand link is 28 px tall. |
| (d) Phone sheet focus | At 375 px with touch, the "Stretches of the <line>" list was opened for each of the 8 lines, one row tapped; the sheet (375 px wide, 344-372 px tall at the bottom of an 800 px screen) opened 8 of 8; Escape closed it 8 of 8; **focus returned to the tapped row 8 of 8** (it was 0 of 8 before the fix). Keyboard return to the bar also holds at 1440 px (24 of 24). |

## 3. Interactions (preview)

- **Network segments, 1440 px: 24 segments** (first, middle, last of each of the 8 lines). Per segment:
  hover tooltip, focus tooltip with identical text, tooltip inside the viewport, Escape closes both and keeps
  focus, Enter and click open the detail panel with "Explore <line> ->" to the right line, Escape closes
  the panel and focus returns to the segment: **24 of 24 on every check**. Sample: Alewife to Davis "Some
  bunching 62% of gaps within the band 63% cov. 149 gaps", Quincy Adams to Braintree "Not enough data".
- **Tab stops on the home (67):** skip link, brand, Lines, Pipeline, Accuracy, Methodology, GitHub, **the
  lines pill (summary)**, "How we measure", GitHub (hero); then for each line its name and exactly one
  network stop (16); then 8 cards, each one link plus one button (Red: "Why this is withheld"); then "How
  Headway works", 3 signal buttons, 14 accuracy buttons, Slow zones, Elevators and the footer. Every stop
  has a visible outline; nav links 44 px; card links 20 px as elements (stretched `::after` covers the
  card).
- **Popovers (5 sampled at 1440 and 375 px):** Orange card "How this was measured", Red card "Why this is
  withheld" (reason "coverage 42.9% is below 50%"), "~20 s", "27 s", capture "100.0%". All open, fit the
  viewport (1440: 512 px wide, 678-750 tall; 375: full-width sheet 626-746 tall of 900), close on Escape and
  return focus to the button. Sections Meaning / How it is calculated / Data / Coverage (+ Why withheld,
  + Timing precision where they apply).
- **/lines/Red:** per-branch Marey charts and "Station by station" strips (Braintree branch: North
  Quincy and Quincy Adams to Braintree, no Fields Corner; Ashmont branch: Fields Corner and Shawmut to
  Ashmont, no North Quincy); **countdown table 88 rows** (API: 88); arrival tables 81 (Braintree) and 82
  (Ashmont) rows; "24 h" shows Red's headway figures withheld (43% cov.); "7 d (7 days available)" shows
  65% / 9% / 26% at 61% cov. "partial" with the URL `#7d`; Marey table first row "Davis 77871401 10:07
  Observed"; 8 disclosures start closed; no horizontal scroll at either width; no console errors on the
  page.

## 4. Cross-check against the API at the same export

Preview export 11:28 ET; the API's `/v1/meta` `exported_at` read at the time of the check:
2026-12-02T16:28:04Z = 11:28 ET. Same export. Segment data to 11:00 ET.

| Page value | API value |
|---|---|
| Orange evenly spaced 83%, 85% cov. | 82.8, 84.8 |
| Blue 82%, 82% cov. | 82.47, 81.8 |
| Green-B on time 48%, 78% cov. | 47.65, 78.1 |
| Green-C 48%, 77% | 48.21, 76.9 |
| Green-D 52%, 73% | 52.01, 72.6 |
| Green-E 38%, 70% | 37.64, 70.3 |
| Mattapan 51%, 82% | 51.1, 81.9 |
| Red withheld, 43% cov. | null, 43.0 |
| Orange 10-20 min 27 s | 27.0 |
| Blue 10-20 min 49 s | 48.5 |
| Green-B 89 s, Green-C 78 s, Green-D 64 s, Green-E 73 s, Mattapan 89 s | 88.5, 78.0, 63.5, 73.0, 89.0 |
| "~20 s" notes (Orange 11, Blue 11.5, Green-B 11.5, Green-C 14, Green-D 9.5, Green-E 12.5, Mattapan 5.5) | the same seven 0-5 min medians |
| Red 7 d 65% / 9% / 26%, 61% cov. | 65.38 / 9.03 / 25.59, 61.0 (read 2 Dec, earlier) |
| Red countdown rows 88 | 88 |
| Red cards: Not enough data 43% | coverage 43.0, withheld |
| 24 segment tooltips (e.g. Alewife to Davis 62%, 63% cov.) | `/segments` rows, matched in the earlier review of the same build at 9e7e8b2; on this export the first rows read 62% / 63% / 149 gaps |

**30 figures compared, 30 match** (displayed value = API value rounded half up; "~20 s" is the floor rule
over the true medians shown in the popovers). Note: the earlier review's per-segment table was read at an
earlier export; this run did not re-fetch the 24 segment rows, so the segment line above is a spot check
(the three first rows read), not a full recomparison.

## 5. Load (all 18 routes opened at once, twice)

| Pass | Wall time for all 18 | 5xx responses | Error pages / text | Per-route status and time |
|---|---|---|---|---|
| 1 (new browser) | 576 ms | 0 | none | 200 on 17 routes (430-510 ms each), 404 on `/no-such-page` (481 ms) |
| 2 (second browser) | 513 ms | 0 | none | 200 on 17 (378-462 ms), 404 on the 404 (395 ms) |

Limits: both passes are warm. The preview serves cached ISR pages (5 min), so neither pass was cold at the
edge and neither exercised the API; I cannot purge the edge cache from here. CloudWatch alarm
`headway-api-5xx`: **OK** (threshold 5 in the period; last evaluation "0.0 not greater than or equal to
the threshold (5.0)"; state unchanged since 1 Dec 17:15 ET). No 5xx observed in my own requests to the API
(about 60 calls during the check).

## 6. SEO and preview basics (server HTML, `curl`)

- Every route has a distinct `<title>` ending "| Headway" (home: "Headway — Boston subway reliability you
  can check"), og:title, og:description, og:image (`/opengraph-image`, 200 `image/png`, 45 kB),
  `twitter:card` summary_large_image, and a canonical on the production host
  (`https://headway-boston.vercel.app/...`, as set by `NEXT_PUBLIC_SITE_URL`). The 404 is `noindex`, has no
  canonical and the title "Page not found | Headway".
- The server HTML of each route has exactly one `h1`, with the real heading (home: "Boston subway service,
  measured from public feeds."); **no h1 reads "Loading"**. The word "Loading" appears once in the home
  server HTML, as an `sr-only` status inside a loading skeleton (`role="status"`), on the live site too;
  it is not a heading.
- `/robots.txt` 200 (Allow, Sitemap), `/sitemap.xml` 200, `/icon.svg` 200.

## 7. Other findings (not blockers)

- F1. The lines pill panel does not close on Escape (native `<details>`), and it is a stop in the tab order
  between the header and the hero links; it closes by pressing the summary again.
- F2. The hero's "GitHub" duplicates the header's GitHub (two stops).
- F3. The brand link is 28 px tall (the other header targets are 44 px).
- F4. Canonical and og:url on the preview point to the production host (by design, `NEXT_PUBLIC_SITE_URL`).
- F5. The load test could not be cold (see section 5).

## 8. What would turn this into GO

Fix B1 (change the hero `<p>` that wraps the pill to a `<div>`), redeploy, load `/` at both widths with no
console error, and confirm the pill still opens and names Red. Nothing else here blocks.

---

# Clarity-pass go-live check (preview at 6cc619a, 2 Dec 2026, 20:30 UTC)

Preview: `https://headway-boston-git-redesign-akshaygovindds-projects.vercel.app`, built from `origin/redesign`
at 6cc619a, against the live API. Read-only. Playwright (Chromium) at 375 and 1440 px; axe-core 4
(wcag2a, wcag2aa, wcag21aa, best-practice). Scripts and screenshots: `.local/golive2/`.

## Verdict: **GO**

No blockers. Two cosmetic notes below (N1, N2).

## 1. Every route at 375 and 1440 px (21 routes x 2 = 42 loads)

Routes: `/`, 8 lines, 4 budget URLs (empty form; Davis to Harvard; Alewife to Braintree 24 h; the form
alone), `/slow-zones`, `/accessibility`, `/incidents`, `/forecast`, `/pipeline`, `/how-we-measure`, `/about`,
`/data`, and a 404.

| Check | Result |
|---|---|
| Status | 200 on all 40 real pages; 404 for `/no-such-page` |
| Console errors, warnings, `pageerror`, failed requests (production build, so hydration errors such as #418 would show) | **0 on all 42**; the only console line is the 404 page's own "Failed to load resource: 404" |
| axe violations | **0 on all 42** |
| Horizontal scroll | none on any (document width equals viewport) |
| One real `h1`, no "Data unavailable" / "unavailable right now" text | yes, on all 42 |
| Data present | page text 2.2k to 10k characters on every page (`/data` 56k); the home shows 8 line cards with figures |

## 2. Clarity-pass items as deployed

| Item | As deployed |
|---|---|
| U1 plain line | "Evenly spaced means trains arrive about when the timetable says, with similar gaps between them. Each bar is the stretch between two stations, over the last 24 hours." |
| U1/V3 legend | Above the diagram at 1440 and 375: patterns plus "Bunched: trains arrive together · Gap: a long wait. Each state has its own pattern as well as its colour." Chevron patterns present in the DOM (134 "some bunching", 102 "bunched") |
| U3 coverage words | Cards read "86% of trips observed"; no "cov." anywhere on the home page |
| One name for the withheld state | Red's card reads "Not enough data · 44% of trips observed"; button "Why there is no figure"; its popover section "Why there is no figure: ... coverage 44.4% is below 50%" |
| Caption under the cards | "Red, Orange and Blue are judged on spacing; Green and Mattapan on on-time arrival." |
| Three clocks | "Data to 15:00 ET ... Exported 15:26 ET ... Updated in the header ..." (the API's `exported_at` is 20:26:51Z = 15:26 ET) |
| "toward <terminus>" | Incidents: "toward Riverside", "toward Government Center", "toward Braintree or Ashmont"; forecast has a Toward column; no "Direction 0/1" on incidents, forecast, slow zones or the home. Slow zones had nothing flagged (0 slow stretches), so no direction text appears there to check |
| A3 Marey title | /lines/Orange: "Trains toward Forest Hills, 14:00-15:00 ET", and a disclosure "Trains the other way, toward Oak Grove" |
| A1 focus ring | Keyboard focus on the 24 hours / 7 days control: 3 px solid outline (rgb 43,62,168). Labels read "24 hours" and "7 days" |
| A2 metadata button | "Data for this page" caption; "Download metadata (.txt)" downloads `headway-Orange.metadata.txt` |
| A4 incident note | Open incidents carry a neutral "Still open" chip (1 present) |
| A5 footer | About, Slow zones, Elevators, API, Data contracts, Status, Incidents, Forecast (not validated) |
| A8 skip link | Tab focuses "Skip to content"; Enter moves focus to `MAIN#main` |
| A11 / A20 pipeline links | `docs/SLO.md` (twice) and the coverage analysis anchor in MEASUREMENTS |
| A12 | Nav item "Lines" goes to `/#lines` |
| A15 | Forecast baselines shown once per line (8 notes) |
| "~20 s" | Popover (1440 and 375): "Below our ±20 s timing precision; the measured median was 11 s." (API: Orange 0-5 min median 11) |
| Lines pill | "7 of 8 lines have a figure, Why not all?"; the panel names Red ("spacing figure withheld, 44% coverage, below 50%"); Escape closes it and focus returns to the summary |
| Network | Tooltip on focus (segment name, 24 h and 7 d, status word, coverage, gaps measured); ArrowRight moves along the line; Enter opens the panel; Escape closes it and focus returns to the same segment; 148 segment buttons |
| Phone header | 97 px, two rows, pill "Updated 47 min ago FRESH" |
| **V1, first laptop screen (1440 x 800)** | h1 on one line (48 px). Network rows start at y = 448; **five lines are fully inside the 800 px screen** (Red 448, Orange 512, Blue 576, Green B 640, Green C 704-740), Green D is cut at the fold (768-804) |

## 3. Numbers against the API (live `/v1`, 31 checked, all match)

| Card (home) | Shown | API |
|---|---|---|
| Orange spacing | 82% | headways `pct_within_band` 81.89 |
| Blue spacing | 84% | 83.53 |
| Red spacing | Not enough data | withheld (headway coverage 44.4%) |
| Green B / C / D / E on time | 46 / 46 / 49 / 40% | 45.69 / 45.64 / 48.85 / 40.26 |
| Mattapan on time | 53% | 52.9 |
| "of trips observed" Red, Orange, Blue | 44, 86, 86% | 44.4, 85.9, 85.8 |
| Green B, C, D, E, Mattapan | 78, 76, 71, 73, 82% | 77.9, 76.2, 71.1, 72.6, 81.7 |
| Exported time | 15:26 ET | 2026-12-02T20:26:51Z |
| Median error, Orange 0-5 min | 11 s (popover) | 11 |
| Red withheld coverage in the pill panel and popover | 44% / 44.4% | 44.4 |

Rounding follows the pages' own rule (whole percent); none differs by more than rounding.

## 4. Load

All 18 routes requested at once, twice (with `cache-control: no-cache`): 239 ms and 155 ms wall time, **0 5xx**,
no error text, every response an edge HIT (ISR), so neither pass reached the API. CloudWatch `headway-api-5xx`
(one read-only `describe-alarms`): **OK**, state unchanged since 1 Dec 17:15 ET.

## 5. Notes (not blockers)

- N1. The home card button for a withheld line reads "Why there is no figure", but its dialog title still says
  "How this was measured" (the section inside is "Why there is no figure"). Wording only.
- N2. Slow zones has nothing flagged today, so the "toward" wording there could not be checked on the deployed
  page (it is covered by unit tests).
- The load test is warm, as before (cannot purge the edge cache from here).
- The preview's canonical and og:url still point at the production host, by design.
