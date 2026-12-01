"""The workflow's failure-recording script writes the record the transform reads (same fields)."""

import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from headway_ml import run_record

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/record_train_failure.py"


def test_the_failure_script_writes_the_run_records_fields(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    spec = importlib.util.spec_from_file_location("record_train_failure", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    written: dict[str, Any] = {}

    class Done:
        returncode = 0
        stderr = ""

    def fake_aws(*args: str) -> Any:
        if args[0] == "get-object":
            Done.returncode = 254
        else:
            Done.returncode = 0
            written.update(json.loads(Path(args[args.index("--body") + 1]).read_text()))
        return Done()

    monkeypatch.setattr(mod, "aws", fake_aws)
    monkeypatch.setenv("RAW_BUCKET", "b")
    assert mod.main(["x", "why"]) == 0
    ref = run_record.record({}, datetime.now(UTC), 0.0, error="why")
    assert set(written) == set(ref)
    assert written["status"] == "failed" and written["error"] == "why"
    assert mod.KEY == run_record.KEY
    assert run_record.signal(written, datetime.now(UTC)) == (1, 0.0)
