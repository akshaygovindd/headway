import { describe, expect, it } from "vitest";
import { median, verdictOf } from "@/lib/verdict";

const c = (value: number | null, coverage_pct: number | null) => ({ value, coverage_pct });
const L = (line: string, kind: "heavy" | "light", cell: ReturnType<typeof c>) => ({ line, kind, cell, label: kind === "heavy" ? "Evenly spaced" : "On time" });

describe("verdictOf", () => {
  it("never compares heavy rail with light rail: each kind has its own best and lowest", () => {
    const v = verdictOf([
      L("Red", "heavy", c(67, 59)), L("Orange", "heavy", c(81, 77)), L("Blue", "heavy", c(97, 93)),
      L("Green-B", "light", c(45, 60)), L("Green-E", "light", c(40, 68)), L("Mattapan", "light", c(46, 82)),
    ])!;
    expect(v.heavy).toMatchObject({ n: 3, best: { line: "Blue", value: 97, label: "Evenly spaced" }, worst: { line: "Red", value: 67 } });
    expect(v.light).toMatchObject({ n: 3, best: { line: "Mattapan", value: 46, label: "On time" }, worst: { line: "Green-E", value: 40 } });
    // a light-rail 40% is not the "lowest line" of the network, and a heavy-rail 97% is not its "best"
    expect(v.heavy!.worst!.value).toBeGreaterThan(v.light!.worst!.value);
  });
  it("leaves withheld and unavailable lines out of every pick and the median", () => {
    const v = verdictOf([L("Red", "heavy", c(10, 35)), L("Orange", "heavy", c(92, 85)), L("Blue", "heavy", c(null, null)), L("Mattapan", "light", c(41, 75))])!;
    expect(v.shown).toBe(2);
    expect(v.total).toBe(4);
    expect(v.heavy!.best.line).toBe("Orange");
    expect(v.medianCoverage).toBe(80);
  });
  it("has no lowest when a kind has a single shown line, and no entry when it has none", () => {
    const v = verdictOf([L("Orange", "heavy", c(92, 85)), L("Mattapan", "light", c(41, 20))])!;
    expect(v.heavy).toMatchObject({ n: 1, worst: null });
    expect(v.light).toBeNull(); // Mattapan is withheld (20% coverage)
  });
  it("is null when nothing is shown", () => {
    expect(verdictOf([L("Red", "heavy", c(10, 35))])).toBeNull();
  });
  it("median of an even and an odd list", () => {
    expect(median([1, 3])).toBe(2);
    expect(median([5, 1, 3])).toBe(3);
  });
});
