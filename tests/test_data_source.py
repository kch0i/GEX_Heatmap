"""Spec 1.4 (v0.2.4): optional `data_source` input, copied to the output; default futu_opend."""
import copy

import pytest

from conftest import load_fixture
from gex_heatmap.core import compute as compute_core
from gex_heatmap_ref import compute as compute_ref

IMPLEMENTATIONS = [compute_core, compute_ref]


@pytest.mark.parametrize("compute", IMPLEMENTATIONS)
def test_default_is_futu_opend(compute):
    snapshot = load_fixture("basic_two_expiries")
    snapshot.pop("data_source", None)
    assert compute(snapshot)["data_source"] == "futu_opend"


@pytest.mark.parametrize("compute", IMPLEMENTATIONS)
@pytest.mark.parametrize("source", ["futu_opend", "synthetic"])
def test_source_is_copied(compute, source):
    snapshot = copy.deepcopy(load_fixture("basic_two_expiries"))
    snapshot["data_source"] = source
    assert compute(snapshot)["data_source"] == source


@pytest.mark.parametrize("compute", IMPLEMENTATIONS)
def test_unknown_source_raises(compute):
    snapshot = load_fixture("basic_two_expiries")
    snapshot["data_source"] = "somewhere_else"
    with pytest.raises(ValueError):
        compute(snapshot)
