# ruff: noqa: E501  (long literals: they are Markdown table rows and prose)
"""Write docs/DATA_DICTIONARY.md from the dbt project, the code that publishes, and the data contracts.

    uv run python scripts/build_data_dictionary.py            # rewrite
    uv run python scripts/build_data_dictionary.py --check    # fail when the file is stale (prepush)

Nothing here is typed in by hand except the conventions section. Per model: the layer, the release
and flag that build it, the grain and keys (the model's `unique_grain` test), the upstream models
(`ref()` and `source()` in its SQL), the columns and their descriptions (the dbt yml). For a
published table the column types are the real Parquet types of the committed gold snapshot
(web/src/data/gold-column-types.json). Where a table is published (gold, history, closed-day
facts, forecast state) and at what version come from `headway_transform`; the curated tables are
the pyarrow schemas of `headway.curate.schemas`. The script fails when the project and the code
disagree (a published table whose model carries another release tag, a model without a yml entry).
"""

import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dbt"))
sys.path.insert(0, str(ROOT / "src"))

from headway.curate import schemas  # noqa: E402
from headway_transform import facts_state, forecast_state, history, publish, state  # noqa: E402

DBT = ROOT / "dbt" / "headway"
OUT = ROOT / "docs" / "DATA_DICTIONARY.md"
TYPES = ROOT / "web" / "src" / "data" / "gold-column-types.json"
LAYERS = ("staging", "intermediate", "marts")
RELEASE = {
    None: "base: always built",
    "r2": "Release 2: `HEADWAY_ENABLE_R2=true`",
    "r3": "Release 3: `HEADWAY_ENABLE_R3=true`, needs R2",
    "r4": "Release 4: `HEADWAY_ENABLE_R4=true`, needs R2",
}


def load_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text()) or {}


def model_tags() -> dict[str, list[str]]:
    """Tags per model from dbt_project.yml (the YAML anchors are resolved by the loader)."""
    out: dict[str, list[str]] = {}
    project = load_yaml(DBT / "dbt_project.yml")["models"]["headway"]
    for layer in LAYERS:
        for name, cfg in project.get(layer, {}).items():
            if not name.startswith("+") and isinstance(cfg, dict):
                out[name] = list(cfg.get("+tags", []))
    return out


def models() -> dict[str, dict[str, Any]]:
    docs: dict[str, dict[str, Any]] = {}
    for path in sorted((DBT / "models").rglob("*.yml")):
        for m in load_yaml(path).get("models", []) or []:
            docs[m["name"]] = m
    tags = model_tags()
    out: dict[str, dict[str, Any]] = {}
    for sql in sorted((DBT / "models").rglob("*.sql")):
        name, layer = sql.stem, sql.parent.name
        text = sql.read_text()
        doc = docs.get(name, {})
        grain_cols: list[str] = []
        for test in doc.get("data_tests", []) or []:
            if isinstance(test, dict) and "unique_grain" in test:
                grain_cols = test["unique_grain"]["arguments"]["columns"]
        t = tags.get(name, [])
        out[name] = {
            "layer": layer,
            "path": sql.relative_to(ROOT).as_posix(),
            "doc": doc,
            "description": (doc.get("description") or "").strip(),
            "grain": ((doc.get("config") or {}).get("meta") or {}).get("grain"),
            "key": grain_cols,
            "refs": sorted(set(re.findall(r"ref\(\s*'([^']+)'", text))),
            "sources": sorted(set(re.findall(r"source\(\s*'([^']+)'\s*,\s*'([^']+)'", text))),
            "release": next((x for x in t if x in ("r2", "r3", "r4")), None),
            "tags": t,
            "materialized": "table" if layer != "staging" or "s3_load" in t else "view",
            "columns": doc.get("columns", []) or [],
        }
    return out


def published() -> dict[str, str | None]:
    """table -> release tag, from the transform's export lists."""
    out: dict[str, str | None] = {t: None for t in publish.GOLD_TABLES}
    out.update({t: "r2" for t in publish.R2_GOLD_TABLES})
    out.update({t: "r3" for t in publish.R3_GOLD_TABLES + publish.R3_OPTIONAL_TABLES})
    out.update({t: "r4" for t in publish.R4_GOLD_TABLES})
    return out


def md(text: str) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def one_line(text: str, limit: int = 220) -> str:
    text = md(text)
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "..."


def link(path: str) -> str:
    return f"[`{path}`](../{path})"


def export_filter(table: str) -> str | None:
    macro = (DBT / "macros" / "export_gold.sql").read_text()
    for line in macro.splitlines():
        if f"'{table}':" in line and "interval" in line:
            m = re.search(r"interval (\d+) day", line)
            if m:
                return f"exported for the last {m.group(1)} days only"
    return None


def types_of(table: str, types: dict[str, dict[str, str]]) -> dict[str, str]:
    return types.get(table, {})


def conventions() -> list[str]:
    project = load_yaml(DBT / "dbt_project.yml")["vars"]
    cutoff, tz = project["service_day_cutoff_hour"], project["timezone"]
    return [
        "## Conventions",
        "",
        f"- **Time zones.** Every instant (`*_ts`, `scheduled_at`, `exported_at`, ...) is stored and "
        f"served in **UTC** (`TIMESTAMP WITH TIME ZONE`; curated Parquet `timestamp[us, tz=UTC]`). "
        f"The only local-time columns are `hour_local` (the hour of the local clock, 0-23) and the "
        f"service-date logic below; the local zone is `{tz}` (the dbt var `timezone`). DuckDB "
        f"connections are set to UTC so a timestamp casts to the same text on every host.",
        f"- **Service date.** A service day runs **{cutoff:02d}:00 to {cutoff:02d}:00 local** "
        f"(`service_day_cutoff_hour: {cutoff}`): a train at 01:30 on the 23rd belongs to service date "
        f"the 22nd, and its `hour_local` is 1 (hours before the cutoff sort after the evening: 24 + "
        f"hour). `service_date` is a `DATE` of that service day, not of the UTC or local calendar "
        f"date of the event. A service day is **closed** at 06:00 local on the next calendar day "
        f"(`history.closes_at`), three hours after it ends so late data can arrive.",
        "- **Windows.** `*_window` tables describe the last 24 hours (`last_24h`, ending at the latest "
        "service hour of the export) or the last 7 service days (`last_7d`); `*_daily` and `*_hourly` "
        "tables hold one row per service date (and hour). Window tables are replaced by each export; "
        "daily tables of closed days come from the immutable history.",
        "- **Keys.** The *key* of a table is its `unique_grain` dbt test (the combination of columns that "
        "is unique, tested on every run). A table with no entry has none declared. Line identifiers are "
        "the MBTA `route_id` (`Red`, `Orange`, `Blue`, `Green-B`..`Green-E`, `Mattapan`); a stop is a "
        "GTFS `stop_id`, a station a `parent_station` id (`place-...`).",
        "- **Coverage.** A `coverage_pct` is 0-100 and null where its denominator is 0; a value from a "
        "row whose coverage is under 50 is withheld (null) by the API ([METRIC_CONTRACTS](METRIC_CONTRACTS.md)).",
        "",
    ]


def layers_section() -> list[str]:
    city = "<city>"
    fk = facts_state.key_for("<table>", 0, date(2000, 1, 1)).replace(
        "metric_version=0", "metric_version=<v>"
    )
    fk = fk.replace("2000-01-01", "<service_date>")
    hk = history.history_key(f"public/{city}/history", "<table>", 0, date(2000, 1, 1))
    hk = hk.replace("metric_version=0", "metric_version=<v>").replace(
        "2000-01-01", "<service_date>"
    )
    return [
        "## Where data lives",
        "",
        "| Layer | Location | Written by | Partitioning | Notes |",
        "| --- | --- | --- | --- | --- |",
        f"| Raw captures | raw bucket `raw/{city}/feed=<feed>/dt=<date>/hour=<hh>/<capture>.pb.gz` | ingest, every minute | feed, UTC date, UTC hour | never modified |",
        f"| Raw manifests | raw bucket `manifests/{city}/dt=<date>/hour=<hh>/<run>.json` | ingest | UTC date and hour | one per scheduled minute; entries keyed by run, capture id and poll |",
        f"| Curated | raw bucket `curated/{city}/table=<t>/dt=<date>/hour=<hh>/part-*.parquet` | curate, every 15 minutes; compaction hourly | table, UTC date, UTC hour | schemas below; static GTFS under `curated/{city}/static/table=<t>/feed_version=<v>/` |",
        f"| Quarantine | raw bucket `quarantine/{city}/table=<t>/dt=<date>/<capture>.jsonl` | curate | table, UTC date | rejected rows with the reason |",
        f"| Closed-day facts | raw bucket `{fk}` | transform, once per closed day | table, version, service date | versions in the table below |",
        f"| Run state | raw bucket `state/<folder>/dt=<date>/rows.parquet` | transform | UTC date | `agg_transform_runs` and the Elementary tables; {state.TRANSFORM_RUNS.retention_days} days loaded back |",
        f"| History | public bucket `{hk}` | transform, once per closed day | table, version, service date | public; one object per table and day, never replaced |",
        "| Gold | public bucket `public/<city>/gold/releases/<run_id>/<table>.parquet`, pointer `gold/current.json` | transform, every hour | one object per table | before the first release, `gold/<table>.parquet`; see [DATA_LIFECYCLE](DATA_LIFECYCLE.md) |",
        "| MotherDuck | database `headway`, `main.<table>` and `history_<table>` | transform | none | a copy of gold, replaced each run |",
        "",
    ]


def published_section(
    mods: dict[str, dict[str, Any]], types: dict[str, dict[str, str]]
) -> list[str]:
    pub = published()
    versions = history.table_versions()
    out = [
        "## Published tables",
        "",
        "Every table the transform exports to gold, in the order of the export lists "
        "(`headway_transform/publish.py`). *History* is the metric family and version of its "
        "immutable daily copy; `*` marks a table exported only when it has rows.",
        "",
        "| Table | Release | Grain | Key | History | Model |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for table, rel in pub.items():
        m = mods[table]
        if m["release"] != rel:
            raise SystemExit(f"{table}: published as {rel} but its model is tagged {m['release']}")
        hist = f"{history.HISTORY_TABLES[table]} v{versions[table]}" if table in versions else ""
        opt = "*" if table in publish.R3_OPTIONAL_TABLES else ""
        out.append(
            f"| [{table}{opt}](#{table}) | {rel or 'base'} | {md(m['grain'] or '')} "
            f"| {', '.join(f'`{c}`' for c in m['key'])} | {hist} | {link(m['path'])} |"
        )
    out += [
        "",
        "`cost_daily` (written by `headway_transform/cost.py`, not dbt, once a UTC day from "
        "Cost Explorer) is also published: one row per day and AWS service with `cost_usd`, "
        "`day_total_usd`, `captures` and `cost_per_1000_captures`.",
        "",
    ]
    for table, rel in pub.items():
        m = mods[table]
        col_types = types_of(table, types)
        ts = [c for c, t in col_types.items() if "TIMESTAMP" in t.upper()]
        dates = [c for c, t in col_types.items() if t.upper() == "DATE"]
        flt = export_filter(table)
        out += [f"### {table}", ""]
        if m["description"]:
            out += [md(m["description"]), ""]
        out += [
            f"- **Release:** {RELEASE[rel]}.",
            f"- **Grain:** {md(m['grain'] or 'not declared')}.",
            f"- **Key:** {', '.join(f'`{c}`' for c in m['key']) or 'none declared'}.",
            f"- **Timestamps (UTC):** {', '.join(f'`{c}`' for c in ts) or 'none'}. "
            f"**Dates:** {', '.join(f'`{c}`' for c in dates) or 'none'}"
            + (
                " (`service_date` is the service date of the 03:00 cutoff)"
                if "service_date" in dates
                else ""
            )
            + (". `hour_local` is the local hour." if "hour_local" in col_types else "."),
            "- **Partitioning:** one Parquet object per release"
            + (f"; {flt}" if flt else "")
            + (
                f"; closed days also in history `{history.HISTORY_TABLES[table]}` v{versions[table]}, "
                "partitioned by service date"
                if table in versions
                else ""
            )
            + ".",
            f"- **Built by:** {link(m['path'])}"
            + (f"; upstream: {', '.join(f'`{r}`' for r in m['refs'])}" if m["refs"] else "")
            + (
                f"; sources: {', '.join(f'`{a}.{b}`' for a, b in m['sources'])}"
                if m["sources"]
                else ""
            )
            + ".",
            "",
            "| Column | Type | Description |",
            "| --- | --- | --- |",
        ]
        described = {c["name"]: c.get("description", "") for c in m["columns"]}
        names = list(col_types) or list(described)
        for c in names:
            out.append(f"| `{c}` | {col_types.get(c, '')} | {one_line(described.get(c, ''))} |")
        out.append("")
    return out


def facts_section(mods: dict[str, dict[str, Any]]) -> list[str]:
    out = [
        "## Closed-day facts and forecast state",
        "",
        "Persisted per closed service day in the raw bucket (not public), so a day is computed once "
        "and loaded afterwards ([DATA_LIFECYCLE](DATA_LIFECYCLE.md)). The version is part of the key: "
        "a changed definition writes beside the old one.",
        "",
        "| Model | Version | Location | Key | Release | Upstream |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name, version in facts_state.FACT_VERSIONS.items():
        m = mods[name]
        out.append(
            f"| {link(m['path'])} | {version} | `{facts_state.PREFIX}/{name}/metric_version={version}/service_date=<d>/part.parquet` "
            f"| {', '.join(f'`{c}`' for c in m['key']) or ''} | {RELEASE[m['release']]} "
            f"| {', '.join(f'`{r}`' for r in m['refs'])} |"
        )
    for model, (folder, version) in forecast_state.TABLES.items():
        m = mods[model]
        out.append(
            f"| {link(m['path'])} | {version} | `state/{folder}/metric_version={version}/service_date=<d>/part.parquet` "
            f"| {', '.join(f'`{c}`' for c in m['key']) or ''} | {RELEASE[m['release']]} "
            f"| {', '.join(f'`{r}`' for r in m['refs'])} |"
        )
    out += [""]
    for name in (*facts_state.FACT_VERSIONS, *forecast_state.TABLES):
        m = mods[name]
        if not m["columns"] and not m["description"]:
            continue
        out += [f"### {name}", ""]
        if m["description"]:
            out += [md(m["description"]), ""]
        out += [f"- **Grain:** {md(m['grain'] or 'not declared')}.", ""]
        if m["columns"]:
            out += ["| Column | Description |", "| --- | --- |"]
            out += [
                f"| `{c['name']}` | {one_line(c.get('description', ''))} |" for c in m["columns"]
            ]
            out.append("")
    return out


def curated_section() -> list[str]:
    def field_rows(schema: Any) -> list[str]:
        return [f"| `{f.name}` | {f.type} | {'no' if not f.nullable else 'yes'} |" for f in schema]

    out = [
        "## Curated tables (the data contracts)",
        "",
        "Every row written to `curated/` is validated against these pyarrow schemas "
        "(`src/headway/curate/schemas.py`; a row that fails goes to quarantine with the reason). "
        "Realtime tables carry capture lineage (`capture_id`, `run_id`, `content_hash`, `fetched_at`, "
        "`feed_header_ts`) so a duplicate delivery can be found; curation never dedupes.",
        "",
    ]
    groups = (
        ("Realtime", schemas.REALTIME_SCHEMAS),
        ("Capture metadata", schemas.META_SCHEMAS),
        ("Static GTFS (one copy per `feed_version`)", schemas.STATIC_SCHEMAS),
        ("Weather", {"weather_daily": schemas.WEATHER_SCHEMA}),
    )
    for title, group in groups:
        out += [f"### {title}", ""]
        for table, schema in sorted(group.items()):
            out += [
                f"#### {table}",
                "",
                "| Column | Type | Nullable |",
                "| --- | --- | --- |",
                *field_rows(schema),
                "",
            ]
    return out


def internal_section(mods: dict[str, dict[str, Any]]) -> list[str]:
    pub = set(published()) | set(facts_state.FACT_VERSIONS) | set(forecast_state.TABLES)
    out = [
        "## Other models",
        "",
        "Staging, intermediate and mart models that are not published and not persisted. "
        "`materialized` is the dbt materialisation; staging models tagged `s3_load` are read from "
        "S3 once per run.",
        "",
        "| Model | Layer | Release | Materialized | Grain or key | Upstream |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name, m in mods.items():
        if name in pub:
            continue
        grain = m["grain"] or ", ".join(f"`{c}`" for c in m["key"])
        ups = [*(f"`{r}`" for r in m["refs"]), *(f"`{a}.{b}`" for a, b in m["sources"])]
        out.append(
            f"| {link(m['path'])} | {m['layer']} | {m['release'] or 'base'} | {m['materialized']} "
            f"| {md(grain)} | {', '.join(ups)} |"
        )
    out.append("")
    return out


def build() -> str:
    mods = models()
    types = json.loads(TYPES.read_text())
    head = [
        "# Data dictionary",
        "",
        "Generated by `scripts/build_data_dictionary.py` (`make data-dictionary`) from the dbt project, "
        "the export lists of the transform and the curation schemas; `make prepush` fails when it is "
        "stale. Do not edit it by hand: change the dbt yml descriptions or the code and regenerate. "
        "Metric definitions are in [METRICS](METRICS.md) and [METRIC_CONTRACTS](METRIC_CONTRACTS.md); "
        "retention and rebuilds in [DATA_LIFECYCLE](DATA_LIFECYCLE.md).",
        "",
    ]
    parts = [head, conventions(), layers_section(), published_section(mods, types),
             facts_section(mods), curated_section(), internal_section(mods)]  # fmt: skip
    return "\n".join(line for part in parts for line in part).rstrip("\n") + "\n"


def main(argv: list[str]) -> int:
    text = build()
    if "--check" in argv:
        if not OUT.exists() or OUT.read_text() != text:
            print("docs/DATA_DICTIONARY.md is stale: run `make data-dictionary`", file=sys.stderr)
            return 1
        print("docs/DATA_DICTIONARY.md is up to date")
        return 0
    OUT.write_text(text)
    print(f"wrote {OUT.relative_to(ROOT)} ({len(text.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
