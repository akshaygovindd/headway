# Runbook

What to do when an alarm fires or a quality check or objective goes red, and how to rehearse the
failures on purpose. One section per CloudWatch alarm, then one per simulated failure (the six
replay simulations in `tests/simulations/` and, for two of them, a live drill).

Conventions. Commands are read-only unless a **Fix** says otherwise. Run them from the repository
root with credentials for the account. Alarms notify the `headway-alerts` SNS topic by email.

```sh
RAW=$(terraform -chdir=infra/main output -raw raw_bucket)
PUBLIC=$(terraform -chdir=infra/main output -raw public_bucket)
```

Past incidents and their root causes are in [INCIDENTS.md](INCIDENTS.md); design background in
[ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md) and the objectives in [SLO.md](SLO.md).

- [Alarms](#alarms)
- [Simulations](#simulations)
- [Closed-day facts](#closed-day-facts)
- [Training job](#training-job)
- [Capturing the official slow-zone snapshot by hand](#capturing-the-official-slow-zone-snapshot-by-hand)
- [Live drills](#live-drills)

## Alarms

### Alarm: headway-ingest-rt-errors

- **Meaning:** the ingest Lambda (once a minute) failed 3 or more times in 15 minutes. A failed
  *fetch* is not a Lambda error (it is recorded as an `error` capture, see
  [Feed down](#simulation-feed-down)); this alarm means the function itself raised: a storage
  write, the live snapshot write, or a crash. Every failed minute is a missing or partial
  manifest.
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-ingest-rt --since 30m --filter-pattern '?ERROR ?Traceback ?Exception'
  aws cloudwatch get-metric-statistics --namespace AWS/Lambda --metric-name Errors --dimensions Name=FunctionName,Value=headway-ingest-rt --start-time $(date -u -v-1H +%FT%TZ) --end-time $(date -u +%FT%TZ) --period 300 --statistics Sum
  aws s3 ls "s3://$RAW/manifests/boston/dt=$(date -u +%F)/" --recursive | tail -5
  ```
- **Likely causes:** the S3 write was refused (IAM or a deleted bucket), the live snapshot write
  failed (the manifest is still written, then the error is raised so it alarms), a bad deploy of
  the zip, or the scheduler delivering the placeholder text
  ([Scheduler input placeholder](INCIDENTS.md#scheduler-input-placeholder-not-substituted),
  [Lambda asynchronous retries](INCIDENTS.md#lambda-asynchronous-retries)).
- **Fix:** read the traceback. A permissions or bucket problem: restore it with `terraform apply`
  (review the plan first). A bad zip: redeploy the previous one (`make lambda-zip`, `make
  deploy`). Nothing needs replaying: the next scheduled minute captures current data, and the lost
  minutes show as missed runs ([Missed invocations](#simulation-missed-invocations)).
- **Recovery:** `aws logs tail /aws/lambda/headway-ingest-rt --since 5m` shows one summary line
  per minute with `statuses` all `ok`; the alarm returns to OK within 15 minutes; the Pipeline
  health page shows no new missed runs.

### Alarm: headway-feed-errors

- **Meaning:** at least one realtime feed (trip updates, vehicle positions or alerts) failed to
  fetch in 5 or more of the last 10 minutes. Ingest writes `FeedErrorCount` per feed per run as a
  CloudWatch embedded-metric log line (namespace `Headway`, dimension `Feed`; 1 when the minute's
  first fetch of that feed failed). A failed fetch is not a Lambda error, so this is the only
  alarm that sees a feed outage ([Feed down](#simulation-feed-down)). Missing data does not
  breach: a silent ingest is [headway-ingest-rt-invocations-low](#alarm-headway-ingest-rt-invocations-low).
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-ingest-rt --since 15m --filter-pattern '{ $.FeedErrorCount > 0 }'
  curl -s -o /dev/null -w '%{http_code}\n' https://cdn.mbta.com/realtime/VehiclePositions.pb
  aws ssm get-parameter --name /headway/chaos --query Parameter.Value --output text
  ```
- **Likely causes:** the MBTA feed or the network is down, the feed URL or an API key changed, or
  a live `feed_down` [drill](#live-drills) is running (the last command shows an active switch).
- **Fix:** nothing on our side if the feed is down; if the URL changed, update
  `config/cities/boston.yaml` and redeploy. If a drill is running, stop it.
- **Recovery:** the `FeedErrorCount` lines are 0 again, the alarm returns to OK once fewer than 5
  of the last 10 minutes had errors, and the ingest summary lines show `statuses` all `ok`. Hours
  without enough captures stay labelled `data_outage`.

### Alarm: headway-ingest-rt-invocations-low

- **Meaning:** the ingest Lambda ran fewer than 10 times in 15 minutes (about 15 expected). The
  schedule is not firing, or the function is throttled or disabled. Missing data (no metric at
  all) also breaches. Minutes that never run are never captured: they are missed runs, and 3 in
  an hour make the hour a data outage.
- **First 3 commands:**
  ```sh
  aws scheduler get-schedule --name headway-ingest-rt-every-minute --query '{State:State,Expr:ScheduleExpression}'
  aws lambda get-function --function-name headway-ingest-rt --query 'Configuration.{State:State,LastUpdate:LastUpdateStatus,Concurrency:Concurrency}'
  aws cloudwatch get-metric-statistics --namespace AWS/Lambda --metric-name Throttles --dimensions Name=FunctionName,Value=headway-ingest-rt --start-time $(date -u -v-1H +%FT%TZ) --end-time $(date -u +%FT%TZ) --period 300 --statistics Sum
  ```
- **Likely causes:** the schedule was disabled or deleted, the scheduler role lost its permission
  to invoke, the function is being updated or throttled by the account concurrency limit, or an
  AWS-side event. See [Lambda asynchronous retries](INCIDENTS.md#lambda-asynchronous-retries) for
  why a failed minute is never retried.
- **Fix:** if the schedule is `DISABLED` or missing, `terraform apply` restores it. If the role
  is wrong, the same. Do not invoke the function by hand in a loop to fill the gap: a manual
  invoke stamps the current minute, not the lost ones.
- **Recovery:** invocations return to about 15 per 15 minutes; the new manifests appear in
  `aws s3 ls "s3://$RAW/manifests/boston/dt=$(date -u +%F)/" --recursive | tail`; the gap stays
  in the data as `missed_runs` and, if 3 or more fell in an hour, as a `data_outage` hour.

### Alarm: headway-curate-errors

- **Meaning:** the curate Lambda (every 15 minutes, plus hourly compaction) failed at least once
  in 15 minutes. Curation turns raw captures into the Parquet the transform reads, so a stuck
  curate means gold stops advancing, while capture continues safely in the raw bucket.
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-curate --since 1h --filter-pattern '?ERROR ?Traceback ?Exception'
  aws lambda get-function-configuration --function-name headway-curate --query '{Image:CodeSha256,Timeout:Timeout,Memory:MemorySize,Env:Environment.Variables}'
  aws s3 ls "s3://$RAW/curated/boston/" --recursive | tail -5
  ```
- **Likely causes:** a malformed capture the parser cannot quarantine, a timeout on a large
  backlog, a read-only or full `/tmp`, a deploy that changed the schema. A corrupt single feed
  object is normally quarantined rather than failing the run
  ([Duplicate deliveries](INCIDENTS.md#duplicate-deliveries) for what a duplicate record looks
  like to curation).
- **Fix:** curation is incremental and idempotent (a watermark moves only after a group is
  written), so the fix is to correct the cause and let the next run, or an explicit
  `aws lambda invoke --function-name headway-curate --cli-binary-format raw-in-base64-out
  --payload '{}' /dev/stdout`, catch up. To rebuild the manifest tables from raw JSON use the
  `backfill_manifests` task in [DEPLOY.md](DEPLOY.md#operations).
- **Recovery:** the next curate summary line reports `batches` and no error; new files appear
  under `curated/boston/`; the alarm clears at the next 15-minute window.

### Alarm: headway-static-errors

- **Meaning:** the static GTFS Lambda (daily at 09:00 UTC) failed in the last day. The schedule
  the metrics compare against may be out of date; nothing is lost, the previous feed version
  stays in use.
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-static --since 26h --filter-pattern '?ERROR ?Traceback ?Exception'
  aws s3 ls "s3://$RAW/curated/boston/static/table=feed_info/" --recursive
  aws lambda get-function-configuration --function-name headway-static --query '{Timeout:Timeout,Memory:MemorySize,Env:Environment.Variables}'
  ```
- **Likely causes:** the MBTA GTFS download failed or changed shape, a timeout
  ([Static GTFS load timeout](INCIDENTS.md#static-gtfs-load-timeout)), or a feed whose
  `feed_info.txt` has no `feed_version`. A new feed version that changes trip ids is a
  [GTFS static update](#simulation-gtfs-static-update) and is safe by design.
- **Fix:** re-invoke after the cause is gone: `aws lambda invoke --function-name headway-static
  --cli-read-timeout 330 --cli-binary-format raw-in-base64-out --payload '{}' /dev/stdout`
  (an already loaded version is skipped).
- **Recovery:** the summary shows the loaded `feed_version` (or `skipped`), a new
  `feed_version=` folder exists when the MBTA published one, and `schedule_join_coverage` stays
  at or above 90% in the hourly checks.

### Alarm: headway-transform-errors

- **Meaning:** the transform Lambda (hourly at :20) failed at least once in the hour. The run
  builds the models, exports gold to S3 and publishes to MotherDuck; a failure at any step is an
  error. The step that failed is in the summary line.
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-transform --since 2h --filter-pattern '?ERROR ?Traceback ?publish_error ?TransformError'
  aws s3 ls "s3://$PUBLIC/public/boston/gold/" --recursive | head -30
  aws s3 cp "s3://$PUBLIC/public/boston/gold/manifest.json" - | head -c 400
  ```
- **Likely causes:** MotherDuck unavailable or the token rotated (gold is still exported first:
  [MotherDuck unavailable](#simulation-motherduck-unavailable)); a model error after a deploy; a
  timeout (900 s) on a large backlog; a stale lock after a crash
  ([Transform scaling](INCIDENTS.md#transform-scaling-over-s3-views-and-overlapping-runs),
  [Cost report connection conflict](INCIDENTS.md#cost-report-connection-conflict),
  [DuckDB version not supported by MotherDuck](INCIDENTS.md#duckdb-version-not-supported-by-motherduck)).
- **Fix:** a publish error needs no replay: the next run exports and publishes again. A model
  error: fix and redeploy. A lock held by a dead run replaces itself after 15 minutes. To run now:
  `aws lambda invoke --function-name headway-transform --cli-read-timeout 930
  --cli-binary-format raw-in-base64-out --payload '{}' /dev/stdout`.
- **Recovery:** the next summary line has `dbt_status` and no `publish_error`; `gold_published`
  is true in the run state, so the slot counts good for the transform-success objective (the
  failed slot stays bad in the history of that day); the alarm clears after the next successful
  hour.

### Alarm: headway-transform-memory-high

- **Meaning:** a transform run peaked above 85% of the function's memory limit
  (`TransformMemoryUsedPct`, from the run's own `peak_memory_mb`). The account caps Lambda memory
  at 3008 MB and cannot go higher ([ADR-024](ARCHITECTURE_DECISIONS.md#adr-024-account-lambda-memory-cap)),
  so the next step past this alarm is `Runtime.OutOfMemory`
  ([INCIDENTS](INCIDENTS.md#transform-out-of-memory-at-the-account-memory-cap)). An out-of-memory
  run emits no metric: that shows as `headway-transform-errors`.
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-transform --since 3h --filter-pattern '?peak_memory_mb ?OutOfMemory ?"Max Memory Used"'
  aws logs tail /aws/lambda/headway-transform --since 3h --filter-pattern 'step_peak_mb'
  aws lambda get-function-configuration --function-name headway-transform --query '{mem:MemorySize,disk:EphemeralStorage.Size,env:Environment.Variables}'
  ```
  The summary line has `step_peak_mb` (process peak after each step), `step_spill_mb`
  (DuckDB spill per step) and `spill_peak_mb`.
- **REPORT versus the metric:** a `REPORT` `Max Memory Used` of 2992 to 3008 MB with
  `TransformMemoryUsedPct` at 62 to 63% and a succeeding run is expected. The REPORT figure
  includes page cache from DuckDB spilling to `/tmp` (reclaimable); the alarm deliberately uses
  process RSS. Judge by `memory_used_pct` and `Runtime.OutOfMemory`, not by the REPORT line.
- **Likely causes:** the window grew (`LOOKBACK_DAYS`, or `vehicle_polls = 4` quadrupling vehicle
  rows); a step that was streaming now materialises a table; the daily Elementary report step;
  `HEADWAY_DUCKDB_MEMORY_LIMIT` raised so that DuckDB plus Python no longer fit.
- **Fix:** never raise `memory_size` (the cap is 3008 MB). Lower `transform_duckdb_memory_limit`
  or `transform_duckdb_threads` (more spill, slower), or lower `lookback_days`, then redeploy. If
  the run no longer fits at any setting, build the incremental closed-day design
  ([ADR-015](ARCHITECTURE_DECISIONS.md#adr-015-immutable-history-of-daily-aggregates-versioned-per-metric-family)).
- **Recovery:** the next run's `memory_used_pct` is under 85, `spill_peak_mb` is under the 8 GB
  budget and `duration_ms` is well under 900000; the alarm clears after the next hour.

### Alarm: headway-data-tests-failed

- **Meaning:** an error-severity dbt data test failed in the hourly transform run
  (`DataTestsFailed` of at least 1). These tests check that the numbers are possible (shares in
  range, coverage from its own row, no arrivals in a shuttle stretch; the list is in
  [DATA_QUALITY](DATA_QUALITY.md)). Gold is still exported and published, so the site shows the
  suspect values until this is fixed. Warn-severity tests only appear in the summary
  (`warned_tests`) and never alarm.
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-transform --since 3h --filter-pattern '"dbt tests failed"'
  aws logs tail /aws/lambda/headway-transform --since 3h --filter-pattern 'failed_tests' | tail -1
  aws s3 cp s3://headway-public-<account>/boston/gold/manifest.json - | head -c 300
  ```
  The summary line's `failed_tests` names the tests. To see the rows, copy the curated data
  read-only (`aws s3 sync s3://headway-raw-<account>/curated/ .local/prod_copy/curated/ --delete`),
  build with `HEADWAY_ENABLE_R2=true` and run `dbt test --select <name>`; the compiled SQL in
  `dbt/headway/target/compiled` returns the violating rows.
- **Likely causes:** a real model bug that production data exposed (a count above its denominator,
  a median above its p95); a new mart column named like a checked one but in another unit; a feed or
  static GTFS change (a stop on a line it was never on); a partial copy of data (compaction or a
  partial window) breaking a sum-of-hours check.
- **Fix:** fix the model and add a regression unit test; or, if the data is legitimately unusual,
  downgrade that check to warn with the reason written in DATA_QUALITY.md. Do not delete the test.
  Redeploy the transform image.
- **Recovery:** the next hourly run reports `tests_failed` 0 and emits `DataTestsFailed` 0; the
  alarm clears after the next hour. A fix to a closed-day fact needs a `fct_*` version bump and a
  `rebuild_facts` backfill ([Closed-day facts](#closed-day-facts)).

### Alarm: headway-release-blocked

- **Meaning:** the release gate ([ADR-027](ARCHITECTURE_DECISIONS.md)) rejected the gold release
  this run exported, in `enforce` mode (`ReleaseBlocked` of at least 1). The pointer
  `gold/current.json` did not move, so the site, API and Streamlit still serve the previous good
  release, and MotherDuck was not republished. The rejected release stays under
  `gold/releases/<run_id>/` for inspection. In `report` mode the gate only emits
  `ReleaseWouldBlock` (no alarm) and still switches; read `release_gate_failed` in the summary.
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-transform --since 3h --filter-pattern 'release_gate_failed' | tail -1
  uv run python -m headway.release status
  aws s3 cp s3://headway-public-<account>/public/boston/gold/releases/<run_id>/manifest.json - | head -c 400
  ```
  `release_gate_failed` lists each failing check as `name: detail` (for example
  `row_count:dim_stop: 0 rows vs 412 in the previous release (allowed 0.9-1.1x)`).
  `gate_error:` means the gate itself could not run (read the traceback above the summary).
- **Likely causes:** a real model or data bug (a share above 100, duplicated grain, an empty table);
  stale capture (`freshness`); a bound that is too tight for a legitimate change (a new line, a
  static GTFS update, a service pattern change).
- **Fix:** a data bug: fix the model, add a regression fixture, redeploy the transform image; the
  next run exports a new release. A bound that is wrong: change it in
  `dbt/headway_transform/validate.py` (documented in [DATA_QUALITY](DATA_QUALITY.md)), redeploy. To
  keep publishing while you investigate, set `release_gate_mode = "report"` and apply.
- **Recovery:** the next run that passes switches the pointer and emits `ReleaseBlocked` 0; the
  alarm clears after the next hour. Readers were never on the bad release, so nothing needs
  rolling back.

### Alarm: headway-transform-duration-high

- **Meaning:** two transform runs in a row took more than 600 s (`TransformDurationSeconds`, the
  run's wall time, emitted for every scheduled run, failed ones included). The Lambda limit is
  900 s: a run over it is killed and emits nothing, which shows as `headway-transform-errors`
  and a missing slot. The first sign of this was a 453 s run on 26 Nov 17:49Z (the first with Release 2 on; image not recorded)
  ([INCIDENTS](INCIDENTS.md#transform-duration-at-half-the-lambda-limit-caught-by-monitoring)).
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-transform --since 3h --filter-pattern 'step_ms'
  aws logs tail /aws/lambda/headway-transform --since 3h --filter-pattern '?facts_computed_days ?"facts plan" ?"curated prefetch"'
  aws s3 ls s3://headway-raw-<account>/state/facts/fct_headways/metric_version=1/ | tail -12
  ```
  The summary line has `step_ms` per step, `facts_computed_days` and `facts_loaded_days` (which
  days of the window were built and which were read from state) and `curated_prefetch`
  (objects, bytes and milliseconds of the parallel S3 fetch).
- **Likely causes:** `facts_loaded_days` is empty or short, so every run rebuilds the window:
  `HEADWAY_INCREMENTAL_FACTS=false`, a bumped fact version that was never backfilled, state
  objects deleted, or the transform role lost `state/facts/*` (look for `facts plan` errors, the
  run then computes every day); a window or data growth (`LOOKBACK_DAYS`, vehicle sampling); the
  prefetch failed and the run read S3 object by object (`could not prefetch`).
- **Fix:** rebuild the missing closed days, from the latest day backwards, at most 14 days per
  call (the days of the window that are closed and have no object are also written by the next
  scheduled run, so this only speeds up the recovery):
  ```sh
  aws lambda invoke --function-name headway-transform --cli-read-timeout 930 \
    --cli-binary-format raw-in-base64-out \
    --payload '{"task":"rebuild_facts","from":"2026-11-19","to":"2026-11-25","metric_version":1}' \
    /dev/stdout
  ```
  The task builds the window, writes the days of the range that have no object yet, and never
  touches gold. To change a fact's definition, bump its version in `facts_state.FACT_VERSIONS`,
  deploy, and run the same task with the new `metric_version`: the new version is written next to
  the old one and the old one is never edited. If the state is suspect, set
  `HEADWAY_INCREMENTAL_FACTS=false` on the function: every run builds the whole window as before
  (slower, and it must still fit in 900 s).
- **Recovery:** the next run's `duration_ms` is under 300000, `facts_loaded_days` lists every
  closed day of the window and `facts_computed_days` only the open ones; the alarm clears after
  two runs under 600 s.

### Alarm: headway-transform-not-succeeded

- **Meaning:** no transform run completed successfully in 2 hours (successful runs =
  invocations minus errors, missing data counts as breaching). Gold is stale: the app's "gold
  tables exported" line grows, the gold-freshness objective starts spending budget, and the
  alarm is the escalation of a transform-errors alarm that was not fixed, or of a schedule that
  stopped.
- **First 3 commands:**
  ```sh
  aws scheduler get-schedule --name headway-transform --query '{State:State,Expr:ScheduleExpression}'
  aws logs tail /aws/lambda/headway-transform --since 3h --filter-pattern '?ERROR ?skipped ?Traceback'
  aws s3 ls "s3://$RAW/state/boston/"
  ```
- **Likely causes:** repeated failures of the cause behind
  [headway-transform-errors](#alarm-headway-transform-errors); a schedule that is disabled; a
  lock that every run finds fresh (look for `{"skipped": "locked"}` lines).
- **Fix:** as for the errors alarm; if only `skipped: locked` lines appear, wait 15 minutes for
  the stale-lock rule or delete `state/boston/transform.lock` once you are sure no run is active
  (`aws s3 rm "s3://$RAW/state/boston/transform.lock"` changes the account: confirm first).
- **Recovery:** one successful scheduled run; `manifest.json` in the gold folder has a fresh
  `exported_at`; the next hour start counts as good for gold freshness (an hour is good when the
  newest export is at most 90 minutes old).

### Alarm: headway-gold-stale

- **Meaning:** the transform ran, but replaced gold more than 90 minutes after the previous
  export in two hourly periods in a row. Missing data keeps the alarm's state (the first run
  after a deploy has no previous export and emits nothing); a transform that stopped running is
  `headway-transform-not-succeeded`. The transform writes the metric as a CloudWatch embedded-metric log line
  after each export: the age, in minutes, of the export it just replaced. Gold on the site is
  older than the hourly cadence promises; the gold-freshness objective spends budget.
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-transform --since 3h --filter-pattern '?GoldAgeMinutes ?ERROR ?skipped'
  aws s3 cp "s3://$PUBLIC/public/boston/gold/manifest.json" - | head -c 300
  aws scheduler get-schedule --name headway-transform --query '{State:State,Expr:ScheduleExpression}'
  ```
- **Likely causes:** the transform failed or timed out for a few hours
  ([headway-transform-errors](#alarm-headway-transform-errors)), the schedule is disabled, every
  run found a fresh lock, or the export step is the one that fails (look for `ExportError`).
- **Fix:** as for [headway-transform-not-succeeded](#alarm-headway-transform-not-succeeded):
  find the failing step in the logs and fix it. Nothing needs replaying; the next run exports
  everything again.
- **Recovery:** one successful scheduled run; `exported_at` in the gold `manifest.json` is
  fresh; the next two `GoldAgeMinutes` values are at most 90 (about 60 when on schedule).

### Alarm: headway-missed-minutes

- **Meaning:** 5 or more of the 60 minutes ending at the newest curated minute have no ingest
  manifest. The transform counts them from the curated manifests and writes
  `MissedRunsLastHour` as an embedded-metric log line. Gaps this size cost capture completeness
  and, past 5 minutes without fresh data, label the hour a data outage. Missing data does not
  breach: a transform that stopped is covered by the two gold alarms.
- **First 3 commands:**
  ```sh
  aws cloudwatch get-metric-statistics --namespace AWS/Lambda --metric-name Invocations --dimensions Name=FunctionName,Value=headway-ingest-rt --start-time $(date -u -v-2H +%FT%TZ) --end-time $(date -u +%FT%TZ) --period 300 --statistics Sum
  aws scheduler get-schedule --name headway-ingest-rt --query '{State:State,Expr:ScheduleExpression}'
  aws logs tail /aws/lambda/headway-ingest-rt --since 1h --filter-pattern '?ERROR ?Task timed out ?Throttl'
  ```
- **Likely causes:** the ingest schedule was disabled or throttled, an ingest deploy broke the
  function ([headway-ingest-rt-errors](#alarm-headway-ingest-rt-errors)), or a scheduler outage
  ([Missed invocations](#simulation-missed-invocations)). Curation lag does not count: the window
  follows the newest curated minute.
- **Fix:** restore the schedule or the function (`terraform apply` after reviewing the plan; it
  changes the account, so confirm first). Lost minutes cannot be recovered; they stay in that
  hour's `missed_runs`.
- **Recovery:** the Invocations count is back to about 5 per 5 minutes; after the next curation
  and transform run `MissedRunsLastHour` drops below 5 as the gap leaves the 60-minute window.

### Alarm: headway-arrival-coverage-low

- **Meaning:** Release 2 only (`enable_r2`). Fewer than 70% of the scheduled stops of the last
  complete local hour had a usable (high or medium confidence) reconstructed arrival, three
  hours in a row. The transform writes `ArrivalCoveragePct` as an embedded-metric log line in
  service hours (05:00 to 01:00 local); outside them there is no data and the alarm keeps its
  state. Release 2 metrics built on arrivals are thin for these hours.
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-transform --since 4h --filter-pattern ArrivalCoveragePct
  aws s3 cp "s3://$PUBLIC/public/boston/gold/manifest.json" - | head -c 300
  aws logs tail /aws/lambda/headway-ingest-rt --since 15m --filter-pattern '?VehiclePollsCompleted ?CHAOS'
  ```
- **Likely causes:** vehicle positions sampled less often (`VEHICLE_POLLS` back at 1, see
  [ADR-014](ARCHITECTURE_DECISIONS.md#adr-014-vehicle-positions-polled-up-to-four-times-a-minute)), a feed
  outage that covered the hours ([Feed down](#simulation-feed-down)), a GTFS static update that
  changed trips ([GTFS static update](#simulation-gtfs-static-update)), or a service disruption.
- **Fix:** restore the sampling or the feed; for a static update make sure the new feed was
  curated. Past hours are not recomputed, only history for closed days can be rebuilt
  (`rebuild_history`).
- **Recovery:** the next `ArrivalCoveragePct` values are 70 or more and the alarm returns to OK
  after the first good hour.

### Alarm: headway-api-5xx

- **Meaning:** the public metric API (R4, only with `enable_r4`) returned 5 or more 5xx responses
  in 5 minutes. Causes: the gold export unreadable (502 `data_unavailable`), a query over the 5 s
  limit (504), Lambda throttling because the reserved concurrency (default 50) is exhausted, or a
  bad image.
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-api --since 30m --filter-pattern '?ERROR ?Traceback ?data_unavailable'
  aws logs tail /aws/apigateway/headway-api-access --since 30m | grep -E '"status":"5'
  aws lambda get-function-concurrency --function-name headway-api
  ```
- **Likely causes:** the public bucket or `gold/manifest.json` missing (check
  [headway-gold-stale](#alarm-headway-gold-stale) first); a burst above the reservation (raise
  `api_reserved_concurrency` only after checking the account limit in DEPLOY, Release 4); a new image
  that fails to import.
- **Fix:** restore the gold export, or roll `api_image_uri` back to the previous tag and `make deploy`.
  The API is read-only and stateless: turning it off is `enable_r4 = false`.
- **Recovery:** `curl -s "$(terraform -chdir=infra/main output -raw api_url)/v1/meta"` returns 200 and
  the alarm returns to OK within 5 minutes.

### Alarm: headway-train-errors

- **Meaning:** the weekly training Lambda (R3, only with `enable_r3`) ended in an error: an unhandled
  exception, the 300 s timeout or an out-of-memory kill, at least once in an hour. A run that
  returns `baselines_only`, `no_data` or `skipped: locked` is not an error and does not alarm.
  The job has no retry, so the next scheduled run is Monday 06:00 UTC.
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-train --since 3h --filter-pattern '?ERROR ?Traceback ?"Task timed out" ?"Runtime exited"'
  aws logs tail /aws/lambda/headway-train --since 3h | grep REPORT     # Duration and Max Memory Used
  aws s3 ls s3://<raw>/state/forecast_examples/metric_version=1/ | tail -3
  ```
- **Likely causes:** more rows than the function can hold (3008 MB, the account cap, 300 s: about 1.2 KB
  of resident memory per example plus about 0.5 GB, so about 1.8 M examples fit; a real 56-day window is about 5 M,
  see [Training memory](MEASUREMENTS.md#training-memory-under-the-3008-mb-account-cap-2026-11-28)); an unreadable or half-written `state/forecast_*` object; a bad image
  after a deploy. See the failure table under [Training job](#training-job).
- **Fix:** read the log, then run it by hand: `aws lambda invoke --function-name headway-train --cli-read-timeout 330 --payload '{}' out.json`.
  For a timeout or memory kill lower `TRAIN_MAX_ROWS_PER_DAY` or raise the memory or timeout in
  `infra/main/train.tf` and deploy. Nothing live changes on a failed run: `models/forecast/latest.json`
  is only written after a successful run.
- **Recovery:** the manual invoke returns a `status` (`trained`, `baselines_only` or `no_data`); the
  alarm returns to OK after an hour with no error.

### Alarm: headway-train-job-failed

- **Meaning:** the weekly training's run record (`models/forecast/last_run.json`, written by the
  GitHub Actions job or by the Lambda) says the last run `failed`, or its last run finished more
  than 9 days ago (`TrainJobFailed` of 1; the transform emits it every hour while R3 is on).
  This is the job's counterpart of [headway-train-errors](#alarm-headway-train-errors), which only
  sees the Lambda. Nothing live changes on a failed run: `models/forecast/latest.json` is written
  only after a successful one.
- **First 3 commands:**
  ```sh
  aws s3 cp s3://<raw>/models/forecast/last_run.json -          # status, host, error, workflow_run
  gh run list --workflow train.yml --limit 5                    # the workflow's own history
  gh run view <run id> --log-failed
  ```
  `error` is the exception of a failed run; `workflow_run` links its log. An `error` that says "the
  runner was killed" or "failed before it wrote a record" means the process died (out of memory, a
  cancelled run): open the log. A stale record with status `trained` means no run for 9 days: the
  schedule stopped.
- **Likely causes:** out of memory on the runner (the 56-day window measured on 30 Nov fits a
  standard runner, see [MEASUREMENTS](MEASUREMENTS.md#training-on-a-github-actions-runner-measured-30-nov)); the
  role cannot be assumed (`AWS_TRAIN_ROLE_ARN` unset or wrong, the trust is `main` only); GitHub paused
  the schedule (a scheduled workflow stops after 60 days without repository activity); a held
  `mlflow/train.lock` (a Lambda run in progress, or a run that died: stale after 90 minutes for the
  job, 20 for the Lambda).
- **Fix:** read the log and fix the cause; run it by hand: `gh workflow run train.yml` (or Actions,
  Run workflow; `window_days` shortens the window). If the schedule stopped, enable the workflow
  again on GitHub and dispatch once.
- **Recovery:** the next successful run (`trained`, `baselines_only` or `no_data`) rewrites the
  record; `TrainJobFailed` is 0 at the next transform run and the alarm clears after the hour.

### Budget forecast alert

AWS Budgets also mails `budget_email` when the month's **forecast** passes USD 15, besides the
actual-spend alerts at USD 12 and 15. It is not a CloudWatch alarm (no SNS, no runbook anchor of
its own); the steps are these. **Meaning:** at the current rate the month will cost more than
USD 15. **First 3 commands:**

```sh
aws ce get-cost-and-usage --time-period Start=$(date -u +%Y-%m-01),End=$(date -u +%F) --granularity DAILY --metrics UnblendedCost --group-by Type=DIMENSION,Key=SERVICE
aws s3 cp "s3://$PUBLIC/public/boston/gold/cost_daily.parquet" /tmp/cost_daily.parquet
aws budgets describe-budget --account-id $(aws sts get-caller-identity --query Account --output text) --budget-name headway-monthly
```

**Likely causes:** a Lambda in a retry loop, `VEHICLE_POLLS=4` with a larger memory size, a
growing log group, or a drill left on. **Fix:** remove the cause; if it is the design, raise
`budget_limit_usd` with a note in [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md).
**Recovery:** the forecast drops under USD 15 after a few days at the lower rate.

## Gold releases

Gold is published as immutable releases (`gold/releases/<run_id>/`) behind one pointer,
`gold/current.json`, which the API, site and Streamlit read ([ADR-027](ARCHITECTURE_DECISIONS.md)).

### Rollback: switch the pointer to the previous release

Use this when a release that passed the gate is wrong (or `report` mode let a bad one through). One
command, no data is copied or deleted:

```sh
HEADWAY_PUBLIC_BUCKET=headway-public-<account> make rollback-gold            # previous good release
HEADWAY_PUBLIC_BUCKET=headway-public-<account> make rollback-gold RELEASE=<run_id>   # a named one
```

It prints `gold now serves release <id>`. Readers pick it up within the pointer's 30 s cache plus
their own refresh (the API checks every 60 s). The release rolled back from is recorded as
`retired` in the pointer so retention never counts it as a predecessor. Roll back the MotherDuck
copy by hand if it matters (`headway.release` does not touch it); the next successful run
republishes it. Check with `uv run python -m headway.release status` and the `release_id` in
`/v1/meta`. The next transform run exports a new release on top as usual: rolling back does not stop
the schedule, so if the bug is in the model, fix it first or set `release_gate_mode = "enforce"`.

### Release retention

The transform keeps the live release and its five predecessors. A release that leaves that window
is tagged `headway-retention=expired` (the role can tag, not delete); a bucket lifecycle rule
expires tagged objects 7 days later. The tag is cleared again if a rollback makes the release
protected. To see what is tagged: `aws s3api get-object-tagging --bucket headway-public-<account>
--key public/boston/gold/releases/<run_id>/manifest.json`. To stop an expiry, remove the tag the same
way (`put-object-tagging` with an empty TagSet). Nothing else deletes releases.

## Simulations

Each of the six failures below is replayed in CI by `tests/simulations/` against the real ingest,
curation and dbt code (no AWS): it asserts that the failure is detected, that the affected hours
are labelled and kept out of the metrics, and that the pipeline recovers. The sections say what
the drill means in production and how to confirm recovery there. Where a failure can be caused
on purpose in the deployed pipeline, the section links to its [live drill](#live-drills).

### Simulation: feed down

- **Replay:** `tests/simulations/test_feed_down.py`: 5 minutes down (freshness warns, hour still
  counts) and 10 minutes down (freshness fails, the hour is a data outage), then recovery.
- **Meaning:** the MBTA feeds are unreachable. Ingest still runs, claims each minute and records
  every feed as `status = error`. The Lambda succeeds, so the Errors alarms stay quiet; the
  `headway-feed-errors` alarm fires after 5 minutes of errors
  ([alarm](#alarm-headway-feed-errors)). The data shows it too: `feed_gap_min` (warn at 5, fail at 10 minutes of an hour without
  fresh trip updates and vehicle positions), `agg_pipeline_health` error statuses, and the
  capture-completeness objective. An hour with fewer than 55 capture minutes is labelled
  `data_outage`, excluded from every metric and counted in `n_excluded_outage`.
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-ingest-rt --since 15m --filter-pattern '?error ?CHAOS'
  curl -s -o /dev/null -w '%{http_code}\n' https://cdn.mbta.com/realtime/VehiclePositions.pb
  aws s3 cp "s3://$PUBLIC/public/boston/live/vehicles_latest.json" - | head -c 200
  ```
- **Likely causes:** the MBTA API or the network is down, the URL or key changed, or a live drill
  is running ([start and stop](#live-drills)). Compare with [SLO.md](SLO.md) before calling it an
  incident.
- **Fix:** none on our side if the feed is down; if the URL changed, update
  `config/cities/boston.yaml` and redeploy. If a drill is running, stop it.
- **Recovery:** the ingest summary lines show `statuses` all `ok` again; `feed_gap_min` of the
  next hour is 0; the outage hours stay labelled `data_outage` (history is not rewritten);
  capture completeness returns to 100% for new minutes.

### Simulation: missed invocations

- **Replay:** `tests/simulations/test_missed_runs.py`: three scheduled minutes never invoked.
- **Meaning:** the scheduler (or the function) skipped minutes. They leave no manifest. Three
  missed runs in an hour make it a `data_outage` hour even though the capture window is
  complete (57 of 60 minutes), and each missed minute spends capture-completeness budget (3 of
  180 minutes in the replay is 2.5 times the budget).
- **First 3 commands:**
  ```sh
  aws cloudwatch describe-alarms --alarm-names headway-ingest-rt-invocations-low --query 'MetricAlarms[].StateValue'
  aws scheduler get-schedule --name headway-ingest-rt-every-minute --query State
  aws s3 ls "s3://$RAW/manifests/boston/dt=$(date -u +%F)/hour=$(date -u +%H)/" | wc -l
  ```
- **Likely causes:** see [headway-ingest-rt-invocations-low](#alarm-headway-ingest-rt-invocations-low).
- **Fix:** restore the schedule; lost minutes cannot be recaptured (the feed is live only).
- **Recovery:** every new minute has a manifest; `missed_runs` is 0 for the next hour; the
  objective recovers as clean minutes dilute the day (see the error budget in
  [SLO.md](SLO.md#error-budget)).

### Simulation: duplicate delivery

- **Replay:** `tests/simulations/test_duplicate_delivery.py`: one minute delivered twice.
- **Meaning:** EventBridge delivers at least once, so a minute can reach ingest twice. The first
  delivery claims the minute with a conditional create and owns its manifest; the second writes a
  duplicate record under `manifests/boston/duplicates/` and does nothing else. Nothing is counted
  twice. One duplicate warns (`duplicate_deliveries`, warn 1, fail 5 per hour); it is not an outage.
- **First 3 commands:**
  ```sh
  aws s3 ls "s3://$RAW/manifests/boston/duplicates/dt=$(date -u +%F)/" --recursive | tail -5
  aws logs tail /aws/lambda/headway-ingest-rt --since 1h --filter-pattern 'duplicate delivery'
  aws cloudwatch get-metric-statistics --namespace AWS/Lambda --metric-name Invocations --dimensions Name=FunctionName,Value=headway-ingest-rt --start-time $(date -u -v-1H +%FT%TZ) --end-time $(date -u +%FT%TZ) --period 3600 --statistics Sum
  ```
- **Likely causes:** normal at-least-once delivery; five or more in an hour suggests a scheduler
  or a retry setting problem ([Duplicate deliveries](INCIDENTS.md#duplicate-deliveries),
  [Lambda asynchronous retries](INCIDENTS.md#lambda-asynchronous-retries)).
- **Fix:** none for isolated duplicates. If many, check the schedules and function configs still
  have `maximum_retry_attempts = 0` (`tests/unit/test_scheduler_config.py` guards it in code).
- **Recovery:** `duplicate_deliveries` returns to 0 for the next hour; grain tests on
  `stg_manifests` and `int_captures` stay green.

### Simulation: invalid coordinates

- **Replay:** `tests/simulations/test_invalid_coordinates.py`: 50 vehicles with impossible
  positions in one capture (warn), then 250 over five captures (fail).
- **Meaning:** vehicles outside the service area are quarantined with their reason, never
  dropped silently, and the valid vehicles of the same capture are still used.
  `invalid_coordinate_share` warns at 0.5% and fails at 5% of the hour's vehicle rows. It is a
  data-quality signal, not an outage.
- **First 3 commands:**
  ```sh
  aws s3 ls "s3://$RAW/quarantine/boston/" --recursive | tail -5
  aws logs tail /aws/lambda/headway-curate --since 1h --filter-pattern 'invalid_coordinates'
  aws s3 cp "s3://$PUBLIC/public/boston/gold/agg_quality_checks_hourly.parquet" /tmp/quality.parquet && echo downloaded
  ```
- **Likely causes:** an upstream bug in the vehicle feed, a bounding-box change in
  `config/cities/boston.yaml`, or a parser change.
- **Fix:** if the feed is wrong, nothing; if the box is wrong, correct it and redeploy. Quarantined
  rows are kept for inspection and can be reprocessed from raw.
- **Recovery:** the share returns to under 0.5% in the next hour; the quarantine table stops
  growing for that reason.

### Simulation: GTFS static update

- **Replay:** `tests/simulations/test_static_update.py`: a second feed version, effective on the
  day it is loaded, next to the first.
- **Meaning:** the MBTA publishes a new schedule. Each service date joins exactly one feed
  version (the latest whose start date has passed), so a mid-day load switches the schedule per
  service date without doubling trip stops. `schedule_join_coverage` (warn under 90%, fail under
  70%) shows whether the realtime trips still match the schedule.
- **First 3 commands:**
  ```sh
  aws s3 ls "s3://$RAW/curated/boston/static/table=feed_info/"
  aws logs tail /aws/lambda/headway-static --since 26h
  aws s3 cp "s3://$PUBLIC/public/boston/gold/agg_quality_checks_hourly.parquet" /tmp/quality.parquet && echo downloaded
  ```
- **Likely causes:** a routine MBTA update (expected a few times a year); a coverage drop right
  after one means the new feed renumbered trips the realtime feed still reports the old way.
- **Fix:** none for a normal switch. A persistent drop under 90% is a matching problem to
  investigate; the previous version stays loaded and can still be read.
- **Recovery:** `schedule_join_coverage` is at or above 90% for the hours after the effective
  date; the previous service dates keep their old version in the history.

### Simulation: MotherDuck unavailable

- **Replay:** `tests/simulations/test_md_down.py`: three transform runs, the middle one with the
  `md_down` drill active.
- **Meaning:** the publish step fails, but gold is exported to S3 first, so the app (which reads
  S3) is unaffected and only MotherDuck consumers are stale. The run raises (the errors alarm
  fires), logs `publish_error`, is recorded as `failed` with `gold_exported_at` set and
  `gold_published` false, and counts as a bad slot for the transform-success objective. Gold
  freshness is not affected.
- **First 3 commands:**
  ```sh
  aws logs tail /aws/lambda/headway-transform --since 2h --filter-pattern '?publish_error ?"MotherDuck publish failed" ?CHAOS'
  aws s3 cp "s3://$PUBLIC/public/boston/gold/manifest.json" - | head -c 300
  aws ssm get-parameter --name /headway/chaos --query Parameter.Value --output text
  ```
- **Likely causes:** a MotherDuck outage, a rotated or expired token in
  `/headway/motherduck_token`, a DuckDB/extension version mismatch
  ([DuckDB version not supported by MotherDuck](INCIDENTS.md#duckdb-version-not-supported-by-motherduck),
  [MotherDuck extension directory was read-only](INCIDENTS.md#motherduck-extension-directory-was-read-only)),
  or a live drill (the last command shows an active switch).
- **Fix:** restore access or the token (`aws ssm put-parameter --name /headway/motherduck_token
  --type SecureString --overwrite --value ...` changes the account: confirm first). No replay is
  needed: the next run publishes everything again.
- **Recovery:** the next scheduled run logs no `publish_error`, `gold_published` is true, and
  `SHOW TABLES FROM headway;` in MotherDuck shows fresh tables; the failed slot stays in that
  day's transform-success numbers.

## Closed-day facts

The four heavy facts (`int_vehicle_stop_events`, `fct_reconstructed_arrivals`, `fct_headways`,
`fct_stop_predictions`) are computed once per closed service day and kept as immutable Parquet in
`s3://<raw>/state/facts/<table>/metric_version=<N>/service_date=YYYY-MM-DD/part.parquet`
([ADR-024](ARCHITECTURE_DECISIONS.md#adr-024-account-lambda-memory-cap)). A service day closes at
06:00 local on the next day. Every scheduled run lists the state first: a window day that has all
four partitions at the current versions is read from state, every other day (open, or closed and
not persisted yet, for instance after a missed run) is built from raw data, and the closed ones are
written at the end of the run. The summary line shows `facts_computed_days`, `facts_loaded_days`
and `facts_written`.

- **Look at the state:** `aws s3 ls s3://headway-raw-<account>/state/facts/fct_headways/metric_version=1/`
  lists one folder per day; a day missing from one of the four tables is built again by the next
  run. A closed day with no rows in a table has an empty partition (it is not built again).
- **`fct_reconstructed_arrivals` and `fct_headways` are at version 3** (bracketed arrivals of runs
  observed about once a minute are moved earlier by their share of the expected dwell, from the
  `reconstruction_dwell` seed; 15- and 30-second runs are left uncorrected, ADR-026;
  [VALIDATION](VALIDATION.md); `fct_headways` reads those arrivals). The other two tables stay at
  version 1. The first run after deploying finds no version-3 partition, so it builds those two
  tables for every window day (the plan is per table: the other two load from state) and writes
  the closed days; about 6-7 minutes on Lambda, and it persists v3 itself at its end. To keep it
  short, backfill straight after the deploy with one `rebuild_facts` call per range of at most 14
  days and `metric_version` 3: a call writes the tables at its version, so version 3 writes both.
  The call builds one service day at a time (about 20 s each on Lambda), persists each as it
  finishes and stops with `partial: true` and `days_remaining` when the next day does not fit the
  time left: invoke the same payload again. Walk back from the latest closed day, newest
  range first, until every closed day of the window is covered:
  ```sh
  # 1. deploy the image (make lambda-zip / make deploy, see DEPLOY.md), then:
  aws lambda invoke --function-name headway-transform --cli-read-timeout 930 \
    --cli-binary-format raw-in-base64-out \
    --payload '{"task":"rebuild_facts","from":"2026-11-13","to":"2026-11-26","metric_version":3}' \
    /dev/stdout
  # 2. check: every closed day of the window has a version-3 partition for both tables
  aws s3 ls s3://headway-raw-<account>/state/facts/fct_reconstructed_arrivals/metric_version=3/
  aws s3 ls s3://headway-raw-<account>/state/facts/fct_headways/metric_version=3/
  # 3. the next scheduled run: facts_loaded_days lists the closed days, duration_ms under 300000
  ```
  Versions 1 (arrivals) and 2 (headways) stay in the bucket and are never read again; version 2 of
  `fct_reconstructed_arrivals` was never used. Roll back by setting both versions back in
  `facts_state.py` and deploying: the old partitions are still there.
- **Then rebuild the closed-day history, in this order** (the history families that read
  reconstructed arrival times are all at version 4, `history.ARRIVAL_TIMES_VERSION` (the facts stay at 3; version 3 of the history was never written): `actual_deviation`,
  `headway_adherence`, `ett`, `prediction_accuracy`, `countdown_accuracy`, `slo` and
  `arrival_reconstruction`; `stop_deviation` does not read arrivals and stays at version 1;
  `tests/unit/test_history_lineage.py` keeps that list true). Closed days written at the old
  versions stay in the bucket and are never read again; days before and after the deploy would
  otherwise be on different methods. One call with `metric_version` 4 writes every table at
  version 4, at most 14 days per call, walking back from the latest closed day, and it needs the
  curated raw data of the range (it builds the window from the oldest day):
  1. deploy the image;
  2. `rebuild_facts` with `metric_version` 3 (above), so the scheduled runs are cheap again;
  3. `rebuild_history`, per range of at most 14 days, until every closed day has version 4:
     ```sh
     aws lambda invoke --function-name headway-transform --cli-read-timeout 930 \
       --cli-binary-format raw-in-base64-out \
       --payload '{"task":"rebuild_history","from":"2026-11-13","to":"2026-11-26","metric_version":4}' \
       /dev/stdout
     aws s3 ls s3://headway-public-<account>/public/boston/history/table=agg_actual_deviation_daily/metric_version=4/
     ```
  4. check the next scheduled run: `history_written` lists the day that closed, and the Release 3
     incident baseline (`agg_actual_deviation_hourly`) has version-4 days only.
  Not covered by this: the training examples that use arrival times as targets
  (`state/forecast_examples`, `forecast_state.py`) stay at their version; bump and rebuild them
  (`rebuild_forecast_examples`, [DEPLOY](DEPLOY.md)) before the next training run if the targets
  should use the corrected arrivals.
- **Refit the dwell table** (a change of definition, so bump the versions above and backfill):
  build the facts locally from a read-only copy of production, then
  `uv run python scripts/fit_reconstruction_dwell.py --db .local/prod_test.duckdb --from <first> --to <last>`
  writes `dbt/headway/seeds/reconstruction_dwell.csv`. The fit reads only our own STOPPED_AT data.
  Do not refit from the lookback window inside the pipeline: a persisted closed day would then
  depend on when it was computed. The 15 s and 30 s spacing classes are deliberately absent from
  the seed (uncorrected). Once at least three full days of the guarded cadence exist (live since 30 Nov 19:21Z, so counted from 1 Dec; polls at about 19, 30 and 45 s: intervals of 12, 15 and 33 s, not a uniform 15 s; spacing classes come from the measured intervals), refit on them, with spacing classes taken from the measured intervals
  (add the two columns back to the script's emitted classes, the model's `dwell_cells` and the seed
  schema), run `make validate` on days after the fit window, and only keep the columns if the
  four-poll bracketed stops improve there.
- **Backfill or rebuild a range of days** (at most 14 days per call; it builds the window from
  the oldest day of the range, writes the days of the range that have no object yet for the
  tables at that version, and never touches gold):
  ```sh
  aws lambda invoke --function-name headway-transform --cli-read-timeout 930 \
    --cli-binary-format raw-in-base64-out \
    --payload '{"task":"rebuild_facts","from":"2026-11-12","to":"2026-11-25","metric_version":1}' \
    /dev/stdout
  ```
- **Change a definition:** state is never edited. Bump the version of the table in
  `dbt/headway_transform/facts_state.py` (`FACT_VERSIONS`), deploy, then run `rebuild_facts` with
  the new `metric_version`. Until a day exists at the new version it is built by every run; the
  old version stays where it is. Add a test first: `tests/unit/test_incremental_equivalence.py`
  must still show an incremental build equal to a full one.
- **Redo one bad day** (late data that missed the 3 h margin): delete the four objects of that
  day under the current version, then the next run builds and writes it again. Do this only for
  the day and version you mean; nothing else rereads the old objects.
- **Switch it off:** set `HEADWAY_INCREMENTAL_FACTS=false` on the function (or an unreadable
  state does it by itself for one run): every run builds the whole window as before. It is slower
  and has to fit in 900 s, see
  [`headway-transform-duration-high`](#alarm-headway-transform-duration-high).

## Training job

The weekly forecast training (only with `enable_r3`; ADR-019). Monday 06:00 UTC, no retry. **Where
it runs is one flag, `training_host` in `terraform.tfvars`:**

| `training_host` | Runs on | The Lambda's schedule | Alarm on failure |
| --- | --- | --- | --- |
| `lambda` (default) | the `headway-train` Lambda | enabled | [headway-train-errors](#alarm-headway-train-errors) and [headway-train-job-failed](#alarm-headway-train-job-failed) |
| `github_actions` | the `train` workflow (`.github/workflows/train.yml`) | disabled; the function stays for a manual run on a window that fits 3008 MB | [headway-train-job-failed](#alarm-headway-train-job-failed) |

Use the Lambda for small windows (about 1.8 million examples fit its 3008 MB account cap); a real
56-day window is about 5 million, so use `github_actions`. Both run the same code (`_train`), the
same gate and write the same registry entry, MLflow run and run record. Switching is `terraform
apply` with the new value and, for `github_actions`, setting two repository variables from the
outputs (DEPLOY, "Training on GitHub Actions"). It reads the closed service days the transform keeps in `s3://<raw>/state/forecast_*`,
backtests, trains one model over the lines past the gate, and logs to MLflow. An error, timeout or
out-of-memory kill of the Lambda raises [headway-train-errors](#alarm-headway-train-errors), a failed
or missing workflow run [headway-train-job-failed](#alarm-headway-train-job-failed); a
`baselines_only` result raises neither.

**The run record** (`aws s3 cp s3://<raw>/models/forecast/last_run.json -`): `status` (`trained`,
`baselines_only`, `no_data`, `skipped_locked` or `failed`), `host` (`lambda` or `github_actions`),
`started_at`, `finished_at`, `duration_ms`, `examples`, `model_version`, `mlflow_run_id`,
`gate_passed_lines`, `git_sha`, `workflow_run` (the log) and `error`.

**What a run returns** (the invocation result and the log line): `status` is `trained`,
`baselines_only` (no line passed the gate: `gate_reasons` says why per line, nothing under
`models/` changes), `no_data` (no partitions yet: the transform has not written closed days) or the
result is `{"skipped": "locked"}` (another run holds `mlflow/train.lock`).

**Run it by hand:** on the Lambda, `aws lambda invoke --function-name headway-train --payload '{}'
out.json`; on GitHub, `gh workflow run train.yml` (optionally `-f window_days=28`) and
`gh run watch`. The job can also be run anywhere with the role's rights:
`RAW_BUCKET=<raw> uv run --project ml python -m headway_ml.train_job`.

**Read the experiments:** `aws s3 cp s3://<raw>/mlflow/mlflow.db .` and, in the `ml/` environment,
`uv run mlflow ui --backend-store-uri sqlite:///$PWD/mlflow.db --default-artifact-root s3://<raw>/mlflow/artifacts`
Each run has the data window, the folds,
the git sha, `gate_reason.<line>` for every line left out, and the pooled metrics.

**The model that is live:** `aws s3 cp s3://<raw>/models/forecast/latest.json -`. To go back to an
earlier version, write `latest.json` again with that `version` and `path`
(`models/forecast/v<N>/`); version directories are never deleted by the job.

**Failure modes**

| Symptom | Cause | What to do |
| --- | --- | --- |
| `status: no_data` | no `state/forecast_examples/metric_version=1/` objects | check the transform logs for `forecast state write failed`; backfill with `rebuild_forecast_examples` |
| `skipped: locked` for more than 20 minutes | a run died holding `mlflow/train.lock` | the lock is replaced after 20 minutes (90 for a run started by the workflow); or delete the object |
| timeout or out-of-memory | more rows than 3008 MB holds (about 1.2 KB per loaded example plus 0.5 GB: 451 k examples peak at 1.5 GB, 1.8 M at 2.9 GB, 2.2 M is OOM-killed under the cap; a real 56-day window is about 5 M) | the memory cannot be raised (account cap, ADR-024); set `training_host = "github_actions"` ([TRAINING_GITHUB_ACTIONS](TRAINING_GITHUB_ACTIONS.md)) |
| the run failed after the lock was taken | the database is uploaded anyway (with the half-finished run) | read the log, fix, run again |

## Incident summaries (LLM)

The transform writes `agg_incidents.summary_text` after the build (Release 3; ADR-008). It uses a
language model when it has a key and the daily cap allows, and the deterministic template otherwise.
Nothing here pages anyone; look at it when the Incidents page shows many "template used" badges.

**The key.** SSM SecureString `/headway/openai_api_key`, created by hand (it is not in Terraform):
`aws ssm put-parameter --name /headway/openai_api_key --type SecureString --value '<key>' [--overwrite]`.
Delete it (`aws ssm delete-parameter --name /headway/openai_api_key`) to switch the model off: the
next run uses the template, nothing else changes. Rotate by `put-parameter --overwrite`; a warm
container picks it up on its next run (the key is read on every run).

**The cap.** `HEADWAY_INCIDENT_LLM_DAILY_CAP` model calls per UTC day (default 50), counted across
runs from `state/incident_summaries/`. An exhausted cap shows as `rejection_reason =
daily_cap_reached` on the template summaries and `incident_llm_capped` in the run summary.

**The run summary** (transform log, `incident_*`): `incident_summaries_generated`, `_llm`,
`_template`, `incident_llm_calls`, `incident_llm_rejections`, `incident_llm_errors`,
`incident_llm_capped`. A summary exists once per incident version; an open incident is refreshed
every 3 hours.

**Rejections.** A model text that fails the number or causal check is dropped and the template is
used (`number_check = rejected`, `rejection_reason` names the number or phrase). A few are normal.
To read them: `aws s3 cp s3://<raw>/state/incident_summaries/dt=<day>/rows.parquet .` and filter
`number_check = 'rejected'`. A sudden run of rejections with a plausible text usually means the
evidence format changed (the dbt unit test `incident_evidence_json` and
`tests/unit/test_incident_evidence_shape.py` pin it) or the check is too strict for a new wording:
change the check or the instruction, never the stored text.

| Symptom | Cause | What to do |
| --- | --- | --- |
| every summary says `no_api_key` | the parameter is absent, misnamed, or the role lacks `ssm:GetParameter` | create it; check the `ReadOpenAiKey` statement in `infra/main/pipeline.tf` |
| `llm_error: LlmError` on many rows | provider outage, key revoked, quota | the template is in use meanwhile; fix the key or wait |
| `incident_summary_status: failed` | the step raised (logged: "incident summaries failed") | read the log; the export and publish continue with empty summary columns |
| cost higher than expected | the cap is per day, not per hour | lower `HEADWAY_INCIDENT_LLM_DAILY_CAP` |

## Analyst evals

`docs/EVALS.md` is the last real-model run of the analyst on the 40 questions of
`evals/questions.yaml`, over the frozen snapshot `evals/snapshot/` (the demo-r2 capture of
2026-11-22/23; rebuild it only on purpose with `uv run python -m evals.build_snapshot`, which
changes every gold answer). Nothing here touches AWS and nothing runs in CI except the scripted
`--fake` mode that tests the scorer.

**Run it:** `OPENAI_API_KEY=sk-... make evals`. It writes `docs/EVALS.md`, prints the cost, and
exits 1 when a threshold fails (numeric correctness >= 90%, unsupported claims <= 2%, refusal
correctness 100% on insufficient data and injection, p90 latency <= 10 s) or when the cost guard
cut the run short, 2 without a key. Commit the report only after a full real run.

**Cost:** about 2 model turns per question, roughly 1,000 to 2,000 tokens each with the five tool
definitions: a full run of `gpt-4o-mini` (the default; `--model` or `HEADWAY_ANALYST_LLM_MODEL`
change it) costs a few cents. `--max-cost` (default 0.50 USD) stops before a question that would
cross it and marks the run incomplete; `--max-questions N` and `--category C` run a part (a partial
report says so). A model without a price in `evals/run.py` reports "cost unknown": bound it with
`--max-questions`.

**Reading a failure:** the report lists each failed question verbatim with the gold values, the
status, the shown text, the model's draft, the checker's problems and the tool results (rows and
SQL). `could_not_verify` with a plausible draft means the check blocked it: fix the instruction or
the check (ADR-008), never the gold. A right number that is blocked usually means a missing sign: write a negative value as `-86 s`
or `86 s early`; `86 s` alone reads as positive (ADR-008, change log).

`make evals EVALS_ARGS="--fake --inject-faults"` must fail and name three questions (a wrong
number, an invented number, a wrong direction); if it does not, the scorer is broken.

## Alert classifier pilot

A pilot (`docs/ALERT_CLASSIFIER.md`, once generated); nothing in production depends on it.

**Label:** `uv run python scripts/export_alerts_for_labelling.py --local .local/replay` (or
`--s3-bucket <raw bucket>`, read-only) writes about 50 distinct alerts to `evals/alert_labels.csv`
with an empty `label` column and refuses to overwrite a file that already has labels (`--force`
overrides). Fill `label` by hand with one of the six classes in `evals/ALERT_LABELLING.md`.

**Report:** `make alert-classifier` (runs in `ml/`, needs no AWS) compares the rule baseline and TF-IDF
with logistic regression on the same seeded stratified 5-fold split and writes
`docs/ALERT_CLASSIFIER.md`. It exits 1 and names the rows while any label is empty or unknown.
With `OPENAI_API_KEY` set it also runs the LLM zero-shot model (about 50 short calls, a fraction of
a cent with the default `gpt-4o-mini`; `HEADWAY_ALERT_LLM_MODEL` changes it); without a key the
report lists it as not run. Fifty rows is a small sample: read differences of a few points as noise.

## Weather fetch

With `enable_r3` the daily static Lambda also refetches the last 21 days of NOAA daily weather into
`curated/<city>/table=weather_daily/` (ADR-022). A failure never fails the GTFS load: look for
`"weather": {"status": "error", ...}` in the `headway-static` log line. The comparison keeps its
earlier days and the weather table simply stops growing until the next successful run; the NCEI
service has no SLA and trails real time by about a week.

## Capturing the official slow-zone snapshot by hand

The site compares the slow segments it observes with the MBTA's list of speed restrictions
([ADR-025](ARCHITECTURE_DECISIONS.md#adr-025-official-slow-zone-list-a-hand-captured-snapshot)). The
list is a **snapshot typed in by a person**: the seed `dbt/headway/seeds/official_speed_restrictions.csv`
is committed with its header and no rows, and until it has rows the site says "official list not
captured yet". Nothing fetches the MBTA's page. **Do not script, scrape or schedule requests to the
MBTA's speed-restrictions page or the Open Data Portal**: the MBTA's Terms of Use bar data
harvesting and use that overburdens the site. Read the page in a browser, as a rider would.

**When:** the first time, then when the site's snapshot date is old enough to mislead (a month is a
reasonable limit; restrictions last weeks). The date shows on `/slow-zones` and in
`/v1/slow-zones` (`official.snapshot_date`).

1. Open the MBTA's public speed-restrictions page in a browser. Note its address: it goes in every row.
2. In `official_speed_restrictions.csv`, replace the rows with one row per restriction on the page
   (the file is a whole snapshot, not a log). Columns:
   `restriction_id` (your own short id, unique, for example `RL-01`), `line` (as the site names it:
   `Red`, `Orange`, `Blue`, `Green-B`, `Green-C`, `Green-D`, `Green-E`, `Mattapan`), `location_text`
   (the MBTA's own wording, unchanged), `direction` (as worded, or empty), `speed_limit_mph`,
   `reason` (as worded, or empty), `date_reported` (`YYYY-MM-DD`), `source_url` (the page's address)
   and `captured_on` (today, `YYYY-MM-DD`). Quote a field that contains a comma. Copy only what the
   page shows; leave a field empty rather than guess.
3. In `official_restriction_segments.csv` give each restriction the segments it covers: one row per
   segment, `restriction_id`, `line`, `direction_id` (0 or 1), `from_stop_id`, `to_stop_id`. Segments
   are two neighbouring platform stops of one direction, as in `agg_headway_segment_window`; list them
   with:

   ```sh
   uv run --project dbt python - <<'PY'
   import duckdb
   print(duckdb.connect(".local/headway.duckdb", read_only=True).sql(
       "select line, direction_id, segment_order, from_stop_id, from_stop_name, to_stop_id, to_stop_name "
       "from agg_headway_segment_window where window_label = 'last_24h' order by 1, 2, 3"))
   PY
   ```

   A restriction you cannot place stays unmapped on purpose: it is shown as "on the official list,
   not matched to a segment", never dropped.
4. Check and commit:

   ```sh
   HEADWAY_ENABLE_R2=true HEADWAY_ENABLE_R4=true uv run --project dbt dbt build \
     --project-dir dbt/headway --profiles-dir dbt/headway --target local \
     --select official_speed_restrictions official_restriction_segments \
     stg_official_speed_restrictions agg_slow_zone_comparison
   ```

   The unique and not-null tests of `stg_official_speed_restrictions` catch a repeated id or a row
   without a line. Commit the two CSV files with a message that names the capture date.
5. The next transform run after the deploy publishes it. Real rows are never copied into tests or mock
   data; the tests use rows labelled FIXTURE.

## Elevator and escalator outages

`agg_accessibility_outages` is built from the `ACCESSIBILITY_ISSUE` alerts already captured; there is
nothing to refresh. If a station shows "out now" for years, that is the MBTA's own announcement
("unavailable until further notice") and its start date, not a stale capture: check the alert id in
the MBTA's alerts. Exact facility status needs the V3 `/live_facilities` feed, a follow-up that
needs an API key and a new ingest (ADR-025).

## Live drills

Two failures can be caused on purpose in the deployed pipeline with the chaos switch
([ADR-017](ARCHITECTURE_DECISIONS.md#adr-017-chaos-switch-for-failure-drills)): `feed_down`
(ingest) and `md_down` (transform). The other four simulations are replay-only.

The switch is the SSM parameter `/headway/chaos`. Terraform does not create it; the first
`put-parameter` does. It holds `{"mode": "feed_down" | "md_down" | "off", "until": "<UTC ISO>"}`
and stops by itself at `until`. A drill is real: hours become `data_outage`, objective budgets are
spent and alarms notify. Announce it, and record it in [INCIDENTS.md](INCIDENTS.md#drills).

**Start `feed_down` for 15 minutes** (macOS `date`; on Linux use `date -u -d '+15 minutes'`):

```sh
UNTIL=$(date -u -v+15M +%Y-%m-%dT%H:%M:%SZ)
aws ssm put-parameter --name /headway/chaos --type String --overwrite \
  --value "{\"mode\":\"feed_down\",\"until\":\"$UNTIL\"}"
```

**Start `md_down` for 15 minutes** (the hourly run is at `:20`, so start between `:06` and `:19`
and the window covers it):

```sh
UNTIL=$(date -u -v+15M +%Y-%m-%dT%H:%M:%SZ)
aws ssm put-parameter --name /headway/chaos --type String --overwrite \
  --value "{\"mode\":\"md_down\",\"until\":\"$UNTIL\"}"
```

**Stop early** (otherwise it ends at `until`):

```sh
aws ssm put-parameter --name /headway/chaos --type String --overwrite \
  --value "{\"mode\":\"off\",\"until\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"}"
```

**Check it is off** (or never set): a missing parameter, an `off` mode and a past `until` all
mean no drill.

```sh
aws ssm get-parameter --name /headway/chaos --query Parameter.Value --output text
aws logs tail /aws/lambda/headway-ingest-rt --since 3m --filter-pattern CHAOS
aws logs tail /aws/lambda/headway-transform --since 70m --filter-pattern CHAOS
```

While a drill is active every invocation logs `CHAOS ACTIVE mode=... until=...`.

What to expect:

| Drill | You should see | Not expected |
| --- | --- | --- |
| `feed_down` 15 min | ingest summary lines with `statuses` all `error`; `feed_gap_min` fail for the hour; the hour labelled `data_outage`; capture completeness spends about 15 minutes of budget; the `headway-feed-errors` alarm after about 5 minutes (5 of 10 minutes with errors) | a Lambda `Errors` alarm (the function does not fail) |
| `md_down` over a `:20` run | one transform run with `publish_error` and `ChaosError`; `headway-transform-errors` alarm; gold `exported_at` still advances; that slot bad for transform success | gold freshness failing |

After the window: confirm recovery with the section of the drill
([Feed down](#simulation-feed-down), [MotherDuck unavailable](#simulation-motherduck-unavailable)),
and add a drill entry to [INCIDENTS.md](INCIDENTS.md#drills).

## Feed-down drill (B9)

Release 2 criterion B9 ([DEPLOY.md](DEPLOY.md#release-2-sign-off)): a feed-down drill recorded
with all five stages, detect, warn, label, alarm and recover. It is a real failure of the real
pipeline for 15 minutes, so it spends error budget and sends an alarm email. Announce it first and
run it once, in service hours, at the start of a clock hour.

**Before:** nothing else running (no deploy, no `rebuild_*`), the previous transform run
succeeded, and the switch is off:

```sh
aws ssm get-parameter --name /headway/chaos --query Parameter.Value --output text   # missing or off
aws logs tail /aws/lambda/headway-ingest-rt --since 3m                                 # statuses ok
```

**Start** (note `T0`, the UTC time of this command, for the record). Start between `:01` and `:03`
so the 15 minutes sit inside one hour:

```sh
T0=$(date -u +%Y-%m-%dT%H:%M:%SZ)
UNTIL=$(date -u -v+15M +%Y-%m-%dT%H:%M:%SZ)    # Linux: date -u -d '+15 minutes'
aws ssm put-parameter --name /headway/chaos --type String --overwrite \
  --value "{\"mode\":\"feed_down\",\"until\":\"$UNTIL\"}"
echo "$T0 -> $UNTIL"
```

**Observe, in order.** Write down the UTC time of each.

| Stage | When | Where | What you should see |
| --- | --- | --- | --- |
| Detect | T0 + 1 min | `aws logs tail /aws/lambda/headway-ingest-rt --since 3m --filter-pattern CHAOS` and the ingest summary lines | `CHAOS ACTIVE mode=feed_down until=...`; `statuses` all `error`; the Lambda itself still succeeds |
| Warn | about T0 + 5 min | the `FeedErrorCount` metric (namespace `Headway`) and, after the next `:20` transform, `feed_gap_min` for the hour in the pipeline health quality checks | feed errors every minute; `feed_gap_min` at least 5 minutes, status warn (fail at 10) |
| Alarm | about T0 + 5 to 10 min | `aws cloudwatch describe-alarm-history --alarm-name headway-feed-errors --history-item-type StateUpdate --max-items 3` and the alarm email | `headway-feed-errors` goes to ALARM (5 of the last 10 minutes with errors). No Lambda `Errors` alarm should fire |
| Label | after the next `:20` transform run (up to about 80 minutes) | public gold: `agg_pipeline_health` for the hour, `agg_quality_checks_hourly`, and `n_excluded_outage` in the accuracy marts | the hour is labelled `data_outage` (fewer than 55 capture minutes), excluded from every metric; capture completeness spends about 15 minutes of budget |
| Recover | the first minute after `UNTIL` | the ingest summary lines and `agg_pipeline_health` | `statuses` all `ok`; `headway-feed-errors` returns to OK within about 10 minutes; later hours have `feed_gap_min` 0; the outage hour stays labelled |

**Stop early** if something unexpected breaks (anything that is not in the table, or a Lambda
`Errors` alarm):

```sh
aws ssm put-parameter --name /headway/chaos --type String --overwrite \
  --value "{\"mode\":\"off\",\"until\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"}"
```

**Confirm it is over:** `aws logs tail /aws/lambda/headway-ingest-rt --since 3m --filter-pattern CHAOS`
shows nothing new, and the parameter is `off` or has a past `until`.

**Record it** in [INCIDENTS.md](INCIDENTS.md#drills), replacing "No drill has been run yet", as one
entry titled `### DRILL YYYY-MM-DD: feed_down for 15 min`. Fill every field. In **Observed**,
name each stage by its word, `detect`, `warn`, `label`, `alarm` and `recover`, with the time
seen, and say plainly any stage that did not happen or came late. `make acceptance-r2` reads that
entry for B9: it is PASS when all five words are present, MANUAL when some are missing, FAIL
without an entry. The label stage can only be written once the next `:20` run has finished, so
finish the entry then. Also re-run `make acceptance-r2` afterwards: the drill's hours and its
`headway-feed-errors` transition are real, and B12 explains a `headway-feed-errors` alarm on the day of
a recorded `feed_down` drill by that entry, and lists it as unexplained until the entry exists.
