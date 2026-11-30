"""Freeze a small real gold export as the committed snapshot the web fixtures are generated from.

Keeps the tables the public API serves (``headway_api.queries.API_TABLES``) of an export (a
``gold/`` folder with ``manifest.json``: a transform run's output, ``make demo-r2``, or a build of a
read-only copy of the curated data) under ``tests/fixtures/gold_snapshot/gold``. Public data, so
nothing is selected or anonymised. Rebuild the web fixtures afterwards: ``npm run fixtures``.

    uv run python scripts/export_gold_snapshot.py .local/prod_gold

An export written before the provenance fields (Release 2 and earlier) lacks ``data_as_of`` and
``metric_versions``; both are derived from the snapshot's own data and code, never invented:
``data_as_of`` is the newest ``scheduled_at`` of ``agg_pipeline_health`` (the newest captured
minute) and ``metric_versions`` is ``history.table_versions()`` for the kept tables. ``run_id`` and
``git_sha`` are unknown for such an export and stay null (the web's synthetic fixtures cover the
populated case). ``--enrich`` applies this to the committed snapshot in place.
"""

import json
import shutil
import sys
from pathlib import Path

import duckdb

from headway_api import queries

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dbt"))
from headway_transform import history  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "tests" / "fixtures" / "gold_snapshot" / "gold"


def export(src: Path, dest: Path = DEST) -> list[str]:
    manifest = json.loads((src / "manifest.json").read_text())
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    kept: list[str] = []
    for table in sorted(queries.API_TABLES):
        path = src / f"{table}.parquet"
        if not path.exists():
            continue
        duckdb.execute(
            f"copy (select * from read_parquet('{path}')) to '{dest / path.name}' "  # noqa: S608
            "(format parquet, compression zstd)"
        )
        kept.append(table)
    manifest["row_counts"] = {t: manifest["row_counts"][t] for t in kept}
    manifest["column_types"] = {t: manifest["column_types"][t] for t in kept}
    _write(dest, _with_provenance(dest, manifest))
    return kept


def _write(dest: Path, manifest: dict[str, object]) -> None:
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")


def _with_provenance(dest: Path, manifest: dict[str, object]) -> dict[str, object]:
    """Fill data_as_of and metric_versions when the export predates them (see the module doc)."""
    out = {"run_id": None, "git_sha": None, **manifest}
    kept = set(manifest["row_counts"])  # type: ignore[call-overload]
    if out.get("data_as_of") is None and "agg_pipeline_health" in kept:
        newest = duckdb.execute(
            "select strftime(max(scheduled_at) at time zone 'UTC', '%Y-%m-%dT%H:%M:00Z') "
            f"from read_parquet('{dest / 'agg_pipeline_health.parquet'}')"  # noqa: S608
        ).fetchone()
        out["data_as_of"] = newest[0] if newest else None
    if out.get("metric_versions") is None:
        versions = history.table_versions()
        out["metric_versions"] = {t: versions[t] for t in sorted(kept) if t in versions}
    return out


if __name__ == "__main__":
    if sys.argv[1:] == ["--enrich"]:
        current = json.loads((DEST / "manifest.json").read_text())
        _write(DEST, _with_provenance(DEST, current))
        print(f"provenance fields set in {DEST / 'manifest.json'}")
        raise SystemExit(0)
    tables = export(Path(sys.argv[1]))
    print(f"snapshot of {len(tables)} tables in {DEST}")
