import { describe, expect, it } from "vitest";
import { disruptedStretches, markDisrupted, orderedSegments } from "@/lib/network";
import type { DisruptionRow, SegmentRow } from "@/lib/types";

const row = (order: number, dir = 0, disrupted = false): SegmentRow =>
  ({ direction_id: dir, segment_order: order, from_stop_id: `s${order}`, to_stop_id: `s${order + 1}`, from_stop_name: `S${order}`, to_stop_name: `S${order + 1}`, disrupted, health: "even", pct_within_band: 90, withheld_reason: null }) as unknown as SegmentRow;
const alert = (from: number, to: number, active = true): DisruptionRow =>
  ({ alert_id: "a", effect: "REDUCED_SERVICE", header_text: "x", first_seen: "", last_seen: "", is_active: active, n_stations: 0, from_station_name: null, to_station_name: null,
    segments: [0, 1].flatMap((d) => Array.from({ length: to - from + 1 }, (_, i) => ({ direction_id: d, from_stop_id: `s${from + i}`, to_stop_id: `s${from + i + 1}` }))) }) as DisruptionRow;

describe("markDisrupted", () => {
  // Green B on 4 Dec: the alert's list covers 12 stretches, the segment rows flag only the last one.
  const rows = [...Array.from({ length: 22 }, (_, i) => row(i + 1, 0, i === 11)), ...Array.from({ length: 22 }, (_, i) => row(i + 1, 1))];
  it("outlines every stretch the alert covers, not only the flagged one", () => {
    expect(disruptedStretches(orderedSegments(rows, 0))).toHaveLength(1);
    expect(disruptedStretches(orderedSegments(rows, 0))[0]).toMatchObject({ start: 11, end: 11 });
    const marked = markDisrupted(rows, [alert(1, 12)]);
    const st = disruptedStretches(orderedSegments(marked, 0));
    expect(st).toHaveLength(1);
    expect(st[0]).toMatchObject({ start: 0, end: 11, from: "S1", to: "S13" });
    expect(orderedSegments(marked, 0).filter((s) => s.row.disrupted)).toHaveLength(12);
    // both directions, since the alert lists both
    expect(marked.filter((r) => r.direction_id === 1 && r.disrupted)).toHaveLength(12);
  });
  it("only adds: a flagged stretch outside the alert's list stays flagged", () => {
    const marked = markDisrupted(rows, [alert(1, 3)]);
    expect(marked.filter((r) => r.direction_id === 0 && r.disrupted).map((r) => r.segment_order)).toEqual([1, 2, 3, 12]);
  });
  it("ignores an alert that is not active, and does not touch the rows when there is none", () => {
    expect(markDisrupted(rows, [alert(1, 12, false)])).toBe(rows);
    expect(markDisrupted(rows, null)).toBe(rows);
    expect(markDisrupted(rows, [])).toBe(rows);
  });
  it("two runs split by an unaffected stretch stay two stretches (Green D)", () => {
    const marked = markDisrupted(rows, [alert(3, 5), alert(8, 9)]);
    expect(disruptedStretches(orderedSegments(marked, 0)).map((s) => [s.start, s.end])).toEqual([[2, 4], [7, 8], [11, 11]]);
  });
});
