"""Black–Scholes–Merton Greeks with a continuous dividend yield."""

from math import erfc, exp, log, pi, sqrt
from typing import NamedTuple


class Greeks(NamedTuple):
    gamma: float
    delta: float
    vanna: float
    charm: float


def _terms(spot, strike, years, rate, dividend, volatility):
    width = volatility * sqrt(years)
    d1 = (log(spot / strike) + (rate - dividend + volatility**2 / 2) * years) / width
    discount = exp(-dividend * years)
    density = exp(-d1 * d1 / 2) / sqrt(2 * pi)
    return width, d1, discount, discount * density


def gamma(spot, strike, years, rate, dividend, volatility) -> float:
    """用年化参数计算扫描价下的 Gamma，Call 和 Put 共用。"""
    width, _, _, discounted_density = _terms(spot, strike, years, rate, dividend, volatility)
    return discounted_density / (spot * width)


def greeks(sign, spot, strike, years, rate, dividend, volatility) -> Greeks:
    """输入合约方向及年化参数，返回持有人视角的四项 Greeks。"""
    width, d1, discount, discounted_density = _terms(
        spot, strike, years, rate, dividend, volatility
    )
    d2 = d1 - width
    delta = sign * discount * erfc(-sign * d1 / sqrt(2)) / 2
    charm_term = (2 * (rate - dividend) * years - d2 * width) / (2 * years * width)
    return Greeks(
        gamma=discounted_density / (spot * width),
        delta=delta,
        vanna=-discounted_density * d2 / volatility,
        charm=dividend * delta - discounted_density * charm_term,
    )
