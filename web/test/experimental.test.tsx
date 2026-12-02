import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { respond } from "../scripts/mock-api.mjs";
import { PAGES, shell } from "./helpers";

// The deployed site has Releases 3 and 4 off: those endpoints answer 404 not_available. No page
// may fail, and none needs a language-model key (the site calls no model).
vi.setConfig({ testTimeout: 30000 });

const OFF = [
  /^\/v1\/forecast\//,
  /^\/v1\/incidents/,
  /^\/v1\/slow-zones/,
  /^\/v1\/accessibility/,
  /^\/v1\/pipeline\/heartbeat/,
  /^\/v1\/lines\/[^/]+\/(segments|marey|trip-time|trip-time-budget|spacing-by-hour|disruptions)/,
];

beforeEach(() => {
  vi.stubEnv("OPENAI_API_KEY", "");
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string | URL | Request) => {
      const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url);
      if (OFF.some((re) => re.test(url.pathname))) {
        const body = { error: "not_available", reason: "not published yet: Release 3 and 4 are off" };
        return new Response(JSON.stringify(body), { status: 404, headers: { "content-type": "application/json" } });
      }
      const { status, body } = respond(url.pathname, url.search);
      return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    }),
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  cleanup();
});

describe("site with Releases 3 and 4 off and no AI key", () => {
  it.each(PAGES.map((p) => [p.name, p] as const))("%s renders a page with a heading", async (_name, page) => {
    render(await shell(await page.load()));
    expect(screen.getAllByRole("heading").length).toBeGreaterThan(0);
    expect(screen.getAllByRole("link", { name: "Methodology" }).length).toBeGreaterThan(0);
  });

  it("the forecast and incident pages say they are experimental and name the status table", async () => {
    for (const path of ["/forecast", "/incidents"]) {
      const page = PAGES.find((p) => p.name === path)!;
      render(await shell(await page.load()));
      const note = screen.getByTestId("experimental-note");
      expect(note).toHaveTextContent(/Experimental/);
      expect(note.querySelector("a")).toHaveAttribute("href", expect.stringContaining("docs/STATUS.md"));
      cleanup();
    }
  });

  it("the about page and the footer link to the status table; experimental pages are in the footer, not the nav", async () => {
    const about = PAGES.find((p) => p.name === "/about")!;
    render(await shell(await about.load()));
    const status = screen.getAllByRole("link", { name: /status table|Status/ });
    expect(status.length).toBeGreaterThanOrEqual(2);
    const nav = within(screen.getByRole("navigation", { name: "Main" })).getAllByRole("link").map((l) => l.textContent);
    expect(nav).not.toContain("Incidents");
    expect(nav).not.toContain("Forecast");
    const footer = within(screen.getByRole("list", { name: "Lab" })).getAllByRole("link").map((l) => l.getAttribute("href"));
    expect(footer).toEqual(["/incidents", "/forecast"]);
    expect(screen.getByTestId("experimental-links")).toHaveTextContent("Lab");
    expect(screen.getByRole("list", { name: "Lab" })).toHaveTextContent("Forecast (not validated)");
  });

  it("the footer links About, Slow zones and Elevators, so no page is reachable only from a home card", async () => {
    const about = PAGES.find((p) => p.name === "/about")!;
    render(await shell(await about.load()));
    const links = within(screen.getByRole("contentinfo")).getAllByRole("link").map((l) => l.getAttribute("href"));
    for (const href of ["/about", "/slow-zones", "/accessibility", "/data", "/incidents", "/forecast"]) expect(links).toContain(href);
  });

  it("the home page does not claim independent computation", async () => {
    const home = PAGES.find((p) => p.name === "/")!;
    render(await shell(await home.load()));
    expect(document.body.textContent).not.toMatch(/independently computed/i);
  });
});
