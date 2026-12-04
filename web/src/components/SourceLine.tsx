/**
 * The line under a chart or table: where its numbers come from and the real period they cover
 * ("Source: Headway API /v1/slo \u00b7 Dec 3, 22:00 to Dec 4, 22:00 ET"). The period is built from the
 * export's own as-of time, never typed by hand. `className` lets the 24 hour and 7 day copies of a
 * section carry their own line (the window toggle hides one of them).
 */
export function SourceLine({ source, window, className = "" }: { source: string; window: string; className?: string }) {
  return (
    <p className={`source-line mt-2 text-xs text-muted ${className}`} data-testid="source-line">
      Source: {source} &middot; {window}
    </p>
  );
}
