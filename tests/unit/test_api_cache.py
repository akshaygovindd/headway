"""The warm-container gold cache: hit, refresh on a new export, and fallback to remote reads."""

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import api_gold
from headway_api.app import create_app
from headway_api.cache import GoldSource
from headway_api.queries import API_TABLES
from headway_api.settings import Settings


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def remote(tmp_path: Path) -> tuple[str, Path]:
    pub = tmp_path / "pub"
    return api_gold.build(pub), pub


def source(remote_url: str, tmp_path: Path, clock: Clock) -> GoldSource:
    return GoldSource(remote_url, str(tmp_path / "cache"), API_TABLES, 60.0, clock)


def test_first_use_downloads_then_hits_the_local_copy(
    remote: tuple[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url, _ = remote
    clock = Clock()
    src = source(url, tmp_path, clock)
    reads: list[str] = []
    real = src._download

    def counting(manifest: dict[str, object], exported: str) -> str:
        reads.append(exported)
        return real(manifest, exported)

    monkeypatch.setattr(src, "_download", counting)
    snap = src.snapshot()
    assert snap.served_from == "cache" and snap.base.startswith(f"file://{tmp_path}/cache/")
    assert (tmp_path / "cache" / "2026-11-23T000000Z" / "gold" / "agg_slo_rollup.parquet").exists()
    clock.t += 30  # inside the re-check window: no manifest read at all
    (tmp_path / "pub" / "gold" / "manifest.json").unlink()
    assert src.snapshot() is snap
    clock.t += 31  # re-check: the manifest is unreadable, the last export keeps being served
    assert src.snapshot().served_from == "cache"
    assert reads == ["2026-11-23T00:00:00Z"]


def test_unchanged_export_is_not_downloaded_again(
    remote: tuple[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url, _ = remote
    clock = Clock()
    src = source(url, tmp_path, clock)
    src.snapshot()
    clock.t += 61
    monkeypatch.setattr(src, "_download", lambda m, e: pytest.fail("downloaded again"))
    assert src.snapshot().served_from == "cache"


def test_refresh_on_a_new_exported_at(remote: tuple[str, Path], tmp_path: Path) -> None:
    url, pub = remote
    clock = Clock()
    settings = Settings(data_url=url, cache_dir=str(tmp_path / "cache"), recheck_s=60.0)
    client = TestClient(create_app(settings, source(url, tmp_path, clock)))

    def median() -> float:
        body = client.get("/v1/lines/Red/reliability").json()
        assert body["provenance"]["served_from"] == "cache"
        return body["data"]["predicted_deviation"]["rows"][0]["median_predicted_deviation_s"]  # type: ignore[no-any-return]

    assert median() == 60.0
    api_gold.build(pub, exported_at="2026-11-23T01:00:00Z", shift=15.0)
    assert median() == 60.0  # not re-checked yet: the export is the same for up to 60 s
    clock.t += 61
    assert median() == 75.0
    assert sorted(os.listdir(tmp_path / "cache")) == ["2026-11-23T010000Z"]  # the old one is gone
    # the provenance SQL names the public objects, not the local copy
    sql = client.get("/v1/lines/Red/reliability").json()["provenance"]["sql"][0]
    assert str(tmp_path / "cache") not in sql and str(tmp_path / "pub") in sql


def test_download_failure_falls_back_to_remote_reads(
    remote: tuple[str, Path], tmp_path: Path
) -> None:
    url, _ = remote
    blocker = tmp_path / "cache"
    blocker.write_text("a file where the cache directory should be")
    src = source(url, tmp_path, Clock())
    snap = src.snapshot()
    assert snap.served_from == "remote" and snap.base == url
    client = TestClient(create_app(Settings(data_url=url, cache_dir=str(blocker)), src))
    res = client.get("/v1/slo")
    assert res.status_code == 200 and res.json()["provenance"]["served_from"] == "remote"


def test_a_broken_local_copy_falls_back_for_that_request(
    remote: tuple[str, Path], tmp_path: Path
) -> None:
    url, _ = remote
    clock = Clock()
    src = source(url, tmp_path, clock)
    client = TestClient(create_app(Settings(data_url=url, cache_dir=str(tmp_path / "cache")), src))
    assert client.get("/v1/slo").json()["provenance"]["served_from"] == "cache"
    (tmp_path / "cache" / "2026-11-23T000000Z" / "gold" / "agg_slo_rollup.parquet").unlink()
    res = client.get("/v1/slo")
    assert res.status_code == 200 and res.json()["provenance"]["served_from"] == "remote"
    assert res.json()["data"]["slos"][0]["slo_name"] == "transform_success"
    assert client.get("/v1/slo").json()["provenance"]["served_from"] == "remote"  # until re-check
    clock.t += 61  # the next re-check restores the copy for this export
    assert client.get("/v1/slo").json()["provenance"]["served_from"] == "cache"


def test_manifest_unreadable_on_first_use_is_an_error(tmp_path: Path) -> None:
    from headway_mcp import runner

    src = GoldSource(f"file://{tmp_path}/none", str(tmp_path / "c"), API_TABLES)
    with pytest.raises(runner.DataError):
        src.snapshot()


# ---------------------------------------------------------------- release layout (ADR-027)


def _stage_release(pub: Path, release_id: str, scratch: Path, **kw: object) -> None:
    """Build a gold export and move it under gold/releases/<id>/ (the transform's layout)."""
    api_gold.build(scratch, **kw)  # type: ignore[arg-type]
    target = pub / "gold" / "releases" / release_id
    target.parent.mkdir(parents=True, exist_ok=True)
    (scratch / "gold").rename(target)


def _storage(pub: Path) -> object:
    from headway.storage import LocalStorage

    return LocalStorage(pub)


def _median(client: TestClient) -> tuple[float, str | None]:
    body = client.get("/v1/lines/Red/reliability").json()
    row = body["data"]["predicted_deviation"]["rows"][0]
    return row["median_predicted_deviation_s"], body["provenance"]["release_id"]


def test_the_api_reads_the_release_the_pointer_names_and_shows_its_id(tmp_path: Path) -> None:
    from headway import release

    pub = tmp_path / "pub"
    _stage_release(pub, "r1", tmp_path / "s1")
    _stage_release(pub, "r2", tmp_path / "s2", exported_at="2026-11-23T01:00:00Z", shift=15.0)
    st = _storage(pub)
    release.switch_to(st, "gold", "r1")  # type: ignore[arg-type]
    url = f"file://{pub}"
    clock = Clock()
    client = TestClient(
        create_app(
            Settings(data_url=url, cache_dir=str(tmp_path / "cache")), source(url, tmp_path, clock)
        )
    )
    assert _median(client) == (60.0, "r1")  # r2 is staged but not live

    release.switch_to(st, "gold", "r2")  # type: ignore[arg-type]
    clock.t += 61
    assert _median(client) == (75.0, "r2")


def test_rollback_restores_the_known_good_release_for_the_api(tmp_path: Path) -> None:
    from headway import release

    pub = tmp_path / "pub"
    _stage_release(pub, "good", tmp_path / "s1")
    _stage_release(pub, "bad", tmp_path / "s2", exported_at="2026-11-23T01:00:00Z", shift=500.0)
    st = _storage(pub)
    release.switch_to(st, "gold", "good")  # type: ignore[arg-type]
    release.switch_to(st, "gold", "bad")  # type: ignore[arg-type]
    url = f"file://{pub}"
    clock = Clock()
    client = TestClient(
        create_app(
            Settings(data_url=url, cache_dir=str(tmp_path / "cache")), source(url, tmp_path, clock)
        )
    )
    assert _median(client) == (560.0, "bad")
    release.rollback(st, "gold")  # type: ignore[arg-type]
    clock.t += 61
    assert _median(client) == (60.0, "good")


def test_a_data_root_without_a_pointer_still_serves_the_old_layout(
    remote: tuple[str, Path], tmp_path: Path
) -> None:
    url, _ = remote
    snap = source(url, tmp_path, Clock()).snapshot()
    assert snap.release_id is None and snap.gold == "gold"


def test_an_unreadable_pointer_is_an_error_not_the_old_layout(tmp_path: Path) -> None:
    from headway_mcp import runner

    pub = tmp_path / "pub"
    api_gold.build(pub)
    (pub / "gold" / "current.json").write_text("not json")
    src = GoldSource(f"file://{pub}", None, API_TABLES)
    with pytest.raises(runner.DataError):
        src.snapshot()


def test_a_cold_download_fetches_the_tables_in_parallel(
    remote: tuple[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading
    import time
    import urllib.request

    from headway_api import cache

    url, _ = remote
    real = urllib.request.urlopen
    lock = threading.Lock()
    live = {"now": 0, "peak": 0, "calls": 0}

    def slow(u: str, *a: object, **k: object) -> object:
        with lock:
            live["now"] += 1
            live["calls"] += 1
            live["peak"] = max(live["peak"], live["now"])
        time.sleep(0.05)  # a round trip to S3
        try:
            return real(u, *a, **k)
        finally:
            with lock:
                live["now"] -= 1

    monkeypatch.setattr(cache.urllib.request, "urlopen", slow)
    started = time.monotonic()
    snap = source(url, tmp_path, Clock()).snapshot()
    elapsed = time.monotonic() - started
    assert snap.served_from == "cache"
    assert live["calls"] > 3  # several tables, one request each
    assert live["peak"] > 1 and live["peak"] <= cache.DOWNLOAD_WORKERS
    assert elapsed < live["calls"] * 0.05 * 0.8  # clearly faster than one after the other


def test_one_failing_table_download_falls_back_to_remote_reads(
    remote: tuple[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import urllib.request

    from headway_api import cache

    url, _ = remote
    real = urllib.request.urlopen

    def flaky(u: str, *a: object, **k: object) -> object:
        if str(u).endswith("agg_slo_rollup.parquet"):
            raise OSError("connection reset")
        return real(u, *a, **k)

    monkeypatch.setattr(cache.urllib.request, "urlopen", flaky)
    snap = source(url, tmp_path, Clock()).snapshot()
    assert snap.served_from == "remote"  # never unavailable, only not warm
    assert not any(p.name.startswith(".tmp") for p in (tmp_path / "cache").iterdir())  # no litter
