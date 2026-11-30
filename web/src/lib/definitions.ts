// What each number is, in one place. The popover, the CSV comment and the methodology links all
// read from here, so a definition is written once. Anchors are METRICS.md headings.

import { REPO_URL } from "./map";

export type MetricDefinition = {
  label: string;
  what: string;
  /** METRICS.md anchor. */
  anchor: string;
  /** Gold table the number comes from (its dbt model is the SQL). */
  table: string;
  /** What this metric's coverage counts: the observed part over the part that could be observed. */
  denominator: string;
};

const TRIP_STOPS = "Scheduled trip stops that had a usable observation, over all scheduled trip stops, outage hours left out.";
const HEADWAYS = "Valid gaps between trains, over the gaps the timetable scheduled, outage hours left out.";
const TRIPS = "Trips measured at both end stops, over the scheduled trips, outage hours left out.";

const HEADWAY = "8-headway-adherence-release-2";
const ACTUAL = "7-actual-schedule-deviation-release-2";

export const DEFINITIONS: Record<string, MetricDefinition> = {
  within_band: {
    label: "Evenly spaced",
    what: "Share of gaps between consecutive trains that were 0.5 to 1.5 times the scheduled gap.",
    anchor: HEADWAY,
    table: "agg_headway_window",
    denominator: HEADWAYS,
  },
  bunched: {
    label: "Bunched",
    what: "Share of gaps under half the scheduled gap: trains running nose to tail.",
    anchor: HEADWAY,
    table: "agg_headway_window",
    denominator: HEADWAYS,
  },
  gap: {
    label: "Gaps",
    what: "Share of gaps over 1.5 times the scheduled gap: a long wait.",
    anchor: HEADWAY,
    table: "agg_headway_window",
    denominator: HEADWAYS,
  },
  on_time: {
    label: "On time",
    what: "Share of arrivals within the on-time window around the timetable.",
    anchor: ACTUAL,
    table: "agg_actual_deviation_window",
    denominator: TRIP_STOPS,
  },
  deviation: {
    label: "Deviation from the timetable",
    what: "How far observed arrivals were from the scheduled time (positive is late).",
    anchor: ACTUAL,
    table: "agg_actual_deviation_window",
    denominator: TRIP_STOPS,
  },
  predicted: {
    label: "Predicted deviation",
    what: "How late or early the MBTA's own predictions said trains would be.",
    anchor: "1-predicted-schedule-deviation",
    table: "agg_line_reliability_window",
    denominator: TRIP_STOPS,
  },
  accuracy: {
    label: "Accuracy of MBTA predictions",
    what: "Difference between what the MBTA predicted and when the train arrived, by minutes ahead.",
    anchor: "release-2-metrics-shared-rules",
    table: "agg_accuracy_window",
    denominator: "Trip stops with a prediction error in this horizon, over the line's scheduled trip stops, outage hours left out.",
  },
  countdown: {
    label: "Countdown accuracy",
    what: "How often the countdown shown at a station was right to within the stated margin.",
    anchor: "10-countdown-accuracy-release-2",
    table: "agg_countdown_accuracy_window",
    denominator: "Countdowns that could be scored, over the scheduled trip stops of the line and day, outage hours left out.",
  },
  segment: {
    label: "Spacing between two stations",
    what: "Headway adherence for one stretch between neighbouring stops.",
    anchor: "release-4-site-metrics",
    table: "agg_headway_segment_window",
    denominator: "Valid gaps on this stretch, over the gaps the timetable scheduled on it, outage hours left out.",
  },
  capture: {
    label: "Captures",
    what: "Share of the one-minute capture runs that completed in the last 24 hours.",
    anchor: "release-4-site-metrics",
    table: "agg_capture_heartbeat_hourly",
    denominator: "Not applicable: this counts Headway's own capture runs, not train observations.",
  },
  measured: {
    label: "Arrivals measured",
    what: "Average share of scheduled trips Headway could observe, across lines.",
    anchor: "3-coverage",
    table: "agg_line_reliability_window",
    denominator: "The average, across lines, of each line's share of scheduled trip stops with a usable observation.",
  },
  checks: {
    label: "Pipeline checks",
    what: "Data-quality checks of Headway's own pipeline over the window, counted as distinct checks. Failing: at least one evaluated hour failed. Warning: no failed hour but at least one warned. Hours with no service or no data are not evaluated.",
    anchor: "quality-checks-on-the-trust-strip",
    table: "agg_quality_checks_hourly",
    denominator: "Not applicable: this counts Headway's own pipeline checks, not train observations.",
  },
  trip_time: {
    label: "Trip time against the timetable",
    what: "Actual running time minus the planned running time of the same trips, per direction and time band (positive is slower). An adapted approximation, not an official measure.",
    anchor: "trip-time-per-direction-and-band-agg_ett_band_window",
    table: "agg_ett_band_window",
    denominator: TRIPS,
  },
  trip_budget: {
    label: "Trip-time budget",
    what: "Travel time between two stations on the same trips: the median is the usual ride; the 95th percentile is how long the slowest 1 in 20 rides took, so leaving that long ahead gets you there on time about 95% of the time.",
    anchor: "trip-time-budget-agg_trip_time_budget",
    table: "agg_trip_time_budget",
    denominator: "Trips measured between the two stations, over the scheduled trips that serve both, outage hours left out.",
  },
  slow_segment: {
    label: "Slow segment (observed signal, not official)",
    what: "How much longer trains took over this stretch than its own normal (the median of the last 7 days at the same time of day). A segment is shown when it is at least 20% and 30 seconds slower, on at least 15 trips, most of them slow. It is a signal that fits a speed restriction, not the MBTA's list.",
    anchor: "slow-segments-agg_slow_segments",
    table: "agg_slow_segments",
    denominator: "Measured trips over the scheduled trips of this stretch, outage hours left out.",
  },
  outage_hours: {
    label: "Elevator and escalator outage hours",
    what: "Hours in which the MBTA announced an elevator or escalator out of service at the station, from its service alerts (overlapping alerts counted once). It shows what was announced, not the equipment's own status.",
    anchor: "elevator-and-escalator-outages-agg_accessibility_outages",
    table: "agg_accessibility_outages",
    denominator: "Hours of the window with data that were not a data outage, over all hours of the window (24 or 168).",
  },
  spacing_hour: {
    label: "Spacing by hour",
    what: "Share of gaps between trains within the expected band in one service hour, both directions combined.",
    anchor: HEADWAY,
    table: "agg_headway_adherence_hourly",
    denominator: HEADWAYS,
  },
  generic: {
    label: "Measurement",
    what: "A figure computed by Headway from public MBTA feeds.",
    anchor: "shared-rules",
    table: "agg_headway_window",
    denominator: TRIP_STOPS,
  },
};

export function definitionFor(key: string | undefined): MetricDefinition {
  return DEFINITIONS[key ?? "generic"] ?? (DEFINITIONS.generic as MetricDefinition);
}

export function sqlUrl(table: string): string {
  return `${REPO_URL}/blob/main/dbt/headway/models/marts/${table}.sql`;
}

/** What the popover's "Left out" line says: the count if one is published, else that none is. */
export function leftOutText(n: number | null | undefined, what = "observations"): string {
  return n == null ? "No left-out count is published for this figure" : `${n} ${what} in hours when our own capture had a gap (not evaluated)`;
}

/** "capture_completeness" -> "Capture Completeness". */
export function sloTitle(name: string): string {
  return name
    .split("_")
    .map((w) => (w ? w[0]!.toUpperCase() + w.slice(1) : w))
    .join(" ");
}

/** The commit an export was built from, on GitHub. */
export function commitUrl(sha: string): string {
  return `${REPO_URL}/commit/${sha}`;
}

export function docUrl(path: string): string {
  return `${REPO_URL}/blob/main/${path}`;
}
