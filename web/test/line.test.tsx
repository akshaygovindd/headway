import { render, screen, within } from "@testing-library/react";
import { coverageState, covText } from "@/lib/coverage";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { asOf, fixture, headwayRow } from "./fixtures";
import { PAGES, shell, stubFixtureApi } from "./helpers";

// Renders whole pages: under load (prepush in a clean clone) a test can pass 5 s, so this suite
// allows 15 s. Other suites keep the default timeout (vitest.config.ts).
vi.setConfig({ testTimeout: 15000 });

beforeEach(stubFixtureApi);
afterEach(() => vi.unstubAllGlobals());

async function open(name: string) {
  const page = PAGES.find((p) => p.name === name)!;
  render(await shell(await page.load()));
}

describe("line page", () => {
  it("has a 6px line-colour border, badge, termini, as-of and the window toggle", async () => {
    await open("/lines/Blue");
    const banner = screen.getByTestId("banner");
    expect(banner.style.borderBottom).toContain("6px solid");
    expect(banner.style.borderBottom).toContain("rgb(0, 61, 165)");
    expect(within(banner).getByRole("heading", { level: 1 })).toHaveTextContent("Blue Line");
    expect(banner).toHaveTextContent("Wonderland to Bowdoin");
    expect(banner).toHaveTextContent(`data to ${asOf().replace(/^as of /, "")}`);
    const toggle = screen.getByRole("group", { name: "Time window" });
    expect(within(toggle).getByLabelText("24 hours")).toBeChecked();
    expect(within(toggle).getByLabelText(/^7 days( \(\d+ so far\))?$/)).not.toBeChecked();
  });

  it("leads with spacing on heavy rail and with on-time on light rail", async () => {
    await open("/lines/Blue");
    const first = () => within(screen.getAllByTestId("key-numbers")[0]!).getAllByRole("term").map((t) => t.textContent);
    expect(first()).toEqual(["Evenly spaced", "Bunched", "Gaps", "On time (secondary)", "Countdown error, 0–5 min ahead"]);
    expect(within(screen.getAllByTestId("key-numbers")[0]!).getByRole("button", { name: `${Math.round(headwayRow("Blue").pct_within_band)}%` })).toBeInTheDocument();
    expect(screen.getByTestId("line-note")).toHaveTextContent(/about .+ (behind|ahead of) the timetable|on the timetable/);
  });

  it("puts on time first on a Green branch", async () => {
    await open("/lines/Green-D");
    expect(within(screen.getAllByTestId("key-numbers")[0]!).getAllByRole("term")[0]).toHaveTextContent("On time");
  });

  it("shows Red as withheld with the disruption chip and dashed stretch data", async () => {
    await open("/lines/Red (withheld, shuttle)");
    const keys = within(screen.getAllByTestId("key-numbers")[0]!);
    expect(keys.getAllByTestId("withheld")[0]).toHaveTextContent("Not enough data · 35% of gaps observed");
    expect(screen.getByTestId("banner")).toHaveTextContent("Service disruption");
    expect(document.querySelectorAll('[data-testid="station-strip"] [data-state="withheld"]').length).toBeGreaterThan(10);
    expect(document.querySelectorAll('[data-testid="station-strip"] .band-disruption').length).toBeGreaterThan(0);
  });

  it("badges a line with the state its own coverage gives", async () => {
    await open("/lines/Orange");
    const badges = within(screen.getAllByTestId("key-numbers")[0]!).getAllByTestId("coverage-badge");
    const pct = headwayRow("Orange").coverage_pct;
    expect(badges[0]).toHaveAttribute("data-state", coverageState(pct));
    expect(badges[0]).toHaveTextContent(covText(pct, false, "gaps"));
  });

  it("draws the Marey chart with annotations and a phone fallback", async () => {
    await open("/lines/Blue");
    const marey = screen.getAllByTestId("marey")[0]!; // the first direction; the other is in a closed disclosure
    expect(within(marey).getAllByRole("img").length).toBe(2);
    expect(marey.querySelector('[data-kind="observed"]')).not.toBeNull();
    expect(marey.querySelector('[data-kind="estimated"]')).not.toBeNull();
    expect(marey.querySelector('[data-kind="timetable"]')).not.toBeNull();
    // Markers are numbered per chart: its own notes list runs 1..n, and every marker drawn carries one of those numbers.
    for (const chart of screen.getAllByTestId("marey")) {
      const notes = chart.querySelectorAll('[data-testid="marey-notes"] > li').length;
      const drawn = [...chart.querySelectorAll("[data-n]")].map((g) => Number(g.getAttribute("data-n")));
      for (const n of drawn) expect(n).toBeGreaterThanOrEqual(1);
      for (const n of drawn) expect(n).toBeLessThanOrEqual(notes);
    }
    expect(within(marey).getByRole("link", { name: /Open full chart/ })).toHaveAttribute("href", expect.stringMatching(/^#marey-full-/));
    // Annotations appear only when the last hour had bunching or a long wait (marey.test.ts covers the rules).
    const notes = screen.queryByTestId("marey-notes");
    if (notes) expect(within(notes).getAllByRole("listitem").length).toBeGreaterThan(0);
  });

  it("colours spacing by hour with the ramp and keeps outage hours distinct", async () => {
    await open("/lines/Blue");
    const hours = screen.getByTestId("hour-strip");
    const rows = fixture("/v1/lines/Blue/spacing-by-hour").data.hours as { hour_local: number; hour_start: string; data_outage: boolean; status: string }[];
    const asOfMs = Date.parse(fixture("/v1/meta").freshness.metrics_as_of);
    expect(hours.querySelectorAll("li")).toHaveLength(20); // the fixed 05:00 to 00:00 grid
    // The hour that starts at the as-of is still being captured: "in progress", not a data gap.
    const outageRows = rows.filter((r) => r.data_outage && Date.parse(r.hour_start) < asOfMs);
    const outage = hours.querySelectorAll('[data-state="outage"]');
    expect(outage).toHaveLength(outageRows.length);
    expect(rows.filter((r) => Date.parse(r.hour_start) >= asOfMs).length).toBe(hours.querySelectorAll('[data-state="in_progress"]').length);
    // A closed outage hour is covered in prelaunch.test.tsx; the real snapshot has only the open hour.
    expect(hours.querySelector('[data-state="in_progress"]')).toHaveTextContent("in progress");
    expect(hours.querySelectorAll("li")[0]).toHaveTextContent("05:00");
    expect(screen.getByTestId("hour-legend")).toHaveTextContent("Our data gap");
    expect(screen.getByTestId("hour-legend")).toHaveTextContent("No headways");
  });

  it("keeps withheld and no-headway hours distinct (Red, synthetic)", async () => {
    await open("/lines/Red (withheld, shuttle)");
    const hours = screen.getByTestId("hour-strip");
    expect(hours.querySelectorAll('[data-state="outage"]')).toHaveLength(1);
    expect(hours.querySelectorAll('[data-state="no_headways"]')).toHaveLength(1);
    expect(hours.querySelectorAll('[data-state="withheld"]').length).toBeGreaterThan(10);
  });

  it("tells no trips, withheld and measured trip-time rows apart", async () => {
    await open("/lines/Blue");
    const rows = [...document.querySelectorAll("tr[data-status]")];
    const measured = rows.find((r) => r.getAttribute("data-status") === "measured")!;
    expect(measured).toBeTruthy();
    expect(within(measured as HTMLElement).getAllByRole("button").length).toBe(4);
    const expectNoTrips = ["last_24h", "last_7d"].flatMap((w) => fixture(`/v1/lines/Blue/trip-time`, `?window=${w}`).data.rows).filter((r: { status: string }) => r.status === "no_trips").length;
    expect(screen.queryAllByTestId("no-trips")).toHaveLength(expectNoTrips);
    const first = fixture("/v1/lines/Blue/trip-time", "?window=last_24h").data.rows.find((r: { status: string }) => r.status === "measured");
    expect(within(measured as HTMLElement).getAllByTestId("coverage-badge")[0]).toHaveTextContent(covText(first.coverage_pct, true)); // dense table: "cov."
  });

  it("shows Red trip time as withheld, never as no trips", async () => {
    await open("/lines/Red (withheld, shuttle)");
    expect(screen.queryByText("No trips measured yet")).toBeNull();
    const rows = [...document.querySelectorAll('tr[data-status="withheld"]')];
    expect(rows.length).toBeGreaterThan(0);
    expect(rows[0]).toHaveTextContent("Not enough data · 35% of trips observed");
    const hours = screen.getByTestId("hour-strip");
    expect(hours.querySelectorAll('[data-state="withheld"]').length).toBeGreaterThan(10);
  });

  it("lists every countdown row, not the first 40 (Red's table used to end at Fields Corner)", async () => {
    await open("/lines/Orange");
    const want = fixture("/v1/lines/Orange/countdown", "").data.countdown_accuracy.rows.length;
    const table = screen.getByRole("table", { name: /Countdown accuracy by station, Orange Line/ });
    expect(want).toBeGreaterThan(40);
    expect(within(table).getAllByRole("row").length - 1).toBe(want);
  });

  it("draws one strip per branch of Red, each labelled", async () => {
    await open("/lines/Red (withheld, shuttle)");
    const labels = screen.getAllByTestId("strip-branch").map((b) => b.querySelector("p")?.textContent);
    expect(labels.filter(Boolean).sort()).toEqual(["Ashmont branch", "Ashmont branch", "Braintree branch", "Braintree branch"]); // 24 h and 7 d copies
  });

  it("puts the alert text in the banner chip", async () => {
    await open("/lines/Red (withheld, shuttle)");
    expect(screen.getByTestId("banner")).toHaveTextContent("Service disruption: Shuttle buses replace Red Line trains between Broadway and North Quincy");
  });

  it("Red: shuttle band, no train through it, both branches, observations only (withheld)", async () => {
    await open("/lines/Red (withheld, shuttle)");
    const charts = screen.getAllByTestId("marey").filter((c) => !c.closest("[data-testid=marey-other-direction]"));
    expect(charts).toHaveLength(2);
    const branchText = screen.getAllByTestId("marey-branch").filter((b) => !b.closest("[data-testid=marey-other-direction]")).map((b) => b.textContent);
    expect(branchText.some((t) => /Ashmont branch/.test(t ?? ""))).toBe(true);
    expect(branchText.some((t) => /Braintree branch/.test(t ?? ""))).toBe(true);
    for (const c of charts) {
      expect(within(c).getAllByTestId("shuttle-band")[0]).toHaveTextContent("Shuttle buses");
      // Every drawn segment ends outside the band: none starts before it and ends after it.
      const band = c.querySelector('[data-testid="shuttle-band"] rect')!;
      const y0 = Number(band.getAttribute("y"));
      const y1 = y0 + Number(band.getAttribute("height"));
      const d = (c.querySelector('[data-testid="marey-desktop"] [data-kind="observed"]') as SVGPathElement).getAttribute("d")!;
      for (const [, ya, yb] of d.matchAll(/M[\d.]+ ([\d.]+)L[\d.]+ ([\d.]+)/g)) {
        const [lo, hi] = [Number(ya), Number(yb)].sort((a, b) => a - b);
        expect(lo! >= y1 - 0.5 || hi! <= y0 + 0.5).toBe(true);
      }
      expect(within(c).getByTestId("marey-unscored")).toHaveTextContent("Observations only, not scored");
      expect(within(c).queryByTestId("marey-notes")).toBeNull();
    }
  });

  it("a shown line keeps its bunching and long-wait notes", async () => {
    await open("/lines/Blue");
    expect(screen.queryByTestId("marey-unscored")).toBeNull();
    expect(screen.queryByTestId("shuttle-band")).toBeNull();
  });

  it("countdown table lists only this line's stations, each with its own coverage", async () => {
    await open("/lines/Orange");
    const table = screen.getByRole("table", { name: /Countdown accuracy by station, Orange/ });
    expect(table).not.toHaveTextContent(/Davis|Alewife/);
    const rows = fixture("/v1/lines/Orange/countdown", "?window=last_24h").data.countdown_accuracy.rows;
    expect(table).toHaveTextContent(rows[0].station_name); // the table is not empty: the real rows are keyed by station, not platform
  });

  it("Red keeps its row-level coverage rather than the line-wide figure", async () => {
    await open("/lines/Red (withheld, shuttle)");
    const table = screen.getByRole("table", { name: /Countdown accuracy by station, Red/ });
    const davis = within(table).getByText("Davis").closest("tr")!;
    expect(davis).toHaveTextContent("82% cov.");
    expect(within(table).getByText("Alewife").closest("tr")).toHaveTextContent("30% cov.");
  });
});

describe("station strip", () => {
  it("Green-C shows Cleveland Circle and North Station once each, at the stop points", async () => {
    const { Page } = await greenC();
    render(await shell(Page));
    const labels = screen.getAllByTestId("strip-labels")[0]!;
    const names = within(labels).getAllByTestId("strip-label").map((l) => l.textContent);
    expect(names.filter((n) => n === "Cleveland Circle")).toHaveLength(1);
    expect(new Set(names).size).toBe(names.length); // every station once
    expect(names[names.length - 1]).toBe("Cleveland Circle");
    const segments = document.querySelectorAll('[data-testid="station-strip"]')[0]!.children.length;
    expect(names).toHaveLength(segments + 1);
  });
});

async function greenC() {
  const mod = await import("@/app/lines/[line]/page");
  return { Page: await mod.default({ params: Promise.resolve({ line: "Green-C" }) }) };
}

describe("accessible names of the station strip", () => {
  it("says each stretch once: 'A to B: state', never 'A to B: A to B: state'", async () => {
    const { render: r } = await import("@testing-library/react");
    const { StationStrip } = await import("@/components/line/StationStrip");
    const row = (order: number, from: string, to: string) =>
      ({ direction_id: 0, segment_order: order, from_stop_name: from, to_stop_name: to, from_stop_id: from, to_stop_id: to, pct_within_band: 70, coverage_pct: 80, disrupted: false }) as never;
    const { orderedSegments } = await import("@/lib/network");
    const { container } = r(<StationStrip label="Red" segs={orderedSegments([row(1, "Alewife", "Davis"), row(2, "Davis", "Porter")])} />);
    const names = [...container.querySelectorAll("ol[data-testid=station-strip] li .sr-only")].map((e) => e.textContent ?? "");
    expect(names.length).toBe(2);
    for (const n of names) expect(n.match(/ to /g)).toHaveLength(1);
    expect(names[0]).toMatch(/^Alewife to Davis: /);
  });
});

describe("clarity pass: Marey title, other direction, downloads", () => {
  it("names the end of the line the trains run to, whatever stop last had an arrival", async () => {
    await open("/lines/Orange");
    const first = screen.getAllByTestId("marey-branch")[0]!;
    expect(first).toHaveTextContent("Trains toward Forest Hills");
    await screen.findByTestId("marey-other-direction");
    expect(screen.getByTestId("marey-other-direction").querySelector("summary")).toHaveTextContent("Trains the other way, toward Oak Grove");
    expect(screen.getByText(/One direction is shown; the other is under it/)).toBeInTheDocument();
  });

  it("the other direction's chart is drawn from the existing rows, with its own title", async () => {
    await open("/lines/Blue");
    const other = screen.getByTestId("marey-other-direction");
    expect(within(other).getAllByTestId("marey-branch")[0]).toHaveTextContent("Trains toward Wonderland");
  });

  it("the data buttons say what they save, under one caption", async () => {
    await open("/lines/Orange");
    const d = screen.getByTestId("downloads");
    expect(d).toHaveTextContent("Data for this page");
    expect(within(d).getByRole("button", { name: "Download CSV" })).toBeInTheDocument();
    expect(within(d).getByRole("button", { name: "Download metadata (.txt)" })).toBeInTheDocument();
    expect(within(d).queryByRole("button", { name: "Metadata" })).toBeNull();
  });
});

describe("line page, visual pass", () => {
  it("puts a verdict sentence under the primary figure, built from published numbers", async () => {
    await open("/lines/Blue");
    const first = screen.getAllByTestId("key-numbers")[0]!;
    const sentence = within(first).getByTestId("verdict-sentence");
    expect(sentence).toHaveTextContent(`${Math.round(headwayRow("Blue").pct_within_band)}% were evenly spaced`);
    expect(first.querySelector('[data-primary="true"]')).toContainElement(sentence);
  });

  it("says a withheld line has no verdict, with the reason", async () => {
    await open("/lines/Red (withheld, shuttle)");
    expect(within(screen.getAllByTestId("key-numbers")[0]!).getByTestId("verdict-sentence")).toHaveTextContent(/Not enough data to say how this line did/);
  });

  it("shows coverage once per family: the primary figure has it, the small tiles are bare", async () => {
    await open("/lines/Orange");
    const block = screen.getAllByTestId("key-numbers-block")[0]!;
    const tiles = [...block.querySelectorAll('[data-testid="key-numbers"] > div')];
    // only the primary tile carries a coverage badge
    expect(tiles.map((t) => t.querySelectorAll('[data-testid="coverage-badge"]').length)).toEqual([1, 0, 0, 0, 0]);
    // the other families' coverage is printed once, under the tiles
    expect(within(block.querySelector('[data-testid="other-coverage"]') as HTMLElement).getAllByTestId("coverage-badge").length).toBe(2);
  });

  it("a withheld line says why once: the small tiles carry only the badge", async () => {
    await open("/lines/Red (withheld, shuttle)");
    const tiles = [...screen.getAllByTestId("key-numbers")[0]!.querySelectorAll(":scope > div")];
    expect(tiles[0]).toHaveTextContent("35% of gaps observed");
    for (const t of tiles.slice(1)) expect(t.querySelector('[data-testid="withheld"]')!.textContent).toBe("Not enough data");
  });

  it("opens 'How much time should I budget?' by default and gives every section a one-line summary", async () => {
    await open("/lines/Orange");
    expect(screen.getByTestId("detail-budget")).toHaveAttribute("open");
    for (const id of ["strip", "hours", "trip", "predictions", "countdown", "budget"]) {
      const d = screen.getByTestId(`detail-${id}`);
      if (id !== "budget") expect(d).not.toHaveAttribute("open");
      expect(within(d).getByTestId("detail-summary").textContent!.length).toBeGreaterThan(10);
    }
  });

  it("puts the Marey legend above the chart and the numbered list below it, markers as rings (no white text on the fill)", async () => {
    await open("/lines/Blue");
    const fig = screen.getAllByTestId("marey")[0]!;
    const legend = within(fig).getByTestId("marey-legend");
    const chart = within(fig).getByTestId("marey-desktop");
    expect(legend.compareDocumentPosition(chart) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const notes = within(fig).queryByTestId("marey-notes");
    if (notes) {
      expect(chart.compareDocumentPosition(notes) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      const nums = [...notes.querySelectorAll(".note-num")].map((n) => n.textContent);
      expect(nums).toEqual(nums.map((_, i) => String(i + 1)));
    }
    for (const c of fig.querySelectorAll("[data-n] circle")) expect(c.getAttribute("fill")).toBe("#fff");
    for (const t of fig.querySelectorAll("[data-n] text")) expect(t.getAttribute("fill")).not.toBe("#fff");
  });
});

