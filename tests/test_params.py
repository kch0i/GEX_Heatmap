import pytest

from gex_heatmap.params import snapshot_params


def test_spy_defaults_match_spec_1_3():
    assert snapshot_params("US.SPY") == {
        "r": 0.04, "q": 0.012, "sweep_range": 0.10, "sweep_step": 0.0025,
        "T_floor_seconds": 3600, "coverage_warn": 0.95, "aggregate_first_n": 5,
        "stale_after_seconds": 345_600,
    }


def test_override_and_unknown_symbol():
    assert snapshot_params("US.QQQ", aggregate_first_n=3)["aggregate_first_n"] == 3
    assert snapshot_params("US.IWM", q=0.01)["q"] == 0.01
    with pytest.raises(ValueError):
        snapshot_params("US.IWM")
    with pytest.raises(ValueError):
        snapshot_params("US.SPY", sweep_stpe=0.01)
