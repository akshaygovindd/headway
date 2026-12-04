// The home page's one-glance verdict, chosen from the figures the API already published for the
// line cards. Nothing here is a metric: it picks the highest and the lowest shown primary figure
// within each kind of line, and reports the middle of the coverage figures printed beside them.
// Heavy rail (Red, Orange, Blue) is judged on spacing and light rail (Green, Mattapan) on on-time
// arrival, so the two are never compared with each other: each kind has its own best and lowest.

import { shown, type Cell } from "./map";

export type VerdictInput = { line: string; kind: "heavy" | "light"; cell: Cell; label: string };
export type VerdictFigure = { line: string; value: number; coverage: number; label: string };
/** `worst` is null when only one line of the kind has a shown figure: there is nothing to compare it with. */
export type RailVerdict = { best: VerdictFigure; worst: VerdictFigure | null; n: number };
export type Verdict = {
  heavy: RailVerdict | null;
  light: RailVerdict | null;
  /** The middle of the published coverage figures of the shown lines. */
  medianCoverage: number;
  shown: number;
  total: number;
};

export function median(xs: number[]): number {
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m]! : (s[m - 1]! + s[m]!) / 2;
}

function rail(figs: VerdictFigure[]): RailVerdict | null {
  if (!figs.length) return null;
  // Ties keep the fixed line order (the first line in the list wins).
  const best = figs.reduce((a, b) => (b.value > a.value ? b : a));
  const worst = figs.length > 1 ? figs.reduce((a, b) => (b.value < a.value ? b : a)) : null;
  return { best, worst, n: figs.length };
}

/** Null when no line has a shown figure (the strip then says nothing rather than guess). */
export function verdictOf(lines: VerdictInput[]): Verdict | null {
  const figs: (VerdictFigure & { kind: "heavy" | "light" })[] = [];
  for (const l of lines) {
    const s = shown(l.cell);
    if (s.kind === "value") figs.push({ line: l.line, kind: l.kind, value: s.value, coverage: s.coverage, label: l.label });
  }
  if (!figs.length) return null;
  return {
    heavy: rail(figs.filter((f) => f.kind === "heavy")),
    light: rail(figs.filter((f) => f.kind === "light")),
    medianCoverage: median(figs.map((f) => f.coverage)),
    shown: figs.length,
    total: lines.length,
  };
}
