# Metrics

Release 1 reports four metrics (1-4) for the subway routes of a city (Boston: Red, Orange,
Blue, Green-B/C/D/E, Mattapan). Release 2 adds reconstructed arrivals (5) and four metrics built on
them (6-9) and countdown accuracy (10). They are Headway approximations computed from public GTFS and GTFS-realtime feeds.
They are not official MBTA measures.

All times are UTC in storage; hours and service dates are local (America/New_York) with
a 03:00 service-day cutoff. A trip stop is one scheduled stop time of one trip instance
(`trip_instance_key` x `stop_sequence`).

## Shared rules

- **Observation window.** Aggregates only report hours present in `int_observation_window`:
  hours with at least one successful, non-duplicate `trip_updates` capture.
  `capture_minutes` counts distinct minutes with such a capture; `window_complete` is true
  at 55 or more. Coverage is never reported for hours the pipeline was not observing.
  Partial hours are reported with `window_complete = false`.
  **The hour in progress is not an observed hour.** The hour of the latest capture, while any feed's
  window in it is incomplete, is left out of `int_observation_window`, so every hourly table, every
  rolling window and every flag ends at the last complete hour (before 2 Dec 2026 that hour had
  fewer than 55 capture minutes, was flagged a data outage and was counted as a gap in our own
  capture: the elevator page showed "21 h, 88% cov." for every long outage, the popovers said
  "left out: N headways in hours when our own capture had a gap" while capture was 100%). Closed
  hours are unchanged, so no metric version changes and no closed day is rebuilt.
- **Duplicates.** A capture whose payload hash equals the previous successful capture of
  the same feed is a duplicate (`is_duplicate_capture`). Duplicate captures never count
  towards prior snapshots, eligible predictions, coverage or capture minutes.
- **Schedule match.** A prediction is matched when trip_id, service date, stop_sequence and
  stop_id equal a scheduled stop time (`schedule_matched`). Added trips are never matched.
- **Predictions are not arrivals.** Scheduled and predicted values live in separate
  columns. No metric treats a prediction as an observed arrival.

## 1. Predicted schedule deviation

- **Business meaning:** how far the feed's predicted arrival is from the timetable shortly
  before a train is due.
- **Formula:** `predicted_deviation_s = predicted_arrival_ts - scheduled_arrival_ts`
  (seconds; positive is late). Reported as the median and 90th percentile over eligible
  predictions.
- **Grain:** `agg_line_reliability_hourly`: line x direction_id x service_date x hour_local
  (hour of the scheduled arrival). `agg_stop_deviation_daily`: line x direction_id x
  stop_id x service_date (median only). `agg_line_reliability_window`: line x window_label
  (`last_24h`, the 24 hours up to `metrics_as_of`, all directions): exact median and p90 over
  the window's eligible predictions, which the Overview reads instead of averaging hourly medians.
- **Numerator / denominator:** not a ratio. `n_eligible` is the number of eligible
  predictions behind the statistic.
- **Inclusion:** the eligible prediction of a trip stop is its last snapshot collected
  before the scheduled arrival that is schedule matched, from a non-duplicate capture,
  has a predicted arrival, and has `horizon_s` (`predicted_arrival_ts - collected_at`)
  between 0 and 1800 seconds.
- **Implausible matches:** a pick with `abs(predicted_deviation_s) > 3600`
  (`is_implausible_deviation`, `int_prediction_picks`) is left out of deviation and revision
  (`int_eligible_predictions`) but still counts toward coverage. The excluded trip stops are
  reported as `implausible_deviation_count` in `agg_line_reliability_hourly` and
  `agg_line_reliability_window`.
- **Exclusion:** SKIPPED and NO_DATA relationships, ADDED trips (not schedule matched),
  duplicate captures, and hours outside the observation window.
- **Source models:** `fct_stop_predictions`, `int_eligible_predictions`,
  `int_scheduled_stop_times`, `int_observation_window`.

## 2. Prediction revision

- **Business meaning:** how much a prediction moves between snapshots; large revisions
  mean riders see unstable times.
- **Formula:** `revision_s = predicted_arrival_ts - prior_predicted_arrival_ts`, where the
  prior value is the previous non-duplicate snapshot of the same trip stop. Reported as
  the median of `abs(revision_s)`.
- **Grain:** line x direction_id x service_date x hour_local (`agg_line_reliability_hourly`);
  line x window_label in `agg_line_reliability_window` (exact median over the window).
- **Numerator / denominator:** not a ratio. The first snapshot of a trip stop has no prior
  and is left out of the median.
- **Inclusion / exclusion:** the same eligible predictions as metric 1.
- **Source models:** `fct_stop_predictions`, `int_eligible_predictions`.

## 3. Coverage

- **Business meaning:** the share of observable scheduled trip stops for which the feed
  gave us a usable observation. It measures feed completeness during observed periods,
  not service delivery and not pipeline uptime.
- **Formula:** `coverage_pct = 100 * coverage_numerator / coverage_denominator`.
- **Grain:** line x direction_id x service_date x hour_local; also per stop and service
  date in `agg_stop_deviation_daily`; line x window_label in `agg_line_reliability_window`
  (sums of the hourly numerators and denominators).
- **Numerator:** scheduled trip stops with at least one usable observation: a
  schedule-matched, non-duplicate snapshot whose relationship is not NO_DATA, collected
  0 to 30 minutes before the scheduled arrival (`int_covered_trip_stops`). For SKIPPED
  snapshots, which have no predicted time, the 30 minutes are measured from the scheduled
  arrival; for other snapshots `horizon_s` is used.
- **Denominator:** observable scheduled subway trip stops whose scheduled arrival falls in
  the hour (`int_observable_trip_stops`, column `observable_trip_stops`). A trip stop
  scheduled at T is observable when at least one ok, non-duplicate `trip_updates` capture
  has `fetched_at` in [T - 30 min, T]. `scheduled_trip_stops` reports all scheduled stops
  for comparison; the gap is time the pipeline was not capturing.
- **Outages.** Stops we could not have observed are left out of numerator and denominator.
  Pipeline gaps are reported by `missed_runs` and the freshness checks, not by coverage.
- **Skipped stops.** A SKIPPED stop is covered: it is a usable observation of a service
  change. It is reported separately as `skipped_stop_count` (covered trip stops whose
  latest usable snapshot is SKIPPED) and `skipped_share = skipped_stop_count /
  observable_trip_stops`. SKIPPED stops stay out of deviation and revision, so
  `coverage_numerator` can exceed `n_eligible`.
- **Exclusion:** NO_DATA, duplicate captures, ADDED trips (not in the schedule, so not in
  the denominator), unobservable trip stops, hours outside the observation window.
- **Source models:** `int_covered_trip_stops`, `int_observable_trip_stops`,
  `int_scheduled_stop_times`, `int_captures`,
  `int_observation_window`, `agg_line_reliability_hourly`.
- **Quality link:** `agg_quality_checks_hourly.prediction_coverage` is the hourly
  coverage over all lines, observable trip stops only (warns below 80, fails below 50).
  `schedule_join_coverage` is the share of non-added snapshots matched to the schedule among
  snapshots taken within 30 minutes before the stop's arrival (scheduled time when matched,
  predicted time otherwise); snapshots with no arrival time are not evaluable.

## 4. Freshness

- **Business meaning:** how old the data is when it reaches us, and whether the pipeline
  is delivering new data on time.
- **Formula:** `late_event_share = 100 * records with (fetched_at - event_ts) > 300 s /
  records with an event_ts`, over `trip_updates` and `vehicle_positions` rows of
  non-duplicate captures. The 5 minute bound is fixed. Alongside it,
  `missed_runs = expected_runs - distinct run_id`, and `duplicate_share` is the percentage
  of successful captures that repeat the previous payload. `duplicate_deliveries` counts, per
  hour, the extra scheduler deliveries of a minute (EventBridge Scheduler is at-least-once):
  `agg_pipeline_health.duplicate_delivery_count` is the number of runs recorded for the run's
  scheduled minute beyond the first, reported on the earliest kept run.
  `stg_manifests` keeps one row per `capture_id`: the earliest `fetched_at`, ties broken by the
  lowest `run_id`; duplicate-delivery records written by ingest are excluded from it.
- **Grain:** service_date x hour_local x check_name (`agg_quality_checks_hourly`); per run
  in `agg_pipeline_health`.
- **Numerator / denominator:** late records over records with an event time. Expected runs
  per hour are the minutes of that hour between the first and last scheduled run observed
  overall, so partial first and last hours do not report false misses.
- **Exclusion:** records without event_ts, duplicate captures (for lateness).
- **Source models:** `int_captures`, `stg_trip_updates`, `stg_vehicle_positions`,
  `agg_quality_checks_hourly`, `agg_pipeline_health`.
- **Thresholds:** seed `quality_thresholds` (warn / fail): missed_runs 3/10 per hour,
  duplicate_deliveries 1/5 per hour,
  duplicate_share 20/50 %, invalid_coordinate_share 0.5/5 %, missing_trip_id_share
  5/20 %, prediction_coverage 80/50 % (below), schedule_join_coverage 90/70 % (below),
  late_event_share 5/20 %, implausible_deviation_share 1/5 % (implausible picks over
  eligible plus implausible picks, per hour). `vehicle_count_drop` (25/50 %) is computed only when the same
  hour one week earlier was observed; otherwise its status is `no_baseline`.
- **No service.** In an hour with fewer scheduled subway trip-stops than the dbt var
  `no_service_min_trip_stops` (20), or fewer than `no_service_min_peak_share` (3 %) of the service
  date's busiest hour (counted from the timetable in `int_scheduled_stop_times`, not from a clock
  window), the content checks `prediction_coverage`, `schedule_join_coverage`,
  `implausible_deviation_share`, `late_event_share`, `duplicate_share`,
  `invalid_coordinate_share`, `missing_trip_id_share` and `vehicle_count_drop` get the status
  `no_service` instead of warn or fail; the app shows "n/a: no service" with a tooltip. The
  pipeline checks (`missed_runs`, `feed_gap_min`, `duplicate_deliveries`) keep their status in every
  hour. A service date with no scheduled trip-stop at all (no timetable loaded) is never treated
  as no service. The share rule exists for the hour service starts in (04:00: the first trips leave at
  04:45, 25 trip-stops against about 2,800 in a busy hour): its "Late data" (22-52 %) and "Predictions
  seen" (4-28 %) readings were the feeds' own state before service, not a pipeline fault, and failed the
  home page's checks every morning. The hour after it (05:00: at least 8.8 % of the peak, on a Sunday) is judged. `agg_quality_checks_hourly.scheduled_trip_stops` holds the count.
- **Alerts repeat by design.** The alerts feed legitimately repeats unchanged content minute
  to minute. `duplicate_share` is computed over `trip_updates` and `vehicle_positions` only; the
  alerts duplicates are shown on Pipeline health as information, labelled "unchanged feed
  (expected)", and never warn or fail.
- **Quarantine reasons.** `agg_quarantine_reasons` (local_date x source_table x reason) counts
  quarantined records per reason, so Pipeline health names every reason; `agg_pipeline_health`
  keeps its fixed columns for the three common ones.

### Response status and provenance

The public API gives every response a `status` from the age of the export: **fresh** (at most 90
minutes since the manifest's `exported_at`, the gold freshness SLO), **delayed** (up to 180),
**stale** (over 180), **withheld** (every row of the answer is under the coverage rule of
`config.MIN_COVERAGE_PCT`) and **unavailable** (the age is unknown, or the answer could not be
produced). Precedence: unavailable, withheld, stale, delayed, fresh. The thresholds live in one
place, `src/headway_mcp/freshness.py`; the API applies them and the site reads them from a file
generated from it (`web/src/data/freshness-rule.json`), so the two cannot disagree. Details and
examples: [API.md](API.md#status).

The export's `manifest.json` records where the numbers came from: `exported_at`, `run_id`,
`git_sha` (baked into the transform image at build time), `metric_versions` (every versioned table:
the history-backed aggregates and the closed-day facts they are built from) and `data_as_of`, the newest captured minute behind the export
(cut at the SLO's `slo_as_of`, 30 minutes before the run, so its age is not a freshness measure).
The site's "How this was measured" dialog shows them.

## 5. Reconstructed arrivals (Release 2)

`fct_reconstructed_arrivals`, one row per trip instance, run (`segment`) and stop on the stretch
of the trip a vehicle was observed on. Observed arrivals are the midpoint between the last vehicle
position before the first STOPPED_AT at the stop and that STOPPED_AT; `interval_width_s` is the
width of that interval. Stops never seen STOPPED_AT are interpolated by distance along the shape
between the nearest known points either side (`bracketed`, `bracket_gap_s`): an observed stop's
midpoint or a raw observation. At equal distance the observed midpoint is the point after the
stop and the last raw observation at the stop the point before it. Known times never go back in
time along the shape and a stop's distance never decreases along `stop_sequence`, so bracketed
arrivals are monotonic by construction; `monotonic_ok = false` is left for two observed midpoints
out of order (both stops low).

For runs observed about once a minute, a bracketed time is then moved earlier by its share of the
expected dwell, because the polls either
side straddled the whole dwell and the interpolation lands inside it: `along x E[dwell of a missed
visit]`, where `along` is how far the stop lies between the two known points and the dwell comes
from the `reconstruction_dwell` seed (fitted from our own observed STOPPED_AT data, by line, stop
and hour bucket, for the run's observation spacing; [VALIDATION](VALIDATION.md)). The move never
passes the known point before the stop. Runs observed every 15 or 30 s are not corrected yet (the
correction is validated at 1-minute sampling only, ADR-026), and observed arrivals are never changed.

A vehicle can run the same trip id again on the same day. When its `current_stop_sequence` goes
backwards on a trip id, a new run starts (`segment` 1, 2, ...), and distances, intervals and
brackets never cross runs. `agg_arrival_reconstruction_daily.n_segments_created` counts the extra
runs.

Confidence is high for an observed interval of 30 s or less, medium up to 120 s (observed) or for
a bracket gap up to 120 s, low otherwise. ADDED trips and trips without a shape are not
reconstructed and are counted in `agg_arrival_reconstruction_daily`. These are observed positions,
not official arrival times. Against MBTA's own times (LAMP), observed stops agree to the second once
MBTA's first-STOPPED_AT definition is allowed for (ours is the interval midpoint, so about half the
interval width earlier), and bracketed stops are within 30 s of LAMP's time for about 90 % on the held-out days 25-26 Nov at one-minute sampling only (all matched rows: 69 %; LAMP's time comes from the same feed, so this is agreement, not accuracy) ([VALIDATION](VALIDATION.md)).

## Release 2 metrics: shared rules

The metrics below (6-10) are computed from reconstructed arrivals.

- **High and medium arrivals only.** Low-confidence and missing arrivals never enter a value.
  They are used for one purpose: proving that no train sits between two others (metric 8).
- **Coverage beside every number, one definition.** Each aggregate carries the numerator and
  denominator of its coverage and the app shows it next to the value. Coverage is always measured
  against the timetable: scheduled trip stops of the line in hours without a data outage (scheduled
  trips for ETT, scheduled headways for headway adherence). Prediction accuracy, actual deviation
  and ETT therefore share one basis and can be compared line by line.
- **One withholding rule.** A value whose coverage is below 50 % is not shown anywhere in the app
  (cards, tables, charts); coverage from 50 to 80 % is labelled low. A policy test fails if a
  value with coverage under 50 % is rendered.
- **Reconstruction confidence is not coverage.** The app note "Reconstruction confidence: X %
  high/medium of reconstructed trip stops" (from `agg_arrival_reconstruction_daily`) says how
  good the reconstructed arrivals are, not how many scheduled stops have a value.
- **Data outage hours (`data_outage`).** An hour is an outage when `missed_runs` is 3 or more in
  that hour (the warn threshold of the `quality_thresholds` seed, read from the seed, not
  hard-coded) or when the `vehicle_positions` window of the hour is incomplete
  (`int_observation_window.window_complete` false, fewer than 55 capture minutes). Outage hours
  are excluded from every value, labelled `data_outage`, and counted (`n_excluded_outage`).
  A single missed run does not make an outage.
- **Service disruption (`service_disruption`).** An hour is labelled service disruption for a
  line when an alert for that line is active in that hour, has a disrupting effect and has line
  scope. Effects: `DETOUR`, `NO_SERVICE`, `REDUCED_SERVICE`, `SIGNIFICANT_DELAYS` or
  `MODIFIED_SERVICE`, or a header text matching `shuttle` or `suspen` (case-insensitive).
  `ACCESSIBILITY_ISSUE`, `STOP_MOVED` and every other effect do not count. The GTFS-realtime
  effect list has no SHUTTLE or SUSPENSION value, hence the text match. Scope is read from the
  informed entities of the alert for that line: **line** when an entity names the route without a
  stop, or when the alert covers two or more distinct stations of the line (a section, a branch, a
  shuttle); **stop** when it covers one station. A station is the parent station of a stop, so the
  platforms of one station count once (a closed Symphony has three stop ids and is one station).
  Entities without a route are not attributed to a line. Disruption hours are kept, not excluded:
  the aggregates carry the label so a reader can separate them.
- **Stop-level flags (`n_stop_excluded`).** A disrupting alert with stop scope (a closed station)
  does not disrupt the line. It is shown as information on the line page, and only that station's
  trip stops in those hours are left out of arrival coverage (scheduled and arrived), counted in
  `agg_actual_deviation_hourly.n_stop_excluded`. The line stays in the objective. The other
  Release 2 aggregates are not adjusted for stop flags.
- **Observation window.** Hours outside the `vehicle_positions` observation window have no rows.
- **Windows are exact.** `agg_accuracy_window`, `agg_actual_deviation_window`,
  `agg_headway_window`, `agg_ett_window` and `agg_countdown_accuracy_window` hold the last 24 hours (`last_24h`) and the last 7
  days (`last_7d`) per line (accuracy also per horizon bucket), ending at the latest hour of
  `agg_line_reliability_hourly`. Medians, 90th percentiles and shares are computed over every
  eligible row of the window, not by averaging per-hour or per-day medians, which would weight a
  quiet hour like a busy one. They combine directions (and, for ETT, time bands and day types);
  a view that needs one direction, or all exported days, uses the hourly and daily aggregates,
  and the app labels those values approximate. Outage hours are left out and counted, disruption
  hours kept and counted (`n_disruption`), exactly as in the finer tables.
- **History.** The daily aggregates of closed service days are kept as immutable, versioned
  Parquet and read back by the same tables (ADR-015), so a daily table covers more than the 7-day
  build window. A change to a definition bumps the version of its family; old versions stay.
- **Objectives.** The pipeline's own service level objectives are in `docs/SLO.md`.

## 6. Prediction accuracy (Release 2)

- **Business meaning:** how close the feed's predicted arrival is to when the train actually
  arrived, by how far ahead the prediction was made.
- **Formula:** `error_s = predicted_arrival_ts - arrival_ts` (seconds; positive means the
  prediction was later than the reconstructed arrival). Reported per horizon bucket as the
  median of `abs(error_s)`, the mean (MAE), and the share of errors within ±60 s and ±120 s.
- **Horizon and buckets:** `horizon_s = predicted_arrival_ts - collected_at`, the lead time a
  rider saw (it does not use the reconstructed arrival). Buckets 0-5, 5-10, 10-20 and 20-30
  minutes, each including its lower bound; 1,800 s belongs to 20-30.
- **One snapshot per bucket per trip stop:** the last non-duplicate, schedule-matched snapshot
  in the bucket that is not SKIPPED or NO_DATA, has a predicted arrival, and was collected at or
  before the reconstructed arrival. A trip stop can have up to four, one per bucket.
- **Grain:** `fct_prediction_errors`: trip_instance_key x segment x stop_sequence x
  horizon_bucket. `agg_prediction_accuracy_daily`: line x service_date x horizon_bucket x
  service_disruption.
- **Numerator / denominator (coverage):** trip stops with an error in the bucket over the
  scheduled trip stops of the line and day in non-outage hours (`coverage_numerator`,
  `coverage_denominator`, `coverage_pct`), the same basis as actual deviation (metric 7). The
  window table uses the scheduled trip stops of the line in the window.
- **Inclusion:** reconstructed arrivals of high or medium confidence. When a trip id was reused
  (several segments for one trip stop), the segment whose arrival is closest to the scheduled
  arrival is used.
- **Exclusion:** low-confidence and missing arrivals, ADDED trips, duplicate captures, data
  outage hours (counted in `n_excluded_outage`, hour of the reconstructed arrival).
- **Source models:** `fct_stop_predictions`, `fct_reconstructed_arrivals`, `int_hour_flags`.
- **Limitations:** the truth is a reconstruction with its own error (about 18 s median for
  observed stops, up to 120 s for medium confidence), so errors under about a minute are not
  resolved. Predictions are sampled once a minute, so the last snapshot of a bucket can be up to
  a minute stale. Arrivals are only reconstructed for vehicles observed on a shape.
- **Label:** "Prediction accuracy against reconstructed arrivals. A Headway approximation, not an
  official MBTA measure."

## 7. Actual schedule deviation (Release 2)

- **Business meaning:** how far trains really ran from the timetable, as opposed to metric 1,
  which compares a prediction with the timetable.
- **Formula:** `actual_deviation_s = arrival_ts - scheduled_arrival_ts` (positive is late).
  Reported as the median, the 90th percentile, and the share of arrivals within -1 minute and
  +5 minutes of schedule (-60 to +300 s inclusive).
- **Grain:** `agg_actual_deviation_hourly`: line x direction_id x service_date x hour_local (hour
  of the scheduled arrival, as in metric 1).
- **Numerator / denominator (coverage):** high or medium reconstructed trip stops over scheduled
  trip stops of the hour (`n_arrivals`, `scheduled_trip_stops`, `coverage_pct`).
- **Inclusion:** high or medium reconstructed arrivals that match a scheduled stop. Implausible
  deviations (more than 3600 s) are kept and counted in `n_implausible`: a reconstruction that
  far from the timetable is more likely a wrong trip match than a train that late, so they are
  excluded from the statistics.
- **Exclusion:** low and missing arrivals, ADDED and unscheduled trips, data outage hours (the
  row is kept with `data_outage = true` and empty values).
- **Source models:** `fct_reconstructed_arrivals`, `int_scheduled_stop_times`,
  `int_observation_window`, `int_hour_flags`.
- **Limitations:** heavy rail (Red, Orange, Blue) runs to headways, so the timetable is a weak
  reference there; metric 8 fits it better. Diversion service changes the baseline.
- **Label:** "Actual deviation from the timetable, from reconstructed arrivals. A Headway
  approximation, not an official MBTA measure."

## 8. Headway adherence (Release 2)

- **Business meaning:** whether trains come at the spacing the timetable promises, and how
  often they bunch or leave a gap.
- **Formula:** for two consecutive trains A then B at a stop, `actual_headway_s =
  arrival_B - arrival_A`; `scheduled_headway_s` is B's scheduled arrival minus the previous
  scheduled arrival at that stop of the same line and direction on the service date;
  `ratio = actual / scheduled`. Within band is `0.5 <= ratio <= 1.5`, bunching is `ratio < 0.5`,
  a gap is `ratio > 1.5`. Reported as the share of headways in each.
- **Grain:** `fct_headways`: line x direction_id x service_date x stop_id x to_trip_instance_key
  x to_segment. `agg_headway_adherence_hourly`: line x direction_id x service_date x hour_local
  (hour of the later train's arrival), over all stops of the line.
- **Numerator / denominator (coverage):** valid headways over scheduled headways of the hour
  (scheduled stop times with a predecessor at their stop). Dropped headways are counted in
  `n_dropped` and by reason.
- **When a pair is valid (no train in between):** A and B must be consecutive among the high and
  medium arrivals of the line, direction and stop, and the order must be proven by the vehicles
  at the neighbouring stops: (1) no other train of the line and direction has an arrival time
  (any confidence) between A and B at the stop itself; (2) at the previous and the next stop of
  the trip, wherever both A and B have an arrival time (any confidence), no other train has one
  between them. At least one neighbouring stop must prove it. A train that has a row at the stop
  but no time there (missing) is caught by (2).
- **Dropped headways and reasons:** `train_between` (check 1 or 2 failed, a train in between),
  `unproven_order` (no neighbouring stop where both trains have a time), `no_scheduled_headway`
  (B is the first scheduled train at the stop), `implausible` (actual headway over 3 hours or
  scheduled headway over 2 hours, such as a day boundary).
- **Reused trip ids:** when several runs of one trip id reach a trip stop, one headway is made for
  it, from the run whose arrival is closest to the schedule (as for actual deviation), so valid
  headways never exceed the scheduled headways of the hour.
- **Exclusion:** low and missing arrivals as headway ends, ADDED trips, data outage hours.
- **Source models:** `fct_reconstructed_arrivals`, `int_scheduled_stop_times`, `int_hour_flags`.
- **Limitations:** a train never observed anywhere cannot be seen, so a gap can hide an
  unreconstructed train; the proof only covers trains that were reconstructed somewhere. Green
  line branches share the trunk, and each branch is measured against its own schedule. Arrival
  error of 20-120 s matters little for 4-10 minute headways, but ratios are coarse on short ones.
- **Label:** "Headway adherence from reconstructed arrivals. A Headway approximation, not an
  official MBTA measure."

## 9. ETT approximation (Release 2)

- **Business meaning:** how much longer a trip takes, end to end, than the timetable says: an
  approximation of excess trip time.
- **Formula:** per trip, `ett_s = (arrival_at_second_to_last_stop - arrival_at_second_stop)
  - (scheduled_arrival_at_second_to_last_stop - scheduled_arrival_at_second_stop)`. Stops are
  the second and second-to-last stops of the scheduled trip (`stop_sequence` rank). Positive is
  slower than schedule. Reported as the median and the 90th percentile.
- **Time bands:** by the scheduled arrival at the second stop in local time: AM peak 06:30-09:00,
  midday 09:00-15:30, PM peak 15:30-18:30, evening 18:30-24:00. Trips outside these hours are
  left out and counted (`n_outside_bands`). `day_type` (weekday or weekend) separates the days:
  the peaks are weekday periods, and weekend rows use the same clock bands.
- **Grain:** `agg_ett_daily`: line x direction_id x service_date x time_band x day_type.
- **Numerator / denominator (coverage):** trips with both end stops at high or medium over
  scheduled trips of the band in non-outage hours (`n_trips`, `n_scheduled_trips`,
  `coverage_pct`). The trip is the ETT unit (two stops each), so the denominator counts trips, on
  the same scheduled-timetable basis as accuracy and actual deviation.
- **Inclusion:** trips whose two stops are both reconstructed in the same run with high or
  medium confidence.
- **Exclusion:** trips observed on part of the line only, ADDED trips, data outage hours (hour
  of the second stop), trips outside the bands.
- **Source models:** `fct_reconstructed_arrivals`, `int_scheduled_stop_times`, `int_hour_flags`.
- **Limitations:** this is not the MBTA's measure of excess trip time, which compares against
  rider-weighted wait and travel using fare data; Headway has none of that. The two stops are
  chosen to avoid terminal dwell. A trip is counted only when a vehicle was seen at both stops,
  which favours well-observed trips.
- **Label:** "ETT approximation, adapted from the excess trip time idea. Not an official
  MBTA measure."

## 10. Countdown accuracy (Release 2)

- **Business meaning:** how often the countdown a rider could see (1, 3, 5 or 10 minutes) was
  right: the share of countdowns after which the train arrived within a minute of the predicted
  time. It is about MBTA's published predictions (the data behind apps and signs), not about
  any particular sign or app.
- **Formula:** the countdown at a snapshot is `predicted_arrival_ts - collected_at`. Buckets are
  centred on 1, 3, 5 and 10 minutes and take countdowns within 30 s of the centre (60, 180, 300
  and 600 s). Per bucket, `pct_within_60s` is the share of counted countdowns whose train arrived
  within 60 s of the predicted time (`pct_within_120s`: 120 s), computed as counts
  (`n_within_60s / n`).
- **One snapshot per trip stop per bucket:** the snapshot whose countdown is closest to the bucket
  centre (the later one on a tie), from a non-duplicate, schedule-matched capture with a
  predicted arrival; SKIPPED and NO_DATA rows carry none. Unlike metric 6 a snapshot collected
  after the train arrived is kept: a countdown still showing then is a miss.
- **Outcomes** (`fct_countdown_outcomes.outcome`):
  - `arrived`: a high or medium confidence reconstructed arrival exists (the run closest to the
    schedule when a trip id was reused). Hit or miss by the error.
  - `non_arrival`: no such arrival and the train confirmably did not come: the feed marked the stop
    SKIPPED in a snapshot at or after the countdown, or the vehicle was observed on another trip
    after its last observation of this one without having reached the stop. Counted as a miss.
  - `unknown`: neither an arrival nor a confirmed non-arrival (the vehicle was not seen, or the
    arrival is low confidence). Excluded from the accuracy and counted beside it (`n_unknown`):
    "N countdowns could not be checked".
- **Grain:** `agg_countdown_accuracy_window`: line x station x countdown_min x window_label
  (`last_24h`, `last_7d`; exact over every countdown in the window). `agg_countdown_accuracy_daily`:
  line x station x service_date x countdown_min, kept as immutable history (family
  `countdown_accuracy`, version 4: see [METRIC_CONTRACTS](METRIC_CONTRACTS.md)). A station is the parent station of a stop (platforms count
  once). The service date and window hours are those of the predicted arrival. Every figure is a
  count, so rows add up exactly across the stations of a line.
- **Numerator / denominator (coverage):** counted countdowns in the bucket (`n`: arrived plus
  non-arrivals) over the scheduled trip stops of the station (line x station) in the window or
  day, outage hours excluded, the same basis as metric 6. Below 50 % coverage the value is
  withheld everywhere in the app; 50 to 80 % is labelled low.
- **Exclusion:** unknown outcomes, ADDED trips, duplicate captures, data-outage hours (hour of the
  predicted arrival; counted in `n_excluded_outage`). Service-disruption hours are kept and counted
  in `n_disruption`.
- **Source models:** `fct_stop_predictions`, `int_usable_arrivals`, `int_vehicle_stop_events`,
  `int_hour_flags`, `int_scheduled_stop_times`.
- **Limitations:** the truth is a reconstruction (see metric 5), so differences under about a minute
  are not resolved. A trip-level CANCELED is not visible: the ingest keeps stop-level
  relationships, so a cancelled trip with no stop updates is `unknown`, not a miss. The
  vehicle-left-the-trip rule relies on how often the vehicle is sampled (about 3.2 distinct positions a minute from 26 Nov to 30 Nov 19:21Z, three since, once a minute before) and can
  miss a non-arrival (counted unknown), not invent one. Only R2 deployments with vehicle
  positions have it.
- **Label:** "MBTA's published predictions (the data behind apps and signs), checked against
  reconstructed arrivals. A Headway approximation, not an official MBTA measure."

## Forecast examples (Release 3, internal)

- **Business meaning:** the training data of the arrival-delay forecast and the check of whether
  there is enough of it. Not a metric: `fct_forecast_examples` is not exported. The gate status, the
  next-hour forecasts and the backtest summary derived from it are (see the next sections).
- **Target (label):** `label_delay_s`, the reconstructed arrival minus the scheduled arrival in
  seconds (positive is late), of a trip stop scheduled to arrive in the 15-minute slot
  `[t + horizon, t + horizon + 15 min)`. Horizons: 15, 30 and 60 minutes. Prediction times `t`:
  every 15 minutes (:00, :15, :30, :45) of the service hours, 05:00 to 01:00 local.
- **Grain:** `fct_forecast_examples`: line x direction_id x stop_id x prediction_ts x horizon_min x
  trip_instance_key x segment.
- **Features, each known at t:**
  - line, direction, `stop_position` (share of the trip's shape length), `hour_local`, `day_type`,
    `scheduled_headway_s`: schedule only;
  - `last_upstream_delay_s`: the delay of the same run at its latest earlier stop with
    `known_at <= t`;
  - `rolling_median_delay_30m`, `rolling_median_delay_60m`: the line's usable arrivals with
    `arrival_ts` in the previous 30 or 60 minutes and `known_at <= t`;
  - `headway_within_share`: share of the valid headways completed in the previous 60 minutes,
    known at t, that were within 0.5 to 1.5 of the schedule;
  - `active_disruption_alert`: a line-scope service disruption (as in `agg_active_alerts`) on the
    line in the latest alerts capture at or before t, if at most 15 minutes old;
  - `skipped_share_1h`: share of the line's non-duplicate trip update snapshots collected in the
    hour up to t that are SKIPPED;
  - `mbta_predicted_deviation_s`: MBTA's predicted deviation for the trip stop from the latest
    snapshot with `collected_at <= t`. A feature, never the label; reports show it as a reference
    line, not a baseline.
- **Known time:** an arrival is known only when the capture that determines it exists:
  `known_at` on `fct_reconstructed_arrivals` is the `fetched_at` of the first STOPPED_AT capture
  (observed), of the later anchor (bracketed), or of a neighbouring reconstructed stop that its
  confidence depends on, whichever is last. `fct_headways.known_at` is the latest `known_at` of its
  two arrivals and of every arrival that proves no train ran between them (A, B and any train
  between, at the neighbouring stops). Features use `known_at <= t`, not `arrival_ts <= t`.
- **Inclusion:** high and medium confidence arrivals of the nearest run, within an hour of the
  schedule.
- **Exclusion:** low and missing arrivals, outage hours (the hour of t and the hour of the target
  arrival), hours outside 05:00 to 01:00, and trip stops never reconstructed. The last means that
  the examples describe the observed part of the service, which favours well-observed lines.
- **Leakage tests:** a unit test per feature in the dbt project (rows after t, and a row with
  `arrival_ts <= t` but `known_at > t`, must not count) and `scripts/leakage_check.py` (run by
  `make e2e`): for a sample of prediction times it deletes every input row not known at t, rebuilds
  the features and requires them to equal those of the full build.
- **Training gate:** `agg_forecast_gate`, per line: `n_days`, the service days with arrival
  coverage of at least 70 % (`int_forecast_gate_days`, the coverage of the arrival_coverage SLO);
  `n_weekend_days` among them; `gate_passed` when `n_days >= 21` and `n_weekend_days >= 3`
  (thresholds: the `forecast_gate` var). Exactly what the code enforces: a service day counts when
  the line's arrival coverage that day (summed over both directions, numerator over denominator) is
  at least 70 %; a weekend day is a Saturday or Sunday (`dayofweek` 6 or 0 of the service date); the
  days need not be consecutive; there is **no condition on the model's margin over the baselines**
  (that is reported, never a gate). The training job counts all closed days; a line it has not seen
  is counted by the transform over its lookback window only (7 days), so it cannot pass there.
- **Source models:** `int_forecast_grid`, `int_forecast_targets`, `int_forecast_line_features`,
  `int_forecast_alert_captures`, `fct_reconstructed_arrivals`, `fct_headways`,
  `fct_stop_predictions`, `int_scheduled_stop_times`, `int_trip_stop_distances`.
- **Limitations:** the label is a reconstructed arrival with an error of 15 to 120 s, so no
  forecast can be better than that. Examples exist only for observed trip stops. `known_at` of a
  bracketed arrival includes its neighbours, so some arrivals become known a few minutes after they
  happened; this is deliberate.
- **Label:** "Forecast examples. Internal training data, not an official MBTA measure."

## Forecast baselines and backtest (Release 3, internal)

- **Business meaning:** how well simple rules forecast the delay of a trip stop 15, 30 and 60
  minutes ahead, which any model has to beat. Not published.
- **Run:** `make backtest` (needs `HEADWAY_ENABLE_R3=true`, set by the target; reads a DuckDB built
  with the R3 models, default `.local/demo-r2/headway.duckdb`). The code is in `ml/` (own uv
  environment). Results go to `agg_forecast_backtest` in `.local/backtest/backtest.duckdb` (not
  exported) and to MLflow (SQLite backend store `.local/mlflow/mlflow.db`, artifacts `.local/mlflow/artifacts`;
  `HEADWAY_MLFLOW_URI` and `HEADWAY_MLFLOW_ARTIFACT_ROOT` override both; in the training job they
  point at the database synced from S3 and `s3://<raw>/mlflow/artifacts`). Each run logs the data window, folds, git sha, the
  feature list and the pooled metrics per line x horizon.
- **Folds:** expanding window, 7-day blocks counted from the first service date; fold k trains on
  blocks before k and tests on block k (later in time, never random). The pooled row (`fold = all`)
  carries the cluster-bootstrap 95 % interval of the MAE (clusters: prediction times) and the
  min, max and standard deviation of the per-fold MAE. With fewer than two weeks there is no fold:
  the baselines that need no training are scored over the whole window and labelled descriptive.
- **Methods:** `persistence` (the same trip's `last_upstream_delay_s`); `daytype_hour` (mean delay
  of the line by day type and hour, computed from the training weeks of the fold only);
  `rolling_median_60m` (the line's 60-minute median); `mbta_reference` (MBTA's predicted
  deviation: a reference line, not a baseline). A model (`lightgbm`: one model over all lines past
  the gate, `line` a categorical feature, hyperparameters tuned on the last days of each fold's own
  training weeks) is compared only for lines past the training gate; the other lines are left out of
  its training and get the baselines and the reason.
- **Views:** strict = rows where every method has a value; full = every labelled row, a missing
  value taken from the method's chain (persistence, then the rolling median, then day type x hour;
  the reference falls back to persistence first). `fallback_share` is the share of rows replaced;
  a row where all methods are empty is left out (`n_labelled - n` says how many).
- **Metrics:** MAE, RMSE, share within 60 s and within 120 s, per line x horizon x fold x
  `period_type` (`alert_active` when a line-scope disruption alert is active at t, else `normal`,
  and `all`). Errors are against reconstructed arrivals (15 to 120 s), so they include that error.

## Release 4 site metrics

Five tables (and, from Phase 4.5, the trip-time budget, slow-segment, slow-zone and accessibility tables below) feed the public site (`HEADWAY_ENABLE_R4=true`, with R2; tag `r4`). They add no new
measure: they re-cut the headways, trip times, alerts, reconstructed arrivals and the capture checks above.

### Segment health (`agg_headway_segment_window`)
- **What:** headway adherence per segment over `last_24h` and `last_7d`, with the bands, outage
  exclusion and coverage of section 8 (within 0.5 to 1.5 of the scheduled headway, bunched below,
  a gap above). Percentages are 0-100.
- **Segment:** two neighbouring stops of a scheduled trip, `from_stop` (the stop before) to
  `to_stop`, in one direction (platform stop ids; names are the station names). A headway of
  `fct_headways` belongs to the segment that ends at the stop where it is measured, so the first
  stop of a trip has no segment. `segment_order` ranks a line's segments by the typical
  `stop_sequence` of the to stop; branches (Red, Green) share positions.
- **Grain:** line x direction_id x from_stop_id x to_stop_id x window_label.
- **Coverage:** valid headways over scheduled headways of the segment (scheduled stop times with a
  predecessor at the to stop) in non-outage hours. The API withholds the shares and `health` of a
  segment below 50 % coverage, with `withheld_reason`.
- **Health bucket:** from `pct_within_band`: `even` at 80 or more, `some_bunching` at 60 or more,
  else `bunched_gaps`; null without valid headways. The thresholds are fixed, not tuned.
- **Disruption:** `disrupted` is true when, in a non-outage hour of the window, a line-scope
  service-disruption alert (`int_alert_scopes`, scope `line`) named the station of either stop
  among the stations it covers. An alert without stops (a whole-line alert) is not placed on
  segments. Disrupted segments are kept in the shares (`n_disruption` counts their valid
  headways), as in the other window tables. The text of the alerts is in `agg_service_disruptions`.
- **Limitations:** the shares are per stop pair and so noisier than the line figure; a
  short-turn or branch trip only counts for the segments it runs.

### Last hour of arrivals (`agg_marey_last_hour`)
- **What:** reconstructed arrivals (section 5) of the last complete hour, one row per trip and
  stop, for the Marey chart. The hour is the latest hour of the export, which is complete
  (`metrics_as_of` is its end: the hour in progress is not an observed hour). `observed` stays `observed`; `bracketed` becomes
  `estimated`; `missing` stops are dropped. Confidence and the scheduled time are kept.
- **Grain:** line x direction_id x trip_instance_key x segment x stop_sequence.

### Capture heartbeat (`agg_capture_heartbeat_hourly`)
- **What:** per local hour, `expected_runs` (observed plus missed one-minute runs), `missed_runs`,
  `feed_gap_min` (longest stretch without fresh trip updates and vehicle positions, section 4) and
  `data_outage` (the flag that excludes the hour from every metric). The export keeps 30 days. The
  per-run `agg_pipeline_health` is finer but not needed for an hourly heartbeat.
- **Grain:** service_date x hour_local.

### Trip time per direction and band (`agg_ett_band_window`)
- **What:** the ETT approximation of section 9 per line, direction and time band over `last_24h` and
  `last_7d` (all day types), computed from the trips of the window, not from daily medians. Same trip,
  outage and implausible rules and the same coverage as `agg_ett_window`. A band with scheduled trips
  and no measured ETT keeps a row with `n_trips` 0 and coverage 0, so "no trips measured" differs from
  "no row". Plan comparison: `median_scheduled_s` (scheduled running time of the measured trips),
  `median_actual_s` (scheduled plus ETT) and `median_ett_s` (actual minus plan).
- **Grain:** line x direction_id x time_band x window_label.
- **Spacing by hour** reads `agg_headway_adherence_hourly` (section 8) directly: one service day,
  directions combined, 05:00 to 01:00; `data_outage` hours carry no statistics.

### Disruption alerts (`agg_service_disruptions`)
- **What:** line-scope service-disruption alerts (`int_alert_scopes`: scope `line`, effect rule of
  the service-disruption rule of Release 2) of the last 24 hours, one row per line and alert, with `header_text` (the public MBTA
  alert text, from its latest sighting), `first_seen`, `last_seen`, `is_active` (active in the latest
  hour of the window), the first and last affected station along direction 0, and the affected
  segments (`direction_id:from_stop_id:to_stop_id`, segments starting or ending at an affected
  station). `agg_incidents.evidence_json` stays hidden.
- **Grain:** line x alert_id.

### Trip-time budget (`agg_trip_time_budget`)
- **What:** how long a ride between two stations of a line takes, and how much to add to be on time
  almost always. Travel time is the arrival at the `to` station minus the arrival at the `from`
  station of the **same trip** (same `trip_instance_key` and the same reconstructed run), both
  arrivals `high` or `medium` confidence (section 5), the `to` stop after the `from` stop in the
  trip, one direction. Statistics per pair: `median_s`, `p95_s` (95th percentile), `n_trips`, and the
  **buffer time index** `(p95 - median) / median` (0.5 means the slow trips take half as long again
  as the typical one). "Leave `p95_s` to arrive on time 95 % of the time" is a statement about the
  trips of the window, not a promise.
- **Pairs:** every ordered pair of distinct stations a scheduled trip serves, in one direction of
  one line (a branch pair exists only where trips run both stations). Stations, not platforms
  (`int_stop_stations`). Time band (section 9 bands) is that of the scheduled arrival at the `from`
  station.
- **Grain:** line x direction_id x from_station_id x to_station_id x time_band x window_label
  (`last_24h`, `last_7d`, window of the `from` arrival hour).
- **Coverage:** trips measured over scheduled trips that serve both stations in non-outage hours
  (`data_outage` at either end hour leaves the trip out). A pair with scheduled trips and none
  measured keeps a row with `n_trips` 0. Travel times of zero or less and over 3 hours are left out
  as implausible (`n_implausible`).
- **Withholding:** the API withholds `median_s`, `p95_s` and the index (null, with
  `withheld_reason`) when coverage is under 50 % **or** `n_trips` is under 20. A 95th percentile of
  fewer than 20 trips is its second-largest value, not a percentile.
- **Limitations:** service disruptions are kept in the statistics (`n_disruption`); a trip that
  skips a station is not measured for pairs with it; the median of a few trips is noisy long
  before 20.

### Slow segments (`agg_slow_segments`)
- **What:** an observed signal of segments that run slower than their normal, so a speed
  restriction (a "slow zone") shows up in the data. **It is not the MBTA's list.** Segment: two
  neighbouring stops of a scheduled trip, one direction, as in segment health. Travel time is the
  arrival at the `to` stop minus the arrival at the `from` stop of the same trip and run, both
  arrivals `high` or `medium`, between 10 s and 1 hour.
- **Normal:** `normal_s`, the median travel time of the same segment and time band over the last 7
  days (`last_7d`).
- **Observed:** `observed_s`, the median of the window's trips: `last_24h` is the last 24 hours;
  `last_7d` is the latest 3 service days of the 7 days, so that a recent change shows against the
  week. A slow zone older than the 7-day baseline is part of "normal" and not seen; a longer
  baseline needs closed-day history.
- **Flag:** `flagged` when `n_trips` is at least 15, `observed_s` is at least 20 % **and** at least
  30 s above `normal_s`, and at least 60 % of the window's trips are individually 30 s or more above
  `normal_s` (`share_slow_pct`: "consistently", not a few outliers). `excess_s`, `excess_pct`,
  `first_seen`, `last_seen` (the first and last slow trip of the window).
- **Severity:** `minor` (excess under 60 s), `moderate` (60 to under 120 s), `severe` (120 s or
  more) per trip. Fixed thresholds, not tuned.
- **Coverage:** measured trips over scheduled trips of the segment in non-outage hours; the API
  withholds `observed_s`, the excess and `flagged` below 50 % coverage or 15 trips.
- **Grain:** line x direction_id x from_stop_id x to_stop_id x time_band x window_label.
- **Limitations:** a signal, not a cause: a slow segment may be a restriction, a recurring
  signal problem, a disruption (`n_disruption` counts those trips, they stay in) or a
  reconstruction error. The wording on the site is "observed speed-restriction signal, not
  official".

### Official slow-zone list (`agg_slow_zone_comparison`)
- **What:** the three-way comparison of the observed signal with the MBTA's published speed
  restrictions: `matched` (flagged here and on the list), `observed_only` (flagged here, not on the
  list) and `listed_only` (on the list, not flagged here, including a segment with too little
  data: `observed_status`).
- **Source:** the MBTA publishes its speed restrictions on a public page. No machine-readable
  feed was found (ADR-025) and automated requests to it are not made. The list is a **snapshot**
  entered by hand into `official_speed_restrictions` (a seed) with `source_url` and `captured_on`;
  `snapshot_date` is the latest `captured_on`. The site always labels it a snapshot. A list
  location is matched to segments through the seed `official_location_to_segment`; a row with no
  mapping stays in the table as `listed_unmapped` and is shown, never dropped.
- **Coverage:** a band under 50 % coverage (`min_coverage_pct`) is not counted as flagged here and
  its segment is `not_enough_data` (it stays in `/v1/slow-zones` `segments`, values withheld).
- **Empty snapshot:** with no rows, `official_status` is `not_captured`, every flagged segment is
  `observed_only` and the site says "official list not captured yet" instead of "not on the list".
- **Grain:** line x direction_id x from_stop_id x to_stop_id (one status per segment, from the `last_7d`
  rows of `agg_slow_segments`: the strongest flagged time band decides severity and lists the bands), plus the unmapped official rows.

### Elevator and escalator outages (`agg_accessibility_outages`)
- **What:** announced elevator and escalator outages per station, from the `ACCESSIBILITY_ISSUE`
  service alerts already captured (no new feed). It shows what the MBTA announced, not the
  facility's real state; the V3 API's `/live_facilities` would (follow-up in ADR-025).
- **Outage:** one alert (`alert_id`, one per facility) with effect `ACCESSIBILITY_ISSUE`, at a
  station: its stops (platforms, the station, entrances) are mapped to the parent station and a stop
  with no station (a door) is left out. Captures repeat an alert every minute and it informs several
  stops, so the outage is **one interval per alert and station**. A capture counts when the alert is
  inside its active period. The interval starts at the alert's own start (it can be years back),
  else its first capture, and ends at the latest alerts capture when the alert is still in it, else
  at its last capture. Overlapping alerts of one station are merged, so no time is counted twice.
- **Open:** an alert **without an end time** that is in the latest alerts capture is **open**.
  `currently_out` is any outage in the latest capture, open or with a stated end;
  `longest_open_outage_h` is the hours since the start of the oldest open outage (not clipped to the
  window: an escalator "unavailable until further notice" since 2022 shows its real age).
- **Measures per station and window:** `n_outages` (alerts that overlapped the window's hours),
  split into `n_elevator_outages` and `n_escalator_outages` from the alert text (the rest is
  unknown), `outage_hours` (hours of the window covered by an outage; hours that are data outages
  are left out like everywhere else), `currently_out`, `n_currently_out`, `longest_open_outage_h`
  and `current_outage_text` (the public MBTA alert text).
- **Coverage:** the window's hours that were observed and are not a data outage, over the service
  hours the timetable has in the window (24 or 168 hours back from the latest complete hour, minus
  the night hours with no service), not over 24 or 168 wall-clock hours. The hour in progress is
  after the latest complete hour, so it is neither. A history shorter than the window still lowers
  it: a 7-day window with 27 hours of history is under 50 % and is withheld. A whole-window outage
  reads "all N service hours" (`evaluated_hours` in the API). The API withholds the
  station figures below 50 %. `currently_out` and the text describe the latest capture, not a window.
- **Grain:** station_id x window_label, for every station of the scheduled subway network, so "no
  outage announced" is a row.
- **Limitations:** alerts are written by people and late or missing; a station with no alert may
  still have a broken lift: "none announced" is not "all working". An alert at a station that has
  no scheduled service in the lookback is not shown.

### Quality checks on the trust strip
`/v1/pipeline/checks` summarises `agg_quality_checks_hourly` over the last N hours (24 by default). Per
check it counts hours in `fail` and `warn`; `no_service`, `no_data` and `no_baseline` hours are not
evaluated. A check's worst status over the window is `fail`, `warn` or `ok`. "N failing, M warnings" is
the number of distinct checks whose worst status is `fail` (N) or `warn` (M), not a count of check-hours.

### How the site shows them
- **Coverage glyph:** a five-segment meter and "N% of gaps | arrivals | trips | service hours observed" under every number, naming what that figure counts (spacing: gaps; on-time, deviation, accuracy, countdown: arrivals; trip time, budget, slow zones: trips; outage hours: service hours; defined once on /how-we-measure) ("N% cov." only in dense tables, where the page carries the key "cov. = coverage: the share of what the timetable plans that Headway observed"). 70% and over is shown, 50 to
  under 70 is shown as partial (amber dot and the word), under 50 is withheld.
- **Spacing colours** (even, some bunching, bunched or gaps) apply to segment health only; they are not line
  colours. Withheld segments are hatched, data-outage hours are hatched darker, and a disrupted stretch is
  dashed.
- **Capture and checks** on the trust strip count Headway's own runs: captures is `1 - missed_runs / expected_runs`
  over the last 24 hourly heartbeat rows; checks are the data-quality checks of `/v1/pipeline/checks` over the
  last 24 hours (distinct checks failing or warning, see above).
- **Clocks.** "Data to HH:MM ET" is the last hour inside the figures (`metrics_as_of`); "Exported HH:MM ET" is when Headway published them (`exported_at`); "Updated N min ago" in the header is the age of the export. A key on the home and line pages says so.
- **Direction.** A page never says "Direction 0/1": it names the end of the line the trains run to ("toward Forest Hills", `web/src/lib/direction.ts`, held against the published segments by a test).
- **Prediction error** below the 20 s timing floor of the reconstruction is shown as "~20 s", and the
  popover of that figure says "Below our ±20 s timing precision; the measured median was N s" with the
  API's own median (display rounding to one decimal only).
- **"N of 8 lines above the 50% display threshold"** (home; earlier "N of 8 lines have a figure", and before that "with a reportable figure") counts the lines whose primary figure is shown
  (heavy rail: share of gaps evenly spaced, `agg_headway_window`; light rail: on-time share,
  `agg_actual_deviation_window`), by the same 50 % rule as the line cards; its popover names each line
  left out and why, and says it is the display threshold, not the 80 % arrival-coverage objective. It deliberately differs from the `/v1/lines` summary (`withheld_last_24h`,
  `coverage_pct_last_24h`), which carries the coverage of the reliability table
  (`agg_line_reliability_window`, predicted deviation). Those two tables have different denominators:
  on 2 Dec Red read 68.1 % there and 42.9 % (headways) and 46.8 % (on time) in the tables behind its
  card, so the summary said 8 of 8 while the page, correctly, shows 7 of 8.

Impossible and suspicious values in these tables are checked on every build: see
[DATA_QUALITY.md](DATA_QUALITY.md).

## Known limitations

- Trip updates are sampled once a minute. A prediction can change between samples, so the
  last snapshot before arrival may be up to a minute stale, and revisions are measured
  between samples, not between feed updates. Vehicle positions are polled three times a minute since 30 Nov 19:21Z (the spacing guard); before
  that four, about 3.2 of them distinct (ADR-014; measured on production, 29 Nov: median 15 s and
  p90 32 s between distinct payloads).
- Predictions are not arrivals. Deviation compares a forecast with the timetable; it is
  not observed lateness.
- Only the 0 to 30 minute horizon is evaluated.
- MBTA heavy rail (Red, Orange, Blue) is operated largely by headway, not to a timetable,
  so deviation from the schedule is a weaker signal there than on light rail.
- Diversion service (service_id `DIV...`) changes the schedule baseline, so deviation
  during a diversion measures lateness against the diversion timetable.
- Headway adherence (metric 8, Release 2) fits heavy rail better than schedule deviation.
- Subway routes only; added trips are excluded from schedule-based metrics.
- These are Headway approximations from public feeds, not official MBTA performance
  measures.

## Forecast serving and comparison (Release 3)

- **Business meaning:** the delay a rider can expect at a stop in the next hour, from a model that
  is shown only where it has earned it, always next to the simple rules it has to beat and MBTA's
  own prediction.
- **Serving:** each transform run (with `HEADWAY_ENABLE_R3=true`) takes the prediction time
  `t` = the latest quarter hour at or before now and, for horizons 15, 30 and 60 minutes, every
  trip stop scheduled in `[t + horizon, t + horizon + 15 min)`. Their features come from the same
  SQL as the training examples (`macros/forecast_features.sql`; `scripts/serving_parity.py`, run by
  `make e2e`, requires identical features for the same `t`). Features use only what was known at
  `t`, so on a live run the newest minutes of capture may not have been curated yet; the page shows
  the age of the latest arrival the features could use (`feature_age_s`).
- **Table:** `agg_forecast_next_hour`, grain line x direction_id x stop_id x prediction_ts x
  horizon_min: the mean over the trip stops of the slot, in seconds (positive is late), of
  `model_forecast_s`, the baselines `persistence`, `daytype_hour`, `rolling_median_60m` and the
  reference `mbta_reference`. `n_trips` is the scheduled trip stops of the slot and `n_<method>`
  those with a value; **coverage = n_<method> / n_trips**.
- **Model rows:** `model_forecast_s` is set only when the line is in the approved model
  (`models/forecast/latest.json`) and past the training gate. Otherwise `forecast_status` is
  `baselines_only` and `status_reason` says why (no model yet, gate not passed, line not in the
  model, model unavailable). A model that cannot be read never fails the run and never produces a
  forecast.
- **Gate status:** `agg_forecast_gate_status`, per line: counting service days, weekend days among
  them, the thresholds (21 days incl. 3 weekend days) and `gate_passed`. `source` is `training_job`
  (all closed days) or `transform_build` (a line the job has not seen; the build counts only its
  lookback window). The page says "comparison unlocks after 21 service days incl. 3 weekends;
  currently X days".
- **Comparison:** `agg_forecast_backtest` (pooled over the weekly test folds, per method x line x
  horizon x period_type x view) holds, with every method's MAE and its own 95 % cluster-bootstrap
  interval and the spread of the per-fold MAE, the paired difference on the model's rows of the
  strict view: **MAE(model) - MAE(best baseline)**, with its 95 % interval from a bootstrap that
  resamples the same prediction-time clusters for both methods. The best baseline is the one with
  the lowest MAE of the three baselines, never the MBTA reference. Test weeks are scored in full;
  only the rows the model is fitted on are capped (stratified by line and horizon).
  - interval entirely below 0: "model better by X s [interval]";
  - interval entirely above 0: "model worse by X s [interval]";
  - otherwise: "no significant difference".
- **When it exists:** the backtest table is exported only for lines past the gate, and only when at
  least one line has passed it; a deployment whose gate never passed exports the gate status and
  the baselines-only next-hour table, and the page shows no comparison.
- **Coverage and freshness:** coverage of the next-hour values is as above; of the comparison it is
  the examples scored over the labelled examples. A value from a slice under 50 % coverage is
  withheld on the page, as everywhere. Freshness: the age of the latest known arrival, and the
  export time at the top of the page.
- **Limitations:** errors are measured against reconstructed arrivals (15 to 120 s of error), so
  they include that error and cannot be smaller than it. The next-hour forecast averages the trip
  stops of a slot; a single trip's forecast is not published. `daytype_hour` in serving is the
  mean of the examples inside the transform's lookback window, the backtest's is fitted on its
  training weeks.
- **Label:** "Forecast. Headway approximation, not an official MBTA measure."


## Incidents (Release 3)

- **Business meaning:** the stretches of service where a line and direction were clearly off for
  at least two hours, said in a few sentences a rider can read, each next to the evidence behind it.
- **Hourly rules** (`int_incident_hours`, thresholds in the dbt var `incidents`): an hour *breaches*
  when any of these holds, in a non-outage hour:
  1. **deviation**: the median actual deviation of the hour (`agg_actual_deviation_hourly`) is at
     least 180 s above the baseline, the median over earlier service days of the same line,
     direction, day type (weekday or weekend) and hour;
  2. **gap**: the headway gap share (`pct_gap`, `agg_headway_adherence_hourly`) is at least 30 %;
  3. **skipped**: the skipped share of observable trip stops (`agg_line_reliability_hourly`) is at
     least 20 %;
  4. **alert**: a line-scope service-disruption alert is active (`int_disrupted_line_hours`).
- **Baseline rule is off until it can be trusted:** it needs at least 14 earlier service days of
  that day type at that hour (`baseline_days`); until then `baseline_enabled` is false, the
  deviation rule never crosses, and the evidence says so ("disabled in some hours"). The days come
  from `int_deviation_hour_history`: the build's hourly rows plus the closed days of immutable
  history (`agg_actual_deviation_hourly` is in the `actual_deviation` history family, ADR-015), so
  the rule can activate with a 7-day lookback once 14 weekdays (or 14 weekend days, 7 weeks) have
  closed. A new deployment therefore has no deviation rule for its first weeks.
- **Open and close** (`fct_incidents`, grain line x direction x `incident_start`): an incident
  opens at the first of 2 or more consecutive breach hours and closes after one hour with no
  breach. Consecutive means one hour apart among *evaluated* hours. **Data-outage hours are never
  evaluated**: they cannot open an incident, they end a run of breaches (an incident cannot straddle
  one), and those inside a window are counted in `n_outage_hours_inside`. An incident is `is_open`
  while no later evaluated hour has been seen; its end is the end of its last breach hour.
- **Evidence** (`evidence_json`, version `evidence_hash`): for each breach hour its values, the
  baseline, the rules crossed and the coverage; the thresholds; the baseline rule's state; the
  window; outage hours inside; and the line-scope alerts of the window with id, effect and header.
  Summaries are written from this document alone (ADR-008).
- **Summaries** (`agg_incidents.summary_text`): written when an incident closes or every 3 h while
  it is open, once per version. `template_used` says whether the deterministic template wrote it,
  `number_check` is `passed` (model text accepted), `rejected` (model text refused, template used)
  or `not_run` (no model call: no key, cap reached or provider error; `rejection_reason` says
  which). An open incident's summary may describe an earlier version (`summary_stale`).
- **Coverage and freshness:** coverage of an incident is the lowest arrival coverage of its hours
  (`min_coverage_pct`). The page withholds the summary and the values of any hour under 50 %. Freshness
  is the export time at the top of the page.
- **Limits:** the thresholds are fixed numbers, not tuned; an incident is a rule result, not a
  verdict that something went wrong. Deviation is against the timetable and reconstructed arrivals
  (15 to 120 s of error).
- **Label:** "Headway approximation, not an official MBTA measure."

### Alert vs reality (C13)

- **Business meaning:** how often the MBTA's line-wide service alerts and Headway's incidents
  coincide, and how long after an incident began the first matching alert appeared.
- **Rule** (`int_alert_matching`): an incident and an alert match when they are on the same line
  and their time ranges overlap after widening by 30 minutes each way. Alerts are line-scope
  service-disruption alerts (`agg_active_alerts`); their range is their first to last capture in
  the build's window, so an alert already active when the window starts begins at its first capture.
- **Reported:** per incident `match_status` (`matched` or `unmatched_incident`), `alert_lag_s`
  (first matching alert's first capture minus the incident start; negative when the alert came first)
  and `first_alert_id`; per alert `matched` or `unmatched_alert`; per line and day
  (`agg_alert_matching_daily`) the counts and the median lag. These words describe which side has a
  counterpart; they never claim that an incident was missed or an alert was a phantom.
- **Hand check:** whether the rule is right is a judgement. `scripts/alert_handcheck.py` exports a
  sample (at least 10 of each of the four kinds) for manual review; the outcome is recorded in
  `docs/MEASUREMENTS.md` and until then the page says the review is pending.

## Weather comparison (Release 3)

- **Business meaning:** how the on-time share and the headway share looked on snow, heavy-rain and
  extreme-heat days compared with the other days of the same window. It describes two groups of
  days. It never says the weather caused a difference, and the app words it that way ("on snow
  days, the on-time share was X% vs Y% on other days"), under the rules of ADR-008.
- **Weather source:** NOAA NCEI daily summary (GHCN-Daily) for Boston Logan, USW00014739, fetched
  once a day by the static Lambda when `enable_r3` is on (ADR-022). Values trail real time by about
  a week; one station stands for the whole network.
- **Day classes** (`headway.curate.weather`, metric units): snow day, snowfall of at least 25.4 mm;
  heavy-rain day, precipitation of at least 12.7 mm on a day that is not a snow day; extreme-heat
  day, daily maximum of at least 32.2 C. A flag is null when its value is missing and that day is
  left out of the comparison. A day of another class counts as an "other" day.
- **Metrics** (`agg_weather_comparison`, one row per condition and metric): `on_time`, the share
  of usable arrivals within -60 to +300 s of the timetable (`agg_actual_deviation_daily`), and
  `headway_within_band`, the share of valid headways within 0.5 to 1.5 times the scheduled headway
  (`agg_headway_adherence_daily`). Each is pooled over the days of its group, all lines and
  directions together. Days with an outage keep the daily tables' own rules (outage hours are left
  out and counted there). The latest service date is left out because it may still be open.
- **Interval:** 95 % percentile interval of 1,000 bootstrap resamples of whole days, drawn with a
  seeded hash so a rebuild gives the same numbers.
- **Withheld:** when either group has fewer than 5 days the row has `withheld = true`, a
  `withheld_reason` and no values; the app shows the reason instead. With no weather data at all
  the app says so.
- **Where:** the gold export with R3 on (`agg_weather_comparison`) and a section on the Forecast
  page.

## AI analyst tools (Release 3)

The analyst's `metric` values map to the sections above (`src/headway_mcp/catalog.py`): the
predicted deviation, revision, coverage and skipped-share metrics to sections 1 to 3, actual
deviation and on-time share to section 7, headway shares to section 8, excess trip time to
section 9. Every tool result names its anchor, tables, comparison period, coverage, freshness and
SQL (ADR-020). Values from hours under 50% coverage are withheld, and answers are checked against
the tool results with the number, causal and direction rules of ADR-008. How well the analyst states these metrics is
measured by the evals (`evals/questions.yaml`, report in `docs/EVALS.md`); their gold answers use
the same masking rule (values under 50% coverage are withheld).
