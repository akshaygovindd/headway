"""Forecaster that learns from the training weeks: one LightGBM model across the lines past the
gate, `line` a categorical feature. Compared only for those lines."""

import itertools
import os
from typing import Any, Protocol

import numpy as np
import pandas as pd

from headway_ml.data import FEATURES

NAME = "lightgbm"
SEED = 7
GRID = {"num_leaves": [7, 15], "min_child_samples": [20, 50]}
N_TREES = 200
HOLDOUT_SHARE = 0.2  # of the training service days, the latest ones; never the test week


class Forecaster(Protocol):
    def fit(self, train: pd.DataFrame) -> None: ...

    def predict(self, test: pd.DataFrame) -> np.ndarray: ...


def feature_names() -> list[str]:
    return list(FEATURES)


def matrix(df: pd.DataFrame, lines: list[str]) -> pd.DataFrame:
    """Feature matrix as float32 (half the bytes of float64); `line` is a categorical. Outputs
    are pinned by tests/test_memory_equivalence.py."""
    cols: dict[str, Any] = {}
    for c in feature_names():
        if c == "line":
            cols[c] = pd.Categorical(df[c], categories=lines)
        elif c == "day_type":
            cols[c] = (df[c] == "weekend").to_numpy(dtype="float32")
        else:
            cols[c] = df[c].to_numpy(dtype="float32")
    return pd.DataFrame(cols, index=df.index)


def _regressor(params: dict[str, Any]) -> Any:
    import lightgbm as lgb  # lazy: the library needs libomp on macOS; baselines do not

    return lgb.LGBMRegressor(
        n_estimators=N_TREES, learning_rate=0.05, random_state=SEED, verbose=-1,
        deterministic=True, force_row_wise=True,
        n_jobs=int(os.environ.get("HEADWAY_LGBM_THREADS", "1")), **params,
    )  # fmt: skip


def holdout_cut(days: np.ndarray) -> Any:
    """First service day of the holdout: the last HOLDOUT_SHARE of the training service days."""
    unique = sorted(set(days.tolist()))
    n_hold = max(1, round(len(unique) * HOLDOUT_SHARE))
    return unique[-n_hold]


def split_holdout(train: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Chronological split of the training frame: the last HOLDOUT_SHARE of its service days."""
    cut = holdout_cut(train["service_date"].to_numpy())
    return train[train["service_date"] < cut], train[train["service_date"] >= cut]


class LightGBMForecaster:
    """Point forecast of the delay. The hyperparameters are picked on a holdout cut from the
    end of the training frame (so the test week never takes part), then the model is refitted
    on the whole training frame."""

    def __init__(self) -> None:
        self.model: Any = None
        self.lines: list[str] = []
        self.best_params_: dict[str, Any] = {}
        self.holdout_mae_: float | None = None

    def fit(self, train: pd.DataFrame) -> None:
        self.lines = sorted(train["line"].unique())
        x_all = matrix(train, self.lines)
        y_all = train["label_delay_s"].to_numpy(dtype="float64")
        days = train["service_date"].to_numpy()
        is_hold = days >= holdout_cut(days)
        best: tuple[float, dict[str, Any]] | None = None
        if (~is_hold).any() and is_hold.any():
            xi, yi = x_all[~is_hold], y_all[~is_hold]
            xh, yh = x_all[is_hold], y_all[is_hold]
            for values in itertools.product(*GRID.values()):
                params = dict(zip(GRID, values, strict=True))
                m = _regressor(params)
                m.fit(xi, yi)
                mae = float(np.mean(np.abs(m.predict(xh) - yh)))
                del m
                if best is None or mae < best[0]:
                    best = (mae, params)
            del xi, yi, xh, yh
        mae, params = best if best else (float("nan"), {k: v[0] for k, v in GRID.items()})
        self.best_params_, self.holdout_mae_ = params, (None if best is None else mae)
        self.model = _regressor(params)
        self.model.fit(x_all, y_all)

    def predict(self, test: pd.DataFrame) -> np.ndarray:
        return np.asarray(self.model.predict(matrix(test, self.lines)), dtype="float64")

    def save(self, path: str) -> None:
        self.model.booster_.save_model(path)
