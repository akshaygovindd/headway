"""The operations log: episodes, recovery, per-day figures, and a no-network end to end."""

import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("ops_log", ROOT / "scripts" / "ops_log.py")
assert spec and spec.loader
ops = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ops)

T0 = datetime(2026, 11, 29, 16, 0, tzinfo=UTC)
NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


def _health(minutes: int, bad: set[int] = frozenset(), missing: set[int] = frozenset()) -> list:  # type: ignore[type-arg]
    rows = []
    for i in range(minutes):
        if i in missing:
            continue
        status = "error" if i in bad else "ok"
        rows.append(
            {
                "scheduled_at": T0 + timedelta(minutes=i),
                "trip_updates_status": status,
                "vehicle_positions_status": status,
                "alerts_status": "ok",
            }
        )
    return rows


def test_a_failed_stretch_is_one_episode_with_its_recovery_minute() -> None:
    episodes, first, last, total = ops.ingest_episodes(_health(60, bad=set(range(48, 50))))
    assert (first, last, total) == (T0, T0 + timedelta(minutes=59), 60)
    assert len(episodes) == 1
    e = episodes[0]
    assert e["minutes"] == 2 and e["start"] == T0 + timedelta(minutes=48)
    assert e["recovered"] == T0 + timedelta(minutes=50) and e["kind"] == ["feed not ok"]


def test_a_missing_run_row_is_a_failed_minute_and_two_episodes_stay_apart() -> None:
    episodes, *_ = ops.ingest_episodes(_health(40, bad={5}, missing={20, 21}))
    assert [(e["minutes"], e["kind"]) for e in episodes] == [
        (1, ["feed not ok"]),
        (2, ["no run row"]),
    ]


def test_an_episode_still_open_at_the_end_has_no_recovery() -> None:
    episodes, *_ = ops.ingest_episodes(_health(10, bad={8, 9}))
    assert episodes[0]["recovered"] is None


def test_no_failure_is_reported_as_none() -> None:
    text = ops.render_log(None, _health(30), None, "file:///x", NOW, None)
    assert "No failed minute in the window." in text


def _run(start: datetime, status: str, seconds: float, task: str = "scheduled") -> dict[str, Any]:
    return {
        "started_at": start,
        "finished_at": start + timedelta(seconds=seconds),
        "status": status,
        "duration_ms": int(seconds * 1000),
        "task": task,
    }


def test_a_failed_run_recovers_at_the_next_run_that_exported() -> None:
    runs = [
        _run(T0, "success", 100),
        _run(T0 + timedelta(hours=1), "failed", 400),
        _run(T0 + timedelta(hours=2), "failed", 410),
        _run(T0 + timedelta(hours=3), "tests_failed", 300),  # still exports gold
    ]
    failures = ops.transform_failures(runs)
    assert len(failures) == 2
    assert all(f["recovered"] is runs[3] for f in failures)


def test_duration_is_p50_and_max_of_scheduled_runs_by_utc_day_with_rebuilds_apart() -> None:
    runs = [
        _run(T0, "success", 100),
        _run(T0 + timedelta(hours=1), "success", 300),
        _run(T0 + timedelta(hours=2), "success", 200),
        _run(T0 + timedelta(hours=3), "success", 330, task="rebuild_facts"),
        _run(T0 + timedelta(days=1), "success", 50),
    ]
    first, second = ops.duration_by_day(runs)
    assert (first["n"], first["p50"], first["max"]) == (3, 200, 300)
    assert first["others"] == "rebuild_facts 330 s"
    assert (second["n"], second["max"]) == (1, 50)


def test_missed_slots_beyond_the_failed_records_are_said_to_have_no_record() -> None:
    daily = [
        {
            "slo_name": "transform_success",
            "service_date": "2026-11-29",
            "good_events": 22,
            "total_events": 24,
        }
    ]
    runs = [_run(T0, "failed", 400)]
    text = ops.render_log(daily, None, runs, "file:///x", NOW, None)
    assert "1 of 2 missed slots (the rest left no record)" in text


def test_without_run_records_the_section_says_it_cannot_draw_them() -> None:
    text = ops.render_log(None, None, None, "file:///x", NOW, None)
    assert "are not in published data" in text and "RUNS=" in text


def _write(con: Any, path: Path, sql: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con.execute(f"copy ({sql}) to '{path}' (format parquet)")


def test_end_to_end_over_a_local_export_without_network(tmp_path: Path) -> None:
    con = duckdb.connect()
    gold = tmp_path / "gold"
    _write(
        con,
        gold / "agg_slo_daily.parquet",
        "select * from (values "
        "('capture_completeness', date '2026-11-29', 1425, 1440, false),"
        "('capture_completeness', date '2026-11-30', 591, 591, true)"
        ") t(slo_name, service_date, good_events, total_events, met)",
    )
    health = ", ".join(
        f"(timestamptz '2026-11-29 16:{m:02d}:00+00', '{'error' if 48 <= m <= 50 else 'ok'}')"
        for m in range(40, 60)
    )
    _write(
        con,
        gold / "agg_pipeline_health.parquet",
        "select scheduled_at, status as trip_updates_status, status as vehicle_positions_status, "
        f"'ok' as alerts_status from (values {health}) t(scheduled_at, status)",
    )
    (gold / "manifest.json").write_text(json.dumps({"exported_at": "2026-11-30T11:30:00Z"}))
    out = tmp_path / "OPERATIONS.md"
    assert ops.main(["--url", f"file://{tmp_path}", "--out", str(out)]) == 0
    text = out.read_text()
    assert "| 2026-11-29 | 1425 / 1440 | 98.96 % | **no** |" in text
    assert "| 2026-11-29 16:48Z | 2026-11-29 16:50Z | 3 | feed not ok | 2026-11-29 16:51Z |" in text
    assert "DRILL feed_down" in text
    assert "gold last exported 2026-11-30T11:30:00Z" in text
