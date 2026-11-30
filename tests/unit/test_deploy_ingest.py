"""`make deploy` ships the ingest zip and fails if the function runs different code (INCIDENTS,
"make deploy did not ship the ingest code")."""

import base64
import hashlib
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/verify_ingest_code.sh"


def make_n(target: str) -> str:
    done = subprocess.run(
        ["make", "-n", target, "IMAGE_TAG=t"], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return done.stdout


def test_deploy_rebuilds_the_ingest_zip_before_anything_else_and_verifies_it_after_apply() -> None:
    plan = make_n("deploy")
    assert plan.index("build/ingest.zip") < plan.index("docker buildx")  # the zip is rebuilt first
    assert plan.index("terraform apply") < plan.index("verify_ingest_code.sh")
    assert "verify_ingest_code.sh build/ingest.zip headway-ingest-rt" in plan


def test_the_check_also_runs_when_terraform_has_nothing_to_apply() -> None:
    recipe = (ROOT / "Makefile").read_text()
    deploy = recipe[recipe.index("\ndeploy:") :].split("\n\n", 1)[0]
    assert "nothing to apply" in deploy
    assert deploy.index("nothing to apply") < deploy.index("verify_ingest_code.sh")
    assert "exit 0" not in deploy  # an early exit would skip the check


def _run(
    tmp_path: Path, deployed: str | None, zip_bytes: bytes | None = b"zip"
) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    aws = bin_dir / "aws"
    aws.write_text(f'#!/bin/sh\necho "{deployed}"\n')
    aws.chmod(0o755)
    z = tmp_path / "ingest.zip"
    if zip_bytes is not None:
        z.write_bytes(zip_bytes)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    return subprocess.run(
        [str(SCRIPT), str(z), "headway-ingest-rt", "us-east-1"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def _sha(data: bytes) -> str:
    return base64.b64encode(hashlib.sha256(data).digest()).decode()


def test_passes_when_the_function_runs_the_built_zip(tmp_path: Path) -> None:
    done = _run(tmp_path, _sha(b"zip"))
    assert done.returncode == 0 and _sha(b"zip") in done.stdout


def test_fails_naming_both_hashes_when_the_function_runs_older_code(tmp_path: Path) -> None:
    done = _run(tmp_path, _sha(b"the code from 26 Nov"))
    assert done.returncode == 1
    assert _sha(b"the code from 26 Nov") in done.stderr and _sha(b"zip") in done.stderr
    assert "was not deployed" in done.stderr


def test_fails_when_the_zip_was_not_built(tmp_path: Path) -> None:
    done = _run(tmp_path, _sha(b"zip"), zip_bytes=None)
    assert done.returncode == 1 and "make lambda-zip" in done.stderr
