# Go-live check of the labels pass, 3 Dec 2026

## FINAL VERDICT: GO (re-check of 8eb41ee)

The first check (5f80524) was NO-GO on one accessibility failure on `/pipeline`; 8eb41ee fixes it, and the
re-check below finds nothing that blocks. The first check follows unchanged, as the record of what was found.

### Re-check of the preview at 8eb41ee (read-only; nothing pushed or deployed)

Same preview, `origin/redesign` = 8eb41ee, Playwright (Chromium) and axe-core (wcag2a/aa, wcag21a/aa,
best-practice), `.local/golive3/re.mjs`.

| Check | Result |
|---|---|
| `/pipeline`, axe | **Clean at 375 and 1440 px** (was `link-in-text-block` x3 at both) |
| Transform-miss note | Its three incident links compute `text-decoration-line: underline` at both widths |
| Home heartbeat | "No gap in fresh data in the last 24 hours" at both widths (was "0 min at 17:00 ET") |
| Three other routes (`/lines/Blue`, `/slow-zones`, `/how-we-measure`) and the home page | 0 console errors or warnings, axe clean, at both widths |

Unchanged: the numbers check (52 of 52 against the API) and the labels-pass items stand from the first check;
the changes in 8eb41ee are an underline rule, a fixture and one sentence. The 404 page's own "404" console line
and the preview being identified by content rather than a printed SHA remain the only notes.

---

**Verdict on the 5f80524 preview: NO-GO, one blocker. Superseded by the GO above.**

Checked: the Vercel preview `https://headway-boston-git-redesign-akshaygovindds-projects.vercel.app`
(`origin/redesign` = 5f80524; the preview's HTML carries the new strings, "rebuilds its numbers hourly",
"of gaps observed", "of arrivals observed"), against the live API
`https://zwapm6y771.execute-api.us-east-1.amazonaws.com` (export 22:26Z, 17:26 ET). Playwright (Chromium) at 375
and 1440 px, axe-core (wcag2a/aa, wcag21a/aa, best-practice). Read-only: no fixes, no deploys, nothing pushed, no AWS
calls. Scripts and raw results in `.local/golive3/` (git-ignored).

**The blocker.** `/pipeline` has a **serious** axe violation at both widths, `link-in-text-block` x3: the three
incident links in the transform-miss note (`TransformMiss`, added in the 2 Dec credibility pass, shown only while the
30-day transform objective is missed) have a colour contrast of 1.4:1 with the surrounding text (#2b3ea8 on #566070) and
no underline, so they are told apart by colour alone (WCAG 1.4.1). It shows now because the objective is missed (98.65%
against 99%); the repository's axe suite runs against the mock API where it is met, so the note never rendered under
axe. Fix: underline the links in that list (or give them the site's link style), and add `/pipeline` with the
objective missed to the axe e2e. After it, repeat `/pipeline` only; the result would be GO.

## Results

| Check | Result |
|---|---|
| Console, every route | 20 routes (`/`, 8 lines, two budget pages, `/slow-zones`, `/accessibility`, `/incidents`, `/forecast`, `/pipeline`, `/how-we-measure`, `/about`, `/data`, a 404) x 375 and 1440 px = 40 loads: **0 console errors or warnings and no hydration error**; the only message is the browser's own "404" line on the 404 page |
| Status, titles, layout | All 200 (the 404 is 404); one h1 on every route; no horizontal scroll at 375 px; no "unavailable" or error text on any route (data present) |
| axe | **38 of 40 loads clean; `/pipeline` fails at both widths (above)** |
| Numbers against the API | **52 of 52 match.** SLO table: 10 rows x actual and days (20 values) against `/v1/slo`. Home cards: 8 lines x value and coverage (16) against `/headways` and `/reliability` (Red 62% / 57% = 61.96 / 56.5, and so on). Accuracy plot: 8 lines x 10-20 min median and coverage (16) against `/accuracy` (57 s is 56.5 rounded half up, 59% is 58.5; the page rounds .5 up, the API stores the half) |

## The labels-pass items as deployed

| Item | As deployed |
|---|---|
| Real date windows | `/pipeline`: "Nov 22–Dec 3, 12 days of data (not yet 30)" for arrival coverage and capture; "Nov 24–Dec 3, 10 days of data (not yet 30)" for gold freshness and transform success; "Dec 2–Dec 3, 2 days" and "Dec 3, 1 day (not yet 7)" for the disrupted objective; the 7-day rows say "last 7 days". The transform-miss note says "below 99% over Nov 24–Dec 3 (10 days of data, not yet 30)". Days and percentages equal the API's `days_covered` and `actual_pct` |
| Coverage names | Home cards: "57% of gaps observed" for Red, Orange and Blue; "76% of arrivals observed" for Green and Mattapan; the accuracy plot: "arrivals". `/how-we-measure` has the block "What each coverage counts" with spacing, arrival, trip and hour coverage |
| Slow-zones state | "Not enough history to flag stretches yet. No stretch can be flagged yet: the 7-day normal exists (12 days of data), but none has enough observed trips. 1 stretch looked slow but was withheld: under 50% of its scheduled trips were observed, or fewer than 15 trips." No count cards, no hatched row |
| Heartbeat note | Present on the home page. **Nit:** it reads "Longest gap in fresh data: 0 min at 17:00 ET" because every one of the 24 hours has a gap of 0 (the API's `feed_gap_min`); a zero should say "no gap" instead. The overnight wording ("overnight, no scheduled service") was not exercised live (no non-zero gap in the window); it is covered by unit tests |
| Accuracy order | 10–20 min first, 0–5 min second, on every line |
| `/methodology` | 308 to `/how-we-measure` (`location: /how-we-measure`); a browser lands on it at both widths |
| Home | Headline "Boston subway service, measured from public feeds."; pill "8 of 8 lines above the 50% display threshold"; "How Headway works" says the numbers are rebuilt hourly |

## Not blocking (first check)

- The heartbeat's "0 min" line: fixed in 8eb41ee.
- The 404 page logs the browser's "Failed to load resource: 404" at both widths; that is the 404 itself.
- The preview is identified by its content and the branch head, not by a printed SHA (the site does not print one).
