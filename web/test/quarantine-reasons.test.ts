import { describe, expect, it } from "vitest";
import { quarantineReasons } from "@/lib/health-days";
import type { HealthDay } from "@/lib/types";

const day = (over: Partial<HealthDay>): HealthDay => ({
  date: "2026-11-30", runs: 1440, vehicle_polls_ok: 5105, vehicle_polls_error: 0, duplicate_deliveries: 0,
  quarantined_records: 1557, quarantined_invalid_coordinates: 1370, quarantined_missing_trip_id: 0,
  quarantined_protobuf_parse_error: 0, quarantined_other: 187, trip_update_failures: 0, ...over,
});

describe("quarantineReasons", () => {
  it("names each reason with its count, largest first, and leaves out zeros (30 Nov: 1,557)", () => {
    expect(quarantineReasons(day({}))).toEqual(["1,370 invalid coordinates", "187 other (for instance predictions too far from the capture time)"]);
  });
  it("is empty when nothing was quarantined", () => {
    expect(quarantineReasons(day({ quarantined_records: 0, quarantined_invalid_coordinates: 0, quarantined_other: 0 }))).toEqual([]);
  });
});
