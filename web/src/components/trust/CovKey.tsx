import { COV_KEY } from "@/lib/coverage";

/** The one-line key for "cov." (the short form used in dense tables), said once where the tables are. */
export function CovKey({ className = "mt-3" }: { className?: string }) {
  return (
    <p className={`${className} text-xs text-muted`} data-testid="cov-key">
      {COV_KEY}
    </p>
  );
}
