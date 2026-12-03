# Measurements

Measured numbers with the date and method. "Pending" means the figure cannot be measured yet; it
is filled in when it can. Nothing here is an estimate unless it says so.

## Transform runtime

| Measure | Before | After | Date | Method |
| --- | --- | --- | --- | --- |
| Transform Lambda, end to end | timed out at the 600 s limit | 54 s | 2026-11-23 | One manual invocation of `headway-transform` in Lambda (900 s timeout, `step_ms` in the summary log line), after curated manifests, table-materialized staging and the run lock. Gold exported and MotherDuck published. |
| Transform, local benchmark | 348 s | 7.6 s | 2026-11-23 | `scripts/bench_transform.py --days 1 --backfill`: one day of replicated ingest manifests behind a local S3-compatible server with per-request latency. Before: one raw JSON object read per manifest. After: curated Parquet. |
| S3 requests in that benchmark | 116,845 | 143 | 2026-11-23 | Same run, counted by the S3 look-alike server. |
| Static GTFS load (`headway-static`) | over 300 s | 2.5 s | 2026-11-23 | Invocation of the static Lambda. Before: whole-feed row-wise parse. After: streamed with pyarrow and filtered to subway scope first. |

Per step of the 54 s Lambda run (2026-11-23, `step_ms`):

| Step | Seconds |
| --- | --- |
| `s3_load` | 23 |
| `dbt_build` | 15 |
| `dbt_test` | 10 |
| `export_gold` | 2 |
| `publish` (MotherDuck) | 3 |
| `cost` | 0.5 (failed that run, see INCIDENTS.md) |

### Transform run on 2026-11-24 (16:20 UTC slot)

| Step | 23 Nov | 24 Nov |
| --- | --- | --- |
| Total | 46 s | 137 s |
| `s3_load` | | 47 s |
| `dbt_build` | | 43 s |
| `dbt_test` | | 31 s |
| `export_gold` | | 3 s |
| `publish` | | 3 s |

The 23 Nov total is the manual run's; the 24 Nov run is the scheduled one with the 300 s
incremental trigger in effect, so the run covers more data per slot. Both are far below the 900 s
timeout.

## Transform duration with closed-day facts

### Production run of 2026-11-26 (watch item)

The first transform run with Release 2 on, in Lambda (900 s limit), on 1-minute vehicle data:

| Step | Seconds |
| --- | --- |
| `s3_load` | 109 |
| `dbt_build` | 230 |
| `dbt_test` | 69 |
| Total | 453 |

four-poll vehicle sampling had just started, so vehicle rows grow about 4x as the 7-day window
fills. See [INCIDENTS](INCIDENTS.md#transform-duration-at-half-the-lambda-limit-caught-by-monitoring).

### Production runs after the incremental closed-day facts (2026-11-26 20:00 UTC to 2026-11-27 20:25 UTC)

Read-only from the CloudWatch log group `/aws/lambda/headway-transform` (the JSON summary line of
every run that logged `duration_ms`, 26 runs). Before: 453 s on 26 Nov (above), with Release 2 on
and every window day recomputed on each run. After the incremental deploy: facts of closed days are
loaded from `state/facts/` and only the open days are computed.

| Measure | Value |
| --- | --- |
| Duration, 25 of 26 runs | 161 s to 276 s (median of all 26 runs 244 s) |
| Duration, first runs after the deploy | 178 s (2026-11-26 20:19 UTC) and 172 s (20:23 UTC), against 453 s before |
| Duration, slowest run | 402 s (2026-11-27 03:27 UTC): the run also wrote `fct_headways` for 20 to 25 Nov (`dbt_build` 277 s). Cause: the fix for reused trip ids (one headway per trip stop, c71c50d, deployed from 324934d) bumped the `fct_headways` closed-day version to 2, so every persisted closed day was recomputed once; later runs load them from state |
| Memory used (`memory_used_pct`) | 61.8 % to 65.4 % of 3008 MB |
| Days computed per run | 2 or 3 (the open days); 9 in the 402 s run; the other closed days are loaded from state |
| Failed Lambda runs | none: every run logged `dbt_status` `success` or `tests_failed` |
| Runs with a failing dbt test | 6 of 26 (2026-11-27 04:23, 10:25, 11:25, 12:24, 13:25 and 14:25 UTC), always `data_invariants_r2` (a seventh failed at 21:24 UTC, 2 rows), which alarmed each time (`headway-data-tests-failed` went to ALARM at 04:24, 10:25 and 21:25 UTC; the alarm stays in ALARM across consecutive failing runs, so it notified once per streak). Cause: `agg_countdown_accuracy_window` coverage above 100 % on Blue, last_24h (Beachmont 284 countdowns over 283 scheduled trip stops): the coverage numerator was placed by predicted-arrival hour and the denominator by scheduled hour. Seen directly in the 21:24 run's published gold (the row counts as two violations: share above 100 and coverage over its own denominator); the earlier runs' rows were overwritten by later exports and are attributed by the same mechanism, not re-derived. The 26 Nov deploy (Lambda last modified 02:25 UTC) did not stop them; fixed in the repository (4825cc5), live after the next deploy. See [DATA_QUALITY](DATA_QUALITY.md#bugs-these-tests-found-on-production-data) |

All runs are far below the 900 s limit and the 600 s alarm. Runs grow during the day as the open day
accumulates four-poll vehicle data (for example 161 s at 04:23 UTC to 276 s at 06:25 UTC, and 197 s
at 12:24 UTC to 275 s at 17:25 UTC after the day closed and dropped out of the computed set), so
the figure to read is the range, not one run. The 453 s run and these ones are different loads (1-minute data
against the start of four-poll data), so this is not a like-for-like speed-up: it shows production
staying at 161 to 276 s with four-poll data and the window full, where the full recompute of the
earlier run was already at 453 s. The like-for-like comparison is the local one below (182.8 s
full rebuild, 102.4 s incremental steady state).

### Where `s3_load` goes (read-only, production bucket, 2026-11-26)

The window (`dt` from 7 days back to tomorrow, plus static GTFS) as the staging models read it:

| Measure | Value | Method |
| --- | --- | --- |
| Objects in the window | 786 (trip_updates 186, vehicle_positions 189, alerts 189, manifests 174, quarantine 20, static 28) | `list_objects_v2` per table and day, 45 calls in 2.3 s |
| Size | 73 MB (trip_updates 55 MB) | Same listing |
| One GET, serial | median 103 ms, p90 129 ms (from a laptop; in-region is lower) | 30 GETs one after the other |
| 60 GETs, 16 at a time | 0.63 s (6.1 s serial) | A thread pool of 16 |

DuckDB reads through httpfs on one thread, with a footer read and range reads for each object, so
its S3 time is the number of requests times their latency, one after the other. The transform now
fetches the window with one GET per object, 16 at a time, before the load (`curated_cache.py`).
Locally against moto (no latency) the 1,278 objects of the synthetic window (182 MB) take 1.6 s and
`s3_load` stays at 32 s: that part is CPU, mostly `stg_trip_updates` (a window function over 17 M
rows, 25 s). The production gain of the prefetch is therefore the request latency, which this
machine cannot reproduce; the next production run reports `curated_prefetch` (objects, bytes, ms)
and `step_ms.s3_load` to measure it.

### Release 4 Phase 4.5 tables: cost of the four new models

Measured on 2026-11-26 with `scripts/measure_transform.py` on the synthetic 7-day window with 4x
vehicle data (8 service days, 357,155 scheduled stop rows), the `headway-transform` image at 3008 MB
and 1.7 CPUs, Release 2 and 3 on, `LOOKBACK_DAYS=7`, a local moto S3, two invocations in a row.
"R4 off" is the same command without `HEADWAY_ENABLE_R4`; "R4 on" adds it (9 more tables exported:
the five of Phase 4.1 plus the trip-time budget, slow segments, the slow-zone comparison and the
accessibility outages).

| | R4 off | R4 on |
| --- | --- | --- |
| Duration, first invocation | 127.7 s | 142.4 s (+14.7 s, +11%) |
| Duration, second invocation | 125.9 s | 78.0 s |
| Peak memory (process) | 80.5% / 78.4% | 79.0% / 80.3% |
| Peak anonymous memory | 2254 MB | 2346 MB |
| `dbt_build` / `dbt_test`, first | 60.8 / 20.8 s | 71.5 / 22.3 s |
| Tables exported | 31 | 40 |
| Spill (peak) | 4526 MB | 4854 MB |

The like-for-like figure is the first invocation: R4 adds about 15 s and no measurable memory. The
second invocations differ because the R4-on pair reached its incremental steady state while the
baseline pair did not on this machine; do not read 78 s against 126 s as an R4 saving. Every run is
well under the 600 s alarm (`headway-transform-duration-high`, [RUNBOOK](RUNBOOK.md#alarm-headway-transform-duration-high))
and under the 85% memory budget of ADR-024. One dbt test fails in all runs, R4 on or off
(`unique_grain_agg_pipeline_health_run_id`): duplicate run ids from the date-shifted synthetic copies,
as in the earlier runs on this dataset; the sample and the real capture pass every test.

Why the trip-time budget stays bounded. It builds the ordered station pairs of each scheduled trip
and aggregates them to the grain in one query, never materialising them per day:

| Dataset | Scheduled pairs (transient) | Measured pairs | `agg_trip_time_budget` rows | Pairs with trips |
| --- | --- | --- | --- | --- |
| Real capture, 27 h (2 service days) | 787,270 | 281,859 | 31,906 | 26,056 |
| Synthetic 7 days, 4x (8 service days) | 3,329,102 | 576,263 | 32,561 | 13,028 |

The output depends on the line network (stations squared per line, direction, band and window), not
on how many days are read: 32 k rows either way. The transient pair set grows with days (about 0.4 M
per day) and is the part to watch; if a longer window makes it a problem, restrict the pairs to a
maximum number of stops apart or stage it per closed day like the facts of ADR-024. The other new
tables: `int_segment_travel_times` 49,897 rows (real) and 291,524 (synthetic), `agg_slow_segments`
3,002 and 3,031, `agg_accessibility_outages` 250 and 248.

The `make images-smoke` r4 run (sample data, Release 2 and 4 on, 3008 MB): 19.3 s (3.7 s load, 6.6 s
build, 8.7 s tests), 20.7% of the memory limit, 572 tests passed, 9 R4 tables exported.

### Full rebuild versus incremental closed days

Measured on 2026-11-26 with `scripts/measure_transform.py`: the `headway-transform` image under
Lambda conditions (read-only root, `--memory=3008m --memory-swap=3008m`, `--cpus=1.7`, a disk-backed
`/tmp`), Release 2 and 3 on, `LOOKBACK_DAYS=7`, a local moto S3. Dataset: the synthetic 7 days
ending today (the two real complete days date-shifted, vehicle positions x4 at 15 s offsets: 3.2 M
vehicle rows, 17.3 M trip updates, 5.7 M alerts), whose last day is a full day of data (an open
day, so more work than an hour into a real day). The MotherDuck publish is not exercised.

| Step (s) | Full rebuild | Incremental, first run (empty state) | Incremental, steady state |
| --- | --- | --- | --- |
| `s3_prefetch` | 1.6 | 1.8 | 1.6 |
| `s3_load` | 32.0 | 32.3 | 33.9 |
| `dbt_build` | 111.0 | 116.0 | 37.7 |
| `dbt_test` | 27.0 | 26.2 | 25.2 |
| `facts` (write closed days) | | 9.8 | 0.0 |
| `observability` | 6.0 | 5.9 | 0.1 |
| Everything else (start-up, state, export, forecast serving, cost, publish) | 5.2 | 4.7 | 3.9 |
| **Total** | **182.8** | **196.7** | **102.4** |
| Peak memory (process) | 1994 MB (66.3%) | 1923 MB (63.9%) | 1866 MB (62.0%) |
| Spill (peak) | 5525 MB | 5567 MB | 2484 MB |

"Full rebuild" is `HEADWAY_INCREMENTAL_FACTS=false`. "Steady state" is a second invocation on the
state the first one wrote: it computed the open days (26 and 27 Nov) and read 19 to 25 Nov from
`state/facts`. Before the prefetch and the facts, the same window took 176 s at 1882 MB (62.6%) on
the same settings, so the step above that moves with this change is `dbt_build`
(`fct_stop_predictions` 66 s to 12 s, `int_vehicle_stop_events` 17 s to 3 s). Both are well
under the 300 s and 85% targets in these conditions. Peak memory moves between runs of the same
code: the previous image peaked at 2546 MB (84.6%, window ending 25 Nov, no CPU limit) and 1882 MB
(62.6%) on the window above, so the full rebuild can sit close to the 85% budget; the incremental
runs measured 1866 to 1923 MB.

What this does not show: Lambda's own speed. This machine is faster than Lambda (the watch item
estimated 5x), so the steady-state 102 s is a floor for a production run, not a forecast; what
remains in it is `stg_trip_updates` (25 s, window-wide) and dbt's own overhead per invocation
(`dbt_test` is 25 s although its tests add up to 7 s). The first production run after the deploy
and `TransformDurationSeconds` give the real figure.

Incremental equals full: `tests/unit/test_incremental_equivalence.py` builds the whole project
twice and compares every table row for row, on `samples/boston` (one service day, all four facts
read from state) and on the 27 h real capture (2026-11-22 persisted, 2026-11-23 computed): no
difference, and a deliberately emptied partition is caught. Two columns of
`agg_service_disruptions` are left out of the comparison because two full builds already differ
there (the first and last affected station follow an unordered list in `int_alert_scopes`).

## Release 2 soak: transform slots since switch-on (investigated 2026-11-28)

Read-only: the run state (`state/transform_runs/`), the `/aws/lambda/headway-transform` log group,
CloudWatch alarm history, CloudTrail and ECR push times. Window: the 51 hourly slots from 26 Nov
18:00 UTC to 28 Nov 20:00 UTC (the slots whose scheduled `:20` run came after the switch-on).

**Switch-on.** The transform Lambda was updated with `HEADWAY_ENABLE_R2=true` on 26 Nov at
17:47:54 UTC (CloudTrail `UpdateFunctionConfiguration`, 12:47:54 EST); its first Release 2 run
started at 17:49:32 UTC (slot 17:00, manual invocation, 453 s) and the ingest Lambda moved to
four polls at 17:59 UTC. The run state labels that run with slot 17:00, the hour it falls in, which
is where the 17:00 UTC seen in the state comes from. The 20:00 UTC used elsewhere in these
documents is not the switch-on: it is the start of the window after the incremental closed-day
facts deploy (`a672c9d`, 19:38 UTC), used for the duration figures above. Deploys in the window
(ECR push and Lambda code update): `843956f` 17:47 UTC (R2 on), `a672c9d` 19:38 UTC, `324934d`
27 Nov 02:25 UTC.

| Slot status | Slots | Cause |
| --- | --- | --- |
| exported, tests passed | 37 | none |
| exported, a data test failed (`tests_failed`) | 13 | `data_invariants_r2`, in the slots of 27 Nov 04, 10-14 and 21 UTC and 28 Nov 10-14 and 17 UTC. 27 Nov: the countdown coverage above 100 % (DATA_QUALITY.md). 28 Nov: the same test, the same hours of the day and the same deployed code (the fix is in the repo, not deployed), but the failing rows are not in the logs, so each is consistent with that cause rather than shown to be it; gold now has no coverage above 100 % (acceptance X4) |
| not exported (`failed`) | 1 | 26 Nov 18:00 UTC: dbt unit tests ran inside the Lambda (below). The 19:00 slot failed the same way at 19:20 and was exported by a run at 19:39 UTC, after the deploy |
| missing | 0 | 55 invocations in the log group since 17:00 UTC 26 Nov, 55 rows in the state |
| skipped (lock) | 0 | a lock skip leaves no state row; none shows as a missing slot, and the invocations equal the rows |

Three runs were not at `:20` and were started by hand: 26 Nov 17:49 (the first R2 run), 19:39
(after the deploy; it exported the 19:00 slot) and 20:16 (a second check after the deploy). There
were no rebuild runs in the window.

**Which rate the 99 % bar applies to.** [SLO.md](SLO.md) defines transform success as a
scheduled run that exported and published gold, and says a run whose dbt tests failed but which
exported gold is a good slot: tests are reported by the quality checks and the
`headway-data-tests-failed` alarm, not by this objective. The acceptance check follows that: the bar
is the gold-exported rate, and the strict rate (tests also passed) is printed beside it and is not
a pass condition. Data quality is judged separately (B12 lists the alarm and its cause; X4 reads the
coverage).

| Rate | Slots | Share |
| --- | --- | --- |
| Gold exported (the bar) | 50 of 51 | 98.0 % |
| Gold exported, counting only the `:20` run of each slot (no manual reruns) | 49 of 51 | 96.1 % |
| Strict: exported and every data test passed | 37 of 51 | 72.5 % |

Against the 99 % bar the result is a miss: one slot in 51 allows no failure. It is one deploy
window, 18:00 UTC on 26 Nov (the 19:00 slot was recovered by a rerun that the SLO counts, though
SLO.md says manual runs do not stand in for a slot, which gives the 96.1 % line); all 49
slots from 19:00 UTC on 26 Nov to 20:00 UTC on 28 Nov exported. Nothing was changed to reach the
bar. The public `agg_slo_daily` agrees: transform success 23 of 24 on 26 Nov, 24 of 24 on 27 Nov and
12 of 12 on 28 Nov.

### `headway-transform-errors`, 26 Nov 18:29 UTC

- **Alarm:** ALARM at 18:29:49 UTC, OK at 20:21:49 UTC (alarm history).
- **Invocation:** request `7a6b0878-500d-4407-a44a-e07c8485c243`, started 18:20:48, ended 18:28:01,
  432.8 s, `TransformError: dbt run-operation export_gold failed`
  (`handler.py:919`, `Table with name agg_prediction_accuracy_daily does not exist!`). The next hour's
  run, `7a6b0886-600d-4407-a44a-e07c8485c243` (19:20 UTC, 341.6 s), failed the same way; the alarm
  stayed in ALARM until the 20:20 run succeeded.
- **Root cause:** the dbt build ran the dbt unit tests in the Lambda. Unit tests check SQL
  against mocked inputs, but with Release 2 on the models also read persisted history. The first R2
  run (17:49 UTC) wrote the closed days 22-25 Nov to history at 17:56:59 UTC; from the next run
  on, three unit tests (`ett_second_to_second_last_stop_by_band`,
  `slo_gold_freshness_and_transform_success`,
  `prediction_accuracy_statistics_and_outage_exclusion`) saw those real rows beside their mocked
  ones and failed, dbt skipped `agg_ett_daily`, `agg_slo_daily`, `agg_prediction_accuracy_daily` and
  `agg_slo_rollup`, and `export_gold` found them missing. The first R2 run passed because there was no
  history yet.
- **Fix:** `728643f` excludes `resource_type:unit_test` from the Lambda's build and test steps
  (they run in CI and in `make e2e`); deployed with `a672c9d` at 19:38 UTC. No run has failed since.
  No further fix is needed; the known-cause entry is limited to 26 Nov 18:00-20:00 UTC, so a new
  `headway-transform-errors` stays unexplained until understood.
- **Not a cause:** Lambda's own `Max Memory Used` reads 2991 to 3008 MB of 3008 for every run in
  the window, successful ones included (the figure counts memory the process holds, cache
  included); the transform's `memory_used_pct`, which the alarm uses, is 62-65 %. The failed runs
  are not different on either.

### Capture completeness in the public SLO: cause and corrected figures (2026-11-28)

The SLO report published capture completeness 58.8 % on 26 Nov and 37.6 % on 27 Nov while the raw
manifests had every feed `ok` each minute and the gold showed no missed minute:
`agg_pipeline_health.vehicle_positions_status` was null for 23 to 58 of 60 minutes in most hours
since 26 Nov 18:00 UTC. Cause and fix: [DATA_QUALITY](DATA_QUALITY.md#bugs-these-tests-found-on-production-data).
In short, vehicle polls 0 and 1 share a `capture_id` when their payload is unchanged within the
second, and curation kept only the later poll, so 1,862 of 3,040 runs since 26 Nov 18:00 UTC had
no vehicle poll 0 in the curated manifests.

Measured on a **local build of a read-only copy of production** (`aws s3 sync` of `curated/`, then
of `manifests/` and `quarantine/`, 28 Nov 20:53 to 21:02 UTC; `HEADWAY_ENABLE_R2=true`, R3 and R4
off like the deployed Lambda; nothing written to AWS). "Before" builds the copy as it is in
production; "after" rebuilds the curated manifests from the raw ones with `backfill_manifests` (run
on a local copy of the bucket layout, 35,893 manifest rows, 159 hours rewritten) and uses the fixed
models.

| Measure | Before (the copy as in production) | After (fixed code, manifests rebuilt) |
| --- | --- | --- |
| Capture completeness 26 Nov | 58.82 % (847 of 1,440) | 100.00 % (1,440 of 1,440) |
| Capture completeness 27 Nov | 37.64 % (542 of 1,440) | 100.00 % (1,440 of 1,440) |
| Capture completeness 28 Nov (partial) | 51.18 % (389 of 760) | 100.00 % (783 of 783) |
| Capture completeness, 7 days | 79.03 % | 99.99 % (the one minute missed is 22 Nov) |
| Runs with a null `vehicle_positions_status` | 1,862 | 0 |
| Hours with `feed_gap_min` failing (26, 27, 28 Nov) | 13, 16, 7 | 0, 0, 0 |
| Data-outage hours; arrival coverage 26 and 27 Nov | 32; 82.83 %, 76.67 % | 32; 82.83 %, 76.67 % (unchanged) |
| Test `manifest_runs_have_poll_zero_of_every_feed` | fails on 1,862 runs | passes |

The "before" column reproduces what production published to the digit (58.82 %, 37.64 %), which is
the check that the copy is a faithful stand-in. The 28 Nov figures differ in their base because the
raw manifests read for "after" run to 21:02 UTC and the curated copy to about 20:39 UTC. Only
capture completeness and the `feed_gap_min` check change: outage hours, capture minutes and every
metric are unchanged, because the payload tables were never affected.

**Report not committed.** The corrected SLO report above is from local data. It has no gold
freshness or transform success rows (the local build has no run state) and its source is a file
path, so it differs from what production will publish; `docs/SLO_REPORT.md` is left as the
production report of 28 Nov 20:34 UTC, which still shows the wrong capture completeness. Regenerate
it from public gold after the Sunday deploy and `backfill_manifests` and `rebuild_history`
([DEPLOY](DEPLOY.md), steps A2 and 6).

## Transform memory under the account cap

Measured on 2026-11-25 on a Mac (Docker VM, arm64) with `scripts/measure_transform.py`: the
`headway-transform` image under Lambda conditions (read-only root, `--ipc=none`, unprivileged user,
`--memory=3008m --memory-swap=3008m`, a disk-backed `/tmp`), Release 2 and 3 on, `LOOKBACK_DAYS=7`,
defaults of ADR-024 (`memory_limit` 1500 MB, 1 thread, spill cap 8 GB). S3 is a local moto server;
the MotherDuck publish step is not exercised (no token locally: it fails on the missing SSM
parameter after the summary is written, so its time and memory are not in these numbers).
Peak memory is the process high-water mark (`VmHWM`) and step peaks are reset per step. The budget is
85% of 3008 MB = 2557 MB.

| Dataset | Peak memory | Spill (peak) | Duration |
| --- | --- | --- | --- |
| (a) Real curated data copied read-only from S3 (2026-11-22 to 25, 2 complete days, 4 days of files; 2.3 M trip-update rows/day) | 2052 MB (68.2%) | 831 MB | 67 s |
| (b) Synthetic 7 days: the two real complete days date-shifted, vehicle positions x4 at 15 s offsets (3.2 M vehicle rows, 17.3 M trip updates, 5.7 M alerts) | 2331 MB (77.5%) | 4853 MB | 172 s |

Per step (peak MB / spill MB / seconds), (a) then (b): `s3_load` 2052 / 455 / 12 then 2331 / 2427 /
37; `dbt_build` 2052 / 831 / 33 then 2160 / 4853 / 101; `dbt_test` 1641 / 0 / 19 then 1964 / 917 /
28; every other step (forecast serving, incident summaries, export, history, state, cost,
observability, analyst examples) at most 673 MB and under 1.2 s in both.

How the limit was chosen (dataset b unless noted; Release 2 on):

| `memory_limit`, threads | Result |
| --- | --- |
| unbounded (6 GB, 4 threads), real data | killed by the 3008 MB cgroup limit after 5 s |
| 2200 MB, 2 threads, real data (Release 1 models) | 2917 MB (97%): over the budget |
| 1500 MB, 2 threads | `Out of Memory Error` in `int_vehicle_stop_events` and `fct_stop_predictions` |
| 1800 MB, 2 threads | 2572 MB (85.5%), spill 7.0 GB of 8 GB, 156 s: no margin |
| 1500 MB, 1 thread | 2214 MB (73.6%), spill 4.8 GB, 176 s |

The process adds about 700 to 800 MB to DuckDB's limit (Python, dbt, boto3, Elementary and
allocations DuckDB does not count), so a 2200 MB limit cannot meet the 85% budget, and the heavy
models need single-threaded operators to fit in 1500 MB. The Lambda's own `Max Memory Used` can read
higher than these local figures (INCIDENTS: ingest memory underestimated): check the first deployed
run against the alarm.

Headroom: the 7-day x4 window leaves 8 points to the budget and 3 GB of spill budget. The step that
grows with the window is `dbt_build` (spill 4.8 GB). A longer window or more feeds needs the
incremental closed-day design of ADR-015.

### Lambda REPORT `Max Memory Used` after the memory fix deploy

After the deploy, the Lambda `REPORT` line shows `Max Memory Used` of 2992 to 3008 MB while
`TransformMemoryUsedPct` reads 62 to 63% and runs succeed (140 to 220 s: scheduled runs after the 25 Nov memory-fix deploy, 25 Nov; image not recorded). Both are right: the REPORT
figure includes page cache from DuckDB spilling to `/tmp` (reclaimable: the kernel drops it under
pressure instead of killing the function), whereas the metric is the process RSS high-water mark.
The alarm deliberately uses process RSS, so a REPORT near 3008 MB alone is not a sign of trouble.

## Ingest memory and duration

Source: Lambda REPORT lines of `headway-ingest` after the four-poll deploy.

| Memory | Max memory used | Duration (single-poll run) |
| --- | --- | --- |
| 128 MB | 114 MB (89 %) | 4 to 6 s |
| 256 MB | 127 to 128 MB (50 %) | 2.5 s |

The local smoke (`make ingest-smoke`) measured 60 to 70 MB for the same handler because it
excludes the Lambda runtime's overhead.

## Volume

Measured 2026-11-23 from the curated Parquet in the raw bucket (`dt=2026-11-23`, the 18 complete
UTC hours 00-17, scaled to 24 h) and the raw manifests.

| Measure | Value | Method |
| --- | --- | --- |
| Captures per day | 4,320 (1,440 runs x 3 feeds) | One run per minute, three feeds. |
| `trip_updates` rows per day | about 2.0 million | 1,499,330 rows in 18 hours x 24/18. Subway scope, after curation. |
| `vehicle_positions` rows per day | about 98,000 | 73,386 rows in 18 hours x 24/18. |
| `alerts` rows per day | about 825,000 | 618,404 rows in 18 hours x 24/18. |
| Gold rows exported | 21,892 across 8 tables (`route_shapes` 18,252; `agg_pipeline_health` 1,562) | `gold/manifest.json` `row_counts`, export of 2026-11-23T18:34:47Z. |

## Reliability of ingest

Window: 2026-11-22T16:35Z to 2026-11-23T18:36Z, from the 1,565 raw manifest objects (read-only
sync of `manifests/boston/`, 2026-11-23).

| Measure | Value | Method |
| --- | --- | --- |
| Expected runs | 1,562 | Every minute from the first to the last scheduled run. |
| Missed runs | 1 (0.06 %) | Expected minutes with no manifest. |
| Duplicate deliveries | 3 extra runs, all in the minute 2026-11-22T16:35Z (0.19 % of minutes) | Manifest objects minus distinct scheduled minutes with a manifest. Two of the four runs of that minute started 0.35 s apart and shared every `capture_id`. The other two fetched 3 s and 40 s later. |
| Delay from scheduled minute to fetch | median 17.6 s, p95 19.4 s, max 53.4 s | `vehicle_positions` `fetched_at - scheduled_at` over the same 1,565 runs. |

Since the conditional manifest write (see ARCHITECTURE_DECISIONS.md, ADR-013), duplicate
deliveries are counted by `agg_pipeline_health.duplicate_delivery_count` and the hourly
`duplicate_deliveries` check. No duplicate has occurred since that change shipped: pending.

### 72-hour window (Release 1 acceptance A2)

**Slot convention.** A window of 72.0 h has 4,320 one-minute steps and, with both end minutes
included, **4,321 slots**: `expected = (end - start) / 1 min + 1`. A slot is *seen* when
`agg_pipeline_health` in the public gold has a row with that `scheduled_at` (a run happened and
wrote its manifest). **Seen is not the same as captured**: a minute in which a feed fetch failed
still has a row. A2 and B12 therefore measure missing runs; the capture-completeness SLO
([SLO](SLO.md)) measures minutes whose poll 0 of all three feeds was `ok`.

| Measure | Value | Method |
| --- | --- | --- |
| A2, missed minutes over 72 h | 0 of 4,321 slots missing (0.00 %), PASS | `make acceptance` (`scripts/acceptance.py`, A2) run on 2026-11-27 at about 21:04 UTC and again at about 21:13 UTC, same result both times. The window is the 72 h ending at the newest minute in the table at that moment; the limit is 1 %. The exact start and end were not recorded then. |
| A2 window, recomputed | 2026-11-24 21:00Z to 2026-11-27 21:00Z (4,321 slots): 0 slots without a row, 0 minutes with a failed feed | Recomputed on 2026-11-30 from the public `agg_pipeline_health` for the window ending 21:00Z on 27 Nov; the true end was within about 4 minutes of it, which moves no slot across a gap because there is none in the table. |
| B12 window, recomputed | 2026-11-26 18:30Z to 2026-11-29 18:30Z (4,321 slots): 0 slots without a row, **15 minutes with a failed feed** | Same method, window ending about 18:30Z on 29 Nov (the sign-off was at about 13:30 local; the end is inferred). The 15 minutes are the deliberate feed-down drill of 29 Nov 16:48-17:02Z ([INCIDENTS](INCIDENTS.md#live-drills)); B12 counted them as seen and explained the alarm. The capture-completeness SLO counts them as missed. |

The window ends with the newest minute in the table, so a later run covers a later 72 h. Duplicate
deliveries do not hide a gap: a minute counts once. The earlier 26-hour window above (1 missed of
1,562) is a different, earlier measurement.

## Latency and cost

| Measure | Value | Method |
| --- | --- | --- |
| Capture to gold | pending | Needs several scheduled runs. By schedule alone (curate at :00/:15/:30/:45, transform at :20 plus about one minute) a capture is in gold between about 20 and 80 minutes after it is fetched; this is derived from the schedules, not measured. |

### Cost: measured AWS spend, and what is only an estimate

**Measured.** `gold/cost_daily.parquet` (Cost Explorer `UnblendedCost` for resources tagged
`project=headway`, divided by captures; public). Read on 2026-11-30:

| Day (UTC) | Day total | Captures | Per 1,000 captures | Note |
| --- | --- | --- | --- | --- |
| 2026-11-22 | $0.0116 | n/a | n/a | Partial day, capture began about 16:35Z |
| 2026-11-23 | $0.2144 | 4,320 | $0.0496 | One vehicle poll a minute; the day of the first manual runs and the S3-view benchmark |
| 2026-11-24 | $0.0721 | 4,320 | $0.0167 | |
| 2026-11-25 | $0.0850 | 4,320 | $0.0197 | |
| 2026-11-26 | $0.1082 | 5,399 | $0.0200 | Four vehicle polls from 17:59Z. Read as $0.1022 over 5,146 captures on 26 Nov; Cost Explorer revised it |
| 2026-11-27 | $0.1450 | 8,613 | $0.0168 | |
| 2026-11-28 | $0.1542 | 8,639 | $0.0179 | |
| 2026-11-29 | $0.1843 | 8,639 | $0.0213 | The facts v3 deadlock: three runs at the 900 s limit |

The file was read on 2026-11-30. A month's bill has not been measured: the project is nine days
old, and the free tier of Lambda hides the compute cost. Captures are counted at four vehicle polls
a minute (vehicle polls plus trip updates and alerts), so the per-capture figure is not comparable
across 26 Nov.

**Estimated, not measured** (nothing below has been checked against a bill):

| Item | Estimate | Basis and date |
| --- | --- | --- |
| AWS, four vehicle polls a minute instead of one | about $6-8 a month more | List prices in ADR-014 (23 Nov, amended 28 Nov); the ADR itself says the old duration was not measured and the figure is to be checked against the bill. Cost Explorer for 27-29 Nov ($0.145 to $0.184 a day, about $4.4 to $5.5 a month) is the only measurement near it and includes everything |
| MotherDuck | $0 expected | Free tier with a limited monthly compute budget (ADR-012); no usage figure has been read from MotherDuck |
| Vercel (site, when deployed) | $0 expected | Hobby plan assumed; nothing is deployed and no plan has been checked |
| Optional LLM (incident summaries, analyst) | $0 with no key; with one, cents a day at most | `gpt-4o-mini`, at most 50 summary calls a day and a 100 question daily budget; computed from list prices, never run with a real key |
| Budget alarm | $15 a month, alerts at $12 and $15 | Configuration (`infra/main/budget.tf`), not a cost |

## Arrival reconstruction

First pass on the 1-minute data of 2026-11-22T16:35Z to 2026-11-23T19:40Z (about 27 hours; read-only
copy of the curated vehicle positions and static tables), dbt models `int_vehicle_stop_events`
and `fct_reconstructed_arrivals`, built locally on 2026-11-23. Re-validation after four-poll sampling
ships is pending; these numbers describe 1-minute sampling. A comparison with MBTA's own times, at
scale and including the first four hours of four-poll sampling, follows below.

| Measure | Value | Method |
| --- | --- | --- |
| Hand-check, 10 trips, 30 trip stops | median absolute difference 16.0 s (mean 17.0 s, max 44 s, 25 of 30 within 30 s) | Trips of 2026-11-23: Red 2, Orange 2, Blue 2, Green-B/C/D/E 1 each. Three stops per trip (an observed one, a bracketed one, a second observed one). For each, the raw vehicle rows within 170 s of the model's arrival were printed with the straight-line distance to the stop, and an arrival was read off them by hand (approach speed from the earlier rows, time to cover the remaining distance). One reader, no second opinion. |
| Hand-check, observed stops (20) | median 18.2 s, model earlier than the read by a median of 18.2 s | The model takes the midpoint of the interval; the read sits nearer the STOPPED_AT row. All 20 reads fall inside the model's interval. |
| Hand-check, bracketed stops (10) | median 5.6 s (signed +2.2 s), 9 of 10 within 30 s | One case 36 s later than the read: a vehicle that dwelled, which distance interpolation cannot see. |
| Confidence shares, all lines | high 13.1 %, medium 78.1 %, low 4.8 %, missing 4.0 % of 37,698 trip stops | `agg_arrival_reconstruction_daily` over the 27 hours; 2,357 trip instances. Medium dominates because most observed intervals are 31-120 s wide at 1-minute sampling. |
| Trips left out | ADDED trips: 1,365 trip instances (no schedule, no shape); 13 other observed trips not in the schedule | Same table, summed over lines. |
| Monotonic violations, first pass | 102 trip stops: Green-C 78, Green-D 14, Green-B 8, Orange 2 | Both stops of each pair were set to low. Superseded by the fixes below. |

The agreement is against one person's reading of the same raw rows, not against a ground truth such
as AVL or fare gate data, which this project does not have.

### Reconstruction fixes (2026-11-23)

Same 27 hours and the same local rebuild as above, after two changes to `fct_reconstructed_arrivals`
and `int_vehicle_stop_events`: bracketed stops interpolate along a chain of known (distance, time)
points (observed midpoints and raw observations) that never goes back in time, and a vehicle whose
`current_stop_sequence` goes backwards on a trip id starts a new run (segment).

| Measure | Before | After | Method |
| --- | --- | --- | --- |
| Monotonic violations | 102 (Green-C 78, Green-D 14, Green-B 8, Orange 2) | 0 on every line | `agg_arrival_reconstruction_daily.n_monotonic_violations` summed over lines. |
| Reused trip ids | 49 vehicle-trip pairs whose stop sequence went backwards, merged into one run | 40 extra segments created (Green-E 15, Red 10, Green-D 6, Mattapan 5, Green-C 2, Green-B 1, Orange 1, Blue 0) | `n_segments_created`; the 49 vs 40 difference is runs with too few usable observations to reconstruct. |
| Trip stops | 37,698 | 37,781 | The extra segments add trip stops. |
| Confidence shares | high 13.1 %, medium 78.1 %, low 4.8 %, missing 4.0 % | high 13.1 %, medium 78.3 %, low 4.5 %, missing 4.1 % | Same table. |
| Hand-check, 30 trip stops | median 16.0 s, 25 of 30 within 30 s | unchanged: median 16.0 s, mean 17.0 s, max 44 s, 25 of 30 within 30 s | The same 30 trip stops, re-read from the rebuilt table against the same manual reads. Bracketed stops (10): median 5.6 s, signed +2.2 s, 9 of 10 within 30 s, as before. |

None of the 30 hand-check stops changed at all (checked row by row against the earlier build); the fixes change a few thousand rows
elsewhere, none of which the hand-check sampled.

### Release 2 metrics, first values (2026-11-23)

The same 27 hours, local rebuild, 1-minute sampling. Hours with a data outage are left out (2 of 29
hours here: the partial first and last hours, whose vehicle window is under 55 minutes). Values are
exact over the pooled rows except ETT and the deviation median, which average the per-day or
per-hour medians weighted by trip or arrival count. They describe 1-minute sampling and one
Sunday-to-Monday stretch; they are first values, not a benchmark.

| Line | Accuracy, median abs error 0-5 min | 10-20 min | Headways within 0.5-1.5× | ETT median (weekdays) | Arrival coverage (deviation) |
| --- | --- | --- | --- | --- | --- |
| Red | 23 s | 59 s | 67 % | +263 s | 32 % |
| Orange | 22 s | 32 s | 89 % | -41 s | 76 % |
| Blue | 23 s | 40 s | 87 % | +70 s | 85 % |
| Green-B | 23 s | 74 s | 72 % | -51 s | 74 % |
| Green-C | 23 s | 80 s | 77 % | -55 s | 76 % |
| Green-D | 21 s | 62 s | 78 % | -166 s | 76 % |
| Green-E | 23 s | 68 s | 77 % | -71 s | 77 % |
| Mattapan | 13 s | 85 s | 77 % | -76 s | 79 % |

Coverage uses one definition (see METRICS, shared rules): scheduled trip stops, headways or trips
in non-outage hours. Last 7 days, per line (accuracy is the mean over the four horizon buckets):

| Line | Accuracy | Actual deviation | ETT | Headways |
| --- | --- | --- | --- | --- |
| Red | 29 % | 32 % | 34 % | 29 % |
| Orange | 76 % | 76 % | 85 % | 75 % |
| Blue | 78 % | 85 % | 62 % | 82 % |
| Green-B | 63 % | 74 % | 64 % | 70 % |
| Green-C | 56 % | 76 % | 62 % | 72 % |
| Green-D | 69 % | 76 % | 76 % | 72 % |
| Green-E | 70 % | 77 % | 64 % | 72 % |
| Mattapan | 59 % | 79 % | 85 % | 76 % |

Red is below 50 % on every Release 2 metric, so the app withholds its values on every page; the
Red numbers in the table before this one are shown only so they are not hidden here. Accuracy is
limited by the reconstruction (about 18 s median error on observed stops), so differences under
about 20 s are not resolved. Headway pairs
dropped for a train in between or unproven order: 1,580 of 34,000 candidates (about 5 %).

The e2e sample is 59 minutes, so both of its hours are outages by the rule and the Release 2
aggregates in `tests/e2e/expected` show the exclusion path, not values; the unit fixtures cover the
statistics.

### Cross-check against MBTA LAMP (2026-11-26)

Service dates 2026-11-22 to 2026-11-26 (22 Nov from about 11:30 local, 26 Nov to the evening),
`fct_reconstructed_arrivals` rebuilt locally from a fresh read-only copy of production on
2026-11-26 (22:50 local), against MBTA's LAMP subway on-time-performance files (MassDOT Developers
License: use and redistribution allowed with MassDOT acknowledged; no LAMP rows are committed; the
26 Nov file is the complete day published at 04:12 UTC on 27 Nov). Difference = ours minus LAMP
`stop_timestamp`, matched by trip id and stop, then by nearest scheduled arrival, pairs more than
600 s apart rejected; 2 of our rows after LAMP's last timestamp left out. Method, licence, all
tables and limitations: [VALIDATION](VALIDATION.md); re-run with `make validate`.

| Measure | Value | Method |
| --- | --- | --- |
| Match rate | 97.9 % of 165,684 rows with an arrival time (high 99.5 %, medium 97.8 %, low 94.9 %) | Unmatched: bracketed Green-C/E stops LAMP has no row for, and reused trip ids. |
| Observed stops, ours moved to the interval end | median 0 s, 98.7 % within 5 s, 99.8 % within 30 s | 125,755 pairs. Both sides read the same STOPPED_AT report; LAMP's time is the end of our interval, ours its midpoint, so unshifted the bias is -(interval width / 2), median -26 s, and the share within 30 s is set by interval width, not by error. |
| By confidence, unshifted, median abs / p90 / within 30 s | high 10.5 s / 14.5 s / 99.9 %; medium 25.5 s / 45.5 s / 64.4 %; low 65.0 s / 119.5 s / 30.4 % | After the dwell correction below. Observed rows are identical before and after. |
| Before the dwell correction: bracketed stops | median bias +13.6 s (ours late), median abs 15.7 s, 81.4 % within 30 s (22-24 Nov); +12.4 s, 15.3 s, 82.6 % (25-26 Nov) | Interpolation lands inside the dwell. The bias followed LAMP's dwell at the stop: +2 s for dwells up to 15 s, +9 s for 16-30 s, +20 s for 31-60 s. |

MBTA's times come from the same realtime feed, so this is a cross-check by an independent
implementation, not ground truth. Conclusion: reconstruction reads the same stop reports as MBTA;
the -21 s bias of observed stops is the midpoint-versus-first-STOPPED_AT definition, not a bug;
bracketed arrivals were systematically about 13 s late, which the next entry corrects.

### Dwell correction of bracketed arrivals (2026-11-26)

`fct_reconstructed_arrivals` and `fct_headways` at version 3: a bracketed arrival of a run observed
about once a minute moves earlier by `along x E[dwell of a missed visit]` (`along`: how far the
stop lies between the two observations that straddle it), from the `reconstruction_dwell` seed. The
table is fitted on **22-24 Nov only, from our own observed STOPPED_AT data** (no LAMP data in the
model; the fit uses the share of visits with 0, 1 and 2 or more sightings per line, stop and hour
bucket, which identifies dwell where the median dwell of observed stops does not, because a short
dwell is less likely to be seen); **25-26 Nov are held out**. **Runs observed every 15 or 30 s are
not corrected** (no seed rows for those spacing classes): the correction is validated only at
1-minute sampling, and an earlier version that also corrected the first four hours of four-poll
data did not help there (within 30 s 84.2 % → 79.6 %). Same data before and after (the before
build has an empty seed). Observed arrivals, confidence counts and `known_at` are unchanged and
there are no monotonic violations. Before → after, ours minus LAMP, bracketed stops:

| Measure | In sample, 22-24 Nov (22,516 pairs) | Held out, 25-26 Nov, 1-minute (13,152 pairs) | Method |
| --- | --- | --- | --- |
| Median bias | +13.6 s → -3.3 s | +13.2 s → -4.1 s | `make validate`, bracketed rows, `By fit window and sampling period`. |
| Median absolute difference | 15.7 s → 6.6 s | 15.8 s → 7.0 s | Same. |
| p90 absolute difference | 37.4 s → 27.2 s | 36.6 s → 29.4 s | Same. |
| Within 30 s / within 60 s | 81.4 % → 90.9 % / 98.6 % → 98.1 % | 82.5 % → 90.3 % / 98.5 % → 97.9 % | Same. |
| four-poll period, held out (856 pairs) | not applicable | median bias +3.1 s → +2.9 s, within 30 s 84.5 % → 84.3 %, within 60 s 93.9 % → 93.9 % | Uncorrected: the 18 rows that differ are runs in the 90 s or more class. |
| Line cells only (no stop or hour) | | within 30 s 88.5 %, median abs 8.0 s (all held-out days) | Sensitivity, same split; the full hierarchy gives 89.9 %, and a shape bound of 6 to 40 gives 89.7 to 90.1 %. |

By line, held out, within 30 s before → after: Blue 84.8 → 99.5 %, Mattapan 98.9 → 99.5 %, Orange
95.1 → 98.3 %, Red 75.2 → 90.7 %, Green-B 76.9 → 87.7 %, Green-C 79.5 → 86.9 %, Green-D 73.2 → 82.3 %,
Green-E 77.8 → 81.5 %. Green-D and Green-E are the weakest, and within 60 s falls on them (Green-E
97.3 → 95.0 %, Green-D 97.4 → 95.9 %). All matched rows: median absolute 23.5 s → 22.0 s, within 30 s
67.2 % → 69.2 % (observed stops, 76 % of rows, are unchanged). Bracketed stops of 1-minute runs moved
by a median of 16 s (largest 46 s). Conclusion: the 13 s lateness is largely removed on days the
table was not fitted on (bias -4 s, 90 % within 30 s), with a small over-correction for short
dwells; data at the guarded cadence (three polls a minute, intervals of about 12, 15 and 33 s, live only from 30 Nov 19:21Z; see
[Vehicle poll timing](#vehicle-poll-timing-measured-and-after-the-spacing-guard-2026-11-28)) stays
uncorrected until a refit on at least three full days of it (from 1 Dec), then `make validate` again.

## Training memory under the 3008 MB account cap (2026-11-28)

`headway-train` is set to 3008 MB (AWS rejected 6144 MB on 25 Nov). To see whether training fits, the
training image (`headway-train:local`, arm64) ran its handler under Lambda-like constraints with
`scripts/train_memory_proof.sh`: `docker --memory=3008m --memory-swap=3008m --cpus=2`, read-only
root, unprivileged user, a disk-backed `/tmp` volume, against a local moto S3 seeded with synthetic
closed days (`scripts/smoke_train_seed.py`, 384 distinct examples a day repeated to the stated
rows a day, two lines, 21 gate days, the default `TRAIN_MAX_ROWS_PER_DAY` 8000 and 300 bootstrap
reps). Peak is the anonymous (resident) memory sampled every 0.5 s from the container's cgroup;
`/tmp` use was under 1 MB in every run (the run keeps its MLflow database and state there).

| Window | Examples loaded | Limit | Peak resident | Duration | OOM-killed | Result |
| --- | --- | --- | --- | --- | --- | --- |
| 21 days x 8000 | 169,344 | 3008 MB | 1,567 MB | 9.6 s | no | trained |
| 35 days x 8000 | 282,240 | 3008 MB | 2,885 MB (96 %) | 20.5 s | no | trained |
| 56 days x 8000 | 451,584 | 3008 MB | over the limit | 39.6 s to the kill | **yes** | killed |
| 56 days x 8000 | 451,584 | none (sizing) | 4,647 MB | 40.7 s | no | trained |

The earlier sizing in `train.tf` (448 k examples, 2.3 GiB peak) was not reproduced: the same
volume peaked at 4.6 GB resident, whether or not a limit was set. Before the fixes below, memory
was about **10 KB per loaded example**, linear in these runs.

### After the memory fixes (2026-11-29)

Where the memory went: the backtest kept every method's signed errors in long frames of repeated
Python strings (line, period type, fold, view, method), then `_expand` copied them two and four
times, and `_add_paired` copied the pooled slice again; the model built three float64 copies of the
features per fit. The fixes change representation only, not the model, its hyperparameters or the
rows it sees: the long frames are categorical and integer codes, results are aggregated by integer
group indices instead of expanded copies, per-fold frames are released, and the LightGBM feature
matrix is built once as float32 and sliced by position. The base frame is unchanged (it is small
next to the rest at this size).

Outputs are unchanged: `ml/tests/test_memory_equivalence.py` compares the fixed-seed (7) backtest
results table, the model's chosen parameters, holdout MAE and predictions on synthetic data with a
golden captured before the change, at relative tolerance 1e-9; it passed bit-identical.

Same harness and constraints (`docker --memory=3008m --memory-swap=3008m`, 1.7 CPUs, 8000 training
rows a day, 300 reps); the peak is the cgroup `memory.peak` (includes page cache) with the sampled
anonymous memory beside it:

| Window | Examples loaded | Peak (cgroup) | Anonymous | Duration | OOM-killed | Result |
| --- | --- | --- | --- | --- | --- | --- |
| 56 days x 8000 | 451,584 | 1,500 MB (50 %) | 1,039 MB (35 %) | 39.2 s | no | trained |
| 56 days x 24000 | 1,354,752 | 2,359 MB (78 %) | 2,142 MB | 47.0 s | no | trained |
| 56 days x 32000 | 1,806,336 | 2,931 MB (97 %) | 2,616 MB | 49.4 s | no | trained |
| 56 days x 38400 | 2,167,603 | over the limit | 2,799 MB at the kill | 39.8 s to the kill | **yes** | killed |
| 56 days x 48000 | 2,709,504 | over the limit | 2,864 MB at the kill | 41.3 s to the kill | **yes** | killed |

At 451 k the peak is 50 % of the cap (target 85 %), against an OOM kill before. Marginal memory is
about 1.2 KB per example (about 8 times less than 10 KB) on top of about 0.5 GB fixed, and the
largest count that fits is about 1.8 million examples (about 1.5 million within 85 % of the cap);
duration stays under 50 s, inside the 300 s timeout. The synthetic seed has two lines and 384
distinct examples a day repeated, so the memory per example is a proxy for real data, not a
guarantee of it.

Real volume: a local build of a fresh read-only copy of production has 45,638 to 118,011
`fct_forecast_examples` rows a day (22-28 Nov, eight lines), so a 56-day window is about 5 million
examples: still about 2.8 times what fits in 3008 MB, and one test week (about 0.7 million) now
fits. **A real 56-day window still does not fit in the Lambda at the account cap**, so weekly
training stays on [TRAINING_GITHUB_ACTIONS](TRAINING_GITHUB_ACTIONS.md) unless the window or volume
is cut. The model is unchanged. R3 is off in production, so no run is failing today.

## Training on a GitHub Actions runner (measured 30 Nov)

`python -m headway_ml.train_job` (the workflow's entry point, commit `train-job` of this branch)
in the `headway-train` image under `docker --memory --memory-swap` equal and `--cpus`, against a
local moto S3 seeded with **synthetic** closed days at the real volume (`scripts/train_job_proof.sh
56 90000`: 56 service days of about 90,000 examples = 5,053,440 examples, two lines, 21 gate days, the
production window and gate). Production has no `state/forecast_examples` yet (R3 is off), so there
is no real copy to measure; the daily volume is the one in the write-up. Laptop, arm64 container.
`TRAIN_WINDOW_DAYS=56`, `TRAIN_MAX_ROWS_PER_DAY=8000` (the per-day training cap is the production one).

| Runner stood in for | Limit | Result | Peak resident (sampled) | Peak with page cache | Wall |
| --- | --- | --- | --- | --- | --- |
| Standard runner, **private** repository | 7,168 MB, 2 CPUs | **OOM-killed** (exit 137) | 6,676 MB at the kill | 6,847 MB | 57.6 s to the kill |
| Standard runner, **public** repository (this repository) | 16,384 MB, 4 CPUs | `trained`, model v1, both lines past the gate | **7,390 MB (45 %)** | 7,567 MB | 76.7 s (job 75.6 s) |

About 1.46 KB of resident memory per example (7,390 MB for 5.05 M), so a 16 GB runner holds about
10 million examples and a 7 GB one about 4.5 million: **the 56-day window at 5 million fits only the
16 GB runner.** This repository is public, so `ubuntu-latest` is the 16 GB one; a private repository
needs a larger runner (the workflow's `TRAIN_RUNNER` variable). The Lambda, at 3,008 MB, fits about
1.8 million.

What this does not show: the time is a floor. The data comes from a local moto server, not S3 over
the network (the real transfer is unmeasured), the synthetic days repeat rows and compress far
better than real ones, the runner is x86_64 and the container arm64, and a runner's disk and
`uv sync` of the training environment (a few minutes of install on a fresh runner) are not included.
The job also has not run on GitHub: the first `workflow_dispatch` after the role exists is the real
measurement.

## Forecast-state backfill rehearsal (30 Nov to 1 Dec 2026)

`rebuild_forecast_examples` for 22-29 Nov at metric version 1, on a read-only production copy
(curated, manifests, closed-day facts v3, the existing forecast state), image built from this branch,
`docker --memory=3008m --memory-swap=3008m --cpus=1.7`, production environment (R2 and R3 on, R4 off), moto S3,
nothing written to AWS. Day 22 Nov was written (45,638 examples, both tables), the 14 existing objects of
23-29 Nov were left alone and are byte-identical to production's; 144 s wall, 1,991 MB resident (66 %
of 3,008 MB), 2.7 GB of spill. A scheduled run after it: 177 s, 1,920 MB (63.8 %), `tests_failed` 0. The
decision it serves, the gate dates and the sequence are in
[DEPLOY](DEPLOY.md#forecast-gate-when-it-can-open-and-the-22-nov-backfill). Local seconds scale by about
3.4 on Lambda: the call is about 8 minutes against a 15 minute limit.

## API load and cold start (local, 30 Nov 2026)

`scripts/load_api.py` over a read-only copy of the production gold taken **30 Nov 2026 20:27Z**
(25 tables, run `7c8d023d`, `aws s3 sync` of the public bucket's `gold/`, 1.3 MB): the API as a
fresh uvicorn process (the app the Lambda runs through Mangum, with the Lambda's warm-copy cache:
`scripts/load_api_app.py`), an **open-loop** load, requests leave on schedule whether or not earlier
ones came back, cycling through 41 endpoints so each gets an equal share. A burst of 20 requests
at once (API Gateway's burst limit), then 60 s at **10 requests/s** (the production throttle) and 60 s
at **30 requests/s** (three times it). Laptop (arm64), one worker, loopback.

| Load | Requests | Errors (5xx, timeout) | 404 `not_available` | p50 ms | p95 ms | p99 ms | max ms | Peak RSS |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 req/s | 620 | 0 (0.0 %) | 301 | 7.6 | 51.3 | 79.8 | 90.5 | 124 MB |
| 30 req/s | 1820 | 0 (0.0 %) | 887 | 4.4 | 46.3 | 75.2 | 96.3 | 136 MB |

**Cold start of a fresh process:** 0.23 s from the process starting to listening; the first data request
35 ms (it copies the tables into the warm copy: from local disk here, from S3 on the Lambda) and the next
22 ms; 84 MB resident after the first request. This is a Python process, not a Lambda
cold start: the container image start and the Lambda init are not included.

Per endpoint, p50 / p95 / p99 in ms at 10 and at 30 requests/s (the status codes seen):

| Endpoint | Codes | 10 req/s | 30 req/s |
| --- | --- | --- | --- |
| `/v1/accessibility` | 404 | 5.9 / 62.1 / 62.1 | 5.2 / 6.7 / 75.8 |
| `/v1/forecast/Blue` | 404 | 5.7 / 62.6 / 62.6 | 4 / 5 / 76.2 |
| `/v1/forecast/Orange` | 404 | 5.8 / 62.5 / 62.5 | 2.9 / 4.1 / 75.6 |
| `/v1/forecast/Red` | 404 | 5.2 / 63.5 / 63.5 | 1.5 / 2.3 / 75.2 |
| `/v1/incidents` | 404 | 5.5 / 61.8 / 61.8 | 3 / 3.9 / 75.5 |
| `/v1/lines` | 200 | 47.2 / 90.5 / 90.5 | 46.7 / 53.6 / 96.3 |
| `/v1/lines/Blue/accuracy` | 200 | 24.3 / 38.1 / 38.1 | 15.3 / 17 / 17.8 |
| `/v1/lines/Blue/countdown` | 200 | 30.5 / 32.9 / 32.9 | 14.1 / 16.2 / 18.7 |
| `/v1/lines/Blue/disruptions` | 404 | 4.7 / 6.8 / 6.8 | 1.6 / 2.5 / 2.8 |
| `/v1/lines/Blue/headways` | 200 | 27.7 / 36.6 / 36.6 | 14.2 / 15.9 / 19.3 |
| `/v1/lines/Blue/marey` | 404 | 5.7 / 18.7 / 18.7 | 1.2 / 2.2 / 3.2 |
| `/v1/lines/Blue/reliability` | 200 | 49.7 / 55 / 55 | 38.3 / 43.7 / 44.6 |
| `/v1/lines/Blue/segments` | 404 | 4.5 / 7.7 / 7.7 | 1.2 / 1.9 / 6.4 |
| `/v1/lines/Blue/spacing-by-hour` | 200 | 33.8 / 38 / 38 | 25 / 28.5 / 30.4 |
| `/v1/lines/Blue/trip-time` | 404 | 5.3 / 6.7 / 6.7 | 1.5 / 2.3 / 2.7 |
| `/v1/lines/Orange/accuracy` | 200 | 26.3 / 35.3 / 35.3 | 16.4 / 18.4 / 18.6 |
| `/v1/lines/Orange/countdown` | 200 | 29.5 / 32.5 / 32.5 | 14.7 / 18 / 20 |
| `/v1/lines/Orange/disruptions` | 404 | 5.4 / 17.2 / 17.2 | 1.6 / 2.2 / 9.2 |
| `/v1/lines/Orange/headways` | 200 | 28.4 / 33.5 / 33.5 | 14.6 / 17 / 21.1 |
| `/v1/lines/Orange/marey` | 404 | 5.2 / 7.1 / 7.1 | 1.4 / 2.2 / 2.6 |
| `/v1/lines/Orange/reliability` | 200 | 47.8 / 54.7 / 54.7 | 43.4 / 48.1 / 49 |
| `/v1/lines/Orange/segments` | 404 | 4.3 / 6.1 / 6.1 | 1.3 / 1.8 / 2.4 |
| `/v1/lines/Orange/spacing-by-hour` | 200 | 33.6 / 45.4 / 45.4 | 25.4 / 29.7 / 30.1 |
| `/v1/lines/Orange/trip-time` | 404 | 5.6 / 7 / 7 | 1.6 / 2.3 / 2.3 |
| `/v1/lines/Red/accuracy` | 200 | 25.2 / 78.7 / 78.7 | 19.2 / 26 / 91.3 |
| `/v1/lines/Red/countdown` | 200 | 30.5 / 79.8 / 79.8 | 16.5 / 19.8 / 90.4 |
| `/v1/lines/Red/disruptions` | 404 | 4.9 / 12.9 / 12.9 | 1.6 / 2.3 / 3.2 |
| `/v1/lines/Red/headways` | 200 | 27.9 / 80.4 / 80.4 | 18 / 20.9 / 84.8 |
| `/v1/lines/Red/marey` | 404 | 5.6 / 76 / 76 | 1.6 / 2.6 / 81.9 |
| `/v1/lines/Red/reliability` | 200 | 48.5 / 81.5 / 81.5 | 50.5 / 56.1 / 96.3 |
| `/v1/lines/Red/segments` | 404 | 4.8 / 63.3 / 63.3 | 1.4 / 2.4 / 74 |
| `/v1/lines/Red/spacing-by-hour` | 200 | 33.5 / 45.4 / 45.4 | 28.8 / 35.5 / 39.4 |
| `/v1/lines/Red/trip-time` | 404 | 5.8 / 76.4 / 76.4 | 2.2 / 3.6 / 80.9 |
| `/v1/lines/Red/trip-time-budget` | 404 | 5.8 / 7.6 / 7.6 | 2.4 / 3.8 / 4.2 |
| `/v1/meta` | 200 | 6.2 / 78.9 / 78.9 | 1.8 / 11.3 / 87.2 |
| `/v1/metrics` | 200 | 4.7 / 78.3 / 78.3 | 1.5 / 2.1 / 86.7 |
| `/v1/pipeline/checks` | 200 | 34 / 80 / 80 | 28.1 / 39.1 / 92.8 |
| `/v1/pipeline/health` | 200 | 37 / 79.9 / 79.9 | 35.7 / 42.2 / 87.8 |
| `/v1/pipeline/heartbeat` | 404 | 4.5 / 62.2 / 62.2 | 2.2 / 3.4 / 75.4 |
| `/v1/slo` | 200 | 25.1 / 80.2 / 80.2 | 17.4 / 20.2 / 88.7 |
| `/v1/slow-zones` | 404 | 5.8 / 62.7 / 62.7 | 4 / 5.2 / 75.6 |

The 404s are the endpoints whose tables the production export lacks (Releases 3 and 4 are off in
the export read): `{"error": "not_available", "status": "unavailable"}`, documented; they are
counted apart from errors. No request failed at either rate. **What this does not show:**
API Gateway's throttle (here nothing is refused: at 30 requests/s a real gateway would answer 429
to the excess), the Lambda's CPU (1024 MB is about 0.6 vCPU, this machine has far more, so the
Lambda's latencies will be higher), the S3 download of the cold start, and a Lambda cold start. The
first real numbers are the access log of the deployed API (`latency_ms`) after the first day.

## Vehicle poll timing: measured, and after the spacing guard (2026-11-28)

Measured read-only from the raw manifests of **27 Nov 2026 (UTC), all 1,440 minutes**
(`aws s3 sync` of `manifests/boston/dt=2026-11-27/`; `uv run python scripts/measure_poll_timing.py
<dir>`, and `--after` for the guarded cadence). Invocation start is the run id's timestamp (the
function's own clock at its first line); fetch times are `fetched_at`. Seconds after the scheduled
minute unless a gap.

| Measure (s) | n | median | p90 | min | max |
| --- | --- | --- | --- | --- | --- |
| Invocation start, after the scheduled minute | 1,440 | 15.4 | 15.6 | 15.3 | 18.5 |
| Poll 0 vehicle fetch (trip updates are fetched first) | 1,440 | 18.1 | 19.2 | 15.6 | 22.5 |
| Poll 1 fetch (slot 15) | 1,413 | 18.5 | 19.6 | 15.9 | 20.1 |
| Poll 2 fetch (slot 30) | 1,440 | 30.1 | 30.1 | 30.0 | 30.6 |
| Poll 3 fetch (slot 45) | 1,440 | 45.1 | 45.1 | 45.0 | 45.3 |

Poll 1 was skipped as more than 5 s late in 27 minutes; the other 1,413 fired right after poll 0.

| Gap between polls (s), before the guard | n | median | p90 | min | max |
| --- | --- | --- | --- | --- | --- |
| Poll 0 to poll 1 | 1,413 | 0.4 | 0.5 | 0.3 | 1.2 |
| Poll 1 to poll 2 | 1,413 | 11.6 | 13.8 | 10.0 | 14.6 |
| Poll 2 to poll 3 | 1,440 | 15.0 | 15.0 | 14.4 | 15.2 |
| Poll 3 to the next minute's poll 0 (across the boundary) | 1,439 | 33.0 | 34.1 | 30.5 | 37.4 |
| Between distinct payloads | 4,603 | 15.0 | 33.5 | 0.3 | 37.4 |

The hypothesis holds: the start is about 15 s late, so poll 1 duplicates poll 0. 1,129 of 4,293
consecutive in-minute polls (26 %) carried a payload identical to the previous poll; 3.98 vehicle
polls and 3.20 distinct payloads per minute.

**After the guard** (a poll closer than 7.5 s to the previous successful vehicle fetch is skipped;
the same 27 Nov polls with the guard applied, so a model of the fixed ingest from measured
delays, not a live measurement when written on 28 Nov; the fix went live on 30 Nov 19:21Z, see below):

| Gap (s), after the guard | n | median | p90 | min | max |
| --- | --- | --- | --- | --- | --- |
| Poll 0 to poll 2 | 1,440 | 12.0 | 14.2 | 7.6 | 14.9 |
| Poll 2 to poll 3 | 1,440 | 15.0 | 15.0 | 14.4 | 15.2 |
| Poll 3 to the next minute's poll 0 | 1,439 | 33.0 | 34.1 | 30.5 | 37.4 |
| Between distinct payloads | 4,319 | 15.0 | 33.5 | 7.6 | 37.4 |

3.00 vehicle polls a minute (1,440 of 1,440 minutes), 0 of 2,880 consecutive in-minute pairs
identical, 3.00 distinct payloads a minute. **The honest description is "vehicle positions sampled
about three times a minute: intervals of about 12, 15 and 33 s, median 15 s, mean 20 s", not
"every 15 s".** Each minute has a 33 s gap at the boundary. The skipped polls are recorded in the
manifest (`skipped_polls`), none silently. The dwell refit (ADR-026) should use spacing classes
taken from these intervals; the guard drops only repeats and the 0.4 s poll 1 sample, so 27-29 Nov
data and later data are comparable.

### Re-measured on production, 29 Nov 2026 (UTC), after the 28 Nov guard commit (2026-11-30)

The same script on a read-only copy of the raw manifests of **29 Nov 2026 (UTC), all 1,440
minutes** (1,425 had vehicle captures: the other 15 are the feed-down drill):

| Measure | Value |
| --- | --- |
| Vehicle polls a minute | 4.00 (1,424 of 1,425 minutes had four) |
| Distinct payloads a minute | 3.18 |
| Consecutive in-minute polls with an identical payload | 1,167 of 4,274 (27 %) |
| Gap between distinct payloads | median 15.0 s, p90 32.3 s, max 932.9 s (the drill) |
| Poll 0 / 1 / 2 / 3 fetch, after the scheduled minute | median 17.2 / 17.5 / 30.1 / 45.1 s |
| Poll 0 to poll 1 | median 0.3 s |
| `skipped_polls` in any manifest of 28-30 Nov (up to 30 Nov 18:02Z) | none |

**Production was on the unguarded cadence until 30 Nov 19:21:33Z.** The spacing guard (`d4eedb0`,
28 Nov) was in the repository but `make deploy` did not ship the ingest zip, so no manifest of
26-30 Nov (up to 19:21Z) records a skipped poll ([INCIDENTS](INCIDENTS.md#make-deploy-did-not-ship-the-ingest-code-the-poll-spacing-guard-was-not-live-for-2-days-30-nov)).
What production did on 29 Nov was four polls a minute, of which about 3.2 distinct.

**After the guard, production, 30 Nov 19:22Z to 19:30Z (9 minutes, the sample available when
measured):** every manifest records `skipped_polls` (poll 1, `min_spacing`), 3.00 vehicle polls and
3.00 distinct payloads a minute, 0 of 18 consecutive in-minute polls identical, poll 0 to poll 2
median 11.0 s, poll 2 to 3 15.0 s, across the minute boundary 34.0 s, median 15.0 s between
distinct payloads. Nine minutes is a first sight, not the cadence: the first full UTC day after the
deploy is 1 Dec and is measured then with `scripts/measure_poll_timing.py`.

## Blue and Green-E deviation: late and early departures, not a matching offset

Blue shows a median actual deviation of +264 s (last 24 hours; +201 s over 7 days) while its ETT
is only about +60 s; Green-E shows -101 s with 35 % of arrivals on time. The check, on the same 27
hours:

- **The feed says the same.** The feed's own predictions, which do not depend on vehicle matching,
  give a median predicted deviation of +262 s for Blue and -86 s for Green-E over the last 24
  hours; the reconstruction gives +264 s and -101 s. At 5 minutes before arrival the prediction and
  the reconstruction of a trip agree within about 30 s (trip 78878754, 06:15: both put it 14
  minutes after the schedule at every stop).
- **No one-departure offset.** Trips are matched by `trip_id` and service date, not by order. Of
  the scheduled Blue trips inside the observed envelope 388 of 419 have a vehicle (266 of 286 for
  Green-E). In five hand-checked Blue trips the neighbours scheduled 4 to 9 minutes before and
  after all have vehicles, and their deviations differ per trip (Blue per-trip median: p10 -39 s,
  p90 +682 s), where a shift by one departure would move every trip by about one headway.
- **Late at departure, normal in running time.** Blue's deviation is the same 193 to 252 s at
  every stop of a trip and its ETT (second to second-to-last stop, minus the scheduled running
  time) is small, so the lateness is at the start of the trip.

Conclusion: real late Blue departures and early Green-E running against the timetable in this
stretch, not a defect of trip matching, so there is no code change or regression test. The
timetable is the Fall 2026 version D static feed; a pattern that persists over more days is worth
re-checking against the published schedule.

## Alert vs reality: hand check

*Pending: to be filled in by hand.* The matching of incidents to line-scope service alerts
(`docs/METRICS.md`, "Alert vs reality") is a rule: same line, overlap within 30 minutes. Whether it
agrees with a reader's judgement is measured here, not assumed.

Procedure: after a few weeks of incidents, run
`make alert-handcheck HANDCHECK_DB=<dbt duckdb of an R3 build>` (writes `.local/alert_handcheck.csv`:
10 rows each of matched incident, unmatched incident and unmatched alert, with their evidence), read each row against the alert text and the incident's evidence, and
fill `reviewer_verdict` (`agree` / `disagree` / `unclear`) and `reviewer_note`.

| Kind | Rows reviewed | Agree | Disagree | Unclear | Notes |
| --- | --- | --- | --- | --- | --- |
| matched incident | pending | | | | |
| unmatched incident | pending | | | | |
| matched alert | pending | | | | |
| unmatched alert | pending | | | | |

Reviewed on: pending. Period covered: pending. Reviewer: pending.


## `rebuild_facts` per day (29 Nov, after the facts v3 deadlock)

Production, 29 Nov (CloudWatch, S3 state): the scheduled run of 18:20Z on the old image took 327 s
(2 compute days, 7 loaded; `fct_stop_predictions` 35 s). The two `rebuild_facts` v3 calls and the
19:20Z scheduled run on image 81c15c1 hit the 900 s limit: with no v3 partition the joint plan made
all nine days compute days for all four facts, `fct_stop_predictions` alone took 610 s, the build
had 21 models and the 535 tests left at the limit, and nothing was persisted.

Rehearsal of the fix on a **fresh read-only copy of production** (`aws s3 sync` of `curated/`,
`manifests/` and `state/facts/`, 29 Nov 19:46Z; nothing written to AWS), the production environment
(R2 on, R3 and R4 off, `LOOKBACK_DAYS=7`, one DuckDB thread, 1500 MB limit), `docker --memory=3008m
--memory-swap=3008m --cpus=1.7`, disk-backed `/tmp`, `scripts/measure_transform.py` with
`--upload state/facts=... --upload manifests=...`, `--event`, `--dump`:

| Invocation | Local wall | Notes |
| --- | --- | --- |
| scheduled run, no v3 partitions (first run on the new version) | 104 s | arrivals and headways computed for 9 days, the other two facts loaded; writes v3 for 22-28 Nov; peak 1.9 GB; shuttle test passes |
| `rebuild_facts` 22-28 Nov v3 (fresh state) | 37 s | 4.5-6.2 s a day, newest first, 0.6 GB peak, nothing spilled |
| scheduled run after the rebuild | 96 s | 7 days loaded, 2 computed (the same run took 327 s on Lambda: scale by about 3.4) |

Scaled by 3.4 a day of backfill is about 20 s and the first scheduled run about 6 minutes. The 18:20Z
production run was 327 s against 96 s here, so the local figures are a floor, not a promise.
**Equality:** the 14 partitions (arrivals and headways, 22-28 Nov) written by the per-day rebuild
equal those of the full-window scheduled run row for row (`EXCEPT ALL` both ways, 0 rows), 18,134 to
43,551 arrivals and 16,259 to 39,529 headways a day. The first version of the per-day build staged
no realtime data at all and wrote **empty** partitions (no schedule rows without the capture
manifests' service dates); the equality check caught it, the manifests are now staged and a table
that is empty while its input is not is refused (`facts_state.check_day`).
Failing test in the local runs: `capture_slo_matches_manifests` only (the copy of the manifests is not
the curated one); `no_arrivals_in_shuttle_stretch` returns 0 rows, with alert 1047965 (8 interior
spans) and 2,850 Blue arrivals on 28 Nov in the copy.

### Transform duration, 29-30 Nov: host speed and a window that was filling (2026-11-30)

Scheduled runs since 29 Nov 21:20Z took 219 to 383 s (hourly, same image). Read from the run
records (`step_ms`), the Lambda `REPORT` lines and the curated prefetch sizes of 144 runs:

- **Host speed, about 1.6x.** Runs fall into a fast and a slow group within the same hour of data
  (21:20Z 220 s, 22:20Z 363 s). The cold-start `Init Duration` of the same code is 0.55-0.66 s in
  the fast group and 0.95-1.0 s in the slow one, and duration correlates with it at 0.92 over a
  day. s3_load, dbt_build, dbt_test and export scale together; publish (network) does not.
- **A window that was filling.** Capture began on 22 Nov and the staged window is the last 7 days
  plus the open one. Duration over init time went 257 (27 Nov), 327 (28-29 Nov), 358 (30 Nov) as the
  window grew from about 100 to 137 MB. Full days are 16-18 MB, so the window peaks near 142 MB
  just before 00:00Z and drops by one day after it (125 MB at 00:20Z). It is bounded, not growing.
- **Same host, window varied** (real image, 3008 MB, 1.7 CPUs, moto, the 30 Nov copy):
  lookback 5 / 6 / 7 days gave 93 / 105 / 141 s (dbt_build 34 / 41 / 67 s, dbt_test 21 / 23 / 26 s,
  s3_load 25 / 28 / 33 s). Lookback is fixed at 7, so 141 s is the top on that host.
- **Steady state:** at the window's peak, about 385 s on a slow host and about 230 s on a fast one,
  against the 900 s limit. A sawtooth of about 6 % over the day, no day-over-day trend.
  `Max Memory Used` reads 2996 of 3008 MB as before (page cache; see 26 Nov).

## Arrival coverage against the 80 % target, 22 Nov to 1 Dec 2026 (measured 2 Dec)

**Question.** The 7- and 30-day arrival-coverage objective reads 77.58 % and 77.16 % (published
`agg_slo_rollup`, release `d77ba3b2…`, 2 Dec 00:27Z) against 80 %, and `headway-arrival-coverage-low`
fired on 1 Dec. Where does the shortfall come from, did the poll spacing guard (live 30 Nov 19:21:33Z)
lower it, and is 80 % realistic for this method?

**Sources.** Public gold, read through the release pointer (`gold/current.json`; the files at the old
root `gold/*.parquet` stopped at the 1 Dec 14:27Z export and are not current), for the published
numbers; and a read-only copy of production (`aws s3 sync`, download only, of `curated/`,
`manifests/` and `state/facts/`, taken 2 Dec 00:50Z) built with `dbt build` on this repository's
models into scratch DuckDB files, which also gives 22 and 23 Nov (the public tables keep seven days).
Coverage is the SLO's: usable (high or medium) arrivals over scheduled subway trip stops, hours with
a data outage left out. The copy's totals agree with the published ones (e.g. 29 Nov 80.53 %).

### By day

| Service date | Polls, distinct per minute | Scheduled trip stops | Coverage | Never seen* | Seen, stop absent* | Missing* | Low* |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 22 Nov (from 06:00) | 1.00 | 22,359 | 69.7 % | 17.3 % | 6.0 % | 2.7 % | 3.8 % |
| 23 Nov | 1.00 | 49,785 | 72.8 % | 13.2 % | 6.9 % | 3.4 % | 3.5 % |
| 24 Nov | 1.00 | 49,785 | 78.4 % | 7.8 % | 6.3 % | 3.5 % | 3.7 % |
| 25 Nov | 1.00 | 49,785 | 74.8 % | 10.9 % | 6.7 % | 3.5 % | 3.8 % |
| 26 Nov (holiday) | 2.26 | 35,726 | 82.8 % | 5.0 % | 5.9 % | 3.5 % | 2.4 % |
| 27 Nov | 3.21 | 45,011 | 76.7 % | 10.7 % | 6.9 % | 3.4 % | 2.0 % |
| 28 Nov (Sat) | 3.26 | 39,366 | 80.7 % | 8.1 % | 6.2 % | 3.5 % | 1.3 % |
| 29 Nov (Sun) | 3.15 | 33,763 | 80.5 % | 8.9 % | 5.5 % | 3.5 % | 1.4 % |
| 30 Nov | 3.07 (3.00 after 14:21 ET) | 49,785 | 75.2 % | 12.7 % | 6.9 % | 3.3 % | 1.8 % |
| 1 Dec (to 19:00 ET) | 3.00 | 35,827 | 72.9 % | 14.9 % | 6.8 % | 3.3 % | 1.7 % |

\* Share of the scheduled trip stops (the classification counts stops at stations closed by an alert
too, so its totals are about 1.7 % larger than the SLO's denominator and its usable share is within
0.3 points of the coverage column). **Never seen**: the trip has no reconstructed row at all (no
vehicle matched it). **Seen, stop absent**: the trip has rows but not for this stop (53 % of these are
the first or last three stops of the trip, where the vehicle is not yet or no longer in the feed).
**Missing** and **Low**: a row exists with method `missing` or confidence `low`.

Ten days, 418,000 trip stops: usable 76.8 %, never seen 10.8 %, seen but stop absent 6.5 %, missing
3.4 %, low confidence 2.6 %. Weekdays (24, 25, 27, 30 Nov and 1 Dec) 75.8 %; Thanksgiving, Saturday and Sunday 81.4 %.
The five weekdays range from 72.9 to 78.4 % (standard deviation about 2 points), so one day below
75 % is ordinary.

### By line and by hour

| Line | Coverage | Never seen | Seen, stop absent | Missing | Low | Share of all shortfall |
| --- | --- | --- | --- | --- | --- | --- |
| Blue | 87.3 % | 9.4 % | 1.2 % | 0.2 % | 1.9 % | 5.4 % |
| Orange | 81.8 % | 7.1 % | 6.1 % | 4.4 % | 0.5 % | 13.3 % |
| Mattapan | 79.9 % | 2.8 % | 8.6 % | 7.5 % | 1.3 % | 3.6 % |
| Green-E | 78.8 % | 6.3 % | 7.5 % | 3.4 % | 4.0 % | 13.4 % |
| Green-C | 78.5 % | 9.0 % | 5.1 % | 3.3 % | 4.2 % | 10.2 % |
| Green-B | 77.3 % | 10.2 % | 5.8 % | 3.5 % | 3.2 % | 12.6 % |
| Green-D | 73.1 % | 8.1 % | 11.8 % | 3.1 % | 3.9 % | 16.5 % |
| Red | 64.2 % | 25.4 % | 5.4 % | 3.3 % | 1.6 % | 25.1 % |

**Red alone is a quarter of the shortfall**, from trips never seen: 1,154 of its 4,468 scheduled trips
over the ten days have no vehicle match (1,127 of them have MBTA predictions in `trip_updates`, so the
MBTA published them; none carries a trip-level cancellation, which the ingest does not keep). Without
Red the other lines pool to 79.0 % (the ten days pool to 76.6 %). Red's weekday coverage is 64.4 % against 80.6 % at the weekend.
By hour the shortfall is flat: every hour from 06:00 to 23:00 loses 4.2-6.1 % of the total, and
coverage is 72.9-79.9 % from 07:00 to 23:00 (lowest 11:00-12:00, 72.9 and 73.6 %). The start of service is low
(04:00 27.6 %, 05:00 66.8 %) but small: 3 % of the shortfall in total.

**The 1 Dec midday dip (the alarm).** 10:00-12:00 ET read 64, 56 and 70 %. Blue ran late at 09:00 and 10:00
(median +1,490 and +2,330 s) and the 11:00 hour's scheduled trips were not reconstructed (0 of 222). *Corrected
3 Dec:* the 11:00 zero is not lateness. All 33 scheduled Blue trips starting 10:09 to 12:22 ET were cancelled in
the feed and 22 of them ran under `ADDED-…` ids that the pipeline excludes (see
[the Blue midday gap](#the-blue-midday-gap-1-3-dec-where-the-scheduled-trips-disappear-3-dec-2026)). Red read
44, 41 and 61 %. No line-scope alert flagged them (`service_disruption` false), so the hours count. Capture was
healthy (completeness 100 %, no data outage in the hours).

### Did the poll spacing guard lower coverage?

Production kept four polls a minute until 30 Nov 19:21:33Z. To measure the guard on the same days,
its rule (drop a poll closer than 7.5 s to the previous successful vehicle fetch, which is poll 1)
was applied to the copy's vehicle rows of 26-30 Nov before 19:21Z and the models rebuilt: 2,013 poll-1
captures removed, 10.7 % of the vehicle rows, 0.3 % of the stop events, 11 of 350,743 reconstructed
arrivals.

| Service date | Coverage, as captured | Coverage, guard applied | Difference |
| --- | --- | --- | --- |
| 26 Nov | 82.83 % | 82.83 % | 0.00 |
| 27 Nov | 76.67 % | 76.67 % | 0.00 (1 usable arrival more) |
| 28 Nov | 80.71 % | 80.71 % | 0.00 |
| 29 Nov | 80.53 % | 80.53 % | 0.00 |
| 30 Nov | 75.20 % | 75.20 % | 0.00 |

No line moves by more than 0.01 points. **The guard did not lower coverage measurably**: poll 1 is
taken 0.4 s after poll 0 and adds no vehicle position the reconstruction can use. The confidence mix
agrees (share of reconstructed rows, high / medium / low / missing):

| Period | Rows | High | Medium | Low | Missing |
| --- | --- | --- | --- | --- | --- |
| 1 poll a minute, 22-25 Nov | 143,955 | 12.9 % | 78.4 % | 4.5 % | 4.1 % |
| four polls, 3.2 distinct, 27-29 Nov | 103,638 | 54.2 % | 39.4 % | 2.1 % | 4.3 % |
| 30 Nov, scheduled before 14:21 ET | 18,471 | 54.7 % | 39.0 % | 1.9 % | 4.5 % |
| 30 Nov, scheduled after 14:21 ET (guard) | 22,386 | 55.1 % | 38.2 % | 2.6 % | 4.2 % |
| 1 Dec (guard) | 29,822 | 53.8 % | 39.4 % | 2.2 % | 4.6 % |

The same Monday and Tuesday timetable (49,785 trip stops each) gives 73.6 % (30 Nov, 06:00-13:59, before the
guard) against 72.4 % (1 Dec, guard) and 76.4 against 75.4 % for 15:00-18:59 (guard live both days):
a point lower on the Tuesday in both halves, so a day effect (Red's never-seen share went from 12.7 % to
14.9 %), not the guard. The cadence that mattered was the earlier one: going from one poll a minute
to four (26-27 Nov) moved high confidence from 13 % to 54 % and observed (not bracketed) arrivals
from 72 % to 90 %, and coverage hardly at all (22-25 Nov 74.6 %; the three four-poll weekdays, 27 and 30 Nov and 1 Dec, 75.1 %).

### What the proposed 180 s bracketed limit would do

VALIDATION.md proposes raising the bracketed `medium` limit from 120 s to 180 s. Run on the same
copy (a throwaway edit of `fct_reconstructed_arrivals`, not committed):

| Period | Coverage now | At 180 s | Gain |
| --- | --- | --- | --- |
| 22-25 Nov (one poll a minute) | 74.6 % | 75.7 % | +1.1 |
| 26 Nov | 82.83 % | 83.52 % | +0.7 |
| 27 Nov-1 Dec (four polls) | 77.07 % | 77.12 % | **+0.05** |
| all ten days pooled on the copy | 76.55 % | 77.08 % | +0.5 (nearly all from the first four days) |

At today's cadence only 33, 13, 12, 29 and 11 arrivals a day gain it (0.03-0.07 points); by line the
largest gain is Green-C at +1.1 points over the ten days, nearly all of it from the one-poll days.
It would not move the objective. Its accuracy cost was measured at 88.3 % within 30 s for those gaps
(VALIDATION.md), so it buys nothing at this cadence.

### Is 80 % realistic for this method?

**No, not on weekdays.** The method's ceiling is set by trips it never sees and stops it cannot
anchor, not by confidence: even if every low and missing arrival became usable (+6.0 points, which
would mean accepting arrivals with no vehicle evidence) coverage would be 82.8 %, and the 17.2 points
of stops with no row at all cannot be recovered by any threshold. Weekdays run at 75.8 % (72.9-78.4),
weekends and the holiday at 81.4 %. The 7- and 30-day objectives will sit near 77 % while weekdays
dominate the window and cross 80 % only in a weekend-heavy window. What is not known: how much of the
10.8 % never-seen share (25.4 % on Red) is trips the MBTA did not run, which the denominator should
not count, and how much is trips it ran that the feed did not carry with a trip id. LAMP trip
records (VALIDATION.md) are the only ground truth that separates them.

**Recommendation (not applied): a documented change, in two steps.** (1) Keep the method and the
confidence thresholds as they are (no 180 s change, no cadence change); restate the objective at
**75 %** in SLO.md, METRICS.md and the alarm, with the measured weekday figure (75.8 %, range 72.9-78.4)
next to it, and report weekdays and weekends separately so the weekend value is not averaged away. The
30-day figure of 77.2 % would be met with 2.2 points of margin, and a miss would mean a real change
(a line's never-seen share rising, as Red's did on 1 Dec). (2) Split the never-seen share against LAMP
with the next validation run; if most of it is trips that did not run, change the denominator to
"scheduled trip stops of trips that ran" and restore 80 %. If the target is kept at 80 % instead, expect
the objective to be missed every weekday and the alarm threshold (60 %) to stay the only useful signal.
Limits of this measurement: ten days, of which five weekdays, one holiday, and four on the one-poll
cadence; one production copy; no ground truth for the never-seen trips.

## Never-seen trips against MBTA LAMP, 22 Nov to 1 Dec 2026 (measured 2 Dec)

**Question.** The section above found 10.8 % of scheduled trip stops belong to trips with no reconstructed
row at all (25.4 % on Red) and could not say how much of that is trips the MBTA did not run. This splits
it, using LAMP's record of trips that ran, and recomputes arrival coverage on "trips that ran".

**Access and licence.** LAMP "subway on-time performance" daily Parquet, the same source, licence
(MassDOT Developers License: redistribution allowed with MassDOT acknowledged) and read-only plain HTTPS
download as in [VALIDATION](VALIDATION.md); nothing from LAMP is committed. All ten files (22 Nov to 1 Dec)
exist at `performancedata.mbta.com/lamp/subway-on-time-performance-v1/`; the 1 Dec file was published
2 Dec 22:42 UTC, after the day ended, so every day is complete. The local 26 Nov copy from the 26 Nov
validation run was the partial file and was re-downloaded (1,259,663 bytes, as published). LAMP's schema:
`trip_id`, `service_date` (YYYYMMDD), `route_id` / `branch_route_id`, `direction_id`, `start_time` (seconds),
`stop_timestamp`, `move_timestamp`. **Data provided by the Massachusetts Department of Transportation
(MassDOT) and the MBTA; this project is not affiliated with either.**

**Method.** Our side is the 10-day read-only production copy of the section above, same hours (hours
with a data outage left out), same definition: a scheduled trip with no row in `fct_reconstructed_arrivals`
and no vehicle exclusion. That is 2,629 trips and 45,038 trip stops, 10.76 % of the 418,442 scheduled stops
in the window, the 10.8 % above. Each is placed in one class, in this order:

- **(b) ran, we never captured it:** LAMP has the same service date and `trip_id` with a stop or move
  timestamp.
- **(c) ran under a different trip id:** not (b), and LAMP has one `ADDED-…` trip on the same date, line and
  direction whose `start_time` is within 120 s of ours, matched one to one (1,163 of 1,480 at 0 s; the
  rest within 120 s).
- **(a) LAMP has no record:** neither. No LAMP row with the trip's id at all, and no partner.

| Class | Trips | Trip stops | Share of never-seen stops | Share of all scheduled stops |
| --- | --- | --- | --- | --- |
| (a) LAMP has no record (likely did not run) | 1,060 | 19,366 | 43.0 % | 4.6 % |
| (b) ran, we never captured it | 89 | 1,295 | 2.9 % | 0.3 % |
| (c) ran under a different trip id | 1,480 | 24,377 | 54.1 % | 5.8 % |
| Total | 2,629 | 45,038 | 100 % | 10.8 % |

Trip counts are per service date; the stop count is the figure that matches the coverage section.

**By line (trip stops).**

| Line | Never seen | (a) | (b) | (c) | Trips (a / b / c) |
| --- | --- | --- | --- | --- | --- |
| Red | 17,337 | 5,052 | 453 | 11,832 | 307 / 26 / 821 |
| Green-B | 5,492 | 3,362 | 23 | 2,107 | 147 / 1 / 91 |
| Orange | 5,020 | 900 | 180 | 3,940 | 45 / 9 / 197 |
| Green-D | 4,844 | 2,811 | 50 | 1,983 | 117 / 2 / 81 |
| Green-C | 4,127 | 2,473 | 38 | 1,616 | 131 / 2 / 85 |
| Blue | 3,889 | 1,795 | 414 | 1,680 | 152 / 36 / 141 |
| Green-E | 3,844 | 2,605 | 100 | 1,139 | 115 / 8 / 54 |
| Mattapan | 485 | 368 | 37 | 80 | 46 / 5 / 10 |

**By day (trip stops).**

| Service date | Never seen | (a) | (b) | (c) |
| --- | --- | --- | --- | --- |
| 22 Nov | 3,952 | 764 | 20 | 3,168 |
| 23 Nov | 6,695 | 2,601 | 338 | 3,756 |
| 24 Nov | 3,965 | 2,232 | 120 | 1,613 |
| 25 Nov | 5,525 | 2,233 | 266 | 3,026 |
| 26 Nov | 1,831 | 774 | 37 | 1,020 |
| 27 Nov | 4,922 | 2,128 | 100 | 2,694 |
| 28 Nov | 3,227 | 2,062 | 0 | 1,165 |
| 29 Nov | 3,075 | 1,751 | 84 | 1,240 |
| 30 Nov | 6,406 | 2,644 | 128 | 3,634 |
| 1 Dec | 5,440 | 2,177 | 202 | 3,061 |

**Examples.** (a) Red 22 Nov: trips 81027459 (11:54), 81027460 (12:07), 81027461 (12:20), 81027462 (12:33), all
5 stops or fewer in the window; Green-E 77658455 (22 Nov 13:36); LAMP has no row with those ids. (b) Green-D
77658263 (29 Nov 20:55, 25 stops) and Green-E 77745214 (25 Nov 23:56, 25 stops): full trips LAMP timed.
(c) Red 22 Nov: 81027572 (11:42) ran as `ADDED-1585098399`, 81027573 (11:51) as `ADDED-1585098427`;
Orange 79808174 (22 Nov) as `ADDED-1585100055`; Red 77871025 (30 Nov) as `ADDED-1585118987`.

**What the raw feeds say (our own data, not LAMP).** Of the 1,480 (c) trips, 1,344 (91 %) have the matched
`ADDED-…` id in our own vehicle positions. The vehicle was in the feed and in our capture, under an id that
is not in the schedule, so the reconstruction had nothing to join it to: this is a matching gap in our
pipeline, not missing data. Of the 89 (b) trips, 87 have their own id in our vehicle positions and 55 also the
`ADDED` partner, so most of (b) was seen but not reconstructed (the vehicle positions did not reach a stop
report); LAMP reached one. Of the 1,060 (a) trips, 904 have MBTA predictions in our `trip_updates` and 785 some
vehicle position, yet LAMP has no timed stop for them. That is how a trip looks that the MBTA scheduled and
predicted and then did not run (or ran without a reportable stop), which is the sense of "likely cancelled".

**Coverage on "trips that ran".** Same hours and the classification basis of the section above (its usable
share is within 0.3 points of the SLO's coverage). "Now" is the SLO's current denominator (all scheduled
trip stops); "ran" removes the (a) trips' stops.

| Window | Now | Ran (without (a)) | Seen trips only (without all never-seen) |
| --- | --- | --- | --- |
| All ten days | 76.8 % | **80.5 %** | 86.1 % |
| 7 days, 25 Nov to 1 Dec (the SLO window) | 77.6 % | **81.4 %** | 86.6 % |
| Weekdays (22-25, 27, 30 Nov and 1 Dec) | 75.1 % | 78.8 % | 85.3 % |
| Weekend and holiday (26, 28, 29 Nov) | 81.6 % | 85.1 % | 88.1 % |

By day, "ran": 22 Nov 72.6, 23 Nov 77.0, 24 Nov 82.3, 25 Nov 78.6, 26 Nov 84.9, 27 Nov 80.7, 28 Nov 85.4,
29 Nov 85.0, 30 Nov 79.5, 1 Dec 77.8 %. By line, "ran" (now): Blue 91.3 (87.3), Orange 82.9 (81.8), Green-C
83.0 (78.5), Green-B 82.4 (77.3), Green-E 82.3 (78.8), Mattapan 81.7 (79.9), Green-D 76.7 (73.1), **Red 69.4
(64.2)**. On weekdays Red is 64.4 % ("ran") against 59.1 % now. **Is 80 % met?** On the seven-day
window and the ten days pooled, yes (81.4 and 80.5 %), narrowly; on weekdays, no (78.8 %); on Red, no.

**If the (c) matching were fixed (an estimate, not a measurement).** Counting the (c) trips at the usable
rate of the trips seen on the same line and day would add about 20,500 usable stops: 85.7 % on the "ran"
denominator and **81.7 % on the current denominator**. The assumption is optimistic (a trip carried under an
added id may be seen less completely than a scheduled one), so read it as the size of the prize, not a
forecast.

**Limits.**
1. LAMP is built from the same MBTA vehicle feed, so "LAMP has no record" is evidence that a trip did not
   run, not proof. In 665 of the 1,060 (a) trips an unmatched `ADDED` LAMP trip on the same line and
   direction starts within five minutes of the scheduled window; there are 11,828 `ADDED` trips with a stop
   timestamp, so this is weak evidence, but it means (a) is an upper bound on the trips that did not run.
   If all 665 (13,281 stops) had run, the "ran" figure for ten days falls from 80.5 % to 77.9 %, below 80 %,
   so the 80.5 % is the most favourable reading.
2. (c) is a time-and-line match, not an id match; 1,538 pairs are one to one, 1,480 are used, and 3 % are
   not exact in start time (dt up to 120 s). The 91 % found in our own vehicle positions supports it.
3. LAMP publishes about two days late (the 30 Nov file is dated 2 Dec 02:48 UTC), so a live objective on a
   LAMP denominator would lag and be restated.
4. Ten days, five weekdays; one production copy; the classification basis differs from the SLO's by
   about 1.7 % of stops.

**Recommendation (not applied): keep 80 %, on the current denominator, and fix the matching first.**
1. **Do not restate the target at 75 %.** The 75 % figure would write down a fault of ours: 54 % of the
   never-seen stops (5.8 % of all stops, 11,832 of them on Red) are trips that ran under `ADDED-…` ids our
   reconstruction does not join. The estimate puts the current-denominator figure at about 82 % once they are
   joined, above 80 % with margin, so 75 % is probably a target that is too low for a method that can reach 80.
2. **Do not change the denominator in the live SLO yet.** "Trips that ran" is the cleaner definition and it
   clears 80 % on the seven-day window (81.4 %), but today it rests on a dataset that lags two days, is not
   independent of our feed, and removes at most 4.6 points we cannot show are cancellations (limit 1).
   Publish it as a validation figure (monthly, with the LAMP cross-check in [VALIDATION](VALIDATION.md)),
   not as the objective.
3. **Next step, in order:** (i) join `ADDED-…` trips to the schedule in the reconstruction (same line,
   direction and start time, as done here, with the vehicle's own trip start time, which the feed carries)
   and re-measure; (ii) look at the 87 (b) trips that were in our vehicle positions but gave no row, a smaller
   gap that LAMP closes; (iii) revisit the target only if the fixed figure still sits below 80 % on the
   seven-day window. Until then, keep reporting the figure with its 80 % target as not met and this analysis
   beside it, and keep the 60 % alarm.

If the decision is to act now rather than after the fix, the order of preference is: change the denominator
(81.4 % met, with caveat 1), then 75 %, then keeping 80 % unchanged (which would be missed every weekday).
Scripts: `.local/cov/an5.py` to `an7.py` (git-ignored scratch, run on the production copy and the LAMP files
in `.local/validation/lamp/`).

### Matching `ADDED-…` trips to the scheduled trips they replace: go/no-go analysis (2 Dec 2026)

Step 0 of the design for joining class (c) trips in the reconstruction. **Read-only analysis; no model, test or
schema changed.** Same production copy and LAMP files as above (ten days, heavy rail only: Green and Mattapan
are out of scope for v1, see below). Scripts: `.local/cov/an8.py` to `an11.py` (git-ignored).

**The key is already in our data.** The trip updates we capture carry `route_id`, `direction_id` and
`start_time` for 6,756 `ADDED` trips (5,562 also have vehicle positions). LAMP's `start_time` for the same ids
equals ours in 5,557 of 5,557 cases. No LAMP dependency is needed to match.

**Tolerance.** Scheduled start times are whole minutes. Matching a vehicle-backed `ADDED` trip to a scheduled
trip that has no reconstructed row (same date, line, direction), one to one:

| Start-time tolerance | `ADDED` trips with a candidate | Unambiguous 1:1 to an unseen trip | 1:1 to a **seen** trip (not a replacement) | Ambiguous rows |
| --- | --- | --- | --- | --- |
| 0 s (exact) | 1,358 | **1,080** | 122 | 257 |
| 60 s | 2,332 | 1,110 | 864 | 549 |
| 120 s | 3,288 | 1,135 | 1,479 | 990 |
| 300 s | 5,315 | 456 | 1,844 | 5,671 |

Widening from 0 to 120 s adds 55 matches and about twelve times the collisions with trips we did see, so the
tolerance is **exact**. The ±120 s rule used in the LAMP split above is acceptable for counting but not as a
pipeline rule. All 1,080 exact pairs are heavy rail (Red 731, Orange 200, Blue 149). **Green** `ADDED` trips start
at arbitrary seconds (19:27:29, 06:50:10): four exact candidates in ten days, over 2,000 candidates within
300 s that are mostly trips we did see. **Mattapan** has no exact pairs. Both stay out of scope.

**Precision against LAMP.** Ground truth for "this scheduled trip was replaced" does not exist; the proxy is that
LAMP has **no record under the scheduled id**. A pair is a proxy error when LAMP timed stops for the scheduled
trip itself, so both the scheduled and the `ADDED` trip ran. A second, weaker check compares LAMP's times for the
`ADDED` trip with the scheduled stop times (median absolute difference at most 15 minutes; delays make this
a plausibility check, not truth).

| Line | Pairs | LAMP has no record of the scheduled trip | Precision (Wilson 95 %) | A within 15 min of S's schedule |
| --- | --- | --- | --- | --- |
| Red | 731 | 714 | 97.7 % (96.3-98.5) | 92.3 % |
| Orange | 200 | 191 | 95.5 % (91.7-97.6) | 98.5 % |
| Blue | 149 | 122 | **81.9 %** (74.9-87.2) | 62.5 % |
| All | 1,080 | 1,027 | 95.1 % (93.6-96.2) | |

The exact rule alone is **below the proposed 98 % bar overall and on every line**, and Blue is clearly not
usable: nearly one pair in five is a scheduled trip that also ran.

**The CANCELED guard.** The proposed guard is that the scheduled trip is marked canceled or absent in our
captured trip updates. Findings:
- Our captured `trip_updates` keep only the **stop-level** relationship (`gtfs_rt.py` reads
  `stop_time_update.schedule_relationship` and drops `trip.schedule_relationship`): the only values in ten days
  are `SCHEDULED` (21.0 M rows) and `SKIPPED` (562 k). There is no `CANCELED`. A canceled trip with no stop
  updates produces no row, so "absent" is the only signature our curated data can show.
- Raw check, so the curated drop is not hiding it: for all 53 LAMP-collision pairs and a random 150 of the
  other 1,027 (seed 7), I read the raw GTFS-realtime trip-update capture nearest 5 minutes before the scheduled
  start and decoded the **trip-level** relationship of the scheduled id. **No `CANCELED` in 203 pairs**: the
  trip is `SCHEDULED` (62) or not in the feed (141). The MBTA subway feed does not signal these trips as
  canceled; it just stops carrying them or never predicts them.

| Guard (scheduled trip S) | Pairs kept | Precision (LAMP proxy) | Red | Orange | Blue |
| --- | --- | --- | --- | --- | --- |
| none (exact start, unambiguous) | 1,080 | 95.1 % | 97.7 % (731) | 95.5 % (200) | 81.9 % (149) |
| S absent from all captured trip updates of its day | 33 | 97.0 % | 100 % (23) | 90.0 % (10) | none |
| S absent, or at least half its stops `SKIPPED` | 430 | 97.2 % | 97.7 % (309) | 88.6 % (35) | 98.8 % (86) |
| S absent from the raw feed 5 min before its start (estimated from the sample) | about 770 | about 95 % | 97.7 % | 95.3 % | 87.8 % |
| S's predictions end by 5 min after A's first position | 689 | 96.7 % | 98.1 % (422) | 96.4 % (169) | 90.8 % (98) |
| **S has no vehicle position of its own id in our captures** | **316** | **99.7 %** (98.2-99.9) | **100 %** (277; 98.6-100) | 97.3 % (37) | 100 % (2) |

So the CANCELED idea does not work as a confirming signal: it never occurs, "absent" is both rare in the
curated data (33 pairs) and not discriminating in the raw feed (71 % of non-collisions against 64 % of
collisions), and "mostly SKIPPED" adds 3,000 pairs of nothing in precision. The one guard that clears the bar is
**the scheduled id was never carried by any vehicle**: if a vehicle did report S's own id, S was at least
partly running and the `ADDED` trip is more likely a second run than its replacement (764 of the 1,080 pairs
have such positions, in 752 of them on a different vehicle from the `ADDED` trip's). **Corrected on 3 Dec: those
counts looked for the id on any day, and subway trip ids repeat across service days; on the pair's own day it is
39 pairs, and the guard has to be read per day ([below](#own-id-vehicle-positions-of-the-replaced-scheduled-trips-where-each-one-disappears-3-dec-2026)).**

**Recall and coverage with the guards.** Of LAMP's 1,159 heavy-rail class (c) trips (the ±120 s count), the
exact rule pairs 1,014 (87 %): Red 703 of 821, Orange 191 of 197, Blue 120 of 141. Coverage upper bound (the
matched stops at the usable rate of the seen trips on the same line and day, ten days, same basis as above):

| Rule | Matched stops | Coverage now → upper bound, all lines | Red | Orange | Blue |
| --- | --- | --- | --- | --- | --- |
| exact start, unambiguous | 16,653 | 76.8 → **80.2 %** | 64.2 → 77.4 | 81.8 → 86.7 | 87.3 → 91.4 |
| exact start + S never carried by a vehicle | 3,805 | 76.8 → **77.5 %** | 64.2 → 67.7 | 81.8 → 82.7 | 87.3 → 87.4 |

Hold-out (no parameters were fitted; the guards are binary and were chosen after looking at the same ten
days, so this is a consistency check, not a test): precision of the exact rule 94.9 % on 22-26 Nov (664 pairs)
and 95.4 % on 27 Nov-1 Dec (416); of the never-carried guard 99.7 % (287 pairs) and 100 % (29), a split too
unbalanced to say more.

**Result: no-go for the rule as proposed; a narrow go is possible, but it does not move the target
decision.**
1. Exact start time, one to one, is the right tolerance, but on its own it is 95.1 % precise (Blue 81.9 %)
   against a 98 % bar. Do not build it without a guard.
2. CANCELED is not available and not informative; drop it from the design.
3. "S never carried by a vehicle" reaches 99.7 % (Red 100 %), but keeps 29 % of the pairs and lifts ten-day
   coverage by only about 0.7 points (Red +3.5, Orange +0.9, Blue +0.1). The headline gain of the exact rule
   (up to 80.2 %) is mostly the 764 pairs this guard removes, which are the doubtful ones.
4. The Blue pairs look like extra trains that share a scheduled start time rather than replacements (62.5 %
   within 15 minutes of the schedule); Blue should be excluded even if the rule goes ahead.
5. Open question that decides whether to go further: why 764 never-reconstructed scheduled trips have positions
   under their own id on a different vehicle. If those are the real runs mislabeled in our `int_vehicle_stop_events`
   (for example stale or reassigned positions), fixing that is a larger and cleaner gain than matching `ADDED` ids.
   Answering it needs the observations themselves (read-only, same copy) and is not part of this step.

**(Superseded by the 3 Dec investigation below: with the guard read per service day the safe rule keeps 1,041 of the 1,080 pairs at 98.7 % and the ten-day upper bound is 80.0 %.)** Consequently the recommendation above (keep 80 % on the current denominator, conditional on the matching fix)
should be read as **conditional on step 5**: with the safe rule the expected gain is about 0.7 points ten-day and
the weekday figure stays near 75 %. Nothing is changed in the pipeline; the design and plan wait for the Release 3
sign-off.

### Own-id vehicle positions of the replaced scheduled trips: where each one disappears (3 Dec 2026)

Read-only, on the same 1 Dec copy of production (`int_vehicle_stop_events`, `fct_reconstructed_arrivals`,
`stg_vehicle_positions`) and the LAMP files for 22 Nov to 1 Dec. Question: of the 1,080 exact-start `ADDED`
pairs (scheduled trip S never reconstructed, `ADDED` trip A), 764 were said to have vehicle positions under S's own
id. Why is S not reconstructed from them?

**The 764 was a measurement error, mine.** The earlier query counted vehicle positions whose `trip_id` equals S's id
on any day. MBTA subway trip ids repeat across service days (the same weekday id returns on 1 to 5 other days of the
ten), so most of those positions belong to other days' runs of the same id. Counted on the pair's own service date
(the day derived from `event_ts` as dbt does it, ET with the 3 a.m. cutoff) the figure is **39 of 1,080**.

**Trace of the 1,080 frozen pairs** (service date, S, A, line, start time, vehicles in
`.local/cov/an12_reason.parquet`, git-ignored; the stages are the models' own: raw positions, then
`not is_stale_position` and `event_ts` present, then de-duplication on (vehicle, trip, event time), then
`int_vehicle_stop_events` with its `exclusion_reason`, then run segmentation, then `fct_reconstructed_arrivals`'
stop matching). The first stage at which S has nothing left, with a reason code:

| Code | First stage where S disappears | Reason | Pairs | Red | Orange | Blue |
| --- | --- | --- | --- | --- | --- | --- |
| R0 | raw positions | no position under S's id on any of the ten days | 316 | 277 | 37 | 2 |
| R1 | raw positions | S's id appears only on other service days (1 to 5 of them); none on its own day | 725 | 440 | 159 | 126 |
| R2 | stale filter | positions exist on the day, all flagged `is_stale_position` (a parked vehicle repeating S's id) | 10 | 7 | 3 | 0 |
| R5 | stop matching | 1 to 4 usable observations survive de-duplication and `int_vehicle_stop_events` (`exclusion_reason` null, one segment) but the observed stretch is one point (0 m): no scheduled stop lies inside it, so no arrival row is produced | 29 | 7 | 1 | 21 |

R3 (lost between staging and `int_vehicle_stop_events`) and R4 (an `exclusion_reason`: `added_trip`,
`unscheduled_trip`, `no_shape`, `off_shape`) occur for **none** of the pairs. No pair is lost by the model's
exclusion rules: each is absent from the raw feed, filtered as stale, or too short to span a stop.

**The 752 "different vehicle" cases.** Reproduced on the frozen pairs, 731 of the 764 have no vehicle in common
with A (the earlier 752 is not reproducible from the frozen set; I use 731). By code: R1 695 of 725, R2 7 of 10,
R5 29 of 29. For R1 the comparison is meaningless, because S's positions are from other days' runs. The 39 same-day
cases are the only real ones:
- **R5, 29 pairs (21 Blue):** a different vehicle reports S's id for one to four positions at or near the origin
  and then the id disappears, while another vehicle runs as A. This reads as a train assigned S while waiting
  at the terminal and replaced before departure (reassignment), not as a second run of S.
- **R2, 10 pairs (7 Red):** one stale position (a single timestamp 01:05 to 02:01 the night after the service day,
  hours after S's start, repeated by 2 to 132 captures) of a parked vehicle that still carries S's id, while A runs.
  A stale position, not a second run.
- Two real runs of the same id, an id collision with another vehicle and a vehicle running S under A's id are not
  distinguishable from our positions alone; none of the 39 shows two sequences running along the shape under S's id.

**Against LAMP, all 39 are collisions:** LAMP has timed stops for S's id in all 39 (29 + 10), so S did run in
LAMP's record although our positions show almost nothing. The 53 collisions of Step 0 are these 39, 13 pairs
where S's id is on other days only (R1) and 1 with no positions at all.

**Five concrete cases** (times ET, from `stg_vehicle_positions`):
1. Red, 23 Nov, S 77871258 (start 05:18), A `ADDED-1585100879`: A ran on R-548CBDCB from 05:19:26 to 06:08:46 (50
   positions, stop sequence 10 to 220). S's id has one stale position (STOPPED_AT at sequence 1, event time 01:36:47 the next night,
   hours after S's start) on R-548CD4B3, repeated by 33 captures (R2). LAMP has S.
2. Blue, 22 Nov, S 78878136 (start 00:24), A `ADDED-1585100576`: A ran on B-548CCCC2 from 00:12:57 to 00:42:51 (32
   positions). S's id has two positions on B-548CCCA4 at 00:21:12 at sequence 1 (R5, span 0 m). LAMP has S.
3. Red, 26 Nov, S 77929130 (start 08:25), A `ADDED-1585108376`: S's id has one position on R-548CDD4F at 08:21:19
   (sequence 50, IN_TRANSIT_TO); A ran on R-548CE031 from 08:23:12 to 09:04:40 (43 positions) (R5).
4. Red, 23 Nov, S 77871055 (start 08:47), A `ADDED-1585101783`: S's id has no position on 23 Nov; it appears on
   24 Nov (39 positions, R-548CD5BD, 08:46:59-09:25:06) and on 1 Dec (14, R-548CF608, 09:02:17-09:06:35). A ran
   on R-548CB895 from 08:42:05 to 09:30:09 (R1: the id of another day, not a second run).
5. Orange, 25 Nov, S 77798456 (start 15:12), A `ADDED-1585107286`: S's id has one position on O-548CD5C9 at 15:15:14;
   A ran on O-548CD098 from 15:20:09 to 15:55:14 (R5).

**Is there a safe pipeline fix for the own-id positions? No.** Nothing is recoverable: 1,041 pairs have no position
under S's id on the day (R0, R1), 10 only stale ones, and the 29 R5 trips have a single point each, which cannot
place an arrival (reconstruction needs a stretch with a stop inside it). Lowering the span rule would invent arrivals
from one position. Own-id handling in `int_vehicle_stop_events` is not where the 11 % goes.

**What the investigation does change: the guard of Step 0 was date-blind.** "S was never carried by a vehicle"
should be "S has no position under its own id on its service date". Same ten days, the same LAMP proxy
(precision = LAMP has no timed stops under S's id):

| Guard | Pairs | Precision, all | Red | Orange | Blue |
| --- | --- | --- | --- | --- | --- |
| none | 1,080 | 95.1 % | 97.7 % (731) | 95.5 % (200) | 81.9 % (149) |
| S has no own-id position on any day (Step 0) | 316 | 99.7 % | 100 % (277) | 97.3 % (37) | 100 % (2) |
| **S has no own-id position on its service date** | **1,041** | **98.7 %** (Wilson 97.8-99.2) | **99.6 %** (717; 98.8-99.9) | 97.4 % (196; 94.2-98.9) | 95.3 % (128; 90.2-97.8) |

The pairs added by reading the guard per day are the 725 R1 pairs: 712 of 725 (98.2 %) are precise. Hold-out
(consistency only; the guard is a bug fix of the Step 0 definition, but it was still found after looking at
the same ten days): 98.1 % on 22-26 Nov (630 of 642) and 99.5 % on 27 Nov-1 Dec (397 of 399).

Coverage upper bound (ten days, matched stops at the usable rate of seen trips on the same line and day; an
upper bound, not a forecast):

| Scope with the per-day guard | Matched stops | Coverage now → upper bound, all lines | Red | Orange | Blue |
| --- | --- | --- | --- | --- | --- |
| Red only | 10,671 | 76.8 → **78.9 %** | 64.2 → 77.1 | unchanged | unchanged |
| Red and Orange | 14,591 | 76.8 → **79.7 %** | 64.2 → 77.1 | 81.8 → 86.6 | unchanged |
| Red, Orange and Blue | 16,103 | 76.8 → **80.0 %** | 64.2 → 77.1 | 81.8 → 86.6 | 87.3 → 90.8 |

**Decision.**
- **Own-id positions in the pipeline: drop.** There is nothing to fix there; document it (this section).
- **Joining `ADDED` trips with the per-day guard: fix, scoped by line.** Red clears the 98 % bar (99.6 %) and
  carries most of the gain (64.2 → 77.1 on the line, 76.8 → 78.9 % overall). Orange (97.4 %) and Blue (95.3 %) do
  not clear it on their own; take them only if the bar is relaxed to the all-lines 98.7 %. Green and Mattapan
  stay out of scope.
- The recommendation above ("keep 80 % on the current denominator, fix the matching first") stands, and its
  premise is now met for Red: with Red only the ten-day bound is 78.9 %, so 80 % is reachable only with all three
  lines, and the weekday figure stays below it.
- Design and plan (`/Users/akshay/.claude/plans/giggly-painting-wand.md`) still need the guard replaced by
  the per-day one and the 98 % bar applied per line before any build; no model, test or schema change was made.

## The Blue midday gap (1-3 Dec): where the scheduled trips disappear (3 Dec 2026)

Question: is the recurring Blue midday gap (and the Orange dip) our pipeline or the MBTA, and does Tuesday's
"Blue ran 25-40 minutes late" hold? Read-only. 1 Dec comes from the ten-day production copy (`prod_cov_qc`, rebuilt
through 1 Dec 19:39Z); 2 and 3 Dec from the curated vehicle-position, trip-update and alert Parquet in the raw bucket
(14:00 to 18:59Z, read-only), classified against the Tuesday timetable (Blue trip ids are the same on every weekday and
the hourly stop counts are identical on 24 Nov and 1 Dec: no service change on 1 Dec). Scripts `.local/cov/bl*.py`.

**What the gold table says** (`agg_actual_deviation_hourly`, Blue, arrivals / scheduled trip stops):

| ET hour | 1 Dec | 2 Dec | 3 Dec |
| --- | --- | --- | --- |
| 09:00 | 266 / 309 | 300 / 309 | 124 / 309 |
| 10:00 | 141 / 237 | 215 / 237 | **0** / 237 |
| 11:00 | **0** / 222 | 100 / 222 | **0** / 222 |
| 12:00 | 135 / 219 | 208 / 219 | **0** / 219 |
| 13:00 | 227 / 231 | 228 / 231 | 124 / 231 |

So the gap is not "zero 10:00 to 12:00 on all three days": 1 Dec has one zero hour, 2 Dec none (11:00 is 45 %), 3 Dec three.
Orange on 3 Dec: 80, 42, 30 and 42 % at 10:00 to 13:00. Capture was complete in every one of these hours (60 of 60 runs, no gap).

**Day 1 Dec, Blue 10:00 to 12:59 ET: where each scheduled trip disappears.** 63 scheduled trips; 30 reconstructed under their own id.
The other 33 have **no vehicle position under their own id on the service date** and **every one of their trip-update
rows is SKIPPED** (the feed's cancellation: 228 or 240 rows each, all stops). First stage: **raw positions**, reason
"cancelled by the MBTA", not a pipeline stage. Of the 33:

| Outcome | Trips |
| --- | --- |
| A `ADDED-…` trip with the same direction and the exact same start time ran the route (observations present, 714 stop events at 11:00 and 12:00, excluded as `added_trip` in `int_vehicle_stop_events`) | **22** |
| No replacement with that start time (11:43 to 12:22 ET starts) | 11 |

At 11:00 ET 1,002 of 1,440 Blue positions (70 %) carried an `ADDED-…` id, at 12:00 531 (37 %); 41 `ADDED` Blue trips for the day, 17 of
them running 11:05 to 12:45 ET, each one vehicle for about 30 minutes (85 to 112 positions, one vehicle). For the 22, the stage where the
trip disappears from our metrics is therefore `int_vehicle_stop_events` (exclusion `added_trip`, by design) and the cause is the MBTA
cancelling the scheduled trip and running its replacement under a new id.

**Examples (1 Dec, ET).** Scheduled 78879156 (10:33, direction 0): 228 trip-update rows all SKIPPED, 0 positions; `ADDED-1585121832` started
10:33:00 in the same direction, positions 11:08:17 to 11:40:12 on one vehicle. Scheduled 78879133 (10:38, direction 1) and
`ADDED-1585121850` (10:38:00; positions 11:12:39 to 11:40:22). Scheduled 78879165 (11:04, direction 1) and `ADDED-1585121922`
(11:04:00; 11:48:47 to 12:16:20). Unreplaced: 78879151 (11:43, direction 1), 78879101 (11:45, direction 0): cancelled, no run.

**Day 3 Dec (the alarm).** MBTA alerts were active: Blue 1048782 "Delays of about 10 minutes due to a disabled train at Airport"
(10:20 to 13:22 ET) and Orange 1048772 "Delays of about 15 minutes due to a signal problem between Wellington and Assembly"
(09:55 to 14:58 ET), both `OTHER_EFFECT`, so neither is a service disruption in `int_disrupted_line_hours`. Blue trips starting 10:00 to 13:00 ET (56):

| Class | Trips |
| --- | --- |
| Cancelled (all stops SKIPPED, no positions) | 20 |
| Own id with positions | 26 (plus 1 that also has a same-start `ADDED`) |
| No own positions; `ADDED` with the same start | 1 |
| No own positions, no cancellation, no replacement | 8 (unexplained) |

The 26 trips that ran under their own id arrived a **median 5,090 s (10:00 starts) and 5,633 s (11:00 starts) after the timetable** (p90
5,478 and 5,919 s), 14 of 14 and 11 of 11 over 3,600 s. The hourly table calls a deviation over an hour "more likely a wrong trip match than a
late train" and leaves it out: 54 + 87 + 60 + 97 arrivals at 10:00 and 11:00. Whether these trains were 85 minutes late or carried the ids of
earlier, cancelled trips cannot be told from the feed; either way the alert's "10 minutes" understates it. Orange 3 Dec (trips starting 11:00 to 13:59):
28 own id (median +1,948 s at 11:00 and +1,085 s at 12:00, back to +86 s at 13:00), **19 replaced by an `ADDED` trip with the exact start**, 9 cancelled,
3 predictions only. Orange on 2 Dec was normal (57 own, 2 replaced).

**Is it our pipeline or the MBTA?** The cause is the MBTA (cancelled trips, replacement `ADDED` runs, large delays). What turns it into a coverage hole
is two of our rules working as designed: `ADDED-…` observations are excluded (`added_trip`), and deviations over an hour are not counted. Neither is a
fault; the dip is real thin coverage of a disrupted service, and it is also why the day-level number looks worse than the service was.

**Does Tuesday's explanation hold?** Half. "Blue ran 25-40 minutes late" is right for 09:00 and 10:00 ET on 1 Dec (the gold medians are +1,490 and
+2,330 s). "So the 11:00 hour was not reconstructed" is wrong: 11:00 is zero because its scheduled trips were cancelled and 12 of the 18 unseen
trips starting that hour had an `ADDED` replacement that we exclude. Corrected in the text above.

**Is there a safe fix?** Yes, and it is the `ADDED` join already planned, with a stronger guard that these days supply for free. Requiring that the scheduled
trip's trip updates are **all SKIPPED** (the cancellation) on top of "no own-id position on its service date" and the exact start time, the ten-day
precision against LAMP is **386 of 386 (100 %)**: Blue 85 of 85, Orange 22 of 22, Red 279 of 279; the 14 LAMP collisions that remained under the
per-day guard alone (Blue 6, Orange 5, Red 3) all have scheduled trips that were not cancelled, so the cancellation signal removes every one. The cost is
recall: 386 of the 1,041 per-day-guarded pairs qualify, so the ten-day coverage upper bound is **77.7 %** (from 76.8 %: Blue 87.3 to 89.6, Orange
81.8 to 82.4, Red 64.2 to 67.7) against 80.0 % for the per-day guard alone. Same caveats as before: an upper bound, chosen after looking at the same ten
days (no separate hold-out for the SKIPPED guard), Green and Mattapan out of scope. On 1 Dec Blue 11:00 it would recover 12 of the 18 unseen trips starting in the hour (the exact-start replacement exists) and 22 of the 33 over 10:00 to 12:59,
so that hour would no longer read zero; the size is bounded by the usable rate of seen trips that day. It does not touch
3 Dec's delayed own-id trips (the hour cut) or the 11 cancelled trips without a run.

**Decision (proposed, not built):** *fix, scoped*, in two steps: (1) the join with the strict guard (cancelled scheduled trip, no own-id position that day, exact start,
one to one) for Red, Orange and Blue; the 98 % bar is met on every line, and the looser per-day guard is not needed for v1; (2) separately, decide whether
`OTHER_EFFECT` alerts that say "Delays" should count as disruption (a classification change, not a metric change). No model, test or schema change has been made. The
Accepted 3 Dec: X4 treats the 3 Dec alarm as explained; the 8 Blue trips stay unexplained.
