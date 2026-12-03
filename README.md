# Headway

**Can you trust a transit metric? Every Headway number shows how much data stands behind it.**

Headway is a data platform for MBTA subway reliability, running on AWS since 22 Nov 2026. It
captures MBTA's public real-time feeds, keeps every raw object, validates and curates it, builds
reliability metrics with dbt on DuckDB, and publishes each number with its coverage and freshness.
These are Headway's own calculations from MBTA's feeds, not official MBTA metrics. Capture is every
minute; the published metrics are rebuilt **hourly**, so the site is hours-fresh, not live.

**What is verified, and what is not, is in [docs/STATUS.md](docs/STATUS.md)**: one row per capability
with a single level (built and tested locally, tested on production data, deployed, running in
production, validated over a window), the date it was last verified, and the evidence. The site and the
API are deployed (1 Dec 2026), the redesign and the clarity pass are live (2 Dec). The operational record is [docs/OPERATIONS.md](docs/OPERATIONS.md)
(generated from published data).

## Live

| | Link |
| --- | --- |
| Site | https://headway-boston.vercel.app |
| API | https://zwapm6y771.execute-api.us-east-1.amazonaws.com ([interactive docs](https://zwapm6y771.execute-api.us-east-1.amazonaws.com/docs)) |
| Streamlit app (Release 1 pages) | https://headway-mbta.streamlit.app |

## The engineering core

- **Ingest that keeps everything.** Trip updates and alerts once a minute; vehicle positions polled
  three times a minute since 30 Nov 19:21Z (the spacing guard), before that four, of which about
  3.2 carried a new payload (measured 29 Nov, below). Raw objects
  are never modified; one manifest per minute; duplicate scheduler deliveries are flagged, never
  dropped ([ADR-013](docs/ARCHITECTURE_DECISIONS.md#adr-013-duplicate-deliveries-are-flagged-never-dropped)).
- **Contracts and quarantine.** Pydantic contracts at curation; rejected rows go to a quarantine with
  the reason ([lineage](docs/LINEAGE.md)).
- **Modelling in dbt on DuckDB.** Schedule deviation, reconstructed arrivals, headway adherence and
  more, defined in [METRICS](docs/METRICS.md), with coverage and a data-outage flag kept apart from
  a disruption on the line ([ADR-006](docs/ARCHITECTURE_DECISIONS.md#adr-006-data-outage-versus-transit-disruption)).
- **Data quality as tests that ran on production.** Invariants found bugs on production data and each
  has a regression fixture ([DATA_QUALITY](docs/DATA_QUALITY.md#bugs-these-tests-found-on-production-data),
  [regression catalogue](tests/regressions/README.md)).
- **What the counts include** (3 Dec 2026). Python: 1,802 pytest cases at the repository root (each
  parametrized case counts once; 5 are skipped without the real capture) plus 70 in `ml/`. dbt: 797 data tests
  and 81 unit tests of the project package, over 107 project models (20 staging, 37 intermediate, 50 marts:
  38 `agg_`, 8 `fct_`, 3 `dim_`, `route_shapes`); the 30 models of the Elementary monitoring package are not
  counted. Web: 450 vitest cases. A count of tests is not a measure of coverage.
- **Incremental rebuilds.** Facts of closed days are computed once, versioned and reused; history is
  immutable per metric family ([ADR-024](docs/ARCHITECTURE_DECISIONS.md#adr-024-account-lambda-memory-cap),
  [ADR-015](docs/ARCHITECTURE_DECISIONS.md#adr-015-immutable-history-of-daily-aggregates-versioned-per-metric-family)).
- **Releases.** Gold is meant to be published as validated, immutable releases behind a pointer with
  a one-command rollback ([ADR-027](docs/ARCHITECTURE_DECISIONS.md#adr-027-gold-is-published-as-validated-immutable-releases-behind-a-pointer));
  deployed on 1 Dec with the gate in report mode: it records what it would block and still publishes; enforce mode is not on ([STATUS](docs/STATUS.md), [DATA_QUALITY](docs/DATA_QUALITY.md#release-gate-adr-027)).
- **Incidents and drills.** Every incident has a root cause, fix and guard ([INCIDENTS](docs/INCIDENTS.md));
  six replay simulations and two live failure drills; an alarm and a runbook entry per failure.
- **Serving.** Public gold Parquet (running), a read-only metric API and a Next.js site (both deployed 1 Dec), and a Streamlit app.

## Architecture

```mermaid
flowchart LR
    MBTA[MBTA feeds] --> ING["Ingest<br/>every minute,<br/>vehicles 3 polls a minute"]
    ING --> RAW[("S3 raw captures<br/>and manifests")]
    RAW --> CUR{{"Curate<br/>contracts, quarantine"}}
    CUR --> PQ[(curated Parquet)]
    CUR --> Q[(quarantine)]
    PQ --> TR["Transform<br/>dbt on DuckDB,<br/>closed-day facts"]
    Q --> TR
    TR --> GOLD[(gold Parquet)]
    TR --> MD[(MotherDuck)]
    GOLD --> API[Metric API]
    API --> SITE[Site]
    GOLD --> APP[Streamlit app]
    ING -.-> AL[Alarms]
    CUR -.-> AL
    TR -.-> AL
    AL -.-> SNS[SNS email]
```

More detail, with a stage table and the monitoring: [docs/architecture.md](docs/architecture.md).

## Measured results

Every figure links to the section that records its date and method. Durations name the date, the
run type and the image when it was recorded (`image not recorded` where it was not).

### Capture

| Measure | Result | Source |
| --- | --- | --- |
| Missed runs, first 26 h (22 Nov 16:35Z to 23 Nov 18:36Z) | 1 of 1,562 expected minutes (0.06 %); delay from scheduled minute to fetch median 17.6 s | [MEASUREMENTS](docs/MEASUREMENTS.md#reliability-of-ingest) |
| Missed runs, 72 h | 0 of 4,321 slots without a run row, window 24 Nov 21:00Z to 27 Nov 21:00Z (4,321 = 72 h of minutes, both ends counted). A slot counts as seen when a run row exists, so a failed feed fetch does not count against it | [MEASUREMENTS](docs/MEASUREMENTS.md#72-hour-window-release-1-acceptance-a2) |
| Capture completeness, 22-30 Nov | 11,580 of 11,596 minutes (99.86 %): the stricter measure, poll 0 of all three feeds `ok`; the 15 missed on 29 Nov are the feed-down drill | [OPERATIONS](docs/OPERATIONS.md#capture-completeness) |
| Vehicle polls, 29 Nov (production) | 4.00 polls a minute, 3.18 distinct payloads a minute, 27 % of consecutive in-minute polls identical; median 15 s and p90 32 s between distinct payloads. The spacing guard committed 28 Nov was not deployed until 30 Nov 19:21Z ([incident](docs/INCIDENTS.md#make-deploy-did-not-ship-the-ingest-code-the-poll-spacing-guard-was-not-live-for-2-days-30-nov)); in the first 9 minutes after it, 3.00 polls and 3.00 distinct payloads a minute, a sample too small to call the cadence | [MEASUREMENTS](docs/MEASUREMENTS.md#re-measured-on-production-29-nov-2026-utc-after-the-28-nov-guard-commit-2026-11-30) |
| Volume | 4,320 captures a day at one vehicle poll a minute (23-25 Nov); 8,639 at four (28-29 Nov); about 2.0 million trip-update rows a day | [MEASUREMENTS](docs/MEASUREMENTS.md#volume) |

### Transform durations

| Measure | Result | Source |
| --- | --- | --- |
| First Lambda runs, 23 Nov, manual | timed out at the 600 s limit, then 46 s and 54 s (manual invocations; image not recorded) | [MEASUREMENTS](docs/MEASUREMENTS.md#transform-runtime) |
| First scheduled run, 24 Nov 16:20Z slot | 137 s (image not recorded) | [MEASUREMENTS](docs/MEASUREMENTS.md#transform-run-on-2026-11-24-1620-utc-slot) |
| First run with Release 2 on, 26 Nov 17:49Z, manual | 453 s (image not recorded) | [MEASUREMENTS](docs/MEASUREMENTS.md#production-run-of-2026-11-26-watch-item) |
| Scheduled runs by day, 24-30 Nov | p50 124 s (24 Nov) to 356 s (30 Nov), max 453 s (26 Nov); a 900 s timeout in three runs on 29 Nov 18:42-19:20Z (image 81c15c1, the facts v3 deadlock, rolled back 19:38Z) | [OPERATIONS](docs/OPERATIONS.md#transform-runs), [INCIDENTS](docs/INCIDENTS.md) |
| Rebuild versus incremental, local | 182.8 s against 102.4 s (steady state), same output; laptop, 26 Nov, synthetic 7-day window, `--memory=3008m` | [MEASUREMENTS](docs/MEASUREMENTS.md#full-rebuild-versus-incremental-closed-days) |
| S3 requests, manifest curation, local benchmark | 116,845 down to 143 (348 s down to 7.6 s), 23 Nov | [MEASUREMENTS](docs/MEASUREMENTS.md#transform-runtime) |

### Cost

Measured AWS spend (Cost Explorer for the `project=headway` tag, via `cost_daily`): $0.07 to $0.21
a day on 23-29 Nov, $0.0167 to $0.0213 per 1,000 captures on 24-29 Nov ($0.0496 on 23 Nov), with four
vehicle polls from 26 Nov. **Estimates, not measurements:** the ADR-014 forecast of $6-8 a month more
for four polls, MotherDuck (free tier assumed, no usage read), Vercel (nothing deployed) and the
optional LLM (cents a day at most, never run with a key). Dates and basis:
[MEASUREMENTS](docs/MEASUREMENTS.md#cost-measured-aws-spend-and-what-is-only-an-estimate).

### Validation against MBTA LAMP

LAMP is MBTA's own performance data, derived from the same real-time vehicle feed: a cross-check by
a separate implementation, not ground truth. Two separate questions:

| Question | Result | Population |
| --- | --- | --- |
| **Match rate:** how many of our reconstructed rows have a LAMP row for the same trip and stop? | 97.9 % of 165,684 rows | Service dates 22-26 Nov, all rows |
| **Agreement:** how close are the matched times? | All matched rows: median absolute difference 22.0 s, within 30 s 69.2 %. Held-out days (25-26 Nov), bracketed stops at one-minute sampling only, after a dwell correction fitted on 22-24 Nov: median 15.8 s down to 7.0 s, within 30 s 82.5 % up to 90.3 % | [VALIDATION](docs/VALIDATION.md#results-after-the-correction) |

A hand check of 30 trip stops gave a median difference of 16.0 s
([MEASUREMENTS](docs/MEASUREMENTS.md#arrival-reconstruction)).

## Trust rules

- **Coverage.** No number is shown without its coverage (the share of observable scheduled trip stops, headways or trips with a usable observation) and its freshness ([METRICS](docs/METRICS.md)).
- **Withholding.** A value with coverage under 50 % is withheld everywhere, and lines are ranked only where coverage is comparable ([ADR-006](docs/ARCHITECTURE_DECISIONS.md#adr-006-data-outage-versus-transit-disruption)). Only high and medium confidence arrivals feed metrics ([ADR-016](docs/ARCHITECTURE_DECISIONS.md#adr-016-confidence-levels-only-high-and-medium-arrivals-feed-metrics)).
- **Outage versus disruption.** Metrics cover only hours the pipeline was observing; missed runs, failed fetches and quarantine are reported on their own, so a gap in the data is not read as a problem on the line.

## Acceptance

Reported per criterion; additional checks are separate and are not counted among them.

| Release | Criteria | Result | Source |
| --- | --- | --- | --- |
| 1 | A1-A12 (`make acceptance`) | 11 PASS, 1 MANUAL (A8, the deploy walkthrough, recorded by hand), 0 FAIL; signed off 26 Nov | [DEPLOY](docs/DEPLOY.md#release-sign-offs) |
| 2 | B1-B12 (`make acceptance-r2`) | 12 PASS, signed off 29 Nov. Additional checks X1-X5 are not criteria: X1 (transform success at least 99 %) was 98.6 % at sign-off | [DEPLOY](docs/DEPLOY.md#release-2-sign-off-record-29-nov) |
| 3 | C1-C13 (`make acceptance-r3`) | not signed off; Release 3 was switched on in production on 30 Nov (9 added, 5 changed, 0 destroyed) | [DEPLOY](docs/DEPLOY.md#release-sign-offs) |
| 4 | none defined | go-live checklist only; the API and the site were deployed on 1 Dec (reserved concurrency 50), the redesign and clarity pass on 2 Dec | [DEPLOY](docs/DEPLOY.md#release-4-switch-public-metric-api-off-by-default) |

Known open items on 3 Dec: the alert-versus-reality hand check is pending; the first weekly
training run that can pass the forecast gate is Mon 14 Dec at the earliest, and training now runs on GitHub Actions ([DEPLOY](docs/DEPLOY.md#forecast-gate-when-it-can-open-and-the-22-nov-backfill)); transform success is 98.6 % over the 12 days of data (22 Nov to 3 Dec; the "30-day" window is not yet full) against 99 % (3 missed slots on 24-29 Nov, [STATUS](docs/STATUS.md), [pipeline page](https://headway-boston.vercel.app/pipeline)); arrival coverage is 76.7 % against 80 % ([MEASUREMENTS](docs/MEASUREMENTS.md)).
The dbt test `capture_slo_matches_manifests` that failed from 29 Nov 21:23Z is fixed and deployed (image
`bd75546`, live 30 Nov 20:35Z); the six runs since have `tests_failed` 0.

## Experimental

Not needed by anything above, and not validated. The Release 3 parts (forecast, incidents, alert
matching, weather comparison) are **switched on in production since 30 Nov** and publish to gold;
the rest is built and tested only. Status per item in [docs/STATUS.md](docs/STATUS.md#experimental).

- **Next-hour delay forecast.** A line trains only after a data gate: per line, at least 21 service
  days with coverage of 70 % or more, of which at least 3 are Saturdays or Sundays (the days need not
  be consecutive; the model's margin over the baselines is reported, not a condition). No line has
  passed it: 4 to 9 days of 21 are counted (Red 4, on 1 Dec), the gate can first be evaluated on Mon 14 Dec, and
  only the baselines are published ([DEPLOY](docs/DEPLOY.md#forecast-gate-when-it-can-open-and-the-22-nov-backfill)).
- **Weekly training on GitHub Actions.** The training Lambda (deployed, never run, its schedule
  disabled) cannot hold the window of 14 Dec or a real 56-day window; the workflow and its OIDC role
  are deployed (1 Dec) and run 46704858038 succeeded with baselines only; the Monday schedule first
  fires on 7 Dec.
- **Incident detection, alert matching, weather comparison.** Running in production, not validated;
  the alert hand check is pending.
- **Alert classifier.** A pilot on 50 hand labels; nothing depends on it ([ALERT_CLASSIFIER](docs/ALERT_CLASSIFIER.md)).
- **AI analyst and LLM incident summaries.** Five read-only tools over gold; designed to verify every
  number it states against the tool results, tested with scripted models; the evaluation with a real key
  is pending. Without a key the analyst serves cached
  examples and summaries use a deterministic template
  ([ADR-020](docs/ARCHITECTURE_DECISIONS.md#adr-020-analyst-data-access-through-the-public-gold-tables)).

## Quick start

```sh
make demo         # replay the bundled one-hour Boston sample, build the marts, start the app (no AWS account)
make check        # lint, types, unit tests
scripts/prepush.sh # make check, make e2e, make app-test and the web checks in a clean checkout, as CI runs them (see CONTRIBUTING.md)
make app-test     # Streamlit page and policy tests
make acceptance   # PASS / FAIL / MANUAL for the Release 1 acceptance tests (reads public data and read-only AWS)
make validate     # compare reconstructed arrivals with MBTA LAMP (see docs/VALIDATION.md)
make evals        # score the analyst on 40 questions (needs an API key)
make slo-report   # regenerate docs/SLO_REPORT.md from published data
make ops-log      # regenerate docs/OPERATIONS.md (RUNS=<copy of state/transform_runs> adds the private run records)
make api-dev      # run the metric API locally; make web-dev runs the site against it
```

Deploying a copy is described in [DEPLOY](docs/DEPLOY.md); failure handling in [RUNBOOK](docs/RUNBOOK.md).

## Repository map

| Path | Contents |
| --- | --- |
| `src/headway/` | ingest, parse, contracts, curate, export, CLI |
| `dbt/headway/` | dbt project: staging, intermediate, marts, tests |
| `dbt/headway_transform/` | transform Lambda: dbt run, gold export, publish, cost |
| `src/headway_api/` | read-only metric API (FastAPI on Lambda; [docs/API.md](docs/API.md)) |
| `src/headway_mcp/` | analyst: five read-only tools over public gold, budgets |
| `web/` | Next.js site over the metric API ([web/README.md](web/README.md)) |
| `app/` | Streamlit app |
| `ml/` | forecast training and evaluation |
| `infra/` | Terraform: `bootstrap/` (state bucket) and `main/` (stack) |
| `docker/` | container images for curate, transform, train and the API |
| `config/cities/` | city configuration (feeds, lines, timezone) |
| `samples/boston/` | one-hour sample with expected results |
| `scripts/`, `tests/`, `evals/` | benchmarks and reports; unit, replay and simulation tests; analyst evals |
| `docs/` | [status](docs/STATUS.md), [operations log](docs/OPERATIONS.md), [architecture](docs/architecture.md), [metrics](docs/METRICS.md), [metric contracts](docs/METRIC_CONTRACTS.md), [data dictionary](docs/DATA_DICTIONARY.md), [data lifecycle](docs/DATA_LIFECYCLE.md), [decisions](docs/ARCHITECTURE_DECISIONS.md), [lineage](docs/LINEAGE.md), [data quality](docs/DATA_QUALITY.md), [incidents](docs/INCIDENTS.md), [measurements](docs/MEASUREMENTS.md), [validation](docs/VALIDATION.md) |

Python 3.12, AWS Lambda, EventBridge Scheduler, S3, CloudWatch, Terraform, dbt Core with DuckDB,
Parquet, MotherDuck, FastAPI, Next.js, Streamlit.

## License

MIT, see [LICENSE](LICENSE). Transit data: MBTA; LAMP validation data provided by MassDOT and the MBTA,
not affiliated ([VALIDATION](docs/VALIDATION.md#source-and-licence)).
