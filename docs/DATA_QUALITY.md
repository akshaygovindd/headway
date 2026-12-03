# Data quality: invariants of the data

The structural dbt tests (`not_null`, `unique_grain`, `accepted_range`) say the SQL ran. The tests
below say the numbers make sense: they read the real models and fail when a value is impossible
(**error**) or merely odd (**warn**). They run in every build (`make dbt`, `make e2e`) and in the
transform's `dbt test` step against production data.

What a failure does in production: the run still exports and publishes gold (a failing test never
skips a model) and is recorded with status `tests_failed` and `tests_failed` in
`agg_transform_runs`. The run's JSON summary line lists the names under `failed_tests` (error
severity) and `warned_tests` (warn severity). The transform emits the metrics `DataTestsFailed` and
`DataTestsWarned` (EMF, namespace `Headway`, zero on a clean run). **An error-severity failure
alarms**: `headway-data-tests-failed` (at least 1 in the hourly run) notifies the `headway-alerts`
topic ([RUNBOOK](RUNBOOK.md#alarm-headway-data-tests-failed)). **Warn severity never alarms**: it is
in the summary and the metric only. The slot still counts as a good one for the transform objective
(SLO.md): the alarm, not the objective, reports a failing data test. Tests are tagged `r2`, `r3` or
`r4` like the models they read, so a deployment with a release off skips them.

Units are those of METRICS.md: `pct_*`, `share_*` (reconstruction) and every `coverage_pct` are
0-100; `skipped_share` is the one 0-1 fraction.

| Invariant | Test | Severity | Notes |
|---|---|---|---|
| Every stop or station in a line's output is on that line in the static GTFS (route to trips to stop times, every feed version) | `line_stops_belong_to_line` on `fct_reconstructed_arrivals.stop_id`, `agg_stop_deviation_daily.stop_id`, `agg_marey_last_hour.stop_id`, `agg_headway_segment_window` and `agg_slow_segments` (from and to stop), `agg_trip_time_budget` (from and to station); reference `int_line_stops` | error | |
| Shares are inside their unit range | `data_invariants_{base,r2,r4}` | error | Columns found by name: `pct_*`, `share_*`, `*coverage_pct`, `target_pct`, `actual_pct` in 0-100; `skipped_share` in 0-1. A new mart column named like these is covered without editing yml. |
| Counts are not negative | `data_invariants_*` | error | `n_*`, `*_count`, coverage numerator and denominator, scheduled and observable trip stops |
| Median is not above p90 or p95, p90 not above p95, where both exist | `data_invariants_*` | error | Pairs found by name (`median_x` with `p90_x`, `p95_x`; `median_s` with `p95_s`) |
| `coverage_pct` is its own row's numerator over denominator, and the numerator never exceeds the denominator | `data_invariants_*` | error | A line-wide value copied onto a row fails. Tolerance 0.06 points (rounding). |
| No reconstructed arrival at an interior station of an active line-scope shuttle or detour stretch, while the alert named that station, after a settle margin at each end | `no_arrivals_in_shuttle_stretch` | error | Effects `DETOUR` and `NO_SERVICE`, or header text matching shuttle or suspension; delay and reduced-service alerts are left out (trains still run). Judged per capture (`int_alert_interior_spans`), not per hour: only runs of captures that name the station inside the alert's active period, with two or more stations listed. The edge stations of the stretch (a neighbour on the line that is not named: trains turn back there) are left out, and so are the first and last 30 minutes of each run (`shuttle_settle_minutes`): trains already on the stretch arrive until the alert lists its stations, and the alert stays in the feed after service is back. |
| Every delivered run has poll-0 entries of all three feeds in the curated manifests | `manifest_runs_have_poll_zero_of_every_feed` | error | Poll 0 fetches every feed and ingest records an entry for each, ok or error. A run with fewer lost an entry between the raw manifest and the curated table (below). The rows are the runs that lost one. |
| Capture health agrees with the manifests: per service date, minutes with all three feeds ok in `agg_pipeline_health` against minutes with an ok poll-0 entry of all three feeds in the manifest entries | `capture_health_matches_manifests` | error | Tolerance one minute or 0.1% of the day. Reads the entries without the staging dedupe, so a status lost in staging or the aggregate fails here. |
| The capture-completeness objective counts the same minutes as the manifests do | `capture_slo_matches_manifests` | error | `agg_slo_daily` `good_events` against the same manifest minutes, same tolerance, with the manifest minutes cut at the SLO's end of measurement (`slo_as_of`, now minus 30 minutes in production), so the day in progress is judged on the same minutes. Only service days the staged manifests cover completely are compared (`manifest_window_start`: the `lookback_days` window or the earliest `staging_days` date); older closed days live in history and a window that cuts a day cannot recompute it. A closed day inside the window written to history before a fix fails until it is rebuilt. |
| Window marts cover exactly the stated window | `window_marts_consistent` | error | Only labels `last_24h` and `last_7d`; never more hours than the window holds (fewer is fine: no overnight service, outages); `last_24h` inside `last_7d`; headway and reliability window counts equal the sum of their hours. The actual-deviation window is at least its hourly sum, and equal for a line with no stop-level alert in the window (the hourly table leaves those stops out, the window does not: METRICS.md "Stop-level flags"). |
| A withheld row carries a reason and no value; a row that is not withheld carries no reason | `withheld_rows_consistent` (weather comparison); the API checks the rule for coverage-withheld rows in `tests/unit/test_web_fixtures.py` over every API answer of the real snapshot | error | |
| Medians of deviation beyond 30 minutes, headway median ratio outside 0.1-10, a percentage of exactly 0 or 100 over 200 or more observations | `data_suspicious_{r2,r4}` | warn | Real service can do this (a long shuttle hour, a very quiet line); the row is worth a look, not a stop. |

## Release gate (ADR-027)

**Where it stands (3 Dec 2026).** The gate is deployed and in **report mode**
(`HEADWAY_RELEASE_GATE=report` on `headway-transform`, running image `f88ea53`, deployed 3 Dec at 13:00 ET). Every hourly run writes
the release to `gold/releases/<run_id>/`, runs the checks below on those files, records the failures
and **publishes the release anyway**: the pointer `gold/current.json` always moves, the API and site
read the new release, and nothing is held back. What report mode produces is evidence: the failed
checks are named in the run summary (`release_gate_failed`, `release_would_block` in the same summary, and the
`ReleaseWouldBlock` metric), with no alarm on them. In **enforce mode** (not switched on; it
follows a day of report-mode runs with no unexplained failure, [DEPLOY](DEPLOY.md#switching-to-gold-releases-adr-027))
any single failed check below keeps the previous release live, emits `ReleaseBlocked` and raises the
alarm `headway-release-blocked`; the staged release is not switched to (releases are never deleted by the switch, `release.py`). The gate can also fail
by not running (`gate_error`), which counts as a failed check in either mode.

The `service_hours` rule in the table below is the corrected one (`617d83b`), deployed on 3 Dec at 13:00 ET
in image `f88ea53`; until then the hours of `data_as_of` and the hour before were judged (`5461e76`). It came from the one report-mode release that would have blocked on it, 3 Dec 07:27Z
([INCIDENTS](INCIDENTS.md#release-gate-flagged-an-empty-forecast-in-a-no-service-hour-3-dec)).

Before the pointer moves, `headway_transform/validate.py` checks the staged release.

| Check | Rule | Bound |
|---|---|---|
| `required_tables` | every table `publish.gold_tables()` lists is in the manifest | none missing |
| `non_empty:<table>` | `agg_line_reliability_hourly`, `agg_line_reliability_window`, `dim_route`, `dim_stop`, `route_shapes` | at least 1 row |
| `row_count:<table>` | accumulating tables only: rows against the previous release (only when it had 20 or more) | 0.5 to 2.0 times; the three dimension tables 0.9 to 1.1 |
| `service_hours:<table>` | hour-scoped tables only (`agg_forecast_next_hour`, `agg_marey_last_hour`): not empty while the timetable has service | empty only when the timetable (`int_scheduled_stop_times`) has no service (fewer than 20 scheduled trip-stops, or under 3 % of the day's busiest hour) in every hour the table is built for: the forecast in its target slot (`data_as_of` rounded down to the quarter hour, +15 to +75 min), Marey in the last complete hour (the hour before the one of `data_as_of`). An hour the timetable does not list counts as no service. The detail names the branch: "empty while the timetable has service" or "cannot be told" (timetable unreadable). Without a timetable the release's `agg_quality_checks_hourly` decides, and a missing row there is "cannot be told" |
| `grain_unique:<table>`, `null_rate:<table>` | the table's `unique_grain` columns | no duplicate key, no null |
| `metric_bounds:<table>` | by column name, as `data_invariants_*`: `pct_*`, `share_*`, `coverage_pct` 0-100; `skipped_share` 0-1; `n_*`, `*_count` not negative; coverage numerator not above its denominator; `median_x` not above `p90_x` or `p95_x` | no violating row |
| `freshness` | `data_as_of` of the manifest | not older than 12 hours (the capture, not the export) |
| `key_metric:<name>` | against the previous release: mean `coverage_pct` and distinct lines of `agg_line_reliability_window`, mean `skipped_share` | change of 25 points, 5 lines, 0.10 |

**Two classes of table.** *Accumulating* tables (days of history, dimensions, windows) keep the
relative row-count band. *Hour-scoped* tables hold one hour of the network, so their size follows
service: the report-mode runs of 1-2 Dec fired `row_count` on `agg_forecast_next_hour` (522, 42, 0,
181, 827 rows) and `agg_marey_last_hour` (1475, 279, 0, 806, 1963), both legitimate. They are exempt
from the band and still get the schema (required table, types), grain, null and metric-bound checks,
plus `service_hours`. Both real sequences are regression tests, and so is an empty table at peak
service, which blocks.

The row-count and key-metric bounds are first guesses, wide on purpose; they are tuned from the
`release_gate_failed` entries of the report-mode runs before the switch to `enforce`
([DEPLOY](DEPLOY.md), "Switching to gold releases"). The dbt error-severity tests still run first
and are still alarmed (`headway-data-tests-failed`); the gate checks the exported files themselves,
which is what readers see.

## Bugs these tests found on production data

- **Capture completeness read 58.8% and 37.6% (26 and 27 Nov) while every feed was fetched.**
  Vehicle polls 0 and 1 of a minute are fetched a fraction of a second apart and, with an
  unchanged payload, share a `capture_id` (feed, fetch second, payload hash), because the ingest
  Lambda starts about 15 seconds into its minute and takes poll 1 as soon as poll 0 is done.
  Curation keyed manifest entries by `(run_id, capture_id)`, so poll 1 replaced poll 0 in the
  curated manifests: 1,862 of 3,040 runs since 26 Nov 18:00 UTC had no vehicle poll 0, so
  `agg_pipeline_health.vehicle_positions_status` was null and the SLO, which counts minutes
  with poll 0 of all three feeds ok, called them bad (`feed_gap_min` too). The raw manifests,
  the payloads and every other table were intact. Curation now keys entries by
  `(run_id, capture_id, poll_index)` (`headway.curate.meta`), staging keeps one row per capture id
  with `n_polls` (the polls it stands for) so poll counts stay exact, and `backfill_manifests`
  restores the curated hours from raw. The three tests above guard it: the first would have
  failed on 26 Nov 18:00 UTC.
  **No unique vehicle data was lost** (checked 28 Nov against the raw manifests and bucket, read-only,
  26 Nov 17:59 UTC to 28 Nov 20:30 UTC, 12,932 successful vehicle captures): 1,922 capture ids are
  shared, every one by exactly polls 0 and 1 of one run; in all 1,922 the two entries have the same
  full SHA-256 `content_hash`, the same `s3_key`, bytes, entity count, feed header time and run id,
  and different `fetched_at` (both timestamps are in the raw manifest). No capture id holds two
  different payloads. The one raw object a pair shares exists for all 1,922 and its decompressed
  body hashes to the manifest `content_hash` (the second write replaced the first with identical
  bytes). Curated `vehicle_positions` holds every in-scope vehicle of those objects: 133,770
  (vehicle, timestamp) pairs, none missing from their capture's rows; the 23 colliding captures with
  no curated rows have no in-scope vehicle at all. Of 9,802 distinct payload hashes in the window,
  146 have no curated vehicle row, and none of them holds an in-scope vehicle. What was lost, and
  restored by the fix, was the curated *manifest* row of poll 0.

- **Headway coverage above 100%** (`agg_headway_adherence_hourly`, Mattapan, 22 Nov, hour 20:
  39 valid headways over 38 scheduled). `fct_headways` made one headway for every run of a reused
  trip id at a trip stop, while the schedule has one headway per trip stop and the deviation metrics
  already use only the run nearest the schedule. `fct_headways` now keeps one row per trip stop,
  from the run nearest the schedule, and its closed-day version is 2 (`facts_state.FACT_VERSIONS`),
  so persisted days are recomputed (RUNBOOK "Closed-day facts").
- **Countdown coverage above 100%** (`agg_countdown_accuracy_window`, Blue, last_24h; production
  `data_invariants_r2` failed in 7 hourly runs on 27 Nov, the worst Beachmont: 284 countdowns over
  283 scheduled trip stops, 100.35%). The numerator counted countdowns by the hour of the predicted
  arrival, the denominator counts trip stops by the scheduled hour; Blue runs at about 99% coverage,
  so a train late across the window's first hour (its trip stop is scheduled outside the window,
  its countdown is scored inside) pushed the ratio over 100. The coverage numerator is now placed
  by the scheduled hour like the denominator (`fct_countdown_outcomes.scheduled_hour_local`); n and
  the accuracy shares keep the predicted-hour window.
- **`no_arrivals_in_shuttle_stretch` failed in every production run from 28 Nov 23:25Z (19 line x hour
  x station groups, 126 arrivals, all Blue, all alert 1047965: "Shuttle buses replace service between
  Wonderland and Orient Heights"). Not a reconstruction bug: the test was too coarse.** It joined
  arrivals to the alert by local hour, and `int_alert_scopes` calls an alert active for a whole hour
  when any capture of it fell in the hour. Read on a read-only copy of production (`curated/`,
  rebuilt locally; the failing set is identical on the code deployed before 4825cc5 and on the
  repo). Of the 126 arrivals: 48 were before the alert listed any station (17:00-17:44; first seen
  17:33 local as `OTHER_EFFECT` with no station, the `DETOUR` with five stations from 17:45), 53
  after its last capture (22:13-22:59; last capture 22:10), and 7 at Airport and Wood Island
  outside the 19:15-20:36 stretch that listed them. The other 18 were while it named the station,
  and were real trains: 8 at the stretch's edge stations, where trains turned back (Orient Heights
  7, Airport 1), and 10 at 21:53-22:11 at Revere Beach, Beachmont, Suffolk Downs and Wonderland,
  after service came back about 21:50 while the alert stayed in the feed until 22:10. Vehicle
  B-548CE8AD sat at Wonderland (42.4135, -70.9917) with trip 78877659 from 17:40 to 21:30, was at
  42.3904, -70.9973 at 22:00, and its arrivals are reconstructed at 21:53-22:01, 260 minutes after
  the trip's schedule (17:33-17:38): the trains
  held at the terminal ran again with their old trip ids. The test now judges captured spans at
  interior stations with a 30-minute margin; on the same copy it finds none, and a planted
  arrival at Beachmont at 19:30 is caught. A unit test (`alert_interior_spans_rules`) pins the
  rules: announcement without stations, edge stations, gaps, delay-only and single-station alerts.
  Not yet checked: whether 30 minutes suits a longer or a briefer shuttle; the one alert measured
  restored service 20 minutes before it was withdrawn.
- **Countdown coverage above 100% again, in the daily mart** (production `data_invariants_r2`, runs
  of 28 Nov 14:25Z and 17:24Z and every run from 29 Nov 11:26Z). The 29 Nov rows of
  `agg_countdown_accuracy_daily`: Beachmont 24 over 23 (1, 3, 5 and 10 minutes), Suffolk Downs 24
  over 23 (1 and 3), Maverick 23 over 22 and 24 over 22, Assembly 30 over 29: the 10 rows in the
  published gold of the 13:24Z run. The code before 4825cc5 on a copy of production cut at 13:20Z
  reproduces all 10 with the same numerators and denominators; the repo code returns none. It is
  the numerator-by-predicted-date bug above (ee94ef7), in the in-progress day.
- **The same mismatch in three more models** (found by auditing every ratio, share and coverage
  column; not seen in production data, which had not tripped the test). `agg_accuracy_window`
  counted its coverage numerator by the arrival hour of the error, `agg_prediction_accuracy_daily`
  by the arrival hour's outage flag and service-disruption label, and `agg_countdown_accuracy_daily`
  by the predicted service date and hour, while each denominator counts scheduled trip stops by the
  scheduled hour (and date). Each numerator is now placed by the scheduled hour like the
  denominator (`fct_prediction_errors.scheduled_hour_local`); n and the accuracy shares keep the
  arrival or predicted hour. The two daily tables are history, so the history families are at
  metric version 4 (DEPLOY, Sunday step C). The other models with a numerator over a denominator
  (deviation, headway, ETT, reliability, stop deviation, slow segments, trip-time budget, SLO,
  reconstruction shares, quality checks) count both sides from one set of rows or by the scheduled
  hour, and are unchanged.
- **Median above its own p95** (`agg_trip_time_budget`, 333 rows): `p95_s` was rounded to 0.1 s and
  `median_s` was not, so a median of 101.84 sat above a p95 of 101.8 when the trips were almost
  identical. `median_s` is rounded the same way.

## The feed_gap_min threshold, measured

`feed_gap_min` is the longest run of consecutive minutes in an hour without fresh data (poll 0 of
both trip updates and vehicle positions ok), from the minute grid between the first and last run.
It is measured in whole minutes, so the 15 to 33 s spacing of the extra vehicle polls (ADR-014)
never shows in it: those polls are not part of a minute's status. What a normal hour looks like:

| Measured | Result |
| --- | --- |
| 27 h of real capture (1,655 minutes, every feed ok; `.local/spike_root`) | one stale stretch in the whole capture, 1 minute long; every hour's `feed_gap_min` is 0 or 1 |
| Production 26 to 28 Nov after the poll-zero fix ([MEASUREMENTS](MEASUREMENTS.md#capture-completeness-in-the-public-slo-cause-and-corrected-figures-2026-11-28)) | 0 hours failing, against 13, 16 and 7 before it |

So a normal hour reads 0 or 1. The thresholds stay at **warn 5, fail 10 minutes** (seed
`quality_thresholds`): five times the measured normal maximum for a warning, and a gap long enough
to be several missed runs in a row, never scheduler jitter or a single failed fetch. A threshold at
or below 1 would call jitter an outage; one above 10 would hide a real gap. `tests/unit/test_quality_thresholds.py`
keeps the seed above the measured normal (1 minute) and below the point where
`data_outage` (3 missed runs in an hour) would already have fired. Re-measure on full days of the
guarded cadence before moving them.

## Thanksgiving (Thursday 26 Nov 2026) used the correct service

Checked 28 Nov on a fresh read-only copy of production (`curated/`, then `manifests/`; nothing
written to AWS), built locally (`HEADWAY_ENABLE_R2=true`, 142 nodes, no errors).

- **Calendar.** Every loaded feed version has `calendar_dates` rows for 2026-11-26 ("Thanksgiving
  Day"): added `ThanksgivingDay`, the `...Weekend-1B` services and a Boat service
  (exception type 1), removed the weekday bus, light rail, rapid transit, commuter rail and boat
  weekday services (type 2). `int_active_services` gives 16 services for 26 Nov against 32 on the
  other weekdays (23-25, 27 Nov) and 21 on Saturday 28 Nov. Recomputed outside dbt from
  `calendar` and `calendar_dates` of each version (weekday pattern, plus type 1, minus type 2):
  16 services (17 in the two older versions), 1,970 trips in all four versions.
- **Scheduled trips and stop times** (`int_scheduled_stop_times`): 26 Nov **1,970 trips, 36,362
  stop times**; weekdays 23-25 Nov 2,764 trips, 50,638; Friday 27 Nov 2,465, 45,877; Sunday 22 Nov
  2,142, 33,178; Saturday 28 Nov 2,160, 40,064. A holiday schedule below a Sunday is as expected
  and it is not the weekday schedule.
- **Real-time agrees with the holiday trips.** 2,385 distinct trip ids appeared in trip updates on
  26 Nov and 1,950 (81.8 %) are in the 26 Nov scheduled trips, the highest match rate of the week
  (68.6 to 80.6 % on the others). Checked against the other days' schedules the 26 Nov trip ids
  match **none** of the 22, 23-25, 27 or 28 Nov schedules (the holiday service has its own trips),
  so the weekday service was not in use.
- **Schedule version.** `int_feed_version_by_service_date` takes the version with the latest
  `feed_start_date` on or before the service date, which for every date 22-28 Nov is the version
  published 27 Nov 21:14 UTC (`feed_start_date` 20 Nov), i.e. one published after the service day.
  The version published before it (25 Nov 15:33, in effect on the day) has the identical 1,970 trips
  and 36,362 stop times for 26 Nov, so the result is the same; the 19 Nov version differs only by 216
  stop times. No change needed; note that for a day whose services differ between versions the
  model uses the newest version whose start date has passed, not the one published at the time.
- **Coverage denominators and service-day metrics.** Scheduled trip stops in
  `agg_quality_checks_hourly` for 26 Nov: 36,362 (equal to the schedule), 21 hours with data
  (`prediction_coverage` 89.1 % average, `schedule_join_coverage` 98.9 %), against 50,638 on a normal
  weekday. `agg_slo_daily` `arrival_coverage` 26 Nov: 29,591 of 35,726 (82.8 %). Observable trip
  stops 36,362, covered 32,520. Headway adherence and deviation daily rows: 16 on every day 22-28
  Nov, 26 Nov included. The 58.8 % capture completeness shown for 26 Nov in this copy is the
  manifest bug above (the copy is as in production), not the holiday.
- **Verdict:** correct service, correct scheduled trips, denominators and metrics. No fix.
