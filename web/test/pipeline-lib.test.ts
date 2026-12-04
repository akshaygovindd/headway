import { describe, expect, it } from "vitest";
import { DAY_CHECKS, dayBars } from "@/lib/health-days";
import { sloStatus, statusCounts } from "@/lib/slo-status";
import type { HealthDay } from "@/lib/types";

const day = (date: string, over: Partial<HealthDay> = {}): HealthDay => ({
  date, runs: 1440, vehicle_polls_ok: 1440, vehicle_polls_error: 0, duplicate_deliveries: 0, quarantined_records: 0,
  quarantined_invalid_coordinates: 0, quarantined_missing_trip_id: 0, quarantined_protobuf_parse_error: 0, quarantined_other: 0, trip_update_failures: 0, ...over,
});

describe("sloStatus", () => {
  it("is Too few days when the window does not count, else Met or Not met from the API's own flag", () => {
    expect(sloStatus({ counts_toward_slo: false, met: true })).toBe("too_few_days");
    expect(sloStatus({ counts_toward_slo: false, met: false })).toBe("too_few_days");
    expect(sloStatus({ counts_toward_slo: true, met: true })).toBe("met");
    expect(sloStatus({ counts_toward_slo: true, met: false })).toBe("not_met");
    expect(sloStatus({ counts_toward_slo: true, met: null })).toBe("not_met");
  });
  it("counts each state", () => {
    expect(statusCounts([{ counts_toward_slo: true, met: true }, { counts_toward_slo: true, met: false }, { counts_toward_slo: false, met: false }, { counts_toward_slo: true, met: true }])).toEqual({ met: 2, not_met: 1, too_few_days: 1 });
  });
});

describe("dayBars", () => {
  const vp = DAY_CHECKS.find((c) => c.key === "vehicle_polls")!;
  it("has one bar per day of data, oldest first, never padded", () => {
    const bars = dayBars([day("2026-12-02"), day("2026-12-01", { vehicle_polls_error: 4 })], vp);
    expect(bars.map((b) => b.date)).toEqual(["2026-12-01", "2026-12-02"]);
    expect(bars).toHaveLength(2);
  });
  it("scales to the busiest day of the strip, and a clean strip is all zero", () => {
    expect(dayBars([day("a", { vehicle_polls_error: 2 }), day("b", { vehicle_polls_error: 4 })], vp).map((b) => b.scale)).toEqual([0.5, 1]);
    expect(dayBars([day("a"), day("b")], vp).map((b) => b.scale)).toEqual([0, 0]);
  });
  it("treats quarantine as information, not a flag", () => {
    expect(DAY_CHECKS.find((c) => c.key === "quarantine")!.flagged).toBe(false);
    expect(DAY_CHECKS.filter((c) => c.flagged)).toHaveLength(3);
  });
});
