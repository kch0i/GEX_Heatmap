"""Per-contract exposures and strike aggregation."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import accumulate
from math import fsum

from ._levels import ZERO_REL_TOL, nearest, wall, zero_crossings, zero_signs


@dataclass(frozen=True, slots=True)
class Exposure:
    strike: float
    sign: int
    oi: int
    weight: float
    years: float
    volatility: float | None
    gex: float
    dex: float | None
    vex: float | None
    cex: float | None


def _optional_sum(values):
    available = [value for value in values if value is not None]
    return fsum(available) if available else None


def _summarize_strike(strike, rows):
    calls = [row for row in rows if row.sign == 1]
    puts = [row for row in rows if row.sign == -1]
    return {
        "K": strike,
        "gex": fsum(row.gex for row in rows),
        "gex_call": fsum(row.gex for row in calls),
        "gex_put": fsum(row.gex for row in puts),
        "dex": _optional_sum(row.dex for row in rows),
        "vex": _optional_sum(row.vex for row in rows),
        "cex": _optional_sum(row.cex for row in rows),
        "oi_call": sum(row.oi for row in calls),
        "oi_put": sum(row.oi for row in puts),
    }


def summarize(rows, spot):
    """汇总已纳入的合约，返回行权价、总敞口、墙位和翻转价。"""
    by_strike = defaultdict(list)
    for row in rows:
        by_strike[row.strike].append(row)
    prices = sorted(by_strike)
    strikes = [_summarize_strike(strike, by_strike[strike]) for strike in prices]
    net_gex = [row["gex"] for row in strikes]
    cumulative = list(accumulate(net_gex))
    flips = zero_crossings(prices, cumulative, zero_signs(cumulative))
    total = fsum(net_gex) if strikes else None
    regime = None
    if total is not None:
        if abs(total) <= ZERO_REL_TOL * fsum(map(abs, net_gex)):
            regime = "neutral"
        else:
            regime = "positive" if total > 0 else "negative"
    return {
        "strikes": strikes,
        "gex_total": total,
        **{
            f"{field}_total": _optional_sum(row[field] for row in strikes)
            for field in ("dex", "vex", "cex")
        },
        "call_wall": wall(strikes, "gex_call", spot),
        "put_wall": wall(strikes, "gex_put", spot),
        "gamma_flip": nearest(flips, spot),
        "gamma_flip_all": flips,
        "regime": regime,
    }
