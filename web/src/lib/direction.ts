// Which end of the line the trains of each direction run to. GTFS direction 0 runs along the segment order
// the API publishes (start to end of its list); direction 1 runs back. The names are fixed facts of the
// network, used wherever a page would otherwise say "Direction 0" (test/direction.test.ts holds them against
// the published segments). Red's direction 0 splits at JFK/UMass into two branches.
const TOWARD: Record<string, [string, string]> = {
  Red: ["Braintree or Ashmont", "Alewife"],
  Orange: ["Forest Hills", "Oak Grove"],
  Blue: ["Bowdoin", "Wonderland"],
  "Green-B": ["Boston College", "Government Center"],
  "Green-C": ["Cleveland Circle", "Government Center"],
  "Green-D": ["Riverside", "Union Square"],
  "Green-E": ["Heath Street", "Medford/Tufts"],
  Mattapan: ["Mattapan", "Ashmont"],
};

/** "Forest Hills" for Orange direction 0; null for an unknown line or direction. */
export function towardName(line: string, direction: number | null | undefined): string | null {
  const t = TOWARD[line];
  return t && (direction === 0 || direction === 1) ? t[direction] : null;
}

/** "toward Forest Hills", or the plain "direction 0" when the end is not known. */
export function towardText(line: string, direction: number | null | undefined): string {
  const n = towardName(line, direction);
  return n ? `toward ${n}` : direction == null ? "both directions" : `direction ${direction}`;
}
