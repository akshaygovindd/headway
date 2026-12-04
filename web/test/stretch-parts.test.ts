import { describe, expect, it } from "vitest";
import { disruptedStretches, markDisrupted, orderedSegments, stretchParts } from "@/lib/network";
import type { DisruptionRow, SegmentRow } from "@/lib/types";

const seg = (order: number, from: string, to: string, disrupted = false): SegmentRow =>
  ({ direction_id: 0, segment_order: order, from_stop_id: from, to_stop_id: to, from_stop_name: from.toUpperCase(), to_stop_name: to.toUpperCase(), disrupted, health: "even", pct_within_band: 90, withheld_reason: null }) as unknown as SegmentRow;

// A forked line like Red at JFK/UMass ("J"): trunk A-B-J, branch one J-S-X, branch two J-N-Y.
const fork = (flags: string[] = []) =>
  [seg(1, "a", "b"), seg(2, "b", "j"), seg(3, "j", "s"), seg(4, "s", "x"), seg(5, "j", "n"), seg(6, "n", "y")].map((r) => ({ ...r, disrupted: flags.includes(`${r.from_stop_id}>${r.to_stop_id}`) }));

describe("stretchParts: a stretch split by branch", () => {
  it("lists the trunk and each branch's run on their own, each station to station", () => {
    const rows = fork(["b>j", "j>s", "s>x", "j>n"]);
    const segs = orderedSegments(rows, 0);
    const st = disruptedStretches(segs);
    expect(st).toHaveLength(1);
    expect(st[0]).toMatchObject({ from: "B", to: "N", start: 1, end: 4 }); // the old label: first station to last of the row
    expect(stretchParts(rows, segs, st[0]!)).toEqual([
      { where: "trunk", from: "B", to: "J", count: 1 },
      { where: "X branch", from: "J", to: "X", count: 2 },
      { where: "Y branch", from: "J", to: "N", count: 1 },
    ]);
  });

  it("the parts add up to the stretch", () => {
    const rows = fork(["b>j", "j>s", "s>x", "j>n"]);
    const segs = orderedSegments(rows, 0);
    const st = disruptedStretches(segs)[0]!;
    expect(stretchParts(rows, segs, st).reduce((n, p) => n + p.count, 0)).toBe(st.end - st.start + 1);
  });

  it("a run on one branch only is one part named for that branch", () => {
    const rows = fork(["j>s", "s>x"]);
    const segs = orderedSegments(rows, 0);
    expect(stretchParts(rows, segs, disruptedStretches(segs)[0]!)).toEqual([{ where: "X branch", from: "J", to: "X", count: 2 }]);
  });

  it("a plain line (no fork) gives one part with no place", () => {
    const rows = [seg(1, "a", "b"), seg(2, "b", "c", true), seg(3, "c", "d", true), seg(4, "d", "e")];
    const segs = orderedSegments(rows, 0);
    expect(stretchParts(rows, segs, disruptedStretches(segs)[0]!)).toEqual([{ where: null, from: "B", to: "D", count: 2 }]);
  });

  it("works on the rows an alert marked", () => {
    const alert = { is_active: true, segments: [{ direction_id: 0, from_stop_id: "j", to_stop_id: "s" }, { direction_id: 0, from_stop_id: "s", to_stop_id: "x" }] } as unknown as DisruptionRow;
    const rows = markDisrupted(fork(), [alert]);
    const segs = orderedSegments(rows, 0);
    expect(stretchParts(rows, segs, disruptedStretches(segs)[0]!)).toEqual([{ where: "X branch", from: "J", to: "X", count: 2 }]);
  });
});
