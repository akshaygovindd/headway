// The home page's one-glance verdict, chosen from the figures the API already published for the
// line cards. Nothing here is a metric: it picks the highest and the lowest shown primary figure
// (each keeps its own measure: spacing for heavy rail, on time for light rail) and reports the
// middle of the coverage figures printed beside them.

import { shown, type Cell } from "./map";

export type VerdictInput = { line: string; kind: "heavy" | "light"; cell: Cell; label: string };
export type VerdictFigure = { line: string; value: number; coverage: number; label: string };
export type Verdict = {
  best: VerdictFigure;
  worst: VerdictFigure;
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

/** Null when no line has a shown figure (the strip then says nothing rather than guess). */
export function verdictOf(lines: VerdictInput[]): Verdict | null {
  const figs: VerdictFigure[] = [];
  for (const l of lines) {
    const s = shown(l.cell);
    if (s.kind === "value") figs.push({ line: l.line, value: s.value, coverage: s.coverage, label: l.label });
  }
  if (!figs.length) return null;
  // Ties keep the fixed line order (the first line in the list wins).
  const best = figs.reduce((a, b) => (b.value > a.value ? b : a));
  const worst = figs.reduce((a, b) => (b.value < a.value ? b : a));
  return { best, worst, medianCoverage: median(figs.map((f) => f.coverage)), shown: figs.length, total: lines.length };
}
