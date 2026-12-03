import { describe, expect, it } from "vitest";
import { annotateMarey, branchPaths, coveredStops, layoutMarey, rowsForBranch } from "@/lib/marey";
import type { MareyRow } from "@/lib/types";

const T0 = Date.parse("2026-11-24T10:00:00Z");
const row = (trip: string, stop: string, seq: number, min: number, method: MareyRow["method"] = "observed"): MareyRow => ({
  direction_id: 0, trip_id: trip, stop_id: stop, stop_name: stop.toUpperCase(), stop_sequence: seq,
  arrival_ts: new Date(T0 + min * 60000).toISOString().replace(".000Z", "Z"), method, confidence: "high", scheduled_ts: null,
});

describe("annotateMarey", () => {
  it("flags trains much closer than usual and long waits, per stop", () => {
    // arrivals at stop a: 0, 8, 10 (bunched after 8), 30 (long wait); median gap 8... gaps 8,2,20
    const rows = [0, 8, 10, 30].map((m, i) => row(`t${i}`, "a", 1, m));
    const a = annotateMarey(rows);
    expect(a.map((x) => x.kind)).toEqual(["bunching", "long_wait"]);
    expect(a[0]).toMatchObject({ stop_name: "A", gap_s: 120, expected_s: 480 });
    expect(a[1]).toMatchObject({ gap_s: 1200 });
  });

  it("needs three trains at a stop and ignores evenly spaced service", () => {
    expect(annotateMarey([row("t0", "a", 1, 0), row("t1", "a", 1, 1)])).toEqual([]);
    expect(annotateMarey([0, 10, 20, 30].map((m, i) => row(`t${i}`, "a", 1, m)))).toEqual([]);
  });

  it("keeps only the worst per kind", () => {
    const rows = ["a", "b", "c"].flatMap((s) => [0, 10, 11, 20, 30].map((m, i) => row(`t${i}`, s, 1, m)));
    expect(annotateMarey(rows, 2).filter((x) => x.kind === "bunching")).toHaveLength(2);
  });
});

describe("layoutMarey", () => {
  const rows = [row("t0", "a", 1, 0), row("t0", "b", 2, 10, "estimated"), row("t1", "a", 1, 30), row("t1", "b", 2, 40)];
  const opts = { t0: T0, t1: T0 + 3600000, timeLength: 600, stopGap: 40, labelSize: 100 };

  it("puts time across and stations down, in stop order", () => {
    const l = layoutMarey(rows, { ...opts, orientation: "across" });
    expect(l.stops.map((s) => s.name)).toEqual(["A", "B"]);
    expect(l.stops[1]!.y - l.stops[0]!.y).toBe(40);
    expect(l.trips[0]!.points[0]).toMatchObject({ x: 100, method: "observed" });
    expect(l.trips[0]!.points[1]).toMatchObject({ x: 200, y: l.stops[1]!.y, method: "estimated" });
    expect(l.ticks.length).toBe(7);
  });

  it("swaps the axes for the phone layout", () => {
    const l = layoutMarey(rows, { ...opts, orientation: "down" });
    expect(l.stops[1]!.x - l.stops[0]!.x).toBe(40);
    expect(l.trips[0]!.points[1]!.y).toBeGreaterThan(l.trips[0]!.points[0]!.y);
  });
});

describe("shuttle stretches and branches", () => {
  const path = ["a", "b", "c", "d"].map((id) => ({ id, name: id.toUpperCase() }));
  it("never draws a train through covered stops: the run is cut and the band spans them", () => {
    const rows = [row("t", "a", 1, 0), row("t", "d", 4, 12)];
    const l = layoutMarey(rows, { orientation: "across", t0: 0, t1: 3600000, timeLength: 760, stopGap: 22, labelSize: 170, path, covered: new Set(["b", "c"]) });
    expect(l.trips[0]!.runs).toHaveLength(2);
    expect(l.trips[0]!.runs.every((r) => r.length === 1)).toBe(true);
    expect(l.band).not.toBeNull();
    expect(l.band!.names).toEqual(["B", "C"]);
  });
  it("drops rows at covered stops even when the data has them", () => {
    const rows = [row("t", "a", 1, 0), row("t", "b", 2, 3), row("t", "d", 4, 12)];
    const l = layoutMarey(rows, { orientation: "across", t0: 0, t1: 3600000, timeLength: 760, stopGap: 22, labelSize: 170, path, covered: new Set(["b", "c"]) });
    expect(l.trips[0]!.points).toHaveLength(2);
  });
  const seg = (f: string, t: string, o: number) => ({ direction_id: 0, from_stop_id: f, from_stop_name: f, to_stop_id: t, to_stop_name: t, segment_order: o });
  it("finds both branches of a fork and splits the trains", () => {
    const bs = branchPaths([seg("a", "b", 1), seg("b", "x", 2), seg("b", "y", 2)]);
    expect(bs.map((b) => b.label)).toEqual(["x", "y"]);
    const rows = [row("t1", "a", 1, 0), row("t1", "x", 3, 5), row("t2", "a", 1, 1), row("t2", "y", 3, 6), row("t3", "a", 1, 2)];
    expect(new Set(rowsForBranch(rows, bs[0]!, bs).map((r) => r.trip_id))).toEqual(new Set(["t1", "t3"]));
  });
  it("covers the stops of active alerts and disrupted segments only", () => {
    const c = coveredStops([{ is_active: true, segments: [{ direction_id: 0, from_stop_id: "a", to_stop_id: "b" }] }, { is_active: false, segments: [{ direction_id: 0, from_stop_id: "x", to_stop_id: "y" }] }], [{ direction_id: 0, disrupted: true, from_stop_id: "c", to_stop_id: "d" }]);
    expect([...c].sort()).toEqual(["a", "b", "c", "d"]);
  });
});

import { placeMarkers } from "@/lib/marey";

describe("placeMarkers", () => {
  it("moves a marker off another at the same spot, keeping every number and leaving distant ones alone", () => {
    const out = placeMarkers([{ x: 100, y: 50, num: 1 }, { x: 100, y: 50, num: 2 }, { x: 300, y: 50, num: 3 }]);
    expect(out.map((m) => m.num)).toEqual([1, 2, 3]);
    expect(out[0]!.dx).toBe(0);
    expect(Math.abs(out[1]!.dx)).toBeGreaterThanOrEqual(18);
    expect(out[2]!.dx).toBe(0);
    for (let i = 0; i < out.length; i++)
      for (let j = i + 1; j < out.length; j++)
        expect(Math.hypot(out[i]!.x + out[i]!.dx - out[j]!.x - out[j]!.dx, out[i]!.y - out[j]!.y)).toBeGreaterThanOrEqual(18);
  });
  it("separates three on one spot", () => {
    const out = placeMarkers([1, 2, 3].map((n) => ({ x: 10, y: 10, num: n })));
    expect(new Set(out.map((m) => m.dx)).size).toBe(3);
  });
});
