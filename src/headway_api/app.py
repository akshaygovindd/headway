"""The public read-only API (ADR-023): FastAPI over the public gold Parquet, no credentials.

Every 200 carries `data`, `coverage`, `freshness` and `provenance`. Enum and date errors are 422
with the allowed values; a table the export lacks is a 404 `not_available`.
"""

import json
import logging
import re
import time
from enum import Enum
from typing import Annotated, Any, Literal

from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, TypeAdapter

from headway_api import API_VERSION, queries, schemas
from headway_api.cache import GoldSource
from headway_api.queries import InputError, NotAvailableError, Result
from headway_api.settings import Settings
from headway_mcp import config, freshness, runner
from headway_mcp.catalog import LINES, METRICS_DOC

access_log = logging.getLogger("headway_api.access")
LineName = Literal["Red", "Orange", "Blue", "Green-B", "Green-C", "Green-D", "Green-E", "Mattapan"]
WindowName = Literal["last_24h", "last_7d"]
RULE = (
    f"A value from a row whose coverage is under {config.MIN_COVERAGE_PCT:g}% is withheld: null, "
    "with a reason next to it."
)


class Envelope(BaseModel):
    data: Any
    coverage: dict[str, Any]
    status: str
    freshness: dict[str, Any]
    provenance: dict[str, Any]


def _freshness(q: queries.Query) -> dict[str, Any]:
    m = q.snap.manifest
    return {"exported_at": m.get("exported_at"), "metrics_as_of": m.get("metrics_as_of"),
            "data_as_of": m.get("data_as_of"),
            "age_minutes": freshness.age_minutes(m.get("exported_at"))}  # fmt: skip


def _manifest_provenance(m: dict[str, Any], release_id: str | None = None) -> dict[str, Any]:
    """Where the numbers come from: the release (the pointer's), and the run and commit that
    exported them (null in an export that predates these fields)."""
    return {"release_id": release_id, "run_id": m.get("run_id"), "git_sha": m.get("git_sha"),
            "exported_at": m.get("exported_at"), "data_as_of": m.get("data_as_of")}  # fmt: skip


def _coverage(rows: list[dict[str, Any]]) -> dict[str, Any]:
    cov = [r["coverage_pct"] for r in rows if r.get("coverage_pct") is not None]
    withheld = sum(1 for r in rows if r.get("withheld_reason") or r.get("withheld_reasons"))
    return {
        "rows": len(rows),
        "mean_coverage_pct": round(sum(cov) / len(cov), 1) if cov else None,
        "min_coverage_pct": min(cov) if cov else None,
        "withheld_rows": withheld,
        "rule": RULE,
    }


def _export_coverage(q: queries.Query) -> dict[str, Any]:
    """What /v1/meta reports as coverage: the export itself. ``rows`` is the export's row count
    (the manifest's); the coverage figures are those of the line reliability table, null when it
    cannot be read. Neither is a row of this response, which has none."""
    counts = q.snap.manifest.get("row_counts") or {}
    cov: dict[str, Any] = {"rows": sum(int(n) for n in counts.values()), "withheld_rows": 0,
                           "rule": RULE,
                           "mean_coverage_pct": None, "min_coverage_pct": None}  # fmt: skip
    if "agg_line_reliability_window" in counts:
        try:
            rows, _, _ = q.run(
                lambda b: (
                    "select coverage_pct from read_parquet("
                    f"'{q.path(b, 'agg_line_reliability_window')}')"
                )
            )
        except Exception:  # noqa: BLE001 - an unreadable table is null coverage, not an error
            rows = []
        got = _coverage(rows)
        cov["mean_coverage_pct"], cov["min_coverage_pct"] = (
            got["mean_coverage_pct"],
            got["min_coverage_pct"],
        )
    return cov


def _envelope(q: queries.Query, res: Result, settings: Settings) -> Envelope:
    coverage = res.coverage or _coverage(res.rows)
    fresh = _freshness(q)
    versions = q.snap.manifest.get("metric_versions") or {}
    shown = versions if res.all_versions else {t: versions[t] for t in res.tables if t in versions}
    return Envelope(
        data=res.data,
        coverage=coverage,
        status=freshness.response_status(
            fresh["age_minutes"],
            coverage["rows"],
            coverage["withheld_rows"],
            needs_coverage=res.coverage is not None,
            mean_coverage=coverage["mean_coverage_pct"],
        ),
        freshness=fresh,
        provenance={
            **_manifest_provenance(q.snap.manifest, q.snap.release_id),
            "metric_versions": shown,
            "tables": res.tables,
            "definition": res.definition,
            "metrics_md": f"{METRICS_DOC}#{res.anchor}",
            "row_limit": settings.max_rows,
            "truncated": res.truncated,
            "served_from": q.snap.served_from,
            "sql": res.sql,
        },
    )


def create_app(settings: Settings | None = None, source: GoldSource | None = None) -> FastAPI:
    st = settings or Settings.from_env()
    src = source or GoldSource(st.data_url, st.cache_dir, queries.API_TABLES, st.recheck_s)
    app = FastAPI(
        title="Headway metric API",
        version=API_VERSION,
        description="Read-only MBTA subway reliability metrics from Headway's public gold tables. "
        f"{RULE} Definitions: docs/METRICS.md.",
        docs_url="/docs",
        openapi_url="/openapi.json",
        redoc_url=None,
    )

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        # the bare address is what people paste into a browser: send them to the documentation
        return RedirectResponse("/docs", status_code=307)

    @app.middleware("http")
    async def hygiene(request: Request, call_next: Any) -> Response:
        started = time.perf_counter()
        too_big = int(request.headers.get("content-length") or 0) > st.max_request_bytes
        if too_big or len(str(request.url)) > st.max_request_bytes:
            response: Response = JSONResponse(
                {"error": "request_too_large", "limit_bytes": st.max_request_bytes},
                status_code=413,
            )
        else:
            response = await call_next(request)
        if request.url.path.startswith("/v1"):
            ok = response.status_code == 200
            response.headers["Cache-Control"] = (
                f"public, max-age={st.cache_max_age_s}" if ok else "no-store"
            )
        access_log.info(json.dumps({
            "method": request.method, "path": request.url.path, "status": response.status_code,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
            "rows": getattr(request.state, "rows", None),
            "served_from": getattr(request.state, "served_from", None),
            "origin": request.headers.get("origin"),
        }, sort_keys=True))  # fmt: skip
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(st.cors_origins),
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["Content-Type"],
        max_age=600,
    )

    # --- errors ---------------------------------------------------------------------------

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        detail = []
        for e in exc.errors():
            allowed = re.findall(r"'([^']*)'", str(e.get("ctx", {}).get("expected", "")))
            detail.append({"loc": list(e["loc"]), "message": e["msg"], "allowed": allowed or None})
        return JSONResponse({"error": "validation_error", "detail": detail}, status_code=422)

    @app.exception_handler(InputError)
    async def _input(_: Request, exc: InputError) -> JSONResponse:
        detail = [{"loc": [], "message": str(exc), "allowed": exc.allowed}]
        return JSONResponse({"error": "validation_error", "detail": detail}, status_code=422)

    @app.exception_handler(NotAvailableError)
    async def _na(_: Request, exc: NotAvailableError) -> JSONResponse:
        body = {"error": "not_available", "status": "unavailable", "reason": exc.reason,
                "tables_in_export": exc.tables}  # fmt: skip
        return JSONResponse(body, status_code=404)

    @app.exception_handler(runner.ToolTimeoutError)
    async def _timeout(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"error": "timeout", "reason": str(exc)}, status_code=504)

    @app.exception_handler(runner.DataError)
    async def _data(_: Request, exc: Exception) -> JSONResponse:
        body = {"error": "data_unavailable", "status": "unavailable",
                "reason": "the gold export could not be read"}  # fmt: skip
        return JSONResponse(body, status_code=502)

    # --- endpoints ------------------------------------------------------------------------

    def serve(request: Request, call: Any) -> Envelope:
        q = queries.Query(src, st.max_rows)
        res: Result = call(q)
        request.state.rows = len(res.rows)
        request.state.served_from = q.snap.served_from
        return _envelope(q, res, st)

    v1 = "/v1"
    tag: list[str | Enum] = ["metrics"]

    @app.get(f"{v1}/lines", response_model=Envelope, tags=tag, summary="Lines and their coverage")
    def lines(request: Request) -> Envelope:
        return serve(request, lambda q: q.lines())

    def line_endpoint(name: str, summary: str) -> None:
        def handler(
            request: Request,
            line: LineName,
            window: Annotated[WindowName, Query(description="Rolling window")] = "last_24h",
        ) -> Envelope:
            return serve(request, lambda q: q.sections(name, line, window))

        handler.__name__ = f"line_{name}"
        app.get(f"{v1}/lines/{{line}}/{name}", response_model=Envelope, tags=tag,
                summary=summary)(handler)  # fmt: skip

    for name, summary in (
        ("reliability", "Predicted and actual schedule deviation, on-time share"),
        ("accuracy", "Accuracy of MBTA's published predictions by horizon"),
        ("headways", "Headway adherence: within band, bunched, gaps"),
        ("countdown", "Countdown accuracy by station"),
    ):
        line_endpoint(name, summary)

    @app.get(f"{v1}/lines/{{line}}/segments", response_model=Envelope, tags=tag,
             summary="Headway health per segment of a line")  # fmt: skip
    def line_segments(
        request: Request,
        line: LineName,
        window: Annotated[WindowName, Query(description="Rolling window")] = "last_24h",
        direction: Annotated[
            int | None, Query(ge=0, le=1, description="direction_id: 0 or 1")
        ] = None,
    ) -> Envelope:
        return serve(request, lambda q: q.segments(line, window, direction))

    @app.get(f"{v1}/lines/{{line}}/marey", response_model=Envelope, tags=tag,
             summary="Reconstructed arrivals of the last complete hour")  # fmt: skip
    def line_marey(
        request: Request,
        line: LineName,
        direction: Annotated[
            int | None, Query(ge=0, le=1, description="direction_id: 0 or 1")
        ] = None,
    ) -> Envelope:
        return serve(request, lambda q: q.marey(line, direction))

    @app.get(f"{v1}/lines/{{line}}/trip-time", response_model=Envelope, tags=tag,
             summary="Trip time against the timetable per direction and time band")  # fmt: skip
    def line_trip_time(
        request: Request,
        line: LineName,
        window: Annotated[WindowName, Query(description="Rolling window")] = "last_24h",
    ) -> Envelope:
        return serve(request, lambda q: q.trip_time(line, window))

    @app.get(f"{v1}/lines/{{line}}/trip-time-budget", response_model=Envelope, tags=tag,
             summary="Travel time between two stations (median, 95th percentile)")  # fmt: skip
    def line_trip_time_budget(
        request: Request,
        line: LineName,
        from_station: Annotated[
            str | None,
            Query(alias="from", min_length=1, max_length=64, description="Station id to start at"),
        ] = None,
        to_station: Annotated[
            str | None,
            Query(alias="to", min_length=1, max_length=64, description="Station id to end at"),
        ] = None,
        window: Annotated[WindowName, Query(description="Rolling window")] = "last_24h",
    ) -> Envelope:
        return serve(request, lambda q: q.trip_time_budget(line, from_station, to_station, window))

    @app.get(f"{v1}/slow-zones", response_model=Envelope, tags=tag,
             summary="Observed slow segments and the MBTA speed-restriction list")  # fmt: skip
    def slow_zones(
        request: Request,
        line: Annotated[LineName | None, Query(description="One line; default all")] = None,
        window: Annotated[
            WindowName, Query(description="Window of the observed segments")
        ] = "last_7d",
    ) -> Envelope:
        return serve(request, lambda q: q.slow_zones(line, window))

    @app.get(f"{v1}/accessibility", response_model=Envelope, tags=tag,
             summary="Announced elevator and escalator outages per station")  # fmt: skip
    def accessibility(
        request: Request,
        line: Annotated[LineName | None, Query(description="Only stations of this line")] = None,
        window: Annotated[WindowName, Query(description="Rolling window")] = "last_24h",
        station: Annotated[
            str | None, Query(min_length=1, max_length=64, description="One station id")
        ] = None,
    ) -> Envelope:
        return serve(request, lambda q: q.accessibility(line, window, station))

    @app.get(f"{v1}/lines/{{line}}/spacing-by-hour", response_model=Envelope, tags=tag,
             summary="Headway adherence per service hour of one service day")  # fmt: skip
    def line_spacing_by_hour(
        request: Request,
        line: LineName,
        date: Annotated[
            str | None, Query(description="Service date (YYYY-MM-DD); default: the latest")
        ] = None,
    ) -> Envelope:
        return serve(request, lambda q: q.spacing_by_hour(line, date))

    @app.get(f"{v1}/lines/{{line}}/disruptions", response_model=Envelope, tags=tag,
             summary="Line-scope service disruptions of the last 24 hours")  # fmt: skip
    def line_disruptions(request: Request, line: LineName) -> Envelope:
        return serve(request, lambda q: q.disruptions(line))

    @app.get(f"{v1}/incidents", response_model=Envelope, tags=tag, summary="Incidents in a range")
    def incidents(
        request: Request,
        line: LineName | None = None,
        from_: Annotated[str | None, Query(alias="from", description="YYYY-MM-DD, local")] = None,
        to: Annotated[str | None, Query(description="YYYY-MM-DD, local date")] = None,
    ) -> Envelope:
        value = line
        return serve(request, lambda q: q.incidents(value, from_, to))

    @app.get(f"{v1}/forecast/{{line}}", response_model=Envelope, tags=tag,
             summary="Next-hour delay forecast and training gate")  # fmt: skip
    def forecast(request: Request, line: LineName) -> Envelope:
        return serve(request, lambda q: q.forecast(line))

    @app.get(f"{v1}/pipeline/health", response_model=Envelope, tags=tag, summary="Pipeline health")
    def pipeline_health(
        request: Request, days: Annotated[int, Query(description="1 to 30")] = 7
    ) -> Envelope:
        return serve(request, lambda q: q.health(days))

    @app.get(f"{v1}/pipeline/heartbeat", response_model=Envelope, tags=tag,
             summary="Hourly capture heartbeat")  # fmt: skip
    def pipeline_heartbeat(
        request: Request,
        hours: Annotated[int, Query(description=f"1 to {queries.MAX_HEARTBEAT_HOURS}")] = 24,
    ) -> Envelope:
        return serve(request, lambda q: q.heartbeat(hours))

    @app.get(f"{v1}/pipeline/checks", response_model=Envelope, tags=tag,
             summary="Data-quality checks over the last hours")  # fmt: skip
    def pipeline_checks(
        request: Request,
        hours: Annotated[int, Query(description=f"1 to {queries.MAX_CHECK_HOURS}")] = 24,
    ) -> Envelope:
        return serve(request, lambda q: q.checks(hours))

    @app.get(f"{v1}/slo", response_model=Envelope, tags=tag, summary="Service level objectives")
    def slo(request: Request) -> Envelope:
        return serve(request, lambda q: q.slo())

    @app.get(f"{v1}/metrics", response_model=Envelope, tags=tag, summary="Metric definitions")
    def metrics(request: Request) -> Envelope:
        def call(q: queries.Query) -> Result:
            return Result(queries.metrics_catalog(), [], [], "", "Metric definitions", [])

        return serve(request, call)

    @app.get(f"{v1}/meta", response_model=Envelope, tags=tag, summary="Freshness and rules")
    def meta(request: Request) -> Envelope:
        def call(q: queries.Query) -> Result:
            data = {
                "api_version": API_VERSION,
                "lines": list(LINES),
                "windows": list(queries.WINDOWS),
                "tables_in_export": sorted(q.tables),
                "coverage_rules": {"min_coverage_pct": config.MIN_COVERAGE_PCT, "rule": RULE},
                "limits": {"max_rows": st.max_rows, "incident_range_days": 31,
                           "health_days": 30, "max_request_bytes": st.max_request_bytes},
                "cache_control": f"public, max-age={st.cache_max_age_s}",
                "metrics_md": METRICS_DOC,
                "freshness_rule": freshness.rule(),
            }  # fmt: skip
            return Result(
                data,
                [],
                [],
                "",
                "Export freshness and the rules every value follows",
                [],
                coverage=_export_coverage(q),
                all_versions=True,
            )

        return serve(request, call)

    base_openapi = app.openapi

    def typed_openapi() -> dict[str, Any]:
        """The default schema with each route's 200 answer typed by headway_api.schemas."""
        if app.openapi_schema is None:
            schema = base_openapi()
            for path, model in schemas.ROUTE_DATA.items():
                js = TypeAdapter(schemas.Envelope[model]).json_schema(  # type: ignore[valid-type]
                    ref_template="#/components/schemas/{model}"
                )
                schema["components"]["schemas"].update(js.pop("$defs", {}))
                content = schema["paths"][path]["get"]["responses"]["200"]["content"]
                content["application/json"]["schema"] = js
            app.openapi_schema = schema
        return app.openapi_schema

    app.openapi = typed_openapi  # type: ignore[method-assign]
    return app
