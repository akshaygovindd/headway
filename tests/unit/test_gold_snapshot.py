"""The committed gold snapshot is derived gold only: the public aggregates, nothing raw."""

import json
from pathlib import Path

import duckdb
import pytest

from headway_api import queries

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT / "tests/fixtures/gold_snapshot/gold"
README = ROOT / "tests/fixtures/gold_snapshot/README.md"
RAW_COLUMNS = {"payload", "content_hash", "s3_key", "capture_id", "raw", "body", "protobuf"}


def _tables() -> list[Path]:
    return sorted(GOLD.glob("*.parquet"))


def test_only_the_api_tables_and_the_manifest_are_committed() -> None:
    names = {p.name for p in GOLD.iterdir()}
    assert "manifest.json" in names
    for path in _tables():
        assert path.stem in queries.API_TABLES, path.name
    assert names == {p.name for p in _tables()} | {"manifest.json"}  # no other file


def test_every_table_is_a_published_aggregate_not_a_raw_or_curated_table() -> None:
    for path in _tables():
        assert path.stem.startswith("agg_"), path.name


def test_no_column_carries_a_raw_capture_identifier() -> None:
    con = duckdb.connect()
    for path in _tables():
        cols = {r[0].lower() for r in con.execute(f"describe select * from '{path}'").fetchall()}
        assert not cols & RAW_COLUMNS, (path.name, cols & RAW_COLUMNS)


def test_the_manifest_row_counts_are_the_files() -> None:
    manifest = json.loads((GOLD / "manifest.json").read_text())
    con = duckdb.connect()
    assert set(manifest["row_counts"]) == {p.stem for p in _tables()}
    for path in _tables():
        n = con.execute(f"select count(*) from '{path}'").fetchone()[0]  # type: ignore[index]
        assert n == manifest["row_counts"][path.stem], path.name


def test_the_readme_gives_the_licence_terms_and_the_date() -> None:
    text = README.read_text()
    manifest = json.loads((GOLD / "manifest.json").read_text())
    assert manifest["exported_at"] in text
    for needed in ("derived gold", "MassDOT", "not affiliated", "section 4.1"):
        assert needed in text, needed


@pytest.mark.parametrize("name", ["agg_line_reliability_window", "agg_pipeline_health"])
def test_the_snapshot_has_rows(name: str) -> None:
    con = duckdb.connect()
    assert con.execute(f"select count(*) from '{GOLD / (name + '.parquet')}'").fetchone()[0] > 0  # type: ignore[index]
