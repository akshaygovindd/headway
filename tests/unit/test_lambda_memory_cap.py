"""No Lambda in Terraform may ask for more memory than the account allows (ADR-024).

AWS rejected 6144 MB for headway-train on 25 Nov ("must have value less than or equal to 3008").
The cap is the default of ``var.lambda_memory_cap_mb``; every ``memory_size`` is resolved (literal,
``local.`` or ``var.`` reference) and compared with it.
"""

import re
from pathlib import Path

INFRA = Path(__file__).resolve().parents[2] / "infra" / "main"
SOURCES = {p.name: p.read_text() for p in sorted(INFRA.glob("*.tf"))}
ALL = "\n".join(SOURCES.values())


def _cap() -> int:
    m = re.search(r'variable "lambda_memory_cap_mb" \{.*?default\s*=\s*(\d+)', ALL, re.S)
    assert m, "variable lambda_memory_cap_mb with a numeric default is missing"
    return int(m.group(1))


def _resolve(expr: str) -> int:
    expr = expr.strip()
    if expr.isdigit():
        return int(expr)
    ref = re.fullmatch(r"(local|var)\.(\w+)", expr)
    assert ref, f"cannot resolve memory_size = {expr}"
    kind, name = ref.groups()
    pattern = (
        rf"\b{name}\s*=\s*(\d+)\b"
        if kind == "local"
        else rf'variable "{name}" \{{.*?default\s*=\s*(\d+)'
    )
    m = re.search(pattern, ALL, re.S)
    assert m, f"no numeric value for {expr}"
    return int(m.group(1))


def _memory_sizes() -> list[tuple[str, int]]:
    return [
        (f"{name}: {expr.strip()}", _resolve(expr))
        for name, text in SOURCES.items()
        for expr in re.findall(r"^\s*memory_size\s*=\s*(.+)$", text, re.M)
    ]


def test_the_account_cap_is_3008() -> None:
    assert _cap() == 3008


def test_every_lambda_is_at_or_below_the_account_cap() -> None:
    sizes = _memory_sizes()
    assert len(sizes) >= 6  # ingest, curate, static, transform, api, train
    over = [(where, mb) for where, mb in sizes if mb > _cap()]
    assert not over, f"over the {_cap()} MB account cap: {over}"


def test_the_training_function_is_set_to_the_cap() -> None:
    train = dict(_memory_sizes())
    assert train["train.tf: local.train_memory_mb"] == 3008


def test_the_check_would_fail_on_a_function_above_the_cap() -> None:
    assert _resolve("6144") > _cap()
