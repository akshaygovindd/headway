"""The one freshness rule: the thresholds and the status of a response.

The API computes `status` with it, and the site's stale label and banner use the same numbers:
`scripts/export_freshness_rule.py` writes them to web/src/data/freshness-rule.json (checked by
`npm run contracts:check`), so no threshold is written twice.

The age is the pipeline's: now minus the manifest's `exported_at`. `data_as_of` (the newest
captured minute behind the export) is cut half an hour before each run, so its age swings
between about 35 and 95 minutes by design; it is shown, never judged.
"""

from datetime import UTC, datetime
from typing import Any, Literal

Status = Literal["fresh", "delayed", "stale", "withheld", "unavailable"]

# The export is rebuilt hourly (at :20); the freshness SLO (docs/SLO.md) allows a gold 90 minutes
# old. Up to that is fresh; a missed run or two is delayed; over 3 hours is stale (the banner).
FRESH_MAX_MIN = 90
STALE_AFTER_MIN = 180
# Highest first: the first state that applies wins.
PRECEDENCE: tuple[Status, ...] = ("unavailable", "withheld", "stale", "delayed", "fresh")
BASIS = "exported_at"
BANNER_STATUSES: tuple[Status, ...] = ("stale", "unavailable")


def rule() -> dict[str, Any]:
    """The rule as published: in /v1/meta and in web/src/data/freshness-rule.json."""
    return {
        "basis": BASIS,
        "fresh_max_minutes": FRESH_MAX_MIN,
        "stale_after_minutes": STALE_AFTER_MIN,
        "precedence": list(PRECEDENCE),
        "banner_statuses": list(BANNER_STATUSES),
    }


def age_minutes(exported_at: object, now: datetime | None = None) -> float | None:
    """Minutes since the export, to a tenth; None when the manifest has no readable timestamp."""
    try:
        exported = datetime.fromisoformat(str(exported_at).replace("Z", "+00:00"))
    except ValueError:
        return None
    if exported.tzinfo is None:
        return None
    return round(((now or datetime.now(UTC)) - exported).total_seconds() / 60, 1)


def freshness_status(age: float | None) -> Status:
    """fresh (<= 90 min), delayed (<= 180), stale (over 180); unavailable when the age is unknown
    (or negative: a manifest from the future cannot be judged)."""
    if age is None or age < 0:
        return "unavailable"
    if age <= FRESH_MAX_MIN:
        return "fresh"
    if age <= STALE_AFTER_MIN:
        return "delayed"
    return "stale"


def response_status(
    age: float | None,
    rows: int = 0,
    withheld_rows: int = 0,
    *,
    needs_coverage: bool = False,
    mean_coverage: float | None = None,
) -> Status:
    """The status of one response. unavailable (age unknown) beats withheld (every row of the
    answer withheld by the coverage rule) beats the age states stale, delayed and fresh."""
    base = freshness_status(age)
    if base == "unavailable":
        return base
    if rows > 0 and withheld_rows >= rows:
        return "withheld"
    if needs_coverage:
        # an answer about the export itself: an export with no rows is unavailable, and one whose
        # coverage cannot be read is withheld, never "fresh" (a timestamp alone proves nothing)
        if rows == 0:
            return "unavailable"
        if mean_coverage is None:
            return "withheld"
    return base
