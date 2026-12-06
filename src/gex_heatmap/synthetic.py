"""Deterministic synthetic ETF option chains for the web sample."""

from datetime import date, datetime, timedelta, timezone
from math import ceil, erfc, exp, floor, isfinite, log, pi, sqrt
from random import Random
from zoneinfo import ZoneInfo

from .market_calendar import expiry_close_utc, sessions_between
from .params import snapshot_params

MISSING_GREEKS_RATE = 0.03
STALE_QUOTE_RATE = 0.015
YEAR_SECONDS = 365 * 24 * 3600


def _expiries(as_of: datetime) -> list[str]:
    """取接下来的八个交易日，再取两个晚于这些日期的标准月度到期日。"""
    local_day = as_of.astimezone(ZoneInfo("America/New_York")).date()
    start = local_day + timedelta(days=1)
    end = start + timedelta(days=27)
    expiries = sessions_between(start.isoformat(), end.isoformat())[:8]
    month = date.fromisoformat(expiries[-1]).replace(day=1)
    while len(expiries) < 10:
        third_friday = month + timedelta(days=(4 - month.weekday()) % 7 + 14)
        monthly = sessions_between(month.isoformat(), third_friday.isoformat())[-1]
        if monthly > expiries[-1]:
            expiries.append(monthly)
        month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    return expiries


def _gamma_delta(sign, spot, strike, years, rate, dividend, iv):
    """按年化 Black–Scholes–Merton 参数返回合成 Gamma 和 Delta。"""
    width = iv * sqrt(years)
    d1 = (log(spot / strike) + (rate - dividend + iv**2 / 2) * years) / width
    discount = exp(-dividend * years)
    gamma = discount * exp(-d1**2 / 2) / (sqrt(2 * pi) * spot * width)
    delta = sign * discount * erfc(-sign * d1 / sqrt(2)) / 2
    return gamma, delta


def make_snapshot(symbol: str, spot: float, as_of_utc: str, seed: int) -> dict:
    """为 SPY 或 QQQ 返回可复现的 chain_snapshot_v1 合成快照。"""
    params = snapshot_params(symbol)
    if not isfinite(spot) or spot <= 0:
        raise ValueError("spot must be finite and positive")
    as_of = datetime.fromisoformat(as_of_utc)
    if as_of.utcoffset() != timedelta(0):
        raise ValueError("as_of_utc must be in UTC")
    as_of = as_of.astimezone(timezone.utc)
    started = as_of - timedelta(seconds=8)
    stale = as_of - timedelta(seconds=params["stale_after_seconds"] + 3600)
    expiries = _expiries(as_of)
    closes = {expiry: expiry_close_utc(expiry) for expiry in expiries}
    strikes = range(max(1, floor(spot * 0.88)), ceil(spot * 1.12) + 1)
    rng = Random(seed)
    contracts = []
    base_iv = 0.18 if symbol == "US.SPY" else 0.23
    for index, expiry in enumerate(expiries):
        remaining = (datetime.fromisoformat(closes[expiry]) - as_of).total_seconds()
        years = max(remaining, params["T_floor_seconds"]) / YEAR_SECONDS
        for strike in strikes:
            distance = strike / spot - 1
            iv = base_iv - 0.55 * distance + 1.6 * distance**2 + 0.035 * sqrt(years)
            concentration = exp(-0.5 * (distance / 0.043)**2)
            round_strike = 2.8 if strike % 10 == 0 else 1.6 if strike % 5 == 0 else 1
            for kind, sign in (("CALL", 1), ("PUT", -1)):
                side = 1.2 if distance * sign > 0 else 0.8
                oi = round(30 + 1750 * concentration * round_strike * side
                           * (1 + index / 6) * rng.uniform(0.5, 1.5))
                gamma, delta = _gamma_delta(sign, spot, strike, years, params["r"], params["q"], iv)
                iv_pct = iv * 100
                if rng.random() < MISSING_GREEKS_RATE:
                    gamma = delta = iv_pct = 0
                quote_time = stale if rng.random() < STALE_QUOTE_RATE else started
                contracts.append({
                    "code": f"{symbol}{expiry[2:].replace('-', '')}{kind[0]}{strike * 1000:06d}",
                    "type": kind,
                    "strike": strike,
                    "expiry": expiry,
                    "oi": oi,
                    "multiplier": 100,
                    "gamma": gamma,
                    "delta": delta,
                    "iv_pct": iv_pct,
                    "quote_time_utc": quote_time.isoformat().replace("+00:00", "Z"),
                })
    computed = as_of.isoformat().replace("+00:00", "Z")
    started_utc = started.isoformat().replace("+00:00", "Z")
    return {
        "schema": "chain_snapshot_v1",
        "data_source": "synthetic",
        "symbol": symbol,
        "spot": spot,
        "as_of_utc": computed,
        "spot_time_utc": started_utc,
        "fetch_started_utc": started_utc,
        "fetch_finished_utc": computed,
        "quote_delay": "unknown",
        "expiry_close_utc": closes,
        "params": params,
        "contracts": contracts,
    }
