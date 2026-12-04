import Link from "next/link";
import { LineBadge } from "@/components/LineBadge";
import { CoverageBadge, DisruptionPill, MeasuredButton, StopsSkippedChip, Withheld } from "@/components/trust";
import { coverageKindOf } from "@/lib/coverage";
import { LINE_STYLE, lineName } from "@/lib/lines";
import { formatValue, shown, type Cell } from "@/lib/map";
import { disruptionLabel } from "@/lib/network";
import type { LineStat } from "@/lib/site-data";
import { UNAVAILABLE_TEXT } from "@/lib/map";

/** `header` is the alert text when the API has it; `skipped` is the inferred fallback and only set without one. */
export type CardChips = { disrupted: boolean; header: string | null; skipped: boolean };

/** A figure already published for the card (the 10 to 20 minute countdown error); the row exists only when it passes the display rule. */
export type CardSecondary = { label: string; cell: Cell };

function Figure({ stat }: { stat: LineStat }) {
  const s = shown(stat.cell);
  const kind = coverageKindOf(stat.k);
  if (s.kind === "value") {
    return (
      <span className="flex w-full flex-col items-start gap-2" data-testid="metric">
        <span className="num text-[2.5rem] font-bold leading-10 text-fg" data-testid="figure">{formatValue(s.value, "pct0")}</span>
        <CoverageBadge coverage={s.coverage} kind={kind} variant="track" />
      </span>
    );
  }
  return (
    <span className="flex w-full flex-col items-start gap-2" data-testid="metric">
      <span aria-hidden="true" className="num text-[2.5rem] font-bold leading-10 text-muted">—</span>
      {s.kind === "withheld" ? (
        <>
          <Withheld coverage={s.coverage} reason={s.reason} kind={kind} badge />
          <CoverageBadge coverage={s.coverage} kind={kind} variant="track" />
        </>
      ) : (
        <span data-testid="unavailable" className="text-xs text-muted">{UNAVAILABLE_TEXT}</span>
      )}
    </span>
  );
}

/**
 * Fixed order, never sorted by value. The card is one link to the line page (its name is the link,
 * stretched over the card); the disruption pill and the "How this was measured" button sit above
 * the stretched link as their own controls, so nothing interactive is nested in the link. The
 * figure is ink, never coloured by how well the line did; the line colour is only the top bar.
 * Hover changes only border and background; focus draws a 3 px ring. Rows on a phone, a 4 x 2
 * grid from `lg`.
 */
export function LineCards({ cards }: { cards: { stat: LineStat; chips: CardChips; secondary?: CardSecondary | null }[] }) {
  return (
    <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-label="Lines">
      {cards.map(({ stat, chips, secondary }) => {
        const info = { k: stat.k, line: stat.line, n: stat.n, window: "last_24h", label: `${lineName(stat.line)}: ${stat.label.toLowerCase()}` };
        const sec = secondary ? shown(secondary.cell) : null;
        return (
          <li key={stat.line} className="line-card relative flex flex-col rounded-xl bg-tint sm:min-h-[264px]" data-testid="line-card">
            <span aria-hidden="true" className="line-card-bar" style={{ background: LINE_STYLE[stat.line]?.fill }} />
            <div className="line-card-link relative flex flex-col gap-3 rounded-xl border border-transparent p-5 pt-6 max-sm:grid max-sm:grid-cols-[minmax(0,1fr)_auto] max-sm:gap-x-4 max-sm:gap-y-1 max-sm:p-4 max-sm:pt-5">
              <div className="flex items-center gap-3">
                <LineBadge line={stat.line} size={32} />
                <h3 className="text-base font-semibold leading-tight">
                  <Link href={`/lines/${stat.line}`} className="line-card-anchor text-fg no-underline">{lineName(stat.line)}</Link>
                </h3>
              </div>
              <p className="label-caps -mb-1 max-sm:mb-0">{stat.label}</p>
              <div className="max-sm:col-start-2 max-sm:row-span-2 max-sm:row-start-1 max-sm:self-center"><Figure stat={stat} /></div>
              {secondary && sec?.kind === "value" ? (
                <p className="flex items-baseline justify-between gap-3 border-t border-hairline pt-2 text-sm max-sm:col-span-2" data-testid="card-secondary">
                  <span className="min-w-0 text-muted">{secondary.label}</span>
                  <span className="num whitespace-nowrap font-semibold">{formatValue(sec.value, "s20")}</span>
                </p>
              ) : null}
            </div>
            <div className="flex min-w-0 flex-col items-start gap-1.5 px-5 pb-1 empty:hidden max-sm:px-4">
              {chips.disrupted ? <DisruptionPill label={disruptionLabel(chips.header, false).text} /> : null}
              {chips.skipped ? <StopsSkippedChip /> : null}
            </div>
            <div className="px-4 pb-2 empty:hidden">
              <MeasuredButton cell={stat.cell} unit="pct0" info={info} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}
