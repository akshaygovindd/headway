import { describe, expect, it } from "vitest";
import { checkLines, checksSummary, checksText, windowText } from "@/lib/checks";
import type { ApiResult } from "@/lib/api";
import type { ChecksData } from "@/lib/types";

const ok = (over: Partial<ChecksData> = {}): ApiResult<ChecksData> => ({
  ok: true,
  body: {
    data: { hours: 24, n_checks: 6, n_failing_checks: 0, n_warning_checks: 0, checks: [], ...over },
    coverage: {} as never,
    status: "fresh",
    freshness: {} as never,
    provenance: {} as never,
  },
});

describe("trust strip checks", () => {
  it("maps zero failing and zero warnings", () => {
    const c = checksSummary(ok())!;
    expect(c).toMatchObject({ failing: 0, warnings: 0, hours: 24, windowText: "last 24 h" });
    expect(checksText(c)).toBe("0 failing · 0 warnings (last 24 h)");
  });

  it("maps failing checks and warnings straight from the API's distinct counts", () => {
    expect(checksText(checksSummary(ok({ n_failing_checks: 2, n_warning_checks: 3 }))!)).toBe("2 failing · 3 warnings (last 24 h)");
    expect(checksSummary(ok({ n_failing_checks: 0, n_warning_checks: 1 }))).toMatchObject({ failing: 0, warnings: 1 });
  });

  it("words the window from hours", () => {
    expect(windowText(6)).toBe("last 6 h");
    expect(windowText(168)).toBe("last 7 days");
  });

  it("is null (shown as n/a) when the endpoint is missing or down", () => {
    expect(checksSummary({ ok: false, kind: "not_available", status: 404, message: "Not published yet" })).toBeNull();
    expect(checksSummary({ ok: false, kind: "unavailable", status: 500, message: "down" })).toBeNull();
  });
});

describe("failing checks in plain words", () => {
  const q = (check_name: string, worst_status: "fail" | "warn" | "ok", n_fail_hours: number, n_warn_hours: number) =>
    ({ check_name, worst_status, n_fail_hours, n_warn_hours, n_hours_evaluated: 24, n_ok_hours: 24 - n_fail_hours - n_warn_hours }) as const;

  it("names each failing or warning check, why it matters and for how many hours, failing first", () => {
    const lines = checkLines([
      q("late_event_share", "warn", 0, 3),
      q("missed_runs", "ok", 0, 0),
      q("feed_gap_min", "fail", 10, 0),
    ]);
    expect(lines.map((l) => [l.status, l.title, l.hours])).toEqual([
      ["fail", "Gap in fresh data", "10 of 24 hours"],
      ["warn", "Late data", "3 of 24 hours"],
    ]);
    expect(lines[0]!.why).toMatch(/longest stretch without fresh MBTA data/);
  });

  it("falls back to the check's own name for one it has no words for", () => {
    expect(checkLines([q("brand_new_check", "fail", 1, 0)])[0]).toMatchObject({ title: "brand new check", why: "its measured value crossed its limit" });
  });

  it("is part of the summary the trust strip reads", () => {
    const s = checksSummary(ok({ n_failing_checks: 1, n_warning_checks: 0, checks: [q("feed_gap_min", "fail", 2, 0)] }))!;
    expect(s.detail).toHaveLength(1);
    expect(s.detail[0]).toMatchObject({ check: "feed_gap_min", hours: "2 of 24 hours" });
  });
});

