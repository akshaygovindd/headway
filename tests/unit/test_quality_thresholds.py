"""feed_gap_min thresholds sit where the measurements put them (docs/DATA_QUALITY.md)."""

import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "dbt" / "headway" / "seeds" / "quality_thresholds.csv"
NORMAL_MAX_GAP_MIN = 1  # measured: 27 h of healthy capture, and 0 failing hours in production
OUTAGE_MISSED_RUNS = 3  # int_hour_flags: an hour with this many missed runs is a data outage


def _thresholds() -> dict[str, dict[str, str]]:
    with SEED.open() as f:
        return {r["check_name"]: r for r in csv.DictReader(f)}


def test_a_normal_gap_never_warns_and_the_warning_is_well_above_it() -> None:
    row = _thresholds()["feed_gap_min"]
    assert row["direction"] == "above"
    warn, fail = float(row["warn"]), float(row["fail"])
    assert NORMAL_MAX_GAP_MIN < warn < fail
    assert warn >= 5 * NORMAL_MAX_GAP_MIN  # five times the measured normal maximum
    assert (warn, fail) == (5.0, 10.0)  # the documented values: change them with a new measurement


def test_the_gap_check_is_not_stricter_than_the_outage_rule() -> None:
    """A gap that fails the check is at least as long as the missed runs that make an outage hour."""
    row = _thresholds()["feed_gap_min"]
    assert float(row["warn"]) >= OUTAGE_MISSED_RUNS
