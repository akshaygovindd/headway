import type { Metadata } from "next";
import { pageMeta } from "@/lib/site";
import { Card, ErrorState, PageHeader } from "@/components/ui";
import { getApi } from "@/lib/api";
import { docUrl } from "@/lib/definitions";
import { methodologyUrl } from "@/lib/map";
import type { MetricDef } from "@/lib/types";

export const revalidate = 300;
export const metadata: Metadata = pageMeta("How we measure", "Definitions of every Headway metric, the minimum-coverage rule and how freshness is reported.", "/how-we-measure");

export default async function HowWeMeasure() {
  const r = await getApi<MetricDef[]>("/metrics");
  return (
    <>
      <PageHeader
        title="How we measure"
        intro="Each figure on this site has a written definition. Headway approximates MBTA service from public feeds; it is not an official MBTA measure."
      />
      <div className="grid gap-4">
        <Card title="Words used on this site">
          <dl className="grid gap-3 text-sm sm:grid-cols-[10rem_1fr]" data-testid="glossary">
            <dt className="font-semibold">Headway</dt><dd>The gap between one train and the next on the same line and direction.</dd>
            <dt className="font-semibold">Evenly spaced</dt><dd>The gap is close to what the timetable plans (between half and one and a half times as long).</dd>
            <dt className="font-semibold">Bunched</dt><dd>Two trains arrive almost together, so the gap is much shorter than planned.</dd>
            <dt className="font-semibold">Gap</dt><dd>A long wait: the gap is much longer than planned.</dd>
            <dt className="font-semibold">Coverage</dt><dd>The share of scheduled trips Headway could observe in the period (&ldquo;86% of trips observed&rdquo;).</dd>
            <dt className="font-semibold">Not enough data</dt><dd>Under half of the trips were observed, so the figure is withheld rather than guessed.</dd>
            <dt className="font-semibold">~20 s</dt><dd>20 seconds or better: Headway&rsquo;s own timing cannot resolve smaller prediction errors.</dd>
          </dl>
        </Card>
        <Card title="The coverage rule">
          <p>
            {r.ok
              ? r.body.coverage.rule
              : "A value from a row whose coverage is under 50% is withheld: shown as not enough data, with the coverage next to it."}
          </p>
          <p className="mt-2 text-sm text-muted">
            Coverage is the share of scheduled trips Headway could observe in the period.
          </p>
        </Card>
        <Card title="What is verified">
          <p>
            Each capability has one status level, a last-verified date and a link to its evidence in{" "}
            <a href={docUrl("docs/STATUS.md")}>the status table</a>. Reliability, accuracy and headway
            metrics are computed from MBTA&apos;s feeds by Headway; the comparison with MBTA&apos;s own LAMP
            times is a cross-check against data from the same feed, not ground truth. The forecast and
            incident pages are experimental: switched on in production (Release 3) and not validated.
          </p>
        </Card>
        {!r.ok ? (
          <ErrorState failure={r} what="Metric definitions" />
        ) : (
          <Card title="Metric definitions">
            <ul className="grid gap-4">
              {r.body.data.map((m) => (
                <li key={m.name}>
                  <h3 className="font-semibold">{m.label}</h3>
                  <p className="text-sm text-muted">
                    {m.higher_is_worse ? "Higher is worse" : "Higher is better"}. Windows: {m.windows.join(", ").replaceAll("_", " ")}.
                  </p>
                  <a className="link-block text-sm" href={methodologyUrl(m.metrics_md)} aria-label={`Definition in METRICS.md: ${m.label}`}>
                    Definition in METRICS.md
                  </a>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>
    </>
  );
}
