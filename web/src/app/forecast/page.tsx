import type { Metadata } from "next";
import { pageMeta } from "@/lib/site";
import { Metric } from "@/components/trust";
import { Card, ErrorState, ExperimentalNote, PageHeader, Table, Td } from "@/components/ui";
import { getApi } from "@/lib/api";
import { forecastStatusText, gateProgress, LINES } from "@/lib/map";
import type { ForecastData } from "@/lib/types";

export const revalidate = 300;
export const metadata: Metadata = pageMeta("Forecast", "Next-hour arrival forecasts for each MBTA subway line, compared with simple baselines and the MBTA's own predictions.", "/forecast");

const METHODS = [
  ["persistence", "Persistence"],
  ["daytype_hour", "Typical for this hour"],
  ["rolling_median_60m", "Last 60 minutes"],
  ["mbta_reference", "MBTA reference"],
] as const;

export default async function ForecastPage() {
  const results = await Promise.all(LINES.map((l) => getApi<ForecastData>(`/forecast/${l}`)));
  const live = results.flatMap((r) => (r.ok ? [r] : []));
  const gates = live.flatMap((r) => r.body.data.training_gate);
  return (
    <>
      <PageHeader
        title="Forecast"
        intro="Next-hour delay by direction, from simple baselines. The learned model is shown only after it passes a training gate."
      />
      <ExperimentalNote what="The forecast" why="no line has passed the training gate yet, so only simple baselines are shown, and no model has been trained" />
      {live.length ? (
        <p className="mb-6 rounded-lg border border-line bg-card p-4 font-medium" data-testid="gate-text">
          {forecastStatusText(gates)}
        </p>
      ) : null}
      {results.every((r) => !r.ok && r.kind === "not_available") ? (
        <ErrorState failure={results[0]!.ok ? { ok: false, kind: "unavailable", status: null, message: "" } : results[0]!} what="The forecast" />
      ) : (
      <>
      <p className="mb-4 text-sm text-muted" data-testid="forecast-key">
        Delays are in seconds: positive is later than scheduled, negative is earlier. Direction 0 and 1 are the two directions of travel on the line. A coverage badge here counts how many of the forecast&apos;s own rows could be computed, not how many days of history stand behind a baseline: until the gate is passed that is only a few service days, whatever the badge says.
      </p>
      <div className="grid gap-4">
        {LINES.map((line, i) => {
          const r = results[i];
          if (!r) return null;
          return (
            <Card key={line} title={`${line}`}>
              {!r.ok ? (
                <ErrorState failure={r} what="The forecast" />
              ) : (
                <>
                  <p className="mb-3 text-sm text-muted">
                    Status: {r.body.data.status ?? "unknown"}
                    {r.body.data.training_gate[0] ? `. Gate: ${gateProgress(r.body.data.training_gate[0])}.` : "."}
                  </p>
                  <Table caption={`Forecast delay in seconds, ${line} line`} head={["Direction", "Minutes ahead", ...METHODS.map(([, l]) => l)]}>
                    {r.body.data.horizons.map((h) => (
                      <tr key={`${h.direction_id}-${h.horizon_min}`}>
                        <Td>{h.direction_id}</Td>
                        <Td>{h.horizon_min}</Td>
                        {METHODS.map(([key]) => (
                          <Td key={key}>
                            <Metric
                              cell={{
                                value: h[key],
                                coverage_pct: h[`${key}_coverage_pct`],
                                withheld_reason: h.withheld_reasons[key] ?? null,
                              }}
                              unit="s"
                            />
                          </Td>
                        ))}
                      </tr>
                    ))}
                  </Table>
                </>
              )}
            </Card>
          );
        })}
      </div>
      </>
      )}
    </>
  );
}
