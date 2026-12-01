import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SlowZoneLine } from "@/components/slow/SlowZoneLine";
import type { SegmentRow, SlowSegmentRow } from "@/lib/types";

const seg = (order: number, from: [string, string], to: [string, string], direction = 0) =>
  ({ direction_id: direction, segment_order: order, from_stop_id: from[0], from_stop_name: from[1], to_stop_id: to[0], to_stop_name: to[1] }) as unknown as SegmentRow;

const slow = (from: [string, string], to: [string, string], severity: string | null, withheld: string | null = null) =>
  ({ line: "Red", from_stop_id: from[0], from_stop_name: from[1], to_stop_id: to[0], to_stop_name: to[1], direction_id: 1, severity, withheld_reason: withheld }) as unknown as SlowSegmentRow;

// Red, 1 Dec: the line is drawn in direction 0 (Shawmut to Ashmont is 70091 to 70093) and the slow
// segment was seen in direction 1 (Ashmont to Shawmut is 70094 to 70092): other platforms, other ids.
const drawn = [
  seg(1, ["70084", "Andrew"], ["70096", "JFK/UMass"]),
  seg(2, ["70091", "Shawmut"], ["70093", "Ashmont"]),
  seg(3, ["70072", "Savin Hill"], ["70074", "Fields Corner"]),
];

describe("SlowZoneLine", () => {
  it("marks a segment seen slow in the other direction, matched by its station names", () => {
    render(<SlowZoneLine line="Red" segments={drawn} slow={[slow(["70094", "Ashmont"], ["70092", "Shawmut"], "moderate"), slow(["70096", "JFK/UMass"], ["70084", "Andrew"], "moderate")]} />);
    const items = screen.getAllByRole("listitem");
    expect(items.map((li) => li.getAttribute("data-flag"))).toEqual(["moderate", "moderate", "none"]);
    expect(screen.getByText("Shawmut to Ashmont: moderate slow segment")).toBeInTheDocument();
    expect(screen.getByText("Savin Hill to Fields Corner: not flagged")).toBeInTheDocument();
  });

  it("keeps the worst flag when both time bands flag one stretch, and a withheld one hatched", () => {
    render(
      <SlowZoneLine
        line="Red"
        segments={drawn}
        slow={[
          slow(["70094", "Ashmont"], ["70092", "Shawmut"], null, "coverage 39.1% is below 50%"),
          slow(["70094", "Ashmont"], ["70092", "Shawmut"], "moderate"),
        ]}
      />,
    );
    expect(screen.getAllByRole("listitem")[1]).toHaveAttribute("data-flag", "moderate");
  });
});
