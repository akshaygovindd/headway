"""The public API over a local file:// gold fixture: no network."""

import json
import logging
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import api_gold
from headway_api.app import create_app
from headway_api.settings import Settings

ORIGIN = "https://headway.example.vercel.app"


@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory) -> str:
    return api_gold.build(tmp_path_factory.mktemp("api_export"))


def make(root: str, **kw: Any) -> TestClient:
    return TestClient(create_app(Settings(data_url=root, **kw)))


@pytest.fixture
def client(root: str) -> TestClient:
    return make(root)


def rows(body: dict[str, Any], section: str) -> list[dict[str, Any]]:
    return body["data"][section]["rows"]  # type: ignore[no-any-return]


def test_every_response_has_coverage_freshness_provenance(client: TestClient) -> None:
    for path in ("/v1/lines", "/v1/lines/Red/reliability", "/v1/lines/Red/accuracy",
                 "/v1/lines/Red/headways", "/v1/lines/Red/countdown", "/v1/incidents",
                 "/v1/forecast/Red", "/v1/pipeline/health", "/v1/slo", "/v1/metrics",
                 "/v1/meta", "/v1/lines/Red/segments", "/v1/lines/Red/marey",
                 "/v1/pipeline/heartbeat", "/v1/lines/Red/trip-time",
                 "/v1/lines/Red/spacing-by-hour", "/v1/lines/Red/disruptions",
                 "/v1/pipeline/checks",
                 "/v1/lines/Red/trip-time-budget?from=a1&to=c1", "/v1/slow-zones",
                 "/v1/slow-zones?line=Red&window=last_24h", "/v1/accessibility",
                 "/v1/accessibility?line=Red&window=last_7d&station=place-a"):  # fmt: skip
        res = client.get(path)
        assert res.status_code == 200, path
        body = res.json()
        assert {"data", "coverage", "freshness", "provenance"} <= set(body), path
        assert body["freshness"]["exported_at"] == api_gold.EXPORTED_AT
        assert body["freshness"]["metrics_as_of"].startswith("2026-11-22")
        assert body["provenance"]["metrics_md"].startswith("docs/METRICS.md#")
        assert body["coverage"]["rule"]


def test_provenance_names_tables_and_sql(client: TestClient) -> None:
    prov = client.get("/v1/lines/Red/reliability").json()["provenance"]
    assert prov["tables"] == ["agg_line_reliability_window", "agg_actual_deviation_window"]
    assert all(s.startswith("select") and "'Red'" in s for s in prov["sql"])
    assert prov["row_limit"] == 500 and prov["truncated"] is False
    assert prov["served_from"] == "remote"


def test_reliability_values_and_window(client: TestClient) -> None:
    body = client.get("/v1/lines/Red/reliability?window=last_7d").json()
    assert body["data"]["window"] == "last_7d"
    assert rows(body, "predicted_deviation") == []  # that table only has last_24h
    assert rows(body, "actual_deviation")[0]["median_deviation_s"] == 30.0
    body = client.get("/v1/lines/Red/reliability").json()
    row = rows(body, "predicted_deviation")[0]
    assert row["median_predicted_deviation_s"] == 60.0 and row["withheld_reason"] is None


def test_skipped_share_is_a_fraction_not_a_percent(client: TestClient) -> None:
    """The API unit is a 0..1 fraction (the dbt column is a ratio); the site multiplies by 100."""
    row = rows(client.get("/v1/lines/Red/reliability").json(), "predicted_deviation")[0]
    assert row["skipped_share"] == 0.1  # the gold fixture's ratio, passed through unchanged
    assert 0 <= row["skipped_share"] <= 1


def test_low_coverage_values_are_null_with_a_reason(client: TestClient) -> None:
    body = client.get("/v1/lines/Blue/reliability").json()
    row = rows(body, "predicted_deviation")[0]
    assert row["median_predicted_deviation_s"] is None
    assert row["coverage_pct"] == 30.0
    assert row["withheld_reason"] == "coverage 30% is below 50%"
    assert body["coverage"]["withheld_rows"] == 2
    for ep, sec in (("accuracy", "prediction_accuracy"), ("headways", "headway_adherence")):
        r = rows(client.get(f"/v1/lines/Blue/{ep}").json(), sec)[0]
        assert r["withheld_reason"] and [v for k, v in r.items() if k.startswith("pct_")][0] is None


def test_countdown_rows_per_station(client: TestClient) -> None:
    got = rows(client.get("/v1/lines/Red/countdown").json(), "countdown_accuracy")
    assert [r["station_id"] for r in got] == ["place-a", "place-b"]
    assert got[0]["pct_within_60s"] == 50.0


def test_lines_lists_all_lines(client: TestClient) -> None:
    data = client.get("/v1/lines").json()["data"]
    assert [d["line"] for d in data][:3] == ["Red", "Orange", "Blue"] and len(data) == 8
    assert data[2]["withheld_last_24h"] is True and data[0]["withheld_last_24h"] is False
    assert data[3]["withheld_reason"] == "no row for this line"


def test_incidents_range_line_and_privacy(client: TestClient) -> None:
    body = client.get("/v1/incidents?line=Red&from=2026-11-20&to=2026-11-22").json()
    inc = body["data"]["incidents"]
    assert [i["incident_id"] for i in inc] == ["inc-1"] and inc[0]["thresholds_crossed"]
    assert "evidence_json" not in inc[0]
    assert client.get("/v1/incidents?line=Orange").json()["data"]["incidents"] == []
    assert (
        client.get("/v1/incidents?from=2026-11-01&to=2026-11-05").json()["data"]["incidents"] == []
    )


def test_data_outages_never_appear_as_incidents(client: TestClient) -> None:
    ids = [i["incident_id"] for i in client.get("/v1/incidents").json()["data"]["incidents"]]
    assert "inc-outage" not in ids and "inc-1" in ids


def _inc(crossed: list[str], n: int, outage: int, span: int | None = None) -> dict[str, Any]:
    return {
        "thresholds_crossed": crossed,
        "n_hours": n,
        "n_outage_hours_inside": outage,
        "span_s": span,
    }


@pytest.mark.parametrize(
    ("row", "real"),
    [
        (_inc(["gap"], 3, 0, 10800), True),
        (_inc(["gap"], 2, 2, 7200), False),  # outage hours counted as incident hours
        (_inc(["gap"], 2, 2, 14400), True),
        (_inc(["gap"], 1, 0, 3600), False),  # under the 2-hour minimum
        (_inc(["data_outage"], 3, 0), False),
        (_inc([], 3, 0), False),
        (_inc(["skipped"], 3, 1), True),  # open: no end yet
    ],
)
def test_is_real_incident_rule(row: dict[str, Any], real: bool) -> None:
    from headway_api.queries import is_real_incident

    assert is_real_incident(row) is real


def test_forecast_withholds_methods_below_half_coverage(client: TestClient) -> None:
    data = client.get("/v1/forecast/Red").json()["data"]
    h = data["horizons"][0]
    assert data["status"] == "baselines_only" and data["training_gate"][0]["gate_passed"] is False
    assert h["persistence"] == 30.0 and h["model_forecast_s"] is None
    assert "model_forecast_s" in h["withheld_reasons"]
    assert h["daytype_hour"] == 20.0 and h["daytype_hour_coverage_pct"] == 50.0  # 4 of 8 trips


def test_slo_health_metrics_meta(client: TestClient) -> None:
    assert client.get("/v1/slo").json()["data"]["slos"][0]["slo_name"] == "transform_success"
    assert client.get("/v1/pipeline/health?days=3").json()["data"]["daily"][0]["runs"] == 1
    day = client.get("/v1/pipeline/health?days=3").json()["data"]["daily"][0]
    # the total and its reasons: the pipeline page shows why records were quarantined
    assert day["quarantined_records"] == 3
    assert day["quarantined_invalid_coordinates"] == 2 and day["quarantined_other"] == 1
    assert day["quarantined_missing_trip_id"] == 0 and day["quarantined_protobuf_parse_error"] == 0
    metrics = client.get("/v1/metrics").json()["data"]
    assert any(m["name"] == "on_time_pct" and "#7-actual" in m["metrics_md"] for m in metrics)
    meta = client.get("/v1/meta").json()["data"]
    assert meta["coverage_rules"]["min_coverage_pct"] == 50.0
    assert "agg_slo_rollup" in meta["tables_in_export"] and meta["limits"]["max_rows"] == 500


@pytest.mark.parametrize(
    ("path", "allowed"),
    [
        ("/v1/lines/Purple/reliability", "Red"),
        ("/v1/lines/Red/reliability?window=last_year", "last_7d"),
        ("/v1/forecast/Nope", "Mattapan"),
        ("/v1/incidents?line=Nope", "Blue"),
        ("/v1/incidents?from=yesterday", None),
        ("/v1/incidents?from=2026-01-01&to=2026-11-22", None),
        ("/v1/pipeline/health?days=99", None),
        ("/v1/pipeline/health?days=abc", None),
        ("/v1/lines/Red/segments?direction=2", None),
        ("/v1/lines/Red/segments?window=last_year", "last_7d"),
        ("/v1/lines/Red/marey?direction=x", None),
        ("/v1/pipeline/heartbeat?hours=0", None),
        ("/v1/pipeline/heartbeat?hours=9999", None),
        ("/v1/lines/Red/trip-time?window=last_year", "last_7d"),
        ("/v1/lines/Red/trip-time-budget?from=a1&to=c1&window=last_year", "last_7d"),
        ("/v1/lines/Red/trip-time-budget?from=a1&to=nowhere", "c1"),
        ("/v1/lines/Red/trip-time-budget?from=nowhere&to=c1", "a1"),
        ("/v1/lines/Red/trip-time-budget?from=a1&to=a1", "c1"),
        ("/v1/lines/Red/trip-time-budget?from=a1", "c1"),
        ("/v1/lines/Red/trip-time-budget?to=c1", "a1"),
        ("/v1/slow-zones?line=Purple", "Red"),
        ("/v1/accessibility?line=Purple", "Red"),
        ("/v1/accessibility?window=last_year", "last_7d"),
        ("/v1/accessibility?station=nowhere", "place-a"),
        ("/v1/slow-zones?window=last_year", "last_7d"),
        ("/v1/lines/Red/spacing-by-hour?date=yesterday", None),
        ("/v1/pipeline/checks?hours=0", None),
        ("/v1/pipeline/checks?hours=9999", None),
    ],
)
def test_validation_errors_are_422_with_allowed_values(
    client: TestClient, path: str, allowed: str | None
) -> None:
    res = client.get(path)
    assert res.status_code == 422 and res.headers["cache-control"] == "no-store"
    detail = res.json()["detail"]
    assert res.json()["error"] == "validation_error" and detail
    if allowed:
        assert allowed in detail[0]["allowed"]


SEGMENT_KEYS = {
    "direction_id", "from_stop_id", "from_stop_name", "to_stop_id", "to_stop_name",
    "segment_order", "health", "pct_within_band", "pct_bunched", "pct_gap", "n_headways",
    "n_excluded_outage", "disrupted", "coverage_pct", "withheld_reason", "disruption_header",
}  # fmt: skip


def test_segments_shape_health_and_disruption(client: TestClient) -> None:
    body = client.get("/v1/lines/Red/segments").json()
    assert body["data"]["line"] == "Red" and body["data"]["window"] == "last_24h"
    segs = body["data"]["rows"]
    assert [s["segment_order"] for s in segs] == [1, 2, 3, 1]
    assert all(set(s) == SEGMENT_KEYS for s in segs)
    assert [s["health"] for s in segs] == ["even", "some_bunching", "bunched_gaps", "even"]
    assert segs[0]["from_stop_name"] == "Alpha" and segs[0]["pct_within_band"] == 85.0
    assert [s["disrupted"] for s in segs] == [False, True, False, False]
    assert segs[3]["n_excluded_outage"] == 3 and segs[3]["withheld_reason"] is None
    # the header of the disruption that touches a disrupted segment (public MBTA text); none on a
    # segment that is not disrupted, even when an older alert listed it (a0 on a1-b1)
    assert [s["disruption_header"] for s in segs] == [
        None, "Shuttle buses replace trains between Beta and Gamma", None, None]  # fmt: skip
    assert body["provenance"]["tables"] == ["agg_headway_segment_window", "agg_service_disruptions"]


def test_segments_withhold_below_half_coverage_and_report_partial(client: TestClient) -> None:
    body = client.get("/v1/lines/Red/segments?direction=0").json()
    shown = body["data"]["rows"][2]  # 55% coverage: shown (partial), not withheld
    assert shown["withheld_reason"] is None and shown["health"] == "bunched_gaps"
    blue = client.get("/v1/lines/Blue/segments").json()
    seg = blue["data"]["rows"][0]
    assert seg["coverage_pct"] == 30.0 and seg["n_headways"] == 3
    assert seg["health"] is None and seg["pct_within_band"] is None
    assert seg["pct_bunched"] is None and seg["pct_gap"] is None
    assert "below 50%" in seg["withheld_reason"]
    assert blue["coverage"]["withheld_rows"] == 1 and blue["coverage"]["min_coverage_pct"] == 30.0


def test_segments_direction_filter_and_empty_window(client: TestClient) -> None:
    only1 = client.get("/v1/lines/Red/segments?direction=1").json()["data"]
    assert only1["direction"] == 1 and [s["direction_id"] for s in only1["rows"]] == [1]
    assert client.get("/v1/lines/Red/segments?window=last_7d").json()["data"]["rows"] == []


def test_marey_rows_hour_and_filter(client: TestClient) -> None:
    data = client.get("/v1/lines/Red/marey").json()["data"]
    assert data["hour_start"] == "2026-11-22T14:00:00Z" and data["direction"] is None
    assert [(r["trip_id"], r["stop_sequence"], r["method"]) for r in data["rows"]] == [
        ("t1", 1, "observed"),
        ("t1", 2, "estimated"),
        ("t2", 1, "observed"),
    ]
    first = data["rows"][0]
    assert set(first) == {"direction_id", "trip_id", "stop_id", "stop_name", "stop_sequence",
                          "arrival_ts", "method", "confidence", "scheduled_ts"}  # fmt: skip
    assert first["arrival_ts"] == "2026-11-22T14:10:00Z"
    assert first["scheduled_ts"] == "2026-11-22T14:09:00Z"
    d1 = client.get("/v1/lines/Red/marey?direction=1").json()["data"]
    assert [r["trip_id"] for r in d1["rows"]] == ["t2"]
    assert client.get("/v1/lines/Blue/marey").json()["data"]["rows"] == []


def test_heartbeat_hours_and_outage_flag(client: TestClient) -> None:
    data = client.get("/v1/pipeline/heartbeat").json()["data"]
    assert data["hours"] == 24 and len(data["rows"]) == 3
    assert data["rows"][0] == {
        "hour_start": "2026-11-22T12:00:00Z", "expected_runs": 60, "missed_runs": 0,
        "feed_gap_min": 0.0, "data_outage": False,
    }  # fmt: skip
    assert [r["data_outage"] for r in data["rows"]] == [False, False, True]
    last = client.get("/v1/pipeline/heartbeat?hours=1").json()["data"]["rows"]
    assert [r["hour_start"] for r in last] == ["2026-11-22T14:00:00Z"]
    assert last[0]["missed_runs"] == 22 and last[0]["feed_gap_min"] == 18.0


def test_r4_endpoints_are_404_when_the_export_lacks_the_tables(root: str, tmp_path: Path) -> None:
    import shutil

    shutil.copytree(root.removeprefix("file://"), tmp_path / "x")
    gold = tmp_path / "x" / "gold"
    m = json.loads((gold / "manifest.json").read_text())
    r4 = ("agg_headway_segment_window", "agg_marey_last_hour", "agg_capture_heartbeat_hourly",
          "agg_ett_band_window", "agg_service_disruptions", "agg_trip_time_budget",
          "agg_slow_segments", "agg_slow_zone_comparison", "agg_accessibility_outages")  # fmt: skip
    for t in r4:
        m["row_counts"].pop(t)
    (gold / "manifest.json").write_text(json.dumps(m))
    c = make(f"file://{tmp_path / 'x'}")
    for path in (
        "/v1/lines/Red/segments",
        "/v1/lines/Red/marey",
        "/v1/pipeline/heartbeat",
        "/v1/lines/Red/trip-time",
        "/v1/lines/Red/disruptions",
        "/v1/lines/Red/trip-time-budget?from=a1&to=c1",
        "/v1/slow-zones",
        "/v1/accessibility",
    ):
        assert c.get(path).status_code == 404, path
    # spacing-by-hour and the checks read R2 and base tables: still served
    assert c.get("/v1/lines/Red/spacing-by-hour").status_code == 200
    assert c.get("/v1/pipeline/checks").status_code == 200
    assert c.get("/v1/lines/Red/headways").status_code == 200


TRIP_TIME_KEYS = {
    "direction_id", "time_band", "n_trips", "n_scheduled_trips", "n_excluded_outage",
    "n_implausible", "n_disruption", "median_ett_s", "p90_ett_s", "median_scheduled_s",
    "median_actual_s", "coverage_pct", "status", "withheld_reason", "no_trips_reason",
}  # fmt: skip


def test_trip_time_bands_zero_trips_and_withheld(client: TestClient) -> None:
    body = client.get("/v1/lines/Red/trip-time").json()
    data = body["data"]
    assert data["line"] == "Red" and data["window"] == "last_24h" and data["unit"] == "seconds"
    got = data["rows"]
    assert all(set(r) == TRIP_TIME_KEYS for r in got)
    assert [(r["direction_id"], r["time_band"], r["status"]) for r in got] == [
        (0, "am_peak", "measured"), (0, "midday", "no_trips"), (0, "evening", "no_trips"),
        (1, "pm_peak", "withheld")]  # fmt: skip
    am, midday, evening, pm = got
    assert (am["n_trips"], am["median_ett_s"], am["p90_ett_s"]) == (8, 90.0, 150.0)
    assert (am["median_scheduled_s"], am["median_actual_s"]) == (1800.0, 1890.0)
    assert am["coverage_pct"] == 80.0 and am["withheld_reason"] is None
    # zero trips is not a withheld row: n_trips is 0, no value, its own reason
    assert midday["n_trips"] == 0 and midday["median_ett_s"] is None
    assert (
        midday["withheld_reason"] is None and "none with a usable ETT" in midday["no_trips_reason"]
    )
    assert evening["n_scheduled_trips"] == 0 and "data-outage" in evening["no_trips_reason"]
    # withheld: trips exist but coverage is 40%
    assert pm["n_trips"] == 2 and pm["median_ett_s"] is None and pm["p90_ett_s"] is None
    assert "below 50%" in pm["withheld_reason"] and pm["no_trips_reason"] is None
    assert data["overall"]["n_trips"] == 10 and data["overall"]["median_ett_s"] == 80.0
    assert data["overall"]["status"] == "measured"
    assert body["provenance"]["tables"] == ["agg_ett_band_window", "agg_ett_window"]
    assert body["coverage"]["withheld_rows"] == 1


def test_trip_time_line_without_rows_and_overall_zero(client: TestClient) -> None:
    assert client.get("/v1/lines/Red/trip-time?window=last_7d").json()["data"]["rows"] == []
    blue = client.get("/v1/lines/Blue/trip-time").json()["data"]
    assert blue["rows"] == [] and blue["overall"]["status"] == "no_trips"
    assert blue["overall"]["n_trips"] == 0
    orange = client.get("/v1/lines/Orange/trip-time").json()["data"]["rows"]
    assert orange[0]["median_ett_s"] == -20.0 and orange[0]["status"] == "measured"


def test_spacing_by_hour_order_outage_and_states(client: TestClient) -> None:
    body = client.get("/v1/lines/Red/spacing-by-hour").json()
    data = body["data"]
    assert data["line"] == "Red" and data["service_date"] == "2026-11-22"
    hours = data["hours"]
    assert [h["hour_local"] for h in hours] == [5, 6, 7, 8, 1]  # 05:00 first, 01:00 last
    assert [h["hour_start"] for h in hours] == [
        "2026-11-22T10:00:00Z", "2026-11-22T11:00:00Z", "2026-11-22T12:00:00Z",
        "2026-11-22T13:00:00Z", "2026-11-23T06:00:00Z"]  # fmt: skip
    assert [h["status"] for h in hours] == ["measured", "measured", "outage", "no_headways",
                                            "withheld"]  # fmt: skip
    assert set(hours[0]) == {"service_date", "hour_local", "hour_start", "n_headways",
                             "pct_within_band", "pct_bunched", "pct_gap", "scheduled_headways",
                             "coverage_pct", "data_outage", "status",
                             "withheld_reason"}  # fmt: skip
    first = hours[0]  # both directions combined, weighted by headways: (8*75 + 2*100) / 10
    assert first["n_headways"] == 10 and first["pct_within_band"] == 80.0
    assert first["pct_bunched"] == 10.0 and first["pct_gap"] == 10.0
    assert first["scheduled_headways"] == 12 and first["coverage_pct"] == 83.3
    outage = hours[2]
    assert outage["data_outage"] is True and outage["n_headways"] == 0
    assert outage["pct_within_band"] is None and "data outage" in outage["withheld_reason"]
    assert hours[3]["n_headways"] == 0 and hours[3]["data_outage"] is False
    assert hours[3]["withheld_reason"] is None
    assert hours[4]["pct_within_band"] is None and "below 50%" in hours[4]["withheld_reason"]
    assert body["coverage"]["withheld_rows"] == 1  # the outage hour is not counted as coverage


def test_spacing_by_hour_date_and_empty(client: TestClient) -> None:
    prev = client.get("/v1/lines/Red/spacing-by-hour?date=2026-11-21").json()["data"]
    assert prev["service_date"] == "2026-11-21" and [h["hour_local"] for h in prev["hours"]] == [6]
    none = client.get("/v1/lines/Blue/spacing-by-hour?date=2026-11-20").json()["data"]
    assert none["hours"] == [] and none["service_date"] == "2026-11-20"


def test_disruptions_lists_active_first_with_segments(client: TestClient) -> None:
    data = client.get("/v1/lines/Red/disruptions").json()["data"]
    assert data["line"] == "Red" and data["window"] == "last_24h"
    first, second = data["rows"]
    assert set(first) == {"alert_id", "effect", "header_text", "first_seen", "last_seen",
                          "is_active", "n_stations", "from_station_name", "to_station_name",
                          "segments"}  # fmt: skip
    assert first["alert_id"] == "a1" and first["is_active"] is True
    assert first["header_text"] == "Shuttle buses replace trains between Beta and Gamma"
    assert (
        first["first_seen"] == "2026-11-22T14:00:00Z"
        and first["last_seen"] == "2026-11-22T14:40:00Z"
    )
    assert (first["from_station_name"], first["to_station_name"]) == ("Beta", "Gamma")
    assert first["segments"] == [{"direction_id": 0, "from_stop_id": "b1", "to_stop_id": "c1"},
                                 {"direction_id": 1, "from_stop_id": "d2",
                                  "to_stop_id": "c2"}]  # fmt: skip
    assert second["alert_id"] == "a0" and second["is_active"] is False
    assert client.get("/v1/lines/Blue/disruptions").json()["data"]["rows"] == []
    assert "evidence" not in json.dumps(client.get("/v1/lines/Red/disruptions").json())


def test_checks_counts_fail_and_warn_hours_per_check(client: TestClient) -> None:
    body = client.get("/v1/pipeline/checks").json()
    data = body["data"]
    assert data["hours"] == 24 and data["n_checks"] == 6
    assert data["n_failing_checks"] == 1 and data["n_warning_checks"] == 1
    by = {c["check_name"]: c for c in data["checks"]}
    assert list(by) == sorted(by)
    assert set(by["missed_runs"]) == {"check_name", "n_hours_evaluated", "n_fail_hours",
                                      "n_warn_hours", "n_ok_hours", "worst_status"}  # fmt: skip
    assert (by["missed_runs"]["n_fail_hours"], by["missed_runs"]["n_warn_hours"],
            by["missed_runs"]["n_ok_hours"], by["missed_runs"]["worst_status"]) == (
        1, 1, 1, "fail")  # fmt: skip
    # the fail two days ago is outside the window
    assert by["feed_gap_min"]["worst_status"] == "ok" and by["feed_gap_min"]["n_fail_hours"] == 0
    # no_service hours are left out: one warn hour, one no_service hour not counted
    pc = by["prediction_coverage"]
    assert (pc["n_hours_evaluated"], pc["n_warn_hours"], pc["worst_status"]) == (1, 1, "warn")
    # a check with only no_service / no_baseline hours is not evaluated
    assert by["late_event_share"]["worst_status"] == "not_evaluated"
    assert by["late_event_share"]["n_hours_evaluated"] == 0
    assert by["vehicle_count_drop"]["worst_status"] == "not_evaluated"
    assert by["duplicate_share"]["worst_status"] == "ok"
    wide = client.get("/v1/pipeline/checks?hours=720").json()["data"]
    assert wide["n_failing_checks"] == 2  # feed_gap_min failed two days ago
    assert body["provenance"]["tables"] == ["agg_quality_checks_hourly"]


def test_cache_control_matches_gold_freshness(root: str) -> None:
    res = make(root, cache_max_age_s=300).get("/v1/slo")
    assert res.headers["cache-control"] == "public, max-age=300"
    assert make(root, cache_max_age_s=60).get("/v1/slo").headers["cache-control"] == (
        "public, max-age=60"
    )
    assert make(root).get("/v1/nothing").headers["cache-control"] == "no-store"


def test_cors_allowlist(client: TestClient) -> None:
    ok = client.get("/v1/slo", headers={"Origin": ORIGIN})
    assert ok.headers["access-control-allow-origin"] == ORIGIN
    bad = client.get("/v1/slo", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in bad.headers
    pre = client.options(
        "/v1/slo", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "GET"}
    )
    assert pre.status_code == 200 and pre.headers["access-control-allow-origin"] == ORIGIN
    assert "POST" not in pre.headers["access-control-allow-methods"]


def test_wildcard_origin_is_dropped(monkeypatch: pytest.MonkeyPatch, root: str) -> None:
    monkeypatch.setenv("API_CORS_ORIGINS", f"*, {ORIGIN}")
    monkeypatch.setenv("HEADWAY_DATA_URL", root)
    assert Settings.from_env().cors_origins == (ORIGIN,)


def test_request_size_and_row_limits(root: str) -> None:
    c = make(root, max_request_bytes=300)
    assert c.get("/v1/slo", headers={"content-length": "301"}).status_code == 413
    assert c.get("/v1/incidents?line=Red&x=" + "a" * 400).status_code == 413
    limited = make(root, max_rows=1).get("/v1/lines/Red/countdown").json()
    assert len(rows(limited, "countdown_accuracy")) == 1
    assert limited["provenance"]["truncated"] is True and limited["provenance"]["row_limit"] == 1


def test_missing_table_is_404_not_available(tmp_path: Path) -> None:
    base = tmp_path / "gold"
    base.mkdir()
    manifest = {"exported_at": "x", "metrics_as_of": "2026-11-22T15:00:00Z", "row_counts": {}}
    (base / "manifest.json").write_text(json.dumps(manifest))
    res = make(f"file://{tmp_path}").get("/v1/forecast/Red")
    assert res.status_code == 404 and res.json()["error"] == "not_available"
    assert make(f"file://{tmp_path}").get("/v1/lines/Red/reliability").status_code == 404


def test_unreadable_export_is_502(tmp_path: Path) -> None:
    res = make(f"file://{tmp_path}/none").get("/v1/slo")
    assert res.status_code == 502 and res.json()["error"] == "data_unavailable"


def test_docs_and_openapi(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    spec = client.get("/openapi.json").json()
    assert "/v1/lines/{line}/reliability" in spec["paths"] and "/v1/meta" in spec["paths"]
    assert all(p.startswith(("/v1", "/docs")) or p == "/openapi.json" for p in spec["paths"])


def test_structured_access_log(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="headway_api.access"):
        client.get("/v1/lines/Red/reliability")
    line = json.loads(next(r.message for r in caplog.records if r.name == "headway_api.access"))
    assert line["status"] == 200 and line["path"] == "/v1/lines/Red/reliability"
    assert line["rows"] == 2 and line["latency_ms"] >= 0


def test_sql_reads_only_allowlisted_gold_tables(client: TestClient) -> None:
    import re

    from headway_api.queries import API_TABLES

    for path in ("/v1/lines/Red/reliability", "/v1/lines/Red/accuracy", "/v1/lines/Red/headways",
                 "/v1/lines/Red/countdown", "/v1/incidents", "/v1/forecast/Red",
                 "/v1/pipeline/health", "/v1/slo", "/v1/lines/Red/segments", "/v1/lines/Red/marey",
                 "/v1/pipeline/heartbeat", "/v1/lines/Red/trip-time",
                 "/v1/lines/Red/spacing-by-hour", "/v1/lines/Red/disruptions",
                 "/v1/pipeline/checks"):  # fmt: skip
        for sql in client.get(path).json()["provenance"]["sql"]:
            for rel in re.findall(r"read_parquet\('([^']+)'", sql):
                assert re.search(r"/gold/([a-z_]+)\.parquet$", rel), rel
                assert re.search(r"/gold/([a-z_]+)\.parquet$", rel).group(1) in API_TABLES  # type: ignore[union-attr]
            assert "curated" not in sql and "raw" not in sql.split("from")[1:][0:1].__str__()


def test_lambda_handler_with_an_http_api_event(root: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HEADWAY_DATA_URL", root)
    from mangum import Mangum

    handler = Mangum(create_app(Settings.from_env()), lifespan="off")
    event = {
        "version": "2.0", "routeKey": "$default", "rawPath": "/v1/slo", "rawQueryString": "",
        "headers": {"host": "x.execute-api.us-east-1.amazonaws.com", "origin": ORIGIN},
        "requestContext": {
            "http": {"method": "GET", "path": "/v1/slo", "protocol": "HTTP/1.1",
                     "sourceIp": "203.0.113.1", "userAgent": "t"},
            "stage": "$default",
        },
        "isBase64Encoded": False,
    }  # fmt: skip
    res = handler(event, object())  # type: ignore[arg-type]
    assert res["statusCode"] == 200
    assert res["headers"]["cache-control"] == "public, max-age=300"
    assert json.loads(res["body"])["data"]["slos"][0]["slo_name"] == "transform_success"


def test_horizon_buckets_sort_by_number_not_text(client: TestClient) -> None:
    body = client.get("/v1/lines/Red/accuracy").json()
    assert [r["horizon_bucket"] for r in rows(body, "prediction_accuracy")] == [
        "0-5",
        "5-10",
        "10-20",
        "20-30",
    ]


BUDGET_KEYS = {
    "direction_id", "time_band", "n_trips", "n_scheduled_trips", "n_excluded_outage",
    "n_implausible", "n_disruption", "median_s", "p95_s", "buffer_time_index", "coverage_pct",
    "status", "withheld_reason", "no_trips_reason",
}  # fmt: skip


def test_trip_time_budget_bands_status_and_withholding(client: TestClient) -> None:
    body = client.get("/v1/lines/Red/trip-time-budget?from=a1&to=c1").json()
    d = body["data"]
    assert d["from_station"] == {"id": "a1", "name": "Alpha"} and d["to_station"]["name"] == "Gamma"
    assert d["window"] == "last_24h" and d["unit"] == "seconds" and d["min_trips"] == 20
    by = {r["time_band"]: r for r in d["rows"]}
    assert list(by) == ["am_peak", "midday", "pm_peak", "evening"]  # band order, not alphabetical
    assert all(set(r) == BUDGET_KEYS for r in d["rows"])
    am = by["am_peak"]
    assert (am["status"], am["median_s"], am["p95_s"], am["buffer_time_index"]) == (
        "measured",
        840.0,
        1260.0,
        0.5,
    )
    assert am["n_trips"] == 40 and am["coverage_pct"] == 88.9 and am["withheld_reason"] is None
    mid = by["midday"]  # 12 trips: under the 20-trip minimum although coverage is 80%
    assert mid["status"] == "withheld" and mid["median_s"] is None and mid["p95_s"] is None
    assert (
        mid["buffer_time_index"] is None
        and "12 trips is below the minimum of 20" in mid["withheld_reason"]
    )
    assert (
        by["pm_peak"]["status"] == "no_trips" and "6 scheduled" in by["pm_peak"]["no_trips_reason"]
    )
    eve = by["evening"]  # 25 trips but coverage 41.7%
    assert eve["status"] == "withheld" and eve["median_s"] is None
    assert "coverage 41.7% is below 50%" in eve["withheld_reason"]
    assert body["coverage"]["withheld_rows"] == 2 and body["coverage"]["rows"] == 4


def test_trip_time_budget_window_and_provenance(client: TestClient) -> None:
    body = client.get("/v1/lines/Red/trip-time-budget?from=a1&to=c1&window=last_7d").json()
    assert [r["time_band"] for r in body["data"]["rows"]] == ["am_peak"]
    assert body["data"]["rows"][0]["median_s"] == 850.0
    assert body["provenance"]["tables"] == ["agg_trip_time_budget"]


def test_trip_time_budget_pair_with_no_trips_is_422_not_an_empty_answer(client: TestClient) -> None:
    res = client.get("/v1/lines/Red/trip-time-budget?from=c1&to=a1")
    assert res.status_code == 422 and "no scheduled Red trip runs from Gamma to Alpha" in str(
        res.json()
    )


def test_trip_time_budget_without_stations_lists_the_line_stations(client: TestClient) -> None:
    body = client.get("/v1/lines/Red/trip-time-budget").json()
    assert body["data"]["stations"] == [
        {"id": "a1", "name": "Alpha"},
        {"id": "c1", "name": "Gamma"},
    ]
    assert body["data"]["rows"] == [] and body["data"]["from_station"] is None


def test_slow_zones_observed_signal_comparison_and_provenance(client: TestClient) -> None:
    body = client.get("/v1/slow-zones").json()
    d = body["data"]
    assert d["signal"] == "observed speed-restriction signal, not official"
    assert d["window"] == "last_7d" and d["line"] is None
    assert d["official"] == {
        "status": "captured", "is_snapshot": True, "snapshot_date": "2026-11-20",
        "source_url": "https://example.invalid/fixture",
        "note": "The MBTA's list as copied by hand from its public page on the snapshot date; "
        "it is not a live feed.",
    }  # fmt: skip
    assert d["counts"] == {"matched": 1, "observed_only": 1, "listed_only": 1, "listed_unmapped": 1}
    assert [r["status"] for r in d["comparison"]] == [
        "matched",
        "observed_only",
        "listed_only",
        "listed_unmapped",
    ]
    unmapped = d["comparison"][3]
    assert unmapped["location_text"] == "Somewhere unmapped" and unmapped["from_stop_id"] is None
    assert (
        d["comparison"][0]["restriction_ids"] == ["R1"]
        and d["comparison"][0]["severity"] == "moderate"
    )
    assert body["provenance"]["tables"][-1] == "agg_slow_zone_comparison"


def test_slow_zones_withhold_a_flagged_segment_below_half_coverage(client: TestClient) -> None:
    segs = client.get("/v1/slow-zones?line=Red").json()["data"]["segments"]
    assert [(s["from_stop_name"], s["time_band"]) for s in segs] == [
        ("Alpha", "midday"),
        ("Beta", "am_peak"),
    ]
    ok, low = segs
    assert ok["severity"] == "moderate" and ok["excess_s"] == 90.0 and ok["withheld_reason"] is None
    assert ok["first_seen"].endswith("Z") and ok["n_trips"] == 34
    assert low["coverage_pct"] == 40.0 and low["observed_s"] is None and low["severity"] is None
    assert low["first_seen"] is None and "coverage 40% is below 50%" in low["withheld_reason"]


def test_slow_zones_window_and_line_filters(client: TestClient) -> None:
    d = client.get("/v1/slow-zones?line=Red&window=last_24h").json()["data"]
    assert [(s["from_stop_name"], s["severity"]) for s in d["segments"]] == [("Alpha", "severe")]
    # the comparison is of the 7-day observation: the window only filters the observed list
    assert d["counts"]["matched"] == 1
    orange = client.get("/v1/slow-zones?line=Orange").json()["data"]
    assert orange["segments"] == [] and [r["status"] for r in orange["comparison"]] == [
        "listed_unmapped"
    ]


def test_slow_zones_with_an_empty_official_snapshot_says_not_captured_yet(
    root: str, tmp_path: Path
) -> None:
    import shutil

    import duckdb

    shutil.copytree(root.removeprefix("file://"), tmp_path / "x")
    gold = tmp_path / "x" / "gold"
    con = duckdb.connect()
    p = gold / "agg_slow_zone_comparison.parquet"
    con.execute(
        f"copy (select * from read_parquet('{p}') where status = 'observed_only') to '{p}.new' "
        "(format parquet)"
    )
    (gold / "agg_slow_zone_comparison.parquet.new").replace(p)
    # no snapshot: the comparison rows say not_captured
    con.execute(
        f"copy (select * replace ('not_captured' as official_status, null::date as snapshot_date, "
        f"null::varchar as source_url) from read_parquet('{p}')) to '{p}.new' (format parquet)"
    )
    (gold / "agg_slow_zone_comparison.parquet.new").replace(p)
    c = make(f"file://{tmp_path / 'x'}")
    d = c.get("/v1/slow-zones").json()["data"]
    assert d["official"]["status"] == "not_captured" and d["official"]["snapshot_date"] is None
    assert d["official"]["note"] == "official list not captured yet"
    assert d["counts"] == {"matched": 0, "observed_only": 1, "listed_only": 0, "listed_unmapped": 0}


def test_accessibility_lists_stations_with_an_outage_or_out_now(client: TestClient) -> None:
    body = client.get("/v1/accessibility").json()
    d = body["data"]
    assert d["window"] == "last_24h" and d["n_stations_in_network"] == 3
    assert d["signal"].startswith("announced outages")
    assert [s["station_id"] for s in d["stations"]] == ["place-a", "place-b"]  # place-c: none
    a, b = d["stations"]
    assert a["currently_out"] is True and a["n_currently_out"] == 1
    assert a["longest_open_outage_h"] == 41142.0 and a["outage_hours"] == 22.5
    assert a["evaluated_hours"] == 22  # the window's service hours not in a data outage
    assert a["n_elevator_outages"] == 1 and a["current_outage_text"][0].startswith(
        "Alpha Elevator 801"
    )
    assert (
        b["currently_out"] is False
        and b["n_escalator_outages"] == 1
        and b["current_outage_text"] == []
    )
    assert d["n_stations_out_now"] == 1 and body["provenance"]["tables"] == [
        "agg_accessibility_outages"
    ]


def test_accessibility_withholds_window_counts_below_half_coverage_but_not_who_is_out_now(
    client: TestClient,
) -> None:
    d = client.get("/v1/accessibility?window=last_7d").json()["data"]
    a = d["stations"][0]
    assert a["coverage_pct"] == 16.1 and "coverage 16.1% is below 50%" in a["withheld_reason"]
    assert a["outage_hours"] is None and a["n_outages"] is None and a["n_elevator_outages"] is None
    assert a["evaluated_hours"] is None  # withheld with the rest of the window's figures
    assert a["currently_out"] is True and a["longest_open_outage_h"] == 41142.0  # latest capture
    b = d["stations"][1]  # had an outage in the window: still listed, with its figures withheld
    assert b["station_id"] == "place-b" and b["currently_out"] is False
    assert b["n_outages"] is None and b["outage_hours"] is None and b["withheld_reason"]


def test_accessibility_line_and_station_filters(client: TestClient) -> None:
    orange = client.get("/v1/accessibility?line=Orange").json()["data"]["stations"]
    assert [s["station_id"] for s in orange] == ["place-b"]
    blue = client.get("/v1/accessibility?line=Blue").json()["data"]["stations"]
    assert blue == []  # nothing announced on the Blue line: an empty list, not an error
    one = client.get("/v1/accessibility?station=place-c").json()["data"]["stations"]
    assert [s["station_id"] for s in one] == ["place-c"] and one[0]["n_outages"] == 0


def _export_aged(root: str, tmp_path: Path, minutes: float | None, **extra: Any) -> TestClient:
    """The test export with its manifest exported `minutes` ago (None: no readable timestamp)."""
    import shutil
    from datetime import UTC, datetime, timedelta

    shutil.copytree(root.removeprefix("file://"), tmp_path / "x")
    path = tmp_path / "x" / "gold" / "manifest.json"
    m = json.loads(path.read_text())
    if minutes is None:
        m.pop("exported_at")
    else:
        at = datetime.now(UTC) - timedelta(minutes=minutes)
        m["exported_at"] = at.strftime("%Y-%m-%dT%H:%M:%SZ")
    m.update(extra)
    path.write_text(json.dumps(m))
    return make(f"file://{tmp_path / 'x'}")


@pytest.mark.parametrize(
    ("minutes", "status"),
    [(5, "fresh"), (88, "fresh"), (100, "delayed"), (175, "delayed"), (200, "stale"),
     (None, "unavailable")],
)  # fmt: skip
def test_status_follows_the_age_of_the_export(
    root: str, tmp_path: Path, minutes: float | None, status: str
) -> None:
    c = _export_aged(root, tmp_path, minutes)
    for path in ("/v1/lines", "/v1/lines/Red/reliability", "/v1/meta"):
        assert c.get(path).json()["status"] == status, path


def test_status_withheld_when_every_row_is_withheld(
    root: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from headway_api import app as api_app

    c = _export_aged(root, tmp_path, 5)
    real = api_app._coverage
    monkeypatch.setattr(api_app, "_coverage", lambda r: {**real(r), "withheld_rows": len(r)})
    assert c.get("/v1/lines/Red/reliability").json()["status"] == "withheld"
    # nothing to withhold (no rows): the age decides
    assert c.get("/v1/meta").json()["status"] == "fresh"
    # an unknown age is unavailable even when everything is withheld
    stale = _export_aged(root, tmp_path / "y", None)
    assert stale.get("/v1/lines/Red/reliability").json()["status"] == "unavailable"


def test_status_unavailable_on_error_responses(root: str, tmp_path: Path) -> None:
    import shutil

    shutil.copytree(root.removeprefix("file://"), tmp_path / "x")
    gold = tmp_path / "x" / "gold"
    m = json.loads((gold / "manifest.json").read_text())
    m["row_counts"].pop("agg_slo_rollup")
    (gold / "manifest.json").write_text(json.dumps(m))
    res = make(f"file://{tmp_path / 'x'}").get("/v1/slo")
    assert res.status_code == 404 and res.json()["status"] == "unavailable"


def test_provenance_comes_from_the_manifest(root: str, tmp_path: Path) -> None:
    c = _export_aged(
        root, tmp_path, 5, run_id="r" * 32, git_sha="abc1234", data_as_of="2026-11-23T00:00:00Z",
        metric_versions={"agg_line_reliability_window": 4, "agg_slo_rollup": 2, "other": 9},
    )  # fmt: skip
    body = c.get("/v1/lines/Red/reliability").json()
    prov = body["provenance"]
    assert (prov["run_id"], prov["git_sha"]) == ("r" * 32, "abc1234")
    assert prov["data_as_of"] == body["freshness"]["data_as_of"] == "2026-11-23T00:00:00Z"
    assert prov["exported_at"] == body["freshness"]["exported_at"]
    assert prov["metric_versions"] == {"agg_line_reliability_window": 4}  # only the tables used
    whole = c.get("/v1/meta").json()
    meta = whole["data"]
    assert "provenance" not in meta  # one provenance block: the envelope's
    assert whole["provenance"]["metric_versions"]["other"] == 9  # /v1/meta lists them all
    assert whole["provenance"]["metric_versions"]  # never an empty dict beside a populated manifest
    assert whole["provenance"]["git_sha"] == "abc1234"
    assert meta["freshness_rule"]["fresh_max_minutes"] == 90


def test_provenance_is_null_for_an_export_that_predates_it(client: TestClient) -> None:
    prov = client.get("/v1/lines/Red/reliability").json()["provenance"]
    assert prov["run_id"] is None and prov["git_sha"] is None and prov["metric_versions"] == {}


def test_the_root_redirects_to_the_docs_and_is_not_in_the_schema(client: TestClient) -> None:
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/docs"
    assert client.get("/", follow_redirects=True).status_code == 200  # the docs page itself
    assert "/" not in client.get("/openapi.json").json()["paths"]


def test_meta_never_reports_fresh_for_an_empty_export_or_null_coverage(
    root: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from headway_api import app as api_app

    c = _export_aged(root, tmp_path, 5)
    body = c.get("/v1/meta").json()
    assert body["status"] == "fresh"
    assert body["coverage"]["rows"] > 0 and body["coverage"]["mean_coverage_pct"] is not None
    # the export holds no rows at all
    real = api_app._export_coverage
    monkeypatch.setattr(api_app, "_export_coverage", lambda q: {**real(q), "rows": 0})
    assert c.get("/v1/meta").json()["status"] == "unavailable"
    # rows, but no coverage figure can be read
    monkeypatch.setattr(
        api_app,
        "_export_coverage",
        lambda q: {**real(q), "mean_coverage_pct": None, "min_coverage_pct": None},
    )
    assert c.get("/v1/meta").json()["status"] == "withheld"
