"""Sampling and verdict for the blind validation of the strict ADDED join (docs/ADDED_JOIN_RULE.md).

Frozen with rule v1: the seed, the target, the pass bar, the ranking and the sheet columns below
are the protocol. Changing any of them is a new rule version and a fresh validation.

    python scripts/added_join_validation.py sample --matches matches.parquet --out sheet.csv \
        --key key.csv [--reviewed filled_sheet.csv ...]
    python scripts/added_join_validation.py verdict sheet.csv [sheet.csv ...]

``sample`` reads the match table (one row per match, from the dark `fct_added_trip_matches`) and
writes a blind review sheet (match key, blank verdict) plus a key file (opaque review id -> full
key). It draws, per line, enough not-yet-reviewed matches to bring the reviewed count to
TARGET_PER_LINE, ranked by sha256(SEED | line | match key). It refuses a match table that carries
a LAMP-derived or reviewer column, so a sample can never depend on what LAMP says.

``verdict`` reads the filled sheets. A line's rate is printed only once it has TARGET_PER_LINE
reviewed matches (before that: its count and "pending"), so nobody stops early on a good or bad
run. A line passes at PASS_RATE or more of its reviewed matches correct; "unclear" counts as
incorrect.
"""

import argparse
import csv
import hashlib
import math
import sys
from pathlib import Path

RULE_VERSION = "added-join-rule-v1"
SEED = "headway-added-join-v1"
LINES = ("Red", "Orange", "Blue")
TARGET_PER_LINE = 100
PASS_RATE = 0.98
KEY_COLUMNS = ("service_date", "line", "direction_id", "scheduled_trip_id", "added_trip_id")
SHEET_COLUMNS = (
    "review_id",
    "line",
    "service_date",
    "direction_id",
    "scheduled_trip_id",
    "added_trip_id",
    "scheduled_start_s",
    "reviewer_verdict",
    "reviewer_note",
)
VERDICTS = ("correct", "incorrect", "unclear")
FORBIDDEN_PREFIXES = ("lamp", "verdict", "reviewer", "correct", "label")


def match_key(row: dict[str, str]) -> str:
    return "|".join(str(row[c]) for c in KEY_COLUMNS)


def review_id(key: str) -> str:
    return hashlib.sha256(f"{SEED}|id|{key}".encode()).hexdigest()[:12]


def rank(line: str, key: str) -> str:
    return hashlib.sha256(f"{SEED}|{line}|{key}".encode()).hexdigest()


def check_blind(columns: list[str]) -> None:
    bad = [c for c in columns if c.lower().startswith(FORBIDDEN_PREFIXES)]
    if bad:
        raise SystemExit(
            f"refusing a match table with LAMP-derived or reviewer columns: {', '.join(bad)} "
            "(the sample must be drawn from the match table alone)"
        )


def read_rows(path: Path) -> list[dict[str, str]]:
    if path.suffix == ".parquet":
        import duckdb

        con = duckdb.connect()
        cur = con.execute("select * from read_parquet(?)", [str(path)])
        names = [d[0] for d in cur.description]
        return [
            {n: ("" if v is None else str(v)) for n, v in zip(names, r, strict=True)}
            for r in cur.fetchall()
        ]
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def sample(
    matches: list[dict[str, str]],
    reviewed_ids: set[str],
    reviewed_per_line: dict[str, int],
    target: int = TARGET_PER_LINE,
) -> list[dict[str, str]]:
    """The next matches to review: per line, the unreviewed ones of lowest rank, to the shortfall.

    Matches already reviewed are kept and counted (``reviewed_per_line``); a draw never repeats
    one. A line with fewer unreviewed matches than it needs gets all of them and is drawn from
    again next time.
    """
    out: list[dict[str, str]] = []
    for line in LINES:
        pool = {match_key(m): m for m in matches if m["line"] == line}
        need = max(0, target - reviewed_per_line.get(line, 0))
        fresh = sorted(
            (k for k in pool if review_id(k) not in reviewed_ids), key=lambda k: rank(line, k)
        )
        out += [pool[k] for k in fresh[:need]]
    return out


def sheet_row(m: dict[str, str]) -> dict[str, str]:
    key = match_key(m)
    return {
        "review_id": review_id(key),
        "line": m["line"],
        "service_date": m["service_date"],
        "direction_id": m["direction_id"],
        "scheduled_trip_id": m["scheduled_trip_id"],
        "added_trip_id": m["added_trip_id"],
        "scheduled_start_s": m.get("scheduled_start_s", ""),
        "reviewer_verdict": "",
        "reviewer_note": "",
    }


def wilson_lower(correct: int, n: int, z: float = 1.96) -> float:
    if n == 0:
        return 0.0
    p = correct / n
    d = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - margin) / d


def verdict(sheets: list[list[dict[str, str]]]) -> dict[str, dict[str, object]]:
    seen: dict[str, dict[str, str]] = {}
    for rows in sheets:
        for r in rows:
            v = (r.get("reviewer_verdict") or "").strip().lower()
            if v:
                if v not in VERDICTS:
                    raise SystemExit(
                        f"review {r['review_id']}: verdict {v!r} is not one of {VERDICTS}"
                    )
                seen[r["review_id"]] = {**r, "reviewer_verdict": v}
    result: dict[str, dict[str, object]] = {}
    for line in LINES:
        rows = [r for r in seen.values() if r["line"] == line]
        n = len(rows)
        correct = sum(1 for r in rows if r["reviewer_verdict"] == "correct")
        if n < TARGET_PER_LINE:
            result[line] = {"line": line, "reviewed": n, "status": "pending", "in": False}
            continue
        rate = correct / n
        result[line] = {
            "line": line,
            "reviewed": n,
            "correct": correct,
            "rate": rate,
            "wilson_lower_95": wilson_lower(correct, n),
            "status": "pass" if rate >= PASS_RATE else "fail",
            "in": rate >= PASS_RATE,
        }
    return result


def _cmd_sample(a: argparse.Namespace) -> int:
    matches = read_rows(Path(a.matches))
    if matches:
        check_blind(list(matches[0].keys()))
    reviewed: set[str] = set()
    counts = {line: 0 for line in LINES}
    for p in a.reviewed or []:
        for r in read_rows(Path(p)):
            if (r.get("reviewer_verdict") or "").strip():
                reviewed.add(r["review_id"])
                counts[r["line"]] = counts.get(r["line"], 0) + 1
    out = sample(matches, reviewed, counts)
    for line in LINES:
        pool = [m for m in matches if m["line"] == line]
        drawn = sum(1 for m in out if m["line"] == line)
        print(
            f"{line}: reviewed {counts[line]}, matches {len(pool)}, drawn {drawn}", file=sys.stderr
        )
    rows = sorted((sheet_row(m) for m in out), key=lambda r: r["review_id"])
    with Path(a.out).open("w", newline="") as f:
        sheet_writer = csv.DictWriter(f, fieldnames=SHEET_COLUMNS)
        sheet_writer.writeheader()
        sheet_writer.writerows(rows)
    with Path(a.key).open("w", newline="") as f:
        key_writer = csv.writer(f)
        key_writer.writerow(["review_id", "match_key", "rule_version"])
        key_writer.writerows((review_id(match_key(m)), match_key(m), RULE_VERSION) for m in out)
    return 0


def _cmd_verdict(a: argparse.Namespace) -> int:
    res = verdict([read_rows(Path(p)) for p in a.sheets])
    for line in LINES:
        r = res[line]
        if r["status"] == "pending":
            print(f"{line}: {r['reviewed']} of {TARGET_PER_LINE} reviewed: pending (stays out)")
            continue
        rate, low = float(str(r["rate"])), float(str(r["wilson_lower_95"]))
        tail = " (may be promoted)" if r["in"] else f" (stays out under {RULE_VERSION})"
        print(
            f"{line}: {r['correct']} of {r['reviewed']} correct ({100 * rate:.1f} %, "
            f"Wilson lower {100 * low:.1f} %): {r['status']}{tail}"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--matches", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--key", required=True)
    s.add_argument("--reviewed", nargs="*")
    s.set_defaults(fn=_cmd_sample)
    v = sub.add_parser("verdict")
    v.add_argument("sheets", nargs="+")
    v.set_defaults(fn=_cmd_verdict)
    a = ap.parse_args(argv)
    return int(a.fn(a))


if __name__ == "__main__":
    raise SystemExit(main())
