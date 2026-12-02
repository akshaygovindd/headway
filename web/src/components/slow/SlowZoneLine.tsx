import { covText } from "@/lib/coverage";
import { lineName } from "@/lib/lines";
import type { SegmentRow, SlowSegmentRow } from "@/lib/types";

const SEVERITY_H: Record<string, string> = { minor: "h-6", moderate: "h-8", severe: "h-10" };
// A segment is matched by its two station names, either way round, not by stop id: the line is drawn
// in direction 0 and a slow segment is often seen in direction 1, whose platforms have other stop ids
// (Red Ashmont to Shawmut is 70094 to 70092 in direction 1 and 70091 to 70093 in direction 0). Matching
// ids made "not flagged" appear beside a segment the table below lists as slow (site review, 1 Dec).
export const keyOf = (a: string | null, b: string | null) => [a, b].sort().join("|");

/**
 * One line drawn as its segments in order (direction 0, the trunk plus one branch, as on the line
 * page). A flagged segment is taller by severity and filled dark; a segment flagged but withheld for
 * coverage is hatched; the rest are thin and pale. Never colour alone: every flagged segment is also
 * described in words (screen readers and the table below). Flags in either direction mark the
 * stretch between the same two stops.
 */
export function SlowZoneLine({ line, segments, slow }: { line: string; segments: SegmentRow[]; slow: SlowSegmentRow[] }) {
  const ordered = segments
    .filter((s) => s.direction_id === 0)
    .sort((a, b) => a.segment_order - b.segment_order)
    // a stretch shared by two branches (Red's trunk) is drawn once
    .filter((s, i, all) => all.findIndex((o) => o.from_stop_id === s.from_stop_id && o.to_stop_id === s.to_stop_id) === i);
  const worst = new Map<string, SlowSegmentRow>();
  const rank = (s: SlowSegmentRow) => (s.withheld_reason ? 0 : ({ minor: 1, moderate: 2, severe: 3 } as const)[s.severity ?? "minor"]);
  for (const s of slow) {
    const k = keyOf(s.from_stop_name, s.to_stop_name);
    const cur = worst.get(k);
    if (!cur || rank(s) > rank(cur)) worst.set(k, s);
  }
  const label = `${lineName(line)}: segments in order, slow ones marked`;
  const word = (s: SlowSegmentRow | undefined, from: string, to: string) =>
    !s ? `${from} to ${to}: not flagged` : s.withheld_reason ? `${from} to ${to}: flagged, not enough data (${covText(s.coverage_pct)})` : `${from} to ${to}: ${s.severity} slow segment`;
  return (
    <div data-testid="slow-line" data-line={line}>
      <ol className="flex items-end gap-0.5" aria-label={label}>
        {ordered.map((seg) => {
          const s = worst.get(keyOf(seg.from_stop_name, seg.to_stop_name));
          const cls = !s ? "h-3 bg-line" : s.withheld_reason ? "hatch-withheld h-6" : `${SEVERITY_H[s.severity ?? "minor"]} bg-fg`;
          return (
            <li key={`${seg.from_stop_id}-${seg.to_stop_id}`} className="min-w-1.5 flex-1" data-flag={s ? (s.withheld_reason ? "withheld" : (s.severity ?? "minor")) : "none"}>
              <span aria-hidden="true" title={word(s, seg.from_stop_name, seg.to_stop_name)} className={`block w-full rounded-[2px] ${cls}`} />
              <span className="sr-only">{word(s, seg.from_stop_name, seg.to_stop_name)}</span>
            </li>
          );
        })}
      </ol>
      <p className="mt-1 flex justify-between text-xs text-muted" aria-hidden="true">
        <span>{ordered[0]?.from_stop_name}</span>
        <span>{ordered[ordered.length - 1]?.to_stop_name}</span>
      </p>
    </div>
  );
}
