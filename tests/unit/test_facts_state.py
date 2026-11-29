"""Closed-day facts (ADR-024): the plan, one write per closed day, and self-healing after misses."""

import json
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import boto3
import duckdb
import pytest
from moto import mock_aws

from headway_transform import facts_state, handler

TZ = "America/New_York"
# 06:00 local on the next day is 11:00 UTC in November: the 21st closes at 2026-11-22T11:00Z.
BEFORE_CLOSE = datetime(2026, 11, 22, 10, 0, tzinfo=UTC)
AFTER_CLOSE = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


@pytest.fixture
def s3(monkeypatch: pytest.MonkeyPatch) -> Any:
    for k, v in {
        "AWS_DEFAULT_REGION": "us-east-1",
        "AWS_ACCESS_KEY_ID": "t",
        "AWS_SECRET_ACCESS_KEY": "t",
    }.items():
        monkeypatch.setenv(k, v)
    with mock_aws():
        client = boto3.client("s3")
        client.create_bucket(Bucket="raw")
        yield client


def _days(first: str, last: str) -> list[date]:
    a, b = date.fromisoformat(first), date.fromisoformat(last)
    return [date.fromordinal(n) for n in range(a.toordinal(), b.toordinal() + 1)]


def _build(path: Path, days: list[date]) -> str:
    """The database a run leaves: every fact has a row for each service day of the window."""
    con = duckdb.connect(str(path))
    for table in facts_state.FACT_VERSIONS:
        con.execute(f"create table {table} (service_date date, n bigint)")
        for d in days:
            con.execute(f"insert into {table} values ('{d}', 1)")
    con.close()
    return str(path)


def _run(s3: Any, tmp_path: Path, now: datetime, data: list[date]) -> tuple[Any, Any]:
    """One transform run's facts handling: plan, (fake) build of the window, persist."""
    plan = facts_state.plan(s3, "raw", now, 7)
    db = _build(tmp_path / f"{now:%Y%m%dT%H}.duckdb", data)
    written = facts_state.write_closed_days(
        s3, "raw", db, now, timezone=TZ, lookback_days=7, skip=plan.persisted
    )
    return plan, written


def _persisted(s3: Any, table: str = "fct_headways") -> list[str]:
    prefix = f"state/facts/{table}/metric_version={facts_state.FACT_VERSIONS[table]}/"
    keys = [o["Key"] for o in s3.list_objects_v2(Bucket="raw", Prefix=prefix).get("Contents", [])]
    return sorted(k.split("service_date=")[1].split("/")[0] for k in keys)


def _etag(s3: Any, day: str) -> str:
    key = facts_state.key_for(
        "fct_headways", facts_state.FACT_VERSIONS["fct_headways"], date.fromisoformat(day)
    )
    return str(s3.head_object(Bucket="raw", Key=key)["ETag"])


DATA = _days("2026-11-16", "2026-11-23")


def test_the_first_run_computes_every_day_and_persists_the_closed_ones(
    s3: Any, tmp_path: Path
) -> None:
    plan, written = _run(s3, tmp_path, BEFORE_CLOSE, DATA)
    assert plan.persisted == [] and plan.compute == facts_state.window_days(BEFORE_CLOSE, 7)
    # the 21st has not closed yet; the 15th has no data in this fixture and is persisted empty
    assert _persisted(s3) == [
        "2026-11-15", "2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20",
    ]  # fmt: skip
    assert written.written["fct_headways"] == _persisted(s3)


def test_a_day_that_closes_between_two_runs_is_computed_and_persisted_exactly_once(
    s3: Any, tmp_path: Path
) -> None:
    _run(s3, tmp_path, BEFORE_CLOSE, DATA)
    before = _persisted(s3)
    assert "2026-11-21" not in before

    plan, written = _run(s3, tmp_path, AFTER_CLOSE, DATA)
    assert date(2026, 11, 21) in plan.compute  # it was open for the previous run
    assert written.written == {t: ["2026-11-21"] for t in facts_state.FACT_VERSIONS}
    assert _persisted(s3) == [*before, "2026-11-21"]
    etag = _etag(s3, "2026-11-21")

    plan, written = _run(s3, tmp_path, AFTER_CLOSE.replace(hour=13), DATA)
    assert date(2026, 11, 21) in plan.persisted and date(2026, 11, 21) not in plan.compute
    assert written.n_written == 0  # nothing new: the 22nd is still open
    assert _etag(s3, "2026-11-21") == etag  # never rewritten


def test_a_run_after_missed_runs_persists_every_unpersisted_closed_day(
    s3: Any, tmp_path: Path
) -> None:
    _run(s3, tmp_path, BEFORE_CLOSE, DATA)
    # no run for three days: the 21st, 22nd and 23rd all closed in the meantime
    later = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
    data = _days("2026-11-17", "2026-11-24")
    plan, written = _run(s3, tmp_path, later, data)
    assert {date(2026, 11, d) for d in (21, 22, 23)} <= set(plan.compute)  # none was persisted
    assert written.written == {
        t: ["2026-11-21", "2026-11-22", "2026-11-23"] for t in facts_state.FACT_VERSIONS
    }
    assert _persisted(s3)[-3:] == ["2026-11-21", "2026-11-22", "2026-11-23"]
    # and the run after that loads them all
    plan, written = _run(s3, tmp_path, later.replace(hour=14), data)
    assert [d.isoformat() for d in plan.persisted][-3:] == [
        "2026-11-21",
        "2026-11-22",
        "2026-11-23",
    ]
    assert written.n_written == 0


def test_a_day_missing_one_table_is_computed_again(s3: Any, tmp_path: Path) -> None:
    _run(s3, tmp_path, AFTER_CLOSE, DATA)
    key = facts_state.key_for("fct_stop_predictions", 1, date(2026, 11, 20))
    s3.delete_object(Bucket="raw", Key=key)  # e.g. an interrupted write
    plan, written = _run(s3, tmp_path, AFTER_CLOSE.replace(hour=13), DATA)
    assert date(2026, 11, 20) in plan.compute
    assert written.written == {"fct_stop_predictions": ["2026-11-20"]}  # only the gap is filled


def test_a_new_version_starts_from_nothing_next_to_the_old_one(s3: Any, tmp_path: Path) -> None:
    _run(s3, tmp_path, AFTER_CLOSE, DATA)
    bumped = {
        **facts_state.FACT_VERSIONS,
        "fct_headways": facts_state.FACT_VERSIONS["fct_headways"] + 1,
    }
    plan = facts_state.plan(s3, "raw", AFTER_CLOSE, 7, bumped)
    assert plan.persisted == [] and len(plan.compute) == 9
    assert _persisted(s3)  # version 1 stays where it was


def test_the_plan_is_reported_as_computed_versus_loaded_days(s3: Any, tmp_path: Path) -> None:
    _run(s3, tmp_path, BEFORE_CLOSE, DATA)
    plan, _ = _run(s3, tmp_path, AFTER_CLOSE, DATA)
    summary = plan.summary()
    assert summary["facts_loaded_days"][0] == "2026-11-15"
    assert (
        "2026-11-21" in summary["facts_computed_days"]
        and "2026-11-22" in summary["facts_computed_days"]
    )
    assert set(summary["facts_loaded_days"]).isdisjoint(summary["facts_computed_days"])
    assert json.dumps(summary)  # it goes into the run's summary log line


def test_the_dbt_vars_split_the_window_into_compute_and_persisted_days(
    s3: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for k, v in {
        "RAW_BUCKET": "raw", "PUBLIC_BUCKET": "pub", "CITY_ID": "boston",
        "HEADWAY_ENABLE_R2": "true",
    }.items():  # fmt: skip
        monkeypatch.setenv(k, v)
    _run(s3, tmp_path, AFTER_CLOSE, DATA)
    plan = handler._facts_plan(s3, 7, AFTER_CLOSE.replace(hour=14))
    assert plan is not None
    variables = json.loads(handler._variables(7, AFTER_CLOSE, plan))
    assert variables["facts_root"] == "s3://raw/state/facts"
    assert variables["fact_versions"] == facts_state.FACT_VERSIONS
    for table in facts_state.FACT_VERSIONS:
        compute, persisted = (variables["facts_plan"][table][k] for k in ("compute", "persisted"))
        assert set(compute).isdisjoint(persisted)
        assert len(compute) + len(persisted) == 9
        assert "2026-11-21" in persisted


def test_the_kill_switch_and_a_failed_plan_compute_everything(
    s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    for k, v in {"RAW_BUCKET": "raw", "PUBLIC_BUCKET": "pub", "CITY_ID": "boston"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("HEADWAY_ENABLE_R2", "true")
    monkeypatch.setenv("HEADWAY_INCREMENTAL_FACTS", "false")
    assert handler._facts_plan(s3, 7, AFTER_CLOSE) is None
    monkeypatch.setenv("HEADWAY_INCREMENTAL_FACTS", "true")
    monkeypatch.setenv("RAW_BUCKET", "no-such-bucket")  # listing fails: cost time, not correctness
    assert handler._facts_plan(s3, 7, AFTER_CLOSE) is None
    variables = json.loads(handler._variables(7, AFTER_CLOSE, None))
    assert "facts_plan" not in variables


def test_a_rebuild_payload_is_validated() -> None:
    assert facts_state.validate_rebuild(
        {"from": "2026-11-10", "to": "2026-11-12", "metric_version": 1}
    ) == (date(2026, 11, 10), date(2026, 11, 12), 1)
    for bad in (
        {"from": "2026-11-10", "to": "2026-11-12"},
        {"from": "2026-11-12", "to": "2026-11-10", "metric_version": 1},
        {"from": "2026-11-01", "to": "2026-11-20", "metric_version": 1},
        {"from": "2026-11-10", "to": "2026-11-12", "metric_version": 9},
    ):
        with pytest.raises(ValueError):
            facts_state.validate_rebuild(bad)


def test_a_closed_day_without_rows_is_persisted_empty_and_not_computed_again(
    s3: Any, tmp_path: Path
) -> None:
    data = [d for d in DATA if d != date(2026, 11, 18)]  # an outage day: no rows in any fact
    _run(s3, tmp_path, AFTER_CLOSE, data)
    assert "2026-11-18" in _persisted(s3)
    key = facts_state.key_for(
        "fct_headways", facts_state.FACT_VERSIONS["fct_headways"], date(2026, 11, 18)
    )
    path = tmp_path / "part.parquet"
    s3.download_file("raw", key, str(path))
    assert duckdb.sql(f"select count(*) from read_parquet('{path}')").fetchone() == (0,)
    assert [
        c[0] for c in duckdb.sql(f"describe select * from read_parquet('{path}')").fetchall()
    ] == [
        "service_date",
        "n",
    ]  # the schema is kept
    plan, written = _run(s3, tmp_path, AFTER_CLOSE.replace(hour=13), data)
    assert date(2026, 11, 18) in plan.persisted
    assert written.n_written == 0


# ---- per-table plan, per-day backfill


def _put_v1(s3: Any, table: str, day: str) -> None:
    key = facts_state.key_for(table, facts_state.FACT_VERSIONS[table], date.fromisoformat(day))
    s3.put_object(Bucket="raw", Key=key, Body=b"x")


def test_a_version_bump_computes_only_the_bumped_tables(s3: Any) -> None:
    """The first run on a new version builds arrivals and headways, not the tables it keeps."""
    for day in ("2026-11-20", "2026-11-21"):
        _put_v1(s3, "int_vehicle_stop_events", day)
        _put_v1(s3, "fct_stop_predictions", day)
    plan = facts_state.plan(s3, "raw", BEFORE_CLOSE, 3)
    bumped = {d.isoformat() for d in plan.tables["fct_headways"].compute}
    kept = {d.isoformat() for d in plan.tables["int_vehicle_stop_events"].compute}
    assert {"2026-11-20", "2026-11-21"} <= bumped
    assert kept.isdisjoint({"2026-11-20", "2026-11-21"}) and "2026-11-22" in kept
    assert plan.persisted == []  # a day is loaded only when every table loads it
    assert plan.skip["fct_stop_predictions"] == _days("2026-11-20", "2026-11-21")


class _Rebuild:
    """Fake dbt for rebuild_facts: builds the tables the plan computes, one row for the day."""

    def __init__(self, db: str, fail_on: str | None = None) -> None:
        self.db, self.fail_on, self.calls = db, fail_on, []

    def __call__(self, args: list[str]) -> Any:
        variables = json.loads(args[args.index("--vars") + 1])
        self.calls.append((args, variables))
        plan = variables["facts_plan"]
        days = sorted({d for t in plan.values() for d in t["compute"]})
        if self.fail_on in days:
            raise handler.TransformError("dbt build failed")
        con = duckdb.connect(self.db)
        for table, tp in plan.items():
            if tp["compute"]:
                con.execute(f"create or replace table {table} (service_date date, n bigint)")
                for d in tp["compute"]:
                    con.execute(f"insert into {table} values (date '{d}', 1)")
        con.close()
        return handler.DbtOutcome(True)


@pytest.fixture
def rebuild(s3: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    for k, v in {
        "RAW_BUCKET": "raw", "PUBLIC_BUCKET": "pub", "CITY_ID": "boston",
        "HEADWAY_ENABLE_R2": "true", "HEADWAY_DUCKDB_PATH": str(tmp_path / "r.duckdb"),
    }.items():  # fmt: skip
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(handler, "_now", lambda: datetime(2026, 11, 23, 12, 0, tzinfo=UTC))
    monkeypatch.setattr(handler, "release_dbt_connections", lambda: None)
    for day in ("2026-11-20", "2026-11-21", "2026-11-22"):
        _put_v1(s3, "int_vehicle_stop_events", day)
        _put_v1(s3, "fct_stop_predictions", day)
    fake = _Rebuild(str(tmp_path / "r.duckdb"))
    monkeypatch.setattr(handler, "run_dbt", fake)
    return fake


def _run_record() -> Any:
    return handler.RunRecord("r", "rebuild_facts", datetime(2026, 11, 23, 12, tzinfo=UTC))


def test_rebuild_builds_only_the_bumped_tables_one_day_at_a_time_newest_first(
    s3: Any, rebuild: Any
) -> None:
    out = handler._rebuild_facts(
        time.monotonic(), s3, _run_record(), date(2026, 11, 20), date(2026, 11, 22), 3
    )
    assert out["days_done"] == ["2026-11-22", "2026-11-21", "2026-11-20"] and not out["partial"]
    assert out["written"]["fct_headways"] == ["2026-11-22", "2026-11-21", "2026-11-20"]
    assert sorted(out["written"]) == ["fct_headways", "fct_reconstructed_arrivals"]
    args, variables = rebuild.calls[0]
    assert args[:2] == ["build", "--select"] and "+fct_headways" in args
    assert "tag:s3_load" not in args and "test" not in args[0]  # no marts, no tests
    plan = variables["facts_plan"]
    assert plan["int_vehicle_stop_events"] == {"compute": [], "persisted": ["2026-11-22"]}
    assert plan["fct_headways"]["compute"] == ["2026-11-22"]
    assert plan["fct_stop_predictions"] == {"compute": [], "persisted": []}  # not read, not built
    # the events are in state: only the manifests (the service dates) are staged
    assert variables["staging_days"]["*"] == []
    assert variables["staging_days"]["stg_manifest_entries"] == [
        "2026-11-21", "2026-11-22", "2026-11-23"
    ]  # fmt: skip
    assert _persisted(s3) == ["2026-11-20", "2026-11-21", "2026-11-22"]


def test_a_failure_keeps_the_days_finished_before_it(s3: Any, rebuild: Any) -> None:
    rebuild.fail_on = "2026-11-21"
    with pytest.raises(handler.TransformError):
        handler._rebuild_facts(
            time.monotonic(), s3, _run_record(), date(2026, 11, 20), date(2026, 11, 22), 3
        )
    assert _persisted(s3) == ["2026-11-22"]  # the day built before the failure is not lost
    rebuild.fail_on = None  # the same payload continues where it stopped
    out = handler._rebuild_facts(
        time.monotonic(), s3, _run_record(), date(2026, 11, 20), date(2026, 11, 22), 3
    )
    assert out["existing"] >= 2 and _persisted(s3) == ["2026-11-20", "2026-11-21", "2026-11-22"]
    assert len(rebuild.calls) == 4  # 22, 21 (failed), then 21 and 20: 22 is not built again


def test_it_stops_before_a_day_that_does_not_fit_and_says_what_remains(
    s3: Any, rebuild: Any
) -> None:
    class Ctx:
        left = [400.0, 20.0]  # seconds left before the first and the second day

        def get_remaining_time_in_millis(self) -> int:
            return int(self.left.pop(0) * 1000)

    out = handler._rebuild_facts(
        time.monotonic(),
        s3,
        _run_record(),
        date(2026, 11, 20),
        date(2026, 11, 22),
        3,
        context=Ctx(),
    )
    assert out["days_done"] == ["2026-11-22"] and out["partial"]
    assert out["days_remaining"] == ["2026-11-21", "2026-11-20"]
    assert _persisted(s3) == ["2026-11-22"]


def test_a_day_that_is_not_closed_is_not_built_and_a_missing_input_is_staged(
    s3: Any, rebuild: Any
) -> None:
    out = handler._rebuild_facts(
        time.monotonic(), s3, _run_record(), date(2026, 11, 22), date(2026, 11, 23), 3
    )
    assert out["days_not_closed"] == ["2026-11-23"] and out["days_done"] == ["2026-11-22"]
    s3.delete_object(
        Bucket="raw",
        Key=facts_state.key_for("int_vehicle_stop_events", 1, date(2026, 11, 21)),
    )
    handler._rebuild_facts(
        time.monotonic(), s3, _run_record(), date(2026, 11, 21), date(2026, 11, 21), 3
    )
    variables = rebuild.calls[-1][1]
    assert variables["facts_plan"]["int_vehicle_stop_events"]["compute"] == ["2026-11-21"]
    assert variables["staging_days"]["*"] == ["2026-11-20", "2026-11-21", "2026-11-22"]


def test_a_derived_table_that_is_empty_while_its_input_is_not_is_not_persisted(
    tmp_path: Path,
) -> None:
    """The first per-day build wrote empty arrivals (no schedule: the inputs were not staged):
    a partition is never rewritten, so an empty derivation of a non-empty input is refused."""
    db = str(tmp_path / "c.duckdb")
    con = duckdb.connect(db)
    con.execute(
        "create table int_vehicle_stop_events (service_date date, exclusion_reason varchar)"
    )
    con.execute("insert into int_vehicle_stop_events values ('2026-11-22', null)")
    con.execute("create table fct_reconstructed_arrivals (service_date date)")
    con.close()
    tables = {"fct_reconstructed_arrivals": 3}
    with pytest.raises(ValueError, match="inputs were not built"):
        facts_state.check_day(db, date(2026, 11, 22), tables)
    facts_state.check_day(db, date(2026, 11, 23), tables)  # a day with no events may be empty
    con = duckdb.connect(db)
    con.execute("insert into fct_reconstructed_arrivals values ('2026-11-22')")
    con.close()
    facts_state.check_day(db, date(2026, 11, 22), tables)
