# Regression fixtures for production bugs

One row per bug that reached production data. Each fixture is small, fails on the code from before
its fix and passes now. `test_catalogue.py` checks that every fixture named here still exists, so a
renamed or deleted fixture is caught; dbt fixtures run with `make dbt` (`dbt build` runs every unit
test) and the Python ones with `make check`.

"Old behaviour" was checked by restoring the file(s) from the fix commit's parent, running the
fixture and restoring the fix (30 Nov 2026). Where the fix added a column or model the old code
does not have, the fixture fails by contract (no such column) instead of on a value; those rows say so.

| Bug | Fix | Fixture | On the old code |
|---|---|---|---|
| Capture-id collision: vehicle polls 0 and 1 of a minute share a capture id, poll 1 replaced poll 0, so the minute read as missing (capture completeness 37-59%) | `09e0dec` curate, `222320c` dbt | `tests/unit/test_curate_meta.py::test_polls_that_share_a_capture_id_are_both_kept`, `tests/unit/test_curate_meta.py::test_backfill_restores_a_poll_zero_row_the_live_curation_lost`, `dbt:manifest_deliveries_keep_every_poll_and_one_row_per_capture_id` | one capture row is lost; the dbt fixture errors (the old staging has no `n_polls`) |
| Countdown numerator and denominator in different buckets (coverage above 100% in a window or day) | `4825cc5`, `ee94ef7` dbt | `dbt:countdown_accuracy_window_coverage_is_placed_by_the_scheduled_hour`, `dbt:countdown_accuracy_daily_coverage_is_placed_by_the_scheduled_service_date_and_hour`, `dbt:prediction_accuracy_daily_coverage_is_placed_by_the_scheduled_hour_and_label`, `dbt:accuracy_window_coverage_is_placed_by_the_scheduled_hour` | assertion fails (numerator in the hour of the prediction, denominator in the scheduled hour) |
| Reused trip ids: a vehicle reusing a trip id merged two runs into one trip (arrivals and headways) | `6ec43bb` arrivals, `c71c50d` headways | `dbt:vehicle_stop_events_reused_trip_id_starts_a_new_segment`, `dbt:reconstructed_arrivals_reused_trip_id_makes_a_second_segment`, `dbt:regression_headway_per_trip_stop_when_a_trip_id_is_reused` | the headway fixture fails on values (two headways for one trip stop); the two arrival fixtures error (the old models have no `segment`) |
| Median above p95: the trip-time median was unrounded beside a rounded p95 | `c71c50d` dbt | `dbt:regression_trip_time_median_is_rounded_like_its_p95` (also the quantile-order check in `data_invariants_*`, and the gate's `metric_bounds`, `tests/unit/test_release_gate.py::test_metric_bounds`) | assertion fails (600.04 against 600.0) |
| Shuttle-stretch hour granularity: `no_arrivals_in_shuttle_stretch` judged whole alert hours, flagging arrivals before the shuttle began or at the stretch's edge | `726315c` dbt | `dbt:alert_interior_spans_rules` | errors (the old project has no `int_alert_interior_spans`); the rule is only the interior span with settle margins |
| Capture SLO window edge: the manifest comparison counted minutes after the SLO's end of measurement, and days the lookback window cuts | `f4fcdc3`, `8a905a0` dbt | `tests/simulations/test_feed_down.py::test_capture_slo_test_stops_at_the_end_of_the_measurement`, `tests/simulations/test_feed_down.py::test_a_day_the_window_cuts_is_not_compared_with_its_history` (its companion `test_a_closed_day_inside_the_window_is_still_compared` guards the other side: a complete day is still compared) | the singular test fails on a correct pipeline |
| Empty facts partitions: a closed day with no rows was recomputed on every run; a derived table empty while its input was not was persisted | `8274fbc`, `5895f4a` | `tests/unit/test_facts_state.py::test_a_closed_day_without_rows_is_persisted_empty_and_not_computed_again`, `tests/unit/test_facts_state.py::test_a_derived_table_that_is_empty_while_its_input_is_not_is_not_persisted` | assertion fails |
| Timezone-rendered timestamps: DuckDB rendered timestamptz in the host's zone, so fixtures differed between a laptop and CI | `3707ee5` | `tests/unit/test_web_fixtures.py::test_fixtures_do_not_depend_on_the_host_timezone` | fails under a non-UTC host zone |

A new production bug gets a row here and a fixture in the same commit as its fix.
