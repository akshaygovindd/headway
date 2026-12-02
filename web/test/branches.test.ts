import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { branchSegments } from "@/lib/network";
import type { SegmentRow } from "@/lib/types";

const rows = (line: string): SegmentRow[] =>
  JSON.parse(readFileSync(`${process.cwd()}/test/fixtures/real/lines__${line}__segments--window=last_24h.json`, "utf8")).body.data.rows;

const names = (s: { row: SegmentRow }[]) => (s.length ? [s[0]!.row.from_stop_name, ...s.map((x) => x.row.to_stop_name)] : []);

describe("one strip per branch", () => {
  it("Red: Ashmont starts at Alewife and runs through JFK/UMass to Ashmont, never via North Quincy", () => {
    const paths = branchSegments(rows("Red"));
    expect(paths.map((p) => p.label).sort()).toEqual(["Ashmont", "Braintree"]);
    const ash = names(paths.find((p) => p.label === "Ashmont")!.segs);
    expect(ash[0]).toBe("Alewife");
    expect(ash.at(-1)).toBe("Ashmont");
    expect(ash).toContain("Fields Corner");
    expect(ash).not.toContain("North Quincy");
    const bra = names(paths.find((p) => p.label === "Braintree")!.segs);
    expect(bra.at(-1)).toBe("Braintree");
    expect(bra).toContain("North Quincy");
    expect(bra).not.toContain("Fields Corner");
  });

  it("every branch is a connected chain: each segment starts where the last ended", () => {
    for (const line of ["Red", "Green-B", "Green-C", "Green-D", "Green-E", "Blue", "Orange", "Mattapan"]) {
      for (const p of branchSegments(rows(line))) {
        p.segs.forEach((s, i) => {
          if (i > 0) expect(s.row.from_stop_id, `${line} ${p.label}`).toBe(p.segs[i - 1]!.row.to_stop_id);
        });
        expect(p.segs.length, line).toBeGreaterThan(0);
      }
    }
  });

  it("a plain line is one unlabelled path", () => {
    for (const line of ["Blue", "Orange", "Mattapan"]) {
      const p = branchSegments(rows(line));
      expect(p).toHaveLength(1);
      expect(p[0]!.label).toBeNull();
    }
  });
});
