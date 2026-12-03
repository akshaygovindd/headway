"""The one freshness rule (headway_mcp.freshness): every state and both boundaries."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from headway_mcp import freshness

ROOT = Path(__file__).resolve().parents[2]
RULE_JSON = ROOT / "web" / "src" / "data" / "freshness-rule.json"
CASES_JSON = ROOT / "web" / "src" / "data" / "freshness-cases.json"


@pytest.mark.parametrize(
    ("age", "status"),
    [(0, "fresh"), (90, "fresh"), (90.1, "delayed"), (180, "delayed"), (180.1, "stale"),
     (100000, "stale"), (None, "unavailable"), (-1, "unavailable")],
)  # fmt: skip
def test_freshness_status_boundaries(age: float | None, status: str) -> None:
    assert freshness.freshness_status(age) == status


def test_withheld_beats_age_but_not_unavailable() -> None:
    assert freshness.response_status(10, rows=3, withheld_rows=3) == "withheld"
    assert freshness.response_status(500, rows=3, withheld_rows=3) == "withheld"  # beats stale
    assert freshness.response_status(10, rows=3, withheld_rows=2) == "fresh"  # only some rows
    assert freshness.response_status(10, rows=0, withheld_rows=0) == "fresh"
    assert freshness.response_status(None, rows=3, withheld_rows=3) == "unavailable"


def test_age_minutes() -> None:
    now = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
    stamp = (now - timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert freshness.age_minutes(stamp, now) == 45.0
    for bad in (None, "", "not a date", "2026-11-29T11:00:00"):  # unreadable or no zone
        assert freshness.age_minutes(bad, now) is None


def test_precedence_is_the_documented_order() -> None:
    assert freshness.PRECEDENCE == ("unavailable", "withheld", "stale", "delayed", "fresh")


def test_the_web_files_are_generated_from_this_module() -> None:
    """web/src/data/freshness-rule.json (the site's thresholds) and freshness-cases.json (the
    ages the site's tests classify) are this module's output; regenerate with
    `uv run python scripts/export_freshness_rule.py`."""
    assert json.loads(RULE_JSON.read_text()) == freshness.rule()
    cases = json.loads(CASES_JSON.read_text())
    assert cases and all(freshness.freshness_status(c["age_minutes"]) == c["status"] for c in cases)


def test_a_response_about_the_export_is_not_fresh_without_rows_or_coverage() -> None:
    kw = {"needs_coverage": True}
    assert freshness.response_status(10, rows=100, mean_coverage=88.0, **kw) == "fresh"
    assert freshness.response_status(10, rows=0, mean_coverage=88.0, **kw) == "unavailable"
    assert freshness.response_status(10, rows=100, mean_coverage=None, **kw) == "withheld"
    assert freshness.response_status(500, rows=100, mean_coverage=88.0, **kw) == "stale"
