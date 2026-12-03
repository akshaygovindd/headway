"""The release gate (ADR-027): checks on a staged gold release before the pointer moves.

Every check returns a :class:`Check`. In ``enforce`` mode any failure keeps the previous release
live; in ``report`` mode the failures are recorded and counted (``ReleaseWouldBlock``) but the
pointer still switches, so bounds can be tuned from real runs first. Bounds are documented in
docs/DATA_QUALITY.md ("Release gate").
"""

import os
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

MODES = ("report", "enforce")
DEFAULT_MODE = "report"

Query = Callable[[str], list[tuple[Any, ...]]]
Source = Callable[[str], str]  # table name -> SQL relation (read_parquet('...'))

# Row count of a table in this release / the previous one must stay inside (low, high).
DEFAULT_ROW_RATIO = (0.5, 2.0)
ROW_RATIOS: dict[str, tuple[float, float]] = {
    "dim_route": (0.9, 1.1),
    "dim_stop": (0.9, 1.1),
    "route_shapes": (0.9, 1.1),
}
# Hour-scoped tables hold one hour of the network (the latest complete hour, the next hour), so
# their size follows the service level: near zero overnight, ramping in the morning. They are
# exempt from the relative row-count band (it fired on 522 -> 42 -> 0 -> 181 -> 827 rows of the
# forecast and 1475 -> 279 -> 0 -> 806 -> 1963 of the Marey table) and instead must be non-empty
# while the timetable has service in the hour. Every other table accumulates (days of history,
# dimensions).
HOUR_SCOPED = ("agg_forecast_next_hour", "agg_marey_last_hour")
SERVICE_TABLE = "agg_quality_checks_hourly"  # carries the no_service status per service hour
SERVICE_DAY_CUTOFF_HOUR = 3  # dbt var service_day_cutoff_hour
TIMEZONE = ZoneInfo("America/New_York")  # dbt var timezone
# Below this many rows in the previous release a ratio says nothing.
MIN_ROWS_FOR_RATIO = 20
# Tables that must never be empty.
NON_EMPTY = (
    "agg_line_reliability_hourly",
    "agg_line_reliability_window",
    "dim_route",
    "dim_stop",
    "route_shapes",
)
MAX_DATA_AGE_HOURS = 12.0  # data_as_of older than this means the capture itself is stale
GATE_MEMORY_LIMIT = "700MB"  # the gate scans one table at a time; dbt's budget is released first
MAX_NULL_RATE = 0.0  # grain columns are never null

# key metric: (table, sql aggregate, max absolute change vs the previous release)
KEY_METRICS: dict[str, tuple[str, str, float]] = {
    "mean_coverage_pct": ("agg_line_reliability_window", "avg(coverage_pct)", 25.0),
    "mean_skipped_share": ("agg_line_reliability_window", "avg(skipped_share)", 0.10),
    "lines_in_window": ("agg_line_reliability_window", "count(distinct line)", 5.0),
}

GRAINS: dict[str, tuple[str, ...]] = {
    "agg_line_reliability_hourly": ("line", "direction_id", "service_date", "hour_local"),
    "agg_line_reliability_window": ("line", "window_label"),
    "agg_stop_deviation_daily": ("line", "direction_id", "stop_id", "service_date"),
    "agg_pipeline_health": ("run_id",),
    "agg_quality_checks_hourly": ("service_date", "hour_local", "check_name"),
    "agg_quarantine_reasons": ("local_date", "source_table", "reason"),
    "dim_route": ("route_id",),
    "dim_stop": ("stop_id",),
    "route_shapes": ("route_id", "shape_id", "shape_pt_sequence"),
    "agg_arrival_reconstruction_daily": ("service_date", "line"),
    "agg_prediction_accuracy_daily": (
        "line",
        "service_date",
        "horizon_bucket",
        "service_disruption",
    ),
    "agg_actual_deviation_hourly": ("line", "direction_id", "service_date", "hour_local"),
    "agg_headway_adherence_hourly": ("line", "direction_id", "service_date", "hour_local"),
    "agg_ett_daily": (
        "line",
        "direction_id",
        "service_date",
        "time_band",
        "day_type",
        "service_disruption",
    ),
    "agg_active_alerts": (
        "service_date",
        "hour_local",
        "line",
        "effect",
        "is_service_disruption",
        "scope",
    ),
    "agg_accuracy_window": ("line", "window_label", "horizon_bucket"),
    "agg_actual_deviation_window": ("line", "window_label"),
    "agg_headway_window": ("line", "window_label"),
    "agg_ett_window": ("line", "window_label"),
    "agg_actual_deviation_daily": ("line", "direction_id", "service_date"),
    "agg_headway_adherence_daily": ("line", "direction_id", "service_date"),
    "agg_slo_daily": ("slo_name", "service_date"),
    "agg_slo_rollup": ("slo_name", "window_label"),
    "agg_countdown_accuracy_window": ("line", "station_id", "window_label", "countdown_min"),
    "agg_countdown_accuracy_daily": ("line", "station_id", "service_date", "countdown_min"),
    "agg_forecast_next_hour": ("line", "direction_id", "stop_id", "prediction_ts", "horizon_min"),
    "agg_forecast_gate_status": ("line",),
    "agg_incidents": ("incident_id",),
    "agg_alert_matching_daily": ("line", "service_date"),
    "agg_weather_comparison": ("condition", "metric"),
    "agg_headway_segment_window": (
        "line",
        "direction_id",
        "from_stop_id",
        "to_stop_id",
        "window_label",
    ),
    "agg_marey_last_hour": (
        "line",
        "direction_id",
        "trip_instance_key",
        "segment",
        "stop_sequence",
    ),
    "agg_capture_heartbeat_hourly": ("service_date", "hour_local"),
    "agg_ett_band_window": ("line", "direction_id", "time_band", "window_label"),
    "agg_service_disruptions": ("line", "alert_id"),
    "agg_trip_time_budget": (
        "line",
        "direction_id",
        "from_station_id",
        "to_station_id",
        "time_band",
        "window_label",
    ),
    "agg_slow_segments": (
        "line",
        "direction_id",
        "from_stop_id",
        "to_stop_id",
        "time_band",
        "window_label",
    ),
    "agg_slow_zone_comparison": ("row_key",),
    "agg_accessibility_outages": ("station_id", "window_label"),
}

_NUMERIC = re.compile(
    r"^(TINYINT|SMALLINT|INTEGER|BIGINT|HUGEINT|UBIGINT|UINTEGER|FLOAT|DOUBLE|DECIMAL)"
)


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str = ""


@dataclass(frozen=True)
class Decision:
    mode: str
    failing: tuple[Check, ...]

    @property
    def switch(self) -> bool:
        """Whether the pointer moves."""
        return not self.failing or self.mode == "report"

    @property
    def blocked(self) -> bool:
        return bool(self.failing) and self.mode == "enforce"

    @property
    def would_block(self) -> bool:
        return bool(self.failing) and self.mode == "report"

    def summary(self) -> dict[str, Any]:
        return {
            "release_gate_mode": self.mode,
            "release_gate_failed": [f"{c.name}: {c.detail}" for c in self.failing],
            "release_blocked": self.blocked,
            "release_would_block": self.would_block,
        }


def mode_from_env() -> str:
    mode = os.environ.get("HEADWAY_RELEASE_GATE", DEFAULT_MODE).strip().lower()
    if mode not in MODES:
        raise ValueError(f"HEADWAY_RELEASE_GATE must be one of {MODES}, not {mode!r}")
    return mode


def decide(checks: Sequence[Check], mode: str) -> Decision:
    return Decision(mode, tuple(c for c in checks if not c.ok))


def _is_number(column_type: str) -> bool:
    return bool(_NUMERIC.match(column_type.upper()))


def _is_pct(c: str) -> bool:
    return (
        c == "coverage_pct"
        or c.startswith(("pct_", "share_"))
        or c.endswith("_coverage_pct")
        or c in ("target_pct", "actual_pct")
    )


def _is_count(c: str) -> bool:
    return (
        c.startswith("n_")
        or c.endswith("_count")
        or c
        in (
            "coverage_numerator",
            "coverage_denominator",
            "scheduled_trip_stops",
            "observable_trip_stops",
            "trip_stops",
        )
    )


def metric_bound_sql(columns: Mapping[str, str]) -> list[tuple[str, str]]:
    """(label, predicate that is true on a violating row) for one table's columns."""
    names = {c.lower(): c for c in columns}
    out: list[tuple[str, str]] = []
    for lower, real in names.items():
        if not _is_number(columns[real]):
            continue
        col = f'"{real}"'
        if _is_pct(lower):
            out.append((f"{lower} outside 0-100", f"{col} < 0 or {col} > 100"))
        elif lower == "skipped_share":
            out.append((f"{lower} outside 0-1", f"{col} < 0 or {col} > 1"))
        if _is_count(lower):
            out.append((f"{lower} negative", f"{col} < 0"))
        if lower.startswith("median_"):
            for q in ("p90_", "p95_"):
                if q + lower[7:] in names:
                    other = f'"{names[q + lower[7:]]}"'
                    out.append((f"{lower} above {q}{lower[7:]}", f"{col} > {other}"))
        if lower.startswith("p90_") and "p95_" + lower[4:] in names:
            other = f'"{names["p95_" + lower[4:]]}"'
            out.append((f"{lower} above p95_{lower[4:]}", f"{col} > {other}"))
    if {"coverage_pct", "coverage_numerator", "coverage_denominator"} <= set(names):
        out.append(
            (
                "coverage_numerator above coverage_denominator",
                '"coverage_numerator" > "coverage_denominator"',
            )
        )
    return out


def _one(query: Query, sql: str) -> Any:
    rows = query(sql)
    return rows[0][0] if rows else None


def _check_tables(
    manifest: Mapping[str, Any],
    previous: Mapping[str, Any] | None,
    expected: Sequence[str],
    bounds: Mapping[str, tuple[float, float]],
) -> list[Check]:
    counts: Mapping[str, int] = manifest.get("row_counts") or {}
    prev_counts: Mapping[str, int] = (previous or {}).get("row_counts") or {}
    out = [
        Check(
            "required_tables",
            not (missing := [t for t in expected if t not in counts]),
            f"missing from the manifest: {', '.join(missing)}" if missing else "",
        )
    ]
    for table in NON_EMPTY:
        if table in expected:
            out.append(
                Check(
                    f"non_empty:{table}", counts.get(table, 0) > 0, f"{counts.get(table, 0)} rows"
                )
            )
    for table, n in counts.items():
        before = prev_counts.get(table)
        if table in HOUR_SCOPED:
            continue
        if before is None or before < MIN_ROWS_FOR_RATIO:
            continue
        low, high = bounds.get(table, DEFAULT_ROW_RATIO)
        out.append(
            Check(
                f"row_count:{table}",
                low <= n / before <= high,
                f"{n} rows vs {before} in the previous release (allowed {low}-{high}x)",
            )
        )
    return out


def _check_freshness(manifest: Mapping[str, Any], now: datetime) -> Check:
    as_of = manifest.get("data_as_of")
    if not as_of:
        return Check("freshness", False, "manifest has no data_as_of")
    age = (now - datetime.fromisoformat(str(as_of).replace("Z", "+00:00"))).total_seconds() / 3600
    return Check("freshness", age <= MAX_DATA_AGE_HOURS, f"data_as_of is {age:.1f} h old")


def _check_data(manifest: Mapping[str, Any], source: Source, query: Query) -> list[Check]:
    out: list[Check] = []
    types: Mapping[str, Mapping[str, str]] = manifest.get("column_types") or {}
    for table in manifest.get("row_counts") or {}:
        cols = types.get(table) or {}
        rel = source(table)
        grain = GRAINS.get(table)
        if grain and all(g in cols for g in grain):
            quoted = ", ".join(f'"{g}"' for g in grain)
            dup = _one(
                query,
                f"select count(*) from (select 1 from {rel} group by {quoted} having count(*) > 1)",
            )
            out.append(Check(f"grain_unique:{table}", not dup, f"{dup} duplicated grain keys"))
            nulls = _one(
                query,
                f"select count(*) from {rel} where " + " or ".join(f'"{g}" is null' for g in grain),
            )
            total = _one(query, f"select count(*) from {rel}") or 0
            rate = (nulls or 0) / total if total else 0.0
            out.append(
                Check(
                    f"null_rate:{table}", rate <= MAX_NULL_RATE, f"{rate:.1%} of rows null in grain"
                )
            )
        for label, predicate in metric_bound_sql(cols):
            bad = _one(query, f"select count(*) from {rel} where {predicate}")
            out.append(Check(f"metric_bounds:{table}", not bad, f"{bad} rows: {label}"))
    return out


# no_service thresholds: dbt vars no_service_min_trip_stops / no_service_min_peak_share.
NO_SERVICE_MIN_TRIP_STOPS = 20
NO_SERVICE_MIN_PEAK_SHARE = 0.03

# (service_date, hour_local) -> (scheduled trip-stops in the hour, the service date's busiest hour)
# straight from the timetable (int_scheduled_stop_times); an hour the timetable lacks is (0, peak).
Timetable = Callable[[str, int], tuple[int, int]]


def _local_hour(ts: datetime) -> tuple[str, int]:
    """(service_date, hour_local) of an instant, as dbt reads them."""
    local = ts.astimezone(TIMEZONE)
    return (local - timedelta(hours=SERVICE_DAY_CUTOFF_HOUR)).date().isoformat(), local.hour


def _judged_hours(table: str, as_of: datetime) -> list[tuple[str, int]]:
    """The hours whose service decides whether ``table`` may be empty.

    The forecast table is built for the slot [t + 15 min, t + 75 min), t the quarter hour at or
    before ``as_of`` (int_forecast_serving_grid), so it is judged on the hours of that slot, not on
    the hour before ``as_of``. The Marey table holds the latest complete hour: the hour before the
    one ``as_of`` is in (int_window_hours).
    """
    if table == "agg_forecast_next_hour":
        t = as_of.replace(minute=as_of.minute // 15 * 15, second=0, microsecond=0)
        ends = (t + timedelta(minutes=15), t + timedelta(minutes=75) - timedelta(seconds=1))
        return list(dict.fromkeys(_local_hour(e) for e in ends))
    return [_local_hour(as_of - timedelta(hours=1))]


def _is_quiet(stops: int, peak: int) -> bool:
    """The rule of agg_quality_checks_hourly: few trip-stops, or a small share of the day's peak."""
    return stops < NO_SERVICE_MIN_TRIP_STOPS or stops < NO_SERVICE_MIN_PEAK_SHARE * peak


def _timetable_verdict(day: str, hour: int, timetable: Timetable) -> tuple[str, str]:
    """('quiet' | 'service' | 'unknown', why) for one service hour, from the timetable itself."""
    try:
        stops, peak = timetable(day, hour)
    except Exception as exc:  # an unreadable timetable is "cannot be told", never "no service"
        return (
            "unknown",
            f"{day} {hour:02d}h: the timetable could not be read ({type(exc).__name__})",
        )
    why = f"{day} {hour:02d}h: {stops} scheduled trip-stops (timetable)"
    return ("quiet" if _is_quiet(stops, peak) else "service"), why


def _check_hour_scoped(
    manifest: Mapping[str, Any],
    source: Source,
    query: Query,
    timetable: Timetable | None = None,
) -> list[Check]:
    """An hour-scoped table may be empty only in the hours it is built for when the timetable has
    (almost) no service there.

    Forecast: every hour of its target slot must be quiet. Marey: the observed hour must be quiet.
    The timetable decides; when it is not available the release's quality table does, and an hour
    missing from both fails with the message "cannot be told". The detail names the branch
    that fired.
    """
    counts: Mapping[str, int] = manifest.get("row_counts") or {}
    out: list[Check] = []
    for table in HOUR_SCOPED:
        if table not in counts:
            continue
        n = counts[table]
        if n > 0:
            out.append(Check(f"service_hours:{table}", True, f"{n} rows"))
            continue
        as_of = manifest.get("data_as_of")
        if not as_of:
            out.append(
                Check(
                    f"service_hours:{table}",
                    False,
                    "empty and data_as_of is missing: cannot be told",
                )
            )
            continue
        at = datetime.fromisoformat(str(as_of).replace("Z", "+00:00"))
        verdicts: list[tuple[str, str]] = []
        for day, hour in _judged_hours(table, at):
            if timetable is None:
                found = _one(
                    query,
                    f"select count(*) from {source(SERVICE_TABLE)} where service_date = '{day}' "
                    f"and hour_local = {hour} and status = 'no_service'",
                )
                present = _one(
                    query,
                    f"select count(*) from {source(SERVICE_TABLE)} where service_date = '{day}' "
                    f"and hour_local = {hour}",
                )
                if found:
                    verdicts.append(
                        ("quiet", f"{day} {hour:02d}h: no_service in the quality table")
                    )
                elif present:
                    verdicts.append(
                        ("service", f"{day} {hour:02d}h: the quality table has service")
                    )
                else:
                    verdicts.append(
                        (
                            "unknown",
                            f"{day} {hour:02d}h: no quality row and no timetable: cannot be told",
                        )
                    )
            else:
                verdicts.append(_timetable_verdict(day, hour, timetable))
        with_service = [w for v, w in verdicts if v == "service"]
        unknown = [w for v, w in verdicts if v == "unknown"]
        if with_service:
            detail = "empty while the timetable has service: " + "; ".join(with_service)
        elif unknown:
            detail = "empty and the service in the hour cannot be told: " + "; ".join(unknown)
        else:
            detail = "empty and the timetable has no or minimal service in the hour: " + "; ".join(
                w for _, w in verdicts
            )
        out.append(Check(f"service_hours:{table}", not with_service and not unknown, detail))
    return out


def _check_key_metrics(
    manifest: Mapping[str, Any],
    previous: Mapping[str, Any] | None,
    source: Source,
    previous_source: Source | None,
    query: Query,
) -> list[Check]:
    if previous is None or previous_source is None:
        return []
    out: list[Check] = []
    for name, (table, expr, max_change) in KEY_METRICS.items():
        if table not in (manifest.get("row_counts") or {}) or table not in (
            previous.get("row_counts") or {}
        ):
            continue
        now_v = _one(query, f"select {expr} from {source(table)}")
        before = _one(query, f"select {expr} from {previous_source(table)}")
        if now_v is None or before is None:
            continue
        change = abs(float(now_v) - float(before))
        out.append(
            Check(
                f"key_metric:{name}",
                change <= max_change,
                f"{float(now_v):.3f} vs {float(before):.3f} (allowed change {max_change})",
            )
        )
    return out


def validate(
    manifest: Mapping[str, Any],
    previous: Mapping[str, Any] | None,
    *,
    expected: Sequence[str],
    source: Source,
    previous_source: Source | None,
    query: Query,
    now: datetime | None = None,
    row_ratios: Mapping[str, tuple[float, float]] = ROW_RATIOS,
    timetable: Timetable | None = None,
) -> list[Check]:
    """All gate checks for a staged release; ``previous`` is the live release's manifest."""
    checks = _check_tables(manifest, previous, expected, row_ratios)
    checks.append(_check_freshness(manifest, now or datetime.now(UTC)))
    checks += _check_data(manifest, source, query)
    checks += _check_hour_scoped(manifest, source, query, timetable)
    checks += _check_key_metrics(manifest, previous, source, previous_source, query)
    return checks


def connect(endpoint: str | None = None) -> Any:
    """A DuckDB connection that can read the release's parquet over S3 (function role)."""
    from headway_transform import duckdb_limits

    con = duckdb_limits.connect(
        ":memory:",
        config={
            "memory_limit": GATE_MEMORY_LIMIT,
            "home_directory": "/tmp",  # noqa: S108
            "extension_directory": os.environ.get(
                "HEADWAY_DUCKDB_EXTENSIONS",
                "/tmp/duckdb_extensions",  # noqa: S108
            ),
        },
    )
    con.execute("install httpfs")
    con.execute("load httpfs")
    if endpoint:  # moto server in the image smoke test and the S3 integration test
        key, secret = os.environ["AWS_ACCESS_KEY_ID"], os.environ["AWS_SECRET_ACCESS_KEY"]
        region = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
        con.execute(
            "create secret (type s3, key_id ?, secret ?, region ?, endpoint ?, "
            "url_style 'path', use_ssl false)",
            [key, secret, region, endpoint.removeprefix("http://")],
        )
    else:
        con.execute("create secret (type s3, provider credential_chain)")
    return con


def timetable_of(db_path: str) -> Timetable:
    """Scheduled trip-stops per service hour, read from the transform database's timetable."""
    from headway_transform import duckdb_limits

    def lookup(day: str, hour: int) -> tuple[int, int]:
        con = duckdb_limits.connect(db_path, read_only=True)
        try:
            row = con.execute(
                "select (select count(*) from int_scheduled_stop_times "
                "where service_date = ? and hour_local = ?), "
                "coalesce((select max(c) from (select count(*) as c from int_scheduled_stop_times "
                "where service_date = ? group by hour_local)), 0)",
                [day, hour, day],
            ).fetchone()
        finally:
            con.close()
        assert row is not None  # an aggregate query always returns one row
        return (int(row[0]), int(row[1]))

    return lookup


def query_of(con: Any) -> Query:
    return lambda sql: list(con.execute(sql).fetchall())


def source_of(url: str) -> Source:
    return lambda table: f"read_parquet('{url}/{table}.parquet')"
