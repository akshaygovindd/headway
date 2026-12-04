"use client";

import { useEffect, useRef } from "react";

/**
 * "N of 8 lines above the 50% display threshold", a disclosure that says what counts and names each line left
 * out with its reason. A native <details> (works without script); the script adds Escape, which closes
 * the panel and returns focus to the pill.
 */
export function LinesPill({ count, total, left }: { count: number; total: number; left: string[] }) {
  const root = useRef<HTMLDetailsElement>(null);
  // A click anywhere else closes the panel (Escape does too).
  useEffect(() => {
    const onDown = (e: PointerEvent) => {
      const d = root.current;
      if (d?.open && e.target instanceof Node && !d.contains(e.target)) d.open = false;
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, []);
  return (
    <details
      ref={root}
      className="relative"
      data-testid="measured-pill"
      onKeyDown={(e) => {
        const d = root.current;
        if (e.key === "Escape" && d?.open) {
          e.preventDefault();
          d.open = false;
          d.querySelector("summary")?.focus();
        }
      }}
    >
      <summary className="tap mt-0.5 inline-flex cursor-pointer flex-wrap items-baseline gap-x-1.5 whitespace-nowrap text-sm font-medium text-accent">
        <span className="num text-lg font-semibold text-fg">{count} of {total}</span>{" "}
        <span>lines shown</span>
        {left.length ? <>{" "}<span className="text-xs font-normal text-muted">Why not all?</span></> : null}{" "}
        <span aria-hidden="true" className="text-muted">▾</span>
      </summary>
      <div className="absolute z-10 mt-2 w-80 max-w-[calc(100vw-2rem)] rounded-lg bg-card p-4 text-sm shadow-lg ring-1 ring-black/10 sm:right-0" data-testid="measured-detail">
        <p className="font-semibold">{count} of {total} lines above the 50% display threshold</p>
        <p className="mt-2 font-medium">
          A line is counted when its main number (spacing for Red, Orange and Blue; on-time for Green and Mattapan) rests on at least 50% of its scheduled trips. Below that we show \u201cNot enough data\u201d instead.
        </p>
        <p className="mt-2 text-muted" data-testid="measured-threshold-note">
          This is the display threshold, not the 80% arrival-coverage objective: a line can be shown and still be below 80%. <a href="/pipeline">The objective and its status</a>.
        </p>
        {left.length ? (
          <ul className="mt-2 grid gap-1">
            {left.map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
        ) : (
          <p className="mt-2">No line is left out.</p>
        )}
      </div>
    </details>
  );
}
