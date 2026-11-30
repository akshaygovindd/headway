"""The capture SLO test and the manifest window (production, 30 Nov: it failed on every run).

The transform stages the curated manifests of the last `lookback_days` days, while the SLO table
keeps every closed day from history. On 30 Nov the service day of 22 Nov straddled the window: its
history row said 924 good minutes of 925, the manifests inside the window held the 480 minutes
after 00:00 UTC of the 23rd, and `capture_slo_matches_manifests` failed on that one row at every
run. The test now compares only the service days the staged manifests cover completely.
"""

from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest

from .world import World

TEST = "capture_slo_matches_manifests"
TAIL = datetime(2026, 11, 23, 5, 0, tzinfo=UTC)  # service day 22 Nov (before 03:00 local)
OPEN = datetime(2026, 11, 23, 9, 0, tzinfo=UTC)  # service day 23 Nov
AS_OF = "2026-11-23T09:30:00Z"
# Only dt=23 Nov is staged, as a lookback that starts on the 23rd stages it.
WINDOW = {"*": ["2026-11-23"]}


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> World:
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


def test_a_day_the_window_cuts_is_not_compared_with_its_history(world: World) -> None:
    """The production rows: history holds 22 Nov whole (924 of 925), the window only its tail."""
    variables = _build(world, [("2026-11-22", 924, 925)])
    world.build(**variables)
    db = duckdb.connect(str(world.tmp / "world.duckdb"), read_only=True)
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
    assert world.dbt_test(TEST, **variables)


def test_a_closed_day_inside_the_window_is_still_compared(world: World) -> None:
    """A wrong history figure for a day the window covers still fails: the check keeps its teeth."""
    variables = _build(world, [("2026-11-23", 3, 400)])
    world.build(**variables)
    assert not world.dbt_test(TEST, **variables)
