import { describe, expect, it } from "vitest";
import { reportableLines } from "@/lib/reportable";

const ok = { value: 80, coverage_pct: 90 };

describe("lines with a reportable figure", () => {
  it("counts the lines whose primary figure is shown and names the others with the reason", () => {
    const r = reportableLines([
      { line: "Red", kind: "heavy", cell: { value: null, coverage_pct: 42.9, withheld_reason: "coverage 42.9% is below 50%" } },
      { line: "Orange", kind: "heavy", cell: ok },
      { line: "Green-B", kind: "light", cell: { value: 48, coverage_pct: 49.6 } },
      { line: "Mattapan", kind: "light", cell: ok },
    ]);
    expect(r).toMatchObject({ count: 2, total: 4 });
    expect(r.left.map((l) => l.text)).toEqual([
      "Red Line: spacing figure withheld, 43% coverage, below 50%",
      "Green Line B: on-time figure withheld, 49.6% coverage, below 50%",
    ]);
  });

  it("says no figure is available when there is neither a value nor a withheld reason", () => {
    const r = reportableLines([{ line: "Blue", kind: "heavy", cell: { value: null, coverage_pct: null } }]);
    expect(r.count).toBe(0);
    expect(r.left[0]!.text).toBe("Blue Line: no spacing figure available");
  });

  it("leaves nobody out when every figure is shown", () => {
    expect(reportableLines([{ line: "Red", kind: "heavy", cell: ok }]).left).toEqual([]);
  });
});
