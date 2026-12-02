import { describe, expect, it } from "vitest";
import { respond } from "../scripts/mock-api.mjs";
import { towardName, towardText } from "@/lib/direction";
import { LINES } from "@/lib/map";

type Row = { direction_id: number; from_stop_name: string; to_stop_name: string; from_stop_id: string; to_stop_id: string };

/** The stops a direction runs to: segment ends that are not the start of another segment. */
function ends(line: string, direction: number): string[] {
  const rows = (respond(`/v1/lines/${line}/segments`, "?window=last_24h").body as { data: { rows: Row[] } }).data.rows.filter((r) => r.direction_id === direction);
  const froms = new Set(rows.map((r) => r.from_stop_id));
  return [...new Set(rows.filter((r) => !froms.has(r.to_stop_id)).map((r) => r.to_stop_name))];
}

describe("which end of the line a direction runs to", () => {
  for (const line of LINES) {
    for (const dir of [0, 1]) {
      it(`${line} direction ${dir} is named from the published segments`, () => {
        const name = towardName(line, dir)!;
        expect(name).toBeTruthy();
        const real = ends(line, dir);
        expect(real.length).toBeGreaterThan(0);
        // Red's outbound direction ends at two stops; every other direction at one
        for (const r of real) expect(name).toContain(r);
      });
    }
  }
  it("says toward X, and never invents a name", () => {
    expect(towardText("Orange", 0)).toBe("toward Forest Hills");
    expect(towardText("Nope", 1)).toBe("direction 1");
    expect(towardText("Orange", null)).toBe("both directions");
  });
});
