# Operations log

Generated 2026-11-30 18:50 UTC by `make ops-log` from `https://headway-public-381232271655.s3.us-east-1.amazonaws.com/public/boston/gold`; gold last exported 2026-11-30T18:27:07Z.
Every figure is read from published data except where a section says it is not; each section states its window. Regenerate it; do not edit it by hand. Definitions: [SLO](SLO.md).

## Capture completeness

Window: service days 2026-11-22 to 2026-11-30 (a service day runs 03:00 to 03:00 local; the last day is partial). A minute counts when poll 0 of all three feeds was captured. Source: `agg_slo_daily`.

| Service day | Good / total minutes | Completeness | Target met |
| --- | --- | --- | --- |
| 2026-11-22 | 924 / 925 | 99.89 % | yes |
| 2026-11-23 | 1440 / 1440 | 100.00 % | yes |
| 2026-11-24 | 1440 / 1440 | 100.00 % | yes |
| 2026-11-25 | 1440 / 1440 | 100.00 % | yes |
| 2026-11-26 | 1440 / 1440 | 100.00 % | yes |
| 2026-11-27 | 1440 / 1440 | 100.00 % | yes |
| 2026-11-28 | 1440 / 1440 | 100.00 % | yes |
| 2026-11-29 | 1425 / 1440 | 98.96 % | **no** |
| 2026-11-30 | 591 / 591 | 100.00 % | yes |

Whole window: 11580 / 11596 (99.86 %).

## Failed ingest minutes and recovery

Window: 2026-11-23 00:00Z to 2026-11-30 18:09Z (11,170 minute slots, both ends included). A minute fails when a feed's poll 0 was not `ok` or the run left no row. Recovery is the first clean minute after the episode. The table keeps 30 days and starts one day after capture began (22 Nov), so a failure on 22 Nov shows only in the capture table above. Source: `agg_pipeline_health`.

| First failed minute | Last failed minute | Minutes | What | First clean minute | Note |
| --- | --- | --- | --- | --- | --- |
| 2026-11-29 16:48Z | 2026-11-29 17:02Z | 15 | feed not ok | 2026-11-29 17:03Z | DRILL feed_down (deliberate, 15 minutes): [INCIDENTS](INCIDENTS.md#live-drills) |

## Gold freshness

Window: service days 2026-11-24 to 2026-11-30. An hour counts when the newest exported gold was at most 90 minutes old at its start (measured from the transform run records, so it begins when they do). Source: `agg_slo_daily`.

| Service day | Fresh / total hours | Share |
| --- | --- | --- |
| 2026-11-24 | 15 / 15 | 100.00 % |
| 2026-11-25 | 24 / 24 | 100.00 % |
| 2026-11-26 | 24 / 24 | 100.00 % |
| 2026-11-27 | 24 / 24 | 100.00 % |
| 2026-11-28 | 24 / 24 | 100.00 % |
| 2026-11-29 | 23 / 24 | 95.83 % |
| 2026-11-30 | 10 / 10 | 100.00 % |

At generation (2026-11-30 18:50Z) the newest export was 2026-11-30T18:27:07Z, 24 minutes old. The manifest keeps only its latest export time, so there is no history of this figure beyond the hourly counts above.

## Transform runs

Window: service days 2026-11-24 to 2026-11-30. Published success by hourly slot (`agg_slo_daily`, `transform_success`); the last column is from the run records below.

| Service day | Good / total slots | Share | Failed run records |
| --- | --- | --- | --- |
| 2026-11-24 | 15 / 16 | 93.75 % | 0 of 1 missed slots (the rest left no record) |
| 2026-11-25 | 24 / 24 | 100.00 % | 0 of 0 missed slots |
| 2026-11-26 | 23 / 24 | 95.83 % | 2 of 1 missed slots |
| 2026-11-27 | 24 / 24 | 100.00 % | 0 of 0 missed slots |
| 2026-11-28 | 24 / 24 | 100.00 % | 0 of 0 missed slots |
| 2026-11-29 | 23 / 24 | 95.83 % | 0 of 1 missed slots (the rest left no record) |
| 2026-11-30 | 10 / 10 | 100.00 % | 0 of 0 missed slots |

Run records, **not public**: read-only copy of `state/transform_runs`, 2026-11-24 16:21Z to 2026-11-30 18:20Z, 150 records. A run that times out writes no record, and the records begin on their first day, so the SLO's missed slots can exceed the failed runs listed here; one slot can hold several failed runs.

### Failed runs and recovery

| Started | Task | Duration | Recovered by the run that exported at | Time |
| --- | --- | --- | --- | --- |
| 2026-11-26 18:20Z | scheduled | 432 s | 2026-11-26 19:45Z | 85 min |
| 2026-11-26 19:20Z | scheduled | 341 s | 2026-11-26 19:45Z | 25 min |

Records by status: failed 2, success 92, tests_failed 56. `tests_failed` runs still exported gold.

### Duration by day

Scheduled runs only, by UTC start day; rebuilds and backfills are listed apart. The records carry no image tag: see [MEASUREMENTS](MEASUREMENTS.md) for the version of a given day.

| Day (UTC) | Scheduled runs | p50 | Max | Other tasks |
| --- | --- | --- | --- | --- |
| 2026-11-24 | 8 | 124 s | 135 s |  |
| 2026-11-25 | 23 | 213 s | 265 s |  |
| 2026-11-26 | 27 | 294 s | 453 s |  |
| 2026-11-27 | 24 | 254 s | 401 s |  |
| 2026-11-28 | 24 | 231 s | 310 s |  |
| 2026-11-29 | 23 | 324 s | 365 s | rebuild_facts 158 s, rebuild_history 330 s |
| 2026-11-30 | 19 | 356 s | 392 s |  |

