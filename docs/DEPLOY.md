# Deploying the stack

A walkthrough from a fresh clone to a running pipeline in AWS account region `us-east-1`. It
creates the buckets, the ingest, curate, static and transform Lambdas (the last three as container
images), their schedules, alarms and a cost budget. Run every command from the repository root
unless a `cd` is shown. Fill in the [walkthrough record](#walkthrough-record) as you go.

## Prerequisites

- AWS credentials for the target account in your shell (`aws sts get-caller-identity` works).
- `terraform` >= 1.10, `uv`, `make`, `docker` (running) with buildx.
- A MotherDuck account and token.
- Account note: the ingest Lambda sets no reserved concurrency (it was written for an account at
  the default limit of 10, which cannot reserve any). The account limit is now 1000, so only the
  API function reserves concurrency (R4). Runs take seconds once a minute and the scheduler never
  retries, so overlapping runs are unlikely.

```sh
git clone https://github.com/akshaygovindd/headway.git && cd headway
uv sync
```

## 1. Bootstrap the state bucket (once, local state)

```sh
cd infra/bootstrap
terraform init
terraform apply
terraform output -raw tfstate_bucket     # note this name
cd ../..
```

The bootstrap state file stays local in `infra/bootstrap/` (gitignored). Keep it.

## 2. Configure the backend and variables

```sh
cp infra/main/backend.hcl.example infra/main/backend.hcl
cp infra/main/terraform.tfvars.example infra/main/terraform.tfvars
```

- `infra/main/backend.hcl`: replace `<account_id>` so `bucket` equals the bootstrap output.
- `infra/main/terraform.tfvars`: set `alert_email` and `budget_email`. Leave the two image URI
  lines as they are; `make deploy` rewrites their tag.

Both files are gitignored. A fresh clone on another machine does not have them: copy them from the
machine that ran the bootstrap (the bootstrap state is local to that machine too), or redo step 1.

## 3. Store the MotherDuck token

```sh
aws ssm put-parameter --name /headway/motherduck_token --type SecureString \
  --value '<YOUR_MOTHERDUCK_TOKEN>'
```

Terraform only grants the transform Lambda read access to this parameter.

## 4. Build the ingest zip and create the ECR repositories

The ECR repositories belong to the same stack as the Lambdas that need their images, so create
them first with placeholder image URIs:

```sh
make lambda-zip                          # writes build/ingest.zip (arm64, Python 3.12)
cd infra/main
terraform init -backend-config=backend.hcl
terraform apply -target=aws_ecr_repository.pipeline -target=aws_ecr_lifecycle_policy.pipeline \
  -var curate_image_uri=placeholder -var transform_image_uri=placeholder
cd ../..
```

## 5. Deploy: `make deploy`

```sh
make deploy
```

Builds both images, logs in to ECR, pushes them tagged with the git short sha, sets
`curate_image_uri` and `transform_image_uri` in `terraform.tfvars` to that sha, runs
`terraform plan -out=tfplan` and applies it only if the plan shows `0 to destroy` (otherwise it
stops before the apply). On a fresh clone of an existing deployment the plan is not empty: the new
git sha changes the image tags, so expect a handful of in-place changes (for example
`0 to add, 5 to change, 0 to destroy`) and, once, new environment variables that earlier
deployments lacked. To redeploy new code later, run `make lambda-zip` (if ingest changed)
and `make deploy` again.

## 6. Seed the pipeline: `make seed`

```sh
make seed
```

Invokes, in order, `headway-static` (curate fails until a static GTFS version is loaded),
`headway-curate` with `{"task":"backfill_manifests"}`, `headway-curate` and `headway-transform`,
prints each result and stops at the first function error. After that the schedules take over:
ingest every minute, curate every 15 minutes, compaction at :05, transform at :20, static daily
at 09:00 UTC (04:00 EST, 05:00 EDT).

## 7. One-time manual steps

- Confirm the SNS email subscription: click the link in the "AWS Notification - Subscription
  Confirmation" email sent to `alert_email`. Alarm mails do not arrive until you do.
- Activate the `project` cost allocation tag (Billing and Cost Management, Cost allocation tags,
  user-defined tags). The budget filters on `user:project$headway` and sees no spend until the
  tag is active (activation can take up to 24 hours). Cost Explorer must be enabled for
  `cost_daily` to be written.

## 8. Verify

Wait two or three minutes after `make deploy`, then:

```sh
RAW=$(terraform -chdir=infra/main output -raw raw_bucket)
PUBLIC=$(terraform -chdir=infra/main output -raw public_bucket)
aws s3 ls "s3://$RAW/manifests/boston/" --recursive | tail -5
aws s3 ls "s3://$RAW/raw/boston/" --recursive | tail -6
aws s3 ls "s3://$RAW/curated/boston/" --recursive | tail -5
aws s3 ls "s3://$PUBLIC/public/boston/gold/"

URL=$(terraform -chdir=infra/main output -raw public_snapshot_url)
curl -s -D - "$URL" -o /dev/null | grep -i -E "^(HTTP|content-type|cache-control)"
curl -s "$URL" | head -c 600

aws logs tail /aws/lambda/headway-ingest-rt --since 10m
aws logs tail /aws/lambda/headway-curate --since 30m
aws logs tail /aws/lambda/headway-transform --since 2h
```

Expected:

- a new manifest roughly every minute and six raw objects per run (three feeds, then three more
  vehicle polls at +15, +30 and +45 s; fewer when a late run skips polls);
- a live snapshot with `vehicle_count` greater than zero, `Content-Type: application/json` and
  `Cache-Control: max-age=30`;
- a gold folder with the gold parquet files plus `manifest.json` (11 objects with Release 2 on; fewer
  with the defaults, and more with the R3 and R4 tables), and `cost_daily.parquet` after the
  first transform run at or after 06:00 UTC;
- one JSON summary line per run in the logs. The transform line reports `dbt_status`,
  `tests_failed`, `rows_exported`, `cost_rows` and `step_ms` (`s3_load`, `dbt_build`, `dbt_test`,
  `export_gold`, `cost`, `publish`). dbt test failures do not stop the export; they are counted, and `failed_tests` and `warned_tests` name them (DATA_QUALITY.md).

Transform runs are serialized with a lock object (`state/boston/transform.lock` in the raw bucket).
A run that finds a fresh lock, for example a manual invoke during the scheduled `:20` run, logs
`{"skipped": "locked"}` and exits successfully without touching anything. A lock older than 15
minutes is left by a crashed or timed-out run and is replaced by the next run.

MotherDuck: in the MotherDuck UI or CLI, `SHOW TABLES FROM headway;` lists the gold tables (the
`headway` database is created by the first publish).

Point the app at the published data (it also defaults to the public bucket of the reference
deployment):

```sh
echo "HEADWAY_DATA_URL=$(terraform -chdir=infra/main output -raw gold_url | sed 's#/gold$##')"
```

`make acceptance` reports the Release 1 acceptance tests (below).

## Release 1 acceptance

`make acceptance` (`scripts/acceptance.py`) reports PASS, FAIL or MANUAL for each test, using the
repository, the public gold and read-only AWS.

| # | Test | Checked by |
| --- | --- | --- |
| A1 | Captures stored with UTC timestamps and run IDs | newest raw manifest |
| A2 | Pipeline ran unattended 72 h with missed runs < 1% of expected | public `agg_pipeline_health` |
| A3 | Scheduled and predicted values in separate columns; prediction snapshots per collection time | `fct_stop_predictions` schema and grain test |
| A4 | Duplicate, missing and invalid records measured | seeded faults in replay; pipeline health |
| A5 | dbt models documented and tested | `scripts/check_dbt_docs.py` |
| A6 | Coverage and freshness beside every metric | metric card policy test |
| A7 | Live map reads the cached snapshot only | no MBTA URL in `app/` |
| A8 | Reproducible deployment | fresh-clone walkthrough below (MANUAL) |
| A9 | End-to-end test runs locally from samples without AWS | `make e2e` |
| A10 | `ARCHITECTURE_DECISIONS.md` and `METRICS.md` written | docs checks |
| A11 | Lineage diagram in `docs/LINEAGE.md` | docs check |
| A12 | Cost measured from real billing | `cost_daily` rows |

## Walkthrough record

Fill this in on a fresh clone (acceptance test A8). Times are wall clock, including waiting.

| Step | Time taken | Notes |
| --- | --- | --- |
| Prerequisites and clone | 1 s | `git clone` + `uv sync`, uv cache warm; docker running |
| 1. Bootstrap state bucket | not re-run | `terraform apply` is not run on an existing account; state bucket already exists, `backend.hcl` copied from the original checkout |
| 2. Backend and tfvars | under 1 s | copied the two local files; image tags set to the clone's sha `cbf8d6c` |
| 3. MotherDuck token (SSM) | 0 s | not re-run; `aws ssm get-parameter` confirms the SecureString exists |
| 4. Ingest zip and ECR repositories | 1 s (zip), 6 s (`terraform init`) | zip is 4.4 MB; the ECR `apply -target` is not re-run (repositories exist) |
| 5. `make deploy` | 18 s image build (layer cache warm; a cold build takes longer), 12 s `terraform plan` | plan `0 to add, 5 to change, 0 to destroy` (image tags and one new env var); images built, not pushed. Push/apply: verified by the production deploy of 25 Nov (memory fix, commit de9d2a8) |
| 6. `make seed` | not re-run | invokes Lambdas; verified by the original deployment |
| 7. Manual steps (SNS, cost tag) | not re-run | account settings, done once |
| 8. Verify | 7 s | read-only commands: manifests current, snapshot 200 with `Cache-Control: max-age=30`, 11 gold objects, transform log line present |
| **Total** | about 45 s of commands | walkthrough of 26 Nov 2026 from a fresh clone, stopping at `terraform plan` |

## Release sign-offs

| Release | Signed off | Evidence |
| --- | --- | --- |
| Release 1 | 2026-11-26 | `make acceptance` criteria A1-A12: 11 PASS, 1 MANUAL (A8, the walkthrough recorded above, by hand), 0 FAIL (commit `cfb8155`). A2 (72 h, missed under 1 %) was first measured on 27 Nov, the day after this date, in [MEASUREMENTS](MEASUREMENTS.md#72-hour-window-release-1-acceptance-a2). |
| Release 2 | 2026-11-29 (about 13:30 local) | `make acceptance-r2`: B1-B12 all PASS (B9 drill recorded, B12: 0 of 4,321 slots without a run row over 72.0 h, with every alarm explained; the window holds the 15 drill minutes in which a feed failed, see [the slot convention](MEASUREMENTS.md#72-hour-window-release-1-acceptance-a2)); additional checks X1 and X4 noted below the table ([Release 2 sign-off record](#release-2-sign-off-record-29-nov)). |
| Release 3 | not yet signed off | `make acceptance-r3` table, MANUAL evidence (see Release 3 sign-off) |

Checked again on 2026-11-27: `make acceptance` at `cfb8155` gives A2 PASS and A9 PASS. A1 read the
manifest of the current minute and could report FAIL in the first 45 seconds of a minute, because
the four polls of a run finish before it writes the manifest; it now reads the last completed
minute. At `bbf10bb` A9 failed because the e2e expected tables had not followed the dwell correction
(38ed4a8); they were updated with the explanation in the commit, and `make e2e` passes again. That
was a test to fix, not a withdrawal of the sign-off.

### Release 3 switch-on record (30 Nov)

`enable_r3` was switched on in production on 2026-11-30: `terraform apply` **9 added, 5 changed,
0 destroyed**. This is the switch-on, not a sign-off: Release 3 is not signed off (table above;
`make acceptance-r3` has not been run against the new deployment). Two gaps of the first switch-on
were fixed by hand on the day and are now fixed in `make deploy`: the `headway-train` ECR repository
did not exist when the image was pushed (a targeted apply of `aws_ecr_repository.pipeline["train"]`
and its lifecycle policy was run first), and `train_image_uri` had no line in `terraform.tfvars` for
`scripts/set_image_tags.sh` to update (it was appended). `make deploy` now creates a missing
repository for an enabled switch first and adds a missing `*_image_uri` line, for `train` and for the
R4 `api` image; tested without AWS (`tests/unit/test_ensure_ecr_repos.py`,
`tests/unit/test_set_image_tags.py`), not yet exercised against AWS. See also INCIDENTS, "make
deploy did not ship the ingest code".

### Release 2 sign-off record (29 Nov)

Signed off on 2026-11-29 at about 13:30 local from `make acceptance-r2`: **B1-B12 all PASS.** B9 is
the feed-down drill, recorded in [RUNBOOK](RUNBOOK.md) with its times. B12 is 0 of 4,321 slots (both ends of 72.0 h included)
without a run row, a window that holds the 15 failed drill minutes (a run row exists for them), with every alarm that went to ALARM explained in `KNOWN_CAUSES`.

Additional checks (not sign-off criteria), with causes:

- **X1 transform success: 98.6 % exported**, under the 99 % line, with one known failure: the
  `headway-transform-errors` slot of 26 Nov 18:00-20:00 UTC, the first run after the Release 2
  switch-on, where the dbt unit tests failed inside the Lambda (fixed in `728643f`;
  [INCIDENTS](INCIDENTS.md#dbt-unit-tests-failed-inside-the-lambda-after-the-first-release-2-run)).
  The slots that exported with a failing data test count as good, as SLO.md defines.
- **X4 coverage <= 100: countdown coverage above 100 %** in the window and daily marts (the
  numerator was placed by the predicted hour or date, the denominator by the scheduled one). Fixed
  in `4825cc5` and `ee94ef7` and live from the image built at `fbbfdbd`; the cause and the 29 Nov
  rows are in [DATA_QUALITY](DATA_QUALITY.md).

**Deploy incident after the sign-off.** The facts and history version bump deployed that afternoon
(image `81c15c1`, live 18:38Z) made every transform run hit the 900 s limit until the function was
rolled back to `324934d` at 19:38Z; public gold was stale from 18:26Z to the first run on the
rollback. Cause, detection and guard:
[INCIDENTS](INCIDENTS.md#facts-v3-migration-deadlock-after-the-81c15c1-deploy-29-nov). The
resolution was the per-table facts plan and the per-day `rebuild_facts`, rehearsed on a read-only
copy of production, then redeployed at `fbbfdbd`: **`rebuild_facts` v3 wrote 7 days in 159 s**, the
21:20Z scheduled run loaded them (220 s, gold exported), and **history v4 was written correctly**
for the closed days (22-28 Nov SLO figures equal the manifests minute for minute). The 21:20Z
run's one failing test, `capture_slo_matches_manifests`, was a test judging the day in progress on
minutes after the SLO's `slo_as_of` (fixed in `f4fcdc3`, not yet deployed); no history needed a
rebuild.

## Release 2 sign-off

`make acceptance-r2` (`scripts/acceptance_r2.py`) reports PASS, FAIL or MANUAL for each Release 2
criterion, then for a separate set of additional checks. It is read-only: repository, public
gold, and AWS S3 list/get and CloudWatch describe/get when credentials are available (without
them, the AWS-backed checks report MANUAL). It writes nothing.

**Source of B1-B12:** the Release 2 spec, written before the build. They are implemented
verbatim; the wording below is the spec's. Release 2 is signed off when B1-B12 are all PASS, or
MANUAL with the evidence recorded in the sign-off row below, and no check FAILs.

| # | Criterion | Checked by | MANUAL evidence to record |
| --- | --- | --- | --- |
| B1 | Every reconstructed arrival has method and confidence; low confidence excluded from metrics | dbt tests on `fct_reconstructed_arrivals` (method not null and accepted values, confidence accepted values); `int_usable_arrivals` keeps high and medium only | none |
| B2 | Reconstruction validated on at least 10 hand-checked trips across 4 lines, agreement recorded | the 10-trip hand-check row in [MEASUREMENTS](MEASUREMENTS.md) naming Red, Orange, Blue and Green; [VALIDATION](VALIDATION.md) present | trips, lines, agreement figure |
| B3 | Sampling decision recorded with evidence | ADR-014 with the spike figures; `docs/spikes/2026-11-sampling.md` | none |
| B4 | Four new metrics documented in METRICS.md before display, each with coverage | METRICS.md sections 6-9 mention coverage; app policy tests | none |
| B5 | Accuracy compares predictions with arrivals only, never predictions with predictions | `fct_prediction_errors` refs only `fct_stop_predictions` and `int_usable_arrivals`, which comes from `fct_reconstructed_arrivals` | none |
| B6 | History partitions for closed days exist and are immutable; 30-day metrics read them | S3 listing of `history/` (every closed day since switch-on, every table); history and conditional-put tests | none |
| B7 | 7- and 30-day SLO report generated from public gold | `docs/SLO_REPORT.md` is a real report at most a day old; public `agg_slo_daily` and `agg_slo_rollup` with `last_7d` and `last_30d` | run `make slo-report`, commit the report |
| B8 | Six failure simulations pass as replay tests in CI | `pytest tests/simulations`, six files | none |
| B9 | Feed-down drill recorded: detect, warn, label, alarm, recover | a `DRILL` entry for `feed_down` in [INCIDENTS](INCIDENTS.md#drills) whose Observed names all five stages | run the drill: [RUNBOOK](RUNBOOK.md#feed-down-drill-b9) |
| B10 | Elementary report published and linked; anomaly tests on key models | HTTP 200 at `<gold base>/observability/index.html`; linked from the Pipeline health page; `elementary.*` tests in the dbt schemas | none |
| B11 | New alarms exist, each linked to a RUNBOOK section | every `alarm_description` in `infra/main/alerts.tf` links to an existing RUNBOOK heading | none |
| B12 | R2 pipeline ran 72 h with no unexplained alarms | missed minutes under 1 % in `agg_pipeline_health` since switch-on; every alarm that went to ALARM since then is matched to a known cause (`KNOWN_CAUSES` in the script) | any alarm with a cause to add |

The soak starts when the first transform run with `r2_enabled` started in the run state, 2026-11-26
17:49:32 UTC (`--since` overrides it; the fallback is the CloudTrail time of the switch, 17:47:54 UTC)
and the report says which was used. The state labels that run with its slot, 17:00 UTC, the hour it
falls in; the 20:00 UTC seen elsewhere in these documents is the window after the incremental
facts deploy (19:38 UTC), not the switch-on
([MEASUREMENTS](MEASUREMENTS.md#release-2-soak-transform-slots-since-switch-on-investigated-2026-11-28)).
Known causes in the script are limited to a time window, so a recurrence is not hidden:
`data-tests-failed` (`data_invariants_r2`, countdown coverage above 100 % in the window and daily
marts, fixed in `4825cc5` and `ee94ef7`, not yet deployed; and, from 28 Nov 23:00Z to 30 Nov,
`no_arrivals_in_shuttle_stretch`, an over-coarse test narrowed in the repo, not yet deployed:
[DATA_QUALITY](DATA_QUALITY.md)) and one `headway-transform-errors` on 26 Nov 18:00-20:00 UTC (dbt unit
tests inside the Lambda, fixed in `728643f`). An alarm not in the table makes B12 FAIL until its
cause is understood and added with a commit that says what it was.

### Additional checks (operational, not part of B1-B12)

Printed in a separate table; a FAIL still makes the command exit 1, and each is part of the
sign-off judgment, but none replaces a criterion above.

| Check | Rule |
| --- | --- |
| X1 transform success | at least 99 % of hourly slots since switch-on exported and published gold ([SLO.md](SLO.md): a run whose tests failed but which exported is a good slot); the share that also passed every data test is printed beside it, not a pass condition |
| X2 duration, memory | `TransformDurationSeconds` at most 600 s and `TransformMemoryUsedPct` at most 85 over the soak |
| X3 R2 tables fresh | all `R2_GOLD_TABLES` in public gold; manifest `exported_at` at most 90 minutes old |
| X4 coverage <= 100 | numerator at most denominator in the window and daily marts |
| X5 ingest at 4 polls | newest manifest has six entries, `poll_index` 0-3; record run time (45-58 s) and memory (under 190 MB) from the logs |

Sign-off: run `make acceptance-r2`, paste the table into the Evidence cell of the Release 2 row
below (with the commit), and list each MANUAL item with its evidence.

## Release 3 sign-off

`make acceptance-r3` (`scripts/acceptance_r3.py`) reports PASS, FAIL or MANUAL for each Release 3
criterion, then for a separate set of additional checks. It is read-only: repository, public gold,
and AWS Lambda get-configuration, CloudWatch describe/get when credentials are available. It
deploys and writes nothing. It runs the test suites that evidence each criterion and `make e2e`
(for the leakage run); `--skip-e2e` leaves `make e2e` out and C1 is then MANUAL.

**Source of C1-C13:** the Release 3 spec, written before the build. They are implemented verbatim;
the wording below is the spec's. Release 3 is signed off when C1-C13 are all PASS, or MANUAL with
the evidence recorded in the sign-off row, and no check FAILs.

| # | Criterion | Checked by | MANUAL evidence to record |
| --- | --- | --- | --- |
| C1 | Forecast examples use only information available at prediction time (leakage test on shifted features passes) | a dbt unit test per feature with rows from after t that must not count; `scripts/leakage_check.py` (cuts every input at t, rebuilds, compares) as run by `make e2e`, which must print `leakage check passed` | with `--skip-e2e`: the `leakage check passed` line of `make e2e` |
| C2 | All three baselines and LightGBM are scored on identical examples; MBTA's prediction shown as a labelled reference | three baselines and `mbta_reference` (a reference) in `baselines.py`; backtest tests of the strict view (every method has a value), the fallback share and the paired comparison; the page label "MBTA prediction (reference, not a baseline)" | none |
| C3 | Time-based expanding backtests only; fold boundaries logged; no random split anywhere | no `train_test_split`, k-fold, shuffle or `random()` in `ml/headway_ml` or the forecast models; `check_folds` tests; `folds.describe` logged to MLflow by the backtest and by the training job. The pilot alert classifier (`alert_classifier.py`) is named as an exception: it sorts alert text, not time series, with seeded stratified k-fold | none |
| C4 | MAE and RMSE by line x horizon, normal vs alert-active, with fold spread, in MLflow and gold | `agg_forecast_backtest` columns (line, horizon, period type, MAE, RMSE, fold min, max, std); MLflow metrics per period and spread (test); the table in public gold | after the first line passes the gate: the MLflow run id and the row count of `agg_forecast_backtest` in public gold (the table is exported only once a line has passed) |
| C5 | Training gate enforced (>= 21 service days with coverage >= 70%, at least 3 of them Saturdays or Sundays; not necessarily consecutive); page shows baselines only until passed | dbt gate variables 21 days, 70 % and 3 weekend days (pinned to the ML constants by `ml/tests/test_train.py`); training, backtest and Forecast page tests with the gate not passed; live `agg_forecast_gate_status` is printed | none |
| C6 | Result reported honestly: if LightGBM loses to the best baseline, the page and README say so with the margin (MANUAL until the gate passes) | page tests of the win, lose and tie banners; once a line has passed, README must state the result with the margin | the margin and where the page and README say it |
| C7 | Incidents detected in SQL; summaries pass the blocking number check or fall back to the template; rejections counted | `fct_incidents` is a dbt model; number check, summary and evidence-shape tests; `incident_llm_rejections` in the run summary | none |
| C8 | Analyst uses only the five read-only tools over public gold; input validation, limits, timeouts and audit logging tested | five names in `TOOL_NAMES`, no AWS or write statement in `headway_mcp`; tool and analyst tests | none |
| C9 | Eval suite (40 questions) meets thresholds: numeric >= 90%, unsupported claims <= 2%, refusals 100% where required, p90 <= 10 s | the latest `docs/EVALS.md` (a real, complete run: not fake, not partial) against each threshold, and 40 questions in `evals/questions.yaml` | MANUAL if never run with a real key: `OPENAI_API_KEY=... make evals`, commit the report |
| C10 | Every analyst answer shows SQL, definition, comparison period, coverage, freshness and sources | provenance keys in the tools; the page test that shows each label and the SQL | none |
| C11 | LLM spend capped; daily/session budgets enforced; cached examples work with zero LLM calls | budget, session limit and incident daily cap tests; eval `--max-cost`; page tests without a key, at the session limit and at the daily budget | none |
| C12 | Alert classifier pilot reported with P/R/macro-F1 and confusion matrix vs the rule baseline | `docs/ALERT_CLASSIFIER.md` (rule baseline row with macro P, R, F1; confusion matrices) and the classifier tests | none |
| C13 | Alert vs reality: matching rule documented, unmatched counts shown with the hand-check results (>= 10 of each kind recorded in MEASUREMENTS.md) | the rule in METRICS.md; `agg_alert_matching_daily` exported; hand-check and Incidents page tests; the "Alert vs reality: hand check" table | `make alert-handcheck`, fill `reviewer_verdict`, record at least 10 rows each of matched incident, unmatched incident and unmatched alert in [MEASUREMENTS](MEASUREMENTS.md#alert-vs-reality-hand-check) |

`make alert-handcheck` (`HANDCHECK_DB` is a dbt DuckDB built with `HEADWAY_ENABLE_R3=true`) writes
`.local/alert_handcheck.csv`: 10 matched incidents, 10 unmatched incidents and 10 unmatched alerts,
each with its evidence (the incident's evidence JSON, or the alert text and window) and empty
`reviewer_verdict` and `reviewer_note` columns. A matched alert is the other side of a matched
incident, so it is not sampled for the sign-off; `scripts/alert_handcheck.py` without `--kinds`
still samples all four kinds.

### Additional checks (production soak after the R3 switch-on)

Printed in a separate table; a FAIL still makes the command exit 1. Before the switch-on (the
transform Lambda does not have `HEADWAY_ENABLE_R3=true`) they are MANUAL. The soak starts at the
transform Lambda's `LastModified` (`--since` overrides it).

| Check | Rule |
| --- | --- |
| X1 train alarm quiet | `headway-train-errors` exists, is not in ALARM and never went to ALARM since the switch-on |
| X2 transform budget | `TransformDurationSeconds` at most 600 s and `TransformMemoryUsedPct` at most 85 since the switch-on |
| X3 R3 tables fresh | all `R3_GOLD_TABLES` in public gold; manifest `exported_at` at most 90 minutes old |
| X4 no unexplained alarms | every `headway*` alarm that went to ALARM since the switch-on has a cause in `KNOWN_CAUSES` of the script (empty at the start) |

Sign-off: run `make acceptance-r3`, paste the table into the Evidence cell of the Release 3 row
above (with the commit), and list each MANUAL item with its evidence.

## Operations

`scripts/bench_transform.py` (`uv run python scripts/bench_transform.py --days 1 --backfill`)
times the transform's dbt build and test against replicated manifests; it is a development tool,
not part of the deployment.

### Backfill the curated manifests tables (once, when upgrading an existing deployment)

The transform reads run manifests and quarantine records from curated Parquet
(`curated/boston/table=manifests/` and `table=quarantine/`), which curation writes from the new
image onward. Build them for the raw data that already exists by invoking the curate Lambda once,
right after the apply that deploys the new images and before the next `:20` transform run (a
transform that runs earlier sees only the manifests curated since the deploy):

```sh
aws lambda invoke --function-name headway-curate --cli-read-timeout 330 \
  --cli-binary-format raw-in-base64-out --payload '{"task":"backfill_manifests"}' /dev/stdout
```

It reads every raw manifest and quarantine object, so it takes about a minute per week of data.
The raw JSON stays the source of truth and the task is idempotent: re-running it, or running it
while curation is writing, never duplicates rows (a fresh deployment does not need it). The
summary line reports `manifest_rows`, `quarantine_rows` and `hours_rewritten`; a second run
reports `hours_rewritten: 0`.

## Tear down

```sh
cd infra/main && terraform destroy
```

Both data buckets must be emptied first (`aws s3 rm s3://<bucket> --recursive`). The bootstrap
bucket is versioned; remove it manually if you really want to delete state history.

## Release 2 switches (both off by default)

Deploying Phase 2.1 before Release 1 sign-off must not change behaviour, so two Terraform variables
gate it. With the defaults (`vehicle_polls = 1`, `enable_r2 = false`) the ingest Lambda takes one
poll per minute as before and the transform Lambda skips every dbt model and test tagged `r2`.
Still different after a deploy: manifests gain `poll_index` (always 0), `agg_pipeline_health` gains
two columns, the static Lambda also writes the two geometry tables, and the ingest Lambda claims
a minute before fetching (a second delivery fetches nothing). The ingest function is 256 MB with
a 58 s timeout (it read 114 MB, 89 %, at 128 MB), which fits both settings.

Switch-on, Phase 2.6, in this order:

1. Static geometry: invoke `headway-static` once. The latest feed version is already loaded, so it
   only writes `shape_points_dist` and `stop_shape_positions` for it (check both exist under
   `curated/boston/static/`).
   The daily 09:00 UTC run also writes them, so first check
   `aws s3 ls s3://<raw>/curated/boston/static/ | grep -E 'shape_points_dist|stop_shape_positions'`
   and invoke only if either is missing.
2. Set `enable_r2 = true` in `terraform.tfvars`, `make deploy`, and wait for one transform run:
   `fct_reconstructed_arrivals`, `agg_arrival_reconstruction_daily` and the Release 2 metric models
   (accuracy, actual deviation, headway adherence, ETT, active alerts) exist, the gold export gains
   those six aggregates (and only then; the Accuracy page and the Line explorer headway view appear
   when the files do), and its logged step times are in line with the earlier runs. Run this on
   1-minute data first.
3. Set `vehicle_polls = 4`, `make deploy`. Check the next manifests: six entries, `poll_index`
   0-3, a run of 45-58 s, `Max Memory Used` in the Lambda REPORT line well under the 256 MB limit
   (127 MB, 50 %, was measured on single-poll runs; above about 190 MB, set `memory_size` to 512 in
   `infra/main/lambda.tf` and deploy again), the live snapshot updating on each vehicle poll (three a minute since 30 Nov 19:21Z, at about 19, 30 and 45 s after the minute; four, at 17, 17.5, 30 and 45 s, before).
4. Turning either back off is the same variable change; data already written stays valid.

## Release 3 switch (off by default)

`enable_r3 = true` (it requires `enable_r2 = true`, checked by a Terraform validation) sets
`HEADWAY_ENABLE_R3=true` on the transform Lambda, which then also builds the dbt models tagged
`r3`: the forecast examples and the training gate (`docs/METRICS.md`, ADR-019). They are internal:
they are not exported or published. With the default the Lambda skips every `r3` model and test;
local and CI builds always build them. Check the logged step times after switching it on, as for R2.
The same switch sets `HEADWAY_ENABLE_R3` on the daily static Lambda, which then also fetches the
NOAA daily weather (ADR-022, `docs/RUNBOOK.md`), and grants it write access to
`curated/<city>/table=weather_daily/`. `agg_weather_comparison` is exported with the R3 gold tables.

Switch-on, Phase 3.2 (nothing is deployed by the repository's tests; do this deliberately):

1. The `headway-train` ECR repository is part of the Terraform with `enable_r3`. `make deploy`
   creates it first, before any push (`make ecr-repos`, `scripts/ensure_ecr_repos.sh`): a targeted
   plan of only that repository and its lifecycle policy, shown, aborted unless it destroys nothing
   and creates nothing else, then applied. (Before 30 Nov this was a manual targeted apply: the first
   switch-on pushed to a repository that did not exist yet.)
2. Put `enable_r2 = true` and `enable_r3 = true` in `terraform.tfvars` and run `make deploy`: it
   builds and pushes the images and **adds the `train_image_uri` line itself** (in the registry of the
   existing image lines; `scripts/set_image_tags.sh` used to rewrite only lines that already existed,
   so a newly enabled image had to be appended by hand). The plan must destroy nothing. This adds the `headway-train` function, its log group,
   role, the weekly schedule `headway-train-weekly` (Monday 06:00 UTC) and lets the transform role
   write `state/forecast_*`.
3. Wait for transform runs, then check that closed days appear:
   `aws s3 ls s3://<raw>/state/forecast_examples/metric_version=1/`. Only service days that have
   closed since the switch are written; to backfill earlier days still inside the lookback invoke
   the transform with `{"task":"rebuild_forecast_examples","from":"YYYY-MM-DD","to":"YYYY-MM-DD","metric_version":1}`
   (at most 14 days per call).
4. First run by hand: `aws lambda invoke --function-name headway-train --payload '{}' out.json`.
   Until a line has 21 usable days (3 of them weekend days) the result is `baselines_only`, with
   the reason per line; there is no `models/` object and no `latest.json`. That is the expected
   outcome for the first weeks.
5. Turning it off is `enable_r3 = false`: the function and schedule are destroyed (the data under
   `state/forecast_*`, `mlflow/` and `models/` stays).

Switch-on, Phase 3.3 (forecast serving and the Forecast page; built and smoke-tested, not deployed):

1. `make images-push` also rebuilds the transform image, which now carries LightGBM (libgomp) and
   the serving modules of `headway_ml`: it is larger than before, so check its size and the cold
   start in the first logs. `make deploy` applies the transform role's read access to
   `models/forecast/*` (behind `enable_r3`; the plan must destroy nothing).
2. Nothing else to configure: with `enable_r3` each transform run loads the training job's reports,
   scores the next hour and exports `agg_forecast_next_hour` and `agg_forecast_gate_status`
   (`agg_forecast_backtest` only once a line has passed the gate). Check the run summary for
   `forecast_serving_status` (`baselines_only` until a model exists), `forecast_model_rows`,
   `forecast_reports` and the `forecast_reports` and `forecast_serving` step times; a failure
   there is logged and never fails the run.
3. Check the export: `aws s3 ls s3://<public>/public/boston/gold/ | grep forecast` lists the two
   tables; the Forecast page appears in the app once they exist. Until a line has 21 service days
   with 3 weekend days it shows the gate status and baselines only.
4. Rolling back a model is writing `models/forecast/latest.json` for an earlier version (see
   ADR-019); the next transform run serves it. Turning serving off is `enable_r3 = false`.
5. The training job now keeps the whole test weeks in memory (only the rows a model is fitted on
   are capped, 8000 per day by `TRAIN_MAX_ROWS_PER_DAY`, stratified by line and horizon): after the
   first runs on real data check `Max Memory Used` and the duration of `headway-train`; `train_memory_mb` is already at the
   3008 MB account cap and cannot be raised (see [TRAINING_GITHUB_ACTIONS](TRAINING_GITHUB_ACTIONS.md)).

Switch-on, Phase 3.4 (incidents, summaries, alert vs reality; built and smoke-tested, not deployed):

1. `make images-push` and `make deploy`: the transform role may now read
   `/headway/openai_api_key` and write `state/incident_summaries/` (behind `enable_r3`; the plan
   must destroy nothing). Nothing is created for the key.
2. **Create the key by hand (optional)**, as a SecureString under the account's default key:
   `aws ssm put-parameter --name /headway/openai_api_key --type SecureString --value '<key>'`.
   Without it every summary is the deterministic template, which is a complete, supported mode.
   The model name is `HEADWAY_INCIDENT_LLM_MODEL` (default `gpt-4o-mini`) and the daily call cap
   `HEADWAY_INCIDENT_LLM_DAILY_CAP` (default 50); set them on the transform Lambda's environment
   if you change them.
3. The first deployed history of `agg_actual_deviation_hourly` starts when the switch goes on: the
   transform writes each closed day of it once (`history_written` in the run summary,
   `s3://<public>/public/boston/history/table=agg_actual_deviation_hourly/`). The deviation rule
   of incidents needs 14 closed days of the same day type (7 weeks for weekends) and stays off, and
   says so in each incident's evidence, until then. To start earlier, backfill with
   `{"task":"rebuild_history","from":...,"to":...,"metric_version":4}` (at most 14 days per call),
   as far back as the raw curated data goes.
4. Check the run summary for `incident_summary_status` (`ok`), `incident_count`,
   `incident_summaries_llm` / `incident_summaries_template`, `incident_llm_calls` and
   `incident_llm_rejections`; the export lists `agg_incidents` and `agg_alert_matching_daily`, and
   the Incidents page appears in the app. A failure of the step is logged and never fails the run.
5. Once a few weeks of incidents exist, do the alert hand check: `docs/MEASUREMENTS.md`.

### Training on GitHub Actions (R3, deployed 1 Dec 2026)

**Status, 3 Dec 2026:** deployed with `training_host = "github_actions"` on 1 Dec; the Lambda's weekly schedule
(`headway-train-weekly`) is DISABLED; the repository variables `AWS_TRAIN_ROLE_ARN` and `RAW_BUCKET` were set at
16:32Z. Run 46692358890 (16:32Z) failed on the OIDC trust and the `headway_ml` import; both were fixed
([INCIDENTS](INCIDENTS.md#first-run-of-the-training-workflow-no-login-and-no-headway_ml-1-dec)) and run
46704858038 (17:35Z, manual dispatch) succeeded: 868,655 examples, `baselines_only`, 13.5 s. The Monday
06:00 UTC schedule first fires on 7 Dec. The text below is the procedure as written before the deploy.

The Lambda cannot hold a real training window (about 1.8 million examples fit 3,008 MB; a 56-day
window is about 5 million). The `train` workflow runs the same code on a hosted runner; the
measurement, on synthetic data at the real volume, is in
[MEASUREMENTS](MEASUREMENTS.md#training-on-a-github-actions-runner-measured-30-nov): a 16 GB runner
(any public repository's `ubuntu-latest`, this one) fits it with 7.4 GB resident, a 7 GB runner is
killed. Everything below was `plan only` until the 1 Dec deploy.

**One flag:** `training_host = "lambda"` (default) or `"github_actions"` in `terraform.tfvars`. With
`github_actions`, Terraform creates the GitHub OIDC provider (unless `github_oidc_provider_arn`
names the account's existing one: `aws iam list-open-id-connect-providers`), the role
`headway-train-actions-role` (trust: this repository's `main` branch only, in both subject spellings, the classic
`repo:<owner>/<repo>:ref:refs/heads/main` and the immutable
`repo:<owner>@<owner id>/<repo>@<repo id>:ref:refs/heads/main` that a repository with
`use_immutable_subject` receives (`gh api repos/<owner>/<repo>/actions/oidc/customization/sub`; ids in
`github_owner_id`, `github_repository_id`); permissions: read
`state/forecast_*`, read and write `mlflow/*` and `models/forecast/*`, list those three prefixes,
nothing else; no logging, no gold, no CloudWatch) and `headway-train-job-failed`, and **disables the
Lambda's weekly schedule** (the function stays for a manual small run). Nothing exists without
`enable_r3`.

Order, after the R3 switch-on of step D is clean (the transform on an image that carries
`headway_ml/run_record.py` emits the signal; the workflow file is already merged and is skipped until
the role variable is set):

1. `training_host = "github_actions"` and `make deploy`. Expected `terraform plan`: to add the OIDC
   provider (if none), the role, its policy and the alarm; to change the scheduler (`state` to
   `DISABLED`); `0 to destroy`. Stop on a destroy. (Reviewed with `make tf-validate`; the plan against
   the real backend is run here.)
2. Set the repository variables from the outputs (they are not secrets):
   `gh variable set AWS_TRAIN_ROLE_ARN --body "$(terraform -chdir=infra/main output -raw train_actions_role_arn)"`
   and `gh variable set RAW_BUCKET --body "$(terraform -chdir=infra/main output -raw raw_bucket)"`.
   `TRAIN_RUNNER` is optional: a larger runner's label.
3. First run by hand: `gh workflow run train.yml` then `gh run watch`. Check, in order: the log's
   "Maximum resident set size" (the real peak; compare with 7.4 GB measured) and the job time
   (record both in MEASUREMENTS with the date, run URL and commit); `aws s3 cp
   s3://<raw>/models/forecast/last_run.json -` has `host: github_actions` and `status` `trained` or
   `baselines_only` (no line has passed the gate yet: expected, with the reason per line in the
   MLflow run); `models/forecast/latest.json` exists only if a line passed the gate; the MLflow run
   count rose by one; `aws cloudwatch describe-alarms --alarm-names headway-train-job-failed` is OK
   after the next hourly transform run.
4. From then on Monday 06:00 UTC is automatic. Watch the first scheduled run; a failure alarms
   ([RUNBOOK](RUNBOOK.md#alarm-headway-train-job-failed)).

Back to the Lambda: `training_host = "lambda"` and `make deploy` (the schedule is enabled again, the
role and the OIDC provider are removed; the repository variables can stay, the workflow then has no
role to assume). A window of at most about 1.8 million examples only.

### AI analyst (Phase 3.5; nothing is deployed by the repository's tests)

1. The transform image now carries `headway_mcp`; rebuild and push it (`make images-build`,
   `make images-push`) and deploy. With R3 on, each run writes `gold/analyst_examples.json`
   (`analyst_examples` in the run summary; a failure is logged and never fails the run).
2. Live questions are off until the Streamlit app has the secret. In the app's secrets
   (Streamlit Community Cloud: Settings, Secrets) add `OPENAI_API_KEY = "sk-..."`. Optional
   environment variables: `HEADWAY_ANALYST_DAILY_BUDGET` (default 100),
   `HEADWAY_ANALYST_SESSION_LIMIT` (default 10), `HEADWAY_ANALYST_LLM_MODEL` (default gpt-4o-mini).
   Without the secret the page shows the examples only.
3. Check: open the AI analyst page, ask one question, and confirm the "verified" badge, the SQL
   and the freshness line. The audit lines (`headway_mcp.audit`) are in the app log.

## Release 2 history, run state and SLOs

With `enable_r2 = true` the transform Lambda also keeps two kinds of object, both written by its
role (`terraform validate` is the only check made before a deploy; the policy is in
`infra/main/pipeline.tf`):

- **Run state** at `s3://<raw>/state/transform_runs/dt=YYYY-MM-DD/rows.parquet`: one row per
  invocation, loaded at the start of the next run. It is written whether or not Release 2 is on.
  Losing it only empties the SLO tables for the missing days.
- **History** at `s3://<public>/public/boston/history/table=<agg>/metric_version=<N>/service_date=YYYY-MM-DD/part.parquet`:
  one object per closed service day and daily aggregate, publicly readable like the gold. A day
  appears after 06:00 local on the next day. Objects are created once (conditional put) and never
  replaced; the role can create but not delete them. MotherDuck gets `history_<agg>` tables.

Check after the first full day: the history prefix has one object per table for the closed day,
`agg_slo_daily` has its four objectives, and `make slo-report` writes a report instead of the
"not enabled" notice.

Backfill history for explicit days (for example after bumping a metric version in
`dbt/headway_transform/history.py`; at most 14 days per call, `metric_version` must equal the
family's current version; existing days are left as they are and gold is not touched):

```
aws lambda invoke --function-name headway-transform --cli-read-timeout 930 \
  --cli-binary-format raw-in-base64-out \
  --payload '{"task":"rebuild_history","from":"2026-11-16","to":"2026-11-22","metric_version":4}' out.json
```

A backfill reads as many days of curated data as separate it from today, inside the 900 s limit of
the function; split a long range into calls of a few days if one times out.

## Release 4 switch: public metric API (off by default)

Phase 4.5 adds four R4 gold tables (`agg_trip_time_budget`, `agg_slow_segments`,
`agg_slow_zone_comparison`, `agg_accessibility_outages`) and the endpoints `/v1/lines/{line}/trip-time-budget`,
`/v1/slow-zones` and `/v1/accessibility`. They ride on the same `enable_r4` switch: no new variable,
resource or permission, and no new feed. Measured cost with R4 on: about 15 s more per transform run and
no extra memory ([MEASUREMENTS](MEASUREMENTS.md#release-4-phase-45-tables-cost-of-the-four-new-models)).
The official slow-zone list ships empty and is filled by hand
([RUNBOOK](RUNBOOK.md#capturing-the-official-slow-zone-snapshot-by-hand)); until then `/slow-zones` says
"official list not captured yet".

Phase 4.1 is deployed (1 Dec 2026: [R4 launch checklist](#r4-launch-checklist-api-site-smoke-checks-rollback)). `enable_r4 = true` adds the API Lambda (container,
arm64), an HTTP API with throttling and an access log, an ECR repository `headway-api` and a 5xx
alarm (ADR-023, `docs/API.md`). It needs no new secrets and no access to any bucket.
`make deploy` creates the `headway-api` repository first (a targeted plan of only that repository
and its lifecycle policy, shown and applied before any push) and adds `api_image_uri` to
`terraform.tfvars` itself, as it does for `train_image_uri` (see Release 3 switch-on); the manual
targeted apply and the appended line the first R3 switch-on needed are no longer steps. Tests:
`tests/unit/test_ensure_ecr_repos.py` and `tests/unit/test_set_image_tags.py` cover both images.

**Prerequisite: the account's Lambda concurrency limit must be at least 100 plus the reservation.**
The API function reserves concurrency (`api_reserved_concurrency`, default 50) out of the account
pool, and Lambda keeps 100 unreserved. The account limit is 1000 (checked 2026-11-27), so this is
now a confirmation, not a blocker: Terraform cannot read the quota, so it requires you to state it
as `api_confirmed_concurrency_limit = 1000` (at least 150 by default). Without that line
`enable_r4 = true` fails validation.

```sh
aws lambda get-account-settings --query 'AccountLimit.[ConcurrentExecutions,UnreservedConcurrentExecutions]'
```

If `ConcurrentExecutions` ever prints less than 150: Service Quotas > AWS Lambda > Concurrent
executions > request an increase to 1000, and wait for approval. Set the value the command
prints in `terraform.tfvars` as `api_confirmed_concurrency_limit`. Terraform cannot read the quota,
so the variable is your statement of it: `enable_r4 = true` fails validation while it is below
100 plus the reservation, and the Lambda has a matching precondition, so the step cannot be skipped silently.

1. Check the prerequisite above and set `api_confirmed_concurrency_limit`.
2. Create the repository: it is part of the Terraform with `enable_r4`
   (`terraform -chdir=infra/main apply -target='aws_ecr_repository.pipeline["api"]'` with
   `enable_r4 = true` and `api_image_uri` set to any non-empty placeholder), then
   `make images-push ENABLE_R4=true`, which prints `api_image_uri`.
3. In `terraform.tfvars` set `enable_r4 = true`, `api_image_uri`, `api_cors_origins` (the Vercel
   domain once it exists; the default is a placeholder) and optionally `api_reserved_concurrency`,
   `api_throttle_rate`, `api_throttle_burst`. `make deploy ENABLE_R4=true` plans and applies; the
   plan must destroy nothing.
4. First checks:
   ```sh
   API=$(terraform -chdir=infra/main output -raw api_url)
   curl -si "$API/v1/meta" | head -20          # 200, cache-control: public, max-age=300
   curl -s "$API/v1/lines/Red/reliability" | head -c 600
   curl -si "$API/v1/lines/Purple/reliability" | head -12   # 422 with the allowed lines
   curl -si -H 'Origin: https://headway.example.vercel.app' "$API/v1/slo" | grep -i access-control
   curl -s -o /dev/null -w '%{http_code}\n' "$API/docs"       # 200
   aws logs tail /aws/lambda/headway-api --since 5m           # one JSON access line per request
   aws lambda get-function-concurrency --function-name headway-api   # ReservedConcurrentExecutions 3
   ```
   The second request to a warm container should report `"served_from":"cache"` in `provenance`.
5. Turning it off is `enable_r4 = false`: the function, gateway and alarm are destroyed; nothing else
   depends on them.

**Site tables (the public site's data).** `enable_r4 = true` together with `enable_r2 = true` also
sets `HEADWAY_ENABLE_R4=true` on the transform Lambda (`tostring(var.enable_r4 && var.enable_r2)`;
false by default, so a plan with R4 off changes nothing). The transform then also builds the dbt
models tagged `r4` and exports `agg_headway_segment_window`, `agg_marey_last_hour`,
`agg_capture_heartbeat_hourly`, `agg_ett_band_window` and `agg_service_disruptions` with the gold tables;
the API serves them as `/v1/lines/{line}/segments`, `/marey`, `/trip-time`, `/disruptions` and
`/v1/pipeline/heartbeat` (404
`not_available` before). Switch-on: set `enable_r4 = true` next to `enable_r2 = true` and deploy
(`make deploy ENABLE_R4=true`); after the next transform run check that the export has the
tables (`curl -s "$API/v1/meta"` lists them in `tables_in_export`, and `/v1/lines/Red/segments`
answers 200) and read the logged step times as for R2. Turning them off is `enable_r4 = false`:
the next run builds and exports without them, and the API answers 404 for them as soon as the
manifest no longer lists the tables (old objects are not deleted).

## Public site on Vercel (deployed 1 Dec 2026)

The site in `web/` has been deployed on Vercel since 1 Dec 2026 (https://headway-boston.vercel.app); the redesign
went live on 2 Dec and the clarity pass later that day. The steps it was created with, which stand for a copy
(with the API live, `enable_r4`):

1. Create a Vercel project from this repository with root directory `web` (framework: Next.js, Node 26.x).
2. Set `HEADWAY_API_URL` to `terraform output -raw api_url` (no trailing slash) and
   `NEXT_PUBLIC_SITE_URL` to the site's public origin (see the go-live checklist below). Pages are rendered on the
   server, so the API's `API_CORS_ORIGINS` does not need the site's origin unless a browser calls the API directly.
3. Pages revalidate every 300 s, matching the API's `Cache-Control: public, max-age=300`.
4. Check `/`, `/lines/Red` and `/pipeline` against the live API, then attach the domain.

See [web/README.md](../web/README.md).


## Sunday 2026-11-29 deploy runbook (dry run, 2026-11-27)

> **Completed (history, kept as written below).** Executed on 29-30 Nov 2026. The first attempt
> (image 81c15c1, live 18:38Z) deadlocked and was rolled back at 19:38Z (the note below). The corrected
> sequence then ran with the fixed image `fbbfdbd`: `rebuild_facts` v3 at 20:56Z (7 days, 158 s, run
> record `success`) and `rebuild_history` v4 at 21:34Z (330 s, `success`), with the facts and history
> at v3 and v4 since (22-28 Nov SLO figures equal the manifests). `backfill_manifests` (A2) was run
> before the capture-completeness figures were corrected in public gold ([MEASUREMENTS](MEASUREMENTS.md#capture-completeness-in-the-public-slo-cause-and-corrected-figures-2026-11-28)).
> Step D, the Release 3 switch-on, was done on 30 Nov (9 added, 5 changed, 0 destroyed:
> [Release 3 switch-on record](#release-3-switch-on-record-30-nov)). One failing data test,
> `capture_slo_matches_manifests`, ran on every run from 29 Nov 21:23Z until its fix (`8a905a0`, image
> `bd75546`) went live on 30 Nov at 20:35Z; the six scheduled runs since (30 Nov 21:20Z to 1 Dec
> 02:20Z) have `tests_failed` 0 and take 318 to 463 s. What follows is the plan as it stood on 27-29 Nov.

> **Status after the first attempt (29 Nov), read this first.** Image 81c15c1 was deployed at 18:38Z
> and every transform run on it timed out (two `rebuild_facts` calls and the 19:20Z scheduled run,
> [INCIDENTS](INCIDENTS.md#facts-v3-migration-deadlock-after-the-81c15c1-deploy-29-nov)); gold was
> stale from 18:26Z. The function was rolled back by hand to image `324934d` at 19:38Z (facts v1
> for 22-28 Nov are in the bucket, so runs take about 330 s again). **`terraform.tfvars` still names
> 81c15c1, so a `make deploy` of that commit redeploys the broken code. Deploy only the fixed
> commit** (the one whose `rebuild_facts` loops per day and whose facts plan is per table), and
> read `transform_image_uri` in `terraform.tfvars` before and after. Rolling back to v1 was the
> right call while no v3 partition exists: with the old image the hourly runs are fine, and nothing
> in A2/B/C is lost by waiting. Steps A, B and C below are the **corrected** sequence.
> Not yet done at the time of writing: A2 (check `hours_rewritten` with a second run), B, C.

Nothing here has been executed: the plans below are `terraform plan` runs on copies of
`terraform.tfvars` (the real file and `tfplan` are untouched), plus read-only AWS calls.
Current state (checked 2026-11-27): account 381232271655, Lambda limit 1000, ECR has only
`headway-curate` and `headway-transform`, `enable_r2 = true`, `vehicle_polls = 4`, image tag
`:324934d`, facts and history exist at `metric_version=1` only, `/headway/openai_api_key` does not
exist. A plan of the current tree with the current tfvars shows no differences, so `make deploy`
changes only image tags.

**Data to rebuild.** Capture started 2026-11-22 (partial day). After 06:00 ET on Sunday the closed
service days are 2026-11-22 to 2026-11-28, seven days: one call per task, well inside the 14-day
cap. 22-25 Nov are 1-minute data (corrected), 26 Nov is mixed, 27-28 Nov are four-poll data
(uncorrected, ADR-026).

**Timing.** The transform runs at :20 every hour. Start right after a :20 run has finished (about
:30) so the rebuilds have about 50 minutes. A scheduled run that starts while a rebuild holds
`transform.lock` returns `{"skipped":"locked"}`; that is not an error. A rebuild started while a
scheduled run holds the lock is skipped the same way: re-invoke it.

### A. Deploy HEAD (R2 on, R3 and R4 off)

```sh
git status --short | grep -v mlruns     # clean
git log -1 --oneline
make deploy                              # builds curate+transform images, pushes, plan, applies if 0 destroy
```
Expected plan: `0 to add`, a handful `to change` (curate, static and transform image tags), `0 to destroy`.
Check: `aws lambda get-function --function-name headway-transform --query Code.ImageUri`
shows the new sha, and the next ingest manifests keep `poll_index` 0-3.
Risk: `make deploy` edits `terraform.tfvars` with `sed` and verifies only the curate and
transform tags. Until step B finishes, a scheduled run builds `fct_reconstructed_arrivals` and
`fct_headways` for every window day (the per-table plan loads the other two facts from v1): measured
locally at 104-124 s against 96 s for a normal run, so about 6-7 minutes on Lambda (a normal run is
327 s there), well inside the 900 s limit, and that run writes v3 itself at its end. Before the fix
the joint plan rebuilt all four facts and the run timed out; do not deploy an image without the
per-table plan.
**Before the first deploy of a facts or history version bump, rehearse it** on a fresh read-only
copy of production under Lambda's limits (`docker --memory=3008m`, 1.7 CPUs, one DuckDB thread):
`scripts/measure_transform.py` with the first run on the new version, the backfill and the next
scheduled run as events (the 29 Nov rehearsal commands are in MEASUREMENTS, "rebuild_facts per
day"). Do not deploy if a day of the backfill, or the first scheduled run, is not clearly inside
the limit (scale the local seconds by about 3.4: the same scheduled run took 327 s on Lambda and
96 s locally), or if the two builds of a day differ (`--dump`, then `EXCEPT ALL` both ways).
Rollback: `git checkout` the previous sha tag in `terraform.tfvars` (`:324934d`) and `make deploy`.

### A2. `backfill_manifests` (the curated manifests, before B and C)

Release 2's capture-completeness bug (DATA_QUALITY, "Capture completeness read 58.8%") lost the
vehicle poll-0 entry of 1,862 of 3,040 runs from 26 Nov 18:00 UTC in the **curated** manifests; the
raw manifests are intact. Curation after step A keeps every poll, but the hours already curated
need the raw manifests merged back. Run it straight after A:

```sh
aws lambda invoke --function-name headway-curate --cli-read-timeout 330 \
  --cli-binary-format raw-in-base64-out --payload '{"task":"backfill_manifests"}' /dev/stdout
```
Idempotent and read-only on raw (about a minute per week; measured locally on a copy of production
at 21:02 UTC on 28 Nov: 35,893 manifest rows, 159 hours rewritten). Expected: `manifest_rows` about
six per capture minute since 26 Nov plus three before, `hours_rewritten` in the low hundreds, and
`hours_rewritten: 0` on a second run.
Check: the next scheduled :20 run has no failed test and `DataTestsFailed` is 0. **Until A2 has run,
a scheduled run after A fails `manifest_runs_have_poll_zero_of_every_feed`** (the curated hours still
lack poll 0) and `headway-data-tests-failed` can notify once: expected, and it clears on the next
run after A2. Later, in public gold, `agg_pipeline_health.vehicle_positions_status` has no nulls
and `agg_slo_daily` shows capture completeness near 100% for 26 and 27 Nov.
Order matters for C: `rebuild_history` computes the closed days' capture-completeness events from
the curated manifests and writes them once, immutably; run A2 first or v4 keeps the wrong figures.
No metric version needs bumping for this fix: the only closed-day history that carries capture
completeness is `agg_slo_daily`, version 4 of its family has never been written, and the v2 files
for 22-27 Nov that are in the bucket today are not read once the code asks for v4.
After C, regenerate the report from public gold (`make slo-report`) and commit it:
`docs/SLO_REPORT.md` committed on 28 Nov shows the wrong figures.
Rollback: none needed.

### B. `rebuild_facts` v3

```sh
aws lambda invoke --function-name headway-transform --cli-read-timeout 930 \
  --cli-binary-format raw-in-base64-out \
  --payload '{"task":"rebuild_facts","from":"2026-11-22","to":"2026-11-28","metric_version":3}' \
  /dev/stdout
```
One invocation (7 days). It builds one service day at a time, newest first, only the tables at
version 3 (`fct_reconstructed_arrivals`, `fct_headways`) and what they read: the vehicle stop
events come from their v1 partitions, only the capture manifests of the day are staged, no marts
and no tests. Each day is written to state when it is built, and a day whose two tables are in
place is skipped. Measured on a copy of production under Lambda's limits: about 5 s a day, 37 s for
the seven days, 0.6 GB peak (expect 3.4x on Lambda, about 20 s a day). Expected summary:
`days_done` seven dates, `days_remaining` [], `partial` false, `written` both tables with seven
dates, `existing` 0. The run stops cleanly before a day that does not fit the time left and says
so (`partial` true, `days_remaining`): invoke the same payload again. A day that comes out empty
while its input has rows is refused (the call fails, nothing is written for it).
Check:
```sh
R=headway-raw-381232271655
aws s3 ls s3://$R/state/facts/fct_reconstructed_arrivals/metric_version=3/
aws s3 ls s3://$R/state/facts/fct_headways/metric_version=3/      # 7 service_date= prefixes each
```
Then the next :20 run: `facts_loaded_days` lists the seven closed days, `facts_computed_days`
only the open ones, `duration_ms` under 330000.
If a scheduled run lands first it computes the missing v3 days itself and writes them; the
rebuild then finds them (`existing`) and does nothing.
Rollback: point the function at the previous image (`aws lambda update-function-code
--function-name headway-transform --image-uri <ecr>/headway-transform:<previous sha>`) and put
that tag back in `terraform.tfvars`; v1 partitions are still there. This is what was done on 29 Nov.

### C. `rebuild_history` v4

```sh
aws lambda invoke --function-name headway-transform --cli-read-timeout 930 \
  --cli-binary-format raw-in-base64-out \
  --payload '{"task":"rebuild_history","from":"2026-11-22","to":"2026-11-28","metric_version":4}' \
  /dev/stdout
```
Run it only after B is verified: it loads the closed days' facts from state (the per-table plan
and the curated prefetch, like a scheduled run); before the fix it built everything over the
window and would time out. **One invocation** (7 days is under the 14-day cap) writes every family at version 4 (seven
families; `stop_deviation` stays at v1). It also publishes to MotherDuck, so the SSM token must
work. Expect about the same duration as B or a little less; the summary shows `history_written`
per table and `history_existing`.
Check: `aws s3 ls s3://headway-public-381232271655/public/boston/history/table=agg_actual_deviation_daily/metric_version=4/`
lists service dates 2026-11-22 to 2026-11-28; repeat for `agg_actual_deviation_hourly`. Then wait
for the next :20 run: `facts_loaded_days` lists the closed days, `duration_ms` is under 300000,
no `skipped`.
Risk: history objects are conditional puts that the transform role cannot delete. A wrong v4
object cannot be undone by rollback; it needs an admin delete and a re-run.

### D. Release 3 switch-on (`enable_r3 = true`)

Do this only after A to C are verified by one clean scheduled run. Plan (real image URIs
replaced by placeholders, tfvars copy): **9 to add, 5 to change, 0 to destroy.**

| Change | Resource |
| --- | --- |
| add | ECR repo `headway-train` and its lifecycle policy |
| add | Lambda `headway-train` (arm64 image, 3008 MB, the account cap, 300 s timeout, 1024 MB ephemeral, no reserved concurrency), its log group (14 days), IAM role and role policy (own `state/forecast_*`, `mlflow/*`, `models/forecast/*` prefixes), event invoke config (0 retries) |
| add | EventBridge schedule `headway-train-weekly`, `cron(0 6 ? * MON *)` UTC (Monday 01:00 ET) |
| change | Transform Lambda and static Lambda: `HEADWAY_ENABLE_R3 = true` (static then fetches NOAA weather in its 09:00 UTC run) |
| change | IAM: transform role gains `state/forecast_*`, `state/incident_summaries/*` and `models/forecast/*`; static role writes `table=weather_daily/`; scheduler policy may invoke the train Lambda |
| add | Alarm `headway-train-errors` (Lambda `Errors` sum >= 1 in an hour, to the alerts topic; runbook section `Alarm: headway-train-errors`) |
| none | No new secret: `/headway/openai_api_key` read access already exists |

Steps:
```sh
# 1. create the repository (applies two ECR resources; set enable_r3 = true and a placeholder train_image_uri first)
terraform -chdir=infra/main apply -target='aws_ecr_repository.pipeline["train"]' \
  -target='aws_ecr_lifecycle_policy.pipeline["train"]'
# 2. build and push; copy the printed train_image_uri into terraform.tfvars next to enable_r3 = true
make images-push
# 3. deploy (the plan must show 0 to destroy)
make deploy
```
Checks: `aws lambda get-function --function-name headway-train`; after the next :20 run the run
summary has no `r3` errors and the step times are in line (R3 adds about 15 s on the laptop
measurement); `aws s3 ls s3://$R/state/forecast_examples/metric_version=1/` appears once the first
service day closes after the switch (Monday 06:00 local at the earliest).
Rollback: `enable_r3 = false` and `make deploy` (the function and schedule are destroyed; data
under `state/forecast_*`, `mlflow/`, `models/` stays).

**First runs.**
- *Transform:* builds the `r3` models and writes `forecast_examples` for closed days only, from
  the corrected v3 arrivals (R3 has never been on, so no v1 examples exist). Exports
  `agg_forecast_next_hour` and `agg_forecast_gate_status`; the Forecast page shows the gate
  status and baselines.
- *Train, Monday 06:00 UTC:* far below the 21 usable days (3 on weekends) the gate needs, so the result is
  `baselines_only`; no model, no `latest.json`. Not run on real data. Measured under docker --memory=3008m (28 Nov, re-measured 29 Nov after the memory fixes): it fits
  up to about 1.8 M loaded examples (about 1.2 KB each plus 0.5 GB) and a real 56-day window is about
  5 M, so with real data it will be killed out of memory: do not enable R3 training in Lambda; see
  [TRAINING_GITHUB_ACTIONS](TRAINING_GITHUB_ACTIONS.md).
- *Static:* the next 09:00 UTC run refetches 21 days of NOAA daily weather.
- *LLM:* no key exists, so every incident summary is the deterministic template ($0). If you
  create the key later: model `gpt-4o-mini`, at most 50 calls per UTC day
  (`HEADWAY_INCIDENT_LLM_DAILY_CAP`, env only, not in Terraform), 20 s timeout: cents per day at
  most (an estimate, not measured). The AI analyst's own cap is separate and lives in Streamlit.
- *Budget:* $15 per month with alerts at $12 and $15 on the `project=headway` tag; R3 adds a
  weekly job and a few storage prefixes.

### Forecast gate: when it can open, and the 22 Nov backfill

Reviewed 30 Nov to 1 Dec 2026 against production state (read-only). **Everything here is a plan:
no `rebuild_forecast_examples` has been invoked; the invoke is yours.**

**How the gate counts (the code, checked on production).**
- The weekly **training job** is the only thing that evaluates the gate. Per line it counts the
  service days of the last 56 in `state/forecast_gate_days/metric_version=1/` whose `meets_coverage`
  is true (the line's arrival coverage that day, both directions, is at least 70 %: sum of
  `coverage_numerator` over sum of `coverage_denominator` of `agg_actual_deviation_daily`), and the
  gate passes at **21 such days, at least 3 of them Saturdays or Sundays**. The days need not be
  consecutive.
- A day gets its partition from the first scheduled transform run after it **closes** (06:00 local
  on the next day, 11:00Z in winter) **and** only if it is inside the lookback (7 days:
  `history.is_covered`). It is **not** limited to days closed after the switch-on: the 16:20Z run of
  30 Nov wrote 23-29 Nov for both tables (14 objects, 16:28Z). 22 Nov was outside the lookback, so it
  has no partition. (Earlier text said "only days that close after the switch" and "the first
  service day closes after the switch": wrong, corrected above.)
- The public `agg_forecast_gate_status` shows the job's count only after the job has run. Until then
  it shows `transform_build`'s count over the build's history, which **includes 22 Nov and the open
  day**: on 1 Dec UTC it says 9 of 21 for Blue, Green-B, Green-E and Mattapan, where the job would count 7.
- The site's earlier text "earliest 12 Dec" was the export date plus the days still missing (a
  formula that ignores which days qualify, the 06:00 close and the weekly run); it was removed.

**Qualifying days now** (state for 23-29 Nov; 22 Nov from public gold with the same formula, which the
rehearsal reproduced exactly):

| Line | Qualifying days 23-29 Nov | Missed | 22 Nov coverage |
| --- | --- | --- | --- |
| Blue, Green-B, Green-C, Green-E, Mattapan | 7 | none | 92, 76, 83, 79, 80 % (qualifies) |
| Green-D | 6 | 24 Nov (67 %) | 82 % (qualifies) |
| Orange | 7 | none | 65 % (does not) |
| Red | 4 | 23 Nov (52 %), 25 Nov (60 %), 27 Nov (66 %) | 13 % (does not) |

**Earliest dates.** Counting forward from the 30 Nov service day and **assuming every later day
qualifies** (one miss moves a line by a day; the 3-weekend-day condition is met long before). The 21st
qualifying day closes the next morning; the weekly run is Monday 06:00 UTC; a manual run
(`workflow_dispatch` or a Lambda invoke) can follow the close.

| Lines | 21st day without a backfill | First weekly run | 21st day with the 22 Nov backfill | First weekly run |
| --- | --- | --- | --- | --- |
| Blue, Green-B, Green-C, Green-E, Mattapan | Sun 13 Dec (closes Mon 14 Dec 11:00Z) | **Mon 21 Dec** | **Sat 12 Dec** (closes Sun 13 Dec 11:00Z) | **Mon 14 Dec** |
| Green-D | Mon 14 Dec | Mon 21 Dec | Sun 13 Dec | Mon 21 Dec |
| Orange | Sun 13 Dec | Mon 21 Dec | Sun 13 Dec (22 Nov does not qualify) | Mon 21 Dec |
| Red | Wed 16 Dec | Mon 21 Dec | Wed 16 Dec | Mon 21 Dec |

"12 Dec" is therefore the service date of five lines' 21st day **if** the backfill is run **and** every
day from 30 Nov to 12 Dec qualifies; the gate can first be evaluated on **Mon 14 Dec**, and for the
other lines on Mon 21 Dec. Red qualified on 4 of its first 7 days: at that rate 17 more qualifying days
take about 30 days, so mid-January is the realistic date for Red, not 16 Dec.

**The training Lambda cannot do those runs.** The production volume is 101,000 examples a day (710,000
for 23-29 Nov). The Lambda holds about 1.8 million
([MEASUREMENTS](MEASUREMENTS.md#training-memory-under-the-3008-mb-account-cap-2026-11-28)): the
Monday 7 Dec window (14 days, about 1.4 million) fits; **the Monday 14 Dec window (20 days, about 2.0
million) does not**, and that is the first run that can pass the gate. Training must run on
`training_host = "github_actions"` before then ([TRAINING_GITHUB_ACTIONS](TRAINING_GITHUB_ACTIONS.md)).
Shortening `TRAIN_WINDOW_DAYS` is not a way out: the gate counts days inside the window, so a window
under 21 days can never pass.

**The decision: backfill 22 Nov or not.** 22 Nov is the only day that is missing, and it is outside the
7-day lookback, so only `rebuild_forecast_examples` can write it (cap 14 days, `from` 2026-11-22).
The v1 partitions of 23-29 Nov are already written and cannot be replaced (a v1 call leaves them).
Their arrivals are of three kinds (ADR-026): 22-25 Nov observed about once a minute, corrected
for dwell; 26 Nov mixed; 27-29 Nov four polls a minute, uncorrected (and from 30 Nov 19:21Z three polls,
uncorrected until a refit has at least three full post-guard days: 1-3 Dec, so 4 Dec at the earliest).

| Option | What it does | Gate | Bias in the training targets | Cost and risk |
| --- | --- | --- | --- | --- |
| **A. No backfill** | the gate counts 23 Nov onward | every line opens Mon 21 Dec at the earliest | none added; 23-25 Nov (corrected) and 27-29 Nov (uncorrected) are already mixed in v1 | none; but the public status (9 days) and the job (7) disagree until the first training run |
| **B. Backfill 22 Nov at v1 (recommended)** | writes the one missing day (45,638 examples, a partial day: capture began 11:35 local) | five lines open Mon 14 Dec, a week earlier; Orange and Red unchanged | one more day of the corrected regime, the same kind as 23-25 Nov; see below | one invoke, rehearsed: below. Fails safe: nothing is written until the end, an existing day is never rewritten |
| **C. Wait for a refit, bump to v2, backfill all** | all days rebuilt with one definition | same dates as B if the v2 backfill (22 Nov to 12 Dec, two calls of at most 14 days) is done by 13 Dec | none from regimes, if the refit covers the three-poll cadence | a code change in `forecast_state`, `ml` and the training job, a refit validated on later days, a rehearsal per call; may miss 14 Dec; the refit cannot start before 4 Dec |
| D. Backfill the gate days only | counts the day without its examples | the same as B | a line would pass on days the model cannot train on | rejected: the gate and the examples must agree |

**Bias, estimated, not measured on the targets.** From the held-out comparison with LAMP (ADR-026,
[VALIDATION](VALIDATION.md)): the median bias of bracketed stops is +12.4 s uncorrected and -3.8 s
corrected at one-minute sampling, and +2.9 s uncorrected at four polls a minute (856 stops, four
hours). The two regimes therefore differ by about 7 s on bracketed stops, which are about a quarter
of stops (76 % of scored rows are observed stops and unchanged): about 1.6 s on the average target of
a day in the other regime, against forecast errors of tens of seconds. Observed arrivals are the same
in all regimes. It is a systematic offset between days, not noise, and the model has no feature for the
regime. B adds a fourth corrected-regime day to the three already persisted (23-25 Nov), which does not
change the kind of mixing v1 already has.

**Recommendation: B.** It moves five of the eight lines a week earlier, makes the job's count agree
with the page, costs one invoke, and does not make the already-frozen mix worse in kind. C is the
better definition and the worse schedule: do it when the refit exists, as a v2 that replaces v1 for training,
without holding the gate for it. Red and Orange are not helped by B (22 Nov does not qualify for them).

**Rehearsal of B** (30 Nov to 1 Dec, read-only production copy of curated, manifests, closed-day facts
v3 and the existing forecast state; image built from this branch; `docker --memory=3008m --memory-swap=3008m --cpus=1.7`,
disk-backed `/tmp`, production environment with R2 and R3 on and R4 off; moto S3, nothing written to AWS;
`scripts/measure_transform.py` with the event
`{"task":"rebuild_forecast_examples","from":"2026-11-22","to":"2026-11-29","metric_version":1}`
then a scheduled run):

| Invocation | Result | Wall (local) | Peak resident | Notes |
| --- | --- | --- | --- | --- |
| `rebuild_forecast_examples` 22-29 Nov v1 | `written`: 22 Nov in both tables; `existing`: 14 | 144 s | 1,991 MB (66 % of 3,008) | 2.7 GB of spill (10 GB ephemeral); 23-29 Nov objects byte-identical to production's |
| next scheduled run | `tests_failed` 0 | 177 s | 1,920 MB (63.8 %) | the MotherDuck publish failed only because the rehearsal has no token |

The written day: 45,638 examples; coverage by line 76 % Green-B, 79 Green-E, 80 Mattapan, 13 Red, 65 Orange,
92 Blue, 83 Green-C, 82 Green-D, the same figures as the public gold. Scaled by the usual factor of about
3.4 the call is about 8 minutes on Lambda against the 15 minute limit: inside it, with less margin than a
scheduled run. A scheduled run that holds the transform lock makes the call return `{"skipped":"locked"}`;
a call that holds it makes the next scheduled run skip: invoke right after a :20 run has finished (about
:28 now; those runs take 5 to 8 minutes) and the call has about 45 minutes.

**Sequence.**
1. Decide A or B (recommended B) by Tuesday 1 Dec. B: wait for a :20 run to finish, then
   `aws lambda invoke --function-name headway-transform --cli-read-timeout 930 --cli-binary-format raw-in-base64-out --payload '{"task":"rebuild_forecast_examples","from":"2026-11-22","to":"2026-11-29","metric_version":1}' out.json`.
   Check `written` lists 2026-11-22 for both tables and `existing` is 14 or more; `aws s3 ls
   s3://<raw>/state/forecast_gate_days/metric_version=1/` shows 2026-11-22; the next scheduled run is clean.
   If the call times out nothing is written and A stands.
2. Mon 7 Dec 06:00Z: the Lambda's first run (about 1.4 million examples) fits and returns
   `baselines_only`; read the Lambda's log (the run record `models/forecast/last_run.json` exists only
   once the training branch is deployed).
3. From 4 Dec (three full post-guard days): the ADR-026 refit decision; do not hold the gate for it.
4. **Before Mon 14 Dec 06:00Z:** `training_host = "github_actions"` deployed and one manual
   `gh workflow run train.yml` completed, so that the 14 Dec run is not an out-of-memory failure.
5. Sun 13 Dec 11:20Z: the first transform run after 12 Dec closes persists it. Mon 14 Dec 06:00Z: the first
   weekly run that can pass the gate for Blue, Green-B, Green-C, Green-E and Mattapan (with B and every day
   qualifying); read the gate status and `models/forecast/latest.json` afterwards.

### Order, in one list (corrected after 29 Nov)

0. State now: transform function on `324934d`, `terraform.tfvars` on 81c15c1 (do not deploy that).
1. Merge the fix, `make prepush` (set -o pipefail), then rehearse on a fresh read-only copy of
   production under Lambda limits (A, "Risk"): first run after the bump, backfill, next scheduled
   run, and the equality of a per-day and a full build.
2. `make deploy` from the fixed commit (A); check the image sha and `transform_image_uri`.
3. Straight after: `rebuild_facts` 2026-11-22..2026-11-28 v3 (B), check `partial` false and the
   listings. A scheduled run that lands first is fine (about 6-7 minutes, writes v3 itself).
4. Watch the next :20 run: `facts_loaded_days` 7, `duration_ms` under 330000, memory under 85%
   (`TransformMemoryUsedPct`), no failed dbt test.
5. `backfill_manifests` (A2) if not done, then `rebuild_history` same range v4 (C), check the
   history listing. History is v4, facts stay v3 (v4 carries the coverage numerator fix).
6. `make slo-report`, check capture completeness is met for 26-28 Nov, commit `docs/SLO_REPORT.md`.
7. R3 (D) only if step 4 and 5 are clean; otherwise stop.
If any transform run times out after a deploy: roll the function back first (B, "Rollback"),
diagnose afterwards.

## Switching to gold releases (ADR-027)

**Status, 3 Dec 2026:** deployed, gate in **report mode** (`HEADWAY_RELEASE_GATE=report` on `headway-transform`, image
`f88ea53`, deployed 3 Dec 13:00 ET, function `LastModified` 18:00:48Z). Every run since 1 Dec writes `gold/releases/<run_id>/` and moves the pointer whatever the gate says (50
releases retained, the oldest 1 Dec 15:27Z; the last export to the old top-level layout was 14:27Z). Step 4 (a day
in report mode) is being run: the one release flagged `release_would_block` after the first fixes was 3 Dec 07:27Z
([INCIDENTS](INCIDENTS.md#release-gate-flagged-an-empty-forecast-in-a-no-service-hour-3-dec)). Fixes: `9e7e8b2`
(deployed in `5461e76`, 2 Dec) and `617d83b` (deployed 3 Dec 13:00 ET in `f88ea53`). Enforce mode (step 5) is not switched on; the
rollback drill (step 6) has not been run. The sequence below is the plan as written on 30 Nov.

Gold moves from overwritten `gold/*.parquet` to immutable `gold/releases/<run_id>/` behind the
pointer `gold/current.json`. Every reader falls back to the old layout while there is no pointer,
so the order below needs no downtime and no reader flag.

### Rehearsal (30 Nov, read-only copy of production, nothing written to AWS)

`curated/`, `manifests/` and `state/facts/` copied with `aws s3 sync` (download only), production
environment (R2 on, R3 and R4 off, `LOOKBACK_DAYS=7`), `docker --memory=3008m --cpus=1.7`,
`scripts/measure_transform.py --runs N` on the image built from the commit before the change
(`baseline`) and from this branch (`release-model`), the gate in `report` mode:

| Image | Runs (local wall) | Gate step | Peak memory (function's own) |
| --- | --- | --- | --- |
| baseline | 109.7 s, 105.3 s | none | 1,893-1,933 MB |
| release-model | 111.6 s, 147.7 s (one slow `dbt_build`, 83 s, not repeated) | 1.95 s, 1.70 s | 1,943-1,988 MB |
| release-model, again | 123.0 s, 109.3 s, 113.4 s | 1.61 s, 1.99 s, 1.45 s | 1,984-2,032 MB |

**Added time: the gate, 1.5-2.0 s locally (about 5-7 s on Lambda at the usual factor of 3.4); the
export step (with the `Cache-Control` copy) is unchanged at 1.2-1.3 s.** Memory is 66-68% of 3,008 MB against 63-64% before; the gate
releases dbt's DuckDB first and runs under its own 700 MB limit. The gate passed every check on all
five runs against real data (no `release_gate_failed`), including the second and later runs that
compare with a previous release. The first rehearsal run failed at cold start (`No module named
'headway'`): the transform image carries no `headway` package, so `headway.release` and
`headway.storage` are now copied into it (`docker/transform.Dockerfile`, with a test). The rehearsal
used moto, so it does not exercise IAM: `s3:PutObjectTagging` is the one new permission and is
covered by the Terraform plan below.

### Switch-over sequence

1. **Merge, `set -o pipefail; make prepush`.** Nothing is deployed yet.
2. **Readers first.** `make images-push` and `make deploy` with `release_gate_mode = "report"` (the
   default). The API, MCP and Streamlit readers now resolve the pointer and, with none, read the old
   layout, so this step changes nothing visible. `/v1/meta` shows `release_id: null`.
   Expected `terraform plan`: `to add` for the `headway-release-blocked` alarm and the public bucket
   lifecycle configuration, `to change` for the transform role policy (the tagging statement), the
   transform environment (`HEADWAY_RELEASE_GATE`) and the image tags, `0 to destroy`. Stop if the
   plan destroys anything. (Plan only was run in review: `make tf-validate`; the plan against the
   real backend is run at deploy.)
3. **The first run on the new transform image** writes `gold/releases/<run_id>/` and, in report
   mode, switches the pointer. Check: `uv run python -m headway.release status` with
   `HEADWAY_PUBLIC_BUCKET` set; `aws s3 ls s3://headway-public-<account>/public/boston/gold/releases/`;
   the run summary (`aws logs tail /aws/lambda/headway-transform --since 30m --filter-pattern
   release_gate_mode`) shows `release_blocked` false, `release_would_block`, `release_id`; `/v1/meta`
   shows the same `release_id` within about two minutes; `make acceptance` passes.
4. **Report mode for a day** (24 hourly runs). After each, read `release_gate_failed` in the
   summary or filter `ReleaseWouldBlock` in CloudWatch. Every entry is either a real problem to fix
   or a bound to adjust in `dbt/headway_transform/validate.py` (and DATA_QUALITY, "Release gate").
5. **Flip to enforce** only after a day with no `release_would_block` (or each one explained and
   its bound changed and deployed): set `release_gate_mode = "enforce"`, `make deploy`. From now on
   `ReleaseBlocked` alarms (`headway-release-blocked`, RUNBOOK) and a failing release is not served.
6. **Rollback drill, once** (RUNBOOK, "Rollback"): `make rollback-gold`, check `/v1/meta`, then
   let the next run publish a new release.
7. **Old objects.** The pre-release `gold/*.parquet` stay where they are and are read only if the
   pointer disappears. Remove them by hand after a week on releases, then remove the fallback in the
   readers in a later change (ADR-027, revisit).

If a transform run fails after step 3: the previous release is still live; roll the function back
(A, "Rollback") and, if the pointer is the problem, `make rollback-gold`.

## Release 4 and Vercel go-live checklist (dry run, 2026-11-27)

**R4 plan** (tfvars copy with R3 and R4 on, `api_confirmed_concurrency_limit = 1000`, placeholder
image URIs and CORS origin): **22 to add, 5 to change, 0 to destroy.** The 13 additions beyond R3's 9 are:

| Resource | Setting |
| --- | --- |
| ECR repo `headway-api` and lifecycle policy | arm64 image |
| Lambda `headway-api` | 1024 MB, 15 s timeout, 512 MB ephemeral, **reserved concurrency 50**, env `HEADWAY_DATA_URL` (public bucket) and `API_CORS_ORIGINS` |
| IAM role and policy | logs only, no bucket access |
| Log groups | `/aws/lambda/headway-api` and the API access log, 14 days each |
| HTTP API, integration (20 s), `$default` route, `$default` stage (auto deploy) | **throttle 50 requests/s, burst 100** (`api_throttle_rate`, `api_throttle_burst`) |
| Lambda permission | API Gateway may invoke the function |
| Alarm `headway-api-5xx` | `AWS/ApiGateway` 5xx sum >= 5 in 5 minutes, to the alerts topic |

Changes: transform env `HEADWAY_ENABLE_R4=true` (needs R2), and the same IAM and scheduler
changes as R3. CORS is answered by the app, not the gateway; `api_cors_origins` is a comma list
without `*`.

**Concurrency guard.** The account limit is 1000. The check is `api_confirmed_concurrency_limit >=
100 + api_reserved_concurrency`; it is a statement, so set `api_confirmed_concurrency_limit =
1000` (without it the plan fails validation). Reserved 3 of 1000 leaves 997 unreserved, far above
Lambda's 100 floor, so ingest, curate and transform are not starved.

**Transform cost with R2 + R3 + R4** ([MEASUREMENTS](MEASUREMENTS.md#release-4-phase-45-tables-cost-of-the-four-new-models),
2026-11-26, laptop, 4x vehicle data, 3008 MB at 1.7 CPUs): +14.7 s on the first run (127.7 to
142.4 s), no measurable memory change (peak 79-80% of 3008 MB; the budget is 85%), nine more
tables exported (31 to 40). Production is slower than the laptop, so read the first real run's
step times. The R4 smoke run took 19 s at 21% memory.

**API smoke test against the image (run 2026-11-27, passed).** `make api-smoke` builds
`headway-api:local` for arm64 and checks `/v1/meta` (200, `cache-control: public, max-age=300`,
CORS header), a line route (200), an invalid line (422 with the allowed lines), `/docs` (200) and
that the baked `httpfs` extension loads. I also ran that image over the demo gold
(`.local/demo/public/boston` mounted read-only at `/fixture`): `/v1/meta` and
`/v1/lines/Red/reliability` return 200, and `/v1/slo` returns `access-control-allow-origin` for
an allowed origin and none for another. The image speaks the Lambda Runtime Interface
Emulator, not plain HTTP, so a local site needs a shim that turns each request into an API Gateway v2
event and POSTs it to `http://127.0.0.1:<port>/2015-03-31/functions/function/invocations`.
`make api-dev` (uvicorn over the same gold) is the plain-HTTP alternative.

**Go-live order (R4).**
1. `terraform.tfvars`: `enable_r4 = true`, `api_confirmed_concurrency_limit = 1000`, a placeholder
   `api_image_uri`, `api_cors_origins` (set the real Vercel domain later; see below).
2. ~~Targeted apply of the `headway-api` repository, then `make images-push`~~: `make deploy` now
   creates the repository first and adds `api_image_uri` itself (see the R4 launch checklist). The
   repository step's targeted plan passes a placeholder `-var` for any image URI not yet set in
   `terraform.tfvars`, because `variables.tf` refuses an enabled switch with an empty URI (found on
   1 Dec: `enable_r4` with `api_image_uri = ""` failed that plan, and a hand-added placeholder line
   was needed); a first switch-on needs no manual `tfvars` line.
3. `make deploy ENABLE_R4=true` (plan must show 0 to destroy).
4. Checks: the commands in the R4 section above (`/v1/meta`, 422 for Purple, CORS header, `/docs`,
   reserved concurrency 50, one JSON access line per request). Then wait one transform run and
   confirm `tables_in_export` lists the five site tables and `/v1/lines/Red/segments` answers 200.
5. Capture the official slow-zone snapshot by hand (RUNBOOK), or `/slow-zones` says the list is not captured.

### Vercel readiness (no account actions taken)

**Local production check (run 2026-11-27, passed).** API image over the demo gold on :8000, then
`HEADWAY_API_URL=http://localhost:8000 NEXT_PUBLIC_SITE_URL=http://localhost:3100 npm run build`
and `npx next start -p 3100`: 24 static pages generated in 8 s, every page tested returned 200
(`/`, `/lines/Red`, `/pipeline`, `/forecast`, `/slow-zones`, `/lines/Red/budget`, `/sitemap.xml`,
`/robots.txt`, `/opengraph-image`). Lighthouse 12 (desktop defaults of the CLI): `/` performance 96, accessibility 100,
best practices 100, SEO 100; `/lines/Red` 95/100/100/100; `/pipeline` 96/100/100/100. axe (wcag2a, 2aa,
21aa, best-practice) on 11 pages: 0 violations on 9; `/lines/Red` has `page-has-heading-one` (1 node)
and `/about` has `link-in-text-block` (1 node). Neither is fixed here; fix before launch if you want a
clean axe run. The home page's `og:title` is "Lines", not the site name.

**What the site needs.**

| Item | Value |
| --- | --- |
| Root directory | `web` |
| Framework | Next.js (auto-detected); install `npm ci`, build `npm run build`, no output directory override |
| Node | `engines.node` is `>=20`; set the project's Node version to **26.x** (Settings > General > Node.js Version; Node 26 is an LTS line) so it does not drift. Local tests and the CI web jobs run Node 26 |
| `HEADWAY_API_URL` | `terraform output -raw api_url`, no trailing slash. Server side only; Production **and** Preview |
| `NEXT_PUBLIC_SITE_URL` | the final public origin, e.g. `https://<project>.vercel.app` or the custom domain. Drives canonical URLs, Open Graph/Twitter cards, `sitemap.xml`, `robots.txt`. Set it before the first build: it is inlined at build time |
| `NEXT_PUBLIC_REPO_URL` | optional, GitHub repo link |
| `vercel.json` | not needed (no rewrites, headers or cron) |
| CORS | pages render on the server, so `api_cors_origins` is not needed for the site to work; add the Vercel origin anyway for browser calls and `/docs`, then `make deploy ENABLE_R4=true` |
| OG image, sitemap, robots | `opengraph-image`, `twitter-image`, `icon.svg`, `sitemap.xml` (7 pages plus lines) and `robots.txt` are generated by the app; no files to add |

**Flag: the API must be reachable when Vercel builds.** The build prerenders 24 pages from the API
(`/` and the lines pages are static with a 5-minute revalidate). A build with `HEADWAY_API_URL`
unset or down fails or bakes in an error state. Deploy R4 first, check `/v1/meta`, then create the project.

**Exact steps on vercel.com (you do these):**
1. Add New > Project > Import the GitHub repository `headway`.
2. Root Directory: Edit > `web`. Framework Preset: Next.js. Leave the build and install commands on their defaults.
3. Environment Variables: add `HEADWAY_API_URL` (Production, Preview) and `NEXT_PUBLIC_SITE_URL`
   (Production; use the `*.vercel.app` URL first, then change it when the domain is attached).
4. Deploy. Settings > General > Node.js Version: 26.x (redeploy if you changed it).
5. Open the deployment URL and check `/`, `/lines/Red`, `/pipeline`, `/sitemap.xml`, `/robots.txt`.
6. Put the production origin in `api_cors_origins` (terraform.tfvars), `make deploy ENABLE_R4=true`,
   then `curl -si -H 'Origin: https://<domain>' "$API/v1/slo" | grep -i access-control`.
7. If you attach a domain: Settings > Domains > Add; update `NEXT_PUBLIC_SITE_URL`, redeploy, and update `api_cors_origins`.
CLI alternative: `cd web && npx vercel link && npx vercel env add HEADWAY_API_URL production && npx vercel --prod`.

**Risks, in one place.** Corrected-vs-uncorrected examples frozen by v1 (see D); first transform
duration unknown on production; v4 history objects cannot be deleted by the role; train job
untested on real data (a failure now raises `headway-train-errors`); `make deploy` checks the train and api tags as well when their switches are on; the
site build needs the API live; axe findings above; reserved concurrency 50 and throttle 50/100 will
cap a traffic spike (5xx alarm fires at 5 in 5 minutes).

## R4 launch checklist: API, site, smoke checks, rollback

**R4 switched on, 2026-12-01:** the API is deployed (`make deploy ENABLE_R4=true`, image tag
`68190bc`). `api_url` is `https://zwapm6y771.execute-api.us-east-1.amazonaws.com`. Post-deploy
smoke (`scripts/smoke_api.sh --allow-not-available`): **38 passed, 0 failed**. The site was
deployed on Vercel the same day; the redesign went live on 2 Dec and the clarity pass later that day
([go-live check](GOLIVE_CHECK_2026-12-02.md), verdict GO). The API's reserved concurrency is 50 since
the 1 Dec bursts (ADR-023; read on 3 Dec with `aws lambda get-function-concurrency`). The one manual step needed (a placeholder `api_image_uri` line, before the repository
step) is removed: `scripts/ensure_ecr_repos.sh` supplies it.

*History: written before the 1 Dec deploy, kept as the order that was followed.* The API and the site were built and tested and not yet deployed. This is the order for the day, with
what to run and what it must show. It replaces the shorter "Go-live order (R4)" above where they
differ. **Measured so far** (local, 30 Nov; none of it on AWS): the API under 10 and 30 requests/s over
a copy of production gold: no error, p99 under 100 ms ([MEASUREMENTS](MEASUREMENTS.md#api-load-and-cold-start-local-30-nov-2026));
every endpoint under a missing, damaged or stale export and under bad requests answers its
documented status and never a 500 (`tests/unit/test_api_failures.py`); the browser suite at 375 and
1440 px with axe, against the frozen real-gold snapshot, is its own CI job.

**0. Before anything is deployed**
- [ ] `set -o pipefail; make prepush` is green at the commit, and CI's `web-e2e` job too.
- [ ] `make api-smoke` passes on the image built from that commit. On 30 Nov it **failed**: the
      image answered 500 to every data request (DuckDB would not take the UTC time zone at connect
      because `icu` was not baked into the image); fixed in `f2e5f7d` ([INCIDENTS](INCIDENTS.md#the-api-image-answered-500-to-every-data-request-30-nov)).
      The 27 Nov pass above predates that change: **re-run it, do not rely on the old record.**
- [ ] Gold is current (`make slo-report` or the manifest's `exported_at` under 90 minutes) and holds
      the R4 tables, or you accept that their endpoints answer 404 `not_available` (`--allow-not-available` below).
- [ ] `aws lambda get-account-settings --query 'AccountLimit.ConcurrentExecutions'` is at least 150
      and `api_confirmed_concurrency_limit` in `terraform.tfvars` says so.

**1. Deploy the API.** In `terraform.tfvars`: `enable_r4 = true`, `api_confirmed_concurrency_limit`,
and `api_cors_origins = "https://<the Vercel domain>"` (a comma list, never `*`; the Vercel domain is
known after step 3, so deploy with a placeholder and come back to it, or create the Vercel project first
and attach the domain). Then `make deploy ENABLE_R4=true`: it rebuilds the ingest zip, creates the
`headway-api` repository (targeted plan, shown), pushes the images, adds `api_image_uri`, plans (stop on
any destroy) and applies. Note the output `api_url`.

**2. Smoke the deployed API** (no credentials; the script reads `/openapi.json` from the API itself, so
a new endpoint is checked without editing it):

```sh
API=$(terraform -chdir=infra/main output -raw api_url)
scripts/smoke_api.sh "$API" --origin https://<the Vercel domain> --allow-not-available
```

Per endpoint it checks the status (200; with `--allow-not-available` a 404 with the documented
`not_available` body counts as "not published"), the body against the response schema in
`/openapi.json`, the envelope and provenance (`tables`, `definition`, `metrics_md`, `served_from`,
`exported_at`, the freshness age; a missing `run_id`, `git_sha` or `release_id` is a warning, the
last until the release model of ADR-027 is deployed), `status` among the five values, and
`Cache-Control`; once it checks 422 for an unknown line, 413 over 2 KiB, 404 for an unknown path,
`/docs`, and that CORS allows exactly the given origin and not another. Exit 0 only with nothing
failed. **Expected now:** every R2 endpoint PASS, the R3 and R4 endpoints "not published" until
their tables are exported. After the first transform run with `HEADWAY_ENABLE_R4=true`, run it again
**without** `--allow-not-available`: it must exit 0.

- [ ] smoke passes (with the flag) right after the deploy; passes strictly after the first R4 export.
- [ ] `aws lambda get-function-concurrency --function-name headway-api` shows 3 reserved.
- [ ] one JSON access line per request in `/aws/lambda/headway-api` (the API's access log) with `latency_ms`.

**3. Vercel** (the build prerenders 24 pages from the API: **the API must answer first**, step 2).
Project from this repository, root directory `web`, Next.js, Node 26.x. Environment variables:

| Variable | Value | Where |
| --- | --- | --- |
| `HEADWAY_API_URL` | `$API` (no trailing slash) | Production and Preview |
| `NEXT_PUBLIC_SITE_URL` | the site's public origin, `https://<domain>` | Production |

No other variable; no secret (the site calls no model and holds no key). After the first deploy
open `/`, `/lines/Red`, `/pipeline`, `/slow-zones`, `/sitemap.xml`, `/robots.txt`. Then set the
origin in `api_cors_origins` if it was a placeholder, `make deploy ENABLE_R4=true`, and re-run the
smoke with `--origin`.

- [ ] every page above is 200 and `/` shows "Data as of" within the hour.
- [ ] the status table (`docs/STATUS.md`) and the README are updated in the same commit: the site and
      API rows move from "built and tested locally" to "deployed", with the date and the smoke run.

**4. The first day.** Watch `headway-api-5xx`; read the access log for `latency_ms` p95
(`stats pct(latency_ms, 95) by path` in CloudWatch Logs Insights) and compare with the local load
test (the Lambda has about 0.6 vCPU; expect it slower); read the throttle: API Gateway answers 429
above 50 requests/s with a burst of 100. Record the numbers in MEASUREMENTS with the date.

**5. Rollback**

| What is wrong | Do |
| --- | --- |
| the API code (a bad image) | `git checkout <the previous sha>` and `make deploy ENABLE_R4=true`: the image tags go back to that sha and the smoke runs again; or set `api_image_uri` to the previous tag by hand and apply |
| the data (a bad gold export) | `make rollback-gold` once the release model is deployed ([RUNBOOK](RUNBOOK.md#rollback-switch-the-pointer-to-the-previous-release)): the API follows the pointer within about 90 s; before then, rerun the transform from the last good code |
| the site | Vercel: Deployments, the previous deployment, Instant Rollback (or Promote). The pages revalidate every 300 s; an API outage shows the last page and the stale banner, not an error page |
| the API must come down | `enable_r4 = false` removes the Lambda, the HTTP API, the repository and the alarm; `make deploy` refuses a plan that destroys, so review the plan and run `terraform apply` by hand; point the site at nothing or leave it on its last static pages |
| CORS | fix `api_cors_origins`, `make deploy ENABLE_R4=true`, `scripts/smoke_api.sh "$API" --origin ... ` |

