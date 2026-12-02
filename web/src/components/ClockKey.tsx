/**
 * The three clocks on the site, said once in the same words everywhere: "data to" (the last hour inside the
 * figures), "exported" (when Headway published them) and "updated" (the header pill: how long ago that was).
 */
export function ClockKey({ dataTo, exported }: { dataTo: string | null; exported: string | null }) {
  return (
    <p className="mt-1 text-xs text-muted" data-testid="clock-key">
      <strong className="font-semibold text-fg">Data to{dataTo ? ` ${dataTo} ET` : ""}</strong> is the last hour inside these figures
      {" \u00b7 "}
      <strong className="font-semibold text-fg">Exported{exported ? ` ${exported} ET` : ""}</strong> is when Headway published them
      {" \u00b7 "}
      <strong className="font-semibold text-fg">Updated</strong> in the header is how long ago that was.
    </p>
  );
}
