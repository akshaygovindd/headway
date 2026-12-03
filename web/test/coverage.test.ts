import { describe, expect, it } from "vitest";
import { coverageState, covText, meterFill } from "@/lib/coverage";

describe("coverage states", () => {
  it.each([
    [null, "unknown"],
    [undefined, "unknown"],
    [0, "withheld"],
    [49.9, "withheld"],
    [50, "partial"],
    [68, "partial"],
    [69.9, "partial"],
    [70, "full"],
    [100, "full"],
  ] as const)("%s is %s", (cov, state) => {
    expect(coverageState(cov)).toBe(state);
  });

  it("fills one meter block per 20%, rounded, and clamps", () => {
    expect([0, 9, 10, 35, 68, 77, 87, 100, 140, -5].map(meterFill)).toEqual([0, 0, 1, 2, 3, 4, 4, 5, 5, 0]);
    expect(meterFill(null)).toBe(0);
  });

  it("writes whole-percent text", () => {
    expect(covText(34.6)).toBe("35% of trips observed");
    expect(covText(null)).toBe("coverage unknown");
    expect(covText(34.6, true)).toBe("35% cov."); // dense tables, with a page key
    expect(covText(null, true)).toBe("cov. unknown");
  });
});

import { COVERAGE_KINDS, coverageKindOf } from "@/lib/coverage";
import { DEFINITIONS } from "@/lib/definitions";

describe("coverage names what it counts", () => {
  it("says gaps, arrivals, trips or service hours, never one unexplained 'trips' for all", () => {
    expect(covText(59, false, "gaps")).toBe("59% of gaps observed");
    expect(covText(76, false, "arrivals")).toBe("76% of arrivals observed");
    expect(covText(43, false, "trips")).toBe("43% of trips observed");
    expect(covText(80, false, "hours")).toBe("80% of service hours observed");
    expect(covText(59, true, "gaps")).toBe("59% cov."); // dense tables keep the key
  });
  it("maps every metric of the definitions to a kind that has a definition", () => {
    expect(coverageKindOf("within_band")).toBe("gaps");
    expect(coverageKindOf("on_time")).toBe("arrivals");
    expect(coverageKindOf("accuracy")).toBe("arrivals");
    expect(coverageKindOf("trip_time")).toBe("trips");
    expect(coverageKindOf("slow_segment")).toBe("trips");
    expect(coverageKindOf("outage_hours")).toBe("hours");
    for (const k of Object.keys(DEFINITIONS)) expect(COVERAGE_KINDS[coverageKindOf(k)].counts.length).toBeGreaterThan(20);
  });
});
