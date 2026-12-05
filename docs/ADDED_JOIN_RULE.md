# The strict ADDED join: rule v1 and its blind validation (frozen 4 Dec 2026, evening ET)

**Status: frozen.** This page, `scripts/added_join_validation.py` and its tests were committed **before any LAMP
file for 4 Dec or later was downloaded** (the local LAMP directory, `.local/validation/lamp`, holds service dates
22 Nov to 1 Dec only, the ten pilot days, at the time of the freeze). Any change to the rule below is a new rule version (`v2`), starts
the validation again from zero and is never applied to a line that already failed under `v1`.

What it is for: on a day the MBTA cancels a scheduled trip and runs a replacement under a new `ADDED-…` trip id,
Headway today sees a scheduled trip with no vehicle and an `ADDED` run it deliberately ignores (`added_trip`), so
the scheduled stops read as never observed. The rule pairs the two. Measured on 22 Nov to 1 Dec (the pilot,
[MEASUREMENTS](MEASUREMENTS.md#the-blue-midday-gap-1-3-dec-where-the-scheduled-trips-disappear-3-dec-2026)): 386 of
386 pairs agreed with LAMP (Blue 85, Orange 22, Red 279). The rule was chosen after looking at those ten days, so
**4 Dec onward is the only hold-out**.

## Where it ships

Dark. A separate table (`fct_added_trip_matches`, state only: not in public gold, not in the API, read by no
metric, no aggregate and no test of a metric) is written by the transform from the Sunday 6 Dec batch. It exists so
the matches of 4 Dec onward can be sampled. Promoting it into the reconstruction (a `match_basis = 'time'` label on
the arrivals, a facts and history version 6) happens only for a line that passes the validation below. A line
that is short of the bar stays out.

## The rule (`added-join-rule-v1`)

Scope: **Red, Orange and Blue**, every direction, every service date. Green and Mattapan are out of scope.

A scheduled trip `S` (one row of `int_scheduled_stop_times`, key `trip_instance_key`, line `L`, direction `d`,
service date `D`, scheduled start `t` in seconds after the service day's midnight) and an added trip `A` (a trip
id starting `ADDED-` in the trip updates of `D`) are a **match** when all four hold:

1. **Cancelled in the feed.** `S` has trip-update rows, and in the latest snapshot of every one of its stops
   the schedule relationship is `SKIPPED`. A trip with no rows is not cancelled, it is unseen.
2. **Never seen under its own id.** No vehicle position with `S`'s trip id exists on `D` (the service day runs
   to 03:00 the next morning), from any vehicle at any time.
3. **Exact start time.** `A` is on the same route `L` and the same `direction_id` as `S`, and its start time is
   exactly `t` (0 seconds apart; the start time is the trip update's `start_time`).
4. **One to one.** Exactly one trip `S` meets 1 to 3 for `A`, and exactly one trip `A` meets 1 to 3 for `S`.
   Where either side has two candidates, neither is matched (counted as ambiguous, never guessed).

Nothing else decides a match: not distance, not the stops the vehicle served, not the alert text, not the
arrival times. The match table carries, per match: service date, line, direction, `S`'s trip id and
`trip_instance_key`, `t`, `A`'s trip id, the rule version, and the number of candidates seen on each side.

## What "correct" means (decided by LAMP and a person, never by us)

A match `(S, A)` is **correct** when both hold for service date `D` in LAMP's subway on-time-performance file:

- (i) LAMP has **no record of `S`'s trip id** (no row with that `trip_id`), that is, `S` did not run under its own id;
- (ii) LAMP has **exactly one `ADDED-…` trip on the same line and direction whose `start_time` is within 120
  seconds of `t`**, and the reviewer, reading the evidence, agrees that `A` is the replacement of `S` (same
  direction, started at `t`, ran the route).

Anything else is **incorrect**: LAMP shows `S` ran, no partner or two partners, or the reviewer cannot tell.
**Unclear counts as incorrect.**

## The validation (blind, per line)

- **Window.** Service dates 4 to 11 Dec 2026 first. A LAMP day is used only once its file is complete
  (published after the day ends; the 1 Dec file appeared at 22:42 UTC the next day, so the 11 Dec file is
  expected about 12 Dec 22:42 UTC).
- **Sample.** At least **100 matches per line** (Red, Orange, Blue), drawn by `scripts/added_join_validation.py
  sample` with the frozen seed and a hash ranking of the match key, from the match table only. The sampling
  input may not contain any LAMP-derived or reviewer column (the script refuses). Orange and Blue produced 22 and
  85 matches in ten pilot days, so they may not reach 100 in 4 to 11 Dec: **sampling continues into later
  days, a line at a time, until each line has 100 reviewed matches.** Reviewed matches are kept; each new draw
  takes only matches not yet reviewed.
- **Blind.** The review sheet shows the match key and a blank verdict, never a machine verdict, LAMP label or
  running tally. `verdict` prints a line's rate only once that line has at least 100 reviewed matches (before
  that it prints the count and "pending"), so no one stops early on a good or bad run.
- **Bar.** A line **passes** when it has at least 100 reviewed matches and at least **98 %** of them are correct.
  Only a passing line may be promoted. A line below 100 reviewed is **pending** and stays out. A line at 100
  or more and below 98 % **fails**: it stays out under `v1` for good (a changed rule is `v2` and a fresh
  validation). The Wilson 95 % lower bound is printed for information only; it does not change the bar.
- **Who.** The sample is judged from an evidence pack (our SKIPPED rows, the `ADDED` trip's positions, LAMP rows
  of `S`'s id and of the partner). The pack is built by a separate script written after this freeze, which may
  read only what this page's definition of correct names.
- **Record.** The filled sheets and the `verdict` output go in `docs/MEASUREMENTS.md` with the commit of the rule and
  of the script. Promotion to the reconstruction is a separate change that cites the verdict.

## What the script fixes

`SEED`, `TARGET_PER_LINE` (100), `PASS_RATE` (0.98), `LINES`, `RULE_VERSION`; the ranking
`sha256(seed | line | match key)`; the review sheet columns; the refusal on LAMP-derived columns; the rate hidden
below 100; unclear counted as incorrect. `tests/unit/test_added_join_validation.py` pins each of them.
