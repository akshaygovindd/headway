// Rows for the network diagram and the station strip, from /segments. Pure.

import { segmentState, type SegmentState } from "./health";
import { branchPaths } from "./marey";
import type { DisruptionRow, SegmentRow } from "./types";

export type Seg = { row: SegmentRow; state: SegmentState };

/**
 * One path through a line in one direction: ordered by segment_order. Branches share positions
 * (Red, Green), so a position keeps the first segment seen: the diagram shows the trunk plus one
 * branch, and the line page lists the stop names it drew.
 */
export function orderedSegments(rows: SegmentRow[], direction = 0): Seg[] {
  const seen = new Set<number>();
  return rows
    .filter((r) => r.direction_id === direction)
    .sort((a, b) => a.segment_order - b.segment_order)
    .filter((r) => (seen.has(r.segment_order) ? false : (seen.add(r.segment_order), true)))
    // The shared trunk of a fork can come once per branch under two segment orders (Red's Andrew to
    // JFK/UMass was listed twice in a row): one segment between two stations is one bar.
    .filter((r, i, all) => i === 0 || r.from_stop_name !== all[i - 1]!.from_stop_name || r.to_stop_name !== all[i - 1]!.to_stop_name)
    .map((row) => ({ row, state: segmentState(row) }));
}

export type BranchSegs = { label: string | null; segs: Seg[] };

/**
 * The drawn paths of one direction, one per branch: a plain line gives one path (label null), a
 * forked line (Red at JFK/UMass) gives the trunk plus each branch, labelled by the branch's last
 * stop. A path lists only segments that connect its own consecutive stops, so a branch never starts
 * with the other branch's first stretch.
 */
export function branchSegments(rows: SegmentRow[], direction = 0): BranchSegs[] {
  const paths = branchPaths(rows, direction);
  if (paths.length <= 1) return [{ label: null, segs: orderedSegments(rows, direction) }];
  const byPair = new Map<string, SegmentRow>();
  for (const r of rows) if (r.direction_id === direction) byPair.set(`${r.from_stop_id}>${r.to_stop_id}`, r);
  return paths.map((b) => ({
    label: b.label,
    segs: b.stops
      .slice(1)
      .map((st, i) => byPair.get(`${(b.stops[i] as { id: string }).id}>${st.id}`))
      .filter((r): r is SegmentRow => r != null)
      .map((row) => ({ row, state: segmentState(row) })),
  }));
}

/**
 * Segment rows with `disrupted` also set for every stretch an active alert covers. The API publishes
 * the alert's affected stretches (its informed stations, both directions) in `/disruptions`; the
 * `disrupted` flag on `/segments` can mark fewer (on 4 Dec it flagged one stretch per Green branch
 * while the alert covered 12 on B). Union, never subtraction: a flagged stretch stays flagged.
 */
export function markDisrupted(rows: SegmentRow[], alerts: DisruptionRow[] | null | undefined): SegmentRow[] {
  const covered = new Set<string>();
  for (const a of alerts ?? []) {
    if (!a.is_active) continue;
    for (const g of a.segments ?? []) covered.add(`${g.direction_id}:${g.from_stop_id}:${g.to_stop_id}`);
  }
  if (!covered.size) return rows;
  return rows.map((r) => (!r.disrupted && covered.has(`${r.direction_id}:${r.from_stop_id}:${r.to_stop_id}`) ? { ...r, disrupted: true } : r));
}

export type Stretch = { from: string; to: string; start: number; end: number };

/** One piece of a stretch that lies on one branch (or on the trunk shared by every branch), station to station. */
export type StretchPart = { where: string | null; from: string; to: string; count: number };

/**
 * A stretch split by where it lies. A plain line gives one part. On a forked line (Red at JFK/UMass) the
 * stations every branch shares are the "trunk" and the others belong to the branch ("Ashmont branch"), so
 * the run JFK/UMass to Ashmont is listed apart from Andrew to JFK/UMass, instead of one run from the first
 * station to the last of the row. Consecutive segments in the same place are one part, in the row's order.
 */
export function stretchParts(rows: SegmentRow[], segs: Seg[], st: Stretch, direction = 0): StretchPart[] {
  const pair = (r: SegmentRow) => `${r.from_stop_name}>${r.to_stop_name}`;
  const paths = branchSegments(rows, direction);
  const where = new Map<string, string>();
  if (paths.length > 1) {
    const inPaths = new Map<string, Set<number>>();
    paths.forEach((p, i) => p.segs.forEach((sg) => inPaths.set(pair(sg.row), (inPaths.get(pair(sg.row)) ?? new Set<number>()).add(i))));
    for (const [k, set] of inPaths) where.set(k, set.size === paths.length ? "trunk" : `${paths[[...set][0]!]!.label ?? "branch"} branch`);
  }
  const out: StretchPart[] = [];
  for (const sg of segs.slice(st.start, st.end + 1)) {
    const w = where.get(pair(sg.row)) ?? null;
    const last = out[out.length - 1];
    if (last && last.where === w) {
      last.to = sg.row.to_stop_name;
      last.count += 1;
    } else out.push({ where: w, from: sg.row.from_stop_name, to: sg.row.to_stop_name, count: 1 });
  }
  return out;
}

/** Runs of consecutive disrupted segments, as index ranges into the ordered list. */
export function disruptedStretches(segs: Seg[]): Stretch[] {
  const out: Stretch[] = [];
  let open: Stretch | null = null;
  segs.forEach((s, i) => {
    if (s.row.disrupted) {
      if (open) {
        open.end = i;
        open.to = s.row.to_stop_name;
      } else {
        open = { from: s.row.from_stop_name, to: s.row.to_stop_name, start: i, end: i };
        out.push(open);
      }
    } else {
      open = null;
    }
  });
  return out;
}

export function stateCounts(segs: Seg[]): Record<SegmentState, number> {
  const c: Record<SegmentState, number> = { even: 0, some_bunching: 0, bunched_gaps: 0, withheld: 0 };
  for (const s of segs) c[s.state] += 1;
  return c;
}

/** The first and last station of the drawn path, for "Alewife to Ashmont". */
export function termini(segs: Seg[]): [string, string] | null {
  const a = segs[0];
  const b = segs[segs.length - 1];
  return a && b ? [a.row.from_stop_name, b.row.to_stop_name] : null;
}

/** Plain text only: collapse whitespace and control characters. React escapes it; it is never HTML. */
export function cleanHeader(s: string | null | undefined): string | null {
  if (typeof s !== "string") return null;
  const t = s.replace(/[\u0000-\u001f\u007f]+/g, " ").replace(/\s+/g, " ").trim();
  return t || null;
}

/**
 * The alert header to show for a line: the active alert from /disruptions (it lists active first),
 * else any alert of the window, else the first disrupted segment's `disruption_header`. Null when no
 * text is exported anywhere (the endpoint is missing, or only the last_7d segments are shown).
 */
export function lineDisruptionHeader(alerts: DisruptionRow[] | null | undefined, rows: SegmentRow[] = []): string | null {
  const list = alerts ?? [];
  const pick = list.find((a) => a.is_active && cleanHeader(a.header_text)) ?? list.find((a) => cleanHeader(a.header_text));
  if (pick) return cleanHeader(pick.header_text);
  for (const r of rows) {
    if (r.disrupted) {
      const h = cleanHeader(r.disruption_header);
      if (h) return h;
    }
  }
  return null;
}

export type DisruptionLabel =
  | { kind: "header"; text: string; full: string }
  | { kind: "inferred"; text: string; full: string }
  | { kind: "generic"; text: string; full: string };

export const INFERRED_SKIP_TEXT = "Possible stop skipped (inferred from incidents)";

/**
 * What a chip says. The header text wins; with none, a "stops skipped" threshold on an open
 * incident gives an explicitly inferred label; else the generic words.
 */
export function disruptionLabel(header: string | null, skippedInferred: boolean): DisruptionLabel {
  if (header) return { kind: "header", text: `Service disruption: ${header}`, full: `Service disruption: ${header}` };
  if (skippedInferred) return { kind: "inferred", text: INFERRED_SKIP_TEXT, full: INFERRED_SKIP_TEXT };
  return { kind: "generic", text: "Service disruption", full: "Service disruption" };
}
