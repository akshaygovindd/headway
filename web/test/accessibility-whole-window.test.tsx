import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AccessibilityTable, coversWindow } from "@/components/AccessibilityTable";
import type { AccessibilityStation } from "@/lib/types";

const station = (over: Partial<AccessibilityStation>): AccessibilityStation => ({
  station_id: "place-a",
  station_name: "Alpha",
  lines: ["Red"],
  n_outages: 1,
  n_elevator_outages: 1,
  n_escalator_outages: 0,
  outage_hours: 22,
  currently_out: true,
  n_currently_out: 1,
  longest_open_outage_h: 4000,
  current_outage_text: ["Alpha Elevator 1 is unavailable."],
  evaluated_hours: 22,
  coverage_pct: 100,
  withheld_reason: null,
  ...over,
});

describe("a whole-window outage", () => {
  it("covers the window when its hours equal the evaluated service hours", () => {
    expect(coversWindow(station({}))).toBe(true);
    expect(coversWindow(station({ outage_hours: 21.97 }))).toBe(true);
    expect(coversWindow(station({ outage_hours: 15.6 }))).toBe(false);
    expect(coversWindow(station({ evaluated_hours: null, outage_hours: null }))).toBe(false);
    expect(coversWindow(station({ evaluated_hours: 0, outage_hours: 0 }))).toBe(false);
  });

  it("is written as 'all N service hours', not as a capped number of hours alone", () => {
    render(<AccessibilityTable window="last_24h" rows={[station({}), station({ station_id: "place-b", station_name: "Beta", outage_hours: 6, current_outage_text: [] , currently_out: false })]} />);
    const notes = screen.getAllByTestId("whole-window");
    expect(notes).toHaveLength(1);
    expect(notes[0]).toHaveTextContent("all 22 service hours");
  });
});
