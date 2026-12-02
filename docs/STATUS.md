# Capability status

What each public capability has actually been through, as of **2026-11-30**. Every row has exactly
one level, the highest one the evidence supports, with the date it was last verified and where the
evidence is. A capability that is not here is not claimed.

| Level | Meaning |
| --- | --- |
| built and tested locally | Unit, integration or replay tests pass; not run against the production deployment |
| tested on production data | Run on a read-only copy of production data (nothing written to AWS), not deployed |
| deployed | In the production account, not yet watched over a period |
| running in production | Deployed and producing output on the production schedule |
| validated over *window* | Running, and measured against a stated criterion over the stated window |

Production today: ingest, curate and the transform run with Releases 2 and 3 on; the Release 4 metric
API was deployed on 2026-12-01 (`api_url` `https://zwapm6y771.execute-api.us-east-1.amazonaws.com`;
post-deploy smoke 38 passed, 0 failed with `--allow-not-available`).
Release 3 was switched on on 2026-11-30 (`terraform apply`: 9 added, 5 changed, 0 destroyed; the
`headway-transform` environment read that day: `HEADWAY_ENABLE_R2=true`, `R3=true`, `R4=false`); its
first scheduled run wrote the forecast state at 16:28Z. The site is deployed on Vercel (https://headway-boston.vercel.app, Node 26.x, the project's
Node.js Version setting; the fixes from the 1 Dec site review are not deployed yet), and "running in
production" for a data capability means the gold Parquet in the public bucket (30 tables on 1 Dec
02:25Z, the R3 ones included).

Surfaces are the routes and pages the row covers: `web:` site routes, `app:` Streamlit pages,
`api:` metric API routes, `mcp:` analyst tools. `tests/unit/test_status.py` fails when a route or
page exists that no row names, when a row has no level, date or working evidence link, or when a
level is not one of the five.

| Capability | Surfaces | Level | Detail | Last verified | Evidence |
| --- | --- | --- | --- | --- | --- |
| Ingest: trip updates and alerts once a minute, vehicle positions polled three times a minute since the spacing guard went live on 2026-11-30 19:21Z (four, about 3.2 distinct, before) | | validated over 72 h ending 27 Nov 2026 about 21:00 UTC | 0 of 4,321 minute slots missed in that window (A2). The guard is seen in manifests from 19:22Z (9 minutes: 3.00 polls, 0 of 18 repeats), not yet measured over a day; its validation window starts 1 Dec. 15 missed minutes on 29 Nov were the feed-down drill; 7-day capture completeness 99.84 % on 30 Nov | 2026-11-30 | [MEASUREMENTS](MEASUREMENTS.md#72-hour-window-release-1-acceptance-a2), [poll timing](MEASUREMENTS.md#vehicle-poll-timing-measured-and-after-the-spacing-guard-2026-11-28) |
| Curation: contracts, quarantine, duplicate-delivery flags | | running in production | Pipeline health rows for every minute 23-30 Nov | 2026-11-30 | [LINEAGE](LINEAGE.md), [INCIDENTS](INCIDENTS.md#duplicate-deliveries) |
| Release 1 metrics and public gold Parquet (reliability, pipeline health, dimensions) | | running in production | Signed off 26 Nov (`make acceptance`: 11 PASS, 1 MANUAL of 12 criteria) | 2026-11-27 | [DEPLOY](DEPLOY.md#release-sign-offs) |
| Streamlit app, Release 1 pages | `app:Home`, `app:1_Live_map`, `app:2_Line_explorer`, `app:3_Pipeline_health`, `app:4_About` | running in production | Hosted at the Streamlit Community Cloud address in the README | 2026-11-26 | [DEPLOY](DEPLOY.md#release-sign-offs) |
| Release 2 metrics: reconstructed arrivals, accuracy, headway adherence, expected travel time, countdown, closed-day facts, immutable history | | running in production | Signed off 29 Nov (B1-B12 PASS). The capture-SLO test that failed every run from 29 Nov 21:23Z is fixed and deployed (`8a905a0`, image `bd75546`, live 30 Nov 20:35Z): the six scheduled runs since (30 Nov 21:20Z to 1 Dec 02:20Z) have `tests_failed` 0 and take 318-463 s, with the Release 3 tests (740) in them | 2026-11-30 | [Release 2 sign-off](DEPLOY.md#release-2-sign-off-record-29-nov), [MEASUREMENTS](MEASUREMENTS.md#transform-duration-29-30-nov-host-speed-and-a-window-that-was-filling-2026-11-30) |
| Reconstructed arrivals against MBTA LAMP (a cross-check, not ground truth) | | validated over service dates 22-26 Nov 2026 | 97.9 % of 165,684 rows matched to a LAMP row; accuracy is a separate figure ([VALIDATION](VALIDATION.md#results-after-the-correction)) | 2026-11-26 | [VALIDATION](VALIDATION.md) |
| Service level objectives (daily and 7/30-day) | | running in production | Capture completeness, gold freshness, transform success, arrival coverage | 2026-11-30 | [SLO](SLO.md), [SLO report](SLO_REPORT.md) |
| Data invariant tests and alarms (17 alarm definitions in the repository; **14 alarms in the account on 30 Nov, all in OK**; the other three belong to the release model, the GitHub training job and the API, which was deployed on 1 Dec after that count) | | running in production | Invariants found two bugs on production data; the live-failure drills of 29 Nov are recorded | 2026-11-29 | [DATA_QUALITY](DATA_QUALITY.md#bugs-these-tests-found-on-production-data), [RUNBOOK](RUNBOOK.md#live-drills) |
| Streamlit app, Release 2 and 3 pages | `app:5_Accuracy` | built and tested locally | The hosted app's version was not checked after Release 2 | 2026-11-30 | [DEPLOY](DEPLOY.md#release-2-sign-off-record-29-nov) |
| Metric API, pipeline and reliability routes | `api:/v1/lines`, `api:/v1/lines/{line}/reliability`, `api:/v1/lines/{line}/accuracy`, `api:/v1/lines/{line}/headways`, `api:/v1/lines/{line}/countdown`, `api:/v1/slo`, `api:/v1/metrics`, `api:/v1/meta`, `api:/v1/pipeline/health`, `api:/v1/pipeline/checks` | deployed | Load test over a copy of production gold, 30 Nov (10 and 30 requests/s: no error, p99 under 100 ms); every endpoint under a bad export or request answers its documented status, never a 500; the image smoke found and fixed a 500 on every request (INCIDENTS, 30 Nov). Deployed 2026-12-01 (`enable_r4` on); post-deploy `scripts/smoke_api.sh --allow-not-available`: 38 passed, 0 failed | 2026-12-01 | [API](API.md), [load test](MEASUREMENTS.md#api-load-and-cold-start-local-30-nov-2026), [launch checklist](DEPLOY.md#r4-launch-checklist-api-site-smoke-checks-rollback) |
| Public site: home, pipeline health, methodology, data contracts, about | `web:/`, `web:/pipeline`, `web:/how-we-measure`, `web:/data`, `web:/about` | deployed | Deployed to Vercel (Node 26.x); the 1 Dec review fixes are not deployed yet. Browser checks at 375 and 1440 px with axe run as their own CI job against the frozen real-gold snapshot (27 Nov export) and its labelled synthetic states; Lighthouse on 27 Nov. Live review 1 Dec: [SITE_REVIEW](SITE_REVIEW_2026-12-01.md) | 2026-11-30 | [web README](../web/README.md), [DEPLOY](DEPLOY.md#public-site-on-vercel-not-executed) |
| Segment health, Marey chart, trip-time budget, headway spacing by hour, service disruptions, capture heartbeat (Release 4) | `web:/lines/[line]`, `web:/lines/[line]/budget`, `api:/v1/lines/{line}/segments`, `api:/v1/lines/{line}/marey`, `api:/v1/lines/{line}/trip-time`, `api:/v1/lines/{line}/trip-time-budget`, `api:/v1/lines/{line}/spacing-by-hour`, `api:/v1/lines/{line}/disruptions`, `api:/v1/pipeline/heartbeat` | built and tested locally | Release 4 is off in production; the models cost +14.7 s per transform run on a laptop | 2026-11-30 | [MEASUREMENTS](MEASUREMENTS.md#release-4-phase-45-tables-cost-of-the-four-new-models) |
| Slow zones | `web:/slow-zones`, `api:/v1/slow-zones` | built and tested locally | The official snapshot is captured by hand and has not been captured yet | 2026-11-30 | [RUNBOOK](RUNBOOK.md#capturing-the-official-slow-zone-snapshot-by-hand) |
| Elevator and escalator outages | `web:/accessibility`, `api:/v1/accessibility` | built and tested locally | Release 4 table; off in production | 2026-11-30 | [RUNBOOK](RUNBOOK.md#elevator-and-escalator-outages) |
| Gold release model: validated releases behind a pointer, gate, rollback (ADR-027) | | tested on production data | Rehearsed 30 Nov on a read-only copy of production under `docker --memory=3008m`: gate passed 5 of 5 runs, +1.5-2.0 s. On the `atomic-publish` branch, not merged or deployed | 2026-11-30 | [DEPLOY](DEPLOY.md#switching-to-gold-releases-adr-027), [ADR-027](ARCHITECTURE_DECISIONS.md#adr-027-gold-is-published-as-validated-immutable-releases-behind-a-pointer) |

## Experimental

Not part of what the project claims to have shown. The Release 3 rows are **switched on in production
since 2026-11-30 and not validated**; the others are built and tested and not deployed. None of it is
needed by the rows above. The site and API pages that show them are not deployed.

| Capability | Surfaces | Level | Detail | Last verified | Evidence |
| --- | --- | --- | --- | --- | --- |
| Next-hour delay forecast and its training gate | `web:/forecast`, `app:6_Forecast`, `api:/v1/forecast/{line}` | running in production | Release 3 since 30 Nov: `agg_forecast_next_hour` (930 rows) and `agg_forecast_gate_status` are in public gold, **baselines only**: no line has passed the gate and no model exists. Qualifying days counted by the job on 1 Dec UTC: 7 for most lines, 6 for Green-D, 4 for Red; the 21st day is 12-13 Dec at the earliest and the first weekly gate evaluation Mon 14 Dec (five lines, with the 22 Nov backfill) or Mon 21 Dec ([DEPLOY](DEPLOY.md#forecast-gate-when-it-can-open-and-the-22-nov-backfill)) | 2026-11-30 | [DEPLOY](DEPLOY.md#forecast-gate-when-it-can-open-and-the-22-nov-backfill), [ADR-019](ARCHITECTURE_DECISIONS.md#adr-019-forecasting-design-target-horizons-leakage-rule-gate-baselines) |
| Weekly forecast training (Lambda) | | deployed | Release 3 since 30 Nov: `headway-train`, its Monday 06:00 UTC schedule and `headway-train-errors` (OK) exist; **it has never run**. It holds about 1.8 million examples, production grows by about 101,000 a day, so the Monday 14 Dec run (about 2.0 million) would fail: training has to move to GitHub Actions before then | 2026-11-30 | [DEPLOY](DEPLOY.md#forecast-gate-when-it-can-open-and-the-22-nov-backfill), [TRAINING_GITHUB_ACTIONS](TRAINING_GITHUB_ACTIONS.md) |
| Weekly forecast training on GitHub Actions (the Lambda cannot hold a 56-day window) | | built and tested locally | Workflow, OIDC role (Terraform validated, plan not run) and run record; the same `_train` and gate as the Lambda. Measured on synthetic data at the real volume (5.05 M examples): fits a 16 GB runner (7.4 GB resident, 77 s), killed on a 7 GB one. Never run on GitHub or AWS | 2026-11-30 | [MEASUREMENTS](MEASUREMENTS.md#training-on-a-github-actions-runner-measured-30-nov), [DEPLOY](DEPLOY.md#training-on-github-actions-r3-nothing-is-deployed-by-the-repositorys-tests) |
| Incident detection | `web:/incidents`, `app:7_Incidents`, `api:/v1/incidents` | running in production | Release 3 since 30 Nov: `agg_incidents` (93 rows on 1 Dec) with the deterministic template summary (no model key exists); the baseline rule is off until 14 days of history exist; not validated | 2026-11-30 | [DEPLOY](DEPLOY.md#release-3-switch-on-record-30-nov), [METRICS](METRICS.md#incidents-release-3) |
| Alert versus reality matching | | running in production | Release 3 since 30 Nov: `agg_alert_matching_daily` is in public gold; the hand check is pending | 2026-11-30 | [MEASUREMENTS](MEASUREMENTS.md#alert-vs-reality-hand-check) |
| Alert classifier (pilot, 50 hand labels) | | built and tested locally | Rule baseline macro-F1 73 %, TF-IDF 63 %, the LLM row not run (no key); nothing depends on it | 2026-11-30 | [ALERT_CLASSIFIER](ALERT_CLASSIFIER.md) |
| Weather comparison | `app:6_Forecast` | running in production | Release 3 since 30 Nov: `agg_weather_comparison` (6 rows) is in public gold; the daily NOAA fetch is the static Lambda with R3 on | 2026-11-30 | [ADR-022](ARCHITECTURE_DECISIONS.md) |
| AI analyst (five read-only tools over gold) | `app:8_AI_analyst`, `mcp:get_line_reliability`, `mcp:compare_lines`, `mcp:get_delay_trends`, `mcp:get_service_alerts`, `mcp:get_pipeline_health` | built and tested locally | Tested with scripted and fake models; the evaluation with a real key has not been run. Without a key the page serves cached examples | 2026-11-30 | [ADR-020](ARCHITECTURE_DECISIONS.md#adr-020-analyst-data-access-through-the-public-gold-tables) |
| LLM incident summaries | | built and tested locally | The incident pipeline runs in production with the deterministic template: no `/headway/openai_api_key` exists, so the model path has never run (`number_check` is `not_run` on all 93 incidents) | 2026-11-30 | [DEPLOY](DEPLOY.md#release-3-switch-off-by-default) |
