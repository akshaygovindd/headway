"use client";

import Link from "next/link";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { LineBadge } from "@/components/LineBadge";
import { BusIcon } from "@/components/trust/DisruptionChip";
import { HEALTH_RAMP, type Health, type SegmentState } from "@/lib/health";
import { pendingStatus } from "@/lib/map";
import { moveWithin, neighbourLine, sameFraction, type NetLine, type NetSeg, type SegWindow } from "@/lib/netview";

const PATTERN: Record<SegmentState, string> = { even: "", some_bunching: "zig-fine", bunched_gaps: "zig-dense", withheld: "hatch-withheld" };
const fill = (s: SegmentState) => (s === "withheld" ? undefined : HEALTH_RAMP[s as Health]);

type Sel = { line: number; seg: number };

function Facts({ w, heading }: { w: SegWindow; heading?: string }) {
  return (
    <div>
      {heading ? <p className="text-xs font-semibold uppercase tracking-wide text-muted">{heading}</p> : null}
      <p className="font-medium">
        {w.stateWord[0]!.toUpperCase() + w.stateWord.slice(1)}
        {w.disrupted ? " · service disruption" : ""}
      </p>
      <p className="text-sm">{w.value ?? "Not enough data to show a figure"}</p>
      <p className="text-sm text-muted">
        {w.coverage} · {w.n} {w.n === 1 ? "gap" : "gaps"} measured
        {w.state === "withheld" && w.why ? ` · ${w.why}` : ""}
      </p>
    </div>
  );
}

/**
 * The network on the home page: each line's stretches are real buttons over the coloured bars.
 * Hover (after 150 ms) and keyboard focus show the same tooltip; Left and Right move along a line
 * (one tab stop per line, roving tabindex), Up and Down move to the next line, Home and End jump;
 * Enter or a click opens a detail panel with a link to the line (a bottom sheet on a phone);
 * Escape closes the tooltip first, then the panel, and focus goes back to the stretch. All text is
 * built on the server from the API's own fields; nothing is computed here.
 */
export function NetworkInteractive({ lines, dataTime }: { lines: NetLine[]; dataTime: string | null }) {
  const uid = useId();
  const refs = useRef(new Map<string, HTMLButtonElement>());
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const panelHead = useRef<HTMLHeadingElement>(null);
  const opener = useRef<HTMLElement | null>(null); // the control that opened the panel (a phone list row, or null for a bar)
  const [active, setActive] = useState<number[]>(() => lines.map(() => 0)); // roving tab stop per line
  const [tip, setTip] = useState<(Sel & { x: number }) | null>(null);
  const [open, setOpen] = useState<Sel | null>(null);
  const keyOf = (l: number, s: number) => `${l}:${s}`;

  const clearTimer = () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
  };
  const showTip = useCallback((l: number, s: number, delay: number) => {
    clearTimer();
    timer.current = setTimeout(() => {
      const b = refs.current.get(keyOf(l, s));
      if (b) setTip({ line: l, seg: s, x: b.offsetLeft + b.offsetWidth / 2 });
    }, delay);
  }, []);
  const hideTip = useCallback((delay: number) => {
    clearTimer();
    timer.current = setTimeout(() => setTip(null), delay);
  }, []);
  useEffect(() => clearTimer, []);
  // WCAG 1.4.13: a tooltip shown by hover can be dismissed with Escape without moving the pointer or focus.
  useEffect(() => {
    if (!tip) return;
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        clearTimer();
        setTip(null);
      }
    };
    document.addEventListener("keydown", onEsc);
    return () => document.removeEventListener("keydown", onEsc);
  }, [tip]);

  const focusSeg = (l: number, s: number) => {
    setActive((a) => a.map((v, i) => (i === l ? s : v)));
    refs.current.get(keyOf(l, s))?.focus();
  };

  const onKey = (e: React.KeyboardEvent, l: number, s: number) => {
    if (e.key === "Escape") {
      if (tip) {
        e.preventDefault();
        clearTimer();
        setTip(null);
      } else if (open) {
        e.preventDefault();
        closePanel(open);
      }
      return;
    }
    const count = lines[l]!.segs.length;
    const next = moveWithin(e.key, s, count);
    if (next != null) {
      e.preventDefault();
      focusSeg(l, next);
      return;
    }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const nl = neighbourLine(lines.length, l, e.key === "ArrowDown" ? 1 : -1);
      if (nl !== l) focusSeg(nl, sameFraction(s, count, lines[nl]!.segs.length));
    }
  };

  const openPanel = (l: number, s: number, from?: HTMLElement) => {
    clearTimer();
    setTip(null);
    opener.current = from ?? null;
    setOpen({ line: l, seg: s });
  };
  // Back to the control that opened the panel; on a phone that is the list row, as the bars are not shown.
  const closePanel = (sel: Sel) => {
    setOpen(null);
    const from = opener.current;
    opener.current = null;
    if (from?.isConnected && from.getClientRects().length) from.focus();
    else focusSeg(sel.line, sel.seg);
  };
  useEffect(() => {
    if (open) panelHead.current?.focus();
  }, [open]);

  const sel = open ? { line: lines[open.line]!, seg: lines[open.line]!.segs[open.seg]! } : null;
  const tipSel = tip ? { line: lines[tip.line]!, seg: lines[tip.line]!.segs[tip.seg]! } : null;

  return (
    <div
      onKeyDown={(e) => {
        // Escape from the panel (focus is inside it)
        if (e.key === "Escape" && open && !(e.target as HTMLElement).closest("[data-seg]")) {
          closePanel(open);
        }
      }}
    >
      <ul className="grid gap-y-2 sm:gap-y-0" aria-label="Spacing along each line">
        {lines.map((ln, l) => {
          let i = 0;
          const items: React.ReactNode[] = [];
          const button = (sg: NetSeg, s: number) => (
            <span key={sg.id} className="relative block min-w-0 flex-1" role="presentation">
              <span
                aria-hidden="true"
                data-state={sg.state}
                data-disrupted={sg.disrupted}
                className={`block h-6 rounded-[2px] ${PATTERN[sg.state]}`}
                style={{ backgroundColor: fill(sg.state) }}
              />
              <button
                type="button"
                data-seg=""
                ref={(el) => {
                  if (el) refs.current.set(keyOf(l, s), el);
                  else refs.current.delete(keyOf(l, s));
                }}
                tabIndex={active[l] === s ? 0 : -1}
                aria-label={`${sg.name}: ${sg.w24.stateWord}${sg.w24.disrupted ? ", service disruption" : ""}. ${sg.w24.value ?? "Not enough data"}, ${sg.w24.coverage}`}
                aria-describedby={tip && tip.line === l && tip.seg === s ? `${uid}-tip` : undefined}
                aria-haspopup="dialog"
                aria-expanded={open?.line === l && open.seg === s}
                className="seg-btn absolute inset-0 min-h-11 cursor-pointer rounded-[2px] bg-transparent"
                style={{ top: "-10px", bottom: "-10px" }}
                onFocus={() => {
                  setActive((a) => a.map((v, k) => (k === l ? s : v)));
                  showTip(l, s, 0);
                }}
                onBlur={() => hideTip(150)}
                onPointerEnter={(e) => e.pointerType === "mouse" && showTip(l, s, 150)}
                onPointerLeave={(e) => e.pointerType === "mouse" && hideTip(150)}
                onClick={() => openPanel(l, s)}
                onKeyDown={(e) => onKey(e, l, s)}
              />
            </span>
          );
          while (i < ln.segs.length) {
            const st = ln.stretches.find((x) => x.start === i);
            if (st) {
              items.push(
                <span key={`d${i}`} data-testid="stretch" className="band-disruption flex min-w-0 rounded-[3px] p-px" style={{ flex: st.end - st.start + 1 }}>
                  <span className="flex min-w-0 flex-1 gap-0.5">{ln.segs.slice(st.start, st.end + 1).map((sg, k) => button(sg, st.start + k))}</span>
                </span>,
              );
              i = st.end + 1;
            } else {
              items.push(button(ln.segs[i]!, i));
              i += 1;
            }
          }
          return (
            <li key={ln.line} className="net-row grid items-start gap-x-6 sm:h-11 sm:grid-cols-[11rem_minmax(0,1fr)]">
              <Link href={`/lines/${ln.line}`} className="flex min-h-11 items-center gap-2 font-semibold text-fg no-underline sm:-mt-1">
                <LineBadge line={ln.line} size={26} />
                {ln.name}
              </Link>
              <div className="relative min-w-0">
                {ln.segs.length ? (
                  <div role="group" aria-label={`${ln.name}, stretch by stretch, in route order`} className="flex gap-0.5" data-testid="network-row">{items}</div>
                ) : (
                  <p className="text-sm text-muted">{pendingStatus("Segment health")}.</p>
                )}
                {ln.termini ? (
                  <p className="mt-0.5 flex justify-between gap-3 font-mono text-[11px] leading-[14px] text-muted" data-testid="row-termini">
                    <span className="truncate">{ln.termini[0]}</span>
                    <span className="truncate text-right">{ln.termini[1]}</span>
                  </p>
                ) : null}
                {ln.segs.length ? <details className="phone-only mt-1 text-sm" data-testid="segment-list">
                  <summary className="tap cursor-pointer text-accent">Stretches of the {ln.name}</summary>
                  <ol className="mt-1 grid gap-1">
                    {ln.segs.map((sg, s) => (
                      <li key={sg.id}>
                        <button type="button" className="flex w-full items-start gap-2 py-1 text-left" onClick={(e) => openPanel(l, s, e.currentTarget)}>
                          <span aria-hidden="true" className={`mt-1 inline-block h-3 w-5 shrink-0 rounded-[2px] ${PATTERN[sg.state]}`} style={{ backgroundColor: fill(sg.state) }} />
                          <span>{sg.name}: {sg.w24.stateWord}, {sg.w24.value ?? "not enough data"}, {sg.w24.coverage}</span>
                        </button>
                      </li>
                    ))}
                  </ol>
                </details> : null}
                {tip && tip.line === l && tipSel ? (
                  <div
                    id={`${uid}-tip`}
                    role="tooltip"
                    data-testid="segment-tooltip"
                    className="seg-tip absolute z-20 w-64 rounded-lg bg-card p-3 text-sm text-fg shadow-[0_8px_24px_rgb(16_20_26/0.18),0_0_0_1px_var(--border)]"
                    style={{ top: "calc(100% + 4px)", left: `clamp(0px, ${tip.x - 128}px, calc(100% - 16rem))` }}
                    onPointerEnter={clearTimer}
                    onPointerLeave={() => hideTip(150)}
                  >
                    <p className="font-semibold">{tipSel.seg.name}</p>
                    <div className="mt-1">
                      <Facts w={tipSel.seg.w24} heading={`Last 24 hours${dataTime ? ` · data to ${dataTime} ET` : ""}`} />
                      {tipSel.seg.w7 ? (
                        <div className="mt-2 border-t border-hairline pt-2">
                          <Facts w={tipSel.seg.w7} heading="Last 7 days" />
                        </div>
                      ) : null}
                    </div>
                  </div>
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>

      {sel ? (
        <section
          role="dialog"
          aria-modal="false"
          aria-labelledby={`${uid}-panel-h`}
          data-testid="segment-panel"
          className="seg-panel mt-5 rounded-xl bg-tint p-6"
        >
          <div className="flex items-start justify-between gap-4">
            <h3 id={`${uid}-panel-h`} ref={panelHead} tabIndex={-1} className="text-lg outline-none">
              {sel.seg.name}
              <span className="block text-sm font-normal text-muted">{sel.line.name}</span>
            </h3>
            <button type="button" className="tap shrink-0 rounded px-3 text-sm font-medium underline" onClick={() => closePanel(open!)}>
              Close
            </button>
          </div>
          <div className="mt-3 grid gap-4 sm:grid-cols-2">
            <Facts w={sel.seg.w24} heading={`Last 24 hours${dataTime ? ` · data to ${dataTime} ET` : ""}`} />
            {sel.seg.w7 ? <Facts w={sel.seg.w7} heading="Last 7 days" /> : null}
          </div>
          <p className="mt-4"><Link href={`/lines/${sel.line.line}`} className="tap font-semibold">Explore {sel.line.name} →</Link></p>
        </section>
      ) : null}
    </div>
  );
}
