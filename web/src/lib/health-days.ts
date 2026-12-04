import type { HealthDay } from "./types";

/** "1,370 invalid coordinates, 187 other": the reasons behind a day's quarantine total, largest first. */
export function quarantineReasons(d: HealthDay): string[] {
  const n = (v: number) => v.toLocaleString("en-US");
  return [
    [d.quarantined_invalid_coordinates, "invalid coordinates"],
    [d.quarantined_missing_trip_id, "missing trip id"],
    [d.quarantined_protobuf_parse_error, "unreadable captures"],
    [d.quarantined_other, "other (for instance predictions too far from the capture time)"],
  ]
    .filter(([v]) => (v as number) > 0)
    .sort((a, b) => (b[0] as number) - (a[0] as number))
    .map(([v, label]) => `${n(v as number)} ${label}`);
}

/** One daily check of the pipeline, as a strip of bars, one per day of data the API returned. */
export type DayCheck = {
  key: string;
  title: string;
  /** What a bar counts, in words ("polls that failed"). */
  unit: string;
  /** True when a nonzero day is a problem; false for a count that is the pipeline working (quarantine). */
  flagged: boolean;
  value: (d: HealthDay) => number;
};

export const DAY_CHECKS: DayCheck[] = [
  { key: "vehicle_polls", title: "Vehicle polls failed", unit: "polls failed", flagged: true, value: (d) => d.vehicle_polls_error },
  { key: "trip_updates", title: "Trip update failures", unit: "runs with a failure", flagged: true, value: (d) => d.trip_update_failures },
  { key: "duplicates", title: "Duplicate deliveries", unit: "duplicate deliveries", flagged: true, value: (d) => d.duplicate_deliveries },
  { key: "quarantine", title: "Quarantined records", unit: "records set aside", flagged: false, value: (d) => d.quarantined_records },
];

export type DayBar = { date: string; value: number; /** Bar height as a share of the busiest day of this strip, 0 to 1 (a drawing scale, not a metric). */ scale: number };

/** Oldest first, one bar per day present; never padded to a fixed number of days. */
export function dayBars(days: HealthDay[], check: DayCheck): DayBar[] {
  const sorted = [...days].sort((a, b) => a.date.localeCompare(b.date));
  const max = Math.max(0, ...sorted.map(check.value));
  return sorted.map((d) => {
    const value = check.value(d);
    return { date: d.date, value, scale: max > 0 ? value / max : 0 };
  });
}
