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
  const ln = (line: string, label: string | null): import("@/lib/netview").NetLine => ({
    line, name: line, segs: [], termini: null, stretches: label ? [{ start: 0, end: 1, label }] : [],
  });
  it("says one alert once and names every line it covers, in line order", async () => {
    const { bannerGroups } = await import("@/lib/netview");
    expect(bannerGroups([ln("Red", "Shuttle"), ln("Green-B", "No trains"), ln("Green-C", "No trains"), ln("Orange", null)])).toEqual([
      { text: "Shuttle", lines: ["Red"] },
      { text: "No trains", lines: ["Green-B", "Green-C"] },
    ]);
  });
  it("is empty without a disruption", async () => {
    const { bannerGroups } = await import("@/lib/netview");
    expect(bannerGroups([ln("Red", null)])).toEqual([]);
  });
});
