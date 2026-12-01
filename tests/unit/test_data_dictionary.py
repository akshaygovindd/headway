"""docs/DATA_DICTIONARY.md is generated from the project, is current and names every published table."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("bdd", ROOT / "scripts/build_data_dictionary.py")
assert spec and spec.loader
bdd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bdd)


@pytest.fixture(scope="module")
def built() -> str:
    return str(bdd.build())


def test_the_committed_dictionary_is_what_the_generator_writes(built: str) -> None:
    assert (ROOT / "docs/DATA_DICTIONARY.md").read_text() == built, "run `make data-dictionary`"


def test_every_published_table_has_a_section_with_grain_key_and_columns(built: str) -> None:
    mods = bdd.models()
    for table in bdd.published():
        assert f"\n### {table}\n" in built, table
        section = built.split(f"\n### {table}\n", 1)[1].split("\n### ", 1)[0]
        assert "- **Grain:**" in section and "- **Key:**" in section, table
        assert mods[table]["key"], f"{table} has no unique_grain test: its key is undeclared"
        assert "| Column | Type | Description |" in section, table


def test_every_published_column_has_a_real_type_and_a_description() -> None:
    mods, types = bdd.models(), bdd.json.loads(bdd.TYPES.read_text())
    missing = []
    for table in bdd.published():
        if table not in types:
            continue  # an optional table the snapshot does not hold (the backtest)
        described = {c["name"] for c in mods[table]["columns"] if c.get("description")}
        missing += [f"{table}.{c}" for c in types[table] if c not in described]
    assert not missing, f"columns of a published table without a dbt description: {missing[:12]}"


def test_the_published_tables_are_the_gold_tables_of_the_transform() -> None:
    from headway_transform import publish

    expected = set(publish.GOLD_TABLES) | set(publish.R2_GOLD_TABLES)
    expected |= set(publish.R3_GOLD_TABLES) | set(publish.R3_OPTIONAL_TABLES)
    expected |= set(publish.R4_GOLD_TABLES)
    assert set(bdd.published()) == expected


def test_the_conventions_say_the_service_day_cutoff_of_the_project(built: str) -> None:
    cutoff = bdd.load_yaml(bdd.DBT / "dbt_project.yml")["vars"]["service_day_cutoff_hour"]
    assert f"**{cutoff:02d}:00 to {cutoff:02d}:00 local**" in built
    assert "America/New_York" in built


def test_the_curated_contracts_list_every_schema(built: str) -> None:
    from headway.curate import schemas

    for table in (*schemas.REALTIME_SCHEMAS, *schemas.META_SCHEMAS, *schemas.STATIC_SCHEMAS):
        assert f"#### {table}\n" in built, table
