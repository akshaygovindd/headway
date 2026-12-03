import { describe, expect, it } from "vitest";
import { dateSpan, windowLabel, windowPhrase } from "@/lib/windows";

// 3 Dec 2026 21:00Z is 16:00 ET on 3 Dec.
const AS_OF = "2026-12-03T21:00:00Z";

describe("window labels", () => {
  it("name the real span when history is shorter than the window, derived from the data's as-of", () => {
    expect(windowLabel("last_30d", 12, AS_OF)).toBe("Nov 22–Dec 3, 12 days of data (not yet 30)");
    expect(dateSpan(AS_OF, 12)).toBe("Nov 22–Dec 3");
    expect(windowPhrase("last_30d", 12, AS_OF)).toBe("Nov 22–Dec 3 (12 days of data, not yet 30)");
  });
  it("follow the data: a later as-of or fewer days move the dates, nothing is hard-coded", () => {
    expect(windowLabel("last_30d", 20, "2026-12-11T15:00:00Z")).toBe("Nov 22–Dec 11, 20 days of data (not yet 30)");
    expect(windowLabel("last_30d", 1, AS_OF)).toBe("Dec 3, 1 day of data (not yet 30)");
  });
  it("use the Eastern calendar day: 02:00Z on 4 Dec is still 3 Dec in Boston", () => {
    expect(dateSpan("2026-12-04T02:00:00Z", 2)).toBe("Dec 2–Dec 3");
  });
  it("say 'last N days' only when the window is full, and keep a missing as-of honest", () => {
    expect(windowLabel("last_30d", 30, AS_OF)).toBe("last 30 days");
    expect(windowLabel("last_7d", 7, AS_OF)).toBe("last 7 days");
    expect(windowLabel("last_7d", 5, null)).toBe("5 days of data (not yet 7)");
    expect(windowLabel("last_24h", null, AS_OF)).toBe("last 24h");
  });
});
