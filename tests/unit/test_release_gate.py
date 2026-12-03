"""The release gate: each check fails on the bad release it exists for, and the modes differ."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from headway_transform import validate

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
REPO = Path(__file__).resolve().parents[2]

WINDOW = """select * from (values
  ('Red', 'last_24h', 90.0, 0.02, 90, 100, 5.0, 8.0, 9.0),
  ('Blue', 'last_24h', 80.0, 0.05, 80, 100, 4.0, 6.0, 7.0)
) t(line, window_label, coverage_pct, skipped_share, coverage_numerator,
    coverage_denominator, median_dev_s, p90_dev_s, p95_dev_s)"""
ROUTES = "select * from (values ('Red'), ('Blue')) t(route_id)"
TABLES = {"agg_line_reliability_window": WINDOW, "dim_route": ROUTES}
TYPES = {
    "agg_line_reliability_window": {
        "line": "VARCHAR",
        "window_label": "VARCHAR",
        "coverage_pct": "DOUBLE",
        "skipped_share": "DOUBLE",
        "coverage_numerator": "BIGINT",
        "coverage_denominator": "BIGINT",
        "median_dev_s": "DOUBLE",
        "p90_dev_s": "DOUBLE",
        "p95_dev_s": "DOUBLE",
    },
    "dim_route": {"route_id": "VARCHAR"},
}


def _release(root: Path, **replace: str) -> tuple[dict[str, Any], validate.Source]:
    root.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    counts = {}
    for name, sql in {**TABLES, **replace}.items():
        con.execute(f"copy ({sql}) to '{root}/{name}.parquet' (format parquet)")
        counts[name] = con.execute(f"select count(*) from '{root}/{name}.parquet'").fetchone()[0]  # type: ignore[index]
    manifest = {
        "row_counts": counts,
        "column_types": TYPES,
        "data_as_of": (NOW - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return manifest, validate.source_of(str(root))


def _run(tmp: Path, bad: dict[str, str] | None = None, **kw: Any) -> list[validate.Check]:
    previous, prev_src = _release(tmp / "prev")
    manifest, src = _release(tmp / "new", **(bad or {}))
    manifest.update(kw.pop("manifest", {}))
    con = duckdb.connect()
    return validate.validate(
        manifest,
        kw.pop("previous", previous),
        expected=kw.pop("expected", list(TABLES)),
        source=src,
        previous_source=prev_src,
        query=validate.query_of(con),
        now=NOW,
        **kw,
    )


def _failed(checks: list[validate.Check]) -> set[str]:
    return {c.name for c in checks if not c.ok}


def test_a_good_release_passes_every_check(tmp_path: Path) -> None:
    checks = _run(tmp_path)
    assert _failed(checks) == set()
    names = {c.name for c in checks}
    assert {"required_tables", "freshness", "grain_unique:dim_route"} <= names
    assert "key_metric:mean_coverage_pct" in names


def test_a_missing_required_table_fails(tmp_path: Path) -> None:
    failed = _failed(_run(tmp_path, expected=[*TABLES, "agg_slo_daily"]))
    assert failed == {"required_tables"}


def test_an_empty_required_table_fails(tmp_path: Path) -> None:
    assert "non_empty:dim_route" in _failed(_run(tmp_path, {"dim_route": ROUTES + " where false"}))


def test_a_row_count_collapse_against_the_previous_release_fails(tmp_path: Path) -> None:
    many = "select 'r' || i as route_id from range(40) t(i)"
    previous, _ = _release(tmp_path / "p", dim_route=many)
    checks = _run(tmp_path, previous=previous)  # now 2 routes against 40
    assert "row_count:dim_route" in _failed(checks)


def test_duplicate_grain_fails(tmp_path: Path) -> None:
    dup = "select * from (values ('Red'), ('Red')) t(route_id)"
    assert "grain_unique:dim_route" in _failed(_run(tmp_path, {"dim_route": dup}))


def test_null_grain_fails(tmp_path: Path) -> None:
    nulls = "select * from (values ('Red'), (null::varchar)) t(route_id)"
    assert "null_rate:dim_route" in _failed(_run(tmp_path, {"dim_route": nulls}))


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("coverage_pct", "101.0"),  # a share above 100
        ("skipped_share", "1.5"),
        ("coverage_numerator", "120"),  # numerator above denominator: coverage above 100%
        ("median_dev_s", "10.0"),  # median above p95 (rounding)
    ],
)
def test_metric_bounds(tmp_path: Path, column: str, value: str) -> None:
    bad = f"select * replace ({value} as {column}) from ({WINDOW})"
    assert "metric_bounds:agg_line_reliability_window" in _failed(
        _run(tmp_path, {"agg_line_reliability_window": bad})
    )


def test_stale_data_fails_freshness(tmp_path: Path) -> None:
    old = (NOW - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert "freshness" in _failed(_run(tmp_path, manifest={"data_as_of": old}))


def test_a_jump_in_a_key_metric_fails(tmp_path: Path) -> None:
    low = f"select * replace (40.0 as coverage_pct) from ({WINDOW})"
    assert "key_metric:mean_coverage_pct" in _failed(
        _run(tmp_path, {"agg_line_reliability_window": low})
    )


def test_modes_report_still_switches_and_enforce_blocks() -> None:
    bad = [validate.Check("freshness", False, "30 h old"), validate.Check("ok", True)]
    report = validate.decide(bad, "report")
    assert report.switch and report.would_block and not report.blocked
    enforce = validate.decide(bad, "enforce")
    assert not enforce.switch and enforce.blocked and not enforce.would_block
    clean = validate.decide([validate.Check("ok", True)], "enforce")
    assert clean.switch and not clean.blocked and clean.summary()["release_gate_failed"] == []
    assert enforce.summary()["release_gate_failed"] == ["freshness: 30 h old"]


def test_mode_defaults_to_report_and_rejects_nonsense(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HEADWAY_RELEASE_GATE", raising=False)
    assert validate.mode_from_env() == "report"
    monkeypatch.setenv("HEADWAY_RELEASE_GATE", "Enforce")
    assert validate.mode_from_env() == "enforce"
    monkeypatch.setenv("HEADWAY_RELEASE_GATE", "off")
    with pytest.raises(ValueError, match="HEADWAY_RELEASE_GATE"):
        validate.mode_from_env()


def test_grains_match_the_dbt_unique_grain_tests() -> None:
    declared: dict[str, tuple[str, ...]] = {}
    for path in (REPO / "dbt/headway/models").rglob("*.yml"):
        for model in (yaml.safe_load(path.read_text()) or {}).get("models", []):
            for test in model.get("data_tests") or []:
                if isinstance(test, dict) and "unique_grain" in test:
                    declared[model["name"]] = tuple(test["unique_grain"]["arguments"]["columns"])
    assert validate.GRAINS
    for table, grain in validate.GRAINS.items():
        assert declared[table] == grain, table


# The report-mode runs of 1-2 Dec fired row_count only on the two hour-scoped tables, whose size
# follows the service level. (rows, UTC time of the release, does the timetable have service then)
FORECAST_RUNS = [(522, 20, True), (42, 3, False), (0, 4, False), (181, 9, True), (827, 11, True)]
MAREY_RUNS = [(1475, 20, True), (279, 3, False), (0, 4, False), (806, 9, True), (1963, 11, True)]


def _hour_release(
    root: Path, table: str, rows: int, hour_utc: int, service: bool
) -> tuple[dict[str, Any], validate.Source, datetime]:
    root.mkdir(parents=True, exist_ok=True)
    as_of = datetime(2026, 12, 1, hour_utc, 5, tzinfo=UTC)
    local = [(as_of - timedelta(hours=b)).astimezone(validate.TIMEZONE) for b in (-2, -1, 0, 1)]
    status = "ok" if service else "no_service"
    quality = " union all ".join(
        f"select '{(h - timedelta(hours=3)).date()}' as service_date, {h.hour} as hour_local, "
        f"'{status}' as status"
        for h in local
    )
    con = duckdb.connect()
    con.execute(f"copy (select * from ({quality})) to '{root}/{validate.SERVICE_TABLE}.parquet'")
    con.execute(
        f"copy (select range as k from range({rows})) to '{root}/{table}.parquet' (format parquet)"
    )
    manifest = {
        "row_counts": {table: rows, validate.SERVICE_TABLE: len(local)},
        "column_types": {},
        "data_as_of": as_of.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return manifest, validate.source_of(str(root)), as_of


def _hour_gate(tmp: Path, table: str, runs: list[tuple[int, int, bool]]) -> list[set[str]]:
    failures = []
    for i in range(1, len(runs)):
        prev_m, prev_s, _ = _hour_release(tmp / f"p{i}", table, *runs[i - 1])
        m, src, as_of = _hour_release(tmp / f"n{i}", table, *runs[i])
        checks = validate.validate(
            m, prev_m, expected=[table], source=src, previous_source=prev_s,
            query=validate.query_of(duckdb.connect()), now=as_of,
        )  # fmt: skip
        failures.append(_failed(checks))
    return failures


@pytest.mark.parametrize(
    ("table", "runs"),
    [("agg_forecast_next_hour", FORECAST_RUNS), ("agg_marey_last_hour", MAREY_RUNS)],
)
def test_real_overnight_sequences_of_hour_scoped_tables_do_not_block(
    tmp_path: Path, table: str, runs: list[tuple[int, int, bool]]
) -> None:
    for failed in _hour_gate(tmp_path, table, runs):
        assert not {f for f in failed if f.startswith(("row_count", "service_hours"))}, failed


def test_an_hour_scoped_table_empty_during_peak_service_still_blocks(tmp_path: Path) -> None:
    for table in validate.HOUR_SCOPED:
        failed = _hour_gate(tmp_path / table, table, [(900, 20, True), (0, 21, True)])[0]
        assert f"service_hours:{table}" in failed


def _quality(root: Path, rows: list[tuple[str, int, str, int]]) -> validate.Source:
    root.mkdir(parents=True, exist_ok=True)
    values = ", ".join(f"('{d}', {h}, '{st}', {n})" for d, h, st, n in rows)
    duckdb.connect().execute(
        f"copy (select * from (values {values}) "
        "t(service_date, hour_local, status, scheduled_trip_stops)) "
        f"to '{root}/{validate.SERVICE_TABLE}.parquet'"
    )
    return validate.source_of(str(root))


def _empty_hour_check(
    table: str, as_of: str, source: validate.Source, timetable: Any = None, quality: bool = True
) -> validate.Check:
    counts = {table: 0, **({validate.SERVICE_TABLE: 1} if quality else {})}
    checks = validate._check_hour_scoped(
        {"row_counts": counts, "data_as_of": as_of},
        source,
        validate.query_of(duckdb.connect()),
        timetable,
    )
    return next(c for c in checks if c.name == f"service_hours:{table}")


# The release of 3 Dec 07:27Z (data_as_of 06:50Z, 01:50 ET) had an empty forecast and was flagged
# release_would_block: the old rule judged the two hours before data_as_of (00h with 1,738 and 01h
# with 293 scheduled trip-stops, both with late trips) although the forecast is for 02:00-03:00,
# where the timetable has none. Rows of 2 Dec service day, as the release's quality table had them.
LATE_NIGHT = [
    ("2026-12-02", 0, "ok", 1738), ("2026-12-02", 1, "ok", 293), ("2026-12-02", 2, "no_service", 0),
    ("2026-12-02", 3, "no_service", 0), ("2026-12-03", 3, "no_service", 0),
]  # fmt: skip


@pytest.mark.parametrize("as_of", ["2026-12-03T06:50:00Z", "2026-12-03T07:00:00Z"])
def test_empty_forecast_after_late_trips_is_judged_on_its_own_target_hour(
    tmp_path: Path, as_of: str
) -> None:
    check = _empty_hour_check("agg_forecast_next_hour", as_of, _quality(tmp_path, LATE_NIGHT))
    assert check.ok, check.detail
    assert "no or minimal service" in check.detail


def test_empty_marey_hour_is_judged_on_the_observed_hour(tmp_path: Path) -> None:
    src = _quality(tmp_path, LATE_NIGHT)
    # data_as_of 06:50Z: the last complete hour is 00h, which had 1,738 trip-stops: empty blocks.
    bad = _empty_hour_check("agg_marey_last_hour", "2026-12-03T06:50:00Z", src)
    assert not bad.ok and "has service" in bad.detail
    # data_as_of 07:50Z: the last complete hour is 01h... still with service; 02h is quiet.
    ok = _empty_hour_check("agg_marey_last_hour", "2026-12-03T08:10:00Z", src)
    assert ok.ok, ok.detail


def test_a_missing_quality_row_is_decided_by_the_timetable(tmp_path: Path) -> None:
    src = _quality(tmp_path, [("2026-12-02", 0, "ok", 1738)])  # no rows for 01h-03h
    unknown = _empty_hour_check("agg_forecast_next_hour", "2026-12-03T07:00:00Z", src)
    assert not unknown.ok and "cannot be told" in unknown.detail
    empty_timetable = lambda day, hour: (0, 4000)  # noqa: E731
    quiet = _empty_hour_check(
        "agg_forecast_next_hour", "2026-12-03T07:00:00Z", src, empty_timetable
    )
    assert quiet.ok and "(timetable)" in quiet.detail
    busy = _empty_hour_check(
        "agg_forecast_next_hour", "2026-12-03T07:00:00Z", src, lambda d, h: (900, 4000)
    )
    assert not busy.ok and "has service" in busy.detail


def test_an_unreadable_timetable_is_not_no_service(tmp_path: Path) -> None:
    def broken(day: str, hour: int) -> tuple[int, int]:
        raise RuntimeError("no such table")

    check = _empty_hour_check(
        "agg_forecast_next_hour", "2026-12-03T07:00:00Z", _quality(tmp_path, LATE_NIGHT), broken
    )
    assert not check.ok and "cannot be told" in check.detail
