"use client";

import { useEffect, useRef, useState } from "react";
import notes from "@/data/metric-notes.json";
import { commitUrl, definitionFor, docUrl, leftOutText, sqlUrl } from "@/lib/definitions";
import { ageAt, freshnessStatus, freshnessText, TIMING_FLOOR_S } from "@/lib/map";
import { hhmmET } from "@/lib/time";
import type { MetaProvenance } from "@/lib/types";

type Info = {
  k: string;
  line?: string;
  n?: string;
  win?: string;
  ex?: string;
  cov?: string;
  label?: string;
  value?: string;
  /** The figure is withheld: the popover explains why instead of defining a value. */
  withheld?: boolean;
  why?: string;
  /** The measured median in seconds, set only when the figure reads "~20 s" (below the timing floor). */
  floor?: string;
};

const FOCUSABLE = 'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])';

function read(b: HTMLElement): Info {
  const d = b.dataset;
  return { k: d.k ?? "generic", line: d.line, n: d.n, win: d.win, ex: d.ex, cov: d.cov, label: d.label, value: d.value, withheld: d.withheld === "1", why: d.why, floor: d.floor };
}

const WINDOWS: Record<string, string> = { last_24h: "last 24 hours", last_7d: "last 7 days" };

/**
 * One "How this was measured" dialog for the whole page. Every number is a server-rendered
 * <button data-k=...>; this component listens for their clicks and fills a native <dialog>.
 * Keyboard: Enter or Space opens it, Tab stays inside, Escape closes it and focus goes back to the
 * number. At 480px and below it is a bottom sheet (globals.css).
 */
export function MetricPopover({ provenance }: { provenance?: MetaProvenance }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const [info, setInfo] = useState<Info | null>(null);

  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      const b = (e.target as Element | null)?.closest?.("button[data-k]") as HTMLElement | null;
      if (!b) return;
      opener.current = b;
      setInfo(read(b));
    };
    document.addEventListener("click", onClick);
    return () => document.removeEventListener("click", onClick);
  }, []);

  useEffect(() => {
    const d = dialog.current;
    if (!info || !d) return;
    if (!d.open) {
      if (typeof d.showModal === "function") d.showModal();
      else d.setAttribute("open", "");
    }
    d.querySelector<HTMLElement>("button[data-close]")?.focus();
  }, [info]);

  function close() {
    const d = dialog.current;
    if (d?.open) {
      if (typeof d.close === "function") d.close();
      else d.removeAttribute("open");
    }
    setInfo(null);
    opener.current?.focus();
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLDialogElement>) {
    if (e.key === "Escape") {
      e.preventDefault();
      close();
    } else if (e.key === "Tab") {
      const items = Array.from(e.currentTarget.querySelectorAll<HTMLElement>(FOCUSABLE));
      const first = items[0];
      const last = items[items.length - 1];
      if (!first || !last) return;
      const active = document.activeElement;
      if (e.shiftKey && active === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && active === last) {
        e.preventDefault();
        first.focus();
      }
    }
  }

  const def = definitionFor(info?.k);
  const note = info?.line ? (notes as Record<string, { text: string; href: string }>)[info.line] : undefined;
  return (
    <dialog
      ref={dialog}
      className="metric-sheet"
      aria-labelledby="metric-sheet-title"
      onKeyDown={onKeyDown}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      {info ? (
        <div className="p-5">
          <p className="text-xs font-semibold uppercase tracking-wide text-muted">How this was measured</p>
          <h2 id="metric-sheet-title" className="mt-1 text-xl">
            {info.label ?? def.label}
            {info.value ? <span className="ml-2 tabular-nums">{info.value}</span> : null}
          </h2>
          <section aria-label="Meaning" className="mt-3">
            <h3 className="text-sm font-semibold">Meaning</h3>
            <p className="text-sm">{def.what}</p>
          </section>
          {info.floor ? (
            <section aria-label="Timing precision" className="mt-3" data-testid="floor-note">
              <h3 className="text-sm font-semibold">Timing precision</h3>
              <p className="text-sm">Below our ±{TIMING_FLOOR_S} s timing precision; the measured median was {info.floor} s.</p>
            </section>
          ) : null}
          <section aria-label="How it is calculated" className="mt-3" data-testid="calc-section">
            <h3 className="text-sm font-semibold">How it is calculated</h3>
            <p className="text-sm">
              From the <code>{def.table}</code> table, over the {info.win ? (WINDOWS[info.win] ?? info.win.replace(/^last_(\d+)h$/, "last $1 hours")) : "last 24 hours"}.{" "}
              <a href={docUrl(`docs/METRICS.md#${def.anchor}`)}>Definition</a> · <a href={sqlUrl(def.table)}>SQL</a>
            </p>
          </section>
          <section aria-label="Data" className="mt-3">
            <h3 className="text-sm font-semibold">Data</h3>
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
              <dt className="text-muted">Observations (n)</dt>
              <dd>{info.n ?? "not given for this figure"}</dd>
              <dt className="text-muted">Freshness</dt>
              <dd data-testid="freshness-line">
                <FreshnessLine exportedAt={provenance?.exported_at} />
              </dd>
              <dt className="text-muted">Window</dt>
              <dd>{info.win ? (WINDOWS[info.win] ?? info.win.replace(/^last_(\d+)h$/, "last $1 hours")) : "last 24 hours"}</dd>
              <dt className="text-muted">Left out</dt>
              <dd>{info.ex ?? leftOutText(null)}</dd>
            </dl>
          </section>
          <section aria-label="Coverage" className="mt-3">
            <h3 className="text-sm font-semibold">Coverage</h3>
            <p className="text-sm" data-testid="coverage-line">
              {info.cov ? `${Math.round(Number(info.cov))}%. ` : "Not applicable. "}
              <span className="text-muted">{def.denominator}</span>
            </p>
          </section>
          {info.withheld ? (
            <section aria-label="Why there is no figure" className="mt-3" data-testid="why-withheld">
              <h3 className="text-sm font-semibold">Why there is no figure</h3>
              <p className="text-sm">
                A figure is shown only when at least 50% of what could be observed was observed.{info.why ? ` This one: ${info.why}.` : ""}
              </p>
            </section>
          ) : null}
          {note ? (
            <p className="mt-3 rounded border border-[#D5D9E0] bg-[#F4F5F7] p-3 text-sm">
              {note.text} <a href={docUrl(note.href)}>See the measurement</a>
            </p>
          ) : null}
          <Details summary="Provenance and SQL" testId="provenance-box" openOnWide>
            <Provenance p={provenance} table={def.table} />
            <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
              <a href={docUrl(`docs/METRICS.md#${def.anchor}`)}>Definition in METRICS.md</a>
              <a href={sqlUrl(def.table)}>The SQL ({def.table})</a>
            </p>
          </Details>
          <Details summary="Where this number comes from" testId="lineage">
            <Lineage p={provenance} table={def.table} />
          </Details>
          <button type="button" data-close className="mt-4 min-h-11 rounded border border-[#10141A] bg-white px-4 text-sm font-semibold" onClick={close}>
            Close
          </button>
        </div>
      ) : null}
    </dialog>
  );
}

/** One compact line: run, commit (linked), the metric's version, export time and newest data. */
function Provenance({ p, table }: { p: MetaProvenance | undefined; table: string }) {
  if (!p) return null;
  const version = p.metric_versions?.[table];
  const exported = hhmmET(p.exported_at);
  const newest = hhmmET(p.data_as_of);
  const parts: React.ReactNode[] = [];
  if (p.git_sha) {
    parts.push(
      <span key="sha">
        commit <a href={commitUrl(p.git_sha)}>{p.git_sha.slice(0, 7)}</a>
      </span>,
    );
  }
  if (p.release_id) parts.push(<span key="run">release {p.release_id.slice(0, 8)}</span>);
  else if (p.run_id) parts.push(<span key="run">run {p.run_id.slice(0, 8)}</span>);
  if (version != null) parts.push(<span key="v">metric v{version}</span>);
  if (exported) parts.push(<span key="ex">exported {exported} ET</span>);
  if (newest) parts.push(<span key="d">newest data {newest} ET</span>);
  if (parts.length === 0) return null;
  return (
    <p className="mt-3 text-xs text-muted" data-testid="provenance">
      {parts.flatMap((x, i) => (i === 0 ? [x] : [" · ", x]))}
    </p>
  );
}

/** "updated N min ago" and the shared status, worked out when the dialog is open. */
function FreshnessLine({ exportedAt }: { exportedAt: string | null | undefined }) {
  const [now] = useState(() => Date.now()); // when the dialog opened
  const age = ageAt(exportedAt, now);
  const status = freshnessStatus(age);
  return (
    <>
      {freshnessText(age)}
      {status === "fresh" ? "" : ` (${status})`}
    </>
  );
}

/** A collapsible block. `openOnWide` opens it on screens at least 640px wide, so phones see it closed. */
function Details({ summary, testId, openOnWide = false, children }: { summary: string; testId: string; openOnWide?: boolean; children: React.ReactNode }) {
  // Read once, when the dialog opens (it only renders in the browser, after a click).
  const [open, setOpen] = useState(
    () => openOnWide && (typeof window.matchMedia !== "function" || window.matchMedia("(min-width: 640px)").matches),
  );
  return (
    <details className="mt-3 rounded border border-[#D5D9E0] p-3 text-sm" data-testid={testId} open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="cursor-pointer font-semibold">{summary}</summary>
      <div className="mt-2">{children}</div>
    </details>
  );
}

/**
 * The chain from the MBTA feed to this number, from the export's own provenance fields only: what
 * is known about each step, and "not recorded" where the export carries nothing.
 */
function Lineage({ p, table }: { p: MetaProvenance | undefined; table: string }) {
  const version = p?.metric_versions?.[table];
  const facts = Object.entries(p?.metric_versions ?? {}).filter(([k]) => /^(fct|int)_/.test(k));
  const clock = (iso: string | null | undefined) => hhmmET(iso);
  return (
    <ol className="grid gap-2" aria-label="Where this number comes from">
      <li data-step="mbta">
        <strong>MBTA GTFS-realtime.</strong> Trip updates and alerts once a minute, vehicle positions about three times a minute since 30 Nov (four, with repeats, before; public feeds).
      </li>
      <li data-step="raw">
        <strong>Raw S3 (kept unchanged).</strong>{" "}
        {clock(p?.data_as_of) ? `Captured up to ${clock(p?.data_as_of)} ET.` : "Capture window not recorded in this export."}
      </li>
      <li data-step="curated">
        <strong>Curated.</strong> Each record is validated; the ones that fail are quarantined, never dropped silently, and counted on <a href="/pipeline">Pipeline health</a>.
      </li>
      <li data-step="model">
        <strong>dbt model.</strong> <code>{table}</code>
        {version != null ? `, metric version ${version}` : ", metric version not recorded"}
        {facts.length ? (
          <span className="block text-muted">
            Built from the closed-day facts {facts.map(([k, v]) => `${k} v${v}`).join(", ")}.
          </span>
        ) : null}
      </li>
      <li data-step="published">
        <strong>Published.</strong>{" "}
        {[
          p?.release_id
            ? `release ${p.release_id.slice(0, 8)}`
            : p?.run_id
              ? `run ${p.run_id.slice(0, 8)}`
              : null,
          clock(p?.exported_at) ? `exported ${clock(p?.exported_at)} ET` : null,
          clock(p?.data_as_of) ? `data as of ${clock(p?.data_as_of)} ET` : null,
        ]
          .filter(Boolean)
          .join(" · ") || "No run recorded in this export."}
        {p?.git_sha ? (
          <>
            {" "}
            · commit <a href={commitUrl(p.git_sha)}>{p.git_sha.slice(0, 7)}</a>
          </>
        ) : null}
      </li>
    </ol>
  );
}
