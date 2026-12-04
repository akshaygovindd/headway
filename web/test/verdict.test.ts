import { describe, expect, it } from "vitest";
import { median, verdictOf } from "@/lib/verdict";

const c = (value: number | null, coverage_pct: number | null) => ({ value, coverage_pct });
const L = (line: string, kind: "heavy" | "light", cell: ReturnType<typeof c>) => ({ line, kind, cell, label: kind === "heavy" ? "Evenly spaced" : "On time" });

describe("verdictOf", () => {
  it("picks the highest and lowest shown figure, each with its own measure", () => {
    const v = verdictOf([L("Red", "heavy", c(90, 80)), L("Green-B", "light", c(23, 82)), L("Blue", "heavy", c(97, 93))])!;
    expect(v.best).toMatchObject({ line: "Blue", value: 97, label: "Evenly spaced" });
    expect(v.worst).toMatchObject({ line: "Green-B", value: 23, label: "On time" });
    expect(v.shown).toBe(3);
  });
  it("leaves withheld and unavailable lines out of best, worst and the median", () => {
    const v = verdictOf([L("Red", "heavy", c(10, 35)), L("Orange", "heavy", c(92, 85)), L("Blue", "heavy", c(null, null)), L("Mattapan", "light", c(41, 75))])!;
    expect(v.shown).toBe(2);
    expect(v.total).toBe(4);
    expect(v.worst.line).toBe("Mattapan");
    expect(v.medianCoverage).toBe(80);
  });
  it("is null when nothing is shown", () => {
    expect(verdictOf([L("Red", "heavy", c(10, 35))])).toBeNull();
  });
  it("median of an even and an odd list", () => {
    expect(median([1, 3])).toBe(2);
    expect(median([5, 1, 3])).toBe(3);
  });
});
