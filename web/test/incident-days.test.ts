import { describe, expect, it } from "vitest";
import { byDay, OPEN_DAYS } from "@/lib/incident-days";

const at = (start_ts: string | null, id: string) => ({ start_ts, id });

describe("byDay", () => {
  it("groups by the Eastern day, newest day first, keeping the order inside a day", () => {
    const g = byDay([
      at("2026-12-01T17:00:00Z", "a"),
      at("2026-12-01T13:00:00Z", "b"),
      at("2026-11-30T23:00:00Z", "c"), // 18:00 on 30 Nov in Boston
      at("2026-12-02T03:30:00Z", "d"), // 22:30 on 1 Dec in Boston: the same day as a and b
    ]);
    expect(g.map(([day]) => day)).toEqual(["Tue, Dec 1", "Mon, Nov 30"]);
    expect(g[0]![1].map((i) => i.id)).toEqual(["a", "b", "d"]);
    expect(OPEN_DAYS).toBe(2);
  });

  it("puts an incident with no start under Ongoing", () => {
    expect(byDay([at(null, "x")]).map(([d]) => d)).toEqual(["Ongoing"]);
  });
});
