"""Write docs/OPERATIONS.md: a dated operations log generated from published data.

Usage: python scripts/ops_log.py [--url BASE] [--runs DIR] [--out docs/OPERATIONS.md]

Reads, from BASE (default HEADWAY_DATA_URL, else the public bucket; no credentials):
  gold/agg_slo_daily.parquet          capture completeness and gold freshness by service day
  gold/agg_pipeline_health.parquet    one row per ingest minute: failed minutes and recovery
  gold/manifest.json                  when gold was last exported
Transform runs are not published. ``--runs DIR`` takes a read-only copy of the run records
(``state/transform_runs/dt=*/rows.parquet`` in the raw bucket, 35 days kept); the log says so
and draws failed runs, recovery and duration only from it. Without it those sections say they
could not be drawn. Every section states the window it covers.
"""

import argparse
import io
import json
import os
import statistics
import sys
import urllib.error
import urllib.request
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

DEFAULT_URL = "https://headway-public-381232271655.s3.us-east-1.amazonaws.com/public/boston"
Row = dict[str, Any]

# Episodes the log should name rather than leave to be read as an outage: (start prefix, note).
KNOWN_EVENTS = (
    (
        "2026-11-29T16:4",
        "DRILL feed_down (deliberate, 15 minutes): [INCIDENTS](INCIDENTS.md#live-drills)",
    ),
)
SLOT_NOTE = (
    "A run that times out writes no record, and the records begin on their first day, so the "
    "SLO's missed slots can exceed the failed runs listed here; one slot can hold several "
    "failed runs."
)


# ---------------------------------------------------------------------------------- loading


def base_url(value: str | None = None) -> str:
    url = value or os.environ.get("HEADWAY_DATA_URL") or DEFAULT_URL
    if not url.startswith(("https://", "file://")):
        raise SystemExit("the data URL must start with https:// (or file:// for a local export)")
    return url.rstrip("/")


def fetch(url: str) -> bytes | None:
    """The object's bytes, or None when it does not exist (HTTP 403/404 or a missing file)."""
    try:
        with urllib.request.urlopen(url, timeout=60) as resp:  # noqa: S310
            return bytes(resp.read())
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 404):
            return None
        raise
    except (FileNotFoundError, urllib.error.URLError) as exc:
        if isinstance(exc, FileNotFoundError) or isinstance(
            getattr(exc, "reason", None), FileNotFoundError
        ):
            return None
        raise


def gold_root(base: str) -> str:
    """The current gold release (gold/current.json, ADR-027), else ``<base>/gold``."""
    body = fetch(f"{base}/gold/current.json")
    return f"{base}/gold/{json.loads(body)['prefix']}" if body else f"{base}/gold"


def load_table(root: str, name: str) -> list[Row] | None:
    body = fetch(f"{root}/{name}.parquet")
    return None if body is None else pq.read_table(io.BytesIO(body)).to_pylist()


def load_runs(directory: Path | None) -> list[Row] | None:
    if directory is None:
        return None
    rows: list[Row] = []
    for path in sorted(directory.glob("dt=*/rows.parquet")):
        rows.extend(pq.read_table(path).to_pylist())
    return rows


# ---------------------------------------------------------------------------------- analysis


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


def _stamp(value: datetime) -> str:
    return f"{_utc(value):%Y-%m-%d %H:%M}Z"


def ingest_episodes(health: Iterable[Row]) -> tuple[list[Row], datetime, datetime, int]:
    """Runs of consecutive minutes where a feed was not ``ok`` or no run row exists.

    Returns (episodes, first minute, last minute, minutes in the window). ``recovered`` is the
    first clean minute after the episode, ``minutes`` its length.
    """
    by_minute: dict[datetime, bool] = {}
    for r in health:
        minute = _utc(r["scheduled_at"]).replace(second=0, microsecond=0)
        ok = all(
            r.get(f"{feed}_status") == "ok"
            for feed in ("trip_updates", "vehicle_positions", "alerts")
        )
        by_minute[minute] = by_minute.get(minute, True) and ok
    first, last = min(by_minute), max(by_minute)
    total = int((last - first).total_seconds() // 60) + 1
    episodes: list[Row] = []
    current: Row | None = None
    minute = first
    while minute <= last:
        bad = by_minute.get(minute) is not True
        if bad and current is None:
            current = {"start": minute, "end": minute, "minutes": 1, "kind": []}
        elif bad and current is not None:
            current["end"], current["minutes"] = minute, current["minutes"] + 1
        if bad and current is not None:
            kind = "no run row" if minute not in by_minute else "feed not ok"
            if kind not in current["kind"]:
                current["kind"].append(kind)
        if not bad and current is not None:
            current["recovered"] = minute
            episodes.append(current)
            current = None
        minute += timedelta(minutes=1)
    if current is not None:
        current["recovered"] = None
        episodes.append(current)
    return episodes, first, last, total


def _is_exporting(status: str) -> bool:
    return status in ("success", "tests_failed")


def _failed_by_service_day(runs: list[Row]) -> dict[str, int]:
    """Failed run records per service day (03:00 to 03:00 local, America/New_York)."""
    from zoneinfo import ZoneInfo

    out: dict[str, int] = {}
    for r in runs:
        if r["status"] != "failed":
            continue
        local = _utc(r["started_at"]).astimezone(ZoneInfo("America/New_York"))
        day = (local - timedelta(hours=3)).date().isoformat()
        out[day] = out.get(day, 0) + 1
    return out


def transform_failures(runs: list[Row]) -> list[Row]:
    """Failed runs (no export), each with the next run that exported: the recovery."""
    ordered = sorted(runs, key=lambda r: r["started_at"])
    out = []
    for i, r in enumerate(ordered):
        if r["status"] != "failed":
            continue
        nxt = next((x for x in ordered[i + 1 :] if _is_exporting(x["status"])), None)
        out.append({"run": r, "recovered": nxt})
    return out


def duration_by_day(runs: list[Row]) -> list[Row]:
    """p50, max and count of scheduled runs' duration by UTC start day; other tasks apart."""
    days: dict[Any, list[float]] = {}
    others: dict[Any, list[str]] = {}
    for r in runs:
        day = _utc(r["started_at"]).date()
        if r["task"] == "scheduled" and r.get("duration_ms") is not None:
            days.setdefault(day, []).append(r["duration_ms"] / 1000)
        elif r["task"] != "scheduled":
            others.setdefault(day, []).append(f"{r['task']} {r['duration_ms'] / 1000:.0f} s")
    return [
        {
            "day": d,
            "n": len(v),
            "p50": statistics.median(v),
            "max": max(v),
            "others": ", ".join(others.get(d, [])),
        }
        for d, v in sorted(days.items())
    ]


# ---------------------------------------------------------------------------------- rendering


def _pct(good: float, total: float) -> str:
    return f"{100 * good / total:.2f} %" if total else "n/a"


def _slo_rows(daily: list[Row], name: str) -> list[Row]:
    return sorted((r for r in daily if r["slo_name"] == name), key=lambda r: r["service_date"])


def _window(rows: list[Row]) -> str:
    return f"{rows[0]['service_date']} to {rows[-1]['service_date']}" if rows else "no data"


def _event(start: datetime) -> str:
    text = f"{_utc(start):%Y-%m-%dT%H:%M}"
    return next((note for prefix, note in KNOWN_EVENTS if text.startswith(prefix)), "")


def render_log(
    daily: list[Row] | None,
    health: list[Row] | None,
    runs: list[Row] | None,
    source: str,
    generated_at: datetime,
    exported_at: str | None,
) -> str:
    out = [
        "# Operations log",
        "",
        f"Generated {generated_at:%Y-%m-%d %H:%M} UTC by `make ops-log` from `{source}/gold`"
        + (f"; gold last exported {exported_at}." if exported_at else "."),
        "Every figure is read from published data except where a section says it is not; each "
        "section states its window. Regenerate it; do not edit it by hand. "
        "Definitions: [SLO](SLO.md).",
        "",
    ]
    out += _capture_section(daily)
    out += _ingest_section(health)
    out += _freshness_section(daily, exported_at, generated_at)
    out += _transform_section(daily, runs)
    return "\n".join(out) + "\n"


def _capture_section(daily: list[Row] | None) -> list[str]:
    rows = _slo_rows(daily or [], "capture_completeness")
    out = ["## Capture completeness", ""]
    if not rows:
        return [*out, "No `agg_slo_daily` published at this source.", ""]
    out += [
        f"Window: service days {_window(rows)} (a service day runs 03:00 to 03:00 local; the last "
        "day is partial). A minute counts when poll 0 of all three feeds was captured. "
        "Source: `agg_slo_daily`.",
        "",
        "| Service day | Good / total minutes | Completeness | Target met |",
        "| --- | --- | --- | --- |",
    ]
    for r in rows:
        out.append(
            f"| {r['service_date']} | {int(r['good_events'])} / {int(r['total_events'])} "
            f"| {_pct(r['good_events'], r['total_events'])} | {'yes' if r['met'] else '**no**'} |"
        )
    good, total = sum(r["good_events"] for r in rows), sum(r["total_events"] for r in rows)
    out += ["", f"Whole window: {int(good)} / {int(total)} ({_pct(good, total)}).", ""]
    return out


def _ingest_section(health: list[Row] | None) -> list[str]:
    out = ["## Failed ingest minutes and recovery", ""]
    if not health:
        return [*out, "No `agg_pipeline_health` published at this source.", ""]
    episodes, first, last, total = ingest_episodes(health)
    out += [
        f"Window: {_stamp(first)} to {_stamp(last)} ({total:,} minute slots, both ends included). "
        "A minute fails when a feed's poll 0 was not `ok` or the run left no row. Recovery is the "
        "first clean minute after the episode. The table keeps 30 days and starts one day after "
        "capture began (22 Nov), so a failure on 22 Nov shows only in the capture table above. "
        "Source: `agg_pipeline_health`.",
        "",
    ]
    if not episodes:
        return [*out, "No failed minute in the window.", ""]
    out += [
        "| First failed minute | Last failed minute | Minutes | What | First clean minute | Note |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for e in episodes:
        rec = _stamp(e["recovered"]) if e["recovered"] else "not yet"
        out.append(
            f"| {_stamp(e['start'])} | {_stamp(e['end'])} | {e['minutes']} "
            f"| {', '.join(e['kind'])} | {rec} | {_event(e['start'])} |"
        )
    return [*out, ""]


def _freshness_section(
    daily: list[Row] | None, exported_at: str | None, generated_at: datetime
) -> list[str]:
    rows = _slo_rows(daily or [], "gold_freshness")
    out = ["## Gold freshness", ""]
    if not rows:
        return [*out, "No gold-freshness rows published at this source.", ""]
    out += [
        f"Window: service days {_window(rows)}. An hour counts when the newest exported gold was "
        "at "
        "most 90 minutes old at its start (measured from the transform run records, so it begins "
        "when they do). Source: `agg_slo_daily`.",
        "",
        "| Service day | Fresh / total hours | Share |",
        "| --- | --- | --- |",
    ]
    for r in rows:
        out.append(
            f"| {r['service_date']} | {int(r['good_events'])} / {int(r['total_events'])} "
            f"| {_pct(r['good_events'], r['total_events'])} |"
        )
    if exported_at:
        age = _utc(generated_at) - _utc(datetime.fromisoformat(exported_at.replace("Z", "+00:00")))
        out += [
            "",
            f"At generation ({_stamp(generated_at)}) the newest export was {exported_at}, "
            f"{age.total_seconds() / 60:.0f} minutes old. The manifest keeps only its latest "
            "export time, so there is no history of this figure beyond the hourly counts above.",
        ]
    return [*out, ""]


def _transform_section(daily: list[Row] | None, runs: list[Row] | None) -> list[str]:
    out = ["## Transform runs", ""]
    slots = _slo_rows(daily or [], "transform_success")
    if slots:
        failed_by_day = _failed_by_service_day(runs or [])
        out += [
            f"Window: service days {_window(slots)}. Published success by hourly slot "
            "(`agg_slo_daily`, `transform_success`)"
            + ("; the last column is from the run records below." if runs else "."),
            "",
            "| Service day | Good / total slots | Share |"
            + (" Failed run records |" if runs else ""),
            "| --- | --- | --- |" + (" --- |" if runs else ""),
        ]
        for r in slots:
            missed = int(r["total_events"] - r["good_events"])
            line = (
                f"| {r['service_date']} | {int(r['good_events'])} / {int(r['total_events'])} "
                f"| {_pct(r['good_events'], r['total_events'])} |"
            )
            if runs:
                recorded = failed_by_day.get(str(r["service_date"]), 0)
                note = " (the rest left no record)" if missed > recorded else ""
                line += f" {recorded} of {missed} missed slots{note} |"
            out.append(line)
        out.append("")
    if not runs:
        return [
            *out,
            "Failed runs, recovery times and durations are not in published data (the run records "
            "are private state). Run `make ops-log RUNS=<copy of state/transform_runs>` to draw "
            "them.",
            "",
        ]
    started = sorted(_utc(r["started_at"]) for r in runs)
    out += [
        f"Run records, **not public**: read-only copy of `state/transform_runs`, "
        f"{_stamp(started[0])} to {_stamp(started[-1])}, {len(runs)} records. {SLOT_NOTE}",
        "",
        "### Failed runs and recovery",
        "",
    ]
    failures = transform_failures(runs)
    if failures:
        out += [
            "| Started | Task | Duration | Recovered by the run that exported at | Time |",
            "| --- | --- | --- | --- | --- |",
        ]
        for f in failures:
            r, nxt = f["run"], f["recovered"]
            when = _utc(nxt["finished_at"]) if nxt else None
            took = (
                f"{(when - _utc(r['started_at'])).total_seconds() / 60:.0f} min" if when else "n/a"
            )
            out.append(
                f"| {_stamp(r['started_at'])} | {r['task']} "
                f"| {(r['duration_ms'] or 0) / 1000:.0f} s "
                f"| {_stamp(when) if when else 'not yet'} | {took} |"
            )
    else:
        out.append("No run record has status `failed`.")
    by_status: dict[str, int] = {}
    for r in runs:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    out += [
        "",
        "Records by status: "
        + ", ".join(f"{k} {v}" for k, v in sorted(by_status.items()))
        + ". `tests_failed` runs still exported gold.",
        "",
        "### Duration by day",
        "",
        "Scheduled runs only, by UTC start day; rebuilds and backfills are listed apart. The "
        "records carry no image tag: see [MEASUREMENTS](MEASUREMENTS.md) for the version of a "
        "given day.",
        "",
        "| Day (UTC) | Scheduled runs | p50 | Max | Other tasks |",
        "| --- | --- | --- | --- | --- |",
    ]
    for d in duration_by_day(runs):
        out.append(
            f"| {d['day']} | {d['n']} | {d['p50']:.0f} s | {d['max']:.0f} s | {d['others']} |"
        )
    return [*out, ""]


# ---------------------------------------------------------------------------------- main


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default=None)
    ap.add_argument("--runs", type=Path, default=None, help="copy of state/transform_runs")
    ap.add_argument("--out", type=Path, default=Path("docs/OPERATIONS.md"))
    args = ap.parse_args(argv)
    base = base_url(args.url)
    root = gold_root(base)
    manifest = fetch(f"{root}/manifest.json")
    exported = json.loads(manifest).get("exported_at") if manifest else None
    text = render_log(
        load_table(root, "agg_slo_daily"),
        load_table(root, "agg_pipeline_health"),
        load_runs(args.runs),
        base,
        datetime.now(UTC),
        exported,
    )
    args.out.write_text(text)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
