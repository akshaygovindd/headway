import Link from "next/link";
import { LineBadge } from "@/components/LineBadge";
import { BusIcon } from "@/components/trust";
import { HEALTH_RAMP, STATE_LABEL, type SegmentState } from "@/lib/health";
import { lineName } from "@/lib/lines";
import { cleanHeader, disruptedStretches, stateCounts, type Seg, type Stretch } from "@/lib/network";
import { covText } from "@/lib/coverage";
import { pendingStatus } from "@/lib/map";
import { joinNames, type BannerGroup } from "@/lib/netview";

export function segmentFill(state: SegmentState): string | undefined {
  return state === "withheld" ? undefined : HEALTH_RAMP[state];
}

export function segmentTitle(s: Seg): string {
  const r = s.row;
  const head = `${r.from_stop_name} to ${r.to_stop_name}: ${STATE_LABEL[s.state]}`;
  const more = s.state === "withheld" ? `, ${covText(r.coverage_pct, false, "gaps")}` : `, ${Math.round(r.pct_within_band ?? 0)}% within the band, ${covText(r.coverage_pct, false, "gaps")}`;
  return head + more + (r.disrupted ? " (service disruption)" : "");
}

/** One bar for a segment. Withheld segments are hatched, never filled with a health colour. */
/** Status is never colour alone: solid is even, sparse chevrons some bunching, dense chevrons bunched or gaps, hatch withheld. */
export const STATE_PATTERN: Record<SegmentState, string> = { even: "", some_bunching: "zig-fine", bunched_gaps: "zig-dense", withheld: "hatch-withheld" };

export function SegmentBar({ s, tall = false }: { s: Seg; tall?: boolean }) {
  return (
    <span
      title={segmentTitle(s)}
      data-state={s.state}
      data-disrupted={s.row.disrupted}
      aria-hidden="true"
      className={`block min-w-0 flex-1 rounded-[2px] ${tall ? "h-12" : "h-8"} ${STATE_PATTERN[s.state]}`}
      style={{ backgroundColor: segmentFill(s.state) }}
    />
  );
}

/** The alert text for a stretch (its segments' own header, else the line's), as given; else the stops. */
export function stretchLabel(st: Stretch, segs: Seg[], header: string | null | undefined): string {
  const own = segs.slice(st.start, st.end + 1).map((s) => cleanHeader(s.row.disruption_header)).find(Boolean);
  const text = own ?? header;
  return text ? `Service disruption: ${text}` : `Service disruption: ${st.from} to ${st.to}`;
}

export function RampLegend({ className = "mt-4" }: { className?: string }) {
  const items: { state: SegmentState; text: string }[] = [
    { state: "even", text: "Evenly spaced" },
    { state: "some_bunching", text: "Some bunching" },
    { state: "bunched_gaps", text: "Bunched or gaps" },
    { state: "withheld", text: "Not enough data" },
  ];
  return (
    <div className={className}>
    <ul className="flex flex-wrap gap-x-6 gap-y-1 text-sm max-sm:grid max-sm:grid-cols-2 max-sm:gap-x-3" aria-label="Legend">
      {items.map((x) => (
        <li key={x.state} className="flex items-center gap-1.5">
          <span aria-hidden="true" className={`inline-block h-3 w-6 rounded-[2px] ${STATE_PATTERN[x.state]}`} style={{ backgroundColor: segmentFill(x.state) }} />
          {x.text}
        </li>
      ))}
      <li className="flex items-center gap-1.5">
        <span aria-hidden="true" className="band-disruption inline-block h-3 w-5 rounded-[2px]" />
        Service disruption
      </li>
    </ul>
    <p className="mt-2 text-xs text-muted" data-testid="legend-terms">
      Bunched: trains arrive together · Gap: a long wait. Each state has its own pattern as well as its colour.
    </p>
    </div>
  );
}

/**
 * A disruption said once, above the strips, as one sentence at body size: which lines and how many
 * stretches are outlined below. The alert's own text, and exactly which stretches are outlined on
 * each line (end station to end station), are under "Details".
 */
export function DisruptionBanner({ groups }: { groups: BannerGroup[] }) {
  if (!groups.length) return null;
  return (
    <div className="mb-3 grid gap-2" data-testid="disruption-banner" role="note" aria-label="Service disruptions">
      {groups.map((g) => (
        <div key={g.text} className="band-disruption rounded-lg px-3 py-2 text-base" data-testid="stretch-label">
          <p className="flex items-start gap-2 font-medium">
            <span className="mt-1 shrink-0"><BusIcon /></span>
            <span data-testid="banner-sentence">
              Service disruption on {joinNames(g.lines.map((l) => l.name))}: {g.count} {g.count === 1 ? "stretch is" : "stretches are"} outlined below.
            </span>
          </p>
          <details className="mt-1 pl-6 text-sm" data-testid="banner-details">
            <summary className="cursor-pointer font-semibold underline">Details</summary>
            <p className="mt-1">{g.text}</p>
            <ul className="mt-2 grid gap-0.5" aria-label="What is outlined">
              {g.lines.flatMap((l) =>
                l.ranges.map((r, i) => (
                  <li key={`${l.name}-${i}`}>
                    <strong className="font-semibold">{l.name}{r.where ? `, ${r.where}` : ""}:</strong>{" "}
                    {r.from && r.to ? `${r.from} to ${r.to} (${r.count})` : `${r.count} ${r.count === 1 ? "stretch" : "stretches"}`}
                  </li>
                )),
              )}
            </ul>
            <p className="mt-2 text-xs">Outlined stretches are the ones the alert names, taken from the alert&rsquo;s own list of affected stations; a stretch the data also marked disrupted is outlined too.</p>
          </details>
        </div>
      ))}
    </div>
  );
}
