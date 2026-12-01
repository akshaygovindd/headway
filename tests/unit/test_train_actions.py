"""Weekly training on GitHub Actions: the workflow's configuration, the OIDC role's scope, the
one flag, and parity with the Lambda's gate and run record."""

import fnmatch
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "infra/main"
WORKFLOW = ROOT / ".github/workflows/train.yml"
ACTIONS_TF = (INFRA / "train_actions.tf").read_text()
TRAIN_TF = (INFRA / "train.tf").read_text()
ALERTS_TF = (INFRA / "alerts.tf").read_text()
VARS_TF = (INFRA / "variables.tf").read_text()


def workflow() -> dict[str, Any]:
    doc = yaml.safe_load(WORKFLOW.read_text())
    doc["on"] = doc.pop(True)  # YAML reads the key `on` as the boolean True
    return doc  # type: ignore[no-any-return]


def steps() -> list[dict[str, Any]]:
    return workflow()["jobs"]["train"]["steps"]  # type: ignore[no-any-return]


# ------------------------------------------------------------------------------- the workflow


def test_it_runs_weekly_on_monday_morning_and_by_hand() -> None:
    on = workflow()["on"]
    assert on["schedule"] == [{"cron": "0 6 * * 1"}]
    assert "workflow_dispatch" in on
    # the same minute as the Lambda's schedule: Monday 06:00 UTC
    assert 'schedule_expression = "cron(0 6 ? * MON *)"' in TRAIN_TF


def test_it_uses_oidc_with_no_stored_keys() -> None:
    text = WORKFLOW.read_text()
    assert workflow()["permissions"] == {"contents": "read", "id-token": "write"}
    assert not re.search(r"aws-access-key-id|aws-secret-access-key|secrets\.AWS", text, re.I)
    assert "secrets." not in text
    cred = next(s for s in steps() if s.get("uses", "").startswith("aws-actions/configure-aws"))
    assert cred["with"]["role-to-assume"] == "${{ vars.AWS_TRAIN_ROLE_ARN }}"
    assert cred["with"]["aws-region"] == "us-east-1"


def test_the_runner_is_the_standard_one_unless_a_larger_one_is_named() -> None:
    assert workflow()["jobs"]["train"]["runs-on"] == "${{ vars.TRAIN_RUNNER || 'ubuntu-latest' }}"


def test_it_is_skipped_until_the_role_exists_and_cannot_overlap_itself() -> None:
    job = workflow()["jobs"]["train"]
    assert job["if"] == "${{ vars.AWS_TRAIN_ROLE_ARN != '' }}"
    assert workflow()["concurrency"] == {"group": "train", "cancel-in-progress": False}
    assert job["timeout-minutes"] <= 60


def test_it_runs_the_same_training_code_and_records_a_failure() -> None:
    runs = [s.get("run", "") for s in steps()]
    assert any("python -m headway_ml.train_job" in r for r in runs)
    failure = next(s for s in steps() if "record_train_failure.py" in s.get("run", ""))
    assert failure["if"] == "${{ failure() }}"
    assert "headway_ml" not in failure["run"]  # it must not need what may have failed to import
    assert any("uv sync --frozen" in r for r in runs)  # ml/uv.lock, as the image
    assert workflow()["defaults"]["run"]["working-directory"] == "ml"


def test_it_sets_no_gate_or_sampling_override() -> None:
    env = workflow()["jobs"]["train"]["env"]
    forbidden = re.compile(r"GATE|MAX_ROWS|BOOTSTRAP|REPS|MIN_DAYS|COVERAGE", re.I)
    assert not [k for k in env if forbidden.search(k)], env
    assert env["TRAIN_WINDOW_DAYS"] == "${{ inputs.window_days || '56' }}"
    assert env["HEADWAY_GIT_SHA"] == "${{ github.sha }}"


def test_a_held_lock_outlives_the_job_timeout() -> None:
    job = workflow()["jobs"]["train"]
    assert int(job["env"]["TRAIN_LOCK_STALE_MINUTES"]) > job["timeout-minutes"]


def test_actions_are_pinned_to_a_major_version() -> None:
    for s in steps():
        if "uses" in s:
            assert re.fullmatch(r"[\w./-]+@v\d+", s["uses"]), s["uses"]


# --------------------------------------------------------------------------- the role's scope


def _statement(sid: str, source: str) -> str:
    start = re.search(rf'sid\s+=\s+"{sid}"', source)
    assert start, sid
    return source[start.start() :].split("\n  }\n", 1)[0]


def _resources(sid: str, source: str) -> set[str]:
    body = _statement(sid, source)
    return set(re.findall(r'\}/([^"]+)"', body)) | set(
        re.findall(r'"((?:state|mlflow|models)[^"]*)"', body)
    )


def _subjects() -> list[str]:
    """The subjects the trust accepts, with the variables' defaults substituted."""
    default = {
        name: re.search(rf'variable "{name}" \{{[^}}]*default\s+= "([^"]+)"', VARS_TF, re.S)
        for name in ("github_repository", "github_owner_id", "github_repository_id")
    }
    assert all(default.values()), default
    owner, name = default["github_repository"].group(1).split("/")  # type: ignore[union-attr]
    ids = {
        "var.github_repository": default["github_repository"].group(1),  # type: ignore[union-attr]
        "var.github_owner_id": default["github_owner_id"].group(1),  # type: ignore[union-attr]
        "var.github_repository_id": default["github_repository_id"].group(1),  # type: ignore[union-attr]
        "local.github_owner": owner,
        "local.github_repo_name": name,
    }
    block = ACTIONS_TF[ACTIONS_TF.index("github_main_subjects = [") :].split("]", 1)[0]
    out = []
    for raw in re.findall(r'"(repo:[^"]+)"', block):
        out.append(re.sub(r"\$\{([^}]+)\}", lambda m: ids[m.group(1)], raw))
    return out


def test_the_trust_accepts_no_subject_but_this_repositorys_main_branch() -> None:
    subjects = _subjects()
    assert len(subjects) == 2 and len(set(subjects)) == 2
    for sub in subjects:
        assert "*" not in sub and "?" not in sub
        assert sub.endswith(":ref:refs/heads/main")
        assert re.fullmatch(r"repo:akshaygovindd(@\d+)?/headway(@\d+)?:ref:refs/heads/main", sub)
    rejected = [
        "repo:akshaygovindd/headway:ref:refs/heads/*",
        "repo:akshaygovindd/*",
        "repo:akshaygovindd/headway:ref:refs/heads/dev",
        "repo:akshaygovindd/headway:pull_request",
        "repo:other/headway:ref:refs/heads/main",
        "repo:akshaygovindd@97725846/headway@1:ref:refs/heads/main",  # another repository id
    ]
    for sub in rejected:
        assert sub not in subjects, sub


def test_the_trust_is_this_repository_main_branch_through_github_oidc() -> None:
    trust = ACTIONS_TF[ACTIONS_TF.index("train_actions_trust") :].split("\n}\n", 1)[0]
    assert "sts:AssumeRoleWithWebIdentity" in trust
    assert 'values   = ["sts.amazonaws.com"]' in trust
    assert "values   = local.github_main_subjects" in trust
    assert _subjects() == [
        "repo:akshaygovindd/headway:ref:refs/heads/main",
        "repo:akshaygovindd@97725846/headway@1466700770:ref:refs/heads/main",
    ]
    assert "StringEquals" in trust and "StringLike" not in trust  # no wildcard in the subject
    assert '"*"' not in trust
    assert re.search(
        r'variable "github_repository" \{[^}]*default\s+= "akshaygovindd/headway"', VARS_TF, re.S
    )


def test_the_role_has_the_lambda_roles_s3_access_and_nothing_else() -> None:
    for sid in ("ListTrainingPrefixes", "ReadForecastState", "ReadWriteMlflowAndModels"):
        assert _resources(sid, ACTIONS_TF) == _resources(sid, TRAIN_TF), sid
        assert _statement(sid, ACTIONS_TF).count("actions") == _statement(sid, TRAIN_TF).count(
            "actions"
        )
    policy = ACTIONS_TF[ACTIONS_TF.index('"train_actions" {') :]
    assert (
        len(re.findall(r"sid\s+=", policy)) == 3
    )  # no logging, no CloudWatch, no gold, no state/facts
    assert 'resources = ["*"]' not in ACTIONS_TF
    actions = set(re.findall(r'"((?:s3|logs|cloudwatch|ssm|sts|ec2|lambda):[A-Za-z*]+)"', policy))
    actions.discard("s3:prefix")  # a condition key, not an action
    assert actions == {"s3:ListBucket", "s3:GetObject", "s3:PutObject", "s3:DeleteObject"}
    assert "aws_s3_bucket.public" not in policy  # gold is public: the job reads it without a grant


def test_the_role_reaches_exactly_the_keys_training_uses() -> None:
    from headway_transform import forecast_state

    def const(module: str, name: str) -> str:  # read the key from the source: mlflow is not here
        src = (ROOT / "ml/headway_ml" / f"{module}.py").read_text()
        return re.search(rf'^{name}\s*=\s*f?"([^"]+)"', src, re.M).group(1)  # type: ignore[union-attr]

    prefix = const("registry", "PREFIX")
    write = _resources("ReadWriteMlflowAndModels", ACTIONS_TF)
    for key in (
        const("s3store", "DB_KEY"), const("s3store", "LOCK_KEY"),
        "mlflow/artifacts/r/artifacts/features.json", f"{prefix}/latest.json",
        f"{prefix}/v7/model.txt", f"{prefix}/reports/backtest.parquet",
        f"{prefix}/reports/gate_status.parquet", f"{prefix}/last_run.json",
    ):  # fmt: skip
        assert any(fnmatch.fnmatch(key, p) for p in write), key
    read = _resources("ReadForecastState", ACTIONS_TF)
    for name, version in forecast_state.TABLES.values():
        key = forecast_state.key_for(name, version, datetime(2026, 11, 22).date())
        assert any(fnmatch.fnmatch(key, p) for p in read), key
    for denied in ("curated/x", "manifests/x", "state/facts/x", "state/transform_runs/x", "raw/x"):
        assert not any(fnmatch.fnmatch(denied, p) for p in read | write), denied
    assert not any(fnmatch.fnmatch("state/forecast_examples/x", p) for p in write)  # read only


# ------------------------------------------------------------------------------- the one flag


def test_one_flag_picks_the_host_and_defaults_to_the_lambda() -> None:
    block = VARS_TF[VARS_TF.index('variable "training_host"') :].split("\n}\n", 1)[0]
    assert 'default     = "lambda"' in block
    assert 'contains(["lambda", "github_actions"], var.training_host)' in block
    assert 'state = var.training_host == "lambda" ? "ENABLED" : "DISABLED"' in TRAIN_TF
    assert 'train_on_actions = var.enable_r3 && var.training_host == "github_actions"' in ACTIONS_TF
    for resource in ("aws_iam_role.train_actions", "aws_iam_openid_connect_provider.github"):
        assert resource.split(".")[1] in ACTIONS_TF
    assert (
        ACTIONS_TF.count("count = local.train_on_actions")
        + ACTIONS_TF.count("count = local.train_on_actions && var.github_oidc_provider_arn")
        >= 5
    )


def test_the_job_has_an_alarm_like_the_lambda_has() -> None:
    assert 'alarm_name          = "headway-train-job-failed"' in ALERTS_TF
    assert 'metric_name         = "TrainJobFailed"' in ALERTS_TF
    assert "RUNBOOK.md#alarm-headway-train-job-failed" in ALERTS_TF
    assert "headway-train-errors" in ALERTS_TF or "train_errors" in ALERTS_TF  # the Lambda's stays


# --------------------------------------------------------------------------------- parity


def test_the_job_has_no_gate_of_its_own() -> None:
    job = (ROOT / "ml/headway_ml/train_job.py").read_text()
    assert "train_handler._train(" in job  # the Lambda's own function
    assert not re.search(r"GATE_|min_days|21|gate_from_days", job)
    handler = (ROOT / "ml/headway_ml/train_handler.py").read_text()
    assert "data.gate_from_days(gate_days)" in handler and "_train(s3, bucket, db," in handler


def test_the_gate_the_job_uses_is_the_documented_one() -> None:
    src = (ROOT / "ml/headway_ml/data.py").read_text()
    assert re.search(r"GATE_MIN_DAYS = 21\b", src)
    assert re.search(r"GATE_MIN_WEEKEND_DAYS = 3\b", src)
    assert re.search(r"GATE_MIN_COVERAGE_PCT = 70\b", src)
    dbt = (ROOT / "dbt/headway/dbt_project.yml").read_text()
    block = dbt[dbt.index("forecast_gate:") :][:120]
    assert re.findall(r"min_\w+:\s*(\d+)", block) == ["70", "21", "3"]


def test_the_transform_image_carries_the_run_record_it_reads() -> None:
    text = (ROOT / "docker/transform.Dockerfile").read_text()
    assert "ml/headway_ml/run_record.py" in text


def test_the_transform_turns_the_run_record_into_the_alarm_metric(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    from headway_transform import handler

    sys.path.insert(0, str(ROOT / "ml"))
    from headway_ml import run_record

    now = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(handler, "_now", lambda: now)

    class S3:
        class exceptions:  # noqa: N801
            class NoSuchKey(Exception):
                pass

        def __init__(self, rec: dict[str, Any] | None) -> None:
            self.rec = rec

        def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:  # noqa: N803
            assert Key == run_record.KEY
            if self.rec is None:
                raise self.exceptions.NoSuchKey()
            body = json.dumps(self.rec).encode()
            return {"Body": type("B", (), {"read": lambda s: body})()}

    def emitted(rec: dict[str, Any] | None) -> dict[str, float]:
        capsys.readouterr()
        handler._emit_train_job(S3(rec), "raw")  # noqa: SLF001
        out: dict[str, float] = {}
        for line in capsys.readouterr().out.splitlines():
            doc = json.loads(line)
            out.update({k: v for k, v in doc.items() if k in ("TrainJobFailed", "TrainJobAgeDays")})
        return out

    done = (now - timedelta(days=2)).isoformat()
    assert emitted({"status": "trained", "finished_at": done}) == {
        "TrainJobFailed": 0, "TrainJobAgeDays": 2.0
    }  # fmt: skip
    assert emitted({"status": "failed", "finished_at": done})["TrainJobFailed"] == 1
    old = (now - timedelta(days=10)).isoformat()
    assert emitted({"status": "trained", "finished_at": old})["TrainJobFailed"] == 1
    assert emitted(None) == {}  # training has never run: nothing to say yet
