"""Default calculation parameters (spec 1.3), shared by every snapshot producer.

Users may override these in their own settings; producers copy the result into the snapshot's
`params`, so the calculation core never reads this module.
"""
from __future__ import annotations

DEFAULT_PARAMS = {
    "r": 0.04,
    "sweep_range": 0.10,
    "sweep_step": 0.0025,
    "T_floor_seconds": 3600,
    "coverage_warn": 0.95,
    "aggregate_first_n": 5,
    "stale_after_seconds": 345_600,
}

# Continuous dividend yield per underlying (spec 1.3); used only when recomputing Greeks.
DEFAULT_DIVIDEND_YIELD = {"US.SPY": 0.012, "US.QQQ": 0.006}


def snapshot_params(symbol: str, **overrides) -> dict:
    """Return a complete `params` dict for `symbol`. Unknown symbols need an explicit `q`."""
    params = dict(DEFAULT_PARAMS)
    if symbol in DEFAULT_DIVIDEND_YIELD:
        params["q"] = DEFAULT_DIVIDEND_YIELD[symbol]
    unknown = set(overrides) - set(DEFAULT_PARAMS) - {"q"}
    if unknown:
        raise ValueError(f"Unknown parameters: {sorted(unknown)}")
    params.update(overrides)
    if "q" not in params:
        raise ValueError(f"No default dividend yield for {symbol}; pass q explicitly")
    return params
