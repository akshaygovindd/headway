import type { Metadata } from "next";
import localFont from "next/font/local";
import Link from "next/link";
import type { ReactNode } from "react";
import { DataStatus, PopoverHost, StaleNotice } from "@/components/AsOf";
import { NavLinks } from "@/components/NavLinks";
import { docUrl } from "@/lib/definitions";
import { REPO_URL } from "@/lib/map";
import { HOME_TITLE, siteUrl } from "@/lib/site";
import "./globals.css";

const overpass = localFont({ src: "../fonts/Overpass.woff2", variable: "--font-overpass", weight: "700 800", display: "swap" });
const inter = localFont({ src: "../fonts/Inter.woff2", variable: "--font-inter", weight: "100 900", display: "swap" });
const mono = localFont({ src: "../fonts/JetBrainsMono.woff2", variable: "--font-jbmono", weight: "100 800", display: "swap" });

const DESCRIPTION =
  "How reliable is the Boston subway over the last 24 hours? Computed by Headway from MBTA's public real-time feeds, with coverage and freshness shown beside every number.";

export const metadata: Metadata = {
  metadataBase: new URL(siteUrl()),
  title: { default: HOME_TITLE, template: "%s | Headway" },
  description: DESCRIPTION,
  openGraph: { siteName: "Headway", type: "website", description: DESCRIPTION },
  twitter: { card: "summary_large_image" },
};

const NAV = [
  ["/#lines", "Lines"],
  ["/pipeline", "Pipeline"],
  ["/#accuracy", "Accuracy"],
  ["/how-we-measure", "Methodology"],
] as const;

// Release 3 pages, switched on and not validated (docs/STATUS.md): kept out of the main navigation so
// a phone shows the verified pages first, and reachable from every page's footer.
const EXPERIMENTAL = [
  ["/incidents", "Incidents"],
  ["/forecast", "Forecast"],
] as const;

export default async function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${overpass.variable} ${inter.variable} ${mono.variable}`}>
      <body className="min-h-screen">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-10 focus:rounded focus:bg-card focus:p-2"
        >
          Skip to content
        </a>
        <header className="bg-card shadow-[0_1px_0_var(--hairline)]">
          <div className="mx-auto flex min-h-16 max-w-6xl flex-wrap items-center gap-x-6 gap-y-1 px-4">
            <Link href="/" className="tap font-display text-xl font-extrabold text-fg no-underline">
              Headway
            </Link>
            <nav aria-label="Main" className="order-3 w-full min-w-0 sm:order-none sm:w-auto sm:flex-1">
              <NavLinks items={NAV} repoUrl={REPO_URL} />
            </nav>
            <div className="ml-auto sm:ml-0">
              <DataStatus />
            </div>
          </div>
        </header>
        <StaleNotice />
        <main id="main" tabIndex={-1} className="focus:outline-none mx-auto max-w-6xl px-4 pb-10 pt-6 sm:pb-16 sm:pt-8">
          {children}
        </main>
        <footer className="mx-auto max-w-6xl px-4 py-10 text-sm text-muted">
          <p className="border-t border-hairline pt-6">Independent project, not affiliated with the MBTA. Headway approximates service from public feeds and is not an official measure. Times in ET.</p>
          <ul className="mt-2 flex flex-wrap gap-x-5" aria-label="More pages">
            <li><Link href="/about" className="tap">About</Link></li>
            <li><Link href="/slow-zones" className="tap">Slow zones</Link></li>
            <li><Link href="/accessibility" className="tap">Elevators</Link></li>
            <li><a href={docUrl("docs/API.md")} className="tap">API</a></li>
            <li><Link href="/data" className="tap">Data contracts</Link></li>
            <li><a href={docUrl("docs/STATUS.md")} className="tap">Status</a></li>
          </ul>
          <ul className="mt-1 flex flex-wrap gap-x-5" aria-label="Lab">
            <li data-testid="experimental-links" className="tap">Lab:</li>
            {EXPERIMENTAL.map(([href, label]) => (
              <li key={href}><Link href={href} className="tap">{label}{label === "Forecast" ? " (not validated)" : ""}</Link></li>
            ))}
          </ul>
        </footer>
        <PopoverHost />
      </body>
    </html>
  );
}
