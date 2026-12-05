# Plan: Sunday 6 Dec transform batch (b to e, and the strict ADDED join shipped dark)

Written the evening of 4 Dec 2026 (ET), **a plan, nothing in it is built or deployed**. Nothing here runs before the Release 3 soak
ends (Sun 6 Dec about 18:00Z): no dbt, transform or API deploy until then. The deploy follows
[DEPLOY](DEPLOY.md) ("Order, in one list"): a rehearsal on a read-only production copy first, one image, then the
backfills, watching the next scheduled run.

**Approved scope.** (b) arrival coverage two ways, with a **history bump to version 5 for the SLO family only**;
(c) the alarm metric excludes disrupted line-hours; (d) the feed-version-aware release gate; (e) the segment
`disrupted` flag. (a), the strict ADDED join, ships **dark**: a separate table nothing reads, promoted to version 6
only for a line that passes the blind validation ([ADDED_JOIN_RULE](ADDED_JOIN_RULE.md), frozen in `bfbe213` before
any 4 to 11 Dec LAMP file was downloaded). Facts stay as they are (`FACT_VERSIONS` unchanged) and so does every
history family except `slo`.

## Done before Sunday (docs and guards only)

- The 617d83b first-run result is in [STATUS](STATUS.md) and the 4 Dec would-block is in
  [INCIDENTS](INCIDENTS.md#release-gate-flagged-route_shapes-after-a-new-gtfs-feed-4-dec).
- The (a) rule and the seeded sampling and verdict scripts are frozen (`bfbe213`).
- `tests/unit/test_forecast_isolation.py` fails if the batch touches what the forecast reads (below).

## Does the batch change the forecast examples or the Dec 12 gate days? No, and a test now says so

The forecast examples (`fct_forecast_examples`, `agg_forecast_next_hour`, the closed-day objects in
`forecast_state`) and the first gate evaluation (on or after 12 Dec; `int_forecast_gate_days` counts qualifying
days in `agg_actual_deviation_daily`, family `actual_deviation`) depend on a closure of **56 dbt models** (refs and
the macros they call, found from the models themselves). Against that closure:

| Piece of the batch | Touches | In the forecast's closure? |
| --- | --- | --- |
| (b) operated coverage | `agg_slo_daily`, `agg_slo_rollup`, new `int_cancelled_trips` (reads `fct_stop_predictions`, changes nothing it reads), `slo_targets.csv` | **No** (`fct_stop_predictions` is in it and stays as it is) |
| (c) alarm metric | `dbt/headway_transform/emf.py` (reads `int_disrupted_line_hours`, `int_hour_flags`, which stay as they are) | Not dbt |
| (d) gate | `validate.py`, the `manifest.json` written by `export_gold`, ADR-028 | Not a model of it |
| (e) `disrupted` flag | `agg_headway_segment_window`; `agg_service_disruptions` reads it | **No** (both are leaves; `int_alert_scopes` is in the closure and is only read) |
| (a) dark table | new `int_added_trip_matches`, state-only `fct_added_trip_matches`; nothing refs them | No |
| History | `slo` 4 to 5 only; `actual_deviation` stays 4; `FACT_VERSIONS` unchanged | The gate days read `actual_deviation`, unchanged |

What enforces it (`tests/unit/test_forecast_isolation.py`, runs in `make prepush`):

1. the closure holds none of `agg_slo_daily`, `agg_slo_rollup`, `agg_headway_segment_window`,
   `agg_service_disruptions`, `int_cancelled_trips`, `int_added_trip_matches`, `fct_added_trip_matches`;
2. `METRIC_VERSIONS["actual_deviation"]` is 4 and `FACT_VERSIONS` is the current four;
3. no file of the closure (models, the macros they call, their seeds) differs from `bfbe213`, working tree
   included. Shown to fail on a one-line edit to `int_disrupted_line_hours.sql`. Delete check 3 after the first gate
   evaluation (14 Dec).

And in the rehearsal (below): `fct_forecast_examples`, `agg_forecast_next_hour`, `agg_forecast_gate` and the
gate-day counts per line, built on the same copy by the HEAD image and the batch image, must be **identical**
(row for row), the same comparison DEPLOY uses for a per-day and a full build. If they are not, the batch does not
ship.

## (b) Arrival coverage two ways, and the SLO history bump to 5

- **What.** `agg_slo_daily` gets one more `slo_name`, `arrival_coverage_operated`: scheduled subway trip stops in
  hours without a data outage and without an active disruption on the line (as `arrival_coverage`), **minus the
  stops of trips cancelled in the feed**, over the same numerator. `arrival_coverage` (against the schedule) stays
  the objective, unchanged. `capture_completeness` already exists and is reported beside them.
  "Cancelled in the feed" is the rule-v1 condition 1: every stop of the trip SKIPPED in the latest snapshot
  (`int_cancelled_trips`, from `fct_stop_predictions`).
- **No target at first.** `slo_targets.csv` gets no row for it; `agg_slo_daily` and `agg_slo_rollup` carry a null
  `target_pct`, null `met` and null `error_budget_used`, `counts_toward_slo` false. The pipeline page shows it
  with "No target yet" in the target column and out of the "met" count.
- **Files.** `dbt/headway/models/marts/agg_slo_daily.sql`, `agg_slo_rollup.sql`, new
  `intermediate/int_cancelled_trips.sql`, `_aggregates.yml`, `_unit_tests*.yml`; `history.py` (a separate
  `SLO_VERSION = 5`, the `slo` family only); `docs/SLO.md`, `METRICS.md`; API: `queries.py`, `schemas.py` (a
  nullable `target_pct`), `export_openapi`, `web/src/lib/api-types.ts` and `types.ts`; web: `sloTitle` and the
  pipeline page; `scripts/slo_report.py` (order and the null target).
- **Tests.** dbt unit tests: a fully SKIPPED trip is out of the operated denominator and in the scheduled one; a
  partly skipped trip stays in both; a data-outage hour and a disrupted line-hour stay out of both; a null
  target gives null `met`. `tests/unit/test_history_lineage.py`: the shared-version assertion keeps its list for
  the other families and names `slo` as the one family with its own version (the test's comment says why);
  `test_forecast_isolation.py`; `web/test` for the null target and the new row title; `test_api.py`,
  `test_slo_report.py`; the contract and OpenAPI checks.
- **Closed days.** The SLO family moves to 5: `rebuild_history` with `metric_version: 5` writes **only
  `agg_slo_daily`** (`history.versions_for`) for 22 Nov to 5 Dec, which is **14 days, exactly the `MAX_REBUILD_DAYS`
  cap**, in one call. Version 4 objects stay and are no longer read. Values of `arrival_coverage`,
  `capture_completeness`, `gold_freshness` and `transform_success` must equal version 4 for every closed day (a
  rehearsal check); only the new row is new.
- **Risks.** (1) After the deploy and before `rebuild_history`, `agg_slo_daily` falls back to what the run
  computes over its lookback (`history_union`), and a scheduled run writes the day that closes as version 5; a run
  in that gap can publish a rollup over fewer days. Run `rebuild_history` right after the first run on the new
  image. (2) A wrong version 5 object cannot be undone by rollback (conditional puts; an admin delete and a
  re-run), so the rehearsal compares the rebuilt days with version 4 first. (3) Operated coverage reads the
  `SKIPPED` of the latest snapshot: a trip cancelled after the hour it was scheduled in is counted as cancelled in
  that hour too; the rehearsal lists how many trips change class by the snapshot used.

## (c) The alarm metric excludes disrupted line-hours

- **What.** `ArrivalCoveragePct` (`emf.arrival_coverage_pct`) divides usable arrivals by all scheduled stop times of
  the last complete local hour. It becomes the SLO's measure for that hour: only (line, hour) pairs that are not in
  `int_disrupted_line_hours` and not a data outage (`int_hour_flags`), in both counts. If nothing is left
  (every line disrupted), it returns None and the alarm keeps its state (`treat_missing_data = missing`).
- **Files.** `dbt/headway_transform/emf.py`; `docs/RUNBOOK.md` (the alarm's entry: what is excluded and that a
  long disruption on every line leaves it quiet); `infra/main/alerts.tf` description only (no resource change).
- **Tests.** `tests/unit/test_transform_emf.py`: the 3 Dec Blue and Orange shape (a disrupted line-hour leaves the
  ratio), an outage hour, all lines disrupted (None), no disruption (equal to today's figure).
- **Closed days.** None. **Risk.** The metric reads two dbt tables the hourly run already builds; a missing one is
  caught and returns None, as for any emitted metric. The alarm would not have fired on a real disruption of one
  line; it still fires on a data fault.

## (d) The feed-version-aware release gate

- **What.** The gate's row-count bands for `dim_route`, `dim_stop` and `route_shapes` (0.9 to 1.1) fired on the
  4 Dec feed change. `manifest.json` gains `feed_version` (the feed version of the newest service date in the
  export, from `int_feed_version_by_service_date`). With the same `feed_version` in the previous manifest the
  three bands stay ±10 %. When it changed: no ratio on those three; instead content checks (all 8 lines in
  `dim_route`; every line has stops and shapes; no null or duplicate grain; every stop the timetable uses exists),
  and a **passing** `feed_version_changed` check that names the two versions, so the release records why the
  counts moved. A manifest without `feed_version` (the first one after the deploy) counts as unchanged.
- **Files.** `dbt/headway/macros/export_gold.sql`, `dbt/headway_transform/validate.py`,
  `tests/unit/test_release_gate.py`, `tests/unit/test_export_gold.py`, `docs/ARCHITECTURE_DECISIONS.md` (ADR-028),
  `docs/DATA_QUALITY.md` (the check table), `docs/RUNBOOK.md`.
- **Tests.** The 4 Dec case (20,705 rows against 16,737, feed changed) passes with `feed_version_changed` in the
  list; the same counts with an unchanged feed fail; a changed feed with a line missing from `dim_route` fails; a
  manifest without the key behaves as unchanged.
- **Closed days.** None. **Risks.** The new check never fails by itself (it is the note). Content checks on a
  changed feed are new failures that report mode only records; enforce mode is not switched on (STATUS).

## (e) The segment `disrupted` flag

- **Cause (measured on the 4 Dec export, `release b3add1c6`).** `disrupted` is true when a segment has a scheduled
  headway in an hour in which a line-scope alert covered one of its stations. The alert's stretch list
  (`agg_service_disruptions`) matches stations with no regard to the timetable. Green B's interior segments have 40 to
  43 scheduled headways in the 24 h window against 143 elsewhere: the evening before the alert, since the new
  feed schedules no trains on the closed stretch. The only flagged segment on B is Babcock Street to Packard's
  Corner (143 scheduled), on D the two ends, on E the Science Park end; Red, where trains stay scheduled during
  the shuttle, flags all 14. So the flag marks only what the timetable still schedules.
- **Fix.** Derive `disrupted` from the alert's stations across the window's hours, not from scheduled rows, and build
  each window's result from the segment skeleton (`segments`) left-joined to the scheduled and observed rows, so
  a segment with no scheduled headway in the window is still a row, flagged, with no shares.
- **Files.** `dbt/headway/models/marts/agg_headway_segment_window.sql`, `_aggregates.yml`,
  `_unit_tests_phase45.yml`; docs METRICS; `web/test/home-disruption.test.tsx` (the 4 Dec shape now arrives from
  the flag as well as from the alert list).
- **Tests.** dbt unit tests: an alert over a stretch with no scheduled headway flags every segment of the stretch;
  an alert in an outage hour does not; a segment with no scheduled headway in the window is kept with null shares.
  `test_api.py` and the contract tests for the segment rows.
- **Closed days.** None: window tables are recomputed every run and are not history.
- **Spacing and disrupted stretches.** `agg_headway_window` and the segment window **keep** headways of
  disrupted hours in their shares and count them in `n_disruption` (documented; only the SLO separates disrupted
  hours). Where the timetable is scheduled and service was cancelled or shuttled, those headways read as gaps or
  bunching and are counted; where the timetable has no service (Green on 4 Dec) there is no headway to count. This
  batch changes the flag only. Whether disrupted hours should leave the shares changes the `headway_adherence`
  history family and is a separate decision.

## (a) The strict ADDED join, dark

- **What.** `int_added_trip_matches` applies rule v1 ([ADDED_JOIN_RULE](ADDED_JOIN_RULE.md)) and a state-only table
  `fct_added_trip_matches` is written once per closed day (the pattern of `facts_state`: a conditional put, never
  rewritten) from 6 Dec on; for the days since 4 Dec it is built from a read-only production copy so the sampling can
  start. It is not in public gold, not in the API, not read by any model, aggregate, test or alarm (the isolation
  test names it). No `match_basis` label, no change to `int_vehicle_stop_events`, `fct_reconstructed_arrivals` or any
  version.
- **Files.** `intermediate/int_added_trip_matches.sql`, a small writer beside `facts_state.py`, the match-table unit
  tests (one per condition: a partly skipped trip, a trip with an own-id position, a start one second off, two
  `ADDED` candidates, two scheduled candidates), `docs/METRICS.md` (a "not yet in any metric" note), ADR-029.
- **Closed days.** None changed; the table only adds objects.
- **Promotion (version 6).** Only for a line that passes ([ADDED_JOIN_RULE](ADDED_JOIN_RULE.md)): 100 reviewed
  matches and 98 % correct, sampling into later days until Orange and Blue reach 100. A promoted line gets a
  `match_basis = 'time'` label, facts and history version 6 for the families that read arrivals, a rehearsal and an
  ADR, as for any bump; a line that is pending or failed is not in it. That is a separate change, after the verdict
  (about 13 Dec at the earliest).
- **Risk.** A match table that is wrong costs nothing until promoted; the bar is what protects the metrics.

## Order (after 6 Dec about 18:00Z)

1. Merge the code; `make prepush` with `set -o pipefail`, the real exit code recorded.
2. Rehearse on a fresh read-only copy of production under `docker --memory=3008m` (DEPLOY, "Order, in one list", step 1),
   with the HEAD image and the batch image on the same copy: the first run after the bump, the version 5 rebuild
   of the 14 closed days, the next scheduled run, a per-day and a full build equal. Checks that decide: the
   forecast comparison above; version 5 equal to version 4 for the four objectives on every closed day; the new
   row's counts against a hand query; the gate on the 4 Dec feed change; the alarm metric on the 3 Dec hour; the
   segment flags for Green B, C, D, E and Red against `/disruptions`; runs under 330 s and memory under 85 %.
3. `make deploy` from the commit; read `transform_image_uri` before and after.
4. Watch the first scheduled run: `tests_failed` 0, `duration_ms`, `TransformMemoryUsedPct`, `release_would_block`.
5. **Straight after**, `rebuild_history` for 22 Nov to 5 Dec with `metric_version: 5` (one call); check the
   `history_written` list (only `agg_slo_daily`, 14 dates) and the next :20 run.
6. `make slo-report`, commit `docs/SLO_REPORT.md`.
7. API and site (the SLO row, the nullable target) after the data is verified; each web change goes through the
   `redesign` preview and a go-live check.
8. If any run times out or a test fails: roll the function back to the previous image first, diagnose afterwards
   (DEPLOY, Rollback). Version 5 objects already written stay (and are not read again after a rollback).
