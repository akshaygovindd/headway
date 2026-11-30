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
