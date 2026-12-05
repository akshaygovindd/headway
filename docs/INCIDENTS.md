# Production incidents

Technical incidents found while bringing the pipeline up in AWS: what was seen, why, what changed,
and what now prevents a repeat. Newest last.

## Scheduler input placeholder not substituted

- **Symptom:** the ingest Lambda received the literal text `<aws.scheduler.scheduled-time>` as
  `scheduled_at`, so runs were stamped with a value that does not parse.
- **Root cause:** the schedule input was built with Terraform `jsonencode()`, which escapes `<`
  and `>` as `<` / `>`; EventBridge Scheduler only substitutes the placeholder when it is
  written literally.
- **Fix:** the input is a literal string in `infra/main/scheduler.tf`. Ingest also falls back to
  the current minute, with a warning, when `scheduled_at` cannot be parsed.
- **Guard:** `tests/unit/test_handler.py` covers the literal placeholder and a missing value.

## Lambda asynchronous retries

- **Symptom:** failed invocations were re-run automatically, so one scheduled minute could produce several runs.
- **Root cause:** Lambda retries failed asynchronous invocations (twice by default) and
  EventBridge Scheduler has its own retry policy; the pipeline functions are not safe to re-run
  blindly and the next scheduled run replaces a missed one anyway.
- **Fix:** `maximum_retry_attempts = 0` on every schedule and on the curate, static and transform
  functions' event invoke config.
- **Guard:** `tests/unit/test_scheduler_config.py` fails if a schedule lacks the zero-retry policy.

## Static GTFS load timeout

- **Symptom:** the static Lambda ran past 300 s without finishing.
- **Root cause:** the full feed was loaded row-wise and unfiltered; only afterwards was it reduced
  to the subway routes in scope.
- **Fix:** tables are streamed with `pyarrow.csv`, typed by their curated schema and filtered to
  the in-scope routes before further work; the load takes 2.5 s.
- **Guard:** `tests/unit/test_curate_static.py`.

## DuckDB home and extension directories

- **Symptom:** dbt could not start in Lambda: it failed while connecting and installing the
  `httpfs` extension.
- **Root cause:** the Lambda root filesystem is read-only and `HOME` is unset, so DuckDB's
  default home (`~/.duckdb`) and extension directory are not writable. dbt-duckdb installs
  extensions right after connecting, before profile `settings` apply.
- **Fix:** `HOME` defaults to `/tmp`, and the profile passes `home_directory` and
  `extension_directory` as connect-time `config_options`; extensions are baked into the image.
- **Guard:** the image smoke test (`make images-smoke`) runs the handler under Lambda conditions:
  read-only root, writable `/tmp` only, `HOME` unset.

## Missing /dev/shm

- **Symptom:** dbt failed on startup with an `OSError` (`ENOENT`) creating a lock.
- **Root cause:** Lambda has no `/dev/shm`, so POSIX semaphores (`sem_open`) cannot be created and
  dbt's `multiprocessing` locks fail.
- **Fix:** when a semaphore cannot be created, the handler substitutes thread locks (dbt runs in
  one process).
- **Guard:** the image smoke test; the patch only applies when a semaphore genuinely fails.

## A failing test skipped the gold models

- **Symptom:** one failing dbt test and the aggregate models downstream of it were missing from
  gold, with no error.
- **Root cause:** `dbt build` skips every model downstream of a failed test.
- **Fix:** models are built without tests (`dbt build --exclude resource_type:test`) and tests run
  as their own step; failures are counted and logged, and the export continues.
- **Guard:** `test_test_failures_do_not_block_export` in `tests/unit/test_transform_handler.py`.

## MotherDuck extension directory was read-only

- **Symptom:** the publish step failed loading the `motherduck` extension.
- **Root cause:** the extension downloads its implementation when it loads, into the extension
  directory; the baked directory sits in the read-only image.
- **Fix:** at start-up the baked extensions are copied to `/tmp/duckdb_extensions` once per
  container and every connection (dbt profile, publish) uses the copy.
- **Guard:** `assert_extension_dir_writable` runs in the image smoke test;
  `test_prepare_extension_dir_copies_baked_extensions_once`.

## DuckDB version not supported by MotherDuck

- **Symptom:** the publish step failed with "not yet supported ... We recommend DuckDB v1.5.6"
  on DuckDB 2.0.1.
- **Root cause:** the `motherduck` extension only loads on the engine versions MotherDuck
  supports, which lag the newest DuckDB.
- **Fix:** `duckdb==1.5.6` is pinned in the dbt environment and the root environment; the image
  bakes extensions for that version.
- **Guard:** the image build asserts the version; `tests/unit/test_dockerfiles.py`.

## JSON timestamps typed differently across DuckDB versions

- **Symptom:** manifest timestamps were typed differently under DuckDB 1.5 and 2.0, and a
  null-check test failed on 1.5 with a syntax error.
- **Root cause:** `read_json_auto` infers `...Z` strings as naive `TIMESTAMP` on 1.5 and
  `TIMESTAMPTZ` on 2.0. A related macro rendered `where ()` for a test with no `where` config,
  which 1.5 rejects.
- **Fix:** columns are declared explicitly (`TIMESTAMPTZ`), and the curated manifests/quarantine
  Parquet carries an explicit UTC schema; the test macro no longer takes a `where` argument.
- **Guard:** `tests/unit/test_dbt_macros.py`; `tests/unit/test_curate_meta.py` checks the Parquet
  schema.

## Transform scaling over S3 views, and overlapping runs

- **Symptom:** a trivial dbt test took 50-110 s with one day of data, and the transform
  approached its timeout. A manual run overlapping the scheduled one doubled the load.
- **Root cause:** realtime staging models were views over S3, so every downstream model and test
  re-scanned the files, and run manifests were one raw JSON object per run (116,845 S3 requests in
  the benchmark). Nothing prevented two transform runs at once.
- **Fix:** staging and intermediate models are tables (`s3_load` builds once); manifests and
  quarantine are also curated as hourly Parquet (143 requests); a run takes an S3 lock object
  with a conditional put (stale after 15 minutes); the function timeout is 900 s and each step is
  timed.
- **Guard:** the lock tests in `tests/unit/test_transform_handler.py`; per-step timings in the
  summary line; `scripts/bench_transform.py` for regressions.

## Duplicate deliveries

- **Symptom:** three dbt tests failed on production data: `unique_grain` on `stg_manifests`
  and on `int_captures` (3 duplicate `capture_id`s each) and on `fct_stop_predictions`
  (1,444 duplicate rows from the join).
- **Root cause:** EventBridge Scheduler delivers at least once. For the minute 2026-11-22T16:35Z
  four runs wrote manifests; two started 0.35 s apart and shared every `capture_id` (same fetch
  second, same payload). The manifest key was derived from each run's own id, so nothing stopped
  both from writing, and `stg_manifests` deduplicated only on `run_id x capture_id`.
- **Fix:** the manifest key is derived from the scheduled minute and written with a conditional
  create (`IfNoneMatch='*'`). The delivery that loses writes a duplicate-delivery record under
  `manifests/<city>/duplicates/`, logs it and returns normally. Curation flags those records in
  the manifests table and never curates their captures. `stg_manifests` keeps the earliest
  `fetched_at` per `capture_id` (ties: lowest `run_id`); `agg_pipeline_health` reports
  `duplicate_delivery_count` and `agg_quality_checks_hourly` has a `duplicate_deliveries` check
  (warn 1, fail 5 per hour).
- **Guard:** concurrent-delivery tests in `tests/unit/test_capture.py` and
  `tests/unit/test_handler.py` (one manifest plus one record); the e2e run contains both a history
  twin and a flagged record; `unique_grain` tests stay on.

## Cost report connection conflict

- **Symptom:** the cost step logged `ConnectionException: Can't open a connection to same database
  file with a different configuration than existing connections`, and `cost_daily.parquet` was not
  written.
- **Root cause:** dbt-duckdb keeps its read-write connection to `/tmp/headway.duckdb` open for the
  life of the process; the cost step opened the same file read-only, which DuckDB refuses within
  one process.
- **Fix:** the handler closes dbt's connection (`release_dbt_connections`) before the cost step
  opens the file. The report still only runs on the first transform run at or after 06:00 UTC.
- **Guard:** `test_cost_reads_the_database_dbt_still_holds_open_after_release` reproduces the
  conflict and the release; `test_cost_report_is_written_after_dbt_connections_are_released`
  pins the order.

## Ingest Lambda memory underestimated

- **Symptom:** after the four-poll deploy the ingest function's REPORT lines showed
  `Max Memory Used: 114 MB` of 128 MB (89 %) on single-poll runs that took 4 to 6 s.
- **Root cause:** the function was sized at 128 MB from ADR-014's local smoke, which measured
  60 to 70 MB resident. That figure leaves out the Lambda runtime's own overhead, so it
  understated what Lambda reports by roughly 45 MB.
- **Fix:** within minutes the function went back to 256 MB. It now uses 127 to 128 MB (50 %) and
  a run takes 2.5 s. ADR-014 and MEASUREMENTS.md carry the numbers.
- **Guard:** `make ingest-smoke` now fails when the peak exceeds 50 % of the configured memory
  (`--limit-mb` defaults to 128, half of the 256 MB function; the smoke runs under a 256 MB
  container limit), so a measurement taken without runtime overhead cannot approve a size again.

## Elementary history not persisted: S3 AccessDenied

- **Symptom:** the transform logged `could not persist the Elementary history`:
  `AccessDenied` for `s3:ListBucket` on `headway-raw-381232271655`, for the Elementary state
  prefix. The run itself succeeded (the step never raises), but the anomaly test history was not
  appended, so it would not have survived the container.
- **Root cause:** the state module keeps its tables under `state/<folder>/` (`transform_runs`,
  `elementary_test_results`, `elementary_data_monitoring_metrics`). The transform role only
  listed, read and wrote `state/transform_runs/`; the Elementary folders were added later
  without a matching policy change.
- **Fix:** the transform policy takes one list of state prefixes (`transform_runs` and
  `elementary_*`) and uses it for the `s3:ListBucket` prefix condition, `s3:GetObject` and
  `s3:PutObject`. Terraform validates; it ships with the Release 2 deploy, not yet applied.
- **Guard:** `tests/unit/test_transform_state_iam.py` checks that every folder of every persisted
  state table is covered for list, get and put, and that the state module uses no other S3 action.

## images-smoke flaky: leaked moto servers and host sleep

- **Symptom:** `make transform-smoke` failed now and then in Phase 3.5 and passed on retry. Five
  fresh runs on 2026-11-24 all passed, but one took 1007 s instead of 135 s.
- **Evidence:** after those runs, `ps` showed about 40 `moto.server` processes, the oldest from
  the previous Monday, each holding a port in 9800-9949. The script picked `9800 + RANDOM % 150`,
  started moto with its output discarded, and only waited for *something* to answer on the port.
  With a quarter of the range taken, a pick often hit an old server: the new one failed to bind
  unseen, the wait succeeded against the old one, and the run used its leftover buckets and
  history (the history-immutability and `history_written > 0` checks then fail). The leak is
  from the exit trap, which killed the `uv run` wrapper and not the server under it. The 1007 s
  run matches `pmset -g log`: the Mac idle-slept for 874 s in the middle of it; a second sleep
  later made the 900 s request timeout fire (curl exit 28).
- **Root cause:** the smoke trap leaked a moto server per run and the port choice and readiness
  check could not tell a fresh server from a stale one. Host sleep was a separate cause of
  stalls. Not a product bug: nothing in the image changed.
- **Fix (`scripts/smoke_image.sh`):** moto starts as the python process itself on a port the OS
  confirms free, so the trap kills the real server; the run fails if moto does not start or
  already holds buckets; the emulator wait fails instead of falling through; curl has timeouts;
  the script re-runs itself under `caffeinate -i`; and a preflight needs 6 GB free disk and 3 GB
  Docker memory. Stale servers were killed by hand once.
- **Also:** the smoke now runs the `analyst_examples.json` export step (it was untested) and
  reads the object back from S3.
- **Guard:** the checks above are in the script, so a leaked server or stale state fails fast
  with its cause.

## Transform out of memory at the account memory cap

- **Symptom:** the hourly transform failed with `Runtime.OutOfMemory` at 02:20 UTC on 25 Nov
  (`headway-transform-errors`). The `Max Memory Used` of the previous runs had been 3005-3006 MB
  of the 3008 MB limit.
- **Timeline (UTC):** the runs before 25 Nov 02:20 finished at 3005-3006 MB with no alarm (the
  limit was not far enough off to look like a problem and nothing watched memory); 02:20 the run
  hit the limit and was killed; the account cannot be given more than 3008 MB per function, so the
  limit could not be raised; the fix and guard below were built the same day and not deployed from
  this change (they are in production: the running function's environment holds the DuckDB memory limit,
  thread count and spill cap, read on 3 Dec).
- **Root cause:** no DuckDB memory limit anywhere. DuckDB sizes itself from the host's RAM, not
  the function's cgroup, so each connection (dbt's, plus about 16 more in the transform package)
  was allowed about 80% of the host and four dbt threads built every table in memory. Two things
  grew the working set: the 7-day window (`LOOKBACK_DAYS`) filled up, and Release 2 quadruples
  vehicle rows (ADR-014). The account's 3008 MB cap removed the usual escape of a bigger function.
  Python added to it: the forecast serving features were read whole into a DataFrame, history and
  state objects were read whole into bytes, and the Elementary report runs in the same process.
- **Fix:** every connection goes through `headway_transform.duckdb_limits.connect`
  (`memory_limit` 1500 MB, 1 thread, spill to `/tmp/duckdb_spill`, 8 GB spill cap,
  `preserve_insertion_order=false`; all from `HEADWAY_DUCKDB_*` environment variables, the same
  in the dbt `lambda` profile); transform ephemeral storage 4096 to 10240 MB; forecast scoring in
  chunks with per-slot partial sums; history and state objects streamed to and from disk. The run
  reports `peak_memory_mb`, `step_peak_mb` and `spill_peak_mb`. Measured with `scripts/measure_transform.py`: before, the unbounded setting was killed at the 3008 MB
  limit in 5 s on the real data, and 2200 MB / 2 threads still peaked at 97%; after, real data peaks at
  2052 MB (68%) in 67 s and a synthetic 7-day window with 4x vehicle sampling at 2331 MB (77.5%) in 172 s
  (the numbers are in
  [MEASUREMENTS.md](MEASUREMENTS.md#transform-memory-under-the-account-cap).
- **Guard:** `make images-smoke` runs the transform in a container with `--memory` equal to the
  function's configured memory and fails when its peak is above 85% of it; the run emits
  `TransformMemoryUsedPct` and the alarm `headway-transform-memory-high` fires above 85%
  ([RUNBOOK](RUNBOOK.md#alarm-headway-transform-memory-high)); `tests/unit/test_duckdb_limits.py`
  fails on any unbounded `duckdb.connect` in the package. See
  [ADR-024](ARCHITECTURE_DECISIONS.md#adr-024-account-lambda-memory-cap).

## Transform duration at half the Lambda limit, caught by monitoring

A near miss: nothing failed.

- **Symptom:** on 26 Nov, the first transform run with Release 2 on took 453 s of the 900 s
  Lambda limit (`s3_load` 109 s, `dbt_build` 230 s, `dbt_test` 69 s), on 1-minute data. Four-poll
  vehicle sampling had just started, so vehicle data was about to grow 4x as the 7-day window
  filled over the following week, and Lambda runs about 5x slower than local estimates (26 Nov; the factor measured later was about 3.4, 29 Nov, and varies 1.6x with the host: MEASUREMENTS).
- **How it was found:** by reading the run summary (`step_ms`) in the logs while watching the
  switch-on, before the window filled. No alarm covered duration: the existing ones fire on
  errors, staleness and memory, and a run killed at 900 s emits nothing.
- **Root cause:** every hourly run rebuilt the heavy facts (`int_vehicle_stop_events`,
  `fct_reconstructed_arrivals`, `fct_headways`, `fct_stop_predictions`) for all 7 days, although
  a closed service day never changes; and `s3_load` read the window's 786 objects (70 MB) through
  DuckDB's S3 client on one thread, so its time was request latency (a serial GET measured about
  100 ms from a laptop; in-region it is lower, and there are several requests per object).
- **Fix:** closed-day facts are computed once and kept in `state/facts/` (ADR-024); each run
  builds only the days that have no persisted partition. The curated window is fetched with
  one GET per object, 16 at a time, before the load. Measured on a synthetic 7-day window with
  4x vehicle data at 3008 MB and 1.7 CPUs: 183 s for a full rebuild, 102 s for an incremental
  run, peak memory 66% and 62%
  ([MEASUREMENTS](MEASUREMENTS.md#transform-duration-with-closed-day-facts)).
- **Guard:** the transform emits `TransformDurationSeconds` for every scheduled run and the
  alarm `headway-transform-duration-high` fires when two runs in a row exceed 600 s
  ([RUNBOOK](RUNBOOK.md#alarm-headway-transform-duration-high)); the summary line lists the days
  computed and the days loaded from state, and the prefetch's object count and time;
  `tests/unit/test_incremental_equivalence.py` fails when an incremental build differs from a full
  one in any table, and `tests/unit/test_facts_state.py` fails when a day that closes between two
  runs, or after a missed run, is not persisted exactly once.

## dbt unit tests failed inside the Lambda after the first Release 2 run

- **Symptom:** `headway-transform-errors` went to ALARM on 26 Nov at 18:29 UTC; the 18:00 slot had no
  gold export and the 19:00 slot failed the same way until a run after the deploy.
- **Root cause:** the Lambda ran the dbt unit tests, which with Release 2 on also see persisted
  history; the first R2 run wrote history, and from the next run three unit tests failed on those
  real rows, four models were skipped and `export_gold` found their tables missing.
- **Fix:** unit tests no longer run in the Lambda (`728643f`, deployed 19:38 UTC); they run in CI.
- **Detail:** request ids, times and the slot accounting are in
  [MEASUREMENTS](MEASUREMENTS.md#release-2-soak-transform-slots-since-switch-on-investigated-2026-11-28).

## Capture completeness read 37-59% while every feed was fetched

- **Symptom:** the 7- and 30-day SLO report showed capture completeness at 79 % (58.8 % on 26 Nov,
  37.6 % on 27 Nov) and `agg_pipeline_health.vehicle_positions_status` null in most minutes since
  four-poll sampling began (26 Nov about 18:00 UTC), while the raw manifests had every feed `ok`.
  `feed_gap_min` failed in 13, 16 and 7 hours of the three days for the same reason.
- **Found by:** reading the public gold against the raw manifests while checking the transform
  slots (MEASUREMENTS), then the curated manifests: 1,862 of 3,040 runs had no vehicle poll 0.
- **Root cause:** a capture id is the feed, the fetch second and the payload hash. The ingest Lambda
  starts about 15 seconds into its minute, so vehicle poll 1 follows poll 0 within a second and, with
  an unchanged payload, has the same id. Curation keyed manifest entries by `(run_id, capture_id)`
  and the later poll replaced poll 0. Poll 0 is the minute's status for every feed, so the minute had
  none. The data, the raw manifests and every payload table were intact.
- **Fix:** manifest entries are keyed by `(run_id, capture_id, poll_index)` in curation and its
  backfill; staging keeps one row per capture id with `n_polls`, so a minute's vehicle status is
  that of poll 0 and polls are counted exactly (`vehicle_polls_ok`, `vehicle_polls_error`,
  `n_captures`). `backfill_manifests` restores the curated hours from raw (DEPLOY, step A2).
- **Guard:** `manifest_runs_have_poll_zero_of_every_feed` (a delivered run has poll 0 of all three
  feeds), `capture_health_matches_manifests` and `capture_slo_matches_manifests` (the pipeline
  health and the SLO count the manifests' own minutes), dbt unit tests with a four-poll minute and
  a 1-minute minute for staging, pipeline health and the SLO, and curation tests for polls that
  share an id. Measurements before and after:
  [MEASUREMENTS](MEASUREMENTS.md#capture-completeness-in-the-public-slo-cause-and-corrected-figures-2026-11-28).

## Facts v3 migration deadlock after the 81c15c1 deploy (29 Nov)

- **Symptom:** after image 81c15c1 went live (function updated 18:38:23Z; previous image 324934d
  since 26 Nov 21:25 local) every transform run died at the 900 s limit: `rebuild_facts`
  2026-11-22..28 v3 (18:42:50Z, request 117e97a7), `rebuild_facts` 2026-11-26..28 v3 (19:00:28Z,
  00a8babd) and the scheduled 19:20:48Z run (7a6b0c7a). No v3 partition was written. The last
  export was the 18:20Z run (old image, 327 s, failed test `no_arrivals_in_shuttle_stretch` of
  the old coarse form, `facts_written {}` because 22-28 Nov were already persisted at v1): public
  gold was stale from 18:26Z until the rollback (19:38:22Z, back to 324934d); the first scheduled
  run on it is 20:20Z. Each timeout left no run record and held the lock until the next run took
  it over as stale (19:00:29Z, 19:20:49Z).
- **Root cause:** three things together.
  1. The closed-day facts plan was joint per day: with no version-3 partition, every window day
     was a compute day for all four facts, including `int_vehicle_stop_events` and
     `fct_stop_predictions`, which are unchanged and persisted at v1. `fct_stop_predictions` took
     610 s over 9 days against 35 s over the 2 days of a normal run (memory at the 3008 MB cap,
     spill), and the scheduled run on the new image had the same plan.
  2. `rebuild_facts` ran the whole project (staging of the window without the curated prefetch,
     96 models, 535 tests) and reached model 78 of 99 (`fct_headways`) at the limit in both
     calls; its lookback never shrinks below 7 days, so the narrower second call was as heavy.
  3. Facts are persisted only at the end of a run, so a timeout persists nothing and the next run
     starts from the same empty plan: every run after the deploy was doomed until v3 existed.
- **Detection:** `headway-transform-errors` went OK to ALARM at 18:58:49Z (a minute after the
  first timeout); the stale `gold_exported_at` of the public data. The step list of the 18:20Z
  summary line had shown the 327 s runs sitting at a third of the limit.
- **Mitigation:** rollback of the function to the previous image (v1 partitions for 22-28 Nov
  are in the bucket, so a run is about 330 s again). `terraform.tfvars` still names 81c15c1: a
  `make deploy` would redeploy it, so deploy only the fixed image.
- **Guard:** the facts plan is per table (a version bump builds only the bumped tables);
  `rebuild_facts` builds only the tables at the version and what they read, one service day at a
  time, persists each day when it is done and stops cleanly, with the days left, when the next day
  does not fit the time left (`tests/unit/test_facts_state.py`; `check_incremental.py --mixed`
  proves the per-table plan equals a full build); `rebuild_history` loads closed days from state
  like a scheduled run. Any bump of a facts or history version is rehearsed before the deploy on
  a read-only copy of production under `docker --memory=3008m` and Lambda's CPU (the first run on
  the new version and the backfill), and DEPLOY.md lists that as a step. The rehearsal of the fix
  also caught its own first draft writing empty partitions (MEASUREMENTS, "rebuild_facts per
  day"): a table that is empty while its input is not is now refused.

## Drills

Failures caused on purpose with the chaos switch ([ADR-017](ARCHITECTURE_DECISIONS.md), how to
start and stop one in [RUNBOOK.md](RUNBOOK.md#live-drills)). A drill is written up here so it is
never mistaken for an incident: every entry is titled `DRILL`, and a real incident never is.
The numbers a drill leaves in the data (data-outage hours, spent error budget, a failed transform
slot) are real and stay in the history; this section is how to tell them apart.

Format, one entry per drill, newest last:

```
### DRILL YYYY-MM-DD: <mode> for <minutes> min

- **Window:** start and end in UTC (the `until` that was set), who ran it.
- **Mode and why:** `feed_down` or `md_down`, and what it was meant to prove.
- **Expected:** what should fire or change (alarms, quality check status, labelled hours).
- **Observed:** what did, with the times; note anything that did not fire or fired late.
- **Recovery:** when the first clean minute or run was seen, and how it was confirmed.
- **Follow-ups:** changes to alarms, thresholds or this runbook, or `none`.
```

### DRILL 2026-11-29: feed_down for 15 min

- **Window:** 2026-11-29 16:47:29Z to 17:02:29Z (the `until` that was set), run by the maintainer.
  The switch went on 29 s after the 16:47 run, so the first failed run was 16:48 and the last was
  17:02: 15 failed runs, 12 in the 16:00Z hour and 3 in the 17:00Z hour.
- **Mode and why:** `feed_down`: all three feeds answer with an error, so the ingest Lambda
  keeps succeeding while every capture is an `error`. It was meant to prove the whole chain once on
  the real system: the failure is seen in the logs, the feed-error alarm fires and mails, the hour
  is labelled `data_outage` and kept out of the metrics, and everything clears by itself.
- **Expected:** `CHAOS ACTIVE` in the ingest logs; feed statuses `error`; `headway-feed-errors`
  to ALARM (5 of 10 minutes with errors) with an email; `headway-ingest-rt-errors` stays OK (a
  failed fetch is not a Lambda error); the 16:00Z hour (capture minutes below 55) labelled
  `data_outage` and excluded from the metrics; recovery without action.
- **Observed:**
  - **detect:** by 16:50:15Z the ingest logs showed `CHAOS ACTIVE mode=feed_down` every minute;
    all three feed statuses were `error` and the Lambda itself kept succeeding.
  - **warn:** feed errors logged every minute from the first failed run, 16:48Z, to 17:02Z.
  - **label:** seen in the public gold after the 17:20Z transform run (gold exported
    17:26:01Z). Local hour 11 (the 16:00Z hour): `capture_minutes` 48, `window_complete` false,
    `data_outage` true in `agg_actual_deviation_hourly` and `agg_headway_adherence_hourly`
    (every line and direction), and 1,276 arrivals and 1,300 headways counted in
    `n_excluded_outage` instead of in the metrics; `feed_gap_min` 19, status `fail`, in
    `agg_quality_checks_hourly`. The 15:00Z hour before it is `data_outage` false with 60
    capture minutes. The 17:00Z hour (local hour 12) was still open: 7 capture minutes (public
    captures ran only to 17:09Z), `data_outage` true, 141 arrivals and 144 headways excluded,
    `feed_gap_min` 3, status `ok`. That status is provisional. Only the 17:03Z onward minutes count
    as captures, so if the rest of the hour is clean it ends near 57 capture minutes, above 55,
    and should not stay an outage. This was not yet confirmed: the 18:20Z run settles it.
    `agg_pipeline_health` has no label column; it shows the 15 `error` runs 16:48 to 17:02.
  - **alarm:** `headway-feed-errors` OK to ALARM at 16:53:48Z (5 min 48 s after the first failed
    run); the email was received; `headway-ingest-rt-errors` stayed OK.
  - **recover:** the first run with statuses `ok` was 17:03Z (first run after 17:02:29Z);
    `headway-feed-errors` ALARM to OK at 17:09:48Z.
- **Recovery:** first clean run 17:03Z, confirmed in the ingest log summary lines (statuses `ok`)
  and in the public `agg_pipeline_health`; the alarm cleared by itself at 17:09:48Z. No manual
  step was needed. No transform slot failed. The outage hour and its excluded counts stay in the
  history (see the intro of this section).
- **Follow-ups:**
  - The drill hour's `feed_gap_min` is 19 min but the drill covered 12 minutes of that hour. The
    check counts minutes without a fresh poll, and in the 15:00Z hour it was already 22 min
    (`fail`) with no drill, so it does not separate a feed outage from the normal poll gaps.
    Open: look at what makes a minute "fresh" before using it as the outage signal.
  - `agg_prediction_accuracy_daily` has `n_excluded_outage` per day only (5,059 for 2026-11-29,
    all outage hours of that day), so the drill's share of it cannot be read from gold.
  - Confirm the 17:00Z hour at the 18:20Z run and amend this entry if it stays `data_outage`.
  - The alarm took 5 min 48 s after the first failed run; that matches its 5-of-10 rule, so no
    threshold change.

## `capture_slo_matches_manifests` failed on every run from 29 Nov 21:23Z (30 Nov)

- **Symptom:** every hourly transform run since the 29 Nov 21:20Z run (image a6401e9, which has the
  `slo_as_of` cut) ended `tests_failed` with one failing row of this test (two in the runs between
  00:23Z and 03:24Z); the gold was still exported and published (a failing error-severity test does
  not stop the export). Morning runs failed as well.
- **Root cause:** the transform stages the manifests of the last `lookback_days` (7) days, and
  `agg_slo_daily` keeps every closed day from history. The test compared every SLO day with the
  manifests it could see. From 00:00Z on 30 Nov the window began at `dt=2026-11-23`, so the service
  day of 22 Nov (08:00Z 22 Nov to 08:00Z 23 Nov) was in the manifests only from 00:00Z to 08:00Z
  of the 23rd: history said 924 good minutes of 925, the test found 480. Each day the window
  advances, the oldest history day falls out of it in the same way (the one at the edge is cut, the
  older ones are absent); nothing about the data or the SLO figures was wrong. The same copy of the
  production manifests and history reproduces the row (`.local/prod_r3`, 7-day lookback, `slo_as_of`
  15:50Z: 22 Nov, 924 against 480). The `skipped_polls` entries of the poll-timing fix are in the raw
  manifests only; the curated manifests have no such rows, and the minute sets of the SLO and the
  test are identical.
- **Not reproduced:** the failing row of the three runs before midnight UTC (21:23Z, 22:25Z,
  23:25Z). With the window then starting at `dt=2026-11-22` the production copy passes. Those runs
  were the migration (the mv4 history was written at 21:24Z, after that run's tests), so the row
  cannot be recovered from the data that exists now.
- **Fix:** the test compares only service days the staged manifests cover completely
  (`manifest_window_start`, the same rule as `lookback_filter`). A closed day inside the window is
  still compared against history; the older days are guarded by the run that wrote them.
- **Guard:** `tests/simulations/test_feed_down.py` reproduces the production rows (history 924 of
  925 for a day the window cuts) and shows a wrong history figure inside the window still fails.


## `make deploy` did not ship the ingest code: the poll spacing guard was not live for 2 days (30 Nov)

- **Symptom:** the vehicle-poll spacing guard (commit `d4eedb0`, 28 Nov) was in the repository and in
  every doc as the cadence ("about three polls a minute"), but production kept polling four times a
  minute, about 3.2 distinct (4.00 polls and 3.18 distinct payloads a minute on 29 Nov, 27 % of
  consecutive in-minute polls identical, no `skipped_polls` in any manifest).
- **Impact:** duplicate vehicle polls continued from 28 Nov (the commit) until **30 Nov 19:21:33Z**,
  when `headway-ingest-rt` was updated by hand: about 46 hours of one extra, near-identical vehicle
  fetch a minute (about 0.3 s after poll 0). No data was lost or wrong: the duplicate payloads are
  flagged by identical hashes and do not change a metric; they cost a Lambda fetch, S3 PUTs and rows
  a minute. The docs and the README described a cadence production did not have.
- **Detection:** the honesty pass of 30 Nov (Task D) re-measured the vehicle cadence from the raw
  manifests of 29 Nov instead of quoting the model in MEASUREMENTS, and found no skipped polls. The
  ingest function's `LastModified` was 26 Nov 17:59Z, the four-poll switch-on.
- **Root cause:** the ingest function is the only one deployed from a zip (`build/ingest.zip`); the
  others are images, whose tag `make deploy` sets and checks. `make deploy` never rebuilt the zip, so
  Terraform saw an unchanged `source_code_hash` and planned no change, and nothing compared the
  function's code with the repository. Every image-based change deployed correctly, which hid it.
- **Fix:** `make lambda-zip && make deploy` on 30 Nov; `LastModified` 19:21:33Z, manifests from 19:22Z
  record `skipped_polls` (poll 1, `min_spacing`) every minute with every feed `ok`. In the 9 minutes
  19:22-19:30Z: 3.00 vehicle polls a minute, 0 of 18 consecutive in-minute polls identical, median 15
  s between distinct payloads (a sample too small to quote as the cadence; the day is measured after
  1 Dec). `make deploy` now depends on `lambda-zip`.
- **Guard:** after the apply, and also when Terraform has nothing to apply, `make deploy` runs
  `scripts/verify_ingest_code.sh`, which compares the function's `CodeSha256` with the SHA-256 of the
  zip it just built and fails naming both; `tests/unit/test_deploy_ingest.py` covers the dependency,
  the order, and a matching, a mismatching and a missing zip. The cadence claim in MEASUREMENTS now
  states what was measured on which day, so a model cannot stand in for production again.

## The API image answered 500 to every data request (30 Nov)

- **Symptom:** `make api-smoke` (the API image under Lambda constraints) failed on 30 Nov: every request
  that reads gold returned 500, `InvalidInputException: The following options were not recognized:
  TimeZone`. Found by the API failure tests of Task F (a local server started with no `HOME` showed
  the same error), then confirmed on the image built from `main`'s code.
- **Impact:** none in production: the API was not deployed yet (it was deployed on 1 Dec, after this fix). Had it been deployed as it stood from 27 Nov
  (21:02Z, commit `3707ee5`), every endpoint but `/docs` would have answered 500. The `make api-smoke`
  pass recorded in DEPLOY on 27 Nov predates that commit, and the image smoke is not part of
  `make prepush`, so nothing re-ran it.
- **Root cause:** `3707ee5` set `TimeZone: UTC` in the connect options of the shared query runner so a
  timestamptz casts to text the same on every host (fixtures differed between a laptop and CI). In
  DuckDB 1.5 the time zone setting belongs to the `icu` extension, which is not linked in: as a connect
  option it is accepted only if icu is already loaded. A laptop autoloads icu from `~/.duckdb`, a
  Lambda image has autoload off and bakes only `httpfs`. The connection was also opened outside the
  runner's error handling, so the failure was an unhandled exception (500) instead of a documented
  502.
- **Fix:** the connection is opened without the option; in the image `load icu` (baked next to
  `httpfs` in `docker/api.Dockerfile`) runs first, then `set TimeZone = 'UTC'`; an engine that cannot
  start is a `DataError`, so a 502 `data_unavailable`. `make api-smoke` checks that icu loads from the
  baked directory and the zone is UTC.
- **Guard:** `tests/unit/test_api_failures.py` (the connect options carry no `TimeZone`, `load icu`
  precedes the `set`, the Dockerfile bakes icu, a broken engine is a 502, and every endpoint under
  every bad export or request is a documented status, never a 500); `scripts/smoke_api.sh` and the
  launch checklist re-run `make api-smoke` on the commit to deploy. The transform image uses the same
  runner for the analyst's examples (autoload on, network and `HOME` available; the step never fails the
  run): unchanged by this fix.

## First run of the training workflow: no login, and no `headway_ml` (1 Dec)

- **Symptom:** run 46692358890 of `.github/workflows/train.yml` failed. The log shows two faults:
  `configure-aws-credentials` was refused (`Not authorized to perform sts:AssumeRoleWithWebIdentity`),
  so the install and train steps never ran; and "Record the failure" died with
  `ModuleNotFoundError: No module named 'headway_ml'`, so no failed run record was written.
- **Root cause:** (1) the workflow ran `python -m headway_ml.train_job` from the repository root;
  the ml project has `package = false`, so the package is importable only from `ml/` (the Lambda
  image copies it next to the dependencies). The training step would have failed the same way.
  The failure step also depended on that import. (2) The login: the deployed role trusts
  `repo:akshaygovindd/headway:ref:refs/heads/main`, but the repository has
  `use_immutable_subject: true` (`sub_claim_prefix` `repo:akshaygovindd@97725846/headway@1466700770`),
  so the token's subject is the immutable form
  `repo:akshaygovindd@97725846/headway@1466700770:ref:refs/heads/main` (GitHub's documented
  `repo:OWNER@OWNER-ID/REPO@REPO-ID:ref:...`, matching the repository's `sub_claim_prefix`).
- **Fix:** the workflow's default working directory is `ml/`; the failure step is
  `ml/scripts/record_train_failure.py`, standard library and the runner's AWS CLI only, and it warns
  instead of failing when it has no credentials. The trust (`infra/main/train_actions.tf`) accepts
  exactly two subjects, both this repository's `main` branch: the classic one and the immutable one
  (ids in `github_owner_id` and `github_repository_id`); `terraform apply` was run on 1 Dec and run 46704858038 (17:35Z) then succeeded (868,655 examples, `baselines_only`).
- **Guard:** `tests/unit/test_train_workflow_clean_clone.py` runs the workflow's install and train
  commands (`--help`) in a clean clone, and the failure script with a fake AWS CLI;
  `test_train_actions.py` pins both subjects and rejects wildcard, other-branch and other-repository ones.

## The first site build overran the API's concurrency: every page "Data unavailable" (1 Dec)

- **Symptom:** the first Vercel build of headway-boston.vercel.app rendered every page as "Data
  unavailable". `headway-api-5xx` fired within 5 minutes of the build: 70 errors in 5 minutes at
  18:50Z. Our own alarm detected it; no one reported it.
- **Root cause:** the build asks for each page's data at once (dozens of parallel calls) and the
  site client had no limit, retry or de-duplication. The API had `api_reserved_concurrency = 3` and a
  gateway throttle of 10 requests/s (burst 20), so most calls were answered 429 or 5xx. A failed
  call became an error state in the page, and the build baked it in.
- **Fix:** mitigated by raising the reservation to 20 and the throttle to 50/100 in `terraform.tfvars`
  and redeploying the site. At the root, in the site (`web/src/lib/api.ts`): at most 4 requests in
  flight, one retry after a short pause on 429, 5xx or an unreachable service, and identical
  requests in flight share one call. The Terraform defaults now equal the tfvars (20, 50/100) with
  the reasoning in ADR-023.
- **Guard:** `web/test/api.test.tsx` fails if a burst of 40 calls, or the rendering of every page at
  once, has more than 4 requests in flight, if identical requests are not shared, or if a 429/5xx is
  not retried exactly once (and a 404 or 422 never).

## The site review's page regenerations throttled the API again, and the pages kept the errors (1 Dec, 21:06Z)

- **Symptom:** `headway-api-5xx` fired (47 in 5 minutes) while the site was being reviewed. For about
  25 minutes afterwards the line pages (Red, Orange, Green B to E) showed "Data unavailable" in
  several sections: the failed render was cached and served.
- **Root cause:** at 21:06:31Z eight line pages were regenerated at once: 144 requests in 3 seconds
  (16 per page). The Lambda has a reservation (20 then); warm requests took 40 to 100 ms, but 22 of
  the 97 requests served were cold starts of 1.2 to 1.7 s (a container downloaded a dozen gold tables
  one after the other on its first request), and each held an execution. 47 requests found none and
  were answered 503 by Lambda throttling ("The Lambda function is being throttled"). The site's
  client limits itself to 4 requests per process, but regenerations run in many processes, and a
  render that had a failure was published like any other (a page cached for 300 s).
  Lambda `Errors` stayed 0 and the longest request was 1.7 s: nothing was slow or broken, only
  saturated.
- **Fix:** the cold download is parallel (`headway_api/cache.py`, 8 workers); the reservation is 50
  (the validated maximum; ADR-023); the site throws on a transient API failure after its retry
  (`ApiTransientError`), so Next keeps the last good page, or fails the build, instead of caching an
  error state. Not deployed: `make deploy` (image and `terraform apply`) is pending.
- **Guard:** `tests/unit/test_api_cache.py` (parallel, and a failed table falls back to remote reads),
  `web/test/api.test.tsx` (a 429, 503 or unreachable service throws in strict mode; a 404 or 422 never
  does). `scripts/load_api.py` at the review's rate (a burst of 144, then 48 requests/s for 20 s): 0
  errors, p99 137 ms locally; it cannot show Lambda concurrency or S3 latency.

## Elevator outages showed "21 h · 88% cov." and every number said capture had a gap (1 Dec)

- **Symptom:** the elevators page showed 21 h and 88% coverage for every outage longer than a day,
  while capture was 100%; every popover said "left out: N headways in hours when our own capture had a
  gap".
- **Root cause:** `int_hour_flags` flags an hour with fewer than 55 capture minutes as a data outage,
  and the hour in progress always has fewer. It was therefore an outage hour, left out of every
  window and counted as our gap. The accessibility coverage was also over a fixed 24 hours, so the
  night hours with no service counted as missing data (22 service hours, minus the open one, over 24).
- **Fix:** the hour in progress is not in `int_observation_window` (so it is in no hourly table,
  window or flag); accessibility coverage is over the timetable's service hours in the window; a
  whole-window outage reads "all N service hours". Closed hours are unchanged: no metric version
  changes and no closed day is rebuilt.
- **Did it contribute to the `headway-arrival-coverage-low` alarm today (14:29 to 15:28 ET)? No.**
  `ArrivalCoveragePct` is computed by the transform from `int_usable_arrivals` over the last complete
  local hour, not from hour flags: 64.3, 56.8 and 69.7% at 16:28, 17:28 and 18:28Z (three in a row
  under 70), then 72.6 at 19:28Z. That is real thin coverage at midday, in line with the 77% arrival
  coverage SLO that is not met, and unrelated to this bug.
- **Guard:** dbt unit tests `observation_window_leaves_out_the_hour_in_progress`,
  `observation_window_keeps_a_complete_latest_hour_and_leaves_out_one_incomplete_feed`,
  `accessibility_whole_window_outage_equals_the_evaluated_hours`,
  `accessibility_a_short_history_still_lowers_coverage`.

## Release gate flagged an empty forecast in a no-service hour (3 Dec)

- **Symptom:** the release exported at 3 Dec 07:27Z (`data_as_of` 06:50Z, 01:50 ET) had `release_would_block`
  true: `service_hours:agg_forecast_next_hour: empty while the timetable has service (or it cannot be told)`.
  The gate was in report mode, so the release published as usual; nothing was blocked.
- **Root cause:** the first of two possibilities: the hour before `data_as_of` had late trips. The rule judged
  the hours of `data_as_of` and the one before (service hours 01 and 00 of 2 Dec: 293 and 1,738 scheduled
  trip-stops, so neither was quiet), but the forecast is for the slot 15 to 75 minutes after the latest
  quarter hour, 02:00 to 03:00, where the timetable has none. The release's quality table had a row for
  every hour, so the other possibility (a missing quality row falling into "cannot be told") did not
  occur; it is covered anyway.
- **Fix:** `617d83b`. The forecast table is judged on the hours of its own target slot, the Marey table on the
  last complete hour; the timetable (`int_scheduled_stop_times`) is read directly and an hour it does not list
  counts as no service; the message names the branch ("empty while the timetable has service" or "cannot be
  told"). Deployed on 3 Dec at 13:00 ET (image `f88ea53`, function `LastModified` 18:00:48Z; before it, `5461e76` had the earlier
  fix `9e7e8b2` for the row-count band and the non-empty rule). The first run on it is the 18:20Z one.
- **Detection:** `ReleaseWouldBlock` in the run summary (report mode exists to find this before enforcing).
- **Guard:** `tests/unit/test_release_gate.py`: the 3 Dec case at `data_as_of` 06:50Z and 07:00Z, a missing
  quality row decided by the timetable, an unreadable timetable (never read as no service) and the Marey hour.

## Arrival coverage alarm on 2 and 3 Dec: a midday Blue and Orange dip (3 Dec)

**Status: explained (accepted 3 Dec).** Cause: MBTA service disruption on Blue and Orange (a disabled train at
Airport, an Orange signal problem, Blue trips cancelled in the feed with `ADDED` replacements, and late trips beyond
the one-hour window), seen through two of our rules working as designed. The acceptance check X4 treats the alarm as
explained (`KNOWN_CAUSES` in `scripts/acceptance_r3.py`). **8 Blue trips on 3 Dec stay unexplained** (no positions, no
cancellation, no replacement). The analysis is in
[MEASUREMENTS](MEASUREMENTS.md#the-blue-midday-gap-1-3-dec-where-the-scheduled-trips-disappear-3-dec-2026).

- **Symptom:** `headway-arrival-coverage-low` (`ArrivalCoveragePct` under 70 for 3 hours) went to ALARM on
  2 Dec at 13:29 ET and back to OK at 15:29 ET, then to ALARM on 3 Dec at **13:29:59 ET (18:29:59Z, not
  13:29Z)** and was still in ALARM at 14:00 ET. The hourly values were 64.3, 62.9 and 60.8 for 11:00, 12:00 and
  13:00 ET on 3 Dec (54.8 for 14:00).
- **Which lines and hours:** Blue and Orange. **Blue** had no usable arrival at 10:00, 11:00 and 12:00 ET on 3 Dec
  (0 of 237, 222 and 219 scheduled trip stops); on 1 Dec only 11:00 was zero (59, 0 and 62 % at 10:00 to 12:00 ET)
  and on 2 Dec 11:00 read 45 % (91, 45 and 95 %). So "zero 10:00 to 12:00 on 1, 2 and 3 Dec" holds for 3 Dec only.
  **Orange** read 42, 30 and 42 % at 11:00 to 13:00 ET on 3 Dec.
- **Capture health was fine:** 60 of 60 expected runs, 0 missed, 0 minute feed gap in every hour from 09:00 to
  13:00 ET, no hour flagged `data_outage`.
- **What the feed shows (first findings, 3 Dec):** the MBTA published a service problem on both lines that our
  disruption flag did not see. Blue alert 1048782, "Delays of about 10 minutes due to a disabled train at
  Airport", active 10:20 to 13:22 ET; Orange alert 1048772, "Delays of about 15 minutes due to a signal problem
  between Wellington and Assembly", active 09:55 to 14:58 ET. Both carry `effect = OTHER_EFFECT`, not a delay or
  detour effect, so `is_service_disruption` was false and the hours counted. In the trip updates, 20 of 56 scheduled
  Blue trips starting 10:00 to 13:00 ET had every stop SKIPPED and no vehicle (cancelled), and the Blue trips
  that ran under their own id read a median 85 to 94 minutes after the timetable, which the hourly table drops as
  "implausible" (over 3,600 s: 298 arrivals at 10:00 and 11:00). On Orange 19 of 59 trips starting 11:00 to 14:00 ET ran
  under an `ADDED-…` id with the scheduled trip's exact start time and 9 were cancelled.
- **Not new, and not a deploy:** 1 Dec 11:00 ET had the same Blue zero: all 33 scheduled Blue trips starting 10:09
  to 12:22 ET were cancelled in the feed (every stop SKIPPED, no own-id position); 22 of them were run by an `ADDED-…`
  trip with the same start time, which the pipeline excludes by design (`added_trip`), and 11 were not run at all.
  The timetable is identical on 24 Nov and 1 Dec (same trip and stop counts every hour), so there was no service change.
  The first transform run on image `f88ea53` was the 18:20Z one, after the alarm's three bad hours.
- **Tuesday's explanation does not hold as written.** MEASUREMENTS said Blue "ran 25-40 minutes late" and the 11:00 hour
  was not reconstructed. The lateness at 09:00 and 10:00 ET was real (median +1,490 and +2,330 s), but the zero at
  11:00 comes from cancelled trips and their `ADDED` replacements, not from lateness (corrected there).
- **Accepted as explained:** real MBTA disruption seen through two of our rules (the `ADDED` exclusion and the one-hour
  implausibility cut), plus a disruption flag that misses `OTHER_EFFECT` delay alerts. 8 Blue trips on 3 Dec have neither
  positions nor a cancellation and remain unexplained. The proposed fix (the `ADDED` join with the cancellation guard) is
  in MEASUREMENTS and is not built.
- **Detection:** the alarm worked as designed.

## Release gate flagged route_shapes after a new GTFS feed (4 Dec)

**Status: explained; report mode published it; the gate's rule is to be made feed-aware (6 Dec batch).**

- **Symptom:** the release exported by the 4 Dec 09:28Z run (`966a1166`, the first transform run after 04:00 ET)
  had `release_would_block` true: `row_count:route_shapes: 20705 rows vs 16737 in the previous release
  (allowed 0.9-1.1x)`. Report mode, so it published as usual; nothing was blocked. The next run (10:26Z) was
  clean. It is the only would-block among the 31 scheduled runs from the first run of `617d83b`/`f88ea53`
  (3 Dec 18:28Z) to 5 Dec 00:25Z; that first run and the overnight no-service runs of 4 Dec (04:28Z to
  08:26Z) were clean, so the 3 Dec empty-forecast failure did not recur.
- **Root cause:** a new GTFS feed version, `Winter_2027_2026-12-03T14_41_27_00_00_version_D`, was loaded at 04:00 ET
  on 4 Dec (its `feed_info` object is stamped 04:00:39). The winter timetable has 24 % more route shapes (20,705 against 16,737). The gate
  holds `dim_route`, `dim_stop` and `route_shapes` to 0.9 to 1.1 times the previous release and knows nothing of
  feed versions, so the first release built on a new feed is outside the band by construction. Earlier feed
  changes (24, 26 and 28 Nov, 2 Dec) stayed inside it.
- **Fix (planned, not deployed):** `feed_version` in the manifest; the band stays at plus or minus 10 % while it is unchanged;
  when it changes the gate runs content checks instead and records a passing `feed_version_changed` check
  ([PLAN_SUNDAY_BATCH_2026-12-06](PLAN_SUNDAY_BATCH_2026-12-06.md#d-the-feed-version-aware-release-gate), ADR-028 with the change).
- **Detection:** `ReleaseWouldBlock` (CloudWatch, hour 04:00 ET of 4 Dec) and the run summary's `release_gate_failed`.
- **Guard:** none yet; the planned test replays this case (20,705 against 16,737 passes with a changed feed and fails
  with an unchanged one).
