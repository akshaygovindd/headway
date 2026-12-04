import Link from "next/link";
import type { CSSProperties, ReactNode } from "react";
import type { ApiFailure } from "@/lib/api";
import { docUrl } from "@/lib/definitions";
import { methodologyUrl, pendingStatus } from "@/lib/map";

/** Marks a page fed by a Release 3 feature: switched on in production, not validated. */
export function ExperimentalNote({ what, why }: { what: string; why: string }) {
  return (
    <p className="mb-4 max-w-3xl rounded-lg border border-line bg-card p-3 text-sm" data-testid="experimental-note">
      <strong>Experimental.</strong> {what} is switched on in production (Release 3, since 30 November) but is not
      validated: {why}. What is verified, and what is not, is in{" "}
      <a href={docUrl("docs/STATUS.md")} className="link-block">the status table</a>.
    </p>
  );
}

export function PageHeader({
  title,
  intro,
}: {
  title: string;
  intro?: ReactNode;
}) {
  return (
    <header className="mb-6">
      <h1 className="text-2xl font-bold sm:text-3xl">{title}</h1>
      {intro ? <p className="mt-2 max-w-3xl text-muted">{intro}</p> : null}
    </header>
  );
}

export function Card({ title, definition, docs, children }: { title: string; definition?: string; /** A repository document (docs/SLO.md) instead of a METRICS.md section. */ docs?: string; children: ReactNode }) {
  return (
    <section className="rounded-xl bg-card p-6 shadow-[0_0_0_1px_var(--hairline)]" aria-label={title}>
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold">{title}</h2>
        {definition || docs ? (
          <a href={docs ? docUrl(docs) : methodologyUrl(definition as string)} className="link-block text-sm">
            How this is measured
          </a>
        ) : null}
      </div>
      {children}
    </section>
  );
}

/** A friendly message instead of a crash when the API is down or a table is not published. */
export function ErrorState({ failure, what }: { failure: ApiFailure; what?: string }) {
  const notYet = failure.kind === "not_available";
  return (
    <div role={notYet ? "status" : "alert"} className="rounded-lg border border-line bg-card p-4" data-testid="error-state">
      <p className="font-semibold">
        {notYet ? pendingStatus(what) : `Data unavailable right now${what ? `: ${what}` : ""}`}
      </p>
      <p className="mt-1 text-sm text-muted">
        {notYet
          ? "It is not in the current export, so nothing is shown here yet. Nothing is broken."
          : "We can't reach the data service. Nothing is wrong with your connection. Try again in a few minutes; this page refreshes itself."}
      </p>
    </div>
  );
}

/** Grey placeholder blocks shaped like the page that is loading; the pulse stops under reduced motion (globals.css). */
const GREY = "animate-pulse rounded-md bg-[#e3e6eb]";

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div role="status" aria-live="polite" aria-busy="true" data-testid="skeleton">
      <span className="sr-only">Loading</span>
      <div className={`${GREY} h-9 w-2/3 max-w-xl`} />
      <div className={`${GREY} mt-3 h-4 w-1/2 max-w-md`} />
      <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: rows * 2 }, (_, i) => (
          <div key={i} className={`${GREY} h-40 rounded-xl`} />
        ))}
      </div>
    </div>
  );
}

/** The line page while it loads: the banner, the primary figure with its smaller tiles, then the chart. */
export function LineSkeleton() {
  return (
    <div role="status" aria-live="polite" aria-busy="true" data-testid="skeleton" className="grid gap-8">
      <span className="sr-only">Loading</span>
      <div className={`${GREY} h-28 rounded-xl`} />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className={`${GREY} h-40 rounded-xl sm:col-span-2 lg:col-span-4`} />
        <div className={`${GREY} h-24 rounded-xl`} />
        <div className={`${GREY} h-24 rounded-xl`} />
        <div className={`${GREY} h-24 rounded-xl`} />
        <div className={`${GREY} h-24 rounded-xl`} />
      </div>
      <div className={`${GREY} h-72 rounded-xl`} />
    </div>
  );
}

export function Table({
  caption,
  head,
  children,
}: {
  caption: string;
  head: string[];
  children: ReactNode;
}) {
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={`${caption}, scrollable`}>
      {/* Below 640 px each row is a card: the cells take their labels from --h1..--hN (globals.css),
          so the deciding column is on screen instead of past the edge of a scroll region. */}
      <table
        className="stack-table w-full min-w-[34rem] text-left text-sm"
        style={Object.fromEntries(head.map((h, i) => [`--h${i + 1}`, JSON.stringify(h)])) as CSSProperties}
      >
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-line">
            {head.map((h) => (
              <th key={h} scope="col" className="py-2 pr-4 font-semibold">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export function Td({ children, colSpan }: { children: ReactNode; colSpan?: number }) {
  return <td colSpan={colSpan} className="border-b border-line py-2 pr-4 align-top">{children}</td>;
}

export function LineLink({ line }: { line: string }) {
  return (
    <Link href={`/lines/${line}`} className="line-link font-medium">
      {line}
    </Link>
  );
}
