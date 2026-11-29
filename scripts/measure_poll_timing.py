"""Measure vehicle poll timing from raw manifests (read-only).

    uv run python scripts/measure_poll_timing.py DIR [--after]

DIR holds synced ``manifests/<city>/dt=*/hour=*/*.json`` files. Reports, per vehicle poll, the
fetch time against the scheduled minute and against the previous distinct observation (a poll
whose payload hash differs from the one before), including the gap across the minute boundary.

``--after`` applies the spacing guard (skip a poll closer than 7.5 s to the previous kept
observation of the same minute) to the measured polls, which shows the cadence the fixed ingest
produces from the same measured start delays and fetch times.
"""

import argparse
import json
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path

from ulid import ULID


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def _dist(label: str, values: list[float]) -> str:
    if not values:
        return f"{label:<34} n=0"
    values = sorted(values)
    p90 = values[min(len(values) - 1, int(0.9 * len(values)))]
    return (
        f"{label:<34} n={len(values):<6} median={statistics.median(values):6.1f}  "
        f"p90={p90:6.1f}  min={values[0]:6.1f}  max={values[-1]:6.1f}"
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--after", action="store_true", help="apply the 7.5 s spacing guard")
    args = ap.parse_args()

    minutes: list[tuple[datetime, datetime, list[dict]]] = []
    for path in sorted(args.root.rglob("*.json")):
        if "duplicates" in path.parts:
            continue
        doc = json.loads(path.read_text())
        entries = [
            e
            for e in doc.get("entries", [])
            if e["feed"] == "vehicle_positions" and e["status"] == "ok"
        ]
        if not entries:
            continue
        entries.sort(key=lambda e: e["poll_index"])
        if args.after:
            kept: list[dict] = []
            for e in entries:
                if (
                    kept
                    and (_ts(e["fetched_at"]) - _ts(kept[-1]["fetched_at"])).total_seconds() < 7.5
                ):
                    continue
                kept.append(e)
            entries = kept
        sched = _ts(entries[0]["scheduled_at"])
        started = ULID.from_str(doc["run_id"]).datetime.astimezone(UTC)
        minutes.append((sched, started, sorted(entries, key=lambda e: e["poll_index"])))
    minutes.sort(key=lambda m: m[0])

    start_delay = [(s - sched).total_seconds() for sched, s, _ in minutes]
    poll0_delay = [(_ts(e[0]["fetched_at"]) - sched).total_seconds() for sched, _, e in minutes]
    per_poll: dict[int, list[float]] = {}
    for sched, _, es in minutes:
        for e in es:
            per_poll.setdefault(e["poll_index"], []).append(
                (_ts(e["fetched_at"]) - sched).total_seconds()
            )
    n_polls = [len(es) for _, _, es in minutes]
    distinct_per_min = [len({e["content_hash"] for e in es}) for _, _, es in minutes]

    print(f"minutes with vehicle captures: {len(minutes)}")
    print(_dist("invocation start - scheduled (s)", start_delay))
    print(_dist("poll-0 vehicle fetch - sched (s)", poll0_delay))
    for k in sorted(per_poll):
        print(_dist(f"poll {k} fetch - scheduled (s)", per_poll[k]))
    # gap from the previous poll of the same minute, and from the previous distinct observation
    gaps: dict[str, list[float]] = {}
    dup_hash = 0
    pairs = 0
    boundary: list[float] = []
    all_obs: list[tuple[datetime, str]] = []
    for _, _, es in minutes:
        prev = None
        for e in es:
            t = _ts(e["fetched_at"])
            all_obs.append((t, e["content_hash"]))
            if prev is not None:
                gaps.setdefault(f"{prev['poll_index']}->{e['poll_index']}", []).append(
                    (t - _ts(prev["fetched_at"])).total_seconds()
                )
                pairs += 1
                dup_hash += prev["content_hash"] == e["content_hash"]
            prev = e
    for name in sorted(gaps):
        print(_dist(f"gap poll {name} (s)", gaps[name]))
    print(f"consecutive in-minute polls with identical payload hash: {dup_hash}/{pairs}")
    prev_hash_t: tuple[datetime, str] | None = None
    distinct_gaps: list[float] = []
    for t, h in sorted(all_obs):
        if prev_hash_t is not None and h != prev_hash_t[1]:
            distinct_gaps.append((t - prev_hash_t[0]).total_seconds())
        if prev_hash_t is None or h != prev_hash_t[1]:
            prev_hash_t = (t, h)
    print(_dist("gap between distinct payloads (s)", distinct_gaps))
    # across the minute boundary: last poll of minute m to poll 0 of m+1
    for (s1, _, e1), (s2, _, e2) in zip(minutes, minutes[1:], strict=False):
        if (s2 - s1).total_seconds() == 60:
            boundary.append((_ts(e2[0]["fetched_at"]) - _ts(e1[-1]["fetched_at"])).total_seconds())
    print(_dist("gap across minute boundary (s)", boundary))
    for n in sorted(set(n_polls)):
        print(f"minutes with {n} vehicle polls: {n_polls.count(n)}")
    print(f"mean vehicle polls per minute: {statistics.mean(n_polls):.2f}")
    print(f"mean distinct payloads per minute: {statistics.mean(distinct_per_min):.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
