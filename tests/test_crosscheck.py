"""Compare the primary core (gex_heatmap.core) with the independent one (gex_heatmap_ref).

Spec section 7, item 6: both implementations get the same inputs and every output field must agree.
"""
from __future__ import annotations

import copy
import math

import pytest

from conftest import fixture_names, load_fixture
from crosscheck_cases import make_case
from gex_heatmap.core import compute as compute_a
from gex_heatmap_ref import compute as compute_b

N_RANDOM = 300
MONEY = ("gex", "dex", "vex", "cex")


def diff(a, b, path, spot, step, out):
    if isinstance(b, dict) or isinstance(a, dict):
        if not (isinstance(a, dict) and isinstance(b, dict)):
            out.append((path, a, b))
            return
        if set(a) != set(b):
            out.append((path + ("<keys>",), sorted(set(a) - set(b)), sorted(set(b) - set(a))))
        for key in set(a) & set(b):
            diff(a[key], b[key], path + (key,), spot, step, out)
    elif isinstance(b, list) or isinstance(a, list):
        if not (isinstance(a, list) and isinstance(b, list)) or len(a) != len(b):
            out.append((path, a, b))
            return
        for i, (x, y) in enumerate(zip(a, b)):
            diff(x, y, path + (i,), spot, step, out)
    elif isinstance(a, bool) or isinstance(b, bool) or a is None or b is None or isinstance(a, str) or isinstance(b, str):
        if a != b or (a is None) != (b is None):
            out.append((path, a, b))
    else:
        field = next((k for k in reversed(path) if isinstance(k, str)), "")
        if field.startswith(MONEY):
            ok = math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-6)
        elif field == "zero_gamma":
            ok = math.isclose(a, b, rel_tol=0, abs_tol=0.01 * spot * step)
        else:
            ok = math.isclose(a, b, rel_tol=0, abs_tol=1e-9)
        if not ok:
            out.append((path, a, b))


def compare(snapshot):
    try:
        a = compute_a(copy.deepcopy(snapshot))
    except ValueError as exc:
        a = ("ValueError", str(exc))
    try:
        b = compute_b(copy.deepcopy(snapshot))
    except ValueError as exc:
        b = ("ValueError", str(exc))
    if isinstance(a, tuple) or isinstance(b, tuple):
        same = isinstance(a, tuple) and isinstance(b, tuple)
        return [] if same else [(("<raises>",), a if isinstance(a, tuple) else "result", b if isinstance(b, tuple) else "result")]
    out = []
    diff(a, b, (), snapshot["spot"], snapshot["params"]["sweep_step"], out)
    return out


@pytest.mark.parametrize("name", fixture_names())
def test_fixtures_agree(name):
    problems = compare(load_fixture(name))
    assert not problems, problems[:5]


@pytest.mark.parametrize("index", range(N_RANDOM))
def test_random_chains_agree(index):
    problems = compare(make_case(index))
    assert not problems, problems[:5]
