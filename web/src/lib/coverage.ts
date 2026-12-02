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
 * "72% of trips observed" (whole percent: the glyph is a glance, the popover has the precise figure).
 * `short` is "72% cov.", for dense tables only, where a page key says what "cov." is.
 */
export function covText(coverage: number | null | undefined, short = false): string {
  if (coverage == null || !Number.isFinite(coverage)) return short ? "cov. unknown" : "coverage unknown";
  return short ? `${Math.round(coverage)}% cov.` : `${Math.round(coverage)}% of trips observed`;
}

/** What "cov." stands for, said once on a page that uses it. */
export const COV_KEY = "cov. = coverage: the share of scheduled trips Headway observed.";
