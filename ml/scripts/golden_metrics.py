"""Fixed-seed backtest + model predictions on synthetic data, as JSON.

Used to prove a memory refactor leaves the outputs unchanged:
  uv run python scripts/golden_metrics.py > tests/golden/backtest_seed7.json
"""

import json
import sys

import numpy as np
import pandas as pd

from headway_ml import backtest, model
from tests import synth


def compute() -> dict[str, object]:
    ex = synth.make_examples(weeks=5, lines=("Red", "Blue", "Green"), seed=3)
    gate = synth.make_gate(("Red", "Blue", "Green"), passed=("Red", "Blue"))
    bt = backtest.run_backtest(ex, gate, reps=50, seed=7, train_cap_per_day=300)
    res = bt.results.sort_values(
        ["fold", "view", "method", "line", "horizon_min", "period_type"], kind="stable"
    ).reset_index(drop=True)
    cols = {c: [None if pd.isna(v) else v for v in res[c].tolist()] for c in res.columns}
    fc = model.LightGBMForecaster()
    train = ex[ex["line"].isin(["Red", "Blue"])]
    fc.fit(train[train["service_date"] < sorted(train["service_date"].unique())[28]])
    test = train[train["service_date"] >= sorted(train["service_date"].unique())[28]]
    pred = fc.predict(test)
    return {
        "results": cols,
        "notes": bt.notes,
        "best_params": fc.best_params_,
        "holdout_mae": fc.holdout_mae_,
        "pred_n": int(len(pred)),
        "pred_sum": float(np.sum(pred)),
        "pred_head": [float(v) for v in pred[:50]],
        "pred_tail": [float(v) for v in pred[-50:]],
    }


if __name__ == "__main__":
    json.dump(compute(), sys.stdout, indent=1, sort_keys=True, default=str)
