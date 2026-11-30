# SLO report

Generated 2026-11-30 18:48 UTC from `https://headway-public-381232271655.s3.us-east-1.amazonaws.com/public/boston/gold`; metrics as of 2026-11-30T18:00:00Z.
Definitions and targets are in [SLO.md](SLO.md).

## Last 7 and 30 days

| Objective | Window | Target | Actual | Result | Error budget used | Days measured |
| --- | --- | --- | --- | --- | --- | --- |
| Capture completeness | last 30d | 99.00% | 99.86% | met | 14% | 9 |
| Capture completeness | last 7d | 99.00% | 99.84% | met | 16% | 7 |
| Gold freshness (at most 90 min old) | last 30d | 99.00% | 99.31% | met | 69% | 7 |
| Gold freshness (at most 90 min old) | last 7d | 99.00% | 99.31% | met | 69% | 7 |
| Transform success | last 30d | 99.00% | 97.95% | **missed** | 205% | 7 |
| Transform success | last 7d | 99.00% | 97.95% | **missed** | 205% | 7 |
| Arrival coverage | last 30d | 80.00% | 77.65% | **missed** | 112% | 9 |
| Arrival coverage | last 7d | 80.00% | 78.45% | **missed** | 108% | 7 |
| Arrival coverage under a service disruption (separate) | last 30d | 80.00% | 16.10% | **missed** | 420% | 2 |
| Arrival coverage under a service disruption (separate) | last 7d | 80.00% | 24.72% | **missed** | 376% | 1 |

## Daily, last 9 service dates

| Service date | Objective | Actual | Result | Good / total |
| --- | --- | --- | --- | --- |
| 2026-11-30 (partial) | Capture completeness | 100.00% | met | 591 / 591 |
| 2026-11-30 (partial) | Gold freshness (at most 90 min old) | 100.00% | met | 10 / 10 |
| 2026-11-30 (partial) | Transform success | 100.00% | met | 10 / 10 |
| 2026-11-30 (partial) | Arrival coverage | 72.46% | **missed** | 14,349 / 19,802 |
| 2026-11-29 | Capture completeness | 98.96% | **missed** | 1,425 / 1,440 |
| 2026-11-29 | Gold freshness (at most 90 min old) | 95.83% | **missed** | 23 / 24 |
| 2026-11-29 | Transform success | 95.83% | **missed** | 23 / 24 |
| 2026-11-29 | Arrival coverage | 80.53% | met | 27,190 / 33,763 |
| 2026-11-28 | Capture completeness | 100.00% | met | 1,440 / 1,440 |
| 2026-11-28 | Gold freshness (at most 90 min old) | 100.00% | met | 24 / 24 |
| 2026-11-28 | Transform success | 100.00% | met | 24 / 24 |
| 2026-11-28 | Arrival coverage | 82.42% | met | 31,486 / 38,201 |
| 2026-11-28 | Arrival coverage under a service disruption (separate) | 24.72% | **missed** | 288 / 1,165 |
| 2026-11-27 | Capture completeness | 100.00% | met | 1,440 / 1,440 |
| 2026-11-27 | Gold freshness (at most 90 min old) | 100.00% | met | 24 / 24 |
| 2026-11-27 | Transform success | 100.00% | met | 24 / 24 |
| 2026-11-27 | Arrival coverage | 76.67% | **missed** | 34,508 / 45,011 |
| 2026-11-26 | Capture completeness | 100.00% | met | 1,440 / 1,440 |
| 2026-11-26 | Gold freshness (at most 90 min old) | 100.00% | met | 24 / 24 |
| 2026-11-26 | Transform success | 95.83% | **missed** | 23 / 24 |
| 2026-11-26 | Arrival coverage | 82.83% | met | 29,591 / 35,726 |
| 2026-11-25 | Capture completeness | 100.00% | met | 1,440 / 1,440 |
| 2026-11-25 | Gold freshness (at most 90 min old) | 100.00% | met | 24 / 24 |
| 2026-11-25 | Transform success | 100.00% | met | 24 / 24 |
| 2026-11-25 | Arrival coverage | 74.85% | **missed** | 37,263 / 49,785 |
| 2026-11-24 | Capture completeness | 100.00% | met | 1,440 / 1,440 |
| 2026-11-24 | Gold freshness (at most 90 min old) | 100.00% | met | 15 / 15 |
| 2026-11-24 | Transform success | 93.75% | **missed** | 15 / 16 |
| 2026-11-24 | Arrival coverage | 78.44% | **missed** | 39,049 / 49,785 |
| 2026-11-23 | Capture completeness | 100.00% | met | 1,440 / 1,440 |
| 2026-11-23 | Arrival coverage | 72.75% | **missed** | 36,221 / 49,785 |
| 2026-11-22 | Capture completeness | 99.89% | met | 924 / 925 |
| 2026-11-22 | Arrival coverage | 78.95% | **missed** | 15,194 / 19,244 |
| 2026-11-22 | Arrival coverage under a service disruption (separate) | 12.87% | **missed** | 401 / 3,115 |

The latest service date is still in progress and counts events up to the last complete half hour. The disrupted-lines row does not count toward the arrival coverage objective.
