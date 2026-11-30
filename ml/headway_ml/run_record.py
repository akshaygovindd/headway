"""The training run record: ``models/forecast/last_run.json``.

Written at the end of every training run, by whichever host ran it (the Lambda or the GitHub
Actions job), and rewritten as a failure by the job's last step when the run died before it could
write its own. The transform reads it every hour and emits ``TrainJobFailed`` for the alarm
``headway-train-job-failed`` (a failed last run, or no run for longer than ``STALE_AFTER_DAYS``).
It is one small object next to the registry, so a host needs no permission beyond the registry's.
"""

import json
import os
import time
from datetime import UTC, datetime
from typing import Any

from headway_ml import registry

KEY = f"{registry.PREFIX}/last_run.json"
STALE_AFTER_DAYS = 9  # weekly, plus a day for a late scheduled run and a day to notice
OK_STATUSES = frozenset({"trained", "baselines_only", "no_data", "skipped_locked"})


def _now() -> datetime:
    return datetime.now(UTC)


def host() -> str:
    return "github_actions" if os.environ.get("GITHUB_ACTIONS") == "true" else "lambda"


def run_url() -> str | None:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return None
    env = os.environ
    server = env.get("GITHUB_SERVER_URL", "https://github.com")
    return (
        f"{server}/{env.get('GITHUB_REPOSITORY', '')}/actions/runs/{env.get('GITHUB_RUN_ID', '')}"
    )


def record(
    summary: dict[str, Any], started_at: datetime, started: float, error: str | None = None
) -> dict[str, Any]:
    """The run record of a finished run. ``summary`` is what ``_train`` returned (or {})."""
    status = "failed" if error else str(summary.get("status") or "skipped_locked")
    if not error and "skipped" in summary:
        status = "skipped_locked"
    return {
        "status": status,
        "host": host(),
        "started_at": started_at.isoformat(),
        "finished_at": _now().isoformat(),
        "duration_ms": round((time.monotonic() - started) * 1000),
        "examples": summary.get("examples"),
        "model_version": summary.get("model_version"),
        "mlflow_run_id": summary.get("run_id"),
        "gate_passed_lines": summary.get("gate_passed_lines", []),
        "git_sha": os.environ.get("HEADWAY_GIT_SHA") or os.environ.get("GITHUB_SHA") or "unknown",
        "workflow_run": run_url(),
        "error": error,
    }


def write(s3: Any, bucket: str, rec: dict[str, Any]) -> None:
    s3.put_object(
        Bucket=bucket,
        Key=KEY,
        Body=json.dumps(rec, indent=2, sort_keys=True, default=str).encode(),
        ContentType="application/json",
        CacheControl="max-age=60",
    )


def read(s3: Any, bucket: str) -> dict[str, Any] | None:
    try:
        return json.loads(s3.get_object(Bucket=bucket, Key=KEY)["Body"].read())  # type: ignore[no-any-return]
    except s3.exceptions.NoSuchKey:
        return None


def signal(rec: dict[str, Any] | None, now: datetime) -> tuple[int, float] | None:
    """(TrainJobFailed, age in days) for a run record; None when there is no record yet.

    Failed is 1 when the last run failed, or when the last run finished more than
    ``STALE_AFTER_DAYS`` ago (the workflow stopped running, for instance because GitHub paused a
    schedule on an idle repository)."""
    if rec is None:
        return None
    age = (now - datetime.fromisoformat(rec["finished_at"])).total_seconds() / 86400
    failed = rec.get("status") not in OK_STATUSES or age > STALE_AFTER_DAYS
    return int(failed), round(age, 2)
