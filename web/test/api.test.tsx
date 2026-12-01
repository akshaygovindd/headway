import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ErrorState } from "@/components/ui";
import { getApi, MAX_CONCURRENT } from "@/lib/api";
import { PAGES, shell, stubFixtureApi } from "./helpers";

afterEach(() => vi.unstubAllGlobals());

describe("getApi", () => {
  it("returns a failure, not a throw, when the API is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));
    const r = await getApi("/lines");
    expect(r).toMatchObject({ ok: false, kind: "unavailable" });
  });

  it("maps a not_available 404 and an unreadable 502", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: "not_available", reason: "x" }), { status: 404 })),
    );
    expect(await getApi("/incidents")).toMatchObject({ ok: false, kind: "not_available" });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("bad gateway", { status: 502 })));
    expect(await getApi("/lines")).toMatchObject({ ok: false, kind: "unavailable", status: 502 });
  });

  it("returns the envelope on success", async () => {
    const body = { data: [1], coverage: {}, freshness: {}, provenance: {} };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 200 })));
    expect(await getApi("/lines")).toEqual({ ok: true, body });
  });
});

const envelope = { data: [1], coverage: {}, freshness: {}, provenance: {} };
const ok = () => new Response(JSON.stringify(envelope), { status: 200 });

describe("getApi under load", () => {
  it("never has more than MAX_CONCURRENT requests in flight and answers every caller", async () => {
    let inFlight = 0;
    let peak = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        inFlight += 1;
        peak = Math.max(peak, inFlight);
        await new Promise((go) => setTimeout(go, 5));
        inFlight -= 1;
        return ok();
      }),
    );
    const results = await Promise.all(Array.from({ length: 40 }, (_, i) => getApi(`/lines/L${i}/headways`)));
    expect(results.every((r) => r.ok)).toBe(true);
    expect(peak).toBeLessThanOrEqual(MAX_CONCURRENT);
    expect(peak).toBeGreaterThan(1); // bounded, not serialised
  });

  it("asks once for identical requests made at the same time", async () => {
    const f = vi.fn(async () => ok());
    vi.stubGlobal("fetch", f);
    const [a, b, c] = await Promise.all([getApi("/meta"), getApi("/meta"), getApi("/meta")]);
    expect(f).toHaveBeenCalledTimes(1);
    expect(a).toBe(b);
    expect(b).toBe(c);
    await getApi("/meta"); // no longer in flight: a new request (Next's own cache sits below this)
    expect(f).toHaveBeenCalledTimes(2);
  });

  it.each([429, 500, 502, 503])("retries once after a %i and returns the second answer", async (status) => {
    const f = vi
      .fn()
      .mockResolvedValueOnce(new Response("throttled", { status }))
      .mockResolvedValueOnce(ok());
    vi.stubGlobal("fetch", f);
    expect(await getApi("/lines")).toEqual({ ok: true, body: envelope });
    expect(f).toHaveBeenCalledTimes(2);
  });

  it("retries once after a network error, and gives up after the one retry", async () => {
    const f = vi.fn().mockRejectedValue(new TypeError("fetch failed"));
    vi.stubGlobal("fetch", f);
    expect(await getApi("/lines")).toMatchObject({ ok: false, kind: "unavailable", status: null });
    expect(f).toHaveBeenCalledTimes(2);
    const g = vi.fn().mockResolvedValue(new Response("down", { status: 503 }));
    vi.stubGlobal("fetch", g);
    expect(await getApi("/slo")).toMatchObject({ ok: false, status: 503 });
    expect(g).toHaveBeenCalledTimes(2);
  });

  it.each([404, 422])("does not retry a %i: it is an answer", async (status) => {
    const f = vi.fn().mockResolvedValue(new Response("{}", { status }));
    vi.stubGlobal("fetch", f);
    await getApi("/lines/x");
    expect(f).toHaveBeenCalledTimes(1);
  });

  it("rendering a page never exceeds the bound, and every page still renders", async () => {
    let inFlight = 0;
    let peak = 0;
    stubFixtureApi();
    const inner = globalThis.fetch;
    vi.stubGlobal("fetch", async (...a: Parameters<typeof fetch>) => {
      inFlight += 1;
      peak = Math.max(peak, inFlight);
      await new Promise((go) => setTimeout(go, 2));
      try {
        return await inner(...a);
      } finally {
        inFlight -= 1;
      }
    });
    await Promise.all(PAGES.map(async (p) => shell(await p.load())));
    expect(peak).toBeGreaterThan(0);
    expect(peak).toBeLessThanOrEqual(MAX_CONCURRENT);
  });
});

describe("ErrorState", () => {
  it("shows a friendly message when the service is down", () => {
    render(<ErrorState failure={{ ok: false, kind: "unavailable", status: null, message: "x" }} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Data unavailable right now");
  });

  it("says not published yet for a missing table", () => {
    render(<ErrorState failure={{ ok: false, kind: "not_available", status: 404, message: "x" }} what="Incidents" />);
    expect(screen.getByRole("status")).toHaveTextContent("Built — switches on with Release 3 (the incident tables)");
  });
});
