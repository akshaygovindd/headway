"""Simulation 1: a feed outage is detected, labelled as a data outage, kept out of the metrics,
and the pipeline recovers by itself."""

from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest

from .world import World, at, minute_range

SLO_AS_OF = "2026-11-22T16:59:30Z"


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> World:
    world = World(tmp_path_factory.mktemp("feed_down"))
    world.feed_down(minute_range(at(14, 20), 5))  # 5 minutes: a warning, not an outage
    world.feed_down(
        minute_range(at(15, 0), 10)
    )  # 10 minutes: freshness fails, the hour is an outage
    world.curate()
    world.result = world.build(slo_as_of=SLO_AS_OF)  # type: ignore[attr-defined]
    return world


def test_every_feed_is_recorded_as_an_error_not_missing(built: World) -> None:
    runs = built.result.rows(  # type: ignore[attr-defined]
        "select * from agg_pipeline_health where scheduled_at >= timestamptz '2026-11-22 15:00:00+00' "
        "and scheduled_at < timestamptz '2026-11-22 15:10:00+00' order by scheduled_at"
    )
    assert len(runs) == 10
    for run in runs:
        assert {
            run["trip_updates_status"],
            run["vehicle_positions_status"],
            run["alerts_status"],
        } == {"error"}


def test_freshness_warns_then_fails_as_the_gap_grows(built: World) -> None:
    result = built.result  # type: ignore[attr-defined]
    assert result.check("feed_gap_min", 9) == {"value": 5.0, "status": "warn"}
    assert result.check("feed_gap_min", 10) == {"value": 10.0, "status": "fail"}


def test_only_the_long_outage_makes_an_hour_a_data_outage(built: World) -> None:
    result = built.result  # type: ignore[attr-defined]
    assert result.flags(9)["data_outage"] is False  # 55 minutes captured is still a full window
    assert result.flags(10)["data_outage"] is True
    assert result.flags(10)["vehicle_window_complete"] is False


def test_outage_hours_are_labelled_and_excluded_from_the_metrics(built: World) -> None:
    result = built.result  # type: ignore[attr-defined]
    rows = result.rows(
        "select hour_local, data_outage, sum(n_arrivals) as used, sum(n_excluded_outage) as excluded, "
        "count(coverage_pct) as with_coverage from agg_actual_deviation_hourly "
        "group by all order by hour_local"
    )
    by_hour = {r["hour_local"]: r for r in rows}
    assert by_hour[10]["data_outage"] is True
    assert by_hour[10]["used"] == 0 and by_hour[10]["with_coverage"] == 0
    assert by_hour[10]["excluded"] > 0  # arrivals existed and were counted out, not hidden
    assert by_hour[9]["data_outage"] is False and by_hour[9]["used"] > 0
    slo = result.rows(
        "select * from agg_slo_daily where slo_name = 'arrival_coverage' and service_date = date '2026-11-22'"
    )
    assert all(r["total_events"] > 0 for r in slo)  # the outage hour is not in the denominator


def test_capture_completeness_spends_budget_on_the_failed_minutes(built: World) -> None:
    row = built.result.one(  # type: ignore[attr-defined]
        "select * from agg_slo_daily where slo_name = 'capture_completeness' and service_date = date '2026-11-22'"
    )
    assert row["total_events"] - row["good_events"] == 15 and row["met"] is False
    assert row["error_budget_used"] > 1


def test_the_pipeline_recovers_on_its_own(built: World) -> None:
    result = built.result  # type: ignore[attr-defined]
    since = "scheduled_at >= timestamptz '2026-11-22 15:10:00+00'"
    runs = result.one(f"select count(*) as n from agg_pipeline_health where {since}")  # noqa: S608
    ok = result.one(
        f"select count(*) as n from agg_pipeline_health where {since} "  # noqa: S608
        "and trip_updates_status = 'ok' and vehicle_positions_status = 'ok' and alerts_status = 'ok'"
    )
    assert runs["n"] == ok["n"] == 110  # every run after the outage captured all three feeds
    assert result.check("feed_gap_min", 11) == {"value": 0.0, "status": "ok"}
    assert result.flags(11)["data_outage"] is False
    recovered = result.one(
        "select count(*) filter (where not data_outage) as clean from agg_actual_deviation_hourly "
        "where hour_local = 11"
    )
    assert recovered["clean"] > 0


def test_capture_slo_test_stops_at_the_end_of_the_measurement(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """The SLO measures the day in progress only up to slo_as_of (production passes now minus 30
    minutes) while curation has delivered minutes after it; the test against the manifests must
    cut its minutes at the same point."""
    world = World(tmp_path_factory.mktemp("slo_open_day"))
    world.feed_down(minute_range(at(15, 0), 10))
    world.curate()
    early = "2026-11-22T16:00:30Z"  # the world holds an hour of manifests after this
    world.build(slo_as_of=early)
    assert world.dbt_test("capture_slo_matches_manifests", slo_as_of=early)


# The capture SLO test and the manifest window (30 Nov: it failed on every production run).
TEST = "capture_slo_matches_manifests"
TAIL = datetime(2026, 11, 23, 5, 0, tzinfo=UTC)  # service day 22 Nov (before 03:00 local)
OPEN = datetime(2026, 11, 23, 9, 0, tzinfo=UTC)  # service day 23 Nov
AS_OF = "2026-11-23T09:30:00Z"
# Only dt=23 Nov is staged, as a lookback that starts on the 23rd stages it.
WINDOW = {"*": ["2026-11-23"]}


@pytest.fixture(scope="module")
def window_world(tmp_path_factory: pytest.TempPathFactory) -> World:
    w = World(tmp_path_factory.mktemp("slo_window"))
    w.extend(TAIL, 60)  # 22 Nov service day, inside the window only after 00:00 UTC
    w.extend(OPEN, 40)
    w.curate()
    w.build(staging_days=WINDOW, slo_as_of=AS_OF)  # the SLO table of the window, no history yet
    return w


def _history(world: World, rows: list[tuple[str, int, int]]) -> Path:
    """History partitions of agg_slo_daily (the table's own columns, one capture row per day)."""
    db = duckdb.connect(str(world.tmp / "world.duckdb"), read_only=True)
    template = db.execute(
        "select * from agg_slo_daily where slo_name = 'capture_completeness' limit 1"
    ).df()
    db.close()
    root = world.tmp / "history"
    for service_date, good, total in rows:
        part = root / "table=agg_slo_daily" / "metric_version=4" / f"service_date={service_date}"
        part.mkdir(parents=True, exist_ok=True)
        row = template.assign(service_date=datetime.fromisoformat(service_date).date())
        row = row.assign(good_events=good, total_events=total)
        duckdb.connect().register("r", row).execute(
            f"copy (select * from r) to '{part / 'part.parquet'}' (format parquet)"  # noqa: S608
        )
    return root


def _build(world: World, rows: list[tuple[str, int, int]]) -> dict[str, object]:
    root = _history(world, rows)
    return {
        "staging_days": WINDOW,
        "slo_as_of": AS_OF,
        "history_root": str(root),
        "metric_versions": {"agg_slo_daily": 4},
        "city_prefix": "boston",
    }


def test_a_day_the_window_cuts_is_not_compared_with_its_history(window_world: World) -> None:
    """The production rows: history holds 22 Nov whole (924 of 925), the window only its tail."""
    variables = _build(window_world, [("2026-11-22", 924, 925)])
    window_world.build(**variables)
    db = duckdb.connect(str(window_world.tmp / "world.duckdb"), read_only=True)
    slo = db.execute(
        "select service_date::varchar, good_events, total_events from agg_slo_daily "
        "where slo_name = 'capture_completeness' order by 1"
    ).fetchall()
    assert slo[0] == ("2026-11-22", 924, 925)  # the history row, as in production
    tail = db.execute(
        "select count(*) from (select date_trunc('minute', scheduled_at) m from stg_manifest_entries "
        "where poll_index = 0 and status = 'ok' and scheduled_at < timestamptz '2026-11-23 08:00:00+00' "
        "group by 1 having count(distinct feed) = 3)"
    ).fetchone()
    db.close()  # dbt needs the file
    assert tail is not None
    assert 0 < tail[0] < 924  # what the test saw in the window: the tail only
    assert window_world.dbt_test(TEST, **variables)


def test_a_closed_day_inside_the_window_is_still_compared(window_world: World) -> None:
    """A wrong history figure for a day the window covers still fails: the check keeps its teeth."""
    variables = _build(window_world, [("2026-11-23", 3, 400)])
    window_world.build(**variables)
    assert not window_world.dbt_test(TEST, **variables)
