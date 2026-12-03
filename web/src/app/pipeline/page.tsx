import { docUrl } from "@/lib/definitions";
import type { Metadata } from "next";
import { pageMeta } from "@/lib/site";
import { Card, ErrorState, PageHeader, Table, Td } from "@/components/ui";
import { getApi } from "@/lib/api";
import { sloTitle } from "@/lib/definitions";
import { formatNumber } from "@/lib/map";
import { OwnMetric } from "@/components/trust";
import { TransformMiss } from "@/components/pipeline/TransformMiss";
import { capturePct } from "@/lib/heartbeat";
import { windowLabel, windowPhrase } from "@/lib/windows";
import { quarantineReasons } from "@/lib/health-days";
import type { HealthData, HeartbeatData, SloData } from "@/lib/types";

/** The GitHub anchor of the heading "Arrival coverage against the 80 % target, 22 Nov to 1 Dec 2026 (measured 2 Dec)" in docs/MEASUREMENTS.md (test/pipeline-links.test.ts holds it against the file). */
const COVERAGE_ANALYSIS_ANCHOR = "arrival-coverage-against-the-80--target-22-nov-to-1-dec-2026-measured-2-dec";

export const revalidate = 300;
export const metadata: Metadata = pageMeta("Pipeline health and SLOs", "How the Headway data pipeline is doing: runs, data quality and service-level objectives.", "/pipeline");

export default async function PipelinePage() {
  const [health, slo, heartbeat] = await Promise.all([
    getApi<HealthData>("/pipeline/health?days=7"),
    getApi<SloData>("/slo"),
    getApi<HeartbeatData>("/pipeline/heartbeat?hours=24"),
  ]);
  // The same figure, from the same function, as the "Captures" number on the home page.
  // The 30-day transform-success objective, when it is judged and missed: the note below says which slots and when it recovers.
  const miss = slo.ok ? slo.body.data.slos.find((s) => s.slo_name === "transform_success" && s.window === "last_30d" && s.counts_toward_slo && !s.met) : undefined;
  const asOf = slo.ok ? (slo.body.freshness.data_as_of ?? slo.body.provenance.data_as_of ?? slo.body.freshness.metrics_as_of) : null;
  const capture = heartbeat.ok ? capturePct(heartbeat.body.data.rows) : null;
  return (
    <>
      <PageHeader
        title="Pipeline health and SLOs"
        intro="How Headway's own data collection is doing. These figures count Headway's runs and events, not train observations, so each shows the days or events it is based on instead of a coverage badge."
      />
      <div className="grid gap-4">
        <Card title="Capture, last 24 hours" docs="docs/SLO.md">
          {capture == null ? (
            <p data-testid="capture-24h">Data unavailable right now</p>
          ) : (
            <p data-testid="capture-24h">
              <OwnMetric value={capture} unit="pct" size="lg" info={{ k: "capture", window: "last_24h" }} />{" "}
              <span className="text-sm text-muted">of one-minute captures ran. The same figure as &ldquo;Captures&rdquo; on the home page.</span>
            </p>
          )}
        </Card>
        <Card title="Service level objectives" docs="docs/SLO.md">
          {!slo.ok ? (
            <ErrorState failure={slo} what="SLOs" />
          ) : (
            <Table caption="Service level objectives" head={["Objective", "Window", "Target", "Actual", "Based on", "Status"]}>
              {slo.body.data.slos.map((s) => (
                <tr key={`${s.slo_name}-${s.window}`}>
                  <Td>{sloTitle(s.slo_name)}</Td>
                  <Td>{windowLabel(s.window, s.days_covered, asOf)}</Td>
                  <Td>{formatNumber(s.target_pct, 1)}%</Td>
                  <Td>{s.actual_pct == null ? "no data" : `${formatNumber(s.actual_pct, 2)}%`}</Td>
                  <Td>{formatNumber(s.good_events)} of {formatNumber(s.total_events)} events over {s.days_covered} {s.days_covered === 1 ? "day" : "days"}</Td>
                  <Td>{!s.counts_toward_slo ? "Too few days to count" : s.met ? "Met" : "Not met"}</Td>
                </tr>
              ))}
            </Table>
          )}
          <div className="mt-3 grid gap-1 text-sm text-muted" data-testid="slo-notes">
            <p>
              &ldquo;Not met&rdquo; means the measured share is below the objective&rsquo;s target. &ldquo;Too few days to count&rdquo; means the window does not yet hold enough days to judge the objective.
            </p>
            <p>
              Arrival coverage is the share of scheduled arrivals Headway could match to an observed train. It is the objective that is not met: the analysis found the shortfall is trips and stops the feeds never show, not how often Headway polls.{" "}
              <a href={docUrl(`docs/MEASUREMENTS.md#${COVERAGE_ANALYSIS_ANCHOR}`)}>Read the coverage analysis</a>.
            </p>
            {miss ? <TransformMiss missed={miss.total_events - miss.good_events} total={miss.total_events} window={windowPhrase(miss.window, miss.days_covered, asOf)} /> : null}
          </div>
        </Card>
        <Card title="Daily pipeline runs" definition="4-freshness">
          {!health.ok ? (
            <ErrorState failure={health} what="Pipeline health" />
          ) : (
            <Table caption="Pipeline runs per day" head={["Date", "Runs", "Vehicle polls failed", "Trip update failures", "Duplicate deliveries", "Quarantined records"]}>
              {health.body.data.daily.map((d) => (
                <tr key={d.date}>
                  <Td>{d.date}</Td>
                  <Td>{d.runs}</Td>
                  <Td>{d.vehicle_polls_error} of {d.vehicle_polls_ok + d.vehicle_polls_error}</Td>
                  <Td>{d.trip_update_failures} of {d.runs}</Td>
                  <Td>{d.duplicate_deliveries}</Td>
                  <Td>
                    {formatNumber(d.quarantined_records)}
                    {quarantineReasons(d).length ? <span className="block text-xs text-muted" data-testid="quarantine-reasons">{quarantineReasons(d).join(", ")}</span> : null}
                  </Td>
                </tr>
              ))}
            </Table>
          )}
          <p className="mt-2 text-sm text-muted" data-testid="pipeline-notes">
            Quarantined records failed validation and are kept aside with the reason, never dropped silently. Rejecting is the pipeline working: on 30 November, 1,366 of the 1,557 were shuttle-bus positions reported in New York and Newark, far outside the Boston area, and the rest were Green Line B predictions more than six hours old. &quot;Vehicle polls failed&quot; counts polls, not runs, so its denominator follows how often vehicles were polled (once a minute at first, about three times a minute since 30 November).
          </p>
        </Card>
      </div>
    </>
  );
}
