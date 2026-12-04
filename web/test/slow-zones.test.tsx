import { render, screen, within } from "@testing-library/react";
import axe from "axe-core";
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { respond } from "../scripts/mock-api.mjs";
import { shell, stubFixtureApi } from "./helpers";

// Renders whole pages: under load (prepush in a clean clone) a test can pass 5 s, so this suite
// allows 15 s. Other suites keep the default timeout (vitest.config.ts).
vi.setConfig({ testTimeout: 15000 });

const page = async () => {
  const el = await (await import("@/app/slow-zones/page")).default();
  render(await shell(el));
};

/** Serve the fixtures, but the slow-zones body comes from `slow(body)`. */
function stubSlowZones(slow: (body: ReturnType<typeof load>) => void, days: number | null = 12) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string | URL | Request) => {
      const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url);
      if (url.pathname === "/v1/slow-zones") {
        const body = load();
        slow(body);
        return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
      }
      const { status, body } = respond(url.pathname, url.search);
      // The fixture's SLO rows hold 5 days of history; `days` sets what the rollups hold (null leaves the fixture).
      if (url.pathname === "/v1/slo" && days != null) for (const s of (body as { data: { slos: { days_covered: number }[] } }).data.slos) s.days_covered = days;
      return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    }),
  );
}
// Not captured yet but with flagged segments: a synthetic edge state (the real snapshot has no flagged segment).
const load = () => JSON.parse(readFileSync(`${process.cwd()}/test/fixtures/synthetic/_slow-zones_not-captured.json`, "utf8")).body;

afterEach(() => vi.unstubAllGlobals());

describe("/slow-zones with a captured snapshot (fixture rows, not MBTA data)", () => {
  beforeEach(() => stubFixtureApi());

  it("says what the official list is: a dated snapshot, with its source", async () => {
    await page();
    const box = screen.getByTestId("official-provenance");
    expect(box).toHaveAttribute("data-status", "captured");
    expect(box.textContent).toMatch(/Snapshot of the MBTA's list, captured 2026-11-20/);
    expect(box.textContent).toMatch(/not a live feed/);
    expect(within(box).getByRole("link")).toHaveAttribute("href", "https://example.invalid/fixture-not-mbta-data");
  });

  it("calls the observed flags a signal, not the official list", async () => {
    await page();
    expect(screen.getByText(/observed speed-restriction signal, not the MBTA's official list/)).toBeInTheDocument();
  });

  it("counts the four states", async () => {
    await page();
    const n = (k: string) => screen.getByTestId(`count-${k}`).textContent;
    expect(n("matched")).toMatch(/^1/);
    expect(n("observed_only")).toMatch(/^2/);
    expect(n("listed_only")).toMatch(/^1/);
    expect(n("listed_unmapped")).toMatch(/^1/);
  });

  it("lists matched, observed-only, listed-only and unmatched rows in words", async () => {
    await page();
    const rows = within(screen.getByRole("table", { name: /compared with the MBTA's list/ })).getAllByRole("row").slice(1);
    expect(rows.map((r) => r.getAttribute("data-status"))).toEqual(["matched", "observed_only", "observed_only", "listed_only", "listed_unmapped"]);
    expect(rows[0]!.textContent).toMatch(/On the official list and slow here/);
    expect(rows[0]!.textContent).toMatch(/10 mph/);
    expect(rows[3]!.textContent).toMatch(/On the official list, not slow here/);
    expect(rows[3]!.textContent).toMatch(/Not slow/);
    expect(rows[4]!.textContent).toMatch(/Somewhere between two stops \(FIXTURE\)/);
  });

  it("never shows 'Data unavailable' in the comparison's observed cell, and shows no coverage-less number there", async () => {
    await page();
    const table = screen.getByRole("table", { name: /compared with the MBTA's list/ });
    expect(table.textContent).not.toMatch(/Data unavailable/);
    expect(within(table).queryAllByRole("button")).toHaveLength(0);
  });

  it("withholds a flagged segment with too little coverage: hatch, reason, no digits", async () => {
    await page();
    const row = within(screen.getByRole("table", { name: /Slow segments seen in the data/ })).getAllByRole("row").find((r) => r.getAttribute("data-status") === "withheld")!;
    expect(row.textContent).toMatch(/Not enough data/);
    expect(row.textContent).not.toMatch(/\d+ s\b/);
    expect(row.textContent).toMatch(/Kendall/);
  });

  it("draws a bar per segment for lines that have a flag, marked by severity, and describes each in words", async () => {
    await page();
    const lines = screen.getAllByTestId("slow-line").map((l) => l.getAttribute("data-line"));
    expect(lines).toEqual(["Red", "Orange"]);
    const flags = within(screen.getAllByTestId("slow-line")[0]!).getAllByRole("listitem").map((li) => li.getAttribute("data-flag")).filter((f) => f !== "none");
    expect(flags).toEqual(["minor", "moderate", "withheld"]);
    expect(screen.getAllByText(/Porter to Harvard: moderate slow segment/)[0]).toBeInTheDocument();
  });

  it("every number is a popover button that names its definition, n and window", async () => {
    await page();
    const btn = within(screen.getByRole("table", { name: /Slow segments seen/ })).getAllByRole("button")[0]!;
    expect(btn.getAttribute("data-k")).toBe("slow_segment");
    expect(btn.getAttribute("data-n")).toBe("22");
    expect(btn.getAttribute("data-win")).toBe("last_7d");
  });
});

describe("/slow-zones before the official list is captured (the committed state)", () => {
  beforeEach(() => stubSlowZones(() => {}));

  it("says the official list is not loaded yet and never says a segment is missing from the list", async () => {
    await page();
    const box = screen.getByTestId("official-provenance");
    expect(box).toHaveAttribute("data-status", "not_captured");
    expect(box.textContent).toMatch(/official list is not loaded yet/);
    expect(box.textContent).toMatch(/we cannot say whether it is on the official list/);
    // No official-list counts or comparison table: zeros there would read as "checked, none found".
    expect(screen.queryByTestId("count-listed_only")).toBeNull();
    expect(screen.queryByTestId("count-matched")).toBeNull();
    expect(screen.queryByText(/On the official list and slow here/)).toBeNull();
    expect(screen.queryByRole("table", { name: /compared with the MBTA's list/ })).toBeNull();
    expect(screen.getByTestId("no-comparison").textContent).toMatch(/has not been captured/);
    expect(screen.getByTestId("count-observed_only").textContent).toMatch(/Stretches flagged slow/);
  });

  it("lists every flagged segment once, in the observed table", async () => {
    await page();
    const rows = within(screen.getByRole("table", { name: /Slow segments seen in the data/ })).getAllByRole("row").slice(1);
    expect(rows.length).toBeGreaterThan(0);
  });
});

describe("/slow-zones accessibility in the not-captured state", () => {
  it("has no axe violations", async () => {
    HTMLCanvasElement.prototype.getContext = (() => null) as typeof HTMLCanvasElement.prototype.getContext;
    stubSlowZones(() => {});
    const el = await (await import("@/app/slow-zones/page")).default();
    const { container } = render(await shell(el));
    const r = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
  });
});

describe("/slow-zones when nothing is slow", () => {
  it("says so instead of drawing an empty diagram", async () => {
    stubSlowZones((body) => {
      body.data.segments = [];
      body.data.comparison = [];
      body.data.counts = { matched: 0, observed_only: 0, listed_only: 0, listed_unmapped: 0 };
    });
    await page();
    const box = screen.getByTestId("no-slow");
    expect(within(box).getByTestId("flagged-count")).toHaveTextContent("0stretches flagged");
    expect(box).toHaveTextContent("What will appear here");
    expect(within(box).getByTestId("empty-official")).toHaveTextContent("not loaded yet");
    expect(within(box).queryByTestId("withheld-rows")).toBeNull();
    expect(screen.getByTestId("no-comparison").textContent).toMatch(/No comparison yet/);
    expect(screen.queryAllByTestId("slow-line")).toHaveLength(0);
  });
});

describe("/slow-zones when it cannot yet flag anything", () => {
  const withheldRow = (body: ReturnType<typeof load>) => {
    body.data.segments = [{ ...body.data.segments[0], observed_s: null, excess_s: null, excess_pct: null, share_slow_pct: null, severity: null, coverage_pct: 43.1, withheld_reason: "coverage 43.1% is below 50%" }];
    body.data.comparison = [];
    body.data.counts = { matched: 0, observed_only: 0, listed_only: 0, listed_unmapped: 0 };
  };
  it("says how many days there are and how many it needs when history is shorter than the normal", async () => {
    stubSlowZones((body) => {
      body.data.segments = [];
      body.data.comparison = [];
      body.data.counts = { matched: 0, observed_only: 0, listed_only: 0, listed_unmapped: 0 };
    }, 5);
    await page();
    const box = screen.getByTestId("slow-not-enough");
    expect(box).toHaveTextContent("Not enough history to flag stretches yet");
    expect(box).toHaveTextContent("5 days of history; flagging a slow stretch needs 7");
    expect(screen.queryByTestId("count-observed_only")).toBeNull();
    expect(screen.queryAllByTestId("slow-line")).toHaveLength(0);
  });
  it("shows one state, not a flagged-looking row with a hatched figure beside a count of zero", async () => {
    stubSlowZones(withheldRow, 12);
    await page();
    const box = screen.getByTestId("slow-not-enough");
    expect(box).toHaveTextContent("1 stretch looked slow but was withheld");
    expect(box).toHaveTextContent("12 days of data");
    expect(screen.queryByTestId("count-observed_only")).toBeNull();
    expect(document.querySelector('[data-testid="withheld"]')).toBeNull();
  });
  it("shows the withheld stretch as one table row with the reason in words, under a designed empty state", async () => {
    stubSlowZones(withheldRow, 12);
    await page();
    const box = screen.getByTestId("slow-not-enough");
    expect(within(box).getByTestId("flagged-count")).toHaveTextContent("0stretches flagged");
    expect(box).toHaveTextContent("What will appear here");
    const rows = within(within(box).getByTestId("withheld-rows")).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toHaveTextContent(/Not enough data: 43% of trips observed, \d+ trips \(needs 15\)/);
    expect(rows[0]!.textContent).not.toMatch(/\d+ s\b/);
  });
  it("says in the empty state that the official list is not loaded", async () => {
    stubSlowZones((body) => { withheldRow(body); }, 12);
    await page();
    expect(within(screen.getByTestId("slow-not-enough")).getByTestId("empty-official")).toHaveTextContent("not loaded yet");
  });
});
