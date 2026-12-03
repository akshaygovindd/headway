import type { NextConfig } from "next";

const config: NextConfig = {
  poweredByHeader: false,
  // The nav says "Methodology"; the page is How we measure. One address, permanent.
  async redirects() {
    return [{ source: "/methodology", destination: "/how-we-measure", permanent: true }];
  },
};

export default config;
