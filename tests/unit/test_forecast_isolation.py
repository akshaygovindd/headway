"""The forecast examples and the gate days do not move with the Sunday 6 Dec batch.

The batch changes the SLO model (arrival coverage two ways), the segment-window `disrupted` flag,
the alarm metric and the release gate, and adds a dark table for the strict ADDED join. The
Release 3 forecast (`fct_forecast_examples`, `agg_forecast_*`) and its first gate evaluation (on or
after 12 Dec, from `int_forecast_gate_days`, which counts qualifying days in
`agg_actual_deviation_daily`) must come out exactly as they would have without it. Two checks:

1. the models the forecast reads, transitively (refs and the macros it calls), contain none of the
   models the batch changes or adds, and the history families it reads keep their version;
2. none of the files of that set changed since the baseline commit (skipped without git history).

Delete the second check once the first gate evaluation has run (14 Dec 2026).
"""

import re
import subprocess
from pathlib import Path

import pytest

from headway_transform import facts_state, history

ROOT = Path(__file__).resolve().parents[2]
DBT = ROOT / "dbt" / "headway"
BASELINE = "bfbe213"  # HEAD when the batch was planned (docs/PLAN_SUNDAY_BATCH_2026-12-06.md)
REF = re.compile(r"ref\(\s*'([^']+)'\s*\)")
MACRO = re.compile(r"\{%-?\s*macro\s+(\w+)\s*\(")
CALL = re.compile(r"\{\{-?\s*(\w+)\(")
# what the batch changes or adds (b to e) and the dark table (a)
BATCH = {
    "agg_slo_daily",
    "agg_slo_rollup",
    "agg_headway_segment_window",
    "agg_service_disruptions",
    "int_cancelled_trips",
    "int_added_trip_matches",
    "fct_added_trip_matches",
}


def _macros() -> dict[str, tuple[Path, set[str]]]:
    out: dict[str, tuple[Path, set[str]]] = {}
    for f in (DBT / "macros").glob("*.sql"):
        text = f.read_text()
        starts = [(m.start(), m.group(1)) for m in MACRO.finditer(text)]
        for i, (pos, name) in enumerate(starts):
            end = starts[i + 1][0] if i + 1 < len(starts) else len(text)
            out[name] = (f, set(REF.findall(text[pos:end])))
    return out


def _graph() -> tuple[dict[str, set[str]], dict[str, Path], dict[str, set[Path]]]:
    macros = _macros()
    deps: dict[str, set[str]] = {}
    files: dict[str, Path] = {}
    macro_files: dict[str, set[Path]] = {}
    for f in (DBT / "models").rglob("*.sql"):
        text = f.read_text()
        d = set(REF.findall(text))
        used: set[Path] = set()
        for c in CALL.findall(text):
            if c in macros:
                d |= macros[c][1]
                used.add(macros[c][0])
        deps[f.stem], files[f.stem], macro_files[f.stem] = d, f, used
    return deps, files, macro_files


def _forecast_closure() -> tuple[set[str], set[Path]]:
    deps, files, macro_files = _graph()
    roots = [m for m in deps if "forecast" in m]
    seen: set[str] = set()
    stack = list(roots)
    while stack:
        n = stack.pop()
        if n in seen or n not in deps:
            continue
        seen.add(n)
        stack += list(deps[n])
    paths = {files[n] for n in seen} | {p for n in seen for p in macro_files[n]}
    paths |= {p for n in deps if n in seen for p in [DBT / "seeds" / f"{n}.csv"] if p.exists()}
    return seen, paths


def test_the_forecast_reads_none_of_the_models_the_batch_changes():
    closure, _ = _forecast_closure()
    assert len(closure) > 40  # the closure was found (56 models on 5 Dec)
    assert "int_forecast_gate_days" in closure and "fct_forecast_examples" in closure
    assert not closure & BATCH, sorted(closure & BATCH)


def test_the_gate_days_read_a_history_family_that_keeps_its_version():
    # int_forecast_gate_days counts days in agg_actual_deviation_daily (family actual_deviation)
    deps, _, _ = _graph()
    assert "agg_actual_deviation_daily" in deps["int_forecast_gate_days"]
    assert history.METRIC_VERSIONS["actual_deviation"] == 4
    assert facts_state.FACT_VERSIONS == {
        "int_vehicle_stop_events": 1,
        "fct_reconstructed_arrivals": 3,
        "fct_headways": 3,
        "fct_stop_predictions": 1,
    }


def _git(*args: str) -> str | None:
    try:
        cmd = ["git", *args]
        out = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=True)  # noqa: S603
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout


def test_no_file_the_forecast_reads_changed_since_the_baseline():
    if _git("rev-parse", "--verify", f"{BASELINE}^{{commit}}") is None:
        pytest.skip("no git history with the baseline commit (a shallow or exported checkout)")
    _, paths = _forecast_closure()
    rel = sorted(str(p.relative_to(ROOT)) for p in paths)
    changed = _git("diff", "--name-only", BASELINE, "--", *rel)  # the working tree too
    assert changed is not None
    assert changed.split() == [], (
        f"changed since {BASELINE} (the forecast must not move): {changed.split()}"
    )
