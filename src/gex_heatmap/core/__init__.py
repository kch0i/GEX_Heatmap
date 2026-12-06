"""Primary GEX calculation core."""

from collections import defaultdict
from datetime import date
from math import fsum
from statistics import median
from zoneinfo import ZoneInfo

from ._black_scholes import gamma
from ._exposures import summarize
from ._levels import nearest, zero_crossings, zero_signs
from ._snapshot import contract_exposure, number, utc_datetime

__all__ = ["compute"]


def _sweep(rows, spot, params):
    """保持各合约 IV 不变，返回扫描翻转价及无根时的端点符号。"""
    sweep_range, step = params["sweep_range"], params["sweep_step"]
    count = round(2 * sweep_range / step)
    prices = [spot * (1 - sweep_range + index * step) for index in range(count + 1)]
    rate, dividend = params["r"], params["q"]
    eligible = [row for row in rows if row.volatility is not None and row.weight != 0]
    values = [
        fsum(
            row.weight * gamma(price, row.strike, row.years, rate, dividend, row.volatility)
            for row in eligible
        ) * price * price * 0.01
        for price in prices
    ]
    signs = zero_signs(values)
    root = nearest(zero_crossings(prices, values, signs), spot)
    return root, [signs[0], signs[-1]] if root is None else None


def compute(snapshot: dict) -> dict:
    """将 chain_snapshot_v1 快照转换成含敞口与质量指标的 gex_result_v1。"""
    if snapshot.get("schema") != "chain_snapshot_v1":
        raise ValueError("Expected chain_snapshot_v1")
    spot = number(snapshot.get("spot"), "spot")
    if spot <= 0:
        raise ValueError("spot must be positive")
    params = snapshot["params"]
    for field in ("r", "q", "T_floor_seconds", "sweep_range", "sweep_step", "stale_after_seconds"):
        number(params[field], field)
    if params["T_floor_seconds"] <= 0 or params["sweep_step"] <= 0:
        raise ValueError("T_floor_seconds and sweep_step must be positive")
    if not 0 <= params["sweep_range"] < 1:
        raise ValueError("sweep_range must be in [0, 1)")
    data_source = snapshot.get("data_source", "futu_opend")
    if data_source not in ("futu_opend", "synthetic"):
        raise ValueError("data_source must be futu_opend or synthetic")
    first_n = params["aggregate_first_n"]
    if type(first_n) is not int or first_n < 0:
        raise ValueError("aggregate_first_n must be a nonnegative integer")

    as_of = utc_datetime(snapshot["as_of_utc"])
    local_date = as_of.astimezone(ZoneInfo("America/New_York")).date()
    seconds_remaining = {
        expiry: (utc_datetime(close) - as_of).total_seconds()
        for expiry, close in snapshot["expiry_close_utc"].items()
    }
    contracts = snapshot["contracts"]
    quality = {
        "contracts_total": len(contracts),
        "excluded_expired": 0,
        "missing_oi": 0,
        "missing_greeks": 0,
        "missing_greeks_oi": 0,
        "missing_iv": 0,
        "missing_delta": 0,
        "recomputed_gamma": 0,
        "recomputed_delta": 0,
        "missing_multiplier": 0,
        "stale_quotes": 0,
    }
    by_expiry = defaultdict(list)
    differences = []
    included_oi = 0
    for contract in contracts:
        expiry = contract["expiry"]
        row = contract_exposure(
            contract, spot, seconds_remaining[expiry], as_of, params, quality, differences
        )
        if row is not None:
            by_expiry[expiry].append(row)
            included_oi += row.oi
    total_oi = included_oi + quality["missing_greeks_oi"]
    quality["coverage_oi"] = included_oi / total_oi if total_oi else None
    quality["gamma_src_vs_bs_median_rel_diff"] = median(differences) if differences else None

    expiries = sorted(by_expiry)
    expirations = [
        {
            "expiry": expiry,
            "dte_calendar": (date.fromisoformat(expiry) - local_date).days,
            **summarize(by_expiry[expiry], spot),
        }
        for expiry in expiries
    ]
    aggregate_expiries = expiries[:first_n]
    aggregate_rows = [row for expiry in aggregate_expiries for row in by_expiry[expiry]]
    zero_gamma, edge_signs = _sweep(aggregate_rows, spot, params)
    return {
        "schema": "gex_result_v1",
        **{
            key: snapshot[key]
            for key in ("symbol", "spot", "spot_time_utc", "fetch_started_utc", "fetch_finished_utc", "quote_delay")
        },
        "computed_at_utc": snapshot["as_of_utc"],
        "data_source": data_source,
        "params": {
            "r": params["r"],
            "q": params["q"],
            "dealer_model": "customer_long_put_short_call",
            "unit": "usd_per_1pct",
        },
        "expirations": expirations,
        "aggregate": {
            "expiries": aggregate_expiries,
            **summarize(aggregate_rows, spot),
            "zero_gamma": zero_gamma,
            "zero_gamma_edge_signs": edge_signs,
        },
        "quality": quality,
    }
