"""Memory refactors must not change a single output: the fixed-seed backtest table and the model's
predictions equal a golden captured before the refactor (scripts/golden_metrics.py)."""

import json
import math
from pathlib import Path

import pytest

pytest.importorskip("lightgbm")

from scripts import golden_metrics  # noqa: E402

GOLDEN = Path(__file__).parent / "golden" / "backtest_seed7.json"
RTOL = 1e-9  # float64 values; the refactor is expected to be bit-identical


def _same(a: object, b: object, path: str) -> None:
    if isinstance(a, dict) and isinstance(b, dict):
        assert a.keys() == b.keys(), path
        for k in a:
            _same(a[k], b[k], f"{path}.{k}")
    elif isinstance(a, list) and isinstance(b, list):
        assert len(a) == len(b), path
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            _same(x, y, f"{path}[{i}]")
    elif isinstance(a, float) and isinstance(b, float):
        assert math.isclose(a, b, rel_tol=RTOL, abs_tol=1e-9), f"{path}: {a} != {b}"
    else:
        assert a == b, f"{path}: {a!r} != {b!r}"


def test_outputs_match_the_pre_refactor_golden() -> None:
    now = json.loads(json.dumps(golden_metrics.compute(), sort_keys=True, default=str))
    _same(now, json.loads(GOLDEN.read_text()), "golden")
