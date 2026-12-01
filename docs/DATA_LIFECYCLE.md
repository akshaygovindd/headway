# Data lifecycle

How long each layer is kept, what may change after the fact and what may not, how late data and
backfills are handled, and when a version bump needs a rehearsal. Locations and schemas are in the
[data dictionary](DATA_DICTIONARY.md); definitions and versions in [METRIC_CONTRACTS](METRIC_CONTRACTS.md).
`tests/unit/test_data_lifecycle.py` pins the numbers below to the code and the Terraform.

## Retention per layer

| Layer | Kept | Mechanism | Who may delete |
| --- | --- | --- | --- |
| Raw captures and manifests (`raw/`, `manifests/`) | **indefinitely**; objects over 128 KB under `raw/` move to STANDARD_IA after 30 days | one lifecycle rule on the raw bucket (a storage-class transition, no expiry) | nothing: the ingest role can only create objects, and no role has delete permission under `raw/` or `manifests/` |
| Curated (`curated/`) | indefinitely; it is a **rebuildable cache of raw** | none | the curate role replaces part files with a compacted file once the row counts match (`compact_hour`); a replay rebuilds any hour from raw |
| Quarantine (`quarantine/`) | indefinitely | none | the curate role (re-curating an hour rewrites its rows) |
| Closed-day facts (`state/facts/`) | indefinitely, one object per table, version and service date | written once with a conditional create | the transform role can write under `state/` but not delete (only its lock object); the curate role can delete under `state/`, which the code does not use for facts |
| Run state (`state/transform_runs/`, Elementary tables) | objects kept; the **last 35 days are loaded** into each run | `StateTable.retention_days` | as above |
| History (`history/`, public) | indefinitely, one object per table, version and closed service day | written once with `If-None-Match: *`, never rewritten | **nobody**: the transform role has no delete permission under `history/` |
| Gold, current release | the release `gold/current.json` names, and its **5 predecessors** | the pointer chain (`release.KEEP_RELEASES`) | nobody by hand |
| Gold, older releases | tagged `headway-retention=expired` when they leave the window, **deleted 7 days later** | S3 lifecycle rule on that tag only; the transform role can tag, not delete | the lifecycle rule |
| Old-layout gold (`gold/<table>.parquet`, before the release model) | until removed by hand | none | an operator |
| Live snapshot (`live/vehicles_latest.json`) | the latest one: overwritten every minute | ingest | n/a |
| MotherDuck (`headway.main.*`) | the latest gold, replaced each run; `history_<table>` holds every version | `create or replace` | the transform |
| Forecast registry and MLflow (`models/forecast/`, `mlflow/`) | indefinitely; versions are never deleted by the job | none | the training role can delete under `mlflow/` and `models/forecast/`; the job deletes only its lock |
| CloudWatch logs | 14 days | log group retention | the service |

Nothing public is private data: gold, history and the live snapshot are aggregates and positions of
public MBTA feeds. The raw bucket is private.

## Raw is the source of truth, and replay

Every capture is kept as the MBTA sent it and never modified. Curated tables, facts, history and gold
are all derived, so any of them can be rebuilt from raw: `headway replay` rebuilds the curated layer
of a local tree from raw captures and manifests, the curate task `{"task":"backfill_manifests"}`
rebuilds the curated manifests and quarantine tables of production from the raw manifests (idempotent,
read-only on raw), and the transform rebuilds gold from curated on every run. A curated hour is
re-derivable; a closed-day fact or a history object is a **persisted result** of that derivation at one
version, and is only replaced by writing the next version.

## Late-arriving data

- **Before the day closes.** Curation runs every 15 minutes and compaction hourly, so a capture is in
  curated within about 15 to 20 minutes and in gold at the next hourly run (`:20`). Every hourly
  run rebuilds the open days from curated, so a late capture simply appears in the next run. A
  record fetched more than 300 s after its event time is counted by the `late_event_share` quality
  check.
- **A day closes at 06:00 local on the next calendar day** (`history.closes_at`): three hours after
  the 03:00 service-day cutoff, so curation and the transform can catch up. `slo_as_of` (now minus 30
  minutes) keeps the newest, not-yet-curated minutes from counting as missing.
- **After it closes, the day is final.** Its facts and history are written once, by the first run that
  sees it closed and fully inside the lookback window (a day cut by the edge of the window is never
  written). A capture that reaches curated later than that is **not merged** into the closed day: the
  stored day stays as written, its coverage columns say how much it had, and the day can be corrected
  only by a new version ([ADR-015](ARCHITECTURE_DECISIONS.md#adr-015-immutable-history-of-daily-aggregates-versioned-per-metric-family)).
  A day with no rows still gets an empty object, so it is not computed again; a derived table that is
  empty while its input is not is refused rather than persisted (`facts_state.check_day`).

## Closed-day immutability

History objects are created with `If-None-Match: *` and facts the same way: a second write to the same
key fails, so a rerun, an overlapping run or a replayed scheduler delivery cannot change a stored day.
The transform runs under a lock object (`state/<city>/transform.lock`, conditional put, stale after 15
minutes) so two runs do not overlap. A version is part of the key (`metric_version=<N>`), so a
changed definition writes beside the old one: old versions are never edited or deleted, and a reader
asks for the version it expects (the analyst reads history at the current version; a test pins that
to the transform's).

## Backfills and version bumps

| Operation | Task | Writes | Limit | When |
| --- | --- | --- | --- | --- |
| Curated manifests and quarantine from raw manifests | curate `{"task":"backfill_manifests"}` | `curated/.../table=manifests`, `table=quarantine` | one run per call | after a fix to manifest curation (the 28 Nov capture-id fix) |
| Closed-day facts at a new version | transform `{"task":"rebuild_facts","from","to","metric_version"}` | `state/facts/<table>/metric_version=<N>/...` | 14 days per call; stops with `partial: true` when the next day does not fit the time left; the version must be the table's current one | after a change to a fact or to anything it reads |
| History at a new version | transform `{"task":"rebuild_history","from","to","metric_version"}` | `history/table=<t>/metric_version=<N>/...` | 14 days per call (`MAX_REBUILD_DAYS`); the version must be the family's current one | after a change to the definition of an aggregate |
| Forecast examples | transform `{"task":"rebuild_forecast_examples",...}` | `state/forecast_examples/...` | 14 days per call | R3 switch-on, a feature change |

A **version bump** is a change to `METRIC_VERSIONS` or `FACT_VERSIONS`, in the same commit as the
code that changes the definition, the contract and the lineage test
(`tests/unit/test_history_lineage.py`: every family that depends on the arrival facts is at the
arrival version). Deploying it:

1. **Rehearse it first, on a fresh read-only copy of production under Lambda's limits**
   (`scripts/measure_transform.py`, `docker --memory=3008m`, 1.7 CPUs, one DuckDB thread). Run the first
   scheduled run on the new version, the backfill and the next scheduled run as events. **Do not
   deploy** if a day of the backfill, or the first scheduled run, is not clearly inside the Lambda's
   900 s limit (scale the local seconds by about 3.4: a 96 s scheduled run took 327 s on Lambda), or if
   the per-day and the full build of a day differ (`--dump`, then `EXCEPT ALL` both ways). The first
   deploy of facts v3 without this rehearsal ended in three runs at the limit
   ([INCIDENTS](INCIDENTS.md)); with it, the backfill was 4.5 to 6.2 s a day.
2. Deploy the image, then backfill straight away, newest range first, until every closed day of the
   window is covered; a scheduled run that lands first rebuilds the missing days itself and persists
   them.
3. Check that the new version's objects exist for every closed day, that the old version is
   untouched, and that the first scheduled run's duration and memory are inside the budget.

A bump that needs no rebuild (a change to a window table, which has no version) is just a deploy:
the next run recomputes it.

## Release retention (gold)

Each transform run writes `gold/releases/<run_id>/`, validates it, then moves the pointer
(`gold/current.json`): [ADR-027](ARCHITECTURE_DECISIONS.md#adr-027-gold-is-published-as-validated-immutable-releases-behind-a-pointer).
The live release and its five predecessors are never tagged, also after a rollback to an older release
(the tag is cleared again if a release becomes protected). A release that leaves that window is tagged
`headway-retention=expired`; a lifecycle rule expires tagged objects 7 days later. A rejected release
(the gate blocked it in `enforce` mode) is not in the chain: it stays under `releases/` for inspection
and is tagged once newer releases push it out. Rollback is a pointer switch and deletes nothing
([RUNBOOK](RUNBOOK.md#rollback-switch-the-pointer-to-the-previous-release)). The cleanup cannot remove
the live or a rollback release by age, because the tag, not the age, decides.
