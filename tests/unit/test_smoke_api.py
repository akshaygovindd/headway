"""scripts/smoke_api.sh against a real local API process: passes a sound API, fails a broken one."""

import json
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

import api_gold

ROOT = Path(__file__).resolve().parents[2]
SMOKE = ROOT / "scripts/smoke_api.sh"
ORIGIN = "https://site.example.vercel.app"


@contextmanager
def api(data_root: Path | str) -> Iterator[str]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {
        "HEADWAY_DATA_URL": f"file://{data_root}",
        "API_CORS_ORIGINS": ORIGIN,
        "PATH": "/usr/bin:/bin",
    }
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "headway_api.app:create_app", "--factory",
         "--port", str(port), "--log-level", "warning"],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/docs", timeout=1)
                break
            except OSError:
                time.sleep(0.1)
        yield f"http://127.0.0.1:{port}"
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def smoke(base: str, *flags: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SMOKE), base, *flags], capture_output=True, text=True, check=False, timeout=120
    )


@pytest.fixture(scope="module")
def good(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("smoke")
    api_gold.build(base)
    return base


def test_a_sound_api_passes_every_endpoint_and_the_failure_checks(good: Path) -> None:
    with api(good) as base:
        done = smoke(base, "--origin", ORIGIN)
    assert done.returncode == 0, done.stdout
    out = done.stdout
    for path in ("/v1/lines/Red/reliability", "/v1/lines/Green-B/segments", "/v1/forecast/Red",
                 "/v1/slo", "/v1/meta", "/v1/slow-zones", "/v1/incidents"):  # fmt: skip
        assert f"PASS  GET {path}" in out or f"WARN  GET {path}" in out, path
    assert "unknown line is 422" in out and "a request over 2 KiB is 413" in out
    assert f"PASS  CORS allows {ORIGIN}" in out and "PASS  CORS refuses another origin" in out
    assert " 0 failed" in out


def test_every_endpoint_of_the_api_is_smoked(good: Path) -> None:
    spec = json.loads((ROOT / "web/src/lib/openapi.json").read_text())
    expected = {p for p in spec["paths"] if p.startswith("/v1")}
    with api(good) as base:
        out = smoke(base).stdout
    smoked = {line.split()[2].split("?")[0] for line in out.splitlines() if " GET /v1/" in line}
    for template in expected:
        sample = template.replace("{line}", "Red")
        assert sample in smoked, template


def test_an_api_with_an_unreadable_export_fails_naming_each_endpoint(
    good: Path, tmp_path: Path
) -> None:
    shutil.copytree(good, tmp_path / "x")
    (tmp_path / "x/gold/manifest.json").unlink()
    with api(tmp_path / "x") as base:
        done = smoke(base)
    assert done.returncode == 1
    assert "FAIL  GET /v1/lines/Red/reliability  status 502" in done.stdout
    assert "FAIL  GET /v1/slo  status 502" in done.stdout


def test_a_missing_table_fails_unless_not_available_is_allowed(good: Path, tmp_path: Path) -> None:
    shutil.copytree(good, tmp_path / "x")
    manifest = json.loads((tmp_path / "x/gold/manifest.json").read_text())
    manifest["row_counts"].pop("agg_marey_last_hour")  # a Release 4 table not exported yet
    (tmp_path / "x/gold/manifest.json").write_text(json.dumps(manifest))
    with api(tmp_path / "x") as base:
        strict = smoke(base)
        lenient = smoke(base, "--allow-not-available")
    assert strict.returncode == 1 and "FAIL  GET /v1/lines/Red/marey  status 404" in strict.stdout
    assert lenient.returncode == 0, lenient.stdout
    assert "PASS  GET /v1/lines/Red/marey  not published (404 not_available)" in lenient.stdout


def test_a_provenance_field_that_is_gone_fails(good: Path, tmp_path: Path) -> None:
    shutil.copytree(good, tmp_path / "x")
    manifest = json.loads((tmp_path / "x/gold/manifest.json").read_text())
    manifest.pop("exported_at")
    (tmp_path / "x/gold/manifest.json").write_text(json.dumps(manifest))
    with api(tmp_path / "x") as base:
        done = smoke(base)
    assert done.returncode == 1 and "provenance.exported_at is empty" in done.stdout


def test_cors_for_the_wrong_origin_fails(good: Path) -> None:
    with api(good) as base:
        done = smoke(base, "--origin", "https://another-site.example")
    assert done.returncode == 1
    assert "FAIL  CORS allows https://another-site.example" in done.stdout


def test_usage_and_an_unreachable_api(tmp_path: Path) -> None:
    assert smoke("http://127.0.0.1:1").returncode == 1
    assert subprocess.run([str(SMOKE)], capture_output=True, text=True, check=False).returncode == 2
