// What the interactive network needs per segment, as plain serialisable strings and numbers built
// from the API's own segment rows (nothing is recomputed: the state is the API's class, the
// figures are its fields). Pure, so it is tested without a browser.

import { covText } from "./coverage";
import { STATE_LABEL, type SegmentState } from "./health";
import type { Seg, StretchPart } from "./network";

export type SegWindow = {
  state: SegmentState;
  stateWord: string;
  /** "84% of gaps within the band", or null for a withheld segment: no digits of a withheld value. */
  value: string | null;
  coverage: string;
  /** Headways behind the figure. */
  n: number;
  disrupted: boolean;
  /** Why it is withheld, as exported. */
  why: string | null;
};

export type NetSeg = {
  id: string;
  name: string;
  state: SegmentState;
  disrupted: boolean;
  w24: SegWindow;
  /** The 7-day figure of the same stretch, only when the API published one. */
  w7: SegWindow | null;
};

export type NetLine = {
  line: string;
  name: string;
  segs: NetSeg[];
  /** Index ranges of disrupted runs, with the alert text, and the stations at the two ends of the run. */
  stretches: { start: number; end: number; label: string; from?: string; to?: string; parts?: StretchPart[] }[];
  /** First and last station of the drawn path, printed under the row. */
  termini: [string, string] | null;
};

/** What one alert outlines on one line: each run of stretches, from station to station. */
export type BannerLine = { name: string; ranges: { where: string | null; from: string | null; to: string | null; count: number }[]; count: number };
export type BannerGroup = { text: string; lines: BannerLine[]; count: number };

/**
 * One banner entry per distinct alert text, naming every line it covers and what is outlined on each
 * (the runs of stretches, with their end stations): the same alert on four Green branches is said once.
 * Order follows the lines' fixed order.
 */
export function bannerGroups(lines: NetLine[]): BannerGroup[] {
  const out: BannerGroup[] = [];
  for (const ln of lines) {
    for (const st of ln.stretches) {
      let g = out.find((x) => x.text === st.label);
      if (!g) out.push((g = { text: st.label, lines: [], count: 0 }));
      let bl = g.lines.find((x) => x.name === ln.name);
      if (!bl) g.lines.push((bl = { name: ln.name, ranges: [], count: 0 }));
      const n = st.end - st.start + 1;
      // each part (a branch's run, the trunk's) is its own entry; a stretch with no parts is one run
      for (const pt of st.parts?.length ? st.parts : [{ where: null, from: st.from ?? null, to: st.to ?? null, count: n }]) bl.ranges.push(pt);
      bl.count += n;
      g.count += n;
    }
  }
  return out;
}

/** "Green Line B, C, D and E": line names that share a prefix say it once. */
export function joinNames(names: string[]): string {
  if (names.length < 2) return names[0] ?? "";
  const cut = (n: string) => n.lastIndexOf(" ");
  const prefix = names[0]!.slice(0, cut(names[0]!));
  const shared = prefix !== "" && names.every((n) => cut(n) > 0 && n.slice(0, cut(n)) === prefix);
  const parts = shared ? names.map((n) => n.slice(cut(n) + 1)) : names;
  const list = parts.length === 2 ? parts.join(" and ") : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
  return shared ? `${prefix} ${list}` : list;
}

export function windowOf(s: Seg): SegWindow {
  const r = s.row;
  return {
    state: s.state,
    stateWord: STATE_LABEL[s.state],
    value: s.state === "withheld" || r.pct_within_band == null ? null : `${Math.round(r.pct_within_band)}% of gaps within the band`,
    coverage: covText(r.coverage_pct, false, "gaps"),
    n: r.n_headways,
    disrupted: r.disrupted,
    why: r.withheld_reason,
  };
}

const pairKey = (s: Seg) => `${s.row.from_stop_id}>${s.row.to_stop_id}`;

/** Segments of one line with the 7-day figure of each when the 7-day rows contain the same stretch. */
export function netSegs(day: Seg[], week: Seg[] | null): NetSeg[] {
  const w7 = new Map((week ?? []).map((s) => [pairKey(s), s]));
  return day.map((s) => {
    const seven = w7.get(pairKey(s));
    return {
      id: pairKey(s),
      name: `${s.row.from_stop_name} to ${s.row.to_stop_name}`,
      state: s.state,
      disrupted: s.row.disrupted,
      w24: windowOf(s),
      w7: seven ? windowOf(seven) : null,
    };
  });
}

/** The line that holds `from`'s position in `lines`, one step `by` away, or the same one at the ends. */
export function neighbourLine(count: number, from: number, by: -1 | 1): number {
  return Math.min(count - 1, Math.max(0, from + by));
}

/** Where arrow keys go inside a line: [-1, +1] steps, Home and End, clamped, never wrapping. */
export function moveWithin(key: string, index: number, count: number): number | null {
  switch (key) {
    case "ArrowRight":
      return Math.min(count - 1, index + 1);
    case "ArrowLeft":
      return Math.max(0, index - 1);
    case "Home":
      return 0;
    case "End":
      return count - 1;
    default:
      return null;
  }
}

/** The same relative position in another line of a different length (Up and Down between lines). */
export function sameFraction(index: number, from: number, to: number): number {
  if (to <= 1 || from <= 1) return 0;
  return Math.round((index / (from - 1)) * (to - 1));
}
