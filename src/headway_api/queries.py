"""Fixed SQL over the allowlisted gold tables. Every value in the SQL is a validated enum, a
validated date or a number; nothing a caller types reaches the query text.

A value from a row whose coverage is under 50% is null with a reason (the rule of every page).
"""

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from headway_api.cache import GoldSource, Snapshot
from headway_mcp import config, runner
from headway_mcp.catalog import LINES, METRICS, METRICS_DOC

MIN_COV = config.MIN_COVERAGE_PCT
MIN_BUDGET_TRIPS = config.MIN_BUDGET_TRIPS
WINDOWS = ("last_24h", "last_7d")
MAX_INCIDENT_DAYS = 31
MAX_HEALTH_DAYS = 30
MAX_HEARTBEAT_HOURS = 720  # the export keeps 30 days
MAX_CHECK_HOURS = 720
TZ = "America/New_York"
SERVICE_DAY_CUTOFF_HOUR = 3  # dbt var service_day_cutoff_hour: hours before 03:00 close the day
TIME_BANDS = ("am_peak", "midday", "pm_peak", "evening", "other")


class InputError(ValueError):
    def __init__(self, message: str, allowed: list[str] | None = None) -> None:
        super().__init__(message)
        self.allowed = allowed


class NotAvailableError(RuntimeError):
    def __init__(self, reason: str, tables: list[str]) -> None:
        super().__init__(reason)
        self.reason, self.tables = reason, tables


@dataclass(frozen=True)
class Section:
    name: str
    table: str
    keys: tuple[str, ...]
    values: tuple[str, ...]
    n_column: str
    anchor: str
    label: str


SECTIONS: dict[str, tuple[Section, ...]] = {
    "reliability": (
        Section(
            "predicted_deviation",
            "agg_line_reliability_window",
            (),
            (
                "median_predicted_deviation_s",
                "p90_predicted_deviation_s",
                "median_abs_revision_s",
                "skipped_share",
            ),
            "n_eligible",
            "1-predicted-schedule-deviation",
            "Predicted schedule deviation and prediction revision (last_24h only)",
        ),
        Section(
            "actual_deviation",
            "agg_actual_deviation_window",
            (),
            ("median_deviation_s", "p90_deviation_s", "pct_on_time_window"),
            "n_arrivals",
            "7-actual-schedule-deviation-release-2",
            "Actual schedule deviation and on-time share",
        ),
    ),  # fmt: skip
    "accuracy": (
        Section(
            "prediction_accuracy",
            "agg_accuracy_window",
            ("horizon_bucket",),
            ("median_abs_error_s", "p90_abs_error_s", "mae_s", "pct_within_60s", "pct_within_120s"),
            "n",
            "release-2-metrics-shared-rules",
            "Accuracy of MBTA's published predictions by horizon bucket",
        ),
    ),  # fmt: skip
    "headways": (
        Section(
            "headway_adherence",
            "agg_headway_window",
            (),
            ("pct_within_band", "pct_bunched", "pct_gap", "median_ratio", "p90_ratio"),
            "n_headways",
            "8-headway-adherence-release-2",
            "Headways within the band, bunched and gaps",
        ),
    ),  # fmt: skip
    "countdown": (
        Section(
            "countdown_accuracy",
            "agg_countdown_accuracy_window",
            ("station_id", "station_name", "countdown_min"),
            ("pct_within_60s", "pct_within_120s"),
            "n",
            "release-2-metrics-shared-rules",
            "Countdown accuracy of MBTA's published predictions by station",
        ),
    ),  # fmt: skip
}

FORECAST_METHODS = (
    ("model_forecast_s", "n_model"),
    ("persistence", "n_persistence"),
    ("daytype_hour", "n_daytype_hour"),
    ("rolling_median_60m", "n_rolling_median_60m"),
    ("mbta_reference", "n_mbta_reference"),
)
API_TABLES = tuple(
    sorted(
        {s.table for secs in SECTIONS.values() for s in secs}
        | {"agg_incidents", "agg_forecast_next_hour", "agg_forecast_gate_status",
           "agg_slo_rollup", "agg_pipeline_health", "agg_headway_segment_window",
           "agg_marey_last_hour", "agg_capture_heartbeat_hourly", "agg_ett_band_window",
           "agg_ett_window", "agg_headway_adherence_hourly", "agg_quality_checks_hourly",
           "agg_service_disruptions", "agg_trip_time_budget",
           "agg_slow_segments", "agg_slow_zone_comparison",
           "agg_accessibility_outages"}
    )
)  # fmt: skip


def _jsonable(v: Any) -> Any:
    if isinstance(v, dt.datetime):
        return v.isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, list | tuple):
        return [_jsonable(x) for x in v]
    return v


def _day(value: str | None, name: str) -> dt.date | None:
    if value is None:
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError as exc:
        raise InputError(f"{name} must be an ISO date (YYYY-MM-DD), got {value!r}") from exc


@dataclass
class Result:
    data: Any
    tables: list[str]
    sql: list[str]
    anchor: str
    definition: str
    rows: list[dict[str, Any]]  # the rows coverage is computed from
    truncated: bool = False
    metric: str | None = None
    coverage: dict[str, Any] | None = None  # set by /v1/meta: the export's own coverage
    all_versions: bool = False  # provenance lists every metric version of the export


MIN_INCIDENT_HOURS = 2  # dbt var incidents.min_hours
OUTAGE_THRESHOLDS = {"data_outage", "outage", "no_data", "capture_gap"}


def is_real_incident(r: dict[str, Any]) -> bool:
    """Guard: a gap in Headway's own data is never an incident (docs/METRICS.md "Incidents").

    The dbt model ends a run at a data-outage hour, so a real incident has at least
    MIN_INCIDENT_HOURS evaluated breach hours, names a service threshold, and its evaluated
    hours plus the outage hours inside it fit in its span. Anything else is outage hours being
    counted as service trouble, and is dropped here rather than shown.
    """
    raw = r.get("thresholds_crossed")
    crossed = [str(x) for x in (raw if isinstance(raw, list | tuple) else [raw] if raw else [])]
    if not crossed or OUTAGE_THRESHOLDS.intersection(crossed):
        return False
    n_hours = int(r.get("n_hours") or 0)
    if n_hours < MIN_INCIDENT_HOURS:
        return False
    span_s = r.get("span_s")
    if span_s is not None:  # open incidents have no end yet
        return n_hours + int(r.get("n_outage_hours_inside") or 0) <= float(span_s) / 3600 + 1e-6
    return True


class Query:
    """One request: a snapshot of the export, then fixed queries on it."""

    def __init__(self, source: GoldSource, max_rows: int) -> None:
        self.source, self.max_rows = source, max_rows
        self.snap: Snapshot = source.snapshot()
        self.tables = set(self.snap.manifest.get("row_counts", {}))

    # --- plumbing -------------------------------------------------------------------------

    def path(self, base: str, table: str) -> str:
        gold = self.snap.gold if base == self.snap.remote else "gold"
        return runner.path_of(base, f"{gold}/{table}.parquet")

    def need(self, *tables: str) -> None:
        missing = [t for t in tables if t not in self.tables]
        if missing:
            raise NotAvailableError(
                f"{', '.join(missing)} is not in this export", sorted(self.tables)
            )

    def run(self, build: Callable[[str], str]) -> tuple[list[dict[str, Any]], bool, str]:
        """Rows (at most max_rows), whether more existed, and the SQL against the public URL."""
        base = self.snap.base
        try:
            cols, fetched = runner.run(base, build(base))
        except runner.DataError:
            if base == self.snap.remote:
                raise
            self.source.fallback()  # the local copy failed: read the public objects
            self.snap = replace(self.snap, base=self.snap.remote, served_from="remote")
            cols, fetched = runner.run(self.snap.remote, build(self.snap.remote))
        rows = [
            {c: _jsonable(v) for c, v in zip(cols, r, strict=True)}
            for r in fetched[: self.max_rows]
        ]
        return rows, len(fetched) > self.max_rows, build(self.snap.remote)

    @staticmethod
    def _reason(row: dict[str, Any]) -> str | None:
        cov = row.get("coverage_pct")
        if cov is None:
            return "no coverage figure: the scheduled denominator is zero"
        return f"coverage {cov:g}% is below {MIN_COV:g}%" if cov < MIN_COV else None

    # --- window sections ------------------------------------------------------------------

    def _section_sql(self, s: Section, base: str, line: str | None, window: str) -> str:
        ok = f"coalesce(coverage_pct, 0) >= {MIN_COV:g}"
        vals = ", ".join(f"round(case when {ok} then {v} end, 2) as {v}" for v in s.values)
        keys = "".join(f", {k}" for k in s.keys)
        where = f"window_label = '{window}'" + (f" and line = '{line}'" if line else "")
        # Horizon buckets are text ("0-5", "10-20"): order them by their first number, not as text.
        bucket = "try_cast(split_part(horizon_bucket, '-', 1) as integer), horizon_bucket"
        order = ", ".join(["line", *(bucket if k == "horizon_bucket" else k for k in s.keys)])
        return (
            f"select line{keys}, window_label as window, {vals}, {s.n_column} as n_observations, "
            f"round(coverage_pct, 1) as coverage_pct, not ({ok}) as withheld "
            f"from read_parquet('{self.path(base, s.table)}') where {where} "
            f"order by {order} limit {self.max_rows + 1}"
        )

    def sections(self, endpoint: str, line: str | None, window: str) -> Result:
        secs = SECTIONS[endpoint]
        present = [s for s in secs if s.table in self.tables]
        if not present:
            raise NotAvailableError(
                f"{', '.join(s.table for s in secs)} not in this export", sorted(self.tables)
            )
        data: dict[str, Any] = {}
        sqls: list[str] = []
        all_rows: list[dict[str, Any]] = []
        truncated = False
        for s in present:

            def build(base: str, s: Section = s) -> str:
                return self._section_sql(s, base, line, window)

            rows, more, shown = self.run(build)
            for r in rows:
                r["withheld_reason"] = self._reason(r) if r.pop("withheld") else None
            all_rows += rows
            truncated |= more
            sqls.append(shown)
            data[s.name] = {"table": s.table, "label": s.label, "metrics_md": s.anchor,
                            "rows": rows}  # fmt: skip
        missing = [s.table for s in secs if s.table not in self.tables]
        out = {"line": line, "window": window, **data}
        if missing:
            out["unavailable_tables"] = missing
        return Result(out, [s.table for s in present], sqls, present[0].anchor,
                      present[0].label, all_rows, truncated)  # fmt: skip

    def lines(self) -> Result:
        res = self.sections("reliability", None, "last_24h")
        by_line = (
            {r["line"]: r for r in res.data["predicted_deviation"]["rows"]}
            if "predicted_deviation" in res.data
            else {}
        )
        data = []
        for ln in LINES:
            r = by_line.get(ln)
            data.append({
                "line": ln,
                "coverage_pct_last_24h": r["coverage_pct"] if r else None,
                "withheld_last_24h": r["withheld_reason"] is not None if r else None,
                "withheld_reason": r["withheld_reason"] if r else "no row for this line",
                "endpoints": [f"/v1/lines/{ln}/{e}" for e in SECTIONS],
            })  # fmt: skip
        res.data = data
        return res

    # --- other endpoints ------------------------------------------------------------------

    def incidents(self, line: str | None, from_: str | None, to: str | None) -> Result:
        self.need("agg_incidents")
        as_of = dt.date.fromisoformat(str(self.snap.manifest.get("metrics_as_of", ""))[:10])
        end = _day(to, "to") or as_of
        start = _day(from_, "from") or end - dt.timedelta(days=MAX_INCIDENT_DAYS - 1)
        if end < start:
            raise InputError("from is after to")
        if (end - start).days + 1 > MAX_INCIDENT_DAYS:
            raise InputError(f"range is longer than {MAX_INCIDENT_DAYS} days")
        cols = ("incident_id, line, direction_id, cast(incident_start_ts as varchar) as start_ts, "
                "cast(incident_end_ts as varchar) as end_ts, n_hours, is_open, thresholds_crossed, "
                "round(min_coverage_pct, 1) as min_coverage_pct, "
                "round(mean_coverage_pct, 1) as mean_coverage_pct, n_outage_hours_inside, "
                "match_status, alert_lag_s, summary_text, template_used, "
                "epoch(incident_end_ts) - epoch(incident_start_ts) as span_s")  # fmt: skip

        def build(base: str) -> str:
            ln = f" and line = '{line}'" if line else ""
            return (
                f"select {cols} from read_parquet('{self.path(base, 'agg_incidents')}') "
                f"where cast(incident_start_ts at time zone '{TZ}' as date) "
                f"between '{start}' and '{end}'{ln} order by incident_start_ts desc, incident_id "
                f"limit {self.max_rows + 1}"
            )

        rows, more, shown = self.run(build)
        rows = [r for r in rows if is_real_incident(r)]
        for r in rows:
            r.pop("span_s", None)
            r["coverage_pct"] = r["mean_coverage_pct"]
        data = {"line": line, "from": start.isoformat(), "to": end.isoformat(), "incidents": rows}
        return Result(data, ["agg_incidents"], [shown], "release-3-metrics",
                      "Incidents: line-hours that crossed a reliability threshold, with their "
                      "evidence-checked summary", rows, more)  # fmt: skip

    def forecast(self, line: str) -> Result:
        self.need("agg_forecast_next_hour")
        parts, outs = [], []
        for col, n in FORECAST_METHODS:
            cov = f"100.0 * sum({n}) / nullif(sum(n_trips), 0)"
            parts.append(
                f"round(case when {cov} >= {MIN_COV:g} then "
                f"sum({col} * {n}) / nullif(sum({n}), 0) end, 1) as {col}, "
                f"round({cov}, 1) as {col}_coverage_pct"
            )
            outs.append(col)

        def build(base: str) -> str:
            p = self.path(base, "agg_forecast_next_hour")
            return (
                f"select direction_id, horizon_min, cast(any_value(prediction_ts) as varchar) "
                f"as prediction_ts, sum(n_trips) as n_trips, {', '.join(parts)}, "
                f"any_value(forecast_status) as forecast_status, "
                f"any_value(status_reason) as status_reason, any_value(model_version) as "
                f"model_version from read_parquet('{p}') where line = '{line}' and prediction_ts "
                f"= (select max(prediction_ts) from read_parquet('{p}') where line = '{line}') "
                f"group by direction_id, horizon_min order by direction_id, horizon_min "
                f"limit {self.max_rows + 1}"
            )

        rows, more, shown = self.run(build)
        covs: list[dict[str, Any]] = []
        for r in rows:
            reasons: dict[str, str] = {}
            for col in outs:
                c = r[f"{col}_coverage_pct"]
                if r[col] is None:
                    reasons[col] = (f"coverage {c:g}% is below {MIN_COV:g}%" if c is not None
                                    else "no trips with this input")  # fmt: skip
            r["withheld_reasons"] = reasons
            covs.append({"coverage_pct": min(
                (r[f"{c}_coverage_pct"] for c in outs if r[f"{c}_coverage_pct"] is not None),
                default=None)})  # fmt: skip
        tables = ["agg_forecast_next_hour"]
        sqls = [shown]
        gate: list[dict[str, Any]] = []
        if "agg_forecast_gate_status" in self.tables:
            tables.append("agg_forecast_gate_status")

            def gate_sql(base: str) -> str:
                return (
                    "select line, n_days, n_weekend_days, min_days, min_weekend_days, gate_passed, "
                    '"source" from '
                    f"read_parquet('{self.path(base, 'agg_forecast_gate_status')}') "
                    f"where line = '{line}'"
                )

            gate, _, gshown = self.run(gate_sql)
            sqls.append(gshown)
        head = rows[0] if rows else {}
        data = {
            "line": line,
            "prediction_ts": head.get("prediction_ts"),
            "status": head.get("forecast_status"),
            "status_reason": head.get("status_reason"),
            "model_version": head.get("model_version"),
            "unit": "seconds of delay against the schedule, trip-weighted",
            "horizons": rows,
            "training_gate": gate,
        }
        return Result(data, tables, sqls, "release-3-metrics",
                      "Next-hour delay forecasts: model (when approved) and baselines",
                      covs, more)  # fmt: skip

    def slo(self) -> Result:
        self.need("agg_slo_rollup")

        def build(base: str) -> str:
            return (
                "select slo_name, window_label as window, target_pct, good_events, total_events, "
                "round(actual_pct, 2) as actual_pct, met, round(error_budget_used, 3) as "
                "error_budget_used, days_covered, counts_toward_slo from "
                f"read_parquet('{self.path(base, 'agg_slo_rollup')}') "
                f"order by slo_name, window_label limit {self.max_rows + 1}"
            )

        rows, more, shown = self.run(build)
        return Result({"slos": rows}, ["agg_slo_rollup"], [shown], "release-2-slos",
                      "Service level objectives over 7 and 30 days", rows, more)  # fmt: skip

    def health(self, days: int) -> Result:
        self.need("agg_pipeline_health")
        if not 1 <= days <= MAX_HEALTH_DAYS:
            raise InputError(f"days must be between 1 and {MAX_HEALTH_DAYS}")

        def build(base: str) -> str:
            p = self.path(base, "agg_pipeline_health")
            local = f"cast(scheduled_at at time zone '{TZ}' as date)"
            return (
                f"with t as (select {local} as d, * from read_parquet('{p}')) "
                "select strftime(d, '%Y-%m-%d') as date, count(*) as runs, "
                "sum(vehicle_polls_ok) as vehicle_polls_ok, "
                "sum(vehicle_polls_error) as vehicle_polls_error, "
                "sum(duplicate_delivery_count) as duplicate_deliveries, "
                "sum(quarantine_total) as quarantined_records, "
                "sum(quarantine_invalid_coordinates) as quarantined_invalid_coordinates, "
                "sum(quarantine_missing_trip_id) as quarantined_missing_trip_id, "
                "sum(quarantine_protobuf_parse_error) as quarantined_protobuf_parse_error, "
                "sum(quarantine_other) as quarantined_other, "
                "count(*) filter (where trip_updates_status <> 'ok') as trip_update_failures "
                f"from t where d > (select max(d) from t) - {int(days)} group by d "
                f"order by d limit {self.max_rows + 1}"
            )

        rows, more, shown = self.run(build)
        return Result({"days": days, "daily": rows}, ["agg_pipeline_health"], [shown],
                      "4-freshness", "Pipeline runs, feed polls, duplicates and quarantine",
                      rows, more)  # fmt: skip

    # --- Release 4: the public site ---------------------------------------------------------

    def segments(self, line: str, window: str, direction: int | None) -> Result:
        """Segment health of a line: the headway shares of each stop-to-stop segment."""
        self.need("agg_headway_segment_window")
        ok = f"coalesce(coverage_pct, 0) >= {MIN_COV:g}"

        def build(base: str) -> str:
            p = self.path(base, "agg_headway_segment_window")
            vals = ", ".join(
                f"round(case when {ok} then {v} end, 2) as {v}"
                for v in ("pct_within_band", "pct_bunched", "pct_gap")
            )
            d = f" and direction_id = {int(direction)}" if direction is not None else ""
            return (
                f"select direction_id, from_stop_id, from_stop_name, to_stop_id, to_stop_name, "
                f"segment_order, case when {ok} then health end as health, {vals}, "
                f"n_headways, n_excluded_outage, disrupted, "
                f"round(coverage_pct, 1) as coverage_pct, "
                f"not ({ok}) as withheld from read_parquet('{p}') "
                f"where line = '{line}' and window_label = '{window}'{d} "
                f"order by direction_id, segment_order, from_stop_id, to_stop_id "
                f"limit {self.max_rows + 1}"
            )

        rows, more, shown = self.run(build)
        tables, sqls = ["agg_headway_segment_window"], [shown]
        headers: dict[str, str] = {}
        if "agg_service_disruptions" in self.tables:
            alerts, _, ashown = self.disruption_rows(line)
            tables.append("agg_service_disruptions")
            sqls.append(ashown)
            for a in reversed(alerts):  # active and latest first: they are written last and win
                for seg in a["segments"]:
                    if a["header_text"]:
                        key = f"{seg['direction_id']}:{seg['from_stop_id']}:{seg['to_stop_id']}"
                        headers[key] = a["header_text"]
        for r in rows:
            r["withheld_reason"] = self._reason(r) if r.pop("withheld") else None
            key = f"{r['direction_id']}:{r['from_stop_id']}:{r['to_stop_id']}"
            r["disruption_header"] = headers.get(key) if r["disrupted"] else None
        data = {"line": line, "window": window, "direction": direction, "rows": rows}
        return Result(data, tables, sqls, "release-4-site-metrics",
                      "Headway adherence per segment (two neighbouring stops) with a health bucket",
                      rows, more)  # fmt: skip

    def marey(self, line: str, direction: int | None) -> Result:
        """Reconstructed arrivals of the last complete hour, for the Marey chart."""
        self.need("agg_marey_last_hour")
        fmt = "'%Y-%m-%dT%H:%M:%SZ'"

        def build(base: str) -> str:
            p = self.path(base, "agg_marey_last_hour")
            d = f" and direction_id = {int(direction)}" if direction is not None else ""
            return (
                "select direction_id, trip_id, stop_id, stop_name, stop_sequence, "
                f"strftime(arrival_ts at time zone 'UTC', {fmt}) as arrival_ts, method, "
                "confidence, "
                f"strftime(scheduled_ts at time zone 'UTC', {fmt}) as scheduled_ts "
                f"from read_parquet('{p}') where line = '{line}'{d} "
                f"order by direction_id, trip_instance_key, segment, stop_sequence "
                f"limit {self.max_rows + 1}"
            )

        def hour_sql(base: str) -> str:
            p = self.path(base, "agg_marey_last_hour")
            return (f"select strftime(max(hour_start) at time zone 'UTC', {fmt}) as hour_start "
                    f"from read_parquet('{p}')")  # fmt: skip

        rows, more, shown = self.run(build)
        hour, _, hour_shown = self.run(hour_sql)
        data = {"line": line, "direction": direction,
                "hour_start": hour[0]["hour_start"] if hour else None, "rows": rows}  # fmt: skip
        return Result(data, ["agg_marey_last_hour"], [shown, hour_shown], "release-4-site-metrics",
                      "Reconstructed arrivals of the last complete hour: observed or estimated",
                      [], more)  # fmt: skip

    def heartbeat(self, hours: int) -> Result:
        """Capture heartbeat: one row per hour, with the data-outage flag."""
        self.need("agg_capture_heartbeat_hourly")
        if not 1 <= hours <= MAX_HEARTBEAT_HOURS:
            raise InputError(f"hours must be between 1 and {MAX_HEARTBEAT_HOURS}")

        def build(base: str) -> str:
            p = self.path(base, "agg_capture_heartbeat_hourly")
            return (
                "with t as (select * from read_parquet('" + p + "')) "
                "select strftime(hour_start at time zone 'UTC', '%Y-%m-%dT%H:%M:%SZ') "
                "as hour_start, "
                "expected_runs, missed_runs, feed_gap_min, data_outage from t "
                f"where hour_start > (select max(hour_start) from t) - to_hours({int(hours)}) "
                f"order by hour_start limit {self.max_rows + 1}"
            )

        rows, more, shown = self.run(build)
        return Result({"hours": hours, "rows": rows}, ["agg_capture_heartbeat_hourly"], [shown],
                      "release-4-site-metrics",
                      "Hourly capture heartbeat: expected and missed runs, feed gap, data outage",
                      [], more)  # fmt: skip

    def disruption_rows(self, line: str) -> tuple[list[dict[str, Any]], bool, str]:
        """Line-scope disruption alerts of the last 24 hours: active first, then latest first."""
        fmt = "'%Y-%m-%dT%H:%M:%SZ'"

        def build(base: str) -> str:
            p = self.path(base, "agg_service_disruptions")
            return (
                "select alert_id, effect, header_text, "
                f"strftime(first_seen at time zone 'UTC', {fmt}) as first_seen, "
                f"strftime(last_seen at time zone 'UTC', {fmt}) as last_seen, is_active, "
                "n_stations, from_station_name, to_station_name, segment_keys "
                f"from read_parquet('{p}') where line = '{line}' "
                f"order by is_active desc, last_seen desc, alert_id limit {self.max_rows + 1}"
            )

        rows, more, shown = self.run(build)
        for r in rows:
            keys = r.pop("segment_keys") or []
            r["segments"] = [
                {"direction_id": int(d), "from_stop_id": f, "to_stop_id": t}
                for d, f, t in (k.split(":", 2) for k in keys)
            ]
        return rows, more, shown

    def disruptions(self, line: str) -> Result:
        """Line-scope service disruptions (public MBTA alert text) of the last 24 hours."""
        self.need("agg_service_disruptions")
        rows, more, shown = self.disruption_rows(line)
        return Result({"line": line, "window": "last_24h", "rows": rows},
                      ["agg_service_disruptions"], [shown], "release-4-site-metrics",
                      "Line-scope service-disruption alerts of the last 24 hours: the public MBTA "
                      "header text, the affected stations and segments", [], more)  # fmt: skip

    @staticmethod
    def _ett_status(r: dict[str, Any]) -> tuple[str, str | None, str | None]:
        """status, withheld_reason, no_trips_reason of an ETT row."""
        if not r["n_trips"]:
            n = r["n_scheduled_trips"] or 0
            why = (
                f"no trips measured: {n} scheduled, none with a usable ETT"
                if n
                else "no trips measured: every scheduled trip fell in a data-outage hour"
            )
            return "no_trips", None, why
        reason = Query._reason(r)
        return ("withheld", reason, None) if reason else ("measured", None, None)

    def trip_time(self, line: str, window: str) -> Result:
        """Trip time against the timetable per direction and time band (ETT approximation)."""
        self.need("agg_ett_band_window")
        ok = f"coalesce(coverage_pct, 0) >= {MIN_COV:g} and n_trips > 0"
        band_order = "case time_band " + " ".join(
            f"when '{b}' then {i}" for i, b in enumerate(TIME_BANDS)) + " else 9 end"  # fmt: skip

        def build(base: str) -> str:
            p = self.path(base, "agg_ett_band_window")
            vals = ", ".join(
                f"round(case when {ok} then {v} end, 1) as {v}"
                for v in ("median_ett_s", "p90_ett_s", "median_scheduled_s", "median_actual_s")
            )
            return (
                f"select direction_id, time_band, n_trips, n_scheduled_trips, n_excluded_outage, "
                f"n_implausible, n_disruption, {vals}, round(coverage_pct, 1) as coverage_pct "
                f"from read_parquet('{p}') where line = '{line}' and window_label = '{window}' "
                f"order by direction_id, {band_order}, time_band limit {self.max_rows + 1}"
            )

        rows, more, shown = self.run(build)
        for r in rows:
            r["status"], r["withheld_reason"], r["no_trips_reason"] = self._ett_status(r)
        tables, sqls = ["agg_ett_band_window"], [shown]
        overall = None
        if "agg_ett_window" in self.tables:

            def build_all(base: str) -> str:
                p = self.path(base, "agg_ett_window")
                vals = ", ".join(
                    f"round(case when {ok} then {v} end, 1) as {v}"
                    for v in ("median_ett_s", "p90_ett_s")
                )
                return (
                    f"select n_trips, n_scheduled_trips, n_excluded_outage, n_implausible, "
                    f"n_disruption, {vals}, round(coverage_pct, 1) as coverage_pct "
                    f"from read_parquet('{p}') where line = '{line}' and window_label = '{window}'"
                )

            orows, _, oshown = self.run(build_all)
            tables.append("agg_ett_window")
            sqls.append(oshown)
            if orows:
                overall = orows[0]
                overall["status"], overall["withheld_reason"], overall["no_trips_reason"] = (
                    self._ett_status(overall)
                )
        data = {"line": line, "window": window, "unit": "seconds",
                "rows": rows, "overall": overall}  # fmt: skip
        return Result(data, tables, sqls, "release-4-site-metrics",
                      "Trip time against the timetable (ETT approximation) per direction and time "
                      "band", rows, more)  # fmt: skip

    def trip_time_budget(
        self, line: str, from_station: str | None, to_station: str | None, window: str
    ) -> Result:
        """Travel time between two stations of a line per time band: median, 95th percentile,
        buffer time index. Withheld below 50% coverage or under MIN_BUDGET_TRIPS measured trips.
        Without from and to: the line's stations (id, name) to pick from."""
        self.need("agg_trip_time_budget")

        def build_stations(base: str) -> str:
            p = self.path(base, "agg_trip_time_budget")
            return (
                "select distinct id, name from ("
                "select from_station_id as id, from_station_name as name "
                f"from read_parquet('{p}') where line = '{line}' "
                "union all select to_station_id, to_station_name "
                f"from read_parquet('{p}') where line = '{line}') order by name, id"
            )

        stations, _, sshown = self.run(build_stations)
        names = {r["id"]: r["name"] for r in stations}
        names = dict(sorted(names.items(), key=lambda kv: (kv[1], kv[0])))
        allowed = sorted(names)
        if from_station is None and to_station is None:
            stations_out = [{"id": i, "name": n} for i, n in names.items()]
            data = {"line": line, "window": window, "unit": "seconds",
                    "min_trips": MIN_BUDGET_TRIPS, "from_station": None, "to_station": None,
                    "stations": stations_out, "rows": []}  # fmt: skip
            return Result(data, ["agg_trip_time_budget"], [sshown], "release-4-site-metrics",
                          "Stations of the line with a trip-time budget", [], False)  # fmt: skip
        if from_station is None or to_station is None:
            raise InputError("give both from and to, or neither for the list of stations", allowed)
        for label, value in (("from", from_station), ("to", to_station)):
            if value not in names:
                raise InputError(f"{label} is not a station of the {line} line: {value!r}", allowed)
        if from_station == to_station:
            raise InputError("from and to must be different stations", allowed)
        ok = f"coalesce(coverage_pct, 0) >= {MIN_COV:g} and n_trips >= {MIN_BUDGET_TRIPS}"
        band_order = "case time_band " + " ".join(
            f"when '{b}' then {i}" for i, b in enumerate(TIME_BANDS)) + " else 9 end"  # fmt: skip

        def build(base: str) -> str:
            p = self.path(base, "agg_trip_time_budget")
            vals = ", ".join(
                f"round(case when {ok} then {v} end, {d}) as {v}"
                for v, d in (("median_s", 1), ("p95_s", 1), ("buffer_time_index", 3))
            )
            return (
                f"select direction_id, time_band, n_trips, n_scheduled_trips, n_excluded_outage, "
                f"n_implausible, n_disruption, {vals}, round(coverage_pct, 1) as coverage_pct "
                f"from read_parquet('{p}') where line = '{line}' and window_label = '{window}' "
                f"and from_station_id = '{from_station}' and to_station_id = '{to_station}' "
                f"order by direction_id, {band_order}, time_band limit {self.max_rows + 1}"
            )

        rows, more, shown = self.run(build)
        if not rows:
            raise InputError(
                f"no scheduled {line} trip runs from {names[from_station]} to "
                f"{names[to_station]} (they are on different branches, or in the other order "
                "only on another line)"
            )
        for r in rows:
            r["status"], r["withheld_reason"], r["no_trips_reason"] = self._budget_status(r)
        data = {
            "line": line, "window": window, "unit": "seconds", "min_trips": MIN_BUDGET_TRIPS,
            "from_station": {"id": from_station, "name": names[from_station]},
            "to_station": {"id": to_station, "name": names[to_station]},
            "rows": rows,
        }  # fmt: skip
        return Result(data, ["agg_trip_time_budget"], [sshown, shown], "release-4-site-metrics",
                      "Travel time between two stations: median, 95th percentile and buffer time "
                      "index per time band", rows, more)  # fmt: skip

    def slow_zones(self, line: str | None, window: str) -> Result:
        """Observed slow segments (an observed signal, not official) and their comparison with the
        MBTA's speed-restriction list, a hand-captured snapshot (ADR-025)."""
        self.need("agg_slow_segments", "agg_slow_zone_comparison", "agg_headway_segment_window")
        ok = f"coalesce(coverage_pct, 0) >= {MIN_COV:g}"
        band_order = "case time_band " + " ".join(
            f"when '{b}' then {i}" for i, b in enumerate(TIME_BANDS)) + " else 9 end"  # fmt: skip
        fmt = "'%Y-%m-%dT%H:%M:%SZ'"
        where_line = f" and s.line = '{line}'" if line else ""

        def build_observed(base: str) -> str:
            seg = self.path(base, "agg_slow_segments")
            names = self.path(base, "agg_headway_segment_window")
            vals = ", ".join(
                f"round(case when {ok} then s.{v} end, 1) as {v}"
                for v in ("normal_s", "observed_s", "excess_s", "excess_pct", "share_slow_pct")
            )
            return (
                "select s.line, s.direction_id, s.from_stop_id, n.from_stop_name, s.to_stop_id, "
                "n.to_stop_name, n.segment_order, s.time_band, s.n_trips, s.n_baseline_trips, "
                f"s.n_disruption, {vals}, case when {ok} then s.severity end as severity, "
                f"case when {ok} then strftime(s.first_seen at time zone 'UTC', {fmt}) end "
                "as first_seen, "
                f"case when {ok} then strftime(s.last_seen at time zone 'UTC', {fmt}) end "
                "as last_seen, "
                f"round(s.coverage_pct, 1) as coverage_pct, not ({ok}) as withheld "
                f"from read_parquet('{seg}') s left join (select line, direction_id, from_stop_id, "
                "to_stop_id, any_value(from_stop_name) as from_stop_name, "
                "any_value(to_stop_name) as to_stop_name, min(segment_order) as segment_order "
                f"from read_parquet('{names}') where window_label = 'last_24h' group by all) n "
                "on n.line = s.line and n.direction_id = s.direction_id "
                "and n.from_stop_id = s.from_stop_id and n.to_stop_id = s.to_stop_id "
                f"where s.flagged and s.window_label = '{window}'{where_line} "
                "order by s.line, s.direction_id, n.segment_order, s.from_stop_id, "
                f"{band_order.replace('time_band', 's.time_band')} limit {self.max_rows + 1}"
            )

        observed, more, oshown = self.run(build_observed)
        for r in observed:
            r["withheld_reason"] = self._reason(r) if r.pop("withheld") else None

        def build_comparison(base: str) -> str:
            p = self.path(base, "agg_slow_zone_comparison")
            line_sql = f" where line = '{line}'" if line else ""
            return (
                "select status, observed_status, line, direction_id, from_stop_id, from_stop_name, "
                "to_stop_id, to_stop_name, segment_order, severity, "
                "round(worst_excess_s, 1) as worst_excess_s, n_trips, flagged_bands, "
                f"strftime(first_seen at time zone 'UTC', {fmt}) as first_seen, "
                f"strftime(last_seen at time zone 'UTC', {fmt}) as last_seen, "
                "restriction_ids, official_speed_limit_mph, "
                "strftime(official_date_reported, '%Y-%m-%d') as official_date_reported, "
                "location_text, official_status, "
                "strftime(snapshot_date, '%Y-%m-%d') as snapshot_date, source_url, is_snapshot "
                f"from read_parquet('{p}'){line_sql} order by "
                "case status when 'matched' then 0 when 'observed_only' then 1 "
                "when 'listed_only' then 2 else 3 end, line, direction_id, segment_order, "
                f"from_stop_id limit {self.max_rows + 1}"
            )

        comparison, more2, cshown = self.run(build_comparison)

        def meta_sql(base: str) -> str:
            p = self.path(base, "agg_slow_zone_comparison")
            return (
                "select any_value(official_status) as official_status, "
                "strftime(any_value(snapshot_date), '%Y-%m-%d') as snapshot_date, "
                f"any_value(source_url) as source_url from read_parquet('{p}')"
            )

        meta_rows, _, mshown = self.run(meta_sql)
        meta = meta_rows[0] if meta_rows else {}
        status = meta.get("official_status") or "not_captured"
        counts = {k: 0 for k in ("matched", "observed_only", "listed_only", "listed_unmapped")}
        for r in comparison:
            counts[r["status"]] += 1
        official = {
            "status": status,
            "is_snapshot": True,
            "snapshot_date": meta.get("snapshot_date"),
            "source_url": meta.get("source_url"),
            "note": (
                "The MBTA's list as copied by hand from its public page on the snapshot date; "
                "it is not a live feed."
                if status == "captured"
                else "official list not captured yet"
            ),
        }
        data = {
            "line": line, "window": window, "signal": "observed speed-restriction signal, "
            "not official", "official": official, "counts": counts,
            "segments": observed, "comparison": comparison,
        }  # fmt: skip
        tables = ["agg_slow_segments", "agg_headway_segment_window", "agg_slow_zone_comparison"]
        return Result(data, tables, [oshown, cshown, mshown], "release-4-site-metrics",
                      "Observed slow segments (a signal, not official) and the comparison with "
                      "the MBTA's speed-restriction list (a hand-captured snapshot)",
                      observed, more or more2)  # fmt: skip

    def accessibility(self, line: str | None, window: str, station: str | None) -> Result:
        """Announced elevator and escalator outages per station. The counts and hours of a window
        are withheld below 50% coverage; who is out now is the latest capture, not a window."""
        self.need("agg_accessibility_outages")
        ok = f"coalesce(coverage_pct, 0) >= {MIN_COV:g}"

        def build_stations(base: str) -> str:
            p = self.path(base, "agg_accessibility_outages")
            return (
                "select distinct station_id as id, station_name as name "
                f"from read_parquet('{p}') order by name, id"
            )

        known, _, sshown = self.run(build_stations)
        ids = sorted(r["id"] for r in known)
        if station is not None and station not in ids:
            raise InputError(f"not a station of the network: {station!r}", ids)

        def build(base: str) -> str:
            p = self.path(base, "agg_accessibility_outages")
            counts = ", ".join(
                f"case when {ok} then {c} end as {c}"
                for c in ("n_outages", "n_elevator_outages", "n_escalator_outages")
            )
            hours = f"round(case when {ok} then outage_hours end, 1) as outage_hours"
            where = [f"window_label = '{window}'"]
            if line:
                where.append(f"list_contains(lines, '{line}')")
            if station:
                where.append(f"station_id = '{station}'")
            else:
                where.append("(currently_out or coalesce(n_outages, 0) > 0)")
            return (
                "select station_id, station_name, lines, "
                f"{counts}, {hours}, currently_out, n_currently_out, "
                "round(longest_open_outage_h, 1) as longest_open_outage_h, current_outage_text, "
                f"case when {ok} then coverage_numerator end as evaluated_hours, "
                f"round(coverage_pct, 1) as coverage_pct, not ({ok}) as withheld "
                f"from read_parquet('{p}') where {' and '.join(where)} "
                "order by currently_out desc, outage_hours desc nulls last, station_name, "
                f"station_id limit {self.max_rows + 1}"
            )

        rows, more, shown = self.run(build)
        for r in rows:
            r["withheld_reason"] = self._reason(r) if r.pop("withheld") else None
        data = {
            "line": line, "window": window, "station": station,
            "signal": "announced outages (service alerts), not the facility's own status",
            "n_stations_in_network": len(ids),
            "n_stations_out_now": sum(1 for r in rows if r["currently_out"]),
            "stations": rows,
        }  # fmt: skip
        return Result(data, ["agg_accessibility_outages"], [sshown, shown],
                      "release-4-site-metrics", "Announced elevator and escalator outages per "
                      "station", rows, more)  # fmt: skip

    @staticmethod
    def _budget_status(r: dict[str, Any]) -> tuple[str, str | None, str | None]:
        """status, withheld_reason, no_trips_reason of a trip-time-budget row."""
        if not r["n_trips"]:
            n = r["n_scheduled_trips"] or 0
            why = (
                f"no trips measured: {n} scheduled, none with usable arrivals at both stations"
                if n
                else "no trips measured: every scheduled trip fell in a data-outage hour"
            )
            return "no_trips", None, why
        reason = Query._reason(r)
        if reason is None and r["n_trips"] < MIN_BUDGET_TRIPS:
            reason = f"{r['n_trips']} trips is below the minimum of {MIN_BUDGET_TRIPS}"
        return ("withheld", reason, None) if reason else ("measured", None, None)

    def spacing_by_hour(self, line: str, date: str | None) -> Result:
        """Headway adherence per service hour of one service day, directions combined."""
        self.need("agg_headway_adherence_hourly")
        day = _day(date, "date")
        ok = f"coalesce(coverage_pct, 0) >= {MIN_COV:g}"
        start = (f"(cast(service_date as timestamp) + to_hours(hour_local + case when hour_local < "
                 f"{SERVICE_DAY_CUTOFF_HOUR} then 24 else 0 end)) at time zone '{TZ}'")  # fmt: skip

        def build(base: str) -> str:
            p = self.path(base, "agg_headway_adherence_hourly")
            when = f"service_date = '{day}'" if day else (
                f"service_date = (select max(service_date) from read_parquet('{p}') "
                f"where line = '{line}')")  # fmt: skip
            pct = ", ".join(
                f"round(case when {ok} and not data_outage then {v} end, 2) as {v}"
                for v in ("pct_within_band", "pct_bunched", "pct_gap")
            )
            w = ", ".join(
                f"sum({c} * n_headways) filter (where n_headways > 0) / "
                f"nullif(sum(n_headways) filter (where n_headways > 0), 0) as {c}"
                for c in ("pct_within_band", "pct_bunched", "pct_gap")
            )
            return (
                f"with t as (select service_date, hour_local, {start} as hour_start, direction_id, "
                f"n_headways, pct_within_band, pct_bunched, pct_gap, scheduled_headways, "
                f"coverage_numerator, coverage_denominator, data_outage "
                f"from read_parquet('{p}') where line = '{line}' and {when}), "
                f"g as (select service_date, hour_local, any_value(hour_start) as hour_start, "
                f"sum(n_headways) as n_headways, {w}, sum(scheduled_headways) as "
                f"scheduled_headways, 100.0 * sum(coverage_numerator) / "
                f"nullif(sum(coverage_denominator), 0) as coverage_pct, bool_or(data_outage) as "
                f"data_outage from t group by service_date, hour_local) "
                f"select strftime(service_date, '%Y-%m-%d') as service_date, hour_local, "
                f"strftime(hour_start at time zone 'UTC', '%Y-%m-%dT%H:%M:%SZ') as hour_start, "
                f"n_headways, {pct}, scheduled_headways, round(coverage_pct, 1) as coverage_pct, "
                f"data_outage from g order by hour_start limit {self.max_rows + 1}"
            )

        rows, more, shown = self.run(build)
        for r in rows:
            if r["data_outage"]:
                r["status"], r["withheld_reason"] = (
                    "outage",
                    "data outage: our capture, not the trains",
                )
            elif not r["n_headways"]:
                r["status"], r["withheld_reason"] = "no_headways", None
            elif (reason := self._reason(r)) is not None:
                r["status"], r["withheld_reason"] = "withheld", reason
            else:
                r["status"], r["withheld_reason"] = "measured", None
        day_out = rows[0]["service_date"] if rows else (day.isoformat() if day else None)
        data = {"line": line, "service_date": day_out, "hours": rows}
        covs = [r for r in rows if not r["data_outage"]]
        return Result(data, ["agg_headway_adherence_hourly"], [shown], "release-4-site-metrics",
                      "Headway adherence per service hour (05:00 to 01:00 local), directions "
                      "combined", covs, more)  # fmt: skip

    def checks(self, hours: int) -> Result:
        """Pipeline quality checks over the last N hours: fail and warn hours per check."""
        self.need("agg_quality_checks_hourly")
        if not 1 <= hours <= MAX_CHECK_HOURS:
            raise InputError(f"hours must be between 1 and {MAX_CHECK_HOURS}")
        start = (f"(cast(service_date as timestamp) + to_hours(hour_local + case when hour_local < "
                 f"{SERVICE_DAY_CUTOFF_HOUR} then 24 else 0 end)) at time zone '{TZ}'")  # fmt: skip

        def build(base: str) -> str:
            p = self.path(base, "agg_quality_checks_hourly")
            return (
                f"with t as (select check_name, status, {start} as hour_start from "
                f"read_parquet('{p}')), w as (select * from t where hour_start > "
                f"(select max(hour_start) from t) - to_hours({int(hours)})) "
                "select check_name, "
                "count(*) filter (where status in ('ok', 'warn', 'fail')) as n_hours_evaluated, "
                "count(*) filter (where status = 'fail') as n_fail_hours, "
                "count(*) filter (where status = 'warn') as n_warn_hours, "
                "count(*) filter (where status = 'ok') as n_ok_hours, "
                "case when count(*) filter (where status = 'fail') > 0 then 'fail' "
                "when count(*) filter (where status = 'warn') > 0 then 'warn' "
                "when count(*) filter (where status = 'ok') > 0 then 'ok' "
                "else 'not_evaluated' end as worst_status "
                f"from w group by check_name order by check_name limit {self.max_rows + 1}"
            )

        rows, more, shown = self.run(build)
        worst = [r["worst_status"] for r in rows]
        data = {
            "hours": hours,
            "n_checks": len(rows),
            "n_failing_checks": worst.count("fail"),
            "n_warning_checks": worst.count("warn"),
            "checks": rows,
        }
        return Result(data, ["agg_quality_checks_hourly"], [shown], "release-4-site-metrics",
                      "Pipeline data-quality checks: hours in fail and warn per check, hours with "
                      "no service left out", [], more)  # fmt: skip


def metrics_catalog() -> list[dict[str, Any]]:
    return [
        {
            "name": m.name, "label": m.label, "higher_is_worse": m.higher_is_worse,
            "windows": list(m.windows),
            "tables": sorted({s.table for s in (m.window, m.daily, m.hourly) if s}),
            "metrics_md": f"{METRICS_DOC}#{m.anchor}",
        }
        for m in METRICS.values()
    ]  # fmt: skip
