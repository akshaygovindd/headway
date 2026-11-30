"""Weekly forecast training as a plain process: the GitHub Actions entry point.

``python -m headway_ml.train_job`` runs exactly what the Lambda runs: the same ``_train`` (the
gate, the backtest, the model, the registry entry, the MLflow run and the reports), with the same
MLflow database and lock in the raw bucket. Only the host differs, and it adds the run record
(``run_record``, which the Lambda writes too). The process exits non-zero when training failed.

    python -m headway_ml.train_job                 train
    python -m headway_ml.train_job --record-failure "why"
                                                   write a failed run record (the workflow's
                                                   last step, when the job died without one)
"""

import argparse
import json
import logging
import os
import shutil
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from headway_ml import run_record, train_handler

logger = logging.getLogger("headway_ml.train_job")


def run(s3: Any, bucket: str, workdir: Path) -> dict[str, Any]:
    """Train under the lock and write the run record; returns the run record."""
    from headway_ml import s3store

    started, started_at = time.monotonic(), datetime.now(UTC)
    run_dir = workdir / uuid.uuid4().hex
    summary: dict[str, Any] = {}
    error: str | None = None
    try:
        with s3store.mlflow_db(s3, bucket, run_dir / "mlflow") as db:
            summary = train_handler._train(s3, bucket, db, run_dir / "state", started)  # noqa: SLF001
    except s3store.Locked:
        summary = {"skipped": "locked"}
    except Exception as exc:
        logger.exception("training failed")
        error = f"{type(exc).__name__}: {exc}"
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)
    rec = run_record.record(summary, started_at, started, error)
    run_record.write(s3, bucket, rec)
    return rec


def main(argv: list[str] | None = None) -> int:
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    parser = argparse.ArgumentParser(prog="headway_ml.train_job")
    parser.add_argument("--record-failure", metavar="WHY", default=None)
    args = parser.parse_args(argv)
    import boto3

    bucket = os.environ["RAW_BUCKET"]
    s3 = boto3.client("s3")
    logging.basicConfig(level=logging.INFO)
    if args.record_failure is not None:
        existing = run_record.read(s3, bucket)
        if (
            existing
            and existing["status"] == "failed"
            and existing["workflow_run"] == run_record.run_url()
        ):
            print(json.dumps(existing, sort_keys=True))  # this run already recorded why it failed
            return 0
        now = datetime.now(UTC)
        rec = run_record.record({}, now, time.monotonic(), error=args.record_failure)
        run_record.write(s3, bucket, rec)
        print(json.dumps(rec, sort_keys=True))
        return 0
    rec = run(s3, bucket, Path(os.environ.get("HEADWAY_TRAIN_WORKDIR") or tempfile.gettempdir()))
    print(json.dumps(rec, sort_keys=True))
    return 1 if rec["status"] == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
