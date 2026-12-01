# ruff: noqa: E501  (the table of pinned numbers is one row per line)
"""docs/METRIC_CONTRACTS.md has a contract for every published metric, and it says what the code does."""

import re
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from headway_mcp import config
from headway_mcp.catalog import HISTORY_VERSIONS, METRICS

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "dbt"))
from headway_transform import facts_state, history, publish  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "METRIC_CONTRACTS.md"
DBT = ROOT / "dbt" / "headway"
LABELS = (
    "Covers", "Tables", "Formula", "SQL", "Grain", "Population", "Exclusions", "Coverage rule",
    "Window", "Version", "Limitations",
)  # fmt: skip
# Metrics the API publishes that are not in the analyst catalog (/v1/metrics), by the id the
# contracts use: the Marey arrivals, incidents, the forecast, the SLOs.
OTHER_API_METRICS = {"marey", "incidents", "forecast", "slo"}


def contracts() -> dict[str, dict[str, str]]:
    body = DOC.read_text().split("\n## Contracts\n", 1)[1]
    out: dict[str, dict[str, str]] = {}
    for part in re.split(r"^### ", body, flags=re.M)[1:]:
        title, _, rest = part.partition("\n")
        fields: dict[str, str] = {}
        for label, value in re.findall(r"^- \*\*([^:*]+):\*\* (.*)$", rest, re.M):
            fields[label] = value
        out[title.strip()] = fields
    return out


def site_keys() -> set[str]:
    text = (ROOT / "web/src/lib/definitions.ts").read_text()
    block = text.split("export const DEFINITIONS", 1)[1].split("\n};", 1)[0]
    return set(re.findall(r"^  ([a-z_]+): \{", block, re.M)) - {"generic"}


def site_tables() -> dict[str, str]:
    text = (ROOT / "web/src/lib/definitions.ts").read_text()
    block = text.split("export const DEFINITIONS", 1)[1].split("\n};", 1)[0]
    found = dict(re.findall(r"^  ([a-z_]+): \{.*?table: \"([a-z_]+)\"", block, re.M | re.S))
    found.pop("generic", None)
    return found


def backticked(value: str) -> list[str]:
    return re.findall(r"`([^`]+)`", value)


def covering(metric: str) -> dict[str, str]:
    found = [c for c in contracts().values() if metric in backticked(c["Covers"])]
    assert len(found) == 1, f"{metric}: {len(found)} contracts cover it"
    return found[0]


def test_every_contract_has_every_field() -> None:
    assert len(contracts()) >= 17
    for title, fields in contracts().items():
        missing = [label for label in LABELS if not fields.get(label)]
        assert not missing, f"{title}: missing {missing}"


def test_every_metric_the_api_lists_and_the_site_defines_has_exactly_one_contract() -> None:
    wanted = set(METRICS) | site_keys() | OTHER_API_METRICS
    for metric in sorted(wanted):
        covering(metric)
    covered = {m for c in contracts().values() for m in backticked(c["Covers"])}
    assert covered <= wanted, f"a contract covers a metric nothing publishes: {covered - wanted}"


def test_the_tables_of_a_metric_are_in_its_contract() -> None:
    for name, metric in METRICS.items():
        tables = set(backticked(covering(name)["Tables"]))
        for source in (metric.window, metric.daily, metric.hourly):
            if source:
                assert source.table in tables, f"{name}: {source.table} is not in its contract"
    for key, table in site_tables().items():
        assert table in backticked(covering(key)["Tables"]), f"site {key}: {table}"


def test_every_table_named_is_a_published_table_and_every_sql_link_exists() -> None:
    published = set(publish.GOLD_TABLES + publish.R2_GOLD_TABLES + publish.R3_GOLD_TABLES)
    published |= set(publish.R3_OPTIONAL_TABLES) | set(publish.R4_GOLD_TABLES)
    for title, fields in contracts().items():
        for table in backticked(fields["Tables"]):
            assert table in published, f"{title}: {table} is not published"
        links = re.findall(r"\]\(\.\./([^)]+)\)", fields["SQL"])
        assert links, f"{title}: no SQL link"
        for link in links:
            assert (ROOT / link).is_file(), f"{title}: {link} does not exist"


def test_the_version_of_every_contract_is_the_version_in_the_code() -> None:
    for title, fields in contracts().items():
        version = fields["Version"]
        for family, n in re.findall(r"history family `([a-z_]+)` v(\d+)", version):
            assert history.METRIC_VERSIONS[family] == int(n), f"{title}: {family} is v{n}"
        for fact, n in re.findall(r"facts `([a-z_]+)` v(\d+)", version):
            assert facts_state.FACT_VERSIONS[fact] == int(n), f"{title}: {fact} is v{n}"
        # a table with a history copy must name its family at its version
        for table in backticked(fields["Tables"]):
            if table in history.HISTORY_TABLES:
                family = history.HISTORY_TABLES[table]
                assert f"history family `{family}` v{history.METRIC_VERSIONS[family]}" in version, (
                    f"{title}: {table} is history family {family} "
                    f"v{history.METRIC_VERSIONS[family]}, the contract says: {version[:90]}"
                )


def test_the_analyst_reads_history_at_the_version_the_transform_writes() -> None:
    """It read v2 for weeks after the families moved to v4: old definition, none of the new days."""
    for family, n in HISTORY_VERSIONS.items():
        assert history.METRIC_VERSIONS[family] == n, family
    for metric in METRICS.values():
        for source in (metric.daily, metric.hourly):
            if source and source.history_family:
                assert source.history_family in HISTORY_VERSIONS
                assert source.table in history.HISTORY_TABLES
                assert history.HISTORY_TABLES[source.table] == source.history_family


def test_the_shared_coverage_rule_is_the_one_in_the_code() -> None:
    text = DOC.read_text()
    assert config.MIN_COVERAGE_PCT == 50.0 and "coverage under 50 % is withheld" in text
    assert config.MIN_BUDGET_TRIPS == 20 and "under 20 trips" in text
    for title, fields in contracts().items():
        rule = fields["Coverage rule"]
        assert (
            "50 %" in rule or "not applicable" in rule.lower() or "this is the coverage" in rule
        ), title


def sql(path: str) -> str:
    return (DBT / "models" / path).read_text()


@pytest.mark.parametrize(
    ("file", "pattern", "contract", "phrase"),
    [
        ("marts/agg_actual_deviation_hourly.sql", r"between -60 and 300", "Actual schedule deviation", "-60 to +300 s"),
        ("marts/fct_headways.sql", r"< 0\.5 then 'bunched'", "Headway adherence", "ratio < 0.5"),
        ("marts/fct_headways.sql", r"> 1\.5 then 'gap'", "Headway adherence", "ratio > 1.5"),
        ("marts/fct_headways.sql", r"> 10800 or scheduled_headway_s > 7200", "Headway adherence", "over 3 h actual or 2 h scheduled"),
        ("intermediate/int_prediction_picks.sql", r"horizon_s between 0 and 1800", "Predicted schedule deviation", "0 to 1800 s"),
        ("marts/fct_stop_predictions.sql", r"> 3600 as is_implausible_deviation", "Predicted schedule deviation", "over 3600 s"),
        ("marts/agg_headway_segment_window.sql", r">= 80 then 'even'", "Segment health", "80 or more"),
        ("marts/agg_headway_segment_window.sql", r">= 60 then 'some_bunching'", "Segment health", "60 or more"),
        ("marts/agg_trip_time_budget.sql", r"travel_s <= 10800", "Trip-time budget", "over 3 hours"),
        ("marts/agg_slow_segments.sql", r"min_trips', 15\)", "Slow segments", "n_trips >= 15"),
        ("marts/agg_slow_segments.sql", r"min_excess_pct', 20\)", "Slow segments", "at least 20 %"),
        ("marts/agg_slow_segments.sql", r"min_excess_s', 30\)", "Slow segments", "and 30 s above normal"),
        ("marts/agg_slow_segments.sql", r"min_share_pct', 60\)", "Slow segments", "at least 60 %"),
        ("marts/agg_slow_segments.sql", r"moderate_s', 60\)", "Slow segments", "minor under 60 s"),
        ("marts/agg_slow_segments.sql", r"severe_s', 120\)", "Slow segments", "to 120 s"),
        ("marts/agg_slow_segments.sql", r"between 10 and 3600", "Slow segments", "10 s to 1 hour"),
        ("intermediate/int_observation_window.sql", r"capture_minute\) >= 55", "Predicted schedule deviation", "55 capture minutes"),
    ],
)  # fmt: skip
def test_the_numbers_in_a_contract_are_the_numbers_in_the_sql(
    file: str, pattern: str, contract: str, phrase: str
) -> None:
    assert re.search(pattern, sql(file)), f"{file} no longer has {pattern!r}"
    text = DOC.read_text()
    section = " ".join(contracts()[contract].values()) if contract in contracts() else ""
    assert phrase in section or phrase in text, f"{contract}: the contract does not say {phrase!r}"


def test_the_incident_and_gate_and_slo_numbers_are_the_projects() -> None:
    project: dict[str, Any] = yaml.safe_load((DBT / "dbt_project.yml").read_text())["vars"]
    inc = project["incidents"]
    text = " ".join(contracts()["Incidents"].values())
    for needle in (
        f"at least {inc['deviation_over_baseline_s']} s above", f"at least {inc['gap_share_pct']} %",
        f"at least {inc['skipped_share_pct']} %", f"{inc['min_hours']} or more consecutive",
        f"{inc['min_baseline_days']} earlier service days",
    ):  # fmt: skip
        assert needle in text, needle
    gate = project["forecast_gate"]
    forecast = " ".join(contracts()["Forecast"].values())
    assert f"at least {gate['min_days']} service days" in forecast
    assert f"arrival coverage of {gate['min_coverage_pct']} % or more" in forecast
    assert f"at least {gate['min_weekend_days']} of them Saturdays or Sundays" in forecast
    seeds = {
        r.split(",")[0]: r.split(",")
        for r in (DBT / "seeds/slo_targets.csv").read_text().splitlines()[1:]
    }
    slo = " ".join(contracts()["Service level objectives"].values())
    assert f"target {seeds['capture_completeness'][1]} %" in slo
    assert f"{seeds['gold_freshness'][2]} minutes old, {seeds['gold_freshness'][1]} %" in slo
    assert (
        f"transform success (hourly slots with a successful scheduled run, {seeds['transform_success'][1]} %"
        in slo
    )
    assert f"trip stops with a high or medium arrival, {seeds['arrival_coverage'][1]} %" in slo


def test_a_contract_names_the_data_outage_rule_and_the_label_of_a_non_measurement() -> None:
    text = DOC.read_text()
    assert "`missed_runs` of 3 or more" in text and "fewer than 55 capture minutes" in text
    assert (
        "A Headway approximation, not an official MBTA measure" in text or "approximations" in text
    )
