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
| No reconstructed arrival at a station inside an active line-scope shuttle or detour stretch, in an hour the alert named that station | `no_arrivals_in_shuttle_stretch` | error | Effects `DETOUR` and `NO_SERVICE`, or header text matching shuttle or suspension. Delay and reduced-service alerts are left out: trains still run. |
| Every delivered run has poll-0 entries of all three feeds in the curated manifests | `manifest_runs_have_poll_zero_of_every_feed` | error | Poll 0 fetches every feed and ingest records an entry for each, ok or error. A run with fewer lost an entry between the raw manifest and the curated table (below). The rows are the runs that lost one. |
| Capture health agrees with the manifests: per service date, minutes with all three feeds ok in `agg_pipeline_health` against minutes with an ok poll-0 entry of all three feeds in the manifest entries | `capture_health_matches_manifests` | error | Tolerance one minute or 0.1% of the day. Reads the entries without the staging dedupe, so a status lost in staging or the aggregate fails here. |
| The capture-completeness objective counts the same minutes as the manifests do | `capture_slo_matches_manifests` | error | `agg_slo_daily` `good_events` against the same manifest minutes, same tolerance. A closed day written to history before a fix fails until it is rebuilt. |
| Window marts cover exactly the stated window | `window_marts_consistent` | error | Only labels `last_24h` and `last_7d`; never more hours than the window holds (fewer is fine: no overnight service, outages); `last_24h` inside `last_7d`; headway and reliability window counts equal the sum of their hours. The actual-deviation window is at least its hourly sum, and equal for a line with no stop-level alert in the window (the hourly table leaves those stops out, the window does not: METRICS.md "Stop-level flags"). |
| A withheld row carries a reason and no value; a row that is not withheld carries no reason | `withheld_rows_consistent` (weather comparison); the API checks the rule for coverage-withheld rows in `tests/unit/test_web_fixtures.py` over every API answer of the real snapshot | error | |
| Medians of deviation beyond 30 minutes, headway median ratio outside 0.1-10, a percentage of exactly 0 or 100 over 200 or more observations | `data_suspicious_{r2,r4}` | warn | Real service can do this (a long shuttle hour, a very quiet line); the row is worth a look, not a stop. |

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
