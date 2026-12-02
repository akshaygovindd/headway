"use client";

import { buildCsv, buildMetadata, type CsvSpec } from "@/lib/csv";

function save(text: string, type: string, filename: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/**
 * "Data for this page": the CSV (data only) and, separately, a text file with the definition and export time,
 * both built at click time. Both are downloads and say so; nothing changes on the page when they are pressed.
 */
export function CsvButton({ spec, filename }: { spec: CsvSpec; filename: string }) {
  const meta = filename.replace(/\.csv$/, "") + ".metadata.txt";
  return (
    <p className="flex flex-wrap items-center gap-x-4 text-sm text-muted">
      <span>Data for this page</span>
      <button
        type="button"
        onClick={() => save(buildCsv(spec, new Date().toISOString()), "text/csv;charset=utf-8", filename)}
        className="inline-flex min-h-11 items-center rounded border border-line px-4 text-sm text-fg"
      >
        Download CSV
      </button>
      <button
        type="button"
        onClick={() => save(buildMetadata(spec, new Date().toISOString(), filename), "text/plain;charset=utf-8", meta)}
        className="inline-flex min-h-11 items-center text-sm text-fg underline"
        title={`Saves ${meta}: the definition and the export time of this CSV`}
      >
        Download metadata (.txt)
      </button>
    </p>
  );
}
