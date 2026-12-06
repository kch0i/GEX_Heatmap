"""Pure-Python analytical Black-Scholes-Merton Greeks (independent implementation)."""
from __future__ import annotations

import math

_INV_SQRT_2PI = 1.0 / math.sqrt(2.0 * math.pi)
_INV_SQRT_2 = 1.0 / math.sqrt(2.0)


def norm_pdf(x: float) -> float:
    """Standard normal probability density function."""
    return _INV_SQRT_2PI * math.exp(-0.5 * x * x)


def norm_cdf(x: float) -> float:
    """Standard normal cumulative distribution function via erfc for tail accuracy."""
    return 0.5 * math.erfc(-x * _INV_SQRT_2)


def _d1_d2(S: float, K: float, T: float, r: float, q: float, sigma: float) -> tuple[float, float, float]:
    """Return (d1, d2, sigma * sqrt(T))."""
    if S <= 0.0 or K <= 0.0 or T <= 0.0 or sigma <= 0.0:
        raise ValueError(f"Invalid BSM inputs: S={S}, K={K}, T={T}, sigma={sigma}")
    sqrt_t = math.sqrt(T)
    sig_sqrt_t = sigma * sqrt_t
    d1 = (math.log(S / K) + (r - q + 0.5 * sigma * sigma) * T) / sig_sqrt_t
    d2 = d1 - sig_sqrt_t
    return d1, d2, sig_sqrt_t


def bs_gamma(S: float, K: float, T: float, r: float, q: float, sigma: float) -> float:
    """Black-Scholes-Merton Gamma (identical for calls and puts)."""
    d1, _, sig_sqrt_t = _d1_d2(S, K, T, r, q, sigma)
    pdf = norm_pdf(d1)
    if pdf == 0.0:
        return 0.0
    return math.exp(-q * T) * pdf / (S * sig_sqrt_t)


def bs_delta(opt_type: str, S: float, K: float, T: float, r: float, q: float, sigma: float) -> float:
    """Black-Scholes-Merton Delta for CALL or PUT."""
    d1, _, _ = _d1_d2(S, K, T, r, q, sigma)
    disc_q = math.exp(-q * T)
    if opt_type == "CALL":
        return disc_q * norm_cdf(d1)
    if opt_type == "PUT":
        return -disc_q * norm_cdf(-d1)
    raise ValueError(f"Unsupported option type: {opt_type!r}")


def bs_vanna(S: float, K: float, T: float, r: float, q: float, sigma: float) -> float:
    """Black-Scholes-Merton Vanna = dDelta/dSigma (identical for calls and puts)."""
    d1, d2, _ = _d1_d2(S, K, T, r, q, sigma)
    pdf = norm_pdf(d1)
    if pdf == 0.0:
        return 0.0
    return -math.exp(-q * T) * pdf * d2 / sigma


def bs_charm(opt_type: str, S: float, K: float, T: float, r: float, q: float, sigma: float) -> float:
    """Black-Scholes-Merton Charm = dDelta/dt = -dDelta/dT (per calendar year)."""
    d1, d2, sig_sqrt_t = _d1_d2(S, K, T, r, q, sigma)
    disc_q = math.exp(-q * T)
    pdf = norm_pdf(d1)
    if pdf == 0.0:
        drift_term = 0.0
    else:
        drift_term = disc_q * pdf * (2.0 * (r - q) * T - d2 * sig_sqrt_t) / (2.0 * T * sig_sqrt_t)

    if opt_type == "CALL":
        return q * disc_q * norm_cdf(d1) - drift_term
    if opt_type == "PUT":
        return -q * disc_q * norm_cdf(-d1) - drift_term
    raise ValueError(f"Unsupported option type: {opt_type!r}")
