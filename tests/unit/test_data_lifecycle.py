"""docs/DATA_LIFECYCLE.md states the retention and limits that the code and Terraform set."""

import re
import sys
from datetime import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dbt"))

from headway import release  # noqa: E402
from headway_transform import handler, history, observability, state  # noqa: E402

DOC = (ROOT / "docs" / "DATA_LIFECYCLE.md").read_text()
INFRA = ROOT / "infra" / "main"


def test_raw_is_kept_with_only_a_storage_class_transition() -> None:
    storage = (INFRA / "storage.tf").read_text()
    raw = storage[storage.index('resource "aws_s3_bucket_lifecycle_configuration" "raw"') :]
    raw = raw.split("\n}\n", 1)[0]
    assert "expiration" not in raw and "noncurrent_version_expiration" not in raw
    assert "days          = 30" in raw and "STANDARD_IA" in raw and "131072" in raw
    assert "128 KB" in DOC and "after 30 days" in DOC


def test_the_public_bucket_expires_only_tagged_releases_after_seven_days() -> None:
    storage = (INFRA / "storage.tf").read_text()
    public = storage[storage.index('resource "aws_s3_bucket_lifecycle_configuration" "public"') :]
    public = public.split("\n}\n", 1)[0]
    assert '"headway-retention" = "expired"' in public and "days = 7" in public
    assert "releases/" in public
    assert "deleted 7 days later" in DOC and "headway-retention=expired" in DOC


def test_the_release_window_is_the_one_documented() -> None:
    assert release.KEEP_RELEASES == 5 and release.RETENTION_TAG == {"headway-retention": "expired"}
    assert "5 predecessors" in DOC and "five predecessors" in DOC


def test_state_and_history_numbers() -> None:
    assert state.TRANSFORM_RUNS.retention_days == 35 and "last 35 days" in DOC
    assert all(t.retention_days == 35 for t, _ in observability.PERSISTED)
    assert time(6, 0) == history.CLOSE_AFTER_LOCAL and "06:00 local" in DOC
    assert history.MAX_REBUILD_DAYS == 14 and "14 days per call" in DOC
    assert handler.DEFAULT_LOOKBACK_DAYS == 7


def test_the_transform_role_cannot_delete_history_or_gold_and_can_tag_releases() -> None:
    pipeline = (INFRA / "pipeline.tf").read_text()
    policy = pipeline[pipeline.index('data "aws_iam_policy_document" "transform"') :]
    policy = policy.split('\nresource "', 1)[0]
    deletes = re.findall(
        r"actions\s*=\s*\[[^\]]*DeleteObject[^\]]*\]\s*resources\s*=\s*\[([^\]]*)\]", policy
    )
    assert deletes, "the transform policy has delete statements to inspect"
    for resources in deletes:
        assert "history" not in resources and "gold" not in resources, resources
    assert "s3:PutObjectTagging" in policy


def test_log_groups_keep_fourteen_days() -> None:
    for path in INFRA.glob("*.tf"):
        for days in re.findall(r"retention_in_days\s*=\s*(\d+)", path.read_text()):
            assert days == "14", path.name
    assert "CloudWatch logs | 14 days" in DOC


def test_every_backfill_task_in_the_doc_exists_in_the_code() -> None:
    transform = (ROOT / "dbt/headway_transform/handler.py").read_text()
    for task in ("rebuild_facts", "rebuild_history", "rebuild_forecast_examples"):
        assert f'"{task}"' in transform and f'"task":"{task}"' in DOC, task
    curate = (ROOT / "src/headway/curate/handler.py").read_text()
    assert '"backfill_manifests"' in curate and '"task":"backfill_manifests"' in DOC


def test_the_rehearsal_rule_matches_the_deploy_runbook() -> None:
    deploy = (ROOT / "docs/DEPLOY.md").read_text()
    assert "rehearse it" in deploy
    for needle in ("docker --memory=3008m", "1.7 CPUs", "EXCEPT ALL", "3.4"):
        assert needle in deploy and needle in DOC, needle
