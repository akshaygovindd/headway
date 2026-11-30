"""Write the site's copy of the freshness rule from the one place it is defined.

``headway_mcp.freshness`` holds the thresholds. The site reads ``web/src/data/freshness-rule.json``
(never its own numbers) and its tests classify the ages of ``freshness-cases.json`` (boundaries
included), which the API's rule produced here, so the API and the site cannot disagree.

    uv run python scripts/export_freshness_rule.py           # rewrite
    uv run python scripts/export_freshness_rule.py --check   # fail when the files are stale
"""

import json
import sys
from pathlib import Path

from headway_mcp import freshness

OUT = Path(__file__).resolve().parents[1] / "web" / "src" / "data"
AGES: list[float | None] = [
    0, 7, 89.9, 90, 90.1, 150, 179.9, 180, 180.1, 600, 100000, -5, None,
]  # fmt: skip


def files() -> dict[str, str]:
    cases = [{"age_minutes": a, "status": freshness.freshness_status(a)} for a in AGES]
    return {
        "freshness-rule.json": json.dumps(freshness.rule(), indent=2) + "\n",
        "freshness-cases.json": json.dumps(cases, indent=2) + "\n",
    }


def main(argv: list[str]) -> int:
    out = files()
    if "--check" in argv:
        stale = [n for n, t in out.items() if not (OUT / n).exists() or (OUT / n).read_text() != t]
        if stale:
            print(f"stale: {stale} (run: uv run python scripts/export_freshness_rule.py)")
            return 1
        return 0
    for name, text in out.items():
        (OUT / name).write_text(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
