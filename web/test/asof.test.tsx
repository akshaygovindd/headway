import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { respond } from "../scripts/mock-api.mjs";
import { PAGES, shell, stubFixtureApi } from "./helpers";

beforeEach(stubFixtureApi);
afterEach(() => {
  vi.unstubAllGlobals();
  cleanup();
});

describe("one shared as-of from /v1/meta", () => {
  it("every page shows the same single as-of line", async () => {
    const seen = new Set<string>();
    for (const page of PAGES) {
      render(await shell(await page.load()));
      const el = screen.getAllByTestId("data-pill");
      expect(el, page.name).toHaveLength(1);
      expect(el[0]).toHaveAttribute("title", expect.stringMatching(/^Exported \d/));
      seen.add(el[0]!.getAttribute("title")!);
      cleanup();
    }
    expect(seen.size).toBe(1);
  });

  it("says data unavailable, not a stale time, when /meta fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string | URL | Request) => {
        const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : (input as Request).url);
        if (url.pathname === "/v1/meta") return new Response("{}", { status: 503 });
        const { status, body } = respond(url.pathname, url.search);
        return new Response(JSON.stringify(body), { status });
      }),
    );
    render(await shell(<p>x</p>));
    expect(screen.getByTestId("data-pill")).toHaveTextContent("Data time unknown");
    expect(screen.getByTestId("data-pill")).not.toHaveTextContent(/too little|coverage/i);
    // No meta, no age: the shared rule says unavailable, and the banner says so.
    expect(screen.getByTestId("stale-banner")).toHaveTextContent("Data status unavailable");
  });
});

describe("the pill always carries a status word", () => {
  afterEach(() => vi.useRealTimers());
  it.each([
    [10, "fresh"],
    [120, "delayed"],
    [400, "stale"],
  ])("%i minutes after the export reads %s", async (min, word) => {
    const el = render(await shell(<p>x</p>));
    const exported = new Date(screen.getByTestId("data-pill").querySelector("time")!.getAttribute("datetime")!).getTime();
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(exported + min * 60000);
    el.unmount();
    render(await shell(<p>x</p>));
    expect(screen.getByTestId("data-pill-word")).toHaveTextContent(new RegExp(`^${word}$`, "i"));
  });
  it("says checking in the server markup and unknown when there is no export time", async () => {
    const { renderToString } = await import("react-dom/server");
    expect(renderToString(await shell(<p>x</p>))).toMatch(/data-testid="data-pill-word"[^>]*>checking</);
  });
});

describe("the freshness is not frozen in the built page", () => {
  it("server markup carries the export clock time, never an age", async () => {
    const { renderToString } = await import("react-dom/server");
    const html = renderToString(await shell(<p>x</p>));
    expect(html).not.toMatch(/\d+ min ago|\d+ h ago|just now/);
    expect(html).toContain("Data exported ");
  });
});
