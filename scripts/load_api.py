"""Load-test the metric API over a read-only copy of gold, on this machine; no AWS, no credentials.

    uv run python scripts/load_api.py .local/api_load/public/boston \
        [--rates 10,30] [--seconds 60] [--burst 20] [--out .local/api_load/result.json]

The directory is a copy of the public bucket's ``public/<city>`` (``gold/`` inside it). The script
starts the API as a fresh process (uvicorn on the app the Lambda runs through Mangum, built by
``scripts/load_api_app.py`` with the warm-copy cache the Lambda uses), measures its **cold start**,
then sends an **open-loop** load: requests leave on schedule whether or not earlier ones came
back, which is how a client sees a server fall behind:

  * one burst of ``--burst`` requests at once (API Gateway's burst limit is 20), then
  * ``--rates`` requests a second for ``--seconds`` each: 10 is the production throttle
    (``api_throttle_rate``), 30 is three times that.

Each request goes to the next endpoint of ``ENDPOINTS`` in turn, so every endpoint gets an equal
share. It reports per endpoint count, p50, p95, p99 and max latency, the status codes, and the
error rate (a 5xx, a timeout or a connection error; the documented 404 ``not_available`` of an
endpoint whose table the export lacks is counted apart), and the API process's resident memory.
What it cannot show: API Gateway's throttle (here nothing is refused), Lambda's CPU share (1024 MB
is about 0.6 vCPU; this machine is faster), and the network between Lambda and the bucket (the
cold start copies the tables from local disk instead of downloading them from S3).
"""

import argparse
import asyncio
import json
import os
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
LINES = ["Red", "Orange", "Blue", "Green-B", "Green-C", "Green-D", "Green-E", "Mattapan"]
PER_LINE = [
    "reliability",
    "accuracy",
    "headways",
    "countdown",
    "segments",
    "marey",
    "trip-time",
    "spacing-by-hour",
    "disruptions",
]
ENDPOINTS: list[str] = (
    [
        "/v1/lines",
        "/v1/slo",
        "/v1/metrics",
        "/v1/meta",
        "/v1/incidents",
        "/v1/slow-zones",
        "/v1/accessibility",
        "/v1/pipeline/health",
        "/v1/pipeline/heartbeat",
        "/v1/pipeline/checks",
    ]
    + [f"/v1/forecast/{line}" for line in LINES[:3]]
    + [f"/v1/lines/{line}/{what}" for line in LINES[:3] for what in PER_LINE]
    + ["/v1/lines/Red/trip-time-budget?from=place-davis&to=place-harsq"]
)
TIMEOUT_S = 15.0  # the Lambda's timeout


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def rss_mb(pid: int) -> float:
    out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True)
    return int(out.stdout.strip() or 0) / 1024


class Api:
    """The API as a fresh process, with the Lambda's settings (the warm copy in a temp dir)."""

    def __init__(self, data_url: str, cache_dir: str) -> None:
        self.port = free_port()
        env = {
            **os.environ,
            "LOAD_DATA_URL": data_url,
            "LOAD_CACHE_DIR": cache_dir,
            "PYTHONPATH": f"{ROOT / 'scripts'}{os.pathsep}{os.environ.get('PYTHONPATH', '')}",
        }
        self.started = time.perf_counter()
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "load_api_app:make",
                "--factory",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--log-level",
                "warning",
            ],
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.base = f"http://127.0.0.1:{self.port}"

    def stop(self) -> None:
        self.proc.terminate()
        self.proc.wait(timeout=10)


def cold_start(api: Api) -> dict[str, float]:
    """Seconds from the process starting to the first answer, and the first data request."""
    with httpx.Client(timeout=TIMEOUT_S) as c:
        ready = None
        while ready is None:
            if api.proc.poll() is not None:
                raise SystemExit("the API process exited while starting")
            try:
                c.get(f"{api.base}/openapi.json")
                ready = time.perf_counter() - api.started
            except httpx.TransportError:
                time.sleep(0.02)
        t0 = time.perf_counter()
        first = c.get(f"{api.base}/v1/lines/Red/reliability")
        first_ms = (time.perf_counter() - t0) * 1000
        assert first.status_code == 200, first.text
        t0 = time.perf_counter()
        c.get(f"{api.base}/v1/lines/Red/reliability")
        second_ms = (time.perf_counter() - t0) * 1000
    return {
        "process_to_listening_s": round(ready, 2),
        "first_data_request_ms": round(first_ms),
        "second_data_request_ms": round(second_ms),
    }


def pct(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


async def one(
    client: httpx.AsyncClient, base: str, path: str, out: list[tuple[str, int, float]]
) -> None:
    t0 = time.perf_counter()
    try:
        r = await client.get(f"{base}{path}")
        status = r.status_code
    except httpx.HTTPError:
        status = 0  # a timeout or a refused connection
    out.append((path.split("?")[0], status, (time.perf_counter() - t0) * 1000))


async def phase(base: str, rate: float, seconds: float, burst: int, pid: int) -> dict[str, Any]:
    results: list[tuple[str, int, float]] = []
    peak = [rss_mb(pid)]
    stop = asyncio.Event()

    async def sample() -> None:
        while not stop.is_set():
            peak[0] = max(peak[0], rss_mb(pid))
            await asyncio.sleep(0.25)

    limits = httpx.Limits(max_connections=200, max_keepalive_connections=50)
    async with httpx.AsyncClient(timeout=TIMEOUT_S, limits=limits) as client:
        sampler = asyncio.create_task(sample())
        tasks: list[asyncio.Task[None]] = []
        n = 0
        if burst:  # the burst: all at once
            for _ in range(burst):
                tasks.append(
                    asyncio.create_task(one(client, base, ENDPOINTS[n % len(ENDPOINTS)], results))
                )
                n += 1
            await asyncio.sleep(1.0)
        start = time.perf_counter()
        total = int(rate * seconds)
        for i in range(total):  # open loop: request i leaves at i / rate
            delay = start + i / rate - time.perf_counter()
            if delay > 0:
                await asyncio.sleep(delay)
            tasks.append(
                asyncio.create_task(one(client, base, ENDPOINTS[n % len(ENDPOINTS)], results))
            )
            n += 1
        await asyncio.gather(*tasks)
        stop.set()
        await sampler
    return {
        "rate": rate,
        "requests": len(results),
        "seconds": seconds,
        "burst": burst,
        "peak_rss_mb": round(peak[0]),
        "results": results,
    }


def summarise(res: dict[str, Any]) -> dict[str, Any]:
    by: dict[str, list[tuple[int, float]]] = {}
    for path, status, ms in res["results"]:
        by.setdefault(path, []).append((status, ms))
    per = {}
    for path, rows in sorted(by.items()):
        lat = [ms for _, ms in rows]
        codes: dict[int, int] = {}
        for status, _ in rows:
            codes[status] = codes.get(status, 0) + 1
        per[path] = {
            "n": len(rows),
            "p50": round(pct(lat, 0.5), 1),
            "p95": round(pct(lat, 0.95), 1),
            "p99": round(pct(lat, 0.99), 1),
            "max": round(max(lat), 1),
            "codes": codes,
        }
    all_rows = [r for rows in by.values() for r in rows]
    lat = [ms for _, ms in all_rows]
    errors = sum(1 for s, _ in all_rows if s == 0 or s >= 500)
    unavailable = sum(1 for s, _ in all_rows if s == 404)
    return {
        "rate": res["rate"],
        "requests": res["requests"],
        "errors": errors,
        "error_rate_pct": round(100 * errors / len(all_rows), 3),
        "not_available_404": unavailable,
        "p50": round(pct(lat, 0.5), 1),
        "p95": round(pct(lat, 0.95), 1),
        "p99": round(pct(lat, 0.99), 1),
        "max": round(max(lat), 1),
        "mean": round(statistics.fmean(lat), 1),
        "peak_rss_mb": res["peak_rss_mb"],
        "per_endpoint": per,
    }


def markdown(cold: dict[str, float], idle_rss: float, phases: list[dict[str, Any]]) -> str:
    lines = [
        f"Cold start (fresh process): {cold['process_to_listening_s']} s to listening, first data "
        f"request {cold['first_data_request_ms']} ms (downloads the tables), the next "
        f"{cold['second_data_request_ms']} ms. Resident memory after the first request: "
        f"{idle_rss:.0f} MB.",
        "",
        "| Load | Requests | Errors | 404 not_available | p50 ms | p95 ms | p99 ms | max ms "
        "| Peak RSS MB |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for p in phases:
        lines.append(
            f"| {p['rate']:g} req/s | {p['requests']} | {p['errors']} ({p['error_rate_pct']} %) "
            f"| {p['not_available_404']} | {p['p50']} | {p['p95']} | {p['p99']} | {p['max']} "
            f"| {p['peak_rss_mb']} |"
        )
    for p in phases:
        lines += [
            "",
            f"Per endpoint at {p['rate']:g} req/s:",
            "",
            "| Endpoint | n | p50 ms | p95 ms | p99 ms | Codes |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for path, e in p["per_endpoint"].items():
            codes = ", ".join(f"{c}x{n}" for c, n in sorted(e["codes"].items()))
            lines.append(
                f"| `{path}` | {e['n']} | {e['p50']} | {e['p95']} | {e['p99']} | {codes} |"
            )
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path, help="a copy of public/<city> (gold/ inside)")
    ap.add_argument("--rates", default="10,30")
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--burst", type=int, default=20)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as cache:
        api = Api(f"file://{args.root.resolve()}", cache)
        try:
            cold = cold_start(api)
            idle = rss_mb(api.proc.pid)
            phases = [
                summarise(
                    asyncio.run(phase(api.base, float(r), args.seconds, args.burst, api.proc.pid))
                )
                for r in args.rates.split(",")
            ]
        finally:
            api.stop()
    text = markdown(cold, idle, phases)
    print(text)
    if args.out:
        args.out.write_text(
            json.dumps({"cold_start": cold, "idle_rss_mb": idle, "phases": phases}, indent=2)
        )
    return 1 if any(p["errors"] for p in phases) else 0


if __name__ == "__main__":
    sys.exit(main())
