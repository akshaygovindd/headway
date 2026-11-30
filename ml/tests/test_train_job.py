"""The GitHub Actions entry point trains exactly as the Lambda does, with the same gate, and both
hosts leave the same run record."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
import pytest
from headway_ml import data, registry, run_record, s3store, train_handler, train_job
from moto import mock_aws
from test_train_handler import BUCKET, seed

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


@pytest.fixture
def s3(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    for k, v in {"AWS_ACCESS_KEY_ID": "x", "AWS_SECRET_ACCESS_KEY": "x",
                 "AWS_DEFAULT_REGION": "us-east-1", "RAW_BUCKET": BUCKET,
                 "HEADWAY_TRAIN_WORKDIR": str(tmp_path / "work")}.items():  # fmt: skip
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(train_handler, "WORKDIR", tmp_path / "work")
    with mock_aws():
        client = boto3.client("s3")
        client.create_bucket(Bucket=BUCKET)
        yield client


def _record(s3: Any) -> dict[str, Any]:
    return json.loads(s3.get_object(Bucket=BUCKET, Key=run_record.KEY)["Body"].read())  # type: ignore[no-any-return]


def test_the_job_trains_like_the_lambda_with_the_same_gate(s3: Any, tmp_path: Path) -> None:
    seed(s3, tmp_path, gate_days=21)
    lam = train_handler.lambda_handler({}, None)
    job = train_job.run(s3, BUCKET, tmp_path / "job")
    assert lam["status"] == "trained" and job["status"] == "trained"
    assert job["gate_passed_lines"] == lam["gate_passed_lines"] == ["Blue", "Red"]
    assert job["examples"] == lam["examples"]
    assert (lam["model_version"], job["model_version"]) == (1, 2)  # one registry, one MLflow db
    latest = json.loads(s3.get_object(Bucket=BUCKET, Key=registry.LATEST)["Body"].read())
    assert latest["version"] == 2


def test_the_job_does_not_train_a_line_below_the_gate(s3: Any, tmp_path: Path) -> None:
    seed(s3, tmp_path, gate_days=20)  # one service day short of 21
    job = train_job.run(s3, BUCKET, tmp_path / "job")
    assert job["status"] == "baselines_only" and job["model_version"] is None
    assert job["gate_passed_lines"] == []
    assert "Contents" not in s3.list_objects_v2(Bucket=BUCKET, Prefix=registry.LATEST)


def test_the_job_calls_the_lambdas_training_function_unchanged(
    s3: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[Any, ...]] = []

    def fake(*args: Any) -> dict[str, Any]:
        calls.append(args)
        return {"status": "no_data", "examples": 0}

    monkeypatch.setattr(train_handler, "_train", fake)
    rec = train_job.run(s3, BUCKET, tmp_path / "job")
    assert len(calls) == 1 and calls[0][1] == BUCKET and rec["status"] == "no_data"


def test_both_hosts_write_the_same_record_with_their_own_host(
    s3: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(s3, tmp_path, gate_days=5)
    train_handler.lambda_handler({}, None)
    lam = _record(s3)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    monkeypatch.setenv("GITHUB_SHA", "abc123")
    train_job.run(s3, BUCKET, tmp_path / "job")
    job = _record(s3)
    assert set(job) == set(lam)  # one schema
    assert lam["host"] == "lambda" and job["host"] == "github_actions"
    assert job["workflow_run"] == "https://github.com/owner/repo/actions/runs/42"
    assert job["git_sha"] == "abc123" and job["status"] == "baselines_only"
    assert job["error"] is None and job["duration_ms"] >= 0


def test_a_failed_training_run_is_recorded_and_the_process_fails(
    s3: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*a: Any) -> dict[str, Any]:
        raise MemoryError("out of memory")

    monkeypatch.setattr(train_handler, "_train", boom)
    assert train_job.main([]) == 1
    rec = _record(s3)
    assert rec["status"] == "failed" and rec["error"] == "MemoryError: out of memory"
    signal = run_record.signal(rec, datetime.now(UTC))
    assert signal is not None and signal[0] == 1


def test_the_lambda_records_a_failure_before_it_raises(
    s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*a: Any) -> dict[str, Any]:
        raise RuntimeError("bad data")

    monkeypatch.setattr(train_handler, "_train", boom)
    with pytest.raises(RuntimeError):
        train_handler.lambda_handler({}, None)
    assert _record(s3)["status"] == "failed"


def test_record_failure_writes_a_failed_record_for_a_job_that_died(s3: Any) -> None:
    assert train_job.main(["--record-failure", "the runner was killed"]) == 0
    rec = _record(s3)
    assert rec["status"] == "failed" and rec["error"] == "the runner was killed"


def test_record_failure_keeps_the_error_this_run_already_recorded(
    s3: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REPOSITORY", "owner/repo")
    monkeypatch.setenv("GITHUB_RUN_ID", "7")

    def boom(*a: Any) -> dict[str, Any]:
        raise ValueError("no examples")

    monkeypatch.setattr(train_handler, "_train", boom)
    assert train_job.main([]) == 1
    assert train_job.main(["--record-failure", "workflow run 7 failed"]) == 0
    assert _record(s3)["error"] == "ValueError: no examples"  # the specific cause is kept
    monkeypatch.setenv("GITHUB_RUN_ID", "8")  # a different run's record is replaced
    assert train_job.main(["--record-failure", "workflow run 8 failed"]) == 0
    assert _record(s3)["error"] == "workflow run 8 failed"


def test_a_locked_run_is_not_a_failure(s3: Any, tmp_path: Path) -> None:
    s3store.Lock(s3, BUCKET).acquire()
    rec = train_job.run(s3, BUCKET, tmp_path / "job")
    assert rec["status"] == "skipped_locked"
    signal = run_record.signal(rec, datetime.now(UTC))
    assert signal is not None and signal[0] == 0 and signal[1] < 0.01


def test_the_alarm_signal_is_a_failed_last_run_or_a_run_older_than_nine_days() -> None:
    def rec(status: str, days_ago: float) -> dict[str, Any]:
        return {"status": status, "finished_at": (NOW - timedelta(days=days_ago)).isoformat()}

    assert run_record.signal(None, NOW) is None
    assert run_record.signal(rec("trained", 2), NOW) == (0, 2.0)
    assert run_record.signal(rec("baselines_only", 8.9), NOW) == (0, 8.9)
    assert run_record.signal(rec("trained", 9.5), NOW) == (1, 9.5)  # the schedule stopped
    assert run_record.signal(rec("failed", 0.1), NOW) == (1, 0.1)


def test_a_long_run_is_not_taken_for_a_crashed_one_when_the_stale_limit_is_raised(
    s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = s3store.Lock(s3, BUCKET, now=lambda: NOW)
    assert first.acquire()
    later = NOW + timedelta(minutes=45)
    assert s3store.Lock(s3, BUCKET, now=lambda: later).acquire()  # Lambda limit: stale after 20 min
    s3.delete_object(Bucket=BUCKET, Key=s3store.LOCK_KEY)
    assert s3store.Lock(s3, BUCKET, now=lambda: NOW).acquire()
    monkeypatch.setenv("TRAIN_LOCK_STALE_MINUTES", "90")
    assert not s3store.Lock(s3, BUCKET, now=lambda: later).acquire()  # the job's setting


def test_the_gate_constants_are_the_ones_the_acceptance_names() -> None:
    assert (data.GATE_MIN_DAYS, data.GATE_MIN_WEEKEND_DAYS, data.GATE_MIN_COVERAGE_PCT) == (
        21,
        3,
        70,
    )
