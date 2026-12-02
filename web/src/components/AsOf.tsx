import { MetricPopover } from "@/components/MetricPopover";
import { Freshness, StaleBanner } from "@/components/trust";
import { DataPill } from "@/components/trust/DataPill";
import { getApi } from "@/lib/api";
import { UNAVAILABLE_TEXT } from "@/lib/map";
import { hhmmET } from "@/lib/time";
import type { MetaData } from "@/lib/types";

/** The one "as of" for every page, from /v1/meta. The age beside it is worked out in the browser. */
export async function AsOf() {
  const meta = await getApi<MetaData>("/meta");
  if (!meta.ok) return <p className="text-xs text-muted" data-testid="as-of">{UNAVAILABLE_TEXT}</p>;
  const { metrics_as_of, exported_at } = meta.body.freshness;
  const t = hhmmET(metrics_as_of);
  return (
    <p className="text-xs text-muted" data-testid="as-of">
      Data as of {t ? `${t} ET` : "unknown"} · <Freshness exportedAt={exported_at} />
    </p>
  );
}

/** The site-wide stale-data notice, from the same /v1/meta export time as the as-of line. */
export async function StaleNotice() {
  const meta = await getApi<MetaData>("/meta");
  // No answer from /v1/meta: the age cannot be known, which the rule calls unavailable.
  return <StaleBanner exportedAt={meta.ok ? meta.body.freshness.exported_at : null} />;
}

/** The "How this was measured" dialog, given the export's provenance from the same /v1/meta. */
export async function PopoverHost() {
  const meta = await getApi<MetaData>("/meta");
  return <MetricPopover provenance={meta.ok ? meta.body.data.provenance : undefined} />;
}

/** The header's status pill: the export age under the shared freshness rule, unavailable when /v1/meta is. */
export async function DataStatus() {
  const meta = await getApi<MetaData>("/meta");
  return <DataPill exportedAt={meta.ok ? meta.body.freshness.exported_at : null} />;
}
