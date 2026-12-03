import { docUrl } from "@/lib/definitions";

/**
 * The hourly slots behind a transform-success miss, with the incident of each (docs/INCIDENTS.md) and when the
 * 30-day figure recovers. Shown only while the 30-day objective is not met (the page decides), so it goes away by
 * itself. Hand-written from the persisted run records (state/transform_runs) of 3 Dec 2026; the anchors are held
 * against INCIDENTS.md by test/pipeline-links.test.tsx.
 */
export const TRANSFORM_MISSES = [
  { when: "24 Nov, the 22:00 ET slot", what: "the run timed out at the 900 s limit at the 3 GB memory cap", anchor: "transform-out-of-memory-at-the-account-memory-cap", title: "Transform out of memory at the account memory cap" },
  { when: "26 Nov, the 13:00 ET slot", what: "unit tests ran inside the function and the gold export found its tables missing", anchor: "dbt-unit-tests-failed-inside-the-lambda-after-the-first-release-2-run", title: "dbt unit tests failed inside the Lambda after the first Release 2 run" },
  { when: "29 Nov, the 14:00 ET slot", what: "the facts migration timed out at 900 s", anchor: "facts-v3-migration-deadlock-after-the-81c15c1-deploy-29-nov", title: "Facts v3 migration deadlock after the 81c15c1 deploy (29 Nov)" },
] as const;

export function TransformMiss({ missed, total, window }: { missed: number; total: number; window: string }) {
  return (
    <div data-testid="transform-miss" className="grid gap-1">
      <p>
        <strong>Why transform success is below 99% over {window}:</strong> {missed} of {total} hourly slots had no published run, all between 24 and 29 Nov, none since.
      </p>
      <ul className="ml-5 list-disc">
        {TRANSFORM_MISSES.map((m) => (
          <li key={m.anchor}>
            {m.when}: {m.what}.{" "}
            <a href={docUrl(`docs/INCIDENTS.md#${m.anchor}`)}>{m.title}</a>
          </li>
        ))}
      </ul>
      <p>
        Nothing is wrong now: the 7-day figure is above the target. The 30-day figure passes 99% from about 7 Dec, when its window holds 300 slots and these {missed} misses are under 1%, if no other slot is missed. The misses age out of the window on 24, 26 and 29 Dec.
      </p>
    </div>
  );
}
