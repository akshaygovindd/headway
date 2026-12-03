// Coverage states. Full is 70% and over; partial is 50 to under 70; withheld is under 50.
// Pure: the glyph, the dot and the legend all read from here.

import { MIN_COVERAGE_PCT } from "./map";

export const PARTIAL_BELOW_PCT = 70;

export type CoverageState = "full" | "partial" | "withheld" | "unknown";

export function coverageState(coverage: number | null | undefined): CoverageState {
  if (coverage == null || !Number.isFinite(coverage)) return "unknown";
  if (coverage < MIN_COVERAGE_PCT) return "withheld";
  if (coverage < PARTIAL_BELOW_PCT) return "partial";
  return "full";
}

/** How many of the five meter segments are filled (one per 20%, rounded). */
export function meterFill(coverage: number | null | undefined): number {
  if (coverage == null || !Number.isFinite(coverage)) return 0;
  return Math.min(5, Math.max(0, Math.round(coverage / 20)));
}

/**
 * What a coverage figure counts. There is no single "coverage": each metric family divides different things by
 * the timetable, so the text names the thing ("59% of gaps observed"), and /how-we-measure defines each.
 */
export type CoverageKind = "gaps" | "arrivals" | "trips" | "hours";

export const COVERAGE_KINDS: Record<CoverageKind, { noun: string; label: string; counts: string; shown: string }> = {
  gaps: {
    noun: "gaps",
    label: "Spacing coverage",
    counts: "Valid gaps between consecutive trains over the scheduled gaps of the stretch or line, in hours without a data outage.",
    shown: "The spacing figures for Red, Orange and Blue, and every stretch of the line diagrams.",
  },
  arrivals: {
    noun: "arrivals",
    label: "Arrival coverage",
    counts: "Scheduled trip stops that have a reconstructed arrival (high or medium confidence) over all scheduled trip stops of the line, in hours without a data outage. This is the quantity behind the 80% arrival-coverage objective.",
    shown: "On-time, deviation, prediction accuracy and countdown figures, and the arrival-coverage objective on the pipeline page.",
  },
  trips: {
    noun: "trips",
    label: "Trip coverage",
    counts: "Trips measured end to end over the scheduled trips that serve the stretch, in hours without a data outage.",
    shown: "Trip times, the trip-time budget and slow-zone stretches.",
  },
  hours: {
    noun: "service hours",
    label: "Hour coverage",
    counts: "Hours of the window that were observed and were not a data outage, over the service hours the timetable has in it.",
    shown: "Elevator and escalator outage hours.",
  },
};

/** The kind behind a metric key of lib/definitions.ts; undefined for a count of Headway's own runs. */
export function coverageKindOf(k: string | undefined): CoverageKind {
  switch (k) {
    case "within_band":
    case "bunched":
    case "gap":
    case "segment":
    case "spacing_hour":
      return "gaps";
    case "on_time":
    case "deviation":
    case "predicted":
    case "accuracy":
    case "countdown":
      return "arrivals";
    case "outage_hours":
      return "hours";
    default:
      return "trips";
  }
}

/**
 * "59% of gaps observed" (whole percent: the glyph is a glance, the popover has the precise figure). The default
 * kind is trips. `short` is "59% cov.", for dense tables only, where a page key says what "cov." is.
 */
export function covText(coverage: number | null | undefined, short = false, kind: CoverageKind = "trips"): string {
  if (coverage == null || !Number.isFinite(coverage)) return short ? "cov. unknown" : "coverage unknown";
  return short ? `${Math.round(coverage)}% cov.` : `${Math.round(coverage)}% of ${COVERAGE_KINDS[kind].noun} observed`;
}

/** What "cov." stands for, said once on a page that uses it. */
export const COV_KEY = "cov. = coverage: the share of what the timetable plans that Headway observed (gaps, arrivals, trips or service hours, as each figure says; defined on How we measure).";
