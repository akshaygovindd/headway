import type { Metadata } from "next";
import { pageMeta } from "@/lib/site";
import { Card, ErrorState, PageHeader } from "@/components/ui";
import { getApi } from "@/lib/api";
import { COVERAGE_KINDS } from "@/lib/coverage";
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
            <dt className="font-semibold">Coverage</dt><dd>How much of what the timetable plans Headway could observe. It counts different things for different figures (gaps, arrivals, trips, service hours), so each figure names what it counts; the definitions are just below.</dd>
            <dt className="font-semibold">Not enough data</dt><dd>Under half of the trips were observed, so the figure is withheld rather than guessed.</dd>
            <dt className="font-semibold">~20 s</dt><dd>20 seconds or better: Headway&rsquo;s own timing cannot resolve smaller prediction errors.</dd>
          </dl>
        </Card>
        <Card title="What each coverage counts">
          <p className="text-sm text-muted">
            One line can show several coverage figures at once (&ldquo;59% of gaps observed&rdquo; on its spacing, &ldquo;76% of arrivals observed&rdquo; for the arrival objective, &ldquo;43% of trips observed&rdquo; on a slow stretch). They are not the same number: each divides a different thing by what the timetable plans.
          </p>
          <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-[10rem_1fr]" data-testid="coverage-kinds" id="coverage">
            {Object.entries(COVERAGE_KINDS).map(([kind, c]) => (
              <div key={kind} className="contents" data-kind={kind}>
                <dt className="font-semibold">{c.label}<span className="block text-xs font-normal text-muted">&ldquo;N% of {c.noun} observed&rdquo;</span></dt>
                <dd>{c.counts} <span className="text-muted">Shown on: {c.shown}</span></dd>
              </div>
            ))}
          </dl>
        </Card>
        <Card title="The coverage rule">
          <p>
            {r.ok
              ? r.body.coverage.rule
              : "A value from a row whose coverage is under 50% is withheld: shown as not enough data, with the coverage next to it."}
          </p>
          <p className="mt-2 text-sm text-muted">
            Whichever kind a figure uses, under 50% it is withheld, and 50 to 70% is shown marked partial.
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
