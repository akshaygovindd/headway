"use client";

import { useRef } from "react";

/**
 * "N of 8 lines with a reportable figure", a disclosure that says what counts and names each line left
 * out with its reason. A native <details> (works without script); the script adds Escape, which closes
 * the panel and returns focus to the pill.
 */
export function LinesPill({ count, total, left }: { count: number; total: number; left: string[] }) {
  const root = useRef<HTMLDetailsElement>(null);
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
      <summary className="tap inline-flex cursor-pointer items-center gap-2 rounded-full bg-tint px-3 text-sm font-medium">
        {count} of {total} lines with a reportable figure
        <span aria-hidden="true" className="text-muted">{left.length ? "?" : "✓"}</span>
      </summary>
      <div className="absolute z-10 mt-2 w-80 max-w-[calc(100vw-2rem)] rounded-lg bg-card p-4 text-sm shadow-lg ring-1 ring-black/10" data-testid="measured-detail">
        <p className="font-medium">
          A line counts when its main figure (spacing for heavy rail, on time for light rail) is shown: at least 50% of what could be observed was observed.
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
