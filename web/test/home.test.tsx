import { render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { coverageState, covText } from "@/lib/coverage";
import { headwayRow } from "./fixtures";
import { PAGES, shell, stubFixtureApi } from "./helpers";

// Renders whole pages: under load (prepush in a clean clone) a test can pass 5 s, so this suite
// allows 15 s. Other suites keep the default timeout (vitest.config.ts).
vi.setConfig({ testTimeout: 15000 });

beforeEach(stubFixtureApi);
afterEach(() => vi.unstubAllGlobals());

async function home() {
  const page = PAGES.find((p) => p.name === "/")!;
  render(await shell(await page.load()));
}

describe("home page", () => {
  it("opens with the fixed headline, the 50% rule and how many lines are measured", async () => {
    await home();
    expect(screen.getByRole("heading", { level: 1 })).toBe(screen.getByTestId("hero"));
    expect(screen.getByTestId("hero")).toHaveTextContent("Boston subway service, measured from public feeds.");
    expect(screen.getByTestId("subhead")).toHaveTextContent("Every figure shows how much data it rests on. Below 50%, we withhold it.");
    // Seven lines have a figure the coverage rule lets us show; Red is withheld.
    const pill = screen.getByTestId("measured-pill");
    expect(pill).toHaveTextContent("7 of 8 lines above the 50% display threshold");
    // It names the line left out and why, in the words of the card.
    expect(within(pill).getByTestId("measured-detail")).toHaveTextContent("Red Line: spacing figure withheld, 35% coverage, below 50%");
    expect(within(pill).getByTestId("measured-detail").querySelectorAll("li")).toHaveLength(1);
    expect(screen.getByRole("link", { name: "How we measure →" })).toHaveAttribute("href", "/how-we-measure");
  });

  it("has a verdict strip under the subhead: heavy and light rail apart, median share observed, lines shown", async () => {
    await home();
    const strip = screen.getByTestId("verdict-strip");
    expect(screen.getByTestId("subhead").compareDocumentPosition(strip) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    // heavy rail is judged on spacing, light rail on on-time: separate cells, each with its own best and lowest
    const heavy = screen.getByTestId("verdict-heavy");
    const light = screen.getByTestId("verdict-light");
    expect(heavy).toHaveTextContent("Heavy rail · evenly spaced");
    expect(light).toHaveTextContent("Light rail · on time");
    for (const id of ["verdict-heavy-best", "verdict-heavy-worst", "verdict-light-best", "verdict-light-worst"]) {
      expect(within(strip).getByTestId(id).querySelector("a")).toHaveAttribute("href", expect.stringMatching(/^\/lines\//));
    }
    const heavyLines = ["Red Line", "Orange Line", "Blue Line"];
    for (const id of ["verdict-heavy-best", "verdict-heavy-worst"]) expect(heavyLines).toContain(within(heavy).getByTestId(id).querySelector("a")!.textContent);
    for (const id of ["verdict-light-best", "verdict-light-worst"]) expect(heavyLines).not.toContain(within(light).getByTestId(id).querySelector("a")!.textContent);
    expect(screen.getByTestId("verdict-coverage")).toHaveTextContent(/Median share of planned trips observed\d+%/);
    expect(screen.getByTestId("verdict-shown")).toHaveTextContent("7 of 8 lines shown");
    expect(within(strip).getByTestId("measured-pill")).toBeTruthy();
  });

  it("the lines pill reads 'N of M lines shown' with no second 'All shown'", async () => {
    await home();
    const summary = screen.getByTestId("measured-pill").querySelector("summary")!;
    expect(summary.textContent!.replace(/\s+/g, " ").trim()).toBe("7 of 8 lines shown Why not all? ▾");
    expect(screen.queryByText("All shown")).toBeNull();
  });

  it("shows a small builder line, after the hero and before the explanation, and GitHub only once, in the header", async () => {
    await home();
    const b = screen.getByTestId("builder");
    expect(b).toHaveTextContent("Built by Akshay Govind · data engineering & analytics engineering");
    expect(within(b).queryByRole("link")).toBeNull();
    const gh = screen.getAllByRole("link", { name: "GitHub" });
    expect(gh).toHaveLength(1);
    expect(gh[0]).toHaveAttribute("href", expect.stringContaining("github.com/"));
    expect(gh[0]!.closest("header")).not.toBeNull();
    expect(screen.getByTestId("hero").compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(b.compareDocumentPosition(screen.getByTestId("how-it-works")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("says how often it refreshes, and names the longest gap in fresh data on the heartbeat", async () => {
    await home();
    expect(screen.getByTestId("how-it-works")).toHaveTextContent("rebuilds its numbers hourly");
    expect(screen.getByTestId("longest-gap")).toHaveTextContent(/^(Longest gap in fresh data: .+ ET|No gap in fresh data in the last 24 hours)/);
  });

  it("lists the lines in fixed order with Red withheld and the others as measured", async () => {
    await home();
    const cards = within(screen.getByRole("list", { name: "Lines" })).getAllByRole("listitem");
    expect(cards.map((c) => within(c).getByRole("heading").textContent)).toEqual([
      "Red Line", "Orange Line", "Blue Line", "Green Line B", "Green Line C", "Green Line D", "Green Line E", "Mattapan Trolley",
    ]);
    // withheld: an em dash and the badge, with the coverage on its own track; no digits of the value
    expect(within(cards[0]!).getByTestId("withheld")).toHaveTextContent(/^Not enough data$/);
    expect(within(cards[0]!).getByTestId("metric")).toHaveTextContent(/^—Not enough data35% of gaps observed$/);
    expect(within(cards[0]!).getByTestId("coverage-badge")).toHaveAttribute("data-state", "withheld");
    // the disruption is one expandable line; the whole alert text is in it (cut by CSS, not by script)
    const chip = within(cards[0]!).getByTestId("disruption");
    expect(chip.tagName).toBe("DETAILS");
    expect(chip).toHaveTextContent("Service disruption: Shuttle buses replace Red Line trains between Broadway and North Quincy");
    expect(chip.querySelector("summary")).not.toBeNull();
    // Alert text is available, so nothing is inferred from incidents.
    expect(within(cards[0]!).queryByTestId("skipped")).toBeNull();
    // Every other line is the real snapshot: its badge says what its own coverage says.
    for (const [i, line] of [[1, "Orange"], [2, "Blue"]] as const) {
      const row = headwayRow(line);
      const badge = within(cards[i]!).getByTestId("coverage-badge");
      expect(badge).toHaveAttribute("data-state", coverageState(row.coverage_pct));
      expect(badge).toHaveTextContent(covText(row.coverage_pct, false, "gaps"));
    }
    const blue = headwayRow("Blue");
    expect(within(cards[2]!).getByTestId("figure")).toHaveTextContent(`${Math.round(blue.pct_within_band)}%`);
  });

  it("never colours the number by performance, and shows the secondary row only for a published figure", async () => {
    await home();
    for (const card of screen.getAllByTestId("line-card")) {
      const fig = within(card).queryByTestId("figure");
      if (fig) expect(fig.getAttribute("style") ?? "").not.toMatch(/color/);
      expect(card.querySelector(".line-card-bar")).not.toBeNull();
      const sec = within(card).queryByTestId("card-secondary");
      if (sec) expect(sec).toHaveTextContent(/Countdown error, 10–20 min\s*(\d+ s|~20 s)/);
    }
    // Red's accuracy is withheld, so it has no secondary row at all (no empty row)
    expect(within(screen.getAllByTestId("line-card")[0]!).queryByTestId("card-secondary")).toBeNull();
  });

  it("makes each card one link with the measured button outside it (nothing nested)", async () => {
    await home();
    for (const card of screen.getAllByTestId("line-card")) {
      expect(within(card).getAllByRole("link")).toHaveLength(1);
      expect(card.querySelector("a button, a [role=button]")).toBeNull();
      const link = within(card).getByRole("link");
      expect(link).toHaveAttribute("href", expect.stringMatching(/^\/lines\//));
      const btn = within(card).queryByRole("button", { name: "How this was measured" });
      if (btn) expect(link.contains(btn)).toBe(false);
    }
    // Red is withheld: its button says why instead; the others say how they were measured.
    const cards = screen.getAllByTestId("line-card");
    expect(within(cards[0]!).getByRole("button", { name: "Why there is no figure" })).toBeInTheDocument();
    expect(within(cards[2]!).getByRole("button", { name: "How this was measured" })).toBeInTheDocument();
  });

  it("draws a dashed disruption stretch on Red and hatches its withheld segments", async () => {
    await home();
    const stretches = screen.getAllByTestId("stretch");
    expect(stretches).toHaveLength(1);
    const label = screen.getByTestId("stretch-label");
    expect(label).toHaveTextContent("Service disruption: Shuttle buses replace Red Line trains between Broadway and North Quincy");
    // said once, as a banner above the strips, naming the lines it covers; nothing repeats under the row
    const banner = screen.getByTestId("disruption-banner");
    expect(banner).toContainElement(label);
    expect(banner).toHaveTextContent("Red Line");
    expect(banner.compareDocumentPosition(screen.getAllByTestId("network-row")[0]!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getAllByTestId("network-row")[0]!.closest("li")!.textContent).not.toContain("Shuttle buses");
    expect(screen.getAllByTestId("row-termini")).toHaveLength(8);
    expect(document.querySelectorAll('[data-testid="network-row"] [data-state="withheld"]').length).toBeGreaterThan(10);
    expect(document.querySelectorAll('[data-testid="network-row"] [data-state="even"]').length).toBeGreaterThan(10);
  });

  it("shows our own signals (heartbeat, checks, segment split) with the outage hour marked as ours", async () => {
    await home();
    const strip = screen.getByRole("region", { name: "How healthy is Headway's own data?" });
    expect(strip).toHaveTextContent("Capture heartbeat");
    const mix = within(strip).getByTestId("segment-mix");
    expect(mix.textContent).toMatch(/\d+ evenly spaced .* of \d+ stretches/);
    expect(strip.querySelector('[data-testid="checks"]')).toHaveTextContent(/\d+ failing · \d+ warning|all passing/);
    expect(strip.querySelector('[data-testid="checks"]')).toHaveTextContent("last 24 h");
    // The real fixture has failing checks: each is named, with why and the hours.
    const detail = strip.querySelector('[data-testid="checks-detail"]')!;
    expect(detail).toHaveTextContent(/Failing: Gap in fresh data\. The longest stretch without fresh MBTA data in the hour was too long \(10 of 24 hours\)/);
    expect(detail).toHaveTextContent(/Failing: Late data\./);
    expect(strip.querySelectorAll('[data-outage="true"]')).toHaveLength(1);
  });

  it("plots accuracy with withheld Red hatched and sub-floor values as ~20 s", async () => {
    await home();
    expect(screen.getAllByTestId("accuracy-withheld")).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "~20 s" }).length).toBeGreaterThan(0);
  });

  it("explains the five states", async () => {
    await home();
    const key = screen.getByTestId("state-key");
    for (const name of ["Shown", "Partial", "Not enough data", "Our data gap", "Service disruption"]) expect(key).toHaveTextContent(name);
  });
});

describe("home page without the new endpoints", () => {
  it("shows checks n/a and falls back to the segment header, then to the inferred skip label", async () => {
    const real = (await import("../scripts/mock-api.mjs")).respond;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string | URL | Request) => {
        const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url);
        const gone = url.pathname === "/v1/pipeline/checks" || url.pathname.endsWith("/disruptions");
        const { status, body } = gone ? { status: 404, body: { error: "not_available", reason: "not in this export" } } : real(url.pathname, url.search);
        return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
      }),
    );
    await home();
    expect(screen.getByTestId("checks")).toHaveTextContent("not published");
    const cards = within(screen.getByRole("list", { name: "Lines" })).getAllByRole("listitem");
    expect(within(cards[0]!).getByTestId("disruption")).toHaveTextContent("Shuttle buses replace Red Line trains");
  });
});

describe("pages when the API has nothing", () => {
  it("/forecast shows an error state per line instead of waiting on data", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ error: "not_found" }), { status: 404 })));
    const page = PAGES.find((p) => p.name === "/forecast")!;
    render(await shell(await page.load()));
    expect(screen.getAllByTestId("error-state").length).toBe(8);
    expect(screen.queryByText("Loading")).toBeNull();
  });

  it("/data lists the contracts without the API", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 503 })));
    const page = PAGES.find((p) => p.name === "/data")!;
    render(await shell(await page.load()));
    expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    expect(screen.queryByText("Loading")).toBeNull();
  });
});

describe("data outages are never incidents", () => {
  it("the guard drops outage-only incidents and the page does not list them", async () => {
    const { isRealIncident } = await import("@/lib/site-data");
    const base = { incident_id: "x", line: "Red", direction_id: 0, start_ts: "2026-11-24T14:00:00-05:00", end_ts: "2026-11-24T16:00:00-05:00", n_hours: 2, is_open: false, thresholds_crossed: ["skipped"], min_coverage_pct: 60, mean_coverage_pct: 60, coverage_pct: 60, n_outage_hours_inside: 0, match_status: null, alert_lag_s: null, summary_text: "x", template_used: true };
    expect(isRealIncident(base)).toBe(true);
    expect(isRealIncident({ ...base, n_outage_hours_inside: 2 })).toBe(false); // outage hours counted as incident hours
    expect(isRealIncident({ ...base, thresholds_crossed: ["data_outage"] })).toBe(false);
    expect(isRealIncident({ ...base, n_hours: 1, end_ts: "2026-11-24T15:00:00-05:00" })).toBe(false);
    expect(isRealIncident({ ...base, end_ts: null, n_outage_hours_inside: 3 })).toBe(true);
  });

  it("a poisoned API response never reaches the Incidents page", async () => {
    const { respond } = await import("../scripts/mock-api.mjs");
    vi.stubGlobal("fetch", vi.fn(async (input: string | URL | Request) => {
      const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : (input as Request).url);
      const { status, body } = respond(url.pathname, url.search);
      if (url.pathname === "/v1/incidents") {
        const b = JSON.parse(JSON.stringify(body));
        b.data.incidents.push({ ...b.data.incidents[0], incident_id: "outage-1", n_hours: 2, end_ts: "2026-11-24T10:00:00-05:00", start_ts: "2026-11-24T08:00:00-05:00", n_outage_hours_inside: 2, thresholds_crossed: ["skipped"] });
        return new Response(JSON.stringify(b), { status });
      }
      return new Response(JSON.stringify(body), { status });
    }));
    const page = PAGES.find((p) => p.name === "/incidents")!;
    render(await shell(await page.load()));
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(3); // i1, i2, i3 only (an incident is an h3 under its day)
  });

  it("the incidents fixture is internally consistent: evaluated plus outage hours fit the span", async () => {
    const { respond } = await import("../scripts/mock-api.mjs");
    const { isRealIncident } = await import("@/lib/site-data");
    const body = respond("/v1/incidents", "").body as { data: { incidents: Parameters<typeof isRealIncident>[0][] } };
    for (const i of body.data.incidents) expect(isRealIncident(i), i.incident_id).toBe(true);
  });
});

describe("accuracy plot labels", () => {
  it("names the statistic on the plot and in the legend and says the ring is not a confidence interval", async () => {
    await home();
    const section = document.getElementById("accuracy")!;
    expect(within(section).getByTestId("accuracy-axis")).toHaveTextContent("Median absolute error (s)");
    const legend = within(section).getByRole("list", { name: "Legend" });
    expect(legend).toHaveTextContent("Dot: median absolute error, 0–5 min ahead");
    // The chart leads with the 10-20 minute horizon, where lines differ (0-5 is mostly the timing floor).
    expect(legend.textContent!.indexOf("10–20 min ahead")).toBeLessThan(legend.textContent!.indexOf("0–5 min ahead"));
    const first = screen.getAllByRole("list", { name: "Prediction accuracy by line" })[0]!.querySelector("li")!.textContent!;
    expect(first.indexOf("10–20 min")).toBeLessThan(first.indexOf("0–5 min"));
    expect(legend).toHaveTextContent("Ring: median absolute error, 10–20 min ahead");
    expect(section).toHaveTextContent(/not a confidence interval/);
  });

  it("is a fixed two-column grid, 10–20 min then 0–5 min, with the timing limit named once under the near column", async () => {
    await home();
    const section = document.getElementById("accuracy")!;
    expect(within(section).getByTestId("timing-limit")).toHaveTextContent("~20 s — our timing limit");
    const rows = within(section).getByRole("list", { name: "Prediction accuracy by line" }).querySelectorAll(":scope > li");
    expect(rows).toHaveLength(8);
    for (const r of rows) {
      expect(r.className).toContain("sm:grid-cols-[11rem_15rem_minmax(9rem,1fr)_minmax(9rem,1fr)]");
      const far = r.querySelector('[data-testid="accuracy-far"]')!;
      const near = r.querySelector('[data-testid="accuracy-near"]')!;
      expect(far.compareDocumentPosition(near) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    expect(within(section).getByTestId("accuracy-axis").className).toContain("sm:grid-cols-[11rem_15rem_minmax(9rem,1fr)_minmax(9rem,1fr)]");
  });
});
