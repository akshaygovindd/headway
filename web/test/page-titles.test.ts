import { describe, expect, it } from "vitest";

describe("page titles", () => {
  it("names a line the way its h1 does, not by its API id", async () => {
    const { generateMetadata } = await import("@/app/lines/[line]/page");
    const titles = await Promise.all(
      ["Red", "Green-B", "Mattapan"].map(async (line) => (await generateMetadata({ params: Promise.resolve({ line }) })).openGraph?.title),
    );
    expect(titles).toEqual(["Red Line | Headway", "Green Line B | Headway", "Mattapan Trolley | Headway"]);
  });

  it("has a title of its own on the 404 page and keeps it out of the index", async () => {
    const { metadata } = await import("@/app/not-found");
    expect(metadata.title).toBe("Page not found");
    expect(metadata.robots).toEqual({ index: false });
  });
});

import config from "../next.config";

describe("/methodology", () => {
  it("redirects permanently to /how-we-measure", async () => {
    const rules = await config.redirects!();
    expect(rules).toContainEqual({ source: "/methodology", destination: "/how-we-measure", permanent: true });
  });
});
