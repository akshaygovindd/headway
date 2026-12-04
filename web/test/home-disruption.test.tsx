import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { respond } from "../scripts/mock-api.mjs";
import { PAGES, shell } from "./helpers";

vi.setConfig({ testTimeout: 30000 });
afterEach(() => {
  vi.unstubAllGlobals();
  cleanup();
});

type Row = { direction_id: number; segment_order: number; from_stop_id: string; to_stop_id: string; from_stop_name: string; to_stop_name: string; disrupted: boolean };

/**
 * 4 Dec on the live API: Green B's alert named 12 stations and `/disruptions` listed all 12 stretches (both
 * directions), while `/segments` flagged one. Serve that shape over the fixtures: Green B and Green D
 * get an active alert; Green B's flags stay as they are (none or one), the alert covers the first 12 stretches.
 */
function stubAlert(covers: Record<string, [number, number][]>) {
  const text = "Green Line: Dec 4–7, no trains between North Station & Babcock St (B), St. Mary's St (C), Brookline Hills (D) & Heath St (E).";
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string | URL | Request) => {
      const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url);
      const m = /^\/v1\/lines\/([^/]+)\/disruptions$/.exec(url.pathname);
      if (m && covers[m[1]!]) {
        const seg = respond(`/v1/lines/${m[1]}/segments`, "?window=last_24h").body as { data: { rows: Row[] } };
        const rows = seg.data.rows.filter((r) => r.direction_id === 0).sort((a, b) => a.segment_order - b.segment_order);
        const picked = covers[m[1]!]!.flatMap(([a, b]) => rows.slice(a, b + 1));
        const both = picked.flatMap((r) => seg.data.rows.filter((o) => o.from_stop_id === r.from_stop_id && o.to_stop_id === r.to_stop_id || (o.direction_id === 1 && o.from_stop_id === r.to_stop_id && o.to_stop_id === r.from_stop_id)));
        const body = { data: { line: m[1], window: "last_24h", rows: [{ alert_id: "1045514", effect: "REDUCED_SERVICE", header_text: text, first_seen: "2026-12-04T09:00:00Z", last_seen: "2026-12-04T15:00:00Z", is_active: true, n_stations: picked.length, from_station_name: picked[0]!.from_stop_name, to_station_name: picked.at(-1)!.to_stop_name, segments: both.map((r) => ({ direction_id: r.direction_id, from_stop_id: r.from_stop_id, to_stop_id: r.to_stop_id })) }] }, status: "fresh" };
        const base = respond(url.pathname, url.search).body as object;
        return new Response(JSON.stringify({ ...base, ...body }), { status: 200, headers: { "content-type": "application/json" } });
      }
      const { status, body } = respond(url.pathname, url.search);
      return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
    }),
  );
}
const home = async () => render(await shell(await PAGES.find((p) => p.name === "/")!.load()));
const outlined = (line: string) => {
  const row = screen.getAllByTestId("network-row").find((r) => r.closest("li")!.querySelector("a")!.textContent!.includes(line))!;
  return [...row.querySelectorAll('[data-testid="stretch"]')].map((s) => s.querySelectorAll("[data-seg]").length);
};

describe("home: every stretch an alert covers is outlined", () => {
  it("outlines the alert's 12 stretches on Green B (and two runs on Green D), not just the flagged one", async () => {
    stubAlert({ "Green-B": [[0, 11]], "Green-D": [[2, 4], [8, 9]] });
    await home();
    expect(outlined("Green Line B")).toEqual([12]);
    expect(outlined("Green Line D")).toEqual([3, 2]);
    expect(outlined("Orange")).toEqual([]);
  });

  it("states in the banner what is outlined: one sentence, and the lines and end stations under Details", async () => {
    stubAlert({ "Green-B": [[0, 11]], "Green-C": [[0, 7]] });
    await home();
    const group = screen.getAllByTestId("stretch-label").find((g) => g.textContent!.includes("no trains between"))!;
    expect(within(group).getByTestId("banner-sentence").textContent).toBe("Service disruption on Green Line B and C: 20 stretches are outlined below.");
    const details = within(group).getByTestId("banner-details") as HTMLDetailsElement;
    expect(details.tagName).toBe("DETAILS");
    expect(details.open).toBe(false);
    expect(details.querySelector("summary")!.textContent).toBe("Details");
    expect(details.textContent).toContain("Green Line: Dec 4–7, no trains between North Station & Babcock St"); // the alert's own text, unchanged
    const items = [...details.querySelectorAll('[aria-label="What is outlined"] li')].map((li) => li.textContent);
    expect(items).toHaveLength(2);
    expect(items[0]).toMatch(/^Green Line B: .+ to .+ \(12\)$/);
    expect(items[1]).toMatch(/^Green Line C: .+ to .+ \(8\)$/);
  });

  it("the banner sentence is body size (not the small print) and the alert text is not in it", async () => {
    stubAlert({ "Green-B": [[0, 11]] });
    await home();
    const group = screen.getAllByTestId("stretch-label").find((g) => g.textContent!.includes("no trains between"))!;
    expect(group.className).toContain("text-base");
    expect(group.className).not.toMatch(/text-(xs|sm)\b/);
    expect(within(group).getByTestId("banner-sentence").textContent).not.toContain("no trains between");
  });
});
