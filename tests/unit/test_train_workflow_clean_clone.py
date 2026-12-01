"""The training workflow's install and import commands, run in a clean clone of HEAD.

The first run of .github/workflows/train.yml found no ``headway_ml`` (the package is not installed,
only importable from ml/): nothing local ran the workflow's own commands. This runs them the way
the runner does (clean checkout, the workflow's default working directory, a fresh environment) and
checks that the failure-recording script works without the training environment. Like
``make prepush`` it tests the committed tree: commit first.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/train.yml"


def _workflow() -> dict[str, Any]:
    return yaml.safe_load(WORKFLOW.read_text())  # type: ignore[no-any-return]


def _step(fragment: str) -> str:
    runs = [s["run"] for s in _workflow()["jobs"]["train"]["steps"] if "run" in s]
    return str(next(r for r in runs if fragment in r))


def _clean_env() -> dict[str, str]:
    env = {
        k: v for k, v in os.environ.items() if k not in {"UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV"}
    }
    env.pop("PYTHONPATH", None)  # the runner has none: nothing may make the import work by luck
    return env


@pytest.fixture(scope="module")
def clone(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if shutil.which("uv") is None or shutil.which("git") is None:
        pytest.skip("needs uv and git")
    dest = tmp_path_factory.mktemp("train-clone") / "repo"
    subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(dest)], check=True)
    return dest


def test_install_and_train_commands_import_the_job_in_a_clean_clone(clone: Path) -> None:
    wd = clone / _workflow()["defaults"]["run"]["working-directory"]
    install = _step("uv sync")
    train = re.sub(r"^/usr/bin/time -v ", "", _step("headway_ml.train_job"))
    assert "--help" not in train
    env = _clean_env()
    done = subprocess.run(
        ["bash", "-e", "-c", install], cwd=wd, env=env, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr[-2000:]
    # The workflow's own training command, asked for --help: argparse runs after every import.
    done = subprocess.run(
        ["bash", "-e", "-c", f"{train} --help"], cwd=wd, env=env, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr[-2000:]
    assert "--record-failure" in done.stdout


def test_the_failure_step_runs_without_the_training_environment(tmp_path: Path) -> None:
    step = next(
        s
        for s in _workflow()["jobs"]["train"]["steps"]
        if "record_train_failure" in s.get("run", "")
    )
    command = re.sub(r"\$\{\{[^}]*\}\}", "42", step["run"]).replace("python3", sys.executable)
    # A fake AWS CLI: records the put-object body; the bucket "has" no previous record.
    fake = tmp_path / "bin"
    fake.mkdir()
    out = tmp_path / "put.json"
    aws = fake / "aws"
    aws.write_text(
        "#!/bin/sh\n"
        'case "$2" in\n'
        "  get-object) echo NoSuchKey >&2; exit 254;;\n"
        f'  put-object) while [ $# -gt 0 ]; do [ "$1" = --body ] && cp "$2" {out}; shift; done;;\n'
        "esac\n"
    )
    aws.chmod(aws.stat().st_mode | stat.S_IEXEC)
    env = {
        "PATH": f"{fake}:/usr/bin:/bin",
        "RAW_BUCKET": "b",
        "GITHUB_ACTIONS": "true",
        "GITHUB_REPOSITORY": "o/r",
        "GITHUB_RUN_ID": "42",
        "GITHUB_SHA": "abc",
    }
    wd = ROOT / _workflow()["defaults"]["run"]["working-directory"]
    done = subprocess.run(
        ["bash", "-e", "-c", command], cwd=wd, env=env, capture_output=True, text=True
    )
    assert done.returncode == 0, done.stderr
    rec = json.loads(out.read_text())
    assert rec["status"] == "failed" and rec["workflow_run"].endswith("/o/r/actions/runs/42")
