import { CoverageBadge, Metric } from "@/components/trust";
import { coverageKindOf } from "@/lib/coverage";
import { formatValue, shown, TIMING_FLOOR_S } from "@/lib/map";
import { leftOutText } from "@/lib/definitions";
import { lineName } from "@/lib/lines";
import type { Cell } from "@/lib/map";
import type { AccuracyRow, ActualRow, HeadwayRow } from "@/lib/types";

const cell = (r: { coverage_pct: number | null; withheld_reason: string | null } | undefined, v: number | null | undefined): Cell =>
  r ? { value: v ?? null, coverage_pct: r.coverage_pct, withheld_reason: r.withheld_reason } : { value: null, coverage_pct: null };

/**
 * The sentence under the primary figure, built only from figures the API published for the line
 * (nothing is judged or computed here): what the number means in words, or why there is none.
 */
export function verdictSentence({ heavy, window, h, a }: { heavy: boolean; window: "last_24h" | "last_7d"; h: HeadwayRow | undefined; a: ActualRow | undefined }): string {
  const span = window === "last_24h" ? "last 24 hours" : "last 7 days";
  const c = heavy ? cell(h, h?.pct_within_band) : cell(a, a?.pct_on_time_window);
  const s = shown(c);
  if (s.kind === "withheld") {
    return `Not enough data to say how this line did: ${s.coverage == null ? "too little" : `only ${Math.round(s.coverage)}%`} of what the timetable plans was observed, under the 50% minimum.`;
  }
  if (s.kind === "unavailable") return "No figure is published for this line right now.";
  if (!heavy) return `${formatValue(s.value, "pct0")} of arrivals in the ${span} were on time against the timetable.`;
  const b = shown(cell(h, h?.pct_bunched));
  const g = shown(cell(h, h?.pct_gap));
  const rest = [b.kind === "value" ? `${formatValue(b.value, "pct0")} bunched` : null, g.kind === "value" ? `${formatValue(g.value, "pct0")} were gaps` : null].filter(Boolean);
  return `Of the gaps between trains in the ${span}, ${formatValue(s.value, "pct0")} were evenly spaced${rest.length ? `, ${rest.join(" and ")}` : ""}.`;
}

/**
 * Key numbers, each a button. Heavy rail leads with spacing; light rail leads with on time. The
 * primary figure has its sentence and its coverage under it; the smaller tiles show bare values and
 * the coverage of the other two families is printed once under them, not in every tile.
 */
export function KeyNumbers({
  line,
  heavy,
  window,
  h,
  a,
  acc,
  leftOut,
}: {
  line: string;
  heavy: boolean;
  window: "last_24h" | "last_7d";
  h: HeadwayRow | undefined;
  a: ActualRow | undefined;
  acc: AccuracyRow | undefined;
  /** Headways left out because our own capture had a gap, summed over the line. Null when unknown. */
  leftOut?: number | null;
}) {
  const nm = lineName(line);
  const ex = leftOutText(leftOut ?? null, "headways");
  const hi = { line, n: h?.n_observations, window, excluded: ex };
  const tiles: { key: string; label: string; body: React.ReactNode }[] = [
    {
      key: "within",
      label: "Evenly spaced",
      body: <Metric size={heavy ? "xl" : "lg"} bare={!heavy} cell={cell(h, h?.pct_within_band)} unit="pct0" info={{ ...hi, k: "within_band", label: `${nm}: evenly spaced` }} />,
    },
    {
      key: "bunched",
      label: "Bunched",
      body: <span data-testid="bunched-value"><Metric size="lg" bare cell={cell(h, h?.pct_bunched)} unit="pct0" info={{ ...hi, k: "bunched", label: `${nm}: bunched` }} /></span>,
    },
    {
      key: "gaps",
      label: "Gaps",
      body: <span data-testid="gaps-value"><Metric size="lg" bare cell={cell(h, h?.pct_gap)} unit="pct0" info={{ ...hi, k: "gap", label: `${nm}: gaps` }} /></span>,
    },
    {
      key: "ontime",
      label: heavy ? "On time (secondary)" : "On time",
      body: <Metric size={heavy ? "lg" : "xl"} bare={heavy} cell={cell(a, a?.pct_on_time_window)} unit="pct0" info={{ line, n: a?.n_observations, window, excluded: leftOutText(null), k: "on_time", label: `${nm}: on time` }} />,
    },
    {
      key: "countdown",
      label: "Countdown error, 0–5 min ahead",
      body: (
        <span className="flex flex-col items-start gap-1">
          <Metric size="lg" bare cell={cell(acc, acc?.median_abs_error_s)} unit="s20" info={{ line, n: acc?.n_observations, window, k: "accuracy", label: `${nm}: median countdown error, 0-5 min ahead` }} />
          {(() => {
            const sh = shown(cell(acc, acc?.median_abs_error_s));
            return sh.kind === "value" && sh.value <= TIMING_FLOOR_S ? <span className="text-xs text-muted" data-testid="floor-tile-note">&ldquo;~{TIMING_FLOOR_S} s&rdquo; means {TIMING_FLOOR_S} seconds or better.</span> : null;
          })()}
        </span>
      ),
    },
  ];
  const order = heavy ? tiles : [tiles[3], tiles[0], tiles[1], tiles[2], tiles[4]];
  // Coverage of the figures that are not the primary one, each family once.
  const others = [
    heavy ? null : { label: "Spacing, bunched and gaps", coverage: h?.coverage_pct, kind: coverageKindOf("within_band") },
    heavy ? { label: "On time", coverage: a?.coverage_pct, kind: coverageKindOf("on_time") } : null,
    { label: "Countdown error", coverage: acc?.coverage_pct, kind: coverageKindOf("accuracy") },
  ].filter((x): x is NonNullable<typeof x> => x != null);
  return (
    <div data-testid="key-numbers-block">
      <dl className="grid grid-cols-1 gap-4 min-[480px]:grid-cols-2 lg:grid-cols-4" data-testid="key-numbers">
        {order.map((t, i) => (
          <div key={t!.key} className={i === 0 ? "rounded-xl bg-tint p-6 min-[480px]:col-span-2 lg:col-span-4" : "rounded-xl bg-tint p-4"} data-primary={i === 0 ? "true" : undefined}>
            <dt className="label-caps mb-1">{t!.label}</dt>
            <dd>
              {t!.body}
              {i === 0 ? <span className="mt-2 block max-w-[40rem] text-base text-fg" data-testid="verdict-sentence">{verdictSentence({ heavy, window, h, a })}</span> : null}
            </dd>
          </div>
        ))}
      </dl>
      <ul className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-sm" aria-label="Coverage of the other figures" data-testid="other-coverage">
        {others.map((o) => (
          <li key={o.label} className="flex items-center gap-2"><span className="text-muted">{o.label}:</span><CoverageBadge coverage={o.coverage} kind={o.kind} /></li>
        ))}
      </ul>
    </div>
  );
}
