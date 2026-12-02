import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { StaleBanner } from "@/components/trust";
import { freshnessStatus, isBannerStatus, staleBannerText } from "@/lib/map";
import { respond } from "../scripts/mock-api.mjs";
import { shell, stubFixtureApi } from "./helpers";

// Renders whole pages: under load (prepush in a clean clone) a test can pass 5 s, so this suite
// allows 15 s. Other suites keep the default timeout (vitest.config.ts).
vi.setConfig({ testTimeout: 15000 });

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  cleanup();
});

describe("site-wide stale-data banner", () => {
  it("shows for stale (past 3 hours) and for an unknown age, not for delayed", () => {
    const shows = (age: number | null) => isBannerStatus(freshnessStatus(age));
    expect(shows(179)).toBe(false);
    expect(shows(181)).toBe(true);
    expect(shows(null)).toBe(true);
  });

  it("says the status is unavailable when the age is unknown", () => {
    expect(staleBannerText(null, null)).toMatch(/^Data status unavailable/);
    render(<StaleBanner exportedAt={null} />);
    expect(screen.getByTestId("stale-banner")).toHaveTextContent("Data status unavailable");
  });

  it("says how old the data is and that it is not live", () => {
    const t = staleBannerText(5 * 60 + 10, "14:00");
    expect(t).toMatch(/about 5 hours old/);
    expect(t).toMatch(/last updated 14:00 ET/);
    expect(t).toMatch(/not a live view/);
    expect(staleBannerText(60 * 72, null)).toMatch(/about 3 days old/);
  });

  it("renders from the export time in the browser", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-28T20:00:00Z"));
    render(<StaleBanner exportedAt="2026-11-28T15:00:00Z" />);
    expect(screen.getByTestId("stale-banner")).toHaveTextContent(/about 5 hours old/);
    cleanup();
    render(<StaleBanner exportedAt="2026-11-28T19:30:00Z" />);
    expect(screen.queryByTestId("stale-banner")).toBeNull();
  });
});

describe("home intro", () => {
  it("explains how Headway works in three sentences and links the methodology", async () => {
    stubFixtureApi();
    const el = await (await import("@/app/page")).default();
    render(await shell(el));
    const box = screen.getByTestId("how-it-works");
    const body = box.querySelector("p")!;
    expect(body.textContent!.replace(/Read the methodology\.$/, "").trim().split(/(?<=\.)\s/).length).toBe(3);
    expect(box.tagName).toBe("DETAILS"); // collapsed to one line, opened on demand
    expect(box.querySelector("summary")).toHaveTextContent("How Headway works");
    expect(box.querySelector("a")).toHaveAttribute("href", "/how-we-measure");
  });
});

describe("an unpublished table is said plainly", () => {
  it("forecast shows one not-published notice, not eight", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string | URL | Request) => {
        const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : (input as Request).url);
        if (url.pathname.startsWith("/v1/forecast")) return new Response(JSON.stringify({ error: "not_available", reason: "x" }), { status: 404 });
        const { status, body } = respond(url.pathname, url.search);
        return new Response(JSON.stringify(body), { status });
      }),
    );
    const el = await (await import("@/app/forecast/page")).default();
    render(await shell(el));
    expect(screen.getAllByTestId("error-state")).toHaveLength(1);
    expect(screen.getByTestId("error-state")).toHaveTextContent(/Built — switches on with Release 3 \(the forecast tables\)/);
    expect(screen.getByTestId("error-state")).not.toHaveTextContent(/Data unavailable/);
  });

  it("forecast says what the sign of a delay and the direction numbers mean", async () => {
    stubFixtureApi();
    const el = await (await import("@/app/forecast/page")).default();
    render(await shell(el));
    expect(screen.getByTestId("forecast-key")).toHaveTextContent(/negative is earlier/);
  });
});

describe("home with no segment health published", () => {
  it("does not announce zero stretches per state for a line with no segments", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string | URL | Request) => {
        const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : (input as Request).url);
        if (url.pathname.endsWith("/segments")) return new Response(JSON.stringify({ error: "not_available", reason: "x" }), { status: 404 });
        const { status, body } = respond(url.pathname, url.search);
        return new Response(JSON.stringify(body), { status });
      }),
    );
    const el = await (await import("@/app/page")).default();
    render(await shell(el));
    expect(screen.getAllByText("Built — switches on with Release 4 (the segment tables).").length).toBeGreaterThan(0);
    expect(document.body.textContent).not.toMatch(/0 evenly spaced, 0 with some bunching/);
  });
});

describe("the hour that has not closed", () => {
  it("is 'in progress', never 'capture was down'", async () => {
    const { HourStrip } = await import("@/components/line/HourStrip");
    const hour = (n: number, start: string, outage: boolean) => ({
      service_date: "2026-11-28", hour_local: n, hour_start: start, n_headways: outage ? 0 : 280, pct_within_band: outage ? null : 81, pct_bunched: null, pct_gap: null,
      scheduled_headways: 340, coverage_pct: outage ? 0 : 84, data_outage: outage, status: outage ? "outage" : "measured", withheld_reason: null,
    });
    render(<HourStrip hours={[hour(18, "2026-11-28T23:00:00Z", false), hour(19, "2026-11-29T00:00:00Z", true)] as never} asOf="2026-11-29T00:00:00Z" />);
    const open = screen.getByText("19:00").closest("li")!;
    expect(open).toHaveAttribute("data-state", "in_progress");
    expect(open.textContent).toMatch(/not finished yet/);
    expect(open.textContent).not.toMatch(/capture was down/);
    expect(screen.getByText("18:00").closest("li")).toHaveAttribute("data-state", "even");
    cleanup();
    // A closed hour with the same outage flag is still a real data gap.
    render(<HourStrip hours={[hour(18, "2026-11-28T23:00:00Z", true)] as never} asOf="2026-11-29T00:00:00Z" />);
    expect(screen.getByText("18:00").closest("li")).toHaveAttribute("data-state", "outage");
  });
});

describe("incident cards", () => {
  it("a withheld incident shows one notice, no empty 'Lasted', and its direction", async () => {
    stubFixtureApi();
    const el = await (await import("@/app/incidents/page")).default();
    render(await shell(el));
    const withheld = screen.getAllByTestId("incident-withheld");
    expect(withheld.length).toBeGreaterThan(0);
    for (const w of withheld) {
      const card = w.closest("li")!;
      expect(card.textContent).not.toMatch(/Lasted\s*(Not enough|$)/);
      expect(card.textContent!.match(/Not enough data/g)).toHaveLength(1);
    }
    expect(screen.getAllByText(/^Direction \d$/).length).toBeGreaterThan(0);
  });
});
