import Link from "next/link";
import { LineBadge } from "@/components/LineBadge";
import { DisruptionChip, MeasuredButton, MetricFigure, StopsSkippedChip } from "@/components/trust";
import { lineName } from "@/lib/lines";
import { disruptionLabel } from "@/lib/network";
import type { LineStat } from "@/lib/site-data";

/** `header` is the alert text when the API has it; `skipped` is the inferred fallback and only set without one. */
export type CardChips = { disrupted: boolean; header: string | null; skipped: boolean };

/**
 * Fixed order, never sorted by value. The card is one link to the line page (its name is the link,
 * stretched over the card); the "How this was measured" button sits in its own row outside the link,
 * so nothing interactive is nested. Hover changes only border and background; focus draws a 3 px ring.
 * Rows on a phone, a 4 x 2 grid from `lg`.
 */
export function LineCards({ cards }: { cards: { stat: LineStat; chips: CardChips }[] }) {
  return (
    <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-label="Lines">
      {cards.map(({ stat, chips }) => {
        const info = { k: stat.k, line: stat.line, n: stat.n, window: "last_24h", label: `${lineName(stat.line)}: ${stat.label.toLowerCase()}` };
        return (
          <li key={stat.line} className="line-card flex flex-col rounded-xl bg-tint" data-testid="line-card">
            <div className="line-card-link relative flex flex-1 flex-col gap-3 rounded-xl border border-transparent p-6 max-sm:grid max-sm:grid-cols-[minmax(0,1fr)_auto] max-sm:gap-x-4 max-sm:gap-y-1 max-sm:p-4">
              <div className="flex items-center gap-3">
                <LineBadge line={stat.line} size={32} />
                <h3 className="text-base leading-tight">
                  <Link href={`/lines/${stat.line}`} className="line-card-anchor text-fg no-underline">{lineName(stat.line)}</Link>
                </h3>
              </div>
              <p className="text-sm text-muted">{stat.label}</p>
              <div className="max-sm:col-start-2 max-sm:row-span-2 max-sm:row-start-1 max-sm:self-center"><MetricFigure cell={stat.cell} unit="pct0" block k={stat.k} /></div>
              <div className="flex min-w-0 flex-wrap items-center gap-1.5 empty:hidden max-sm:col-span-2">
                {chips.disrupted ? <DisruptionChip open label={disruptionLabel(chips.header, false).text} /> : null}
                {chips.skipped ? <StopsSkippedChip /> : null}
              </div>
            </div>
            <div className="px-5 pb-3 empty:hidden">
              <MeasuredButton cell={stat.cell} unit="pct0" info={info} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}
