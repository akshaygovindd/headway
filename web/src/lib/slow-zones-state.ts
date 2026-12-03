// When the slow-zone page has nothing it can honestly flag, one clear state instead of rows that contradict
// each other (a stretch "flagged" with no number, a count of 0 beside a drawn bar). Derived from the API rows.

import type { SlowZonesData } from "./types";

type SlowZoneSegment = SlowZonesData["segments"][number];

/** Slow-zone rules (docs/METRICS.md, slow segments): a 7-day normal, and at least this many trips. */
export const BASELINE_DAYS = 7;
export const MIN_TRIPS = 15;
export const MIN_COVERAGE = 50;

export type SlowZonesState =
  | { enough: true }
  | { enough: false; headline: string; detail: string };

/**
 * `segments` are the rows the API returns for the window; a row with `withheld_reason` is a candidate whose figures
 * may not be shown. `historyDays` is the days of data the rollups hold (null when unknown).
 */
export function slowZonesState(segments: SlowZoneSegment[], historyDays: number | null): SlowZonesState {
  if (segments.some((s) => !s.withheld_reason)) return { enough: true };
  if (historyDays != null && historyDays < BASELINE_DAYS) {
    return {
      enough: false,
      headline: `Headway has ${historyDays} ${historyDays === 1 ? "day" : "days"} of history; flagging a slow stretch needs ${BASELINE_DAYS}.`,
      detail: `A stretch is slow against its own ${BASELINE_DAYS}-day normal, so none can be flagged before then.`,
    };
  }
  const n = segments.length;
  // No candidate at all with a full baseline is a real answer ("nothing is slow"), not a lack of data.
  if (n === 0) return { enough: true };
  return {
    enough: false,
    headline: historyDays != null
      ? `No stretch can be flagged yet: the ${BASELINE_DAYS}-day normal exists (${historyDays} days of data), but none has enough observed trips.`
      : "No stretch can be flagged yet: none has enough observed trips.",
    detail:
      `${n} ${n === 1 ? "stretch looked slow but was" : "stretches looked slow but were"} withheld: under ${MIN_COVERAGE}% of ${n === 1 ? "its" : "their"} scheduled trips were observed, or fewer than ${MIN_TRIPS} trips. A figure from so little would be a guess.`,
  };
}
