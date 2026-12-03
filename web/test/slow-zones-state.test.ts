import { describe, expect, it } from "vitest";
import { slowZonesState } from "@/lib/slow-zones-state";
import type { SlowZonesData } from "@/lib/types";

type Row = SlowZonesData["segments"][number];
const row = (withheld: string | null): Row => ({ withheld_reason: withheld } as Row);

describe("the slow-zone state", () => {
  it("says how many days there are and how many it needs when history is shorter than the 7-day normal", () => {
    const s = slowZonesState([], 4);
    expect(s.enough).toBe(false);
    if (!s.enough) expect(s.headline).toBe("Headway has 4 days of history; flagging a slow stretch needs 7.");
  });
  it("names the real blocker once the normal exists: withheld candidates, not missing days", () => {
    const s = slowZonesState([row("coverage 43.1% is below 50%")], 12);
    expect(s.enough).toBe(false);
    if (!s.enough) {
      expect(s.headline).toContain("12 days of data");
      expect(s.detail).toContain("1 stretch looked slow but was withheld");
    }
  });
  it("is an answer, not a lack of data, when the normal exists and nothing is a candidate, or a stretch is shown", () => {
    expect(slowZonesState([], 12).enough).toBe(true);
    expect(slowZonesState([row("x"), row(null)], 12).enough).toBe(true);
  });
});
