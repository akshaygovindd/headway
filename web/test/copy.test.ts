import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const walk = (dir: string): string[] =>
  readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? walk(join(dir, e.name)) : /\.(ts|tsx|json)$/.test(e.name) ? [join(dir, e.name)] : [],
  );
const files = walk(join(__dirname, "../src")).filter((f) => !/(openapi|api-types)/.test(f));

describe("site copy", () => {
  const offenders = (re: RegExp) => files.filter((f) => re.test(readFileSync(f, "utf8"))).map((f) => f.split("/src/")[1]);

  it("makes no 15-second sampling claim (ADR-014: about three polls a minute, intervals of 12, 15 and 33 s)", () => {
    expect(offenders(/15[- ]?s(ec(ond)?s?)?\b[^.]{0,20}(sampl|poll)|(sampl|poll)[^.]{0,30}\b15[- ]?s\b/i)).toEqual([]);
  });

  it("does not call the figures 'open' or 'independent measurements'", () => {
    expect(offenders(/independent measurements|open measurements/i)).toEqual([]);
  });
});
