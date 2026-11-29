"""Backtest harness (`make backtest`): expanding-window weekly folds over fct_forecast_examples.

Every method is scored on exactly the same rows of a fold, in two views (see baselines.py):
strict (every method has a value) and full (documented fallback chain, share reported). Metrics
are per line x horizon x fold x period_type (normal vs alert_active, plus all), pooled over folds
with a cluster-bootstrap 95% interval and the spread of the per-fold MAE. A model comparison is
produced only for lines whose training gate is passed; the others get the reason and baselines.
With fewer than two weeks of data there is no fold: the baselines that need no training are
reported over the whole window, labelled descriptive (not a backtest).
"""

import argparse
import os
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from headway_ml import baselines as bl
from headway_ml import data, folds, metrics, model, results, sampling, tracking

ROOT = Path(__file__).resolve().parents[2]
GROUP = ["line", "horizon_min", "period_type", "fold", "view", "method"]
COLUMNS = [
    *GROUP, "n", "n_labelled", "n_fallback", "fallback_share", "mae", "rmse", "within_60",
    "within_120", "ci_lo", "ci_hi", "fold_mae_min", "fold_mae_max", "fold_mae_std", "n_folds",
    "is_reference", "best_baseline", "diff_mae", "diff_ci_lo", "diff_ci_hi",
]  # fmt: skip


@dataclass
class Backtest:
    results: pd.DataFrame
    folds: list[folds.Fold]
    mode: str  # backtest | descriptive
    methods: list[str]
    notes: list[str] = field(default_factory=list)
    withheld: dict[str, str] = field(default_factory=dict)


def gate_status(gate: pd.DataFrame, lines: list[str]) -> tuple[set[str], dict[str, str]]:
    """Lines past the gate, and the reason for each line that is not."""
    by_line = gate.set_index("line")
    passed: set[str] = set()
    reasons: dict[str, str] = {}
    for line in lines:
        if line not in by_line.index:
            reasons[line] = "no gate row"
            continue
        g = by_line.loc[line]
        if bool(g["gate_passed"]):
            passed.add(line)
        else:
            reasons[line] = (
                f"gate not passed (n_days {g['n_days']} < {g['min_days']} or weekend days "
                f"{g['n_weekend_days']} < {g['min_weekend_days']})"
            )
    return passed, reasons


Cats = dict[str, pd.CategoricalDtype]


def _categories(examples: pd.DataFrame, fold_labels: list[str], methods: list[str]) -> Cats:
    """Closed category sets for the long frames, so every fold's part concatenates as integer
    codes instead of repeated strings (the strings were most of the backtest's memory)."""
    return {
        "line": pd.CategoricalDtype(sorted(examples["line"].unique())),
        "period_type": pd.CategoricalDtype(sorted(examples["period_type"].unique())),
        "fold": pd.CategoricalDtype(fold_labels),
        "view": pd.CategoricalDtype(["strict", "full"]),
        "method": pd.CategoricalDtype([*methods, model.NAME]),
    }


def _const(value: str, n: int, dtype: pd.CategoricalDtype) -> pd.Categorical:
    return pd.Categorical.from_codes(
        np.full(n, dtype.categories.get_loc(value), dtype="int8"), dtype=dtype
    )


def _lab(test: pd.DataFrame, fold: str, cats: Cats) -> pd.DataFrame:
    n = len(test)
    return pd.DataFrame(
        {
            "line": pd.Categorical(test["line"], dtype=cats["line"]),
            "horizon_min": test["horizon_min"].to_numpy(dtype="int32"),
            "period_type": pd.Categorical(test["period_type"], dtype=cats["period_type"]),
            "fold": _const(fold, n, cats["fold"]),
        }
    )


def _long(
    test: pd.DataFrame, raw: pd.DataFrame, methods: list[str], fold: str,
    model_pred: pd.Series | None, cats: Cats,
) -> pd.DataFrame:  # fmt: skip
    """Signed errors of every method on the fold's rows, in both views, as compact columns."""
    filled = bl.filled_predictions(raw[methods], methods)
    full = raw[methods].notna().any(axis=1)
    strict = raw[methods].notna().all(axis=1)
    line = pd.Categorical(test["line"], dtype=cats["line"])
    period = pd.Categorical(test["period_type"], dtype=cats["period_type"])
    horizon = test["horizon_min"].to_numpy(dtype="int32")
    ts = pd.DatetimeIndex(test["prediction_ts"]).asi8
    label = test["label_delay_s"].to_numpy(dtype="float64")
    index = test.index.to_numpy()
    frames = []
    for view, mask in (("strict", strict), ("full", full)):
        cols = {m: (filled[m] if view == "full" else raw[m]) for m in methods}
        was_missing = {m: raw[m].isna().to_numpy() for m in methods}
        if model_pred is not None:
            cols[model.NAME] = model_pred
            was_missing[model.NAME] = np.zeros(len(test), dtype=bool)
        for m, pred in cols.items():
            sel = (mask & pred.notna()).to_numpy()
            n = int(sel.sum())
            frames.append(
                pd.DataFrame(
                    {
                        "line": line[sel],
                        "horizon_min": horizon[sel],
                        "period_type": period[sel],
                        "prediction_ts": ts[sel],
                        "row": index[sel],
                        "err": pred.to_numpy(dtype="float64")[sel] - label[sel],
                        "fallback": was_missing[m][sel],
                        "fold": _const(fold, n, cats["fold"]),
                        "view": _const(view, n, cats["view"]),
                        "method": _const(m, n, cats["method"]),
                    }
                )
            )
    return pd.concat(frames, ignore_index=True)


Part = tuple[np.ndarray, list[Any]]  # integer codes, and the value of each code


def _codes(col: pd.Series) -> Part:
    """Integer codes and the value each code stands for, in sorted value order."""
    if isinstance(col.dtype, pd.CategoricalDtype):
        order = np.argsort(np.asarray(col.cat.categories, dtype=object).astype(str), kind="stable")
        rank = np.empty(len(order), dtype="int64")
        rank[order] = np.arange(len(order))
        codes = rank[col.cat.codes.to_numpy()]
        return codes, [col.cat.categories[i] for i in order]
    values, codes = np.unique(col.to_numpy(), return_inverse=True)
    return codes.astype("int64"), list(values)


def _all(n: int) -> Part:
    return np.zeros(n, dtype="int64"), ["all"]


def _groups(parts: list[Part], n: int) -> Iterator[tuple[tuple[Any, ...], np.ndarray]]:
    """(key values, row positions in original order) of every non-empty combination of the
    parts. Nothing is copied but one int64 key and its stable sort order."""
    if n == 0:
        return
    key = np.zeros(n, dtype="int64")
    for codes, values in parts:
        key = key * len(values) + codes
    order = np.argsort(key, kind="stable")
    sorted_key = key[order]
    cuts = np.flatnonzero(np.diff(sorted_key)) + 1
    for lo, hi in zip(np.r_[0, cuts], np.r_[cuts, n], strict=True):
        k = int(sorted_key[lo])
        vals: list[Any] = []
        for _, values in reversed(parts):
            k, c = divmod(k, len(values))
            vals.append(values[c])
        yield tuple(reversed(vals)), order[lo:hi]


def _passes(pool: bool) -> list[tuple[bool, bool]]:
    """(period pooled to all, fold pooled to all) combinations that make up the result rows."""
    return [(False, False), (True, False), *([(False, True), (True, True)] if pool else [])]


def _cell_parts(df: pd.DataFrame, period_all: bool, fold_all: bool) -> list[Part]:
    n = len(df)
    return [
        _codes(df["line"]), _codes(df["horizon_min"]),
        _all(n) if period_all else _codes(df["period_type"]),
        _all(n) if fold_all else _codes(df["fold"]),
    ]  # fmt: skip


def _aggregate(
    long: pd.DataFrame, labelled: pd.DataFrame, n_folds: int, reps: int, seed: int
) -> pd.DataFrame:  # fmt: skip
    pool = n_folds > 0
    cell = ["line", "horizon_min", "period_type", "fold"]
    lab_keys, lab_counts = [], []
    for period_all, fold_all in _passes(pool):
        for key, idx in _groups(_cell_parts(labelled, period_all, fold_all), len(labelled)):
            lab_keys.append(key)
            lab_counts.append(len(idx))
    n_lab = pd.Series(
        np.array(lab_counts, dtype="int64"),
        index=pd.MultiIndex.from_tuples(lab_keys, names=cell),
        name="n_labelled",
    )
    err = long["err"].to_numpy(dtype="float64")
    fallback = long["fallback"].to_numpy()
    ts = long["prediction_ts"].to_numpy()
    n = len(long)
    view_parts, method_parts = _codes(long["view"]), _codes(long["method"])
    rows = []
    for period_all, fold_all in _passes(pool):
        parts = [*_cell_parts(long, period_all, fold_all), view_parts, method_parts]
        for key, idx in _groups(parts, n):
            g_err = err[idx]
            s = metrics.summarize(g_err)
            row: dict[str, object] = {**dict(zip(GROUP, key, strict=True)), **s}
            row["n"] = int(s["n"])
            row["n_fallback"] = int(fallback[idx].sum())
            row["fallback_share"] = row["n_fallback"] / row["n"]  # type: ignore[operator]
            row["ci_lo"] = row["ci_hi"] = np.nan
            if key[3] == "all" or not pool:
                clusters = pd.factorize(ts[idx])[0].astype("int64")
                row["ci_lo"], row["ci_hi"] = metrics.bootstrap_mae_ci(g_err, clusters, reps, seed)
            rows.append(row)
    out = pd.DataFrame(rows).sort_values(GROUP, kind="stable").reset_index(drop=True)
    out = out.join(n_lab, on=cell)
    out["fold"] = out["fold"].astype(str)
    spread = (
        out[out["fold"] != "all"]
        .groupby(["line", "horizon_min", "period_type", "view", "method"])["mae"]
        .agg(fold_mae_min="min", fold_mae_max="max", fold_mae_std=lambda v: v.std(ddof=0))
    )
    out = out.join(spread, on=["line", "horizon_min", "period_type", "view", "method"])
    if pool:  # the spread belongs to the pooled rows
        out.loc[out["fold"] != "all", ["fold_mae_min", "fold_mae_max", "fold_mae_std"]] = np.nan
    else:
        out[["fold_mae_min", "fold_mae_max", "fold_mae_std"]] = np.nan
    out["n_folds"] = n_folds
    out = _add_paired(out, long, reps, seed)
    out["is_reference"] = out["method"].isin(bl.REFERENCES)
    return out[COLUMNS]


BASELINES = [bl.PERSISTENCE, bl.DAYTYPE_HOUR, bl.ROLLING]
PAIR_KEY = ["line", "horizon_min", "period_type"]


def _add_paired(out: pd.DataFrame, long: pd.DataFrame, reps: int, seed: int) -> pd.DataFrame:
    """Model rows of the pooled strict view get the best baseline (lowest pooled MAE of the three
    baselines; never the MBTA reference), the MAE difference model minus best baseline and its
    paired 95% cluster-bootstrap interval: both methods on the same rows, the same prediction-time
    clusters resampled for both. Every row is in the pooled fold, so only the strict view is
    selected; period_type is taken as recorded and as all."""
    for col in ("best_baseline", "diff_mae", "diff_ci_lo", "diff_ci_hi"):
        out[col] = np.nan if col != "best_baseline" else None
    methods = [str(m) for m in long["method"].cat.categories]
    if model.NAME not in methods:
        return out
    strict = np.flatnonzero((long["view"] == "strict").to_numpy())
    pooled = long.iloc[strict]
    err = pooled["err"].to_numpy(dtype="float64")
    row = pooled["row"].to_numpy()
    ts = pooled["prediction_ts"].to_numpy()
    mcodes = pooled["method"].cat.codes.to_numpy()
    mcode = {m: i for i, m in enumerate(methods)}
    base_names = sorted(m for m in BASELINES if m in mcode)
    n = len(pooled)
    for period_all in (False, True):
        parts = [
            _codes(pooled["line"]), _codes(pooled["horizon_min"]),
            _all(n) if period_all else _codes(pooled["period_type"]),
        ]  # fmt: skip
        for key, idx in _groups(parts, n):
            m = mcodes[idx]
            mdl = idx[m == mcode[model.NAME]]
            base = idx[np.isin(m, [mcode[b] for b in base_names])]
            if len(mdl) == 0 or len(base) == 0:
                continue
            best, best_mae = "", np.inf
            for name in base_names:
                sub = base[mcodes[base] == mcode[name]]
                if len(sub) == 0:
                    continue
                mae = float(np.abs(err[sub]).mean())
                if mae < best_mae:
                    best, best_mae = name, mae
            rb = base[mcodes[base] == mcode[best]]
            both = pd.DataFrame({"row": row[mdl], "ts": ts[mdl], "err_m": err[mdl]}).merge(
                pd.DataFrame({"row": row[rb], "err_b": err[rb]}), on="row"
            )
            a, b = both["err_m"].abs().to_numpy("float64"), both["err_b"].abs().to_numpy("float64")
            clusters = pd.factorize(both["ts"])[0].astype("int64")
            lo, hi = metrics.paired_bootstrap_mae_diff(a, b, clusters, reps, seed)
            sel = (
                (out["fold"] == "all") & (out["view"] == "strict") & (out["method"] == model.NAME)
                & (out["line"] == key[0]) & (out["horizon_min"] == key[1])
                & (out["period_type"] == key[2])
            )  # fmt: skip
            out.loc[sel, "best_baseline"] = best
            out.loc[sel, "diff_mae"] = float(a.mean() - b.mean())
            out.loc[sel, "diff_ci_lo"] = lo
            out.loc[sel, "diff_ci_hi"] = hi
    return out


def run_backtest(
    examples: pd.DataFrame,
    gate: pd.DataFrame,
    *,
    min_train_weeks: int = 1,
    reps: int = 1000,
    seed: int = 7,
    forecaster: Callable[[], model.Forecaster] = model.LightGBMForecaster,
    train_cap_per_day: int | None = None,
) -> Backtest:
    """`train_cap_per_day` caps the rows the model is fitted on (stratified by line x horizon,
    sampling.py); the daytype_hour table is a cheap group mean and uses the whole training weeks.
    The test week of every fold is always scored in full, so every method and the MBTA reference
    are scored on the same, unsampled examples."""
    fl = folds.make_folds(examples["service_date"], min_train_weeks)
    lines = sorted(examples["line"].unique())
    passed, reasons = gate_status(gate, lines)
    notes: list[str] = []
    long_parts: list[pd.DataFrame] = []
    lab_parts: list[pd.DataFrame] = []
    cats = _categories(examples, [str(f.index) for f in fl] or ["all"], list(bl.METHODS))
    if not fl:
        methods = [m for m in bl.METHODS if m != bl.DAYTYPE_HOUR]
        notes.append(
            "DESCRIPTIVE, NOT A BACKTEST: fewer than "
            f"{min_train_weeks + 1} weeks of data, so no fold exists. Baselines that need no "
            f"training are scored over the whole window; {bl.DAYTYPE_HOUR} needs training weeks "
            "and is not scored; no model is trained."
        )
        raw = bl.raw_predictions(examples, None)
        long_parts.append(_long(examples, raw, methods, "all", None, cats))
        lab_parts.append(_lab(examples, "all", cats))
    else:
        methods = list(bl.METHODS)
        for f in fl:
            train, test = folds.split(examples, f)
            if test.empty or train.empty:
                continue
            raw = bl.raw_predictions(test, bl.fit_daytype_hour(train))
            model_pred = pd.Series(np.nan, index=test.index)
            in_gate = train["line"].isin(passed)
            test_gate = test["line"].isin(passed)
            if in_gate.any() and test_gate.any():  # one model for all lines past the gate
                fc = forecaster()
                fit_rows, _ = sampling.stratified_cap(train[in_gate], train_cap_per_day, seed)
                fc.fit(fit_rows)
                model_pred.loc[test.index[test_gate]] = fc.predict(test[test_gate])
            long_parts.append(_long(test, raw, methods, str(f.index), model_pred, cats))
            lab_parts.append(_lab(test, str(f.index), cats))
            del train, test, raw, model_pred
    withheld = {line: why for line, why in reasons.items()}
    if withheld:
        for line, why in withheld.items():
            notes.append(f"model comparison withheld for {line}: {why}; baselines reported")
    if fl and not passed:
        notes.append("no line passed the training gate: no model was trained")
    long = pd.concat(long_parts, ignore_index=True)
    labelled = pd.concat(lab_parts, ignore_index=True)
    long_parts.clear()
    lab_parts.clear()
    res = _aggregate(long, labelled, len(fl), reps, seed)
    return Backtest(res, fl, "backtest" if fl else "descriptive", methods, notes, withheld)


def report(bt: Backtest) -> str:
    out = [f"mode: {bt.mode}; folds: {len(bt.folds)}"]
    out += bt.notes
    pooled = bt.results[(bt.results["fold"] == "all") & (bt.results["period_type"] == "all")]
    for view in ("strict", "full"):
        v = pooled[pooled["view"] == view]
        if v.empty:
            continue
        mae = v.pivot_table(index=["line", "horizon_min"], columns="method", values="mae")
        n = v.groupby(["line", "horizon_min"])["n"].max().rename("n")
        out.append(f"\n{view} view, pooled MAE in seconds (mbta_reference is a reference):")
        table = mae.join(n).round(1)
        if view == "full":
            fb = v.pivot_table(
                index=["line", "horizon_min"], columns="method", values="fallback_share"
            )
            table = table.join((fb * 100).round(1).add_suffix(" fb%"))
        out.append(table.to_string())
    return "\n".join(out)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="headway_ml.backtest")
    parser.add_argument("--db", type=Path, default=ROOT / ".local" / "demo-r2" / "headway.duckdb")
    parser.add_argument("--out", type=Path, default=ROOT / ".local" / "backtest")
    parser.add_argument("--min-train-weeks", type=int, default=1)
    parser.add_argument("--bootstrap", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args(argv)
    if os.environ.get("HEADWAY_ENABLE_R3") != "true":
        print("backtest needs HEADWAY_ENABLE_R3=true (Release 3 flag)", file=sys.stderr)
        return 2
    examples = data.load_examples(args.db)
    gate = data.load_gate(args.db)
    if examples.empty:
        print("no labelled examples in", args.db, file=sys.stderr)
        return 1
    bt = run_backtest(
        examples, gate, min_train_weeks=args.min_train_weeks, reps=args.bootstrap, seed=args.seed
    )
    params = {
        "mode": bt.mode,
        "db": args.db.name,
        "data_window": f"{min(examples['service_date'])}..{max(examples['service_date'])}",
        "n_examples": len(examples),
        "folds": folds.describe(bt.folds),
        "horizons": sorted(examples["horizon_min"].unique().tolist()),
        "methods": bt.methods,
        "min_train_weeks": args.min_train_weeks,
        "bootstrap_reps": args.bootstrap,
        "seed": args.seed,
        "gate_passed_lines": sorted(set(examples["line"]) - set(bt.withheld)),
    }
    local = ROOT / ".local" / "mlflow"
    uri = tracking.tracking_uri(local)
    run_id = tracking.log_run(
        uri, params, {"git_sha": tracking.git_sha(ROOT), "mode": bt.mode}, data.FEATURES,
        bt.results, artifacts=tracking.artifact_root(local),
    )  # fmt: skip
    results.write_results(args.out / "backtest.duckdb", run_id, bt.results)
    print(report(bt))
    print(
        f"\nmlflow run {run_id} at {uri}; table agg_forecast_backtest in "
        f"{args.out / 'backtest.duckdb'}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
