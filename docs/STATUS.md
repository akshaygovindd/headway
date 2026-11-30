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

Production today: ingest, curate and the transform run with Release 2 on and Releases 3 and 4 off
(the `headway-transform` environment read on 30 Nov: `HEADWAY_ENABLE_R2=true`, `R3=false`, `R4=false`).
Neither the metric API nor the site is deployed, so "running in production" for a data capability
means the gold Parquet in the public bucket, not a web page.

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
| Release 2 metrics: reconstructed arrivals, accuracy, headway adherence, expected travel time, countdown, closed-day facts, immutable history | | running in production | Signed off 29 Nov (B1-B12 PASS). Scheduled runs 219-383 s on 29-30 Nov; one dbt test (`capture_slo_matches_manifests`) failing on every run since 29 Nov 21:23 UTC, fix in the repository and not deployed | 2026-11-30 | [Release 2 sign-off](DEPLOY.md#release-2-sign-off-record-29-nov), [MEASUREMENTS](MEASUREMENTS.md#transform-duration-29-30-nov-host-speed-and-a-window-that-was-filling-2026-11-30) |
| Reconstructed arrivals against MBTA LAMP (a cross-check, not ground truth) | | validated over service dates 22-26 Nov 2026 | 97.9 % of 165,684 rows matched to a LAMP row; accuracy is a separate figure ([VALIDATION](VALIDATION.md#results-after-the-correction)) | 2026-11-26 | [VALIDATION](VALIDATION.md) |
| Service level objectives (daily and 7/30-day) | | running in production | Capture completeness, gold freshness, transform success, arrival coverage | 2026-11-30 | [SLO](SLO.md), [SLO report](SLO_REPORT.md) |
| Data invariant tests and alarms (15 alarm definitions in the repository; 13 alarms in the account on 30 Nov, the others belong to training and to the release model, which are not deployed) | | running in production | Invariants found two bugs on production data; the live-failure drills of 29 Nov are recorded | 2026-11-29 | [DATA_QUALITY](DATA_QUALITY.md#bugs-these-tests-found-on-production-data), [RUNBOOK](RUNBOOK.md#live-drills) |
| Streamlit app, Release 2 and 3 pages | `app:5_Accuracy` | built and tested locally | The hosted app's version was not checked after Release 2 | 2026-11-30 | [DEPLOY](DEPLOY.md#release-2-sign-off-record-29-nov) |
| Metric API, pipeline and reliability routes | `api:/v1/lines`, `api:/v1/lines/{line}/reliability`, `api:/v1/lines/{line}/accuracy`, `api:/v1/lines/{line}/headways`, `api:/v1/lines/{line}/countdown`, `api:/v1/slo`, `api:/v1/metrics`, `api:/v1/meta`, `api:/v1/pipeline/health`, `api:/v1/pipeline/checks` | built and tested locally | Load test over a copy of production gold, 30 Nov (10 and 30 requests/s: no error, p99 under 100 ms); every endpoint under a bad export or request answers its documented status, never a 500; the image smoke found and fixed a 500 on every request (INCIDENTS, 30 Nov). Not deployed (`enable_r4` is off); `scripts/smoke_api.sh` is the post-deploy check | 2026-11-30 | [API](API.md), [load test](MEASUREMENTS.md#api-load-and-cold-start-local-30-nov-2026), [launch checklist](DEPLOY.md#r4-launch-checklist-api-site-smoke-checks-rollback) |
| Public site: home, pipeline health, methodology, data contracts, about | `web:/`, `web:/pipeline`, `web:/how-we-measure`, `web:/data`, `web:/about` | built and tested locally | Browser checks at 375 and 1440 px with axe run as their own CI job against the frozen real-gold snapshot (27 Nov export) and its labelled synthetic states; Lighthouse on 27 Nov. Not deployed to Vercel | 2026-11-30 | [web README](../web/README.md), [DEPLOY](DEPLOY.md#public-site-on-vercel-not-executed) |
| Segment health, Marey chart, trip-time budget, headway spacing by hour, service disruptions, capture heartbeat (Release 4) | `web:/lines/[line]`, `web:/lines/[line]/budget`, `api:/v1/lines/{line}/segments`, `api:/v1/lines/{line}/marey`, `api:/v1/lines/{line}/trip-time`, `api:/v1/lines/{line}/trip-time-budget`, `api:/v1/lines/{line}/spacing-by-hour`, `api:/v1/lines/{line}/disruptions`, `api:/v1/pipeline/heartbeat` | built and tested locally | Release 4 is off in production; the models cost +14.7 s per transform run on a laptop | 2026-11-30 | [MEASUREMENTS](MEASUREMENTS.md#release-4-phase-45-tables-cost-of-the-four-new-models) |
| Slow zones | `web:/slow-zones`, `api:/v1/slow-zones` | built and tested locally | The official snapshot is captured by hand and has not been captured yet | 2026-11-30 | [RUNBOOK](RUNBOOK.md#capturing-the-official-slow-zone-snapshot-by-hand) |
| Elevator and escalator outages | `web:/accessibility`, `api:/v1/accessibility` | built and tested locally | Release 4 table; off in production | 2026-11-30 | [RUNBOOK](RUNBOOK.md#elevator-and-escalator-outages) |
| Gold release model: validated releases behind a pointer, gate, rollback (ADR-027) | | tested on production data | Rehearsed 30 Nov on a read-only copy of production under `docker --memory=3008m`: gate passed 5 of 5 runs, +1.5-2.0 s. On the `atomic-publish` branch, not merged or deployed | 2026-11-30 | [DEPLOY](DEPLOY.md#switching-to-gold-releases-adr-027), [ADR-027](ARCHITECTURE_DECISIONS.md#adr-027-gold-is-published-as-validated-immutable-releases-behind-a-pointer) |

## Experimental

Built and tested, but not switched on in production, and not part of what the project claims to
have shown. None of it is needed by the rows above.

| Capability | Surfaces | Level | Detail | Last verified | Evidence |
| --- | --- | --- | --- | --- | --- |
| Next-hour delay forecast and its training gate | `web:/forecast`, `app:6_Forecast`, `api:/v1/forecast/{line}` | built and tested locally | Release 3 is off. A line trains only after the gate (see METRICS); no line has passed it. Training memory was proven under the 3,008 MB cap on 28-29 Nov | 2026-11-30 | [ADR-019](ARCHITECTURE_DECISIONS.md#adr-019-forecasting-design-target-horizons-leakage-rule-gate-baselines), [MEASUREMENTS](MEASUREMENTS.md#training-memory-under-the-3008-mb-account-cap-2026-11-28) |
| Weekly forecast training on GitHub Actions (the Lambda cannot hold a 56-day window) | | built and tested locally | Workflow, OIDC role (Terraform validated, plan not run) and run record; the same `_train` and gate as the Lambda. Measured on synthetic data at the real volume (5.05 M examples): fits a 16 GB runner (7.4 GB resident, 77 s), killed on a 7 GB one. Never run on GitHub or AWS | 2026-11-30 | [MEASUREMENTS](MEASUREMENTS.md#training-on-a-github-actions-runner-measured-30-nov), [DEPLOY](DEPLOY.md#training-on-github-actions-r3-nothing-is-deployed-by-the-repositorys-tests) |
| Incident detection | `web:/incidents`, `app:7_Incidents`, `api:/v1/incidents` | built and tested locally | Release 3 is off | 2026-11-30 | [DEPLOY](DEPLOY.md#release-3-switch-off-by-default) |
| Alert versus reality matching | | built and tested locally | The hand check is pending | 2026-11-30 | [MEASUREMENTS](MEASUREMENTS.md#alert-vs-reality-hand-check) |
| Alert classifier (pilot, 50 hand labels) | | built and tested locally | Rule baseline macro-F1 73 %, TF-IDF 63 %, the LLM row not run (no key); nothing depends on it | 2026-11-30 | [ALERT_CLASSIFIER](ALERT_CLASSIFIER.md) |
| Weather comparison | `app:6_Forecast` | built and tested locally | The NOAA fetch runs only with Release 3 on | 2026-11-30 | [ADR-022](ARCHITECTURE_DECISIONS.md) |
| AI analyst (five read-only tools over gold) | `app:8_AI_analyst`, `mcp:get_line_reliability`, `mcp:compare_lines`, `mcp:get_delay_trends`, `mcp:get_service_alerts`, `mcp:get_pipeline_health` | built and tested locally | Tested with scripted and fake models; the evaluation with a real key has not been run. Without a key the page serves cached examples | 2026-11-30 | [ADR-020](ARCHITECTURE_DECISIONS.md#adr-020-analyst-data-access-through-the-public-gold-tables) |
| LLM incident summaries | | built and tested locally | Needs Release 3 and an API key; without one a deterministic template is used | 2026-11-30 | [DEPLOY](DEPLOY.md#release-3-switch-off-by-default) |
