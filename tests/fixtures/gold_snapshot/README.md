# Frozen real-gold snapshot

The gold tables the public API serves (`headway_api.queries.API_TABLES`), exported by the pipeline
from a read-only copy of production data and frozen here (manifest `exported_at` 2026-11-27T04:22:48Z;
tables of Releases 2, 3 and 4, built locally over the copy, so it has the R4 tables that production,
with Release 4 off, does not publish). `scripts/export_gold_snapshot.py` writes it; `scripts/build_web_fixtures.py`
turns it into the answers the site is built and browser-tested against (`web/test/fixtures/real`).

**Licence and what is committed.** Only **derived gold**: aggregates the pipeline already publishes
in its public bucket (`agg_*` tables and the manifest). No raw capture, no GTFS-realtime payload, no
curated row, no LAMP row. The MassDOT Developers License Agreement grants the right to "use,
reproduce, and redistribute the Data" on the conditions of its section 4.1 (MassDOT acknowledged as
the provider, the data not misrepresented, no ownership claimed, no MassDOT or MBTA logos); see
[VALIDATION](../../../docs/VALIDATION.md#source-and-licence). **Data provided by the Massachusetts
Department of Transportation (MassDOT) and the MBTA. This project is not affiliated with MassDOT
or the MBTA.** `tests/unit/test_gold_snapshot.py` fails if anything but derived gold is added.

Refreshing it changes every file under `web/test/fixtures/real` and the values some site tests
assert; do it deliberately (`npm run fixtures`, then fix the tests) and record the new export time here.
