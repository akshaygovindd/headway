import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { orderedSegments } from "@/lib/network";
import { moveWithin, netSegs, neighbourLine, sameFraction } from "@/lib/netview";
import type { SegmentRow } from "@/lib/types";

const rows = (line: string, w: string): SegmentRow[] =>
  JSON.parse(readFileSync(`${process.cwd()}/test/fixtures/real/lines__${line}__segments--window=${w}.json`, "utf8")).body.data.rows;

describe("netSegs", () => {
  const day = orderedSegments(rows("Orange", "last_24h"));
  const week = orderedSegments(rows("Orange", "last_7d"));

  it("carries the API's own class and figures for each stretch, with the 7-day figure of the same stretch", () => {
    const segs = netSegs(day, week);
    expect(segs).toHaveLength(day.length);
    segs.forEach((s, i) => {
      const r = day[i]!.row;
      expect(s.name).toBe(`${r.from_stop_name} to ${r.to_stop_name}`);
      expect(s.state).toBe(day[i]!.state);
      expect(s.w24.n).toBe(r.n_headways);
      if (s.state !== "withheld" && r.pct_within_band != null) expect(s.w24.value).toBe(`${Math.round(r.pct_within_band)}% of gaps within the band`);
      expect(s.w7).not.toBeNull();
    });
  });

  it("never prints a figure for a withheld stretch", () => {
    const red = netSegs(orderedSegments(rows("Red", "last_24h")), null);
    const withheld = red.filter((s) => s.state === "withheld");
    expect(withheld.length).toBeGreaterThan(0);
    for (const s of withheld) expect(s.w24.value).toBeNull();
  });

  it("has no 7-day figure when the 7-day rows are not published", () => {
    expect(netSegs(day, null).every((s) => s.w7 === null)).toBe(true);
    expect(netSegs(day, []).every((s) => s.w7 === null)).toBe(true);
  });
});

describe("keyboard movement", () => {
  it("moves one stretch, to the ends, and never wraps", () => {
    expect(moveWithin("ArrowRight", 2, 5)).toBe(3);
    expect(moveWithin("ArrowRight", 4, 5)).toBe(4);
    expect(moveWithin("ArrowLeft", 0, 5)).toBe(0);
    expect(moveWithin("Home", 3, 5)).toBe(0);
    expect(moveWithin("End", 1, 5)).toBe(4);
    expect(moveWithin("x", 1, 5)).toBeNull();
  });
  it("goes up and down between lines at the same relative place", () => {
    expect(neighbourLine(8, 0, -1)).toBe(0);
    expect(neighbourLine(8, 7, 1)).toBe(7);
    expect(neighbourLine(8, 3, 1)).toBe(4);
    expect(sameFraction(0, 20, 5)).toBe(0);
    expect(sameFraction(19, 20, 5)).toBe(4);
    expect(sameFraction(10, 21, 11)).toBe(5);
  });
});

describe("bannerGroups", () => {
  const ln = (line: string, label: string | null, ranges: [number, number, string, string][] = [[0, 1, "A", "B"]]): import("@/lib/netview").NetLine => ({
    line, name: line, segs: [], termini: null, stretches: label ? ranges.map(([start, end, from, to]) => ({ start, end, label, from, to })) : [],
  });
  it("says one alert once, naming every line and what is outlined on each, in line order", async () => {
    const { bannerGroups } = await import("@/lib/netview");
    expect(bannerGroups([ln("Red", "Shuttle"), ln("Green-B", "No trains", [[0, 11, "Government Center", "Babcock Street"]]), ln("Green-D", "No trains", [[2, 3, "X", "Y"], [5, 6, "Y", "Z"]]), ln("Orange", null)])).toEqual([
      { text: "Shuttle", count: 2, lines: [{ name: "Red", count: 2, ranges: [{ where: null, from: "A", to: "B", count: 2 }] }] },
      { text: "No trains", count: 16, lines: [
        { name: "Green-B", count: 12, ranges: [{ where: null, from: "Government Center", to: "Babcock Street", count: 12 }] },
        { name: "Green-D", count: 4, ranges: [{ where: null, from: "X", to: "Y", count: 2 }, { where: null, from: "Y", to: "Z", count: 2 }] },
      ] },
    ]);
  });
  it("a stretch with parts lists each part on its own, and the count stays the stretch's", async () => {
    const { bannerGroups } = await import("@/lib/netview");
    const red = { line: "Red", name: "Red", segs: [], termini: null, stretches: [{ start: 1, end: 6, label: "Shuttle", from: "Andrew", to: "North Quincy", parts: [{ where: "trunk", from: "Andrew", to: "JFK/UMass", count: 1 }, { where: "Ashmont branch", from: "JFK/UMass", to: "Ashmont", count: 4 }, { where: "Braintree branch", from: "JFK/UMass", to: "North Quincy", count: 1 }] }] } as import("@/lib/netview").NetLine;
    const [g] = bannerGroups([red]);
    expect(g!.count).toBe(6);
    expect(g!.lines[0]!.ranges.map((r) => `${r.where}: ${r.from} to ${r.to} (${r.count})`)).toEqual(["trunk: Andrew to JFK/UMass (1)", "Ashmont branch: JFK/UMass to Ashmont (4)", "Braintree branch: JFK/UMass to North Quincy (1)"]);
  });
  it("is empty without a disruption", async () => {
    const { bannerGroups } = await import("@/lib/netview");
    expect(bannerGroups([ln("Red", null)])).toEqual([]);
  });
});

describe("joinNames", () => {
  it("says a shared prefix once", async () => {
    const { joinNames } = await import("@/lib/netview");
    expect(joinNames(["Green Line B", "Green Line C", "Green Line D", "Green Line E"])).toBe("Green Line B, C, D and E");
    expect(joinNames(["Green Line B", "Green Line C"])).toBe("Green Line B and C");
    expect(joinNames(["Red Line", "Orange Line"])).toBe("Red Line and Orange Line");
    expect(joinNames(["Red Line"])).toBe("Red Line");
    expect(joinNames([])).toBe("");
  });
});
