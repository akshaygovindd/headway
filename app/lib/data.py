"""Load gold tables and the live snapshot from a data URL (file:// or https://).

The URL comes from the HEADWAY_DATA_URL environment variable, then the Streamlit secret of the
same name, then the public default below. Only public HTTPS objects are read; no credentials.

Layout under the base URL: gold/current.json (names the release), gold/releases/<id>/<table>.parquet
and manifest.json (the old layout gold/<table>.parquet is read when there is no pointer),
live/vehicles_latest.json. Caching is left to the callers (the Streamlit pages).
"""

import io
import json
import os
import urllib.error
import urllib.request
from typing import Any

import pandas as pd

TIMEOUT_SECONDS = 15
ENV_VAR = "HEADWAY_DATA_URL"
DEFAULT_URL = "https://headway-public-381232271655.s3.us-east-1.amazonaws.com/public/boston"
GOLD_TABLES = (
    "agg_line_reliability_hourly",
    "agg_line_reliability_window",
    "agg_stop_deviation_daily",
    "agg_pipeline_health",
    "agg_quality_checks_hourly",
    "dim_route",
    "dim_stop",
    "route_shapes",
    "cost_daily",
    "agg_quarantine_reasons",  # exports before it was added lack it; the page loads it optionally
)
# Release 2 aggregates; present in the export only when the deployment has enabled them.
R2_TABLES = (
    "agg_arrival_reconstruction_daily",
    "agg_prediction_accuracy_daily",
    "agg_actual_deviation_hourly",
    "agg_headway_adherence_hourly",
    "agg_ett_daily",
    "agg_active_alerts",
    "agg_accuracy_window",
    "agg_actual_deviation_window",
    "agg_headway_window",
    "agg_ett_window",
    "agg_actual_deviation_daily",
    "agg_headway_adherence_daily",
    "agg_slo_daily",
    "agg_slo_rollup",
    "agg_countdown_accuracy_window",
    "agg_countdown_accuracy_daily",
)
# Release 3 forecast tables; present only when the deployment has enabled them. The backtest is
# exported only once a line has passed the training gate.
R3_TABLES = (
    "agg_forecast_next_hour",
    "agg_forecast_gate_status",
    "agg_forecast_backtest",
    "agg_incidents",
    "agg_alert_matching_daily",
    "agg_weather_comparison",
)


class DataUnavailableError(RuntimeError):
    """The data source could not be read."""


def secret_url() -> str:
    """The HEADWAY_DATA_URL Streamlit secret, or "" when there is no secrets file or key."""
    try:
        import streamlit as st

        return str(st.secrets.get(ENV_VAR, "") or "")
    except Exception:  # no secrets.toml, or streamlit unavailable
        return ""


def base_url(value: str | None = None) -> str:
    """Resolve the data root: `value`, else env, else Streamlit secret, else the public default."""
    url = value if value is not None else os.environ.get(ENV_VAR) or secret_url() or DEFAULT_URL
    if not url.startswith(("file://", "https://")):
        raise DataUnavailableError(f"{ENV_VAR} must start with file:// or https://")
    return url.rstrip("/")


def observability_url(base: str) -> str | None:
    """The daily Elementary report written by the transform, or None for a local data root."""
    return f"{base}/observability/index.html" if base.startswith("https://") else None


def read_bytes(url: str) -> bytes:
    if not url.startswith(("file://", "https://")):
        raise DataUnavailableError(f"unsupported URL scheme: {url}")
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT_SECONDS) as resp:  # noqa: S310
            return bytes(resp.read())
    except (urllib.error.URLError, OSError) as exc:
        raise DataUnavailableError(f"cannot read {url}: {exc}") from exc


def read_json(url: str) -> dict[str, Any]:
    try:
        doc = json.loads(read_bytes(url))
    except json.JSONDecodeError as exc:
        raise DataUnavailableError(f"invalid JSON at {url}: {exc}") from exc
    if not isinstance(doc, dict):
        raise DataUnavailableError(f"expected a JSON object at {url}")
    return doc


def gold_root(base: str) -> str:
    """The URL of the current gold release (ADR-027), or ``<base>/gold`` before the first one.

    Only a missing ``current.json`` means the old layout; any other failure is raised, so a network
    blip never silently serves the old files.
    """
    try:
        pointer = read_json(f"{base}/gold/current.json")
    except DataUnavailableError as exc:
        if _is_missing(exc):
            return f"{base}/gold"
        raise
    prefix = pointer.get("prefix")
    if not isinstance(prefix, str):
        raise DataUnavailableError(f"{base}/gold/current.json is not a release pointer")
    return f"{base}/gold/{prefix}"


def _is_missing(exc: DataUnavailableError) -> bool:
    cause = exc.__cause__
    if isinstance(cause, urllib.error.HTTPError):
        return cause.code in (403, 404)
    return isinstance(cause, FileNotFoundError) or isinstance(
        getattr(cause, "reason", None), FileNotFoundError
    )


def load_table(base: str, name: str) -> pd.DataFrame:
    if name not in GOLD_TABLES and name not in R2_TABLES and name not in R3_TABLES:
        raise ValueError(f"not a gold table: {name}")
    return pd.read_parquet(io.BytesIO(read_bytes(f"{gold_root(base)}/{name}.parquet")))


def load_optional_table(base: str, name: str) -> pd.DataFrame | None:
    """A Release 2 table, or None when the export does not have it (R2 not enabled)."""
    try:
        return load_table(base, name)
    except DataUnavailableError:
        return None


def load_manifest(base: str) -> dict[str, Any]:
    """The manifest of the current release, with that release's id added as ``release_id``."""
    root = gold_root(base)
    manifest = read_json(f"{root}/manifest.json")
    release_id = root.rsplit("/", 1)[-1] if "/releases/" in root else None
    return {**manifest, "release_id": release_id}


def load_snapshot(base: str) -> dict[str, Any]:
    return read_json(f"{base}/live/vehicles_latest.json")


def load_analyst_examples(base: str) -> dict[str, Any] | None:
    """gold/analyst_examples.json (precomputed answers), or None when the export has none."""
    try:
        return read_json(f"{gold_root(base)}/analyst_examples.json")
    except DataUnavailableError:
        return None
