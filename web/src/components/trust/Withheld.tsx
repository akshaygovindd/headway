import { COVERAGE_KINDS, type CoverageKind } from "@/lib/coverage";
import { UNAVAILABLE_TEXT, withheldText } from "@/lib/map";

/** What renders instead of a value that may not be shown. Never contains the value. */
export function Withheld({
  coverage,
  reason,
  block = false,
  short = false,
  kind = "trips",
  badge = false,
}: {
  coverage: number | null | undefined;
  reason?: string | null;
  /** A larger hatched block, for cards. */
  block?: boolean;
  /** "cov." for dense tables. */
  short?: boolean;
  /** What the coverage counts (gaps, arrivals, trips, service hours). */
  kind?: CoverageKind;
  /** Just the badge "Not enough data": the coverage is shown by its own track beside it (line cards). */
  badge?: boolean;
}) {
  if (badge) {
    return (
      <span data-testid="withheld" className="hatch-withheld inline-block rounded px-2 py-0.5 text-xs font-semibold text-[#3A4350]" title={reason ?? undefined}>
        Not enough data
      </span>
    );
  }
  return (
    <span
      data-testid="withheld"
      className={`hatch-withheld inline-block rounded text-sm text-[#3A4350] ${block ? "w-full px-3 py-4 max-sm:max-w-[10rem] max-sm:px-2 max-sm:py-2" : "px-2 py-0.5"}`}
      title={reason ?? undefined}
    >
      {withheldText(coverage, short, COVERAGE_KINDS[kind].noun)}
    </span>
  );
}

/** A value that is missing (API error, no coverage figure): not "withheld", which is only for low coverage. */
export function Unavailable({ block = false }: { block?: boolean }) {
  return (
    <span data-testid="unavailable" className={`inline-block rounded border border-dashed border-line text-sm text-[#3A4350] ${block ? "w-full px-3 py-4" : "px-2 py-0.5"}`}>
      {UNAVAILABLE_TEXT}
    </span>
  );
}
