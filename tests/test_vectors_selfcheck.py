"""Self-checks for the test data itself (no calculation core involved)."""
from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import EXPECTED, FIXTURES, TESTS, VECTORS, fixture_names, load_expected, load_fixture

REQUIRED_FIXTURES = {
    "basic_two_expiries", "no_flip", "multi_flip", "zero_on_strike", "missing_data",
    "expired_and_0dte", "zero_gamma_sweep", "aggregate_first_n", "edge_cases", "spot_missing",
}
CONTRACT_KEYS = {"code", "type", "strike", "expiry", "oi", "multiplier", "gamma", "delta", "iv_pct", "quote_time_utc"}


def test_required_fixtures_present():
    assert REQUIRED_FIXTURES <= set(fixture_names())
    for name in REQUIRED_FIXTURES:
        assert (EXPECTED / f"{name}.json").exists(), name


@pytest.mark.parametrize("name", sorted(REQUIRED_FIXTURES))
def test_fixture_shape(name):
    snap = load_fixture(name)
    assert snap["schema"] == "chain_snapshot_v1"
    for c in snap["contracts"]:
        assert set(c) == CONTRACT_KEYS, c["code"]  # missing values are null, never omitted
        assert c["expiry"] in snap["expiry_close_utc"]
    exp = load_expected(name)
    assert exp["schema"] == "gex_expected_v1" and exp["fixture"] == name
    if "error" in exp:  # compute() must raise this exception type instead of returning a result
        assert exp["error"] == "ValueError"
    else:
        assert {"expirations", "aggregate", "quality"} <= set(exp)


def test_regeneration_is_identical(tmp_path: Path):
    subprocess.run([sys.executable, str(VECTORS / "generate.py"), str(tmp_path)], check=True)
    produced = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*.json"))
    committed = sorted(p.relative_to(TESTS) for p in list(VECTORS.glob("*.json")) + list(FIXTURES.rglob("*.json")))
    assert produced == committed
    for rel in produced:
        new, old = (json.loads((root / rel).read_text(encoding="utf-8")) for root in (tmp_path, TESTS))
        # Last-bit float differences appear across numpy/scipy builds and CPUs (seen on CI 3.11 runners).
        assert _close(new, old), str(rel)


def _close(a, b) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        return isinstance(a, (int, float)) and isinstance(b, (int, float)) and math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-300)
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(_close(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(map(_close, a, b))
    return a == b
