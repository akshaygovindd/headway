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
