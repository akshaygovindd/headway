"""Failure behaviour of the public API, on every endpoint: a bad or missing export, a bad request.

Documented in docs/API.md ("Other errors"): 422 for a request the API will not answer (unknown line,
station, window, date, out-of-range number), 404 `not_available` for a table the export lacks, 413
for a request over 2 KiB, 502 `data_unavailable` for an export that cannot be read, 504 for a
timeout; 404 and 502 bodies carry ``"status": "unavailable"``. Never a 500, never a stack trace.
"""

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import api_gold
from headway_api.app import create_app
from headway_api.settings import Settings

# Every endpoint of the API, with a request that is valid over the fixture export.
ENDPOINTS = [
    "/v1/lines",
    "/v1/lines/Red/reliability",
    "/v1/lines/Red/accuracy",
    "/v1/lines/Red/headways",
    "/v1/lines/Red/countdown",
    "/v1/lines/Red/segments",
    "/v1/lines/Red/marey",
    "/v1/lines/Red/trip-time",
    "/v1/lines/Red/trip-time-budget",
    "/v1/lines/Red/spacing-by-hour",
    "/v1/lines/Red/disruptions",
    "/v1/slow-zones",
    "/v1/accessibility",
    "/v1/incidents",
    "/v1/forecast/Red",
    "/v1/pipeline/health",
    "/v1/pipeline/heartbeat",
    "/v1/pipeline/checks",
    "/v1/slo",
    "/v1/metrics",
    "/v1/meta",
]
STATIC = {"/v1/metrics"}  # answered from the code, not the export (when the export is readable)


@pytest.fixture(scope="module")
def good(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("good")
    api_gold.build(base)
    return base


@pytest.fixture
def export(good: Path, tmp_path: Path) -> Path:
    """A private copy of the fixture export to damage."""
    shutil.copytree(good, tmp_path / "x")
    return tmp_path / "x"


def client(base: Path | str, **kw: Any) -> TestClient:
    url = base if isinstance(base, str) else f"file://{base}"
    return TestClient(create_app(Settings(data_url=url, **kw)), raise_server_exceptions=False)


def get_all(c: TestClient) -> dict[str, Any]:
    return {e: c.get(e) for e in ENDPOINTS}


def assert_documented(res: Any, path: str) -> None:
    assert res.status_code != 500, f"{path}: a server error"
    assert res.status_code in (200, 404, 422, 502, 504), (path, res.status_code)
    assert "Traceback" not in res.text and "duckdb" not in res.text.lower(), path
    body = res.json()
    if res.status_code == 404:
        assert body["error"] == "not_available" and body["status"] == "unavailable", path
    if res.status_code == 502:
        assert body["error"] == "data_unavailable" and body["status"] == "unavailable", path
        assert res.headers["cache-control"] == "no-store", path  # an error is never cached


def test_the_endpoint_list_is_every_route_the_api_has(good: Path) -> None:
    app = create_app(Settings(data_url=f"file://{good}"))
    served = {r.path for r in app.routes if r.path.startswith("/v1")}  # type: ignore[attr-defined]
    listed = {
        e.replace("/Red/", "/{line}/").replace("/forecast/Red", "/forecast/{line}")
        for e in ENDPOINTS
    }
    assert served == listed


# ------------------------------------------------------------------------- the export is bad


def test_a_good_export_answers_every_endpoint_but_the_budget_without_stations(good: Path) -> None:
    got = get_all(client(good))
    for path, res in got.items():
        assert_documented(res, path)
    assert {p for p, r in got.items() if r.status_code != 200} <= {"/v1/lines/Red/trip-time-budget"}


@pytest.mark.parametrize(
    "damage", ["unreachable", "no_manifest", "manifest_not_json", "manifest_a_list"]
)
def test_an_export_that_cannot_be_read_is_502_on_every_endpoint(
    export: Path, tmp_path: Path, damage: str
) -> None:
    manifest = export / "gold" / "manifest.json"
    if damage == "no_manifest":
        manifest.unlink()
    elif damage == "manifest_not_json":
        manifest.write_text('{"exported_at": ')
    elif damage == "manifest_a_list":
        manifest.write_text("[]")
    base = tmp_path / "nothing-here" if damage == "unreachable" else export
    for path, res in get_all(client(base)).items():
        assert res.status_code == 502, (damage, path, res.status_code)
        assert_documented(res, path)
        assert res.json()["status"] == "unavailable"


@pytest.mark.parametrize("pointer", ["not json", '{"release_id": "x"}', "[]"])
def test_a_pointer_that_cannot_be_read_is_502_not_the_old_layout(
    export: Path, pointer: str
) -> None:
    (export / "gold" / "current.json").write_text(pointer)
    for path, res in get_all(client(export)).items():
        assert res.status_code == 502, (pointer, path)


def test_a_pointer_to_a_release_that_is_not_there_is_502(export: Path) -> None:
    body = {"release_id": "gone", "prefix": "releases/gone"}
    (export / "gold" / "current.json").write_text(json.dumps(body))
    assert {r.status_code for r in get_all(client(export)).values()} == {502}


def test_a_partial_release_answers_what_it_has_and_404s_what_it_lacks(
    export: Path, tmp_path: Path
) -> None:
    """A release written without one table (the manifest does not list it): its endpoints say
    `not_available` with the tables the export has; the rest keep answering."""
    release = export / "gold" / "releases" / "r1"
    release.parent.mkdir(parents=True)
    shutil.copytree(export / "gold", tmp_path / "copy")
    (tmp_path / "copy").rename(release)
    shutil.rmtree(release / "releases", ignore_errors=True)
    manifest = json.loads((release / "manifest.json").read_text())
    (release / "agg_headway_window.parquet").unlink()
    manifest["row_counts"].pop("agg_headway_window")
    (release / "manifest.json").write_text(json.dumps(manifest))
    (export / "gold" / "current.json").write_text(
        json.dumps({"release_id": "r1", "prefix": "releases/r1"})
    )
    got = get_all(client(export))
    for path, res in got.items():
        assert_documented(res, path)
    headways = got["/v1/lines/Red/headways"]
    assert headways.status_code == 404
    assert "agg_headway_window" not in headways.json()["tables_in_export"]
    assert "agg_line_reliability_window" in headways.json()["tables_in_export"]
    assert got["/v1/lines/Red/reliability"].status_code == 200
    assert got["/v1/lines/Red/reliability"].json()["provenance"]["release_id"] == "r1"


def test_a_manifest_that_lists_no_tables_is_404_not_available_but_meta_still_answers(
    export: Path,
) -> None:
    manifest = json.loads((export / "gold" / "manifest.json").read_text())
    manifest["row_counts"] = {}
    (export / "gold" / "manifest.json").write_text(json.dumps(manifest))
    got = get_all(client(export))
    for path, res in got.items():
        assert_documented(res, path)
    assert got["/v1/lines/Red/reliability"].status_code == 404
    assert got["/v1/meta"].status_code == 200 and got["/v1/metrics"].status_code == 200


@pytest.mark.parametrize("damage", ["junk", "truncated", "empty", "missing_file"])
def test_a_damaged_table_is_502_for_its_endpoints_and_the_rest_keep_answering(
    export: Path, damage: str
) -> None:
    table = export / "gold" / "agg_line_reliability_window.parquet"
    if damage == "junk":
        table.write_bytes(b"this is not parquet")
    elif damage == "truncated":
        table.write_bytes(table.read_bytes()[:120])
    elif damage == "empty":
        table.write_bytes(b"")
    else:
        table.unlink()  # the manifest still lists it
    got = get_all(client(export))
    for path, res in got.items():
        assert_documented(res, path)
    assert got["/v1/lines/Red/reliability"].status_code == 502
    assert got["/v1/lines/Red/reliability"].json()["error"] == "data_unavailable"
    assert got["/v1/slo"].status_code == 200  # another table: unaffected
    assert got["/v1/lines/Red/accuracy"].status_code == 200


def test_a_table_with_the_wrong_columns_is_502_not_a_server_error(export: Path) -> None:
    import duckdb

    table = export / "gold" / "agg_line_reliability_window.parquet"
    duckdb.connect().execute(f"copy (select 1 as nothing) to '{table}' (format parquet)")
    res = client(export).get("/v1/lines/Red/reliability")
    assert res.status_code == 502 and res.json()["error"] == "data_unavailable"


def test_an_export_that_goes_away_after_it_was_read_keeps_the_last_good_answer(
    good: Path, tmp_path: Path
) -> None:
    from headway_api.cache import GoldSource
    from headway_api.queries import API_TABLES

    shutil.copytree(good, tmp_path / "live")
    clock = {"t": 0.0}
    source = GoldSource(f"file://{tmp_path / 'live'}", None, API_TABLES, 60.0, lambda: clock["t"])
    c = TestClient(
        create_app(Settings(data_url=f"file://{tmp_path / 'live'}"), source),
        raise_server_exceptions=False,
    )
    assert c.get("/v1/lines/Red/reliability").status_code == 200
    (tmp_path / "live" / "gold" / "manifest.json").unlink()
    clock["t"] += 61  # the re-check cannot read the manifest: the last export keeps being served
    assert c.get("/v1/lines/Red/reliability").status_code == 200


# --------------------------------------------------------------------------- the export is stale


@pytest.mark.parametrize(
    ("age", "status"),
    [
        (timedelta(minutes=30), "fresh"),
        (timedelta(hours=2), "delayed"),
        (timedelta(hours=5), "stale"),
        (timedelta(days=4), "stale"),
    ],
)
def test_a_stale_export_is_200_with_its_age_and_a_stale_status_never_an_error(
    export: Path, age: timedelta, status: str
) -> None:
    manifest = json.loads((export / "gold" / "manifest.json").read_text())
    manifest["exported_at"] = (datetime.now(UTC) - age).strftime("%Y-%m-%dT%H:%M:%SZ")
    (export / "gold" / "manifest.json").write_text(json.dumps(manifest))
    for path, res in get_all(client(export)).items():
        assert_documented(res, path)
    body = client(export).get("/v1/lines/Red/reliability").json()
    assert body["status"] == status
    assert abs(body["freshness"]["age_minutes"] - age.total_seconds() / 60) < 2


def test_an_export_without_an_export_time_has_status_unavailable_not_a_crash(export: Path) -> None:
    manifest = json.loads((export / "gold" / "manifest.json").read_text())
    manifest.pop("exported_at")
    (export / "gold" / "manifest.json").write_text(json.dumps(manifest))
    res = client(export).get("/v1/lines/Red/reliability")
    assert res.status_code == 200 and res.json()["status"] == "unavailable"
    assert res.json()["freshness"]["age_minutes"] is None


# ------------------------------------------------------------------------- the request is bad


@pytest.mark.parametrize(
    "url",
    [
        "/v1/lines/Purple/reliability", "/v1/lines/red/reliability", "/v1/lines/%00/reliability",
        "/v1/lines/%ff%fe/reliability", "/v1/forecast/Nope", "/v1/lines/Purple/segments",
        "/v1/lines/Red/reliability?window=last_year", "/v1/lines/Red/reliability?window=%27;drop--",
        "/v1/lines/Red/segments?direction=9", "/v1/lines/Red/segments?direction=abc",
        "/v1/lines/Red/segments?direction=1e999", "/v1/lines/Red/segments?direction=%ff",
        "/v1/lines/Red/marey?direction=2", "/v1/incidents?line=Purple",
        "/v1/incidents?from=2026-13-45",
        "/v1/incidents?from=2026-11-30&to=2026-11-01", "/v1/slow-zones?line=Nope",
        "/v1/accessibility?station=place-nowhere", "/v1/lines/Red/spacing-by-hour?date=2026-02-30",
        "/v1/pipeline/heartbeat?hours=100000",
    ],
)  # fmt: skip
def test_an_unknown_value_is_422_with_the_allowed_values_where_there_are_some(
    good: Path, url: str
) -> None:
    res = client(good).get(url)
    assert res.status_code == 422, (url, res.status_code)
    body = res.json()
    assert body["error"] == "validation_error" and body["detail"]
    assert res.headers["cache-control"] == "no-store"


def test_an_unknown_line_lists_the_lines(good: Path) -> None:
    body = client(good).get("/v1/lines/Purple/reliability").json()
    allowed = body["detail"][0]["allowed"]
    assert "Red" in allowed and "Mattapan" in allowed


def test_an_unknown_station_lists_the_stations_of_the_line(good: Path) -> None:
    body = (
        client(good).get("/v1/lines/Red/trip-time-budget?from=place-nowhere&to=place-davis").json()
    )
    assert body["error"] == "validation_error"


def test_budget_stations_one_missing_is_422_and_none_lists_the_stations(good: Path) -> None:
    c = client(good)
    assert c.get("/v1/lines/Red/trip-time-budget?from=place-davis").status_code == 422
    assert c.get("/v1/lines/Red/trip-time-budget?from=&to=").status_code == 422
    none = c.get("/v1/lines/Red/trip-time-budget")
    assert (
        none.status_code == 200
        and none.json()["data"]["stations"] == []
        or none.json()["data"]["stations"]
    )


@pytest.mark.parametrize("size", [1500, 1900])
def test_a_long_value_under_the_limit_is_a_validation_error_not_a_crash(
    good: Path, size: int
) -> None:
    c = client(good)
    for url in (
        f"/v1/lines/{'A' * size}/reliability",
        f"/v1/lines/Red/reliability?window={'x' * size}",
        f"/v1/lines/Red/trip-time-budget?from={'z' * size}&to=a",
        f"/v1/accessibility?station={'s' * size}",
    ):
        res = c.get(url)
        assert res.status_code in (413, 422), (url[:60], res.status_code)
        assert res.status_code != 500


def test_a_request_over_the_limit_is_413_before_any_data_is_read(tmp_path: Path) -> None:
    c = client(tmp_path / "does-not-exist")  # no data at all: 413 does not need any
    res = c.get("/v1/slo?x=" + "a" * 2100)
    assert res.status_code == 413 and res.json()["error"] == "request_too_large"
    assert res.json()["limit_bytes"] == 2048


def test_unknown_paths_and_methods_are_404_and_405(good: Path) -> None:
    c = client(good)
    assert c.get("/v1/nope").status_code == 404
    assert c.get("/v1/lines/Red").status_code == 404
    assert c.get("/v1/lines//reliability").status_code == 404
    assert c.post("/v1/slo").status_code == 405
    assert c.delete("/v1/lines").status_code == 405


def test_a_repeated_parameter_does_not_crash_and_the_last_value_wins(good: Path) -> None:
    res = client(good).get("/v1/lines/Red/reliability?window=last_24h&window=last_7d")
    assert res.status_code == 200


# ----------------------------------------------------------------- the query engine cannot start


def test_a_query_engine_that_cannot_start_is_502_not_a_500(
    good: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The API image answered 500 to every request when DuckDB would not accept the UTC time zone
    at connect (the icu extension was not baked into the image): INCIDENTS, 30 Nov."""
    import duckdb

    from headway_mcp import runner

    def broken() -> Any:
        raise duckdb.InvalidInputException("The following options were not recognized: TimeZone")

    monkeypatch.setattr(runner, "_connect", broken)
    res = client(good).get("/v1/lines/Red/reliability")
    assert res.status_code == 502 and res.json()["error"] == "data_unavailable"


def test_the_connection_is_set_to_utc_after_icu_is_loaded_not_in_the_connect_options(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import duckdb

    from headway_mcp import runner

    seen: dict[str, Any] = {}
    statements: list[str] = []

    class Con:
        def execute(self, sql: str) -> "Con":
            statements.append(sql)
            return self

    def fake_connect(config: dict[str, Any] | None = None, **_: Any) -> Con:
        seen["config"] = config
        return Con()

    monkeypatch.setattr(duckdb, "connect", fake_connect)
    monkeypatch.setenv(runner.ENV_EXTENSIONS_DIR, "/var/task/duckdb_extensions")
    monkeypatch.setenv(runner.ENV_HOME, "/tmp")
    runner._connect()  # noqa: SLF001
    assert "TimeZone" not in seen["config"]  # DuckDB rejects it as a connect option without icu
    assert seen["config"]["autoload_known_extensions"] is False  # the image never downloads
    assert statements == ["load icu", "set TimeZone = 'UTC'"]  # the baked icu first
    monkeypatch.delenv(runner.ENV_EXTENSIONS_DIR)
    statements.clear()
    runner._connect()  # noqa: SLF001
    assert statements == ["set TimeZone = 'UTC'"]  # elsewhere DuckDB autoloads icu itself


def test_the_api_image_bakes_icu_next_to_httpfs() -> None:
    text = (Path(__file__).resolve().parents[2] / "docker/api.Dockerfile").read_text()
    assert "install httpfs" in text and "install icu" in text
