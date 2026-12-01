"""Write the failed run record when the training job died without one (the workflow's last step).

Standard library and the AWS CLI only, on purpose: this step runs when the training environment
may not exist or may not import (the first run of the workflow failed that way), so it must not
import ``headway_ml``. The record has the shape of ``headway_ml.run_record.record`` and goes to the
same key; ``tests/unit/test_train_workflow_clean_clone.py`` pins the two together.

    python3 record_train_failure.py "why"          needs RAW_BUCKET and AWS credentials
"""

import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime

KEY = "models/forecast/last_run.json"


def run_url() -> str | None:
    env = os.environ
    if env.get("GITHUB_ACTIONS") != "true":
        return None
    server = env.get("GITHUB_SERVER_URL", "https://github.com")
    return (
        f"{server}/{env.get('GITHUB_REPOSITORY', '')}/actions/runs/{env.get('GITHUB_RUN_ID', '')}"
    )


def aws(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["aws", "s3api", *args], capture_output=True, text=True, check=False)


def main(argv: list[str]) -> int:
    why = argv[1] if len(argv) > 1 else "the training job failed before it wrote a record"
    bucket = os.environ.get("RAW_BUCKET", "")
    if not bucket:
        print("::warning::RAW_BUCKET is not set: no failure record written")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        existing_path = os.path.join(tmp, "existing.json")
        got = aws("get-object", "--bucket", bucket, "--key", KEY, existing_path)
        if got.returncode == 0:
            with open(existing_path) as f:
                existing = json.load(f)
            if existing.get("status") == "failed" and existing.get("workflow_run") == run_url():
                print(json.dumps(existing, sort_keys=True))  # this run already recorded why
                return 0
        now = datetime.now(UTC).isoformat()
        env = os.environ
        rec: dict[str, object] = {
            "status": "failed",
            "host": "github_actions" if env.get("GITHUB_ACTIONS") == "true" else "lambda",
            "started_at": now,
            "finished_at": now,
            "duration_ms": 0,
            "examples": None,
            "model_version": None,
            "mlflow_run_id": None,
            "gate_passed_lines": [],
            "git_sha": env.get("HEADWAY_GIT_SHA") or env.get("GITHUB_SHA") or "unknown",
            "workflow_run": run_url(),
            "error": why,
        }
        body = os.path.join(tmp, "rec.json")
        with open(body, "w") as f:
            json.dump(rec, f, indent=2, sort_keys=True)
        put = aws(
            "put-object", "--bucket", bucket, "--key", KEY, "--body", body,
            "--content-type", "application/json", "--cache-control", "max-age=60",
        )  # fmt: skip
        if put.returncode != 0:
            # No credentials (the login step failed) or no permission: the run is red already, and
            # the alarm's staleness check (no run for 9 days) covers a run that never recorded.
            print(f"::warning::failure record not written: {put.stderr.strip()[:300]}")
            return 0
        print(json.dumps(rec, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
