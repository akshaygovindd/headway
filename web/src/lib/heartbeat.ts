// Capture heartbeat: Headway's own data collection (the checks count is in checks.ts).

import { hourET, hourLabel, SERVICE_HOURS } from "./time";
import type { HeartbeatRow } from "./types";

export type HeartbeatBar = { hour_start: string; completeness: number; outage: boolean; missed: number };

export function heartbeatBars(rows: HeartbeatRow[]): HeartbeatBar[] {
  return rows.map((r) => ({
    hour_start: r.hour_start,
    completeness: r.expected_runs > 0 ? Math.max(0, Math.min(1, 1 - r.missed_runs / r.expected_runs)) : 0,
    outage: r.data_outage,
    missed: r.missed_runs,
  }));
}

/** Share of expected capture runs that completed, 0-100, or null with nothing expected. */
export function capturePct(rows: HeartbeatRow[]): number | null {
  const expected = rows.reduce((n, r) => n + r.expected_runs, 0);
  if (expected <= 0) return null;
  const missed = rows.reduce((n, r) => n + r.missed_runs, 0);
  return (100 * (expected - missed)) / expected;
}

export function outageHours(rows: HeartbeatRow[]): number {
  return rows.filter((r) => r.data_outage).length;
}

/**
 * The longest stretch without fresh feed data in the window, and whether it fell in the hours with no scheduled
 * service (01:00 to 05:00 ET, when the MBTA publishes no moving vehicles, so a long gap is expected, not a fault).
 */
export function longestGap(rows: HeartbeatRow[]): { minutes: number; hour: string; overnight: boolean } | null {
  let best: HeartbeatRow | null = null;
  for (const r of rows) if (r.feed_gap_min != null && (best == null || r.feed_gap_min > (best.feed_gap_min as number))) best = r;
  if (!best || best.feed_gap_min == null) return null;
  const h = hourET(best.hour_start);
  return { minutes: best.feed_gap_min, hour: hourLabel(h), overnight: !SERVICE_HOURS.includes(h) };
}

/** "Longest gap in fresh data: 58 min at 03:00 ET (overnight, no scheduled service)". */
export function longestGapText(rows: HeartbeatRow[]): string | null {
  const g = longestGap(rows);
  if (!g) return null;
  const mins = g.minutes >= 120 ? `${Math.round(g.minutes / 60)} h` : `${Math.round(g.minutes)} min`;
  if (g.minutes <= 0) return "No gap in fresh data in the last 24 hours";
  return `Longest gap in fresh data: ${mins} at ${g.hour} ET${g.overnight ? " (overnight, no scheduled service)" : ""}`;
}
