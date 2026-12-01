# Metric contracts

One contract for each metric the API and the site publish. A contract is the promise a number makes:
what is counted, against what, what is left out, when it is withheld, over what period, and which
version of the definition it is. The prose behind each metric is in [METRICS](METRICS.md); the tables
and columns are in the [data dictionary](DATA_DICTIONARY.md). These are Headway's approximations from
MBTA's public feeds, not official MBTA measures.

`tests/unit/test_metric_contracts.py` fails when a metric the API lists (`/v1/metrics`) or a figure the
site defines (`web/src/lib/definitions.ts`) has no contract, when a contract's tables, SQL links or
versions differ from the code, or when a threshold below differs from the constant in the SQL or the
configuration. **Changing a definition means changing the code, this file and the version together.**

## Shared rules

- **Coverage rule.** Every aggregate carries `coverage_numerator`, `coverage_denominator` and
  `coverage_pct` (0-100, null when the denominator is 0), measured against the timetable: scheduled
  trip stops, trips or headways of the line in hours without a data outage. **A value from a row with
  coverage under 50 % is withheld** (null, with `withheld_reason`) by the API and never shown on the
  site (`MIN_COVERAGE_PCT = 50`, `headway_mcp/config.py`); 50 to under 80 is shown and labelled low.
- **Data outage hours** (`data_outage`): an hour with `missed_runs` of 3 or more, or a vehicle-positions
  window of fewer than 55 capture minutes. They are excluded from every value and counted
  (`n_excluded_outage`); a pipeline gap is never read as a service failure.
- **Service disruptions and shuttle stretches.** An hour with a line-scope disrupting alert is
  labelled `service_disruption` and **kept**, counted in `n_disruption`, so a reader can separate it. A
  stop-scope alert (a closed station) leaves only that station's trip stops out of arrival coverage
  (`n_stop_excluded`, actual deviation). Arrivals inside a shuttle stretch are checked by the data test
  `no_arrivals_in_shuttle_stretch` (interior stations only, with a 30 minute settle margin), not
  removed by the metrics.
- **Low confidence.** Only high and medium confidence reconstructed arrivals enter a value: an
  observed interval of 30 s or less, or up to 120 s, is high or medium; a bracketed arrival with a gap
  up to 120 s is medium. Low and missing arrivals are used only to prove that no train sits between
  two others (headway adherence). Duplicate captures never count.
- **Window.** `last_24h` ends at the latest service hour of the export (`metrics_as_of`); `last_7d` is
  the 7 service days up to it. Window values are exact over the window's rows, not averages of
  hourly or daily medians. A service day runs 03:00 to 03:00 local (`America/New_York`) and closes at
  06:00 local on the next day.
- **Versions.** A metric family has one version, `METRIC_VERSIONS` in `headway_transform/history.py`;
  closed-day facts have their own, `FACT_VERSIONS` in `facts_state.py`. A version is bumped when the
  definition of any aggregate of the family changes (a different population, formula, bound or
  correction); the new version is written next to the old one, never over it, and `rebuild_history`
  and `rebuild_facts` backfill it ([DATA_LIFECYCLE](DATA_LIFECYCLE.md)). All families that read
  reconstructed arrival times move together (`ARRIVAL_TIMES_VERSION`). A window table has no version
  of its own: it is recomputed from the facts on every run, so it follows the code.

## Contracts

### Predicted schedule deviation

- **Covers:** `predicted_deviation_median_s`, `predicted_deviation_p90_s`, `skipped_share_pct`, `predicted`
- **Tables:** `agg_line_reliability_window`, `agg_line_reliability_hourly`, `agg_stop_deviation_daily`
- **Formula:** `predicted_deviation_s = predicted_arrival_ts - scheduled_arrival_ts` (seconds, positive is late), median and 90th percentile over eligible predictions; `skipped_share_pct = 100 * skipped_stop_count / observable_trip_stops`.
- **SQL:** [`agg_line_reliability_window.sql`](../dbt/headway/models/marts/agg_line_reliability_window.sql), [`agg_line_reliability_hourly.sql`](../dbt/headway/models/marts/agg_line_reliability_hourly.sql), [`int_eligible_predictions.sql`](../dbt/headway/models/intermediate/int_eligible_predictions.sql)
- **Grain:** line x window (`last_24h`); line x direction x service date x hour (hourly); line x direction x stop x service date (daily, median only).
- **Population:** the eligible prediction of a trip stop is its last schedule-matched snapshot from a non-duplicate capture collected 0 to 1800 s before the scheduled arrival, with a predicted arrival. Denominator of the statistic: `n_eligible` (not a ratio).
- **Exclusions:** SKIPPED and NO_DATA relationships, ADDED trips, duplicate captures, hours outside the observation window; a pick with an absolute deviation over 3600 s is left out of the statistic (still counted in coverage, reported as `implausible_deviation_count`). Outage hours have no rows. Disruption hours kept.
- **Coverage rule:** numerator, trip stops with a usable observation 0 to 30 minutes before the scheduled arrival; denominator, observable scheduled trip stops of the hour. Withheld under 50 %.
- **Window:** `last_24h` for the window table; hourly and daily tables per service date.
- **Version:** none for the window and hourly tables (recomputed each run); `agg_stop_deviation_daily` is history family `stop_deviation` v1 (bumped only if the per-stop median changes).
- **Limitations:** a prediction sampled once a minute can be up to a minute stale; a prediction is not an arrival; heavy rail runs to headways, so a timetable is a weak reference there.

### Prediction revision

- **Covers:** `prediction_revision_median_s`
- **Tables:** `agg_line_reliability_window`, `agg_line_reliability_hourly`
- **Formula:** `revision_s = predicted_arrival_ts - prior_predicted_arrival_ts` (the previous non-duplicate snapshot of the same trip stop); the median of `abs(revision_s)`.
- **SQL:** [`agg_line_reliability_window.sql`](../dbt/headway/models/marts/agg_line_reliability_window.sql), [`int_eligible_predictions.sql`](../dbt/headway/models/intermediate/int_eligible_predictions.sql)
- **Grain:** line x window; line x direction x service date x hour.
- **Population:** the eligible predictions of metric "Predicted schedule deviation"; the first snapshot of a trip stop has no prior and is left out. Not a ratio.
- **Exclusions:** as for predicted deviation.
- **Coverage rule:** as for predicted deviation. Withheld under 50 %.
- **Window:** `last_24h`.
- **Version:** none (recomputed each run).
- **Limitations:** revisions are measured between one-minute samples, not between feed updates.

### Prediction coverage

- **Covers:** `coverage_pct`, `measured`
- **Tables:** `agg_line_reliability_window`, `agg_line_reliability_hourly`, `agg_stop_deviation_daily`
- **Formula:** `coverage_pct = 100 * coverage_numerator / coverage_denominator`; the site's "arrivals measured" is the mean across lines of each line's coverage.
- **SQL:** [`agg_line_reliability_hourly.sql`](../dbt/headway/models/marts/agg_line_reliability_hourly.sql), [`int_covered_trip_stops.sql`](../dbt/headway/models/intermediate/int_covered_trip_stops.sql), [`int_observable_trip_stops.sql`](../dbt/headway/models/intermediate/int_observable_trip_stops.sql)
- **Grain:** as predicted deviation.
- **Population:** numerator, scheduled trip stops with at least one usable observation (schedule-matched, non-duplicate, not NO_DATA, collected 0 to 30 minutes before the scheduled arrival; SKIPPED counts as covered); denominator, observable scheduled subway trip stops of the hour (an ok non-duplicate trip-updates capture in the 30 minutes before).
- **Exclusions:** NO_DATA, duplicate captures, ADDED trips, unobservable trip stops, hours outside the observation window.
- **Coverage rule:** this is the coverage; the 50 % rule applies to every other value of the row.
- **Window:** `last_24h` (sums of the hourly numerators and denominators).
- **Version:** none for the window and hourly tables (recomputed each run); `agg_stop_deviation_daily` is history family `stop_deviation` v1.
- **Limitations:** measures the completeness of the feed during observed periods, not service delivery and not pipeline uptime.

### Reconstructed arrivals

- **Covers:** `marey`
- **Tables:** `agg_marey_last_hour`, `agg_arrival_reconstruction_daily`
- **Formula:** observed arrival = the midpoint of the interval between the last vehicle position before the first STOPPED_AT at the stop and that STOPPED_AT; a stop never seen STOPPED_AT is interpolated by distance along the shape between the nearest known points (`bracketed`) and, at one-minute sampling, moved earlier by its share of the expected dwell (ADR-026).
- **SQL:** [`fct_reconstructed_arrivals.sql`](../dbt/headway/models/marts/fct_reconstructed_arrivals.sql), [`agg_marey_last_hour.sql`](../dbt/headway/models/marts/agg_marey_last_hour.sql), [`agg_arrival_reconstruction_daily.sql`](../dbt/headway/models/marts/agg_arrival_reconstruction_daily.sql)
- **Grain:** trip instance x run (`segment`) x stop; the Marey table is line x direction x trip x segment x stop for the last complete hour.
- **Population:** every scheduled stop of a trip a vehicle was observed on; a reused trip id starts a new run when `current_stop_sequence` goes backwards.
- **Exclusions:** ADDED trips and trips without a shape are not reconstructed (counted in `agg_arrival_reconstruction_daily`). Low-confidence arrivals are published with their confidence but feed no metric.
- **Coverage rule:** not applicable here: reconstruction confidence (share high or medium) is not coverage; the metrics built on arrivals carry their own.
- **Window:** the last complete hour (Marey); one row per line and service date (daily).
- **Version:** facts `fct_reconstructed_arrivals` v3 (the dwell correction, ADR-026); history family `arrival_reconstruction` v4.
- **Limitations:** observed positions, not official arrival times; against MBTA's LAMP times observed stops agree to the second once its first-STOPPED_AT definition is allowed for, and bracketed stops are within 30 s of LAMP's time for about 90 % on held-out one-minute days (all matched rows: 69 %; LAMP's time comes from the same feed, so this is agreement, not accuracy; [VALIDATION](VALIDATION.md)).

### Prediction accuracy

- **Covers:** `accuracy`
- **Tables:** `agg_accuracy_window`, `agg_prediction_accuracy_daily`
- **Formula:** `error_s = predicted_arrival_ts - arrival_ts` per horizon bucket (0-5, 5-10, 10-20, 20-30 minutes, each including its lower bound); the median of `abs(error_s)`, the mean (MAE) and the shares within 60 s and 120 s.
- **SQL:** [`agg_accuracy_window.sql`](../dbt/headway/models/marts/agg_accuracy_window.sql), [`agg_prediction_accuracy_daily.sql`](../dbt/headway/models/marts/agg_prediction_accuracy_daily.sql), [`fct_prediction_errors.sql`](../dbt/headway/models/marts/fct_prediction_errors.sql)
- **Grain:** line x window x horizon bucket; line x service date x horizon bucket x service disruption (daily).
- **Population:** one snapshot per bucket per trip stop: the last non-duplicate, schedule-matched snapshot in the bucket that is not SKIPPED or NO_DATA, has a predicted arrival and was collected at or before the reconstructed arrival; high or medium confidence arrivals only (the run closest to the schedule when a trip id was reused).
- **Exclusions:** low and missing arrivals, ADDED trips, duplicate captures, data outage hours (hour of the arrival). Disruption hours kept (`n_disruption`).
- **Coverage rule:** numerator, trip stops with an error in the bucket; denominator, scheduled trip stops of the line in non-outage hours, placed in the same scheduled hour and service date. Withheld under 50 %.
- **Window:** `last_24h`, `last_7d`.
- **Version:** history family `prediction_accuracy` v4 (v4 placed the numerator by the scheduled hour like the denominator, so coverage cannot exceed 100 %); facts `fct_stop_predictions` v1.
- **Limitations:** the truth is a reconstruction (about 18 s median error for observed stops, up to 120 s for medium confidence), so errors under about a minute are not resolved; the label is "A Headway approximation, not an official MBTA measure".

### Actual schedule deviation

- **Covers:** `actual_deviation_median_s`, `actual_deviation_p90_s`, `on_time_pct`, `on_time`, `deviation`
- **Tables:** `agg_actual_deviation_window`, `agg_actual_deviation_daily`, `agg_actual_deviation_hourly`
- **Formula:** `actual_deviation_s = arrival_ts - scheduled_arrival_ts` (positive is late); the median, the 90th percentile and the share within -60 to +300 s inclusive (`on_time_pct`).
- **SQL:** [`agg_actual_deviation_window.sql`](../dbt/headway/models/marts/agg_actual_deviation_window.sql), [`agg_actual_deviation_hourly.sql`](../dbt/headway/models/marts/agg_actual_deviation_hourly.sql), [`agg_actual_deviation_daily.sql`](../dbt/headway/models/marts/agg_actual_deviation_daily.sql)
- **Grain:** line x window; line x direction x service date x hour; line x direction x service date.
- **Population:** high or medium reconstructed arrivals that match a scheduled stop; denominator of the share, `n_arrivals`.
- **Exclusions:** low and missing arrivals, ADDED and unscheduled trips, data outage hours (row kept, values empty), a stop of a stop-scope disruption (`n_stop_excluded`); deviations over 3600 s counted in `n_implausible` and left out of the statistics.
- **Coverage rule:** high or medium reconstructed trip stops over scheduled trip stops of the hour. Withheld under 50 %.
- **Window:** `last_24h`, `last_7d`.
- **Version:** history family `actual_deviation` v4 (the family shares `ARRIVAL_TIMES_VERSION`: 2 added the disruption label, 3 the dwell correction, 4 the accuracy coverage fix).
- **Limitations:** heavy rail runs to headways, so the timetable is a weak reference there (use headway adherence); a diversion changes the baseline.

### Headway adherence

- **Covers:** `headway_within_band_pct`, `headway_bunched_pct`, `headway_gap_pct`, `within_band`, `bunched`, `gap`, `spacing_hour`
- **Tables:** `agg_headway_window`, `agg_headway_adherence_daily`, `agg_headway_adherence_hourly`
- **Formula:** for consecutive trains A then B at a stop, `ratio = (arrival_B - arrival_A) / scheduled headway of B`; within band is `0.5 <= ratio <= 1.5`, bunched `ratio < 0.5`, a gap `ratio > 1.5`; reported as the share of valid headways.
- **SQL:** [`agg_headway_window.sql`](../dbt/headway/models/marts/agg_headway_window.sql), [`agg_headway_adherence_hourly.sql`](../dbt/headway/models/marts/agg_headway_adherence_hourly.sql), [`fct_headways.sql`](../dbt/headway/models/marts/fct_headways.sql)
- **Grain:** line x window; line x direction x service date x hour (hour of the later train); line x direction x service date.
- **Population:** valid headways: A and B consecutive among the high and medium arrivals of the line, direction and stop, with the order proven by the neighbouring stops (no other train between them, any confidence). One headway per trip stop when a trip id was reused (the run nearest the schedule).
- **Exclusions:** low and missing arrivals as headway ends, ADDED trips, data outage hours; dropped headways counted by reason (`train_between`, `unproven_order`, `no_scheduled_headway`, `implausible`: over 3 h actual or 2 h scheduled).
- **Coverage rule:** valid headways over scheduled headways of the hour (scheduled stop times with a predecessor at their stop). Withheld under 50 %.
- **Window:** `last_24h`, `last_7d`.
- **Version:** history family `headway_adherence` v4; facts `fct_headways` v3 (v2 made one headway per trip stop).
- **Limitations:** a train never reconstructed anywhere cannot be seen, so a gap can hide an unreconstructed train; ratios are coarse on short scheduled headways.

### ETT approximation and trip time

- **Covers:** `ett_median_s`, `trip_time`
- **Tables:** `agg_ett_window`, `agg_ett_daily`, `agg_ett_band_window`
- **Formula:** per trip, `ett_s = (arrival at the second-to-last stop - arrival at the second stop) - (scheduled equivalent)`; positive is slower than the timetable; median and 90th percentile. Time bands by the scheduled arrival at the second stop: AM peak 06:30-09:00, midday 09:00-15:30, PM peak 15:30-18:30, evening 18:30-24:00.
- **SQL:** [`agg_ett_window.sql`](../dbt/headway/models/marts/agg_ett_window.sql), [`agg_ett_daily.sql`](../dbt/headway/models/marts/agg_ett_daily.sql), [`agg_ett_band_window.sql`](../dbt/headway/models/marts/agg_ett_band_window.sql)
- **Grain:** line x window; line x direction x service date x time band x day type x service disruption (daily); line x direction x time band x window (bands).
- **Population:** trips whose two stops are both reconstructed in the same run with high or medium confidence; denominator of the statistic, `n_trips`.
- **Exclusions:** trips observed on part of the line only, ADDED trips, data outage hours (hour of the second stop), trips outside the bands (`n_outside_bands`), implausible trips.
- **Coverage rule:** measured trips over scheduled trips of the band in non-outage hours. A band with scheduled trips and none measured keeps a row with `n_trips` 0 and coverage 0. Withheld under 50 %.
- **Window:** `last_24h`, `last_7d`.
- **Version:** history family `ett` v4.
- **Limitations:** not the MBTA's excess trip time (no fare data, no rider weighting); only trips seen at both stops are counted, which favours well-observed trips.

### Countdown accuracy

- **Covers:** `countdown`
- **Tables:** `agg_countdown_accuracy_window`, `agg_countdown_accuracy_daily`
- **Formula:** the countdown at a snapshot is `predicted_arrival_ts - collected_at`, bucketed at 1, 3, 5 and 10 minutes (within 30 s of the centre); `pct_within_60s = n_within_60s / n` (`pct_within_120s` likewise).
- **SQL:** [`agg_countdown_accuracy_window.sql`](../dbt/headway/models/marts/agg_countdown_accuracy_window.sql), [`agg_countdown_accuracy_daily.sql`](../dbt/headway/models/marts/agg_countdown_accuracy_daily.sql), [`fct_countdown_outcomes.sql`](../dbt/headway/models/marts/fct_countdown_outcomes.sql)
- **Grain:** line x station x countdown x window; line x station x service date x countdown.
- **Population:** one snapshot per trip stop per bucket (the one closest to the centre) from a non-duplicate, schedule-matched capture; outcomes `arrived` (hit or miss by the error) and `non_arrival` (a confirmed miss: SKIPPED, or the vehicle was seen on another trip without reaching the stop). `n` is arrived plus non-arrivals.
- **Exclusions:** `unknown` outcomes (counted in `n_unknown`, not in the share), ADDED trips, duplicate captures, data outage hours (hour of the predicted arrival). Disruption hours kept (`n_disruption`).
- **Coverage rule:** counted countdowns over the scheduled trip stops of the station in the window or day, outage hours excluded, placed by the scheduled hour. Withheld under 50 %.
- **Window:** `last_24h`, `last_7d`.
- **Version:** history family `countdown_accuracy` v4 (v4 placed the numerator by the scheduled hour).
- **Limitations:** about MBTA's published predictions, not any app or sign; a cancelled trip with no stop updates is `unknown`, not a miss.

### Segment health

- **Covers:** `segment`
- **Tables:** `agg_headway_segment_window`
- **Formula:** headway adherence (the bands of "Headway adherence") per segment, two neighbouring stops of a scheduled trip in one direction; `health` is `even` at `pct_within_band` of 80 or more, `some_bunching` at 60 or more, else `bunched_gaps`.
- **SQL:** [`agg_headway_segment_window.sql`](../dbt/headway/models/marts/agg_headway_segment_window.sql)
- **Grain:** line x direction x from stop x to stop x window.
- **Population:** the valid headways measured at the to stop of the segment; a trip's first stop has no segment.
- **Exclusions:** data outage hours; disrupted segments (a line-scope alert names either station) are kept and flagged `disrupted`.
- **Coverage rule:** valid headways over scheduled headways of the segment in non-outage hours. The shares and `health` are withheld under 50 %.
- **Window:** `last_24h`, `last_7d`.
- **Version:** none (recomputed each run from `fct_headways` v3).
- **Limitations:** per stop pair, so noisier than the line figure; the health thresholds are fixed, not tuned.

### Trip-time budget

- **Covers:** `trip_budget`
- **Tables:** `agg_trip_time_budget`
- **Formula:** travel time = arrival at the to station minus arrival at the from station of the same trip and run; `median_s`, `p95_s` and the buffer time index `(p95 - median) / median`.
- **SQL:** [`agg_trip_time_budget.sql`](../dbt/headway/models/marts/agg_trip_time_budget.sql)
- **Grain:** line x direction x from station x to station x time band x window.
- **Population:** trips with high or medium arrivals at both stations, the to stop after the from stop; stations, not platforms.
- **Exclusions:** data outage hours at either end hour; travel times of zero or less and over 3 hours (`n_implausible`); disruptions kept (`n_disruption`).
- **Coverage rule:** measured trips over scheduled trips serving both stations in non-outage hours. The statistics are withheld under 50 % coverage **or** under 20 trips (`MIN_BUDGET_TRIPS`).
- **Window:** `last_24h`, `last_7d` (hour of the from arrival).
- **Version:** none (recomputed each run from the reconstructed arrivals, facts v3); the median is rounded like the p95 (`c71c50d`).
- **Limitations:** a trip that skips a station is not measured for pairs with it; the median of a few trips is noisy long before 20.

### Slow segments

- **Covers:** `slow_segment`
- **Tables:** `agg_slow_segments`, `agg_slow_zone_comparison`
- **Formula:** `observed_s` (median travel time of the window's trips) against `normal_s` (median of the same segment and band over `last_7d`); `flagged` when `n_trips >= 15`, `observed_s` is at least 20 % and 30 s above normal, and at least 60 % of trips are individually 30 s or more above normal; severity minor under 60 s, moderate to 120 s, severe above.
- **SQL:** [`agg_slow_segments.sql`](../dbt/headway/models/marts/agg_slow_segments.sql), [`agg_slow_zone_comparison.sql`](../dbt/headway/models/marts/agg_slow_zone_comparison.sql)
- **Grain:** line x direction x from stop x to stop x time band x window.
- **Population:** trips with high or medium arrivals at both stops, travel time 10 s to 1 hour.
- **Exclusions:** data outage hours; disruption trips kept (`n_disruption`); a band under 50 % coverage is not counted as flagged.
- **Coverage rule:** measured trips over scheduled trips of the segment in non-outage hours; `observed_s`, the excess and `flagged` are withheld under 50 % coverage or 15 trips.
- **Window:** `last_24h`; `last_7d` observes the latest 3 service days against the 7-day normal.
- **Version:** none (recomputed each run). The official list is a hand-captured snapshot (`official_speed_restrictions` seed), not a feed.
- **Limitations:** an observed signal, not the MBTA's list and not a cause; a slow zone older than the 7-day baseline is part of normal.

### Elevator and escalator outages

- **Covers:** `outage_hours`
- **Tables:** `agg_accessibility_outages`
- **Formula:** `outage_hours` = hours of the window covered by an announced outage at the station (one interval per alert and station, overlapping alerts merged); `currently_out` from the latest alerts capture.
- **SQL:** [`agg_accessibility_outages.sql`](../dbt/headway/models/marts/agg_accessibility_outages.sql), [`int_accessibility_outages.sql`](../dbt/headway/models/intermediate/int_accessibility_outages.sql)
- **Grain:** station x window.
- **Population:** `ACCESSIBILITY_ISSUE` service alerts at a station of the scheduled subway network (a stop with no station is left out); every station has a row, so "none announced" is a row.
- **Exclusions:** hours that are data outages are not counted.
- **Coverage rule:** window hours with data that are not data outages over all hours of the window (24 or 168); the station figures are withheld under 50 %. `currently_out` and the text describe the latest capture.
- **Window:** `last_24h`, `last_7d`.
- **Version:** none (recomputed each run).
- **Limitations:** what the MBTA announced, not the equipment's real state; "none announced" is not "all working".

### Capture and pipeline checks

- **Covers:** `capture`, `checks`
- **Tables:** `agg_capture_heartbeat_hourly`, `agg_quality_checks_hourly`, `agg_pipeline_health`
- **Formula:** captures = `1 - missed_runs / expected_runs` over the last 24 hourly heartbeat rows; checks = the number of distinct data-quality checks whose worst status over the window is `fail` or `warn`.
- **SQL:** [`agg_capture_heartbeat_hourly.sql`](../dbt/headway/models/marts/agg_capture_heartbeat_hourly.sql), [`agg_quality_checks_hourly.sql`](../dbt/headway/models/marts/agg_quality_checks_hourly.sql), [`agg_pipeline_health.sql`](../dbt/headway/models/marts/agg_pipeline_health.sql)
- **Grain:** service date x hour (heartbeat); service date x hour x check (checks); one row per ingest run (health).
- **Population:** Headway's own capture runs and checks, not train observations; hours with no service, no data or no baseline are not evaluated.
- **Exclusions:** `no_service`, `no_data` and `no_baseline` hours.
- **Coverage rule:** not applicable (these are not measurements of the service).
- **Window:** the last 24 hours; the heartbeat and the health table keep 30 days.
- **Version:** none.
- **Limitations:** `feed_gap_min` is not a clean outage signal (it counts minutes without a fresh poll and was already 22 minutes in a normal hour).

### Service level objectives

- **Covers:** `slo`
- **Tables:** `agg_slo_daily`, `agg_slo_rollup`
- **Formula:** `actual_pct = 100 * good_events / total_events` per objective and service date: capture completeness (minutes with poll 0 of all three feeds ok, target 99 %), gold freshness (hours whose newest export was at most 90 minutes old, 99 %), transform success (hourly slots with a successful scheduled run, 99 %), arrival coverage (scheduled subway trip stops with a high or medium arrival, 80 %).
- **SQL:** [`agg_slo_daily.sql`](../dbt/headway/models/marts/agg_slo_daily.sql), [`agg_slo_rollup.sql`](../dbt/headway/models/marts/agg_slo_rollup.sql)
- **Grain:** objective x service date (daily); objective x window (rollup, `last_7d`, `last_30d`).
- **Population:** minutes, hours or trip stops of the service day from the first recorded event to the end of the measurement (`slo_as_of`: now minus 30 minutes).
- **Exclusions:** hours before the first recorded export or run (freshness, success); arrival coverage under a service disruption is reported separately and does not count toward the objective.
- **Coverage rule:** not applicable (the objectives are the measure).
- **Window:** one service day; 7 and 30 service days (`days_covered` says how many exist).
- **Version:** history family `slo` v4 (it moves with the arrival times it reads, `ARRIVAL_TIMES_VERSION`).
- **Limitations:** model outputs about the pipeline, not promises about the MBTA; a day in progress is partial.

### Incidents

- **Covers:** `incidents`
- **Tables:** `agg_incidents`, `agg_alert_matching_daily`
- **Formula:** an hour breaches when, in a non-outage hour, the median actual deviation is at least 180 s above the same line, direction, day type and hour baseline, or the headway gap share is at least 30 %, or the skipped share is at least 20 %, or a line-scope disrupting alert is active; an incident opens at 2 or more consecutive breach hours and closes after one hour without.
- **SQL:** [`agg_incidents.sql`](../dbt/headway/models/marts/agg_incidents.sql), [`fct_incidents.sql`](../dbt/headway/models/marts/fct_incidents.sql), [`int_incident_hours.sql`](../dbt/headway/models/intermediate/int_incident_hours.sql)
- **Grain:** line x direction x incident start; line x service date (matching).
- **Population:** evaluated hours of a line and direction; the baseline rule needs 14 earlier service days of that day type at that hour and is off until then.
- **Exclusions:** data outage hours are never evaluated (they cannot open an incident and end a run); disruption alerts are one of the rules, not an exclusion.
- **Coverage rule:** an incident's coverage is the lowest arrival coverage of its hours; the summary and the values of any hour under 50 % are withheld.
- **Window:** the build window plus closed history days for the baseline.
- **Version:** none; the evidence document has a hash (`evidence_hash`) and a summary is written once per version.
- **Limitations:** fixed thresholds, not tuned; an incident is a rule result, not a verdict; summaries are text from the evidence only.

### Forecast

- **Covers:** `forecast`
- **Tables:** `agg_forecast_next_hour`, `agg_forecast_gate_status`, `agg_forecast_backtest`
- **Formula:** the mean delay in seconds over the trip stops of each 15 minute slot, for horizons 15, 30 and 60 minutes, per method (the model only where a line is past the training gate; the baselines `persistence`, `daytype_hour`, `rolling_median_60m`; the MBTA reference); the backtest reports MAE(model) minus MAE(best baseline) with a 95 % cluster-bootstrap interval.
- **SQL:** [`agg_forecast_next_hour.sql`](../dbt/headway/models/marts/agg_forecast_next_hour.sql), [`agg_forecast_gate_status.sql`](../dbt/headway/models/marts/agg_forecast_gate_status.sql), [`agg_forecast_backtest.sql`](../dbt/headway/models/marts/agg_forecast_backtest.sql)
- **Grain:** line x direction x stop x prediction time x horizon (next hour); line (gate status).
- **Population:** trip stops scheduled in `[t + horizon, t + horizon + 15 min)`; the training gate: per line at least 21 service days with arrival coverage of 70 % or more, at least 3 of them Saturdays or Sundays.
- **Exclusions:** a line under the gate has no model row (`baselines_only`); the best baseline is never the MBTA reference.
- **Coverage rule:** `n_<method> / n_trips`; withheld under 50 %.
- **Window:** the next hour; backtest folds of one week.
- **Version:** none for the table; the model has its own registry version (`models/forecast/v<N>`), and the examples are persisted as `forecast_examples` v1.
- **Limitations:** errors are against reconstructed arrivals, so they include that error; experimental: running in production since 30 Nov as baselines only, with no model and no line past the gate ([STATUS](STATUS.md)).
