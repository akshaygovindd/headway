import { coverageKindOf } from "@/lib/coverage";
import { formatValue, round, shown, TIMING_FLOOR_S, type Cell, type Unit } from "@/lib/map";
import { CoverageBadge } from "./CoverageBadge";
import { Unavailable, Withheld } from "./Withheld";

/** What the "How this was measured" popover needs beyond the cell itself. */
export type MetricInfo = {
  /** Key into lib/definitions.ts. */
  k?: string;
  line?: string;
  /** Observations behind the number. */
  n?: number | null;
  window?: string;
  /** Plain words: what was left out of this number. */
  excluded?: string;
  /** Overrides the definition's label, e.g. "Within 60 s at 0-5 min". */
  label?: string;
};

/**
 * The only way a number reaches the page: a value renders as a button that opens the "How this
 * was measured" popover, with its coverage glyph under it; a withheld value renders the hatched
 * Withheld text and no digits of the value. The popover host (MetricPopover) listens for clicks.
 */
export function Metric({
  cell,
  unit,
  info,
  size = "md",
  block = false,
  long = false,
  bare = false,
}: {
  cell: Cell;
  unit: Unit;
  info?: MetricInfo;
  size?: "md" | "lg" | "xl";
  /** A shown value without its own coverage line: the coverage is printed once, elsewhere (key numbers). A withheld value still says why. */
  bare?: boolean;
  /** A withheld value fills its container with the hatch block. */
  block?: boolean;
  /** Coverage in words even at the small size (the default small size is for tables and says "cov."). */
  long?: boolean;
}) {
  const s = shown(cell);
  const short = size === "md" && !long;
  const kind = coverageKindOf(info?.k);
  if (s.kind === "unavailable") {
    return (
      <span className={block ? "flex min-w-0 flex-1 sm:block" : "inline-flex"} data-testid="metric">
        <Unavailable block={block} />
      </span>
    );
  }
  if (s.kind !== "value") {
    return (
      <span className={block ? "flex min-w-0 flex-1 sm:block" : "inline-flex"} data-testid="metric">
        <Withheld coverage={s.coverage} reason={s.reason} block={block} short={short} kind={kind} />
      </span>
    );
  }
  return (
    <span className="inline-flex flex-col items-start gap-0.5" data-testid="metric">
      <button
        type="button"
        className={`metric-btn tabular-nums ${size === "xl" ? "text-4xl font-semibold leading-10 sm:text-5xl sm:leading-[3.25rem]" : size === "lg" ? "text-3xl font-extrabold" : "text-lg font-semibold"}`}
        data-k={info?.k ?? "generic"}
        data-line={info?.line}
        data-n={info?.n ?? undefined}
        data-win={info?.window}
        data-ex={info?.excluded}
        data-cov={s.coverage}
        data-label={info?.label}
        data-value={formatValue(s.value, unit)}
        data-floor={unit === "s20" && s.value <= TIMING_FLOOR_S ? String(round(s.value, 1)) : undefined}
        aria-haspopup="dialog"
      >
        {formatValue(s.value, unit)}
      </button>
      {bare ? null : <CoverageBadge coverage={s.coverage} short={short} kind={kind} />}
    </span>
  );
}

/**
 * A count of Headway's own runs and checks. These have no coverage figure (they are not train
 * observations), so there is no glyph; the popover says so. Still a button, like every number.
 */
export function OwnMetric({ value, unit, info, size = "md" }: { value: number; unit: Unit; info?: MetricInfo; size?: "md" | "lg" }) {
  return (
    <button
      type="button"
      className={`metric-btn tabular-nums ${size === "lg" ? "text-3xl font-extrabold" : "text-lg font-semibold"}`}
      data-testid="own-metric"
      data-k={info?.k ?? "generic"}
      data-line={info?.line}
      data-n={info?.n ?? undefined}
      data-win={info?.window}
      data-ex={info?.excluded}
      data-label={info?.label}
      data-value={formatValue(value, unit)}
      aria-haspopup="dialog"
    >
      {formatValue(value, unit)}
    </button>
  );
}

/**
 * The same figure as `Metric` without being a control, for places where the surrounding element is
 * already a link (a line card): the value in large type with its coverage, or the withheld block.
 * The popover is then opened from a separate `MeasuredButton`, never from inside the link.
 */
export function MetricFigure({ cell, unit, block = false, k }: { cell: Cell; unit: Unit; block?: boolean; k?: string }) {
  const s = shown(cell);
  const kind = coverageKindOf(k);
  if (s.kind === "unavailable") return <span className="flex min-w-0 flex-1 sm:block" data-testid="metric"><Unavailable block={block} /></span>;
  if (s.kind !== "value") return <span className="flex min-w-0 flex-1 sm:block" data-testid="metric"><Withheld coverage={s.coverage} reason={s.reason} block={block} kind={kind} /></span>;
  return (
    <span className="inline-flex flex-col items-start gap-1" data-testid="metric">
      <span className="font-display text-[2.25rem] font-bold leading-10 tabular-nums sm:text-5xl sm:leading-[3.25rem]" data-testid="figure">{formatValue(s.value, unit)}</span>
      <CoverageBadge coverage={s.coverage} kind={kind} />
    </span>
  );
}

/**
 * The popover control for a figure that is not itself a button (see MetricFigure). A shown value
 * opens "How this was measured"; a withheld one opens the same sheet with its "Why there is no figure" section,
 * so the reason is one press away on a card as well as in the hatched block.
 */
export function MeasuredButton({ cell, unit, info }: { cell: Cell; unit: Unit; info?: MetricInfo }) {
  const s = shown(cell);
  if (s.kind === "unavailable") return null;
  const withheld = s.kind === "withheld";
  return (
    <button
      type="button"
      className="metric-btn tap text-sm"
      data-k={info?.k ?? "generic"}
      data-line={info?.line}
      data-n={info?.n ?? undefined}
      data-win={info?.window}
      data-ex={info?.excluded}
      data-cov={s.coverage ?? undefined}
      data-label={info?.label}
      data-value={s.kind === "value" ? formatValue(s.value, unit) : undefined}
      data-withheld={withheld ? "1" : undefined}
      data-why={withheld ? (s.reason ?? undefined) : undefined}
      aria-haspopup="dialog"
    >
      {withheld ? "Why there is no figure" : "How this was measured"}
    </button>
  );
}
