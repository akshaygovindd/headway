import importlib
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILES = {
    "curate": "headway.curate.handler.curate_handler",
    "transform": "headway_transform.handler.lambda_handler",
    "api": "headway_api.handler.lambda_handler",
}


def _cmd(name: str) -> str:
    text = (ROOT / "docker" / f"{name}.Dockerfile").read_text()
    match = re.search(r'^CMD \["([^"]+)"\]', text, re.MULTILINE)
    assert match, f"{name}: no CMD"
    return match.group(1)


@pytest.mark.parametrize("name", sorted(DOCKERFILES))
def test_cmd_names_an_importable_handler(name: str) -> None:
    assert _cmd(name) == DOCKERFILES[name]
    module, func = DOCKERFILES[name].rsplit(".", 1)
    assert callable(getattr(importlib.import_module(module), func))


def test_static_handler_exists_for_the_curate_image() -> None:
    from headway.curate import handler

    assert callable(handler.static_handler)


def _docker_ready() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True, check=False).returncode == 0


@pytest.mark.skipif(not _docker_ready(), reason="docker daemon not available")
@pytest.mark.parametrize("name", sorted(DOCKERFILES))
def test_dockerfile_passes_build_checks(name: str) -> None:
    proc = subprocess.run(
        ["docker", "build", "--check", "-f", f"docker/{name}.Dockerfile", "."],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert proc.returncode == 0, proc.stdout + proc.stderr


PINNED_DUCKDB = "1.5.6"  # MotherDuck support constraint, see ADR-012


def test_duckdb_is_pinned_to_the_motherduck_supported_version() -> None:
    import duckdb

    assert duckdb.__version__ == PINNED_DUCKDB
    for rel in ("pyproject.toml", "dbt/pyproject.toml"):
        assert f'"duckdb=={PINNED_DUCKDB}"' in (ROOT / rel).read_text(), rel
    assert (
        f"duckdb.__version__ == '{PINNED_DUCKDB}'"
        in (ROOT / "docker" / "transform.Dockerfile").read_text()
    )


def test_transform_image_carries_exactly_the_serving_modules_of_headway_ml() -> None:
    """The transform loads headway_ml.serving; every headway_ml module it imports is copied."""
    text = (ROOT / "docker" / "transform.Dockerfile").read_text()
    copied = set(re.findall(r"ml/headway_ml/(\w+)\.py", text))
    seen = {"__init__", "serving"}
    todo = ["serving"]
    while todo:
        src = (ROOT / "ml" / "headway_ml" / f"{todo.pop()}.py").read_text()
        for mod in re.findall(
            r"^(?:from headway_ml import ([\w, ]+)|from headway_ml\.(\w+) import)", src, re.M
        ):
            for name in [n.strip() for n in (mod[0] or mod[1]).split(",") if n.strip()]:
                if name not in seen:
                    seen.add(name)
                    todo.append(name)
    assert seen <= copied, f"not copied into the transform image: {sorted(seen - copied)}"
    assert not copied & {"train", "tracking", "backtest", "train_handler", "s3store"}
    assert "libgomp" in text


def test_transform_image_bakes_the_git_sha_the_manifest_records() -> None:
    text = (ROOT / "docker" / "transform.Dockerfile").read_text()
    assert "ARG GIT_SHA" in text and "HEADWAY_GIT_SHA=${GIT_SHA}" in text
    assert (
        '[ $$name = transform ]; then args="--build-arg GIT_SHA' in (ROOT / "Makefile").read_text()
    )


def test_transform_image_carries_every_headway_module_the_transform_imports() -> None:
    """The image ships no `headway` package but release.py and storage.py; a transform import of
    any other module would fail at cold start (found by the 30 Nov rehearsal under docker)."""
    import re

    text = (ROOT / "docker" / "transform.Dockerfile").read_text()
    copied = {
        Path(p).stem
        for line in text.splitlines()
        if line.startswith("COPY src/headway/")
        for p in line.split()[1:-1]
    }
    assert {"release", "storage"} <= copied

    def imported(path: Path) -> set[str]:
        src = path.read_text()
        found = set(re.findall(r"^\s*from headway\.(\w+) import", src, re.M))
        found |= set(re.findall(r"^\s*from headway import (\w+)", src, re.M))
        return found

    needed = set().union(*(imported(p) for p in (ROOT / "dbt" / "headway_transform").glob("*.py")))
    for module in ("release", "storage"):  # modules those two import must be copied as well
        needed |= imported(ROOT / "src" / "headway" / f"{module}.py")
    assert needed <= copied, f"not copied into the transform image: {sorted(needed - copied)}"
