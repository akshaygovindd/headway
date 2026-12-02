"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const isCurrent = (path: string, href: string) => {
  if (href === "/#lines") return path.startsWith("/lines/");
  if (href === "/") return path === "/";
  if (href.startsWith("/#")) return false;
  return path === href || path.startsWith(`${href}/`);
};

/** The main navigation. The only client part is knowing the current page for its 2px underline. */
export function NavLinks({ items, repoUrl }: { items: readonly (readonly [string, string])[]; repoUrl: string }) {
  const path = usePathname() ?? "/";
  return (
    <ul className="nav-tabs text-sm font-medium">
      {items.map(([href, label]) => (
        <li key={href}>
          <Link
            href={href}
            className="nav-link"
            aria-current={isCurrent(path, href) ? "page" : undefined}
            onClick={(e) => {
              // On the page the anchor is on, Next treats a repeat click on the same URL as "scroll to top".
              // Scroll to the section instead, and leave the address with its one fragment.
              const id = href.startsWith("/#") ? href.slice(2) : null;
              const target = id ? document.getElementById(id) : null;
              if (id && path === "/" && target) {
                e.preventDefault();
                target.scrollIntoView({ block: "start" });
                if (location.hash !== `#${id}`) history.replaceState(null, "", `/#${id}`);
              }
            }}
          >
            {label}
          </Link>
        </li>
      ))}
      <li>
        <a href={repoUrl} className="nav-link">
          GitHub
        </a>
      </li>
    </ul>
  );
}
