"""`make deploy` creates a repository a newly enabled switch needs before it pushes to it."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/ensure_ecr_repos.sh"

PLAN_OK = """Terraform will perform the following actions:

  # aws_ecr_lifecycle_policy.pipeline["{n}"] will be created
  # aws_ecr_repository.pipeline["{n}"] will be created

Plan: 2 to add, 0 to change, 0 to destroy.
"""


# A terraform that validates like variables.tf: an enabled switch needs its image URI, from
# terraform.tfvars or a -var (which wins), or the plan fails before it plans anything.
TERRAFORM_STUB = """#!PYTHON
import os, re, sys
args = sys.argv[1:]
open(os.environ["TF_LOG_FILE"], "a").write(" ".join(args) + "\\n")
if args[0] == "plan":
    tfvars = {}
    if os.path.exists("terraform.tfvars"):
        for line in open("terraform.tfvars"):
            m = re.match(r'\\s*(\\w+)\\s*=\\s*"?([^"\\n]*)"?\\s*$', line)
            if m:
                tfvars[m.group(1)] = m.group(2)
    for a in args:
        m = re.match(r"-var=(\\w+)=(.*)$", a)
        if m:
            tfvars[m.group(1)] = m.group(2)
    for switch, var in (("enable_r3", "train_image_uri"), ("enable_r4", "api_image_uri")):
        if tfvars.get(switch) == "true" and not tfvars.get(var):
            print("Error: Invalid value for variable: " + switch + " deploys a Lambda: set " + var)
            sys.exit(1)
    sys.stdout.write(open(os.environ["PLAN_FILE"]).read())
"""


def run(
    tmp_path: Path, missing: list[str], plan: str, *images: str, tfvars: str = ""
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "terraform.log"
    (bin_dir / "aws").write_text(
        '#!/bin/sh\nfor m in $MISSING; do [ "$4" = "headway-$m" ] && exit 254; done\nexit 0\n'
    )
    (bin_dir / "terraform").write_text(TERRAFORM_STUB.replace("PYTHON", sys.executable))
    for tool in ("aws", "terraform"):
        (bin_dir / tool).chmod(0o755)
    tf_dir = tmp_path / "tf"
    tf_dir.mkdir()
    (tf_dir / "terraform.tfvars").write_text(tfvars)
    (tmp_path / "plan.txt").write_text(plan)
    env = {
        **os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "ECR_TF_DIR": str(tf_dir),
        "MISSING": " ".join(missing), "TF_LOG_FILE": str(log),
        "PLAN_FILE": str(tmp_path / "plan.txt"),
    }  # fmt: skip
    done = subprocess.run(
        [str(SCRIPT), "us-east-1", *images], capture_output=True, text=True, env=env, check=False
    )
    calls = log.read_text().splitlines() if log.exists() else []
    return done, calls


def test_nothing_is_planned_when_every_repository_exists(tmp_path: Path) -> None:
    done, calls = run(tmp_path, [], "", "curate", "transform")
    assert done.returncode == 0 and calls == []
    assert "exist" in done.stdout


def test_a_missing_train_repository_is_planned_alone_and_applied(tmp_path: Path) -> None:
    done, calls = run(
        tmp_path, ["train"], PLAN_OK.replace("{n}", "train"), "curate", "transform", "train"
    )
    assert done.returncode == 0, done.stderr
    plan, apply = calls
    assert plan.startswith("plan ") and "-out=ecrplan" in plan
    assert 'aws_ecr_repository.pipeline["train"]' in plan
    assert 'aws_ecr_lifecycle_policy.pipeline["train"]' in plan
    targeted = " ".join(a for a in plan.split() if a.startswith("-target="))
    assert "curate" not in targeted and "transform" not in targeted and "api" not in targeted
    assert apply == "apply -input=false ecrplan"  # the plan that was shown is the one applied
    assert "Plan: 2 to add, 0 to change, 0 to destroy." in done.stdout  # and it was shown


def test_the_r4_api_repository_is_created_the_same_way(tmp_path: Path) -> None:
    done, calls = run(
        tmp_path, ["api"], PLAN_OK.replace("{n}", "api"), "curate", "transform", "train", "api"
    )
    assert done.returncode == 0 and 'aws_ecr_repository.pipeline["api"]' in calls[0]
    assert 'pipeline["train"]' not in calls[0]


def test_both_new_repositories_in_one_targeted_plan(tmp_path: Path) -> None:
    plan = PLAN_OK.replace("{n}", "train") + PLAN_OK.replace("{n}", "api")
    done, calls = run(tmp_path, ["train", "api"], plan, "curate", "transform", "train", "api")
    assert done.returncode == 0
    assert 'pipeline["train"]' in calls[0] and 'pipeline["api"]' in calls[0] and len(calls) == 2


SWITCHES = 'enable_r3 = true\nenable_r4 = true\ntrain_image_uri = "x/headway-train:t"\n'


def test_a_first_switch_on_plans_with_a_placeholder_for_the_empty_image_uri(
    tmp_path: Path,
) -> None:
    # enable_r4 with no api_image_uri yet: variables.tf refuses a plan without the placeholder
    done, calls = run(
        tmp_path, ["api"], PLAN_OK.replace("{n}", "api"), "curate", "transform", "train", "api",
        tfvars=SWITCHES,
    )  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr
    assert "-var=api_image_uri=placeholder.invalid/headway-api:placeholder" in calls[0]
    assert "-var=train_image_uri" not in calls[0]  # set in tfvars: the real value stands
    assert not (tmp_path / "tf/terraform.tfvars").read_text().count("api_image_uri")  # not written


def test_an_image_uri_set_in_tfvars_is_not_overridden(tmp_path: Path) -> None:
    tfvars = SWITCHES + 'api_image_uri = "x/headway-api:t"\n'
    done, calls = run(
        tmp_path, ["api"], PLAN_OK.replace("{n}", "api"), "train", "api", tfvars=tfvars
    )
    assert done.returncode == 0 and "-var=api_image_uri" not in calls[0]


def test_the_stub_fails_like_variables_tf_without_the_placeholder(tmp_path: Path) -> None:
    # guard on the test itself: the same switches and no image URI fail when nothing supplies one
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "terraform").write_text(TERRAFORM_STUB.replace("PYTHON", sys.executable))
    (bin_dir / "terraform").chmod(0o755)
    (tmp_path / "terraform.tfvars").write_text("enable_r4 = true\n")
    done = subprocess.run(
        [str(bin_dir / "terraform"), "plan"], cwd=tmp_path, capture_output=True, text=True,
        env={**os.environ, "TF_LOG_FILE": str(tmp_path / "l"), "PLAN_FILE": str(tmp_path / "l")},
    )  # fmt: skip
    assert done.returncode == 1 and "api_image_uri" in done.stdout


@pytest.mark.parametrize(
    ("plan", "why"),
    [
        (PLAN_OK.replace("{n}", "train").replace("0 to destroy", "1 to destroy"), "destroys"),
        (
            PLAN_OK.replace("{n}", "train")
            + "  # aws_lambda_function.transform will be updated in-place\n",
            "touches more",
        ),
    ],
)
def test_it_aborts_before_applying_when_the_plan_is_more_than_the_repository(
    tmp_path: Path, plan: str, why: str
) -> None:
    done, calls = run(tmp_path, ["train"], plan, "curate", "train")
    assert done.returncode == 1 and why in done.stderr
    assert not any(c.startswith("apply") for c in calls)


def _deploy_dry_run(*flags: str) -> str:
    done = subprocess.run(
        ["make", "-n", "deploy", "IMAGE_TAG=t", *flags], cwd=ROOT, capture_output=True,
        text=True, check=True,
    )  # fmt: skip
    return done.stdout


def test_make_deploy_creates_repositories_after_the_zip_and_before_any_push() -> None:
    plan = _deploy_dry_run("ENABLE_R3=true", "ENABLE_R4=true")
    assert plan.index("build/ingest.zip") < plan.index("scripts/ensure_ecr_repos.sh")
    assert plan.index("scripts/ensure_ecr_repos.sh") < plan.index("docker buildx")
    assert plan.index("scripts/ensure_ecr_repos.sh") < plan.index("docker push")
    assert "scripts/ensure_ecr_repos.sh us-east-1 curate transform train api" in plan


def test_make_deploy_checks_only_the_images_the_switches_enable() -> None:
    assert "ensure_ecr_repos.sh us-east-1 curate transform\n" in _deploy_dry_run(
        "ENABLE_R3=false", "ENABLE_R4=false"
    )
    assert "ensure_ecr_repos.sh us-east-1 curate transform train\n" in _deploy_dry_run(
        "ENABLE_R3=true", "ENABLE_R4=false"
    )


def test_make_deploy_gives_the_registry_to_the_tag_script() -> None:
    plan = _deploy_dry_run("ENABLE_R3=true", "ENABLE_R4=true")
    assert "scripts/set_image_tags.sh infra/main/terraform.tfvars t true true $registry" in plan
    assert ".dkr.ecr.us-east-1.amazonaws.com" in plan
