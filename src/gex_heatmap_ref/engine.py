"""Independent pure-Python reference implementation of the GEX calculation core.

Implements the project GEX specification (v0.2.3) without reading system clocks or external services.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import math
import statistics
from typing import Any
from zoneinfo import ZoneInfo

from .bs import bs_charm, bs_delta, bs_gamma, bs_vanna

SECONDS_PER_YEAR = 365.0 * 24.0 * 3600.0
ZERO_REL_TOL = 1e-9
_NY_TZ = ZoneInfo("America/New_York")


def _parse_utc(ts: str) -> datetime:
    if not isinstance(ts, str):
        raise ValueError(f"Expected ISO-8601 UTC timestamp string, got {ts!r}")
    normalized = ts[:-1] + "+00:00" if ts.endswith("Z") else ts
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp missing timezone info: {ts!r}")
    return dt.astimezone(timezone.utc)


def _is_finite_number(val: Any) -> bool:
    return not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(val)


def _option_sign(opt_type: str) -> float:
    if opt_type == "CALL":
        return 1.0
    if opt_type == "PUT":
        return -1.0
    raise ValueError(f"Unknown option type: {opt_type!r}")


def contract_gex(opt_type: str, gamma: float, oi: float, multiplier: float, spot: float) -> float:
    """Single-contract GEX (USD per 1% spot move, dealer naive model)."""
    return _option_sign(opt_type) * gamma * oi * multiplier * (spot * spot) * 0.01


def contract_dex(opt_type: str, delta: float, oi: float, multiplier: float, spot: float) -> float:
    """Single-contract DEX (dealer dollar delta)."""
    return _option_sign(opt_type) * delta * oi * multiplier * spot


@dataclass(frozen=True)
class _IncludedContract:
    code: str
    opt_type: str
    sign: float
    strike: float
    expiry: str
    oi: int
    multiplier: float
    T: float
    gamma_used: float
    delta_used: float | None
    sigma: float | None


def _value_sign(value: float, tol: float) -> int:
    if abs(value) <= tol:
        return 0
    return 1 if value > 0.0 else -1


def _find_zero_crossings(xs: list[float], ys: list[float]) -> tuple[list[float], list[int]]:
    """Find zero crossings on a discrete curve per spec 3.6 and 3.7.

    Returns (crossings, edge_signs_at_ends).
    """
    n = len(xs)
    if n == 0:
        return [], [0, 0]

    max_abs = max(abs(y) for y in ys)
    tol = ZERO_REL_TOL * max_abs
    signs = [_value_sign(y, tol) for y in ys]

    crossings: list[float] = []
    for i in range(n):
        if i + 1 < n and signs[i] * signs[i + 1] < 0:
            x_a, x_b = xs[i], xs[i + 1]
            y_a, y_b = ys[i], ys[i + 1]
            root = x_a + (0.0 - y_a) * (x_b - x_a) / (y_b - y_a)
            crossings.append(root)
        elif 0 < i < n - 1 and signs[i] == 0 and signs[i - 1] * signs[i + 1] < 0:
            crossings.append(xs[i])

    return crossings, [signs[0], signs[-1]]


def _nearest_to_spot(levels: list[float], spot: float) -> float | None:
    if not levels:
        return None
    return min(levels, key=lambda x: (abs(x - spot), x))


def _compute_wall(strikes: list[dict[str, Any]], key: str, spot: float) -> float | None:
    best_mag = 0.0
    for row in strikes:
        mag = abs(row[key])
        if mag > best_mag:
            best_mag = mag
    if best_mag <= 0.0:
        return None
    tol = 1e-12 * best_mag
    candidates = [row["K"] for row in strikes if abs(abs(row[key]) - best_mag) <= tol]
    return min(candidates, key=lambda k: (abs(k - spot), k))


def _classify_regime(strikes: list[dict[str, Any]], gex_total: float) -> str | None:
    if not strikes:
        return None
    sum_abs = sum(abs(row["gex"]) for row in strikes)
    if abs(gex_total) <= ZERO_REL_TOL * sum_abs:
        return "neutral"
    return "positive" if gex_total > 0.0 else "negative"


def _aggregate_contracts_view(
    contracts: list[_IncludedContract],
    spot: float,
    r: float,
    q: float,
) -> dict[str, Any]:
    """Build strikes list, totals, walls, gamma flip, and regime for a contract set."""
    by_strike: dict[float, list[_IncludedContract]] = {}
    for c in contracts:
        by_strike.setdefault(c.strike, []).append(c)

    sorted_strikes = sorted(by_strike.keys())
    strike_rows: list[dict[str, Any]] = []

    for strike in sorted_strikes:
        group = by_strike[strike]
        gex_call = 0.0
        gex_put = 0.0
        oi_call = 0
        oi_put = 0

        dex_sum = 0.0
        has_dex = False

        vex_sum = 0.0
        cex_sum = 0.0
        has_iv_contract = False

        for c in group:
            gex_val = contract_gex(c.opt_type, c.gamma_used, c.oi, c.multiplier, spot)
            if c.opt_type == "CALL":
                gex_call += gex_val
                oi_call += c.oi
            else:
                gex_put += gex_val
                oi_put += c.oi

            if c.delta_used is not None:
                dex_sum += contract_dex(c.opt_type, c.delta_used, c.oi, c.multiplier, spot)
                has_dex = True

            if c.sigma is not None:
                vanna = bs_vanna(spot, c.strike, c.T, r, q, c.sigma)
                charm = bs_charm(c.opt_type, spot, c.strike, c.T, r, q, c.sigma)
                vex_sum += c.sign * vanna * c.oi * c.multiplier * spot * 0.01
                cex_sum += c.sign * charm * c.oi * c.multiplier * spot / 365.0
                has_iv_contract = True

        strike_rows.append(
            {
                "K": strike,
                "gex": gex_call + gex_put,
                "gex_call": gex_call,
                "gex_put": gex_put,
                "dex": dex_sum if has_dex else None,
                "vex": vex_sum if has_iv_contract else None,
                "cex": cex_sum if has_iv_contract else None,
                "oi_call": oi_call,
                "oi_put": oi_put,
            }
        )

    if not strike_rows:
        return {
            "strikes": [],
            "gex_total": None,
            "dex_total": None,
            "vex_total": None,
            "cex_total": None,
            "call_wall": None,
            "put_wall": None,
            "gamma_flip": None,
            "gamma_flip_all": [],
            "regime": None,
        }

    gex_total = sum(row["gex"] for row in strike_rows)

    dex_vals = [row["dex"] for row in strike_rows if row["dex"] is not None]
    dex_total = sum(dex_vals) if dex_vals else None

    vex_vals = [row["vex"] for row in strike_rows if row["vex"] is not None]
    vex_total = sum(vex_vals) if vex_vals else None

    cex_vals = [row["cex"] for row in strike_rows if row["cex"] is not None]
    cex_total = sum(cex_vals) if cex_vals else None

    call_wall = _compute_wall(strike_rows, "gex_call", spot)
    put_wall = _compute_wall(strike_rows, "gex_put", spot)

    # Cumulative GEX for Gamma Flip (spec 3.6)
    cum_gex: list[float] = []
    running = 0.0
    for row in strike_rows:
        running += row["gex"]
        cum_gex.append(running)

    flips, _ = _find_zero_crossings(sorted_strikes, cum_gex)
    gamma_flip = _nearest_to_spot(flips, spot)
    regime = _classify_regime(strike_rows, gex_total)

    return {
        "strikes": strike_rows,
        "gex_total": gex_total,
        "dex_total": dex_total,
        "vex_total": vex_total,
        "cex_total": cex_total,
        "call_wall": call_wall,
        "put_wall": put_wall,
        "gamma_flip": gamma_flip,
        "gamma_flip_all": flips,
        "regime": regime,
    }


def _compute_zero_gamma_sweep(
    contracts: list[_IncludedContract],
    spot: float,
    r: float,
    q: float,
    sweep_range: float,
    sweep_step: float,
) -> tuple[float | None, list[int] | None]:
    """Compute zero-gamma spot level by sweeping spot with fixed-strike IV (spec 3.7)."""
    iv_contracts = [c for c in contracts if c.sigma is not None]
    if not iv_contracts:
        return None, [0, 0]

    steps = round(2.0 * sweep_range / sweep_step)
    spots: list[float] = []
    gex_curve: list[float] = []

    for k in range(steps + 1):
        s_prime = spot * (1.0 - sweep_range + k * sweep_step)
        total = 0.0
        s_sq_pct = (s_prime * s_prime) * 0.01
        for c in iv_contracts:
            # c.sigma is guaranteed not None here
            gamma_bs = bs_gamma(s_prime, c.strike, c.T, r, q, c.sigma)  # type: ignore[arg-type]
            total += c.sign * gamma_bs * c.oi * c.multiplier * s_sq_pct
        spots.append(s_prime)
        gex_curve.append(total)

    roots, edge_signs = _find_zero_crossings(spots, gex_curve)
    if roots:
        return _nearest_to_spot(roots, spot), None
    return None, edge_signs


def compute(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Compute GEX/DEX/VEX/CEX and structural levels from a chain_snapshot_v1 dict."""
    if not isinstance(snapshot, dict):
        raise ValueError("snapshot must be a dict")

    spot_raw = snapshot.get("spot")
    if not _is_finite_number(spot_raw) or spot_raw <= 0.0:
        raise ValueError(f"Invalid or missing spot price: {spot_raw!r}")
    spot = float(spot_raw)

    data_source = snapshot.get("data_source", "futu_opend")
    if data_source not in ("futu_opend", "synthetic"):
        raise ValueError(f"Unknown data_source: {data_source!r}")

    as_of_utc_str = snapshot["as_of_utc"]
    as_of_utc = _parse_utc(as_of_utc_str)
    as_of_ny_date = as_of_utc.astimezone(_NY_TZ).date()

    expiry_close_map: dict[str, str] = snapshot["expiry_close_utc"]
    expiry_close_dt: dict[str, datetime] = {
        exp: _parse_utc(ts) for exp, ts in expiry_close_map.items()
    }

    params = snapshot["params"]
    r = float(params["r"])
    q = float(params["q"])
    sweep_range = float(params["sweep_range"])
    sweep_step = float(params["sweep_step"])
    t_floor_seconds = float(params["T_floor_seconds"])
    aggregate_first_n = int(params["aggregate_first_n"])
    stale_after_seconds = float(params["stale_after_seconds"])

    contracts_raw = snapshot.get("contracts", [])
    contracts_total = len(contracts_raw)

    excluded_expired = 0
    missing_oi = 0
    missing_greeks = 0
    missing_greeks_oi = 0
    missing_iv = 0
    missing_delta = 0
    recomputed_gamma = 0
    recomputed_delta = 0
    missing_multiplier = 0
    stale_quotes = 0

    included_oi_total = 0
    gamma_rel_diffs: list[float] = []
    included_by_expiry: dict[str, list[_IncludedContract]] = {}

    for raw in contracts_raw:
        expiry = raw["expiry"]
        if expiry not in expiry_close_dt:
            raise ValueError(f"Expiry {expiry!r} missing from expiry_close_utc")
        close_dt = expiry_close_dt[expiry]

        # 1. Expired check (spec C4)
        remaining_sec = (close_dt - as_of_utc).total_seconds()
        if remaining_sec < 0.0:
            excluded_expired += 1
            continue

        # 2. OI check (spec 4)
        oi_raw = raw.get("oi")
        if not _is_finite_number(oi_raw) or oi_raw < 0:
            missing_oi += 1
            continue
        oi = int(oi_raw)

        gamma_raw = raw.get("gamma")
        delta_raw = raw.get("delta")
        iv_pct_raw = raw.get("iv_pct")

        has_gamma = _is_finite_number(gamma_raw) and float(gamma_raw) > 0.0
        has_iv = _is_finite_number(iv_pct_raw) and float(iv_pct_raw) > 0.0
        has_delta = _is_finite_number(delta_raw) and float(delta_raw) != 0.0

        # 3. Missing Greeks check (spec 4: before multiplier check)
        if oi > 0 and not has_gamma and not has_iv:
            missing_greeks += 1
            missing_greeks_oi += oi
            continue

        # 4. Multiplier check (spec 4)
        mult_raw = raw.get("multiplier")
        if not _is_finite_number(mult_raw) or mult_raw <= 0:
            missing_multiplier += 1
            continue
        multiplier = float(mult_raw)

        opt_type = raw["type"]
        sign = _option_sign(opt_type)
        strike = float(raw["strike"])

        # Contract is included from this point on
        included_oi_total += oi
        T = max(remaining_sec, t_floor_seconds) / SECONDS_PER_YEAR

        # 5. Stale quote check (spec 4)
        q_time_raw = raw.get("quote_time_utc")
        if q_time_raw is None:
            stale_quotes += 1
        else:
            q_dt = _parse_utc(q_time_raw)
            if (as_of_utc - q_dt).total_seconds() > stale_after_seconds:
                stale_quotes += 1

        # 6. Resolve IV
        sigma: float | None = float(iv_pct_raw) / 100.0 if has_iv else None
        if sigma is None:
            missing_iv += 1

        # 7. Resolve Gamma
        if has_gamma:
            gamma_used = float(gamma_raw)
            if oi > 0 and sigma is not None:
                gamma_bs = bs_gamma(spot, strike, T, r, q, sigma)
                gamma_rel_diffs.append(abs(gamma_bs - gamma_used) / gamma_used)
        elif sigma is not None:
            gamma_used = bs_gamma(spot, strike, T, r, q, sigma)
            recomputed_gamma += 1
        else:
            # oi == 0 and both gamma and iv are missing/zero
            gamma_used = 0.0

        # 8. Resolve Delta
        if has_delta:
            delta_used: float | None = float(delta_raw)
        elif sigma is not None:
            delta_used = bs_delta(opt_type, spot, strike, T, r, q, sigma)
            recomputed_delta += 1
        elif oi == 0:
            # Spec 4: OI=0 contributes 0 to DEX (never null) and is not counted in missing_delta
            delta_used = 0.0
        else:
            delta_used = None
            missing_delta += 1

        included_by_expiry.setdefault(expiry, []).append(
            _IncludedContract(
                code=raw["code"],
                opt_type=opt_type,
                sign=sign,
                strike=strike,
                expiry=expiry,
                oi=oi,
                multiplier=multiplier,
                T=T,
                gamma_used=gamma_used,
                delta_used=delta_used,
                sigma=sigma,
            )
        )

    # Sort valid expiries ascending by calendar date string (YYYY-MM-DD)
    valid_expiries = sorted(included_by_expiry.keys())

    expirations_out: list[dict[str, Any]] = []
    for expiry in valid_expiries:
        view = _aggregate_contracts_view(included_by_expiry[expiry], spot, r, q)
        dte_calendar = (date.fromisoformat(expiry) - as_of_ny_date).days
        expirations_out.append(
            {
                "expiry": expiry,
                "dte_calendar": dte_calendar,
                **view,
            }
        )

    # Aggregate view over first N valid expiries (spec C5 & 4)
    agg_expiries = valid_expiries[:aggregate_first_n]
    agg_contracts: list[_IncludedContract] = []
    for exp in agg_expiries:
        agg_contracts.extend(included_by_expiry[exp])

    agg_view = _aggregate_contracts_view(agg_contracts, spot, r, q)
    zero_gamma, zero_gamma_edge_signs = _compute_zero_gamma_sweep(
        agg_contracts, spot, r, q, sweep_range, sweep_step
    )
    aggregate_out = {
        "expiries": agg_expiries,
        **agg_view,
        "zero_gamma": zero_gamma,
        "zero_gamma_edge_signs": zero_gamma_edge_signs,
    }

    oi_denom = included_oi_total + missing_greeks_oi
    coverage_oi: float | None = (included_oi_total / oi_denom) if oi_denom > 0 else None
    median_rel_diff: float | None = (
        float(statistics.median(gamma_rel_diffs)) if gamma_rel_diffs else None
    )

    return {
        "schema": "gex_result_v1",
        "symbol": snapshot["symbol"],
        "spot": spot,
        "spot_time_utc": snapshot["spot_time_utc"],
        "fetch_started_utc": snapshot["fetch_started_utc"],
        "fetch_finished_utc": snapshot["fetch_finished_utc"],
        "computed_at_utc": as_of_utc_str,
        "data_source": data_source,
        "quote_delay": snapshot["quote_delay"],
        "params": {
            "r": r,
            "q": q,
            "dealer_model": "customer_long_put_short_call",
            "unit": "usd_per_1pct",
        },
        "expirations": expirations_out,
        "aggregate": aggregate_out,
        "quality": {
            "contracts_total": contracts_total,
            "excluded_expired": excluded_expired,
            "missing_oi": missing_oi,
            "missing_greeks": missing_greeks,
            "missing_greeks_oi": missing_greeks_oi,
            "missing_iv": missing_iv,
            "missing_delta": missing_delta,
            "recomputed_gamma": recomputed_gamma,
            "recomputed_delta": recomputed_delta,
            "missing_multiplier": missing_multiplier,
            "stale_quotes": stale_quotes,
            "coverage_oi": coverage_oi,
            "gamma_src_vs_bs_median_rel_diff": median_rel_diff,
        },
    }
