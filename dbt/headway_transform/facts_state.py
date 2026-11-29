"""Closed-day facts (ADR-024): the heavy facts of a service day are computed once and persisted.

``int_vehicle_stop_events``, ``fct_reconstructed_arrivals``, ``fct_headways`` and
``fct_stop_predictions`` dominate the transform and never change once their service day has
closed. Each closed, fully covered day of each is written once, as immutable Parquet, with the
history pattern (conditional put, never rewritten)::

    s3://<raw>/state/facts/<table>/metric_version=<N>/service_date=YYYY-MM-DD/part.parquet

Every run plans first, table by table: the window's service days that do NOT have a table's
partition at its current version (open days and closed days not yet persisted, for instance after
a missed run or a version bump of that table only) are ``compute`` days of the table and are built
from raw data; the others are ``persisted`` days and are read from state. dbt unions the
two (``fact_union``), so the window aggregates equal a full rebuild. After the build the closed
compute days are persisted. Nothing here decides which days are
closed except ``history.is_closed``, so a day is persisted by the first run after it closes and
by every later run until it is.
"""

import logging
import os
import tempfile
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from headway_transform import duckdb_limits, history, publish

logger = logging.getLogger()

PREFIX = "state/facts"
# table -> metric version. Bump a version when the definition of the table (or of anything it
# reads) changes: the new version is written next to the old one and `rebuild_facts` backfills it.
# Version 3 of fct_reconstructed_arrivals: bracketed arrivals are corrected for the dwell the polls
# straddled (reconstruction_dwell). fct_headways reads those arrivals, so it moves to 3 with it, and
# one `rebuild_facts` call with metric_version 3 backfills both (a call writes the tables at its
# version). Version 2 of fct_reconstructed_arrivals was never used.
FACT_VERSIONS: dict[str, int] = {
    "int_vehicle_stop_events": 1,
    "fct_reconstructed_arrivals": 3,
    "fct_headways": 3,
    "fct_stop_predictions": 1,
}


def key_for(table: str, version: int, day: date) -> str:
    return f"{PREFIX}/{table}/metric_version={version}/service_date={day.isoformat()}/part.parquet"


def enabled() -> bool:
    """Release 2 only (the models are r2); HEADWAY_INCREMENTAL_FACTS=false is the kill switch."""
    return (
        publish.r2_enabled()
        and os.environ.get("HEADWAY_INCREMENTAL_FACTS", "true").lower() != "false"
    )


def window_days(now: datetime, lookback_days: int) -> list[date]:
    """Every service date the lookback window can hold, oldest first (one past today for safety)."""
    today = now.date()
    return [today - timedelta(days=i) for i in range(lookback_days, -2, -1)]


def _persisted_dates(s3: Any, bucket: str, table: str, version: int) -> set[date]:
    prefix = f"{PREFIX}/{table}/metric_version={version}/"
    found: set[date] = set()
    token: str | None = None
    while True:
        kwargs: dict[str, Any] = {"Bucket": bucket, "Prefix": prefix}
        if token:
            kwargs["ContinuationToken"] = token
        page = s3.list_objects_v2(**kwargs)
        for obj in page.get("Contents", []):
            rest = obj["Key"][len(prefix) :]
            head, _, tail = rest.partition("/")
            if head.startswith("service_date=") and tail == "part.parquet":
                found.add(date.fromisoformat(head.removeprefix("service_date=")))
        if not page.get("IsTruncated"):
            return found
        token = page["NextContinuationToken"]


@dataclass
class TablePlan:
    compute: list[date] = field(default_factory=list)
    persisted: list[date] = field(default_factory=list)


@dataclass
class Plan:
    """Per table: which days are computed and which are read from state.

    The tables are planned one by one: after a version bump only the bumped tables are missing
    their partitions, and the others keep loading theirs instead of being built again.
    """

    tables: dict[str, TablePlan] = field(default_factory=dict)

    @property
    def compute(self) -> list[date]:
        """Days at least one table builds."""
        return sorted({d for t in self.tables.values() for d in t.compute})

    @property
    def persisted(self) -> list[date]:
        """Days every table loads."""
        every = [set(t.persisted) for t in self.tables.values()]
        return sorted(set.intersection(*every) - set(self.compute)) if every else []

    @property
    def skip(self) -> dict[str, list[date]]:
        """The days each table loaded: writing them again is pointless."""
        return {name: t.persisted for name, t in self.tables.items()}

    def variables(self, root: str) -> dict[str, Any]:
        """The dbt vars of this plan (see macros/facts.sql)."""
        return {
            "facts_plan": {
                name: {
                    "compute": [d.isoformat() for d in t.compute],
                    "persisted": [d.isoformat() for d in t.persisted],
                }
                for name, t in self.tables.items()
            },
            "facts_root": root,
            "fact_versions": dict(FACT_VERSIONS),
        }

    def summary(self) -> dict[str, Any]:
        return {
            "facts_computed_days": [d.isoformat() for d in self.compute],
            "facts_loaded_days": [d.isoformat() for d in self.persisted],
            "facts_computed_by_table": {
                n: [d.isoformat() for d in t.compute] for n, t in self.tables.items() if t.compute
            },
        }


def plan(
    s3: Any,
    bucket: str,
    now: datetime,
    lookback_days: int,
    tables: Mapping[str, int] | None = None,
) -> Plan:
    """Split the window per table: a day with the table persisted is loaded, any other computed."""
    versions = dict(tables or FACT_VERSIONS)
    window = window_days(now, lookback_days)
    result = Plan()
    for table, version in versions.items():
        present = _persisted_dates(s3, bucket, table, version)
        result.tables[table] = TablePlan(
            compute=[d for d in window if d not in present],
            persisted=[d for d in window if d in present],
        )
    logger.info(
        "facts plan: compute %s, load every table from state %s",
        {n: [d.isoformat() for d in t.compute] for n, t in result.tables.items() if t.compute},
        [d.isoformat() for d in result.persisted],
    )
    return result


# The tables a fact is built from (the others of FACT_VERSIONS are read from the database).
DEPENDS_ON: dict[str, tuple[str, ...]] = {
    "fct_reconstructed_arrivals": ("int_vehicle_stop_events",),
    "fct_headways": ("fct_reconstructed_arrivals",),
}
# Facts built from the realtime staging tables; the rest read other facts and the schedule.
FROM_REALTIME = ("int_vehicle_stop_events", "fct_stop_predictions")


def is_persisted(s3: Any, bucket: str, day: date, version: int) -> bool:
    """True when every table at `version` already has the day (a re-run of a backfill skips it)."""
    return all(
        day in _persisted_dates(s3, bucket, t, v) for t, v in FACT_VERSIONS.items() if v == version
    )


def plan_day(s3: Any, bucket: str, day: date, version: int) -> tuple[Plan, list[str], bool]:
    """One service day of a backfill at `version`: (plan, dbt selectors, needs realtime staging).

    The tables at `version` are computed. A table they read is loaded from state when it is
    persisted for the day and computed (from the realtime data) when it is not. Tables nothing
    asks for are neither built nor read.
    """
    targets = [t for t, v in FACT_VERSIONS.items() if v == version]
    needed: list[str] = []
    todo = list(targets)
    while todo:
        table = todo.pop()
        if table not in needed:
            needed.append(table)
            todo.extend(DEPENDS_ON.get(table, ()))
    result = Plan(tables={t: TablePlan() for t in FACT_VERSIONS})
    for table in needed:
        if table not in targets and day in _persisted_dates(
            s3, bucket, table, FACT_VERSIONS[table]
        ):
            result.tables[table].persisted.append(day)
        else:
            result.tables[table].compute.append(day)
    realtime = any(day in result.tables[t].compute for t in FROM_REALTIME)
    return result, [f"+{t}" for t in targets], realtime


@dataclass
class FactsResult:
    written: dict[str, list[str]] = field(default_factory=dict)  # table -> service dates
    existing: int = 0  # objects found already in place and left alone

    @property
    def n_written(self) -> int:
        return sum(len(v) for v in self.written.values())


def write_closed_days(
    s3: Any,
    bucket: str,
    db_path: str,
    now: datetime,
    *,
    timezone: str,
    lookback_days: int | None,
    skip: Collection[date] | Mapping[str, Collection[date]] = (),
    days: Iterable[date] | None = None,
    tables: Mapping[str, int] | None = None,
) -> FactsResult:
    """Write each closed, fully covered service day that is not persisted yet.

    `skip` holds the days this run loaded from state, for every table or per table (they are not
    written again); `days`
    limits the dates (a backfill); `tables` maps table to version (default: FACT_VERSIONS).
    Existing objects are never replaced, so two runs racing for a day write it once.
    """
    wanted = None if days is None else set(days)
    result = FactsResult()
    con = duckdb_limits.connect(db_path, read_only=True)
    try:
        con.execute("set TimeZone = 'UTC'")
        present = {
            r[0]
            for r in con.execute(
                "select table_name from information_schema.tables where table_schema = 'main'"
            ).fetchall()
        }
        for table, version in (tables or FACT_VERSIONS).items():
            if table not in present:
                logger.warning("facts: %s was not built, skipped", table)
                continue
            skipped = set(skip.get(table, ()) if isinstance(skip, Mapping) else skip)
            # Every day of the window, not only the days that have rows: a closed day can have
            # none in a fact (an outage day has no headways), and without a partition it would be
            # computed again by every run. An empty partition keeps the schema and says "done".
            dates = (
                window_days(now, lookback_days)
                if lookback_days is not None
                else [
                    r[0]
                    for r in con.execute(
                        f"select distinct service_date from main.{table} order by 1"  # noqa: S608
                    ).fetchall()
                ]
            )
            for day in dates:
                if day in skipped or (wanted is not None and day not in wanted):
                    continue
                if not (
                    history.is_closed(day, now, timezone)
                    and history.is_covered(day, now, lookback_days)
                ):
                    continue
                key = key_for(table, version, day)
                if history._exists(s3, bucket, key):  # noqa: SLF001
                    result.existing += 1
                    continue
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "part.parquet"
                    con.execute(
                        f"copy (select * from main.{table} where service_date = ?) "  # noqa: S608
                        f"to '{path}' (format parquet)",
                        [day],
                    )
                    created = history._put_once(s3, bucket, key, path)  # noqa: SLF001
                if created:
                    result.written.setdefault(table, []).append(day.isoformat())
                else:
                    result.existing += 1
    finally:
        con.close()
    logger.info(
        "facts: wrote %d day-tables %s, %d already present",
        result.n_written,
        {t: v for t, v in result.written.items()},
        result.existing,
    )
    return result


def check_day(db_path: str, day: date, tables: Mapping[str, int]) -> None:
    """Refuse to persist a table that is empty for the day while the table it is built from is
    not: that is a build whose inputs were missing, and a partition is never rewritten."""
    con = duckdb_limits.connect(db_path, read_only=True)
    try:
        built = {
            r[0]
            for r in con.execute(
                "select table_name from information_schema.tables where table_schema = 'main'"
            ).fetchall()
        }

        def rows(table: str) -> int:
            if table not in built:
                return 0
            where = "service_date = ?" + (
                " and exclusion_reason is null" if table == "int_vehicle_stop_events" else ""
            )
            found = con.execute(
                f"select count(*) from main.{table} where {where}",  # noqa: S608
                [day],
            ).fetchone()
            return int(found[0]) if found else 0

        for table in tables:
            for source in DEPENDS_ON.get(table, ()):
                if rows(table) == 0 and rows(source) > 0:
                    raise ValueError(
                        f"{table} has no rows for {day} but {source} has {rows(source)}: "
                        "its inputs were not built, nothing is persisted"
                    )
    finally:
        con.close()


def validate_rebuild(event: Mapping[str, Any]) -> tuple[date, date, int]:
    """Check a ``rebuild_facts`` payload and return (from, to, metric_version)."""
    try:
        first = date.fromisoformat(str(event["from"]))
        last = date.fromisoformat(str(event["to"]))
        version = int(event["metric_version"])
    except (KeyError, ValueError) as exc:
        raise ValueError(
            'rebuild_facts needs {"from": "YYYY-MM-DD", "to": "YYYY-MM-DD", "metric_version": N}'
        ) from exc
    if last < first:
        raise ValueError("rebuild_facts: 'to' is before 'from'")
    if (last - first).days + 1 > history.MAX_REBUILD_DAYS:
        raise ValueError(f"rebuild_facts covers at most {history.MAX_REBUILD_DAYS} days per call")
    if version not in FACT_VERSIONS.values():
        raise ValueError(
            f"metric_version {version} matches no table; the code builds {FACT_VERSIONS}. "
            "Bump the constant in facts_state.py to change a definition."
        )
    return first, last, version


def versions_for(version: int) -> dict[str, int]:
    """Tables currently at `version` (a backfill writes only those)."""
    return {t: v for t, v in FACT_VERSIONS.items() if v == version}
