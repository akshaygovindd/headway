import { lineName } from "@/lib/lines";
import { shown, type Cell } from "@/lib/map";

export type LineFigure = { line: string; kind: "heavy" | "light"; cell: Cell };
export type LeftOut = { line: string; text: string };

/**
 * Lines whose primary figure (heavy rail: evenly spaced; light rail: on time) is shown under the
 * site's own rule, the same one that decides each line card. Display only: the verdict is `shown`'s.
 * This is not the API's `/v1/lines` summary (reliability-table coverage), see METRICS.md.
 */
export function reportableLines(lines: LineFigure[]): { count: number; total: number; left: LeftOut[] } {
  const left: LeftOut[] = [];
  let count = 0;
  for (const l of lines) {
    const s = shown(l.cell);
    if (s.kind === "value") {
      count += 1;
      continue;
    }
    const what = l.kind === "heavy" ? "spacing figure" : "on-time figure";
    if (s.kind === "withheld") {
      const why = s.coverage != null && s.coverage < 50 ? `${Math.round(s.coverage) >= 50 ? s.coverage.toFixed(1) : Math.round(s.coverage)}% coverage, below 50%` : (s.reason ?? "withheld");
      left.push({ line: l.line, text: `${lineName(l.line)}: ${what} withheld, ${why}` });
    } else {
      left.push({ line: l.line, text: `${lineName(l.line)}: no ${what} available` });
    }
  }
  return { count, total: lines.length, left };
}
