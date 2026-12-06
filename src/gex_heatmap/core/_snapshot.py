"""Read snapshot fields and calculate contract exposures."""

from datetime import datetime, timedelta
from math import isfinite

from ._black_scholes import greeks
from ._exposures import Exposure

YEAR_SECONDS = 365 * 24 * 3600


def number(value, field):
    """读取有限 JSON 数字，并在输入无效时指明字段。"""
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError(f"{field} must be a finite number")
    return value


def utc_datetime(value):
    """解析带 UTC 偏移的输入时间。"""
    timestamp = datetime.fromisoformat(value)
    if timestamp.utcoffset() != timedelta(0):
        raise ValueError("Snapshot timestamps must be in UTC")
    return timestamp


def contract_exposure(contract, spot, seconds_remaining, as_of, params, quality, differences):
    """按缺失规则处理一个合约，更新质量指标并返回可纳入的敞口。"""
    if seconds_remaining < 0:
        quality["excluded_expired"] += 1
        return None

    oi = contract["oi"]
    if oi in (None, "", "N/A") or number(oi, "oi") < 0:
        quality["missing_oi"] += 1
        return None

    source_gamma = contract["gamma"]
    iv_pct = contract["iv_pct"]
    for field, value in (("gamma", source_gamma), ("iv_pct", iv_pct)):
        if value is not None and number(value, field) < 0:
            raise ValueError(f"{field} must be nonnegative")
    has_iv = iv_pct is not None and iv_pct > 0
    if oi > 0 and not source_gamma and not has_iv:
        quality["missing_greeks"] += 1
        quality["missing_greeks_oi"] += oi
        return None

    multiplier = contract["multiplier"]
    if multiplier is None or number(multiplier, "multiplier") <= 0:
        quality["missing_multiplier"] += 1
        return None

    strike = number(contract["strike"], "strike")
    if strike <= 0:
        raise ValueError("strike must be positive")
    kind = contract["type"]
    if kind not in ("CALL", "PUT"):
        raise ValueError("type must be CALL or PUT")
    sign = 1 if kind == "CALL" else -1
    years = max(seconds_remaining, params["T_floor_seconds"]) / YEAR_SECONDS
    quote_time = contract["quote_time_utc"]
    if quote_time is None or (as_of - utc_datetime(quote_time)).total_seconds() > params["stale_after_seconds"]:
        quality["stale_quotes"] += 1

    gamma = source_gamma
    delta = contract["delta"]
    if delta is not None:
        number(delta, "delta")
    weight = sign * oi * multiplier
    volatility = vex = cex = None
    if has_iv:
        volatility = iv_pct / 100
        bs = greeks(sign, spot, strike, years, params["r"], params["q"], volatility)
        if not gamma:
            gamma = bs.gamma
            quality["recomputed_gamma"] += 1
        elif oi > 0:
            differences.append(abs(bs.gamma - gamma) / gamma)
        if not delta:
            delta = bs.delta
            quality["recomputed_delta"] += 1
        vex = weight * bs.vanna * spot * 0.01
        cex = weight * bs.charm * spot / 365
    else:
        quality["missing_iv"] += 1
        if source_gamma and not delta:
            quality["missing_delta"] += 1
            delta = None
        elif oi == 0 and delta is None:
            delta = 0.0

    return Exposure(
        strike=strike,
        sign=sign,
        oi=oi,
        weight=weight,
        years=years,
        volatility=volatility,
        gex=0.0 if oi == 0 else weight * gamma * spot * spot * 0.01,
        dex=weight * delta * spot if delta is not None else None,
        vex=vex,
        cex=cex,
    )
