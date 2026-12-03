import { describe, expect, it } from "vitest";
import { capturePct, heartbeatBars, longestGapText, outageHours } from "@/lib/heartbeat";
import { hhmmET, hourET, SERVICE_HOURS } from "@/lib/time";

const hb = (hour_start: string, missed: number, outage = false) => ({ hour_start, expected_runs: 60, missed_runs: missed, feed_gap_min: missed, data_outage: outage });

describe("heartbeat", () => {
  it("computes capture share, outage hours and bar heights", () => {
    const rows = [hb("2026-11-24T01:00:00Z", 0), hb("2026-11-24T02:00:00Z", 30, true)];
    expect(capturePct(rows)).toBe(75);
    expect(capturePct([])).toBeNull();
    expect(outageHours(rows)).toBe(1);
    expect(heartbeatBars(rows).map((b) => [b.completeness, b.outage])).toEqual([[1, false], [0.5, true]]);
  });
});

describe("the longest gap in fresh data", () => {
  // 08:00Z in November is 03:00 ET (no scheduled service); 17:00Z is 12:00 ET.
  it("says overnight, no scheduled service, when the gap fell in the hours with no service", () => {
    const rows = [hb("2026-11-24T08:00:00Z", 0), { ...hb("2026-11-24T09:00:00Z", 0), feed_gap_min: 58 }];
    expect(longestGapText(rows)).toBe("Longest gap in fresh data: 58 min at 04:00 ET (overnight, no scheduled service)");
  });
  it("does not say it for a gap during service hours", () => {
    const rows = [{ ...hb("2026-11-24T17:00:00Z", 0), feed_gap_min: 7 }, hb("2026-11-24T18:00:00Z", 0)];
    expect(longestGapText(rows)).toBe("Longest gap in fresh data: 7 min at 12:00 ET");
  });
  it("says there was no gap when the longest gap is zero", () => {
    expect(longestGapText([hb("2026-11-24T17:00:00Z", 0), hb("2026-11-24T18:00:00Z", 0)])).toBe("No gap in fresh data in the last 24 hours");
  });
  it("is absent without data", () => {
    expect(longestGapText([])).toBeNull();
  });
});

describe("Eastern time", () => {
  it("shows ET, not UTC, across the November clock", () => {
    expect(hhmmET("2026-11-24T11:45:00Z")).toBe("06:45");
    expect(hhmmET("2026-07-01T11:45:00Z")).toBe("07:45");
    expect(hhmmET(null)).toBeNull();
    expect(hourET("2026-11-24T02:00:00Z")).toBe(21);
  });

  it("runs the service day from 05:00 to 01:00", () => {
    expect(SERVICE_HOURS).toHaveLength(20);
    expect(SERVICE_HOURS[0]).toBe(5);
    expect(SERVICE_HOURS[19]).toBe(0);
  });
});
