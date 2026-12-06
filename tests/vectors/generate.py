"""Regenerate every test vector, synthetic fixture and expected result.

Rules (see the project's GEX specification, v0.2.1):
- Reference values come only from a third-party library (vollib, Black-Scholes-Merton
  analytical gamma/delta), central finite differences of that library's delta, and plain
  arithmetic written out below.
- This script must never import the implementations under ``src/``.
- All data is synthetic. No real market data.

Usage:
    python tests/vectors/generate.py            # write into the repository's tests/ folder
    python tests/vectors/generate.py OUT_DIR    # write into OUT_DIR (used by the self-check test)
"""
from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from vollib.black_scholes_merton.greeks.analytical import delta as v_delta
from vollib.black_scholes_merton.greeks.analytical import gamma as v_gamma

YEAR_SECONDS = 365 * 24 * 3600
ZERO_REL = 1e-9  # "equals zero" test from spec 3.6 / 3.7

# ---------------------------------------------------------------- reference Greeks


def flag(kind: str) -> str:
    return "c" if kind == "CALL" else "p"


def ref_gamma(kind, S, K, T, r, q, sigma):
    return v_gamma(flag(kind), S, K, T, r, sigma, q)


def ref_delta(kind, S, K, T, r, q, sigma):
    return v_delta(flag(kind), S, K, T, r, sigma, q)


def ref_vanna(kind, S, K, T, r, q, sigma):
    """dDelta/dSigma by central difference of vollib's delta (per 1.00 of vol)."""
    h = sigma * 1e-4
    return (ref_delta(kind, S, K, T, r, q, sigma + h) - ref_delta(kind, S, K, T, r, q, sigma - h)) / (2 * h)


def ref_charm(kind, S, K, T, r, q, sigma):
    """dDelta/dt with calendar time moving forward (= -dDelta/dT), per year."""
    h = T * 1e-4
    return -(ref_delta(kind, S, K, T + h, r, q, sigma) - ref_delta(kind, S, K, T - h, r, q, sigma)) / (2 * h)


# ---------------------------------------------------------------- output helpers


def dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- 1. Greeks vectors


def greeks_vectors():
    S, r = 100.0, 0.04
    records = []
    for kind in ("CALL", "PUT"):
        for K in (90.0, 100.0, 110.0):
            for T in (1 / (365 * 24), 1 / 365, 30 / 365, 1.0):
                for sigma in (0.05, 0.2, 1.0):
                    for q in (0.0, 0.015):
                        records.append({
                            "type": kind, "S": S, "K": K, "T": T, "r": r, "q": q, "sigma": sigma,
                            "gamma": ref_gamma(kind, S, K, T, r, q, sigma),
                            "delta": ref_delta(kind, S, K, T, r, q, sigma),
                            "vanna": ref_vanna(kind, S, K, T, r, q, sigma),
                            "charm": ref_charm(kind, S, K, T, r, q, sigma),
                        })
    return {
        "schema": "greeks_bs_vectors_v1",
        "source": "gamma, delta: vollib black_scholes_merton analytical; vanna, charm: central "
                  "differences of vollib delta (h = sigma*1e-4, h = T*1e-4)",
        "units": {"T": "years (calendar, 365 days)", "sigma": "decimal (0.2 = 20%)",
                  "vanna": "dDelta per 1.00 change in sigma",
                  "charm": "dDelta per year, calendar time moving forward (= -dDelta/dT)"},
        "tolerance": {"gamma": {"rel": 1e-9, "abs": 1e-12}, "delta": {"rel": 1e-9, "abs": 1e-12},
                      "vanna": {"rel": 1e-5, "abs": 1e-9}, "charm": {"rel": 1e-5, "abs": 1e-8}},
        "records": records,
    }


# ---------------------------------------------------------------- 2. GEX arithmetic vectors


def gex_arith_vectors():
    rows = [
        # kind, gamma, delta, oi, multiplier, spot
        ("CALL", 0.05, 0.5, 1000, 100, 100.0),
        ("PUT", 0.05, -0.5, 1000, 100, 100.0),
        ("CALL", 0.02, 0.3, 250, 10, 450.5),
        ("PUT", 0.001, -0.9, 3, 100, 728.08),
        ("CALL", 0.0, 0.0, 0, 100, 100.0),
    ]
    records = []
    for kind, g, d, oi, m, s in rows:
        sign = 1 if kind == "CALL" else -1
        records.append({
            "type": kind, "gamma": g, "delta": d, "oi": oi, "multiplier": m, "spot": s,
            "gex": sign * g * oi * m * s * s * 0.01,
            "dex": sign * d * oi * m * s,
        })
    # Hand-computed checks (written out by hand, not derived from the lines above).
    assert records[0]["gex"] == 500000.0 and records[1]["gex"] == -500000.0
    assert math.isclose(records[0]["dex"], 5_000_000.0) and math.isclose(records[1]["dex"], 5_000_000.0)
    assert math.isclose(records[2]["gex"], 101475.125) and math.isclose(records[2]["dex"], 337875.0)
    return {
        "schema": "gex_arith_vectors_v1",
        "formula": "gex = s*gamma*oi*multiplier*spot^2*0.01; dex = s*delta*oi*multiplier*spot; s = +1 call, -1 put",
        "tolerance": {"rel": 1e-12, "abs": 1e-9},
        "records": records,
    }


# ---------------------------------------------------------------- 3. fixtures

DEFAULT_PARAMS = {"r": 0.04, "q": 0.01, "sweep_range": 0.10, "sweep_step": 0.0025,
                  "T_floor_seconds": 3600, "coverage_warn": 0.95, "aggregate_first_n": 5,
                  "stale_after_seconds": 345600}

FRI_CLOSE = "2026-12-04T21:00:00Z"
EXPIRY_CLOSE = {
    "2026-12-03": "2026-12-03T21:00:00Z",
    "2026-12-04": "2026-12-04T21:00:00Z",
    "2026-12-07": "2026-12-07T21:00:00Z",
    "2026-12-08": "2026-12-08T21:00:00Z",
    "2026-12-09": "2026-12-09T21:00:00Z",
    "2026-12-10": "2026-12-10T21:00:00Z",
    "2026-12-11": "2026-12-11T21:00:00Z",
    "2026-12-14": "2026-12-14T21:00:00Z",
    "2026-12-18": "2026-12-18T21:00:00Z",
}


def code(expiry, kind, strike):
    return f"TEST.ETF{expiry.replace('-', '')[2:]}{kind[0]}{int(round(strike * 1000)):06d}"


def contract(expiry, kind, strike, oi, gamma, delta, iv_pct, quote_time=FRI_CLOSE, multiplier=100):
    return {"code": code(expiry, kind, strike), "type": kind, "strike": strike, "expiry": expiry,
            "oi": oi, "multiplier": multiplier, "gamma": gamma, "delta": delta,
            "iv_pct": iv_pct, "quote_time_utc": quote_time}


def snapshot(contracts, *, as_of=FRI_CLOSE, spot=100.0, params=None, expiries=None):
    used = sorted({c["expiry"] for c in contracts}) if expiries is None else expiries
    p = dict(DEFAULT_PARAMS)
    p.update(params or {})
    return {
        "schema": "chain_snapshot_v1", "symbol": "TEST.ETF", "as_of_utc": as_of, "spot": spot,
        "spot_time_utc": as_of, "fetch_started_utc": as_of, "fetch_finished_utc": as_of,
        "quote_delay": "unknown",
        "expiry_close_utc": {e: EXPIRY_CLOSE[e] for e in used},
        "params": p, "contracts": contracts,
    }


# ---------------------------------------------------------------- 4. reference evaluation of a fixture


def is_zero(x, scale):
    return abs(x) <= ZERO_REL * scale if scale > 0 else x == 0


def crossings(points):
    """points: list of (x, y) sorted by x. Returns zero crossings per spec 3.6/3.7."""
    scale = max((abs(y) for _, y in points), default=0.0)
    roots = []
    for j, (x, y) in enumerate(points):
        if is_zero(y, scale):
            if 0 < j < len(points) - 1 and points[j - 1][1] * points[j + 1][1] < 0:
                roots.append(x)
            continue
        if j + 1 < len(points):
            x2, y2 = points[j + 1]
            if not is_zero(y2, scale) and y * y2 < 0:
                roots.append(x + (0 - y) * (x2 - x) / (y2 - y))
    return roots


def nearest(values, spot):
    return min(values, key=lambda v: (abs(v - spot), v)) if values else None


def sum_or_none(values):
    vals = [v for v in values if v is not None]
    return sum(vals) if vals else None


def wall(strike_values, spot):
    best = max((abs(v) for v in strike_values.values()), default=0.0)
    if best == 0:
        return None
    return nearest([k for k, v in strike_values.items() if abs(v) == best], spot)


def evaluate(snap):
    """Reference expected values, written directly from the spec text."""
    p = snap["params"]
    S, r, q = snap["spot"], p["r"], p["q"]
    as_of = parse(snap["as_of_utc"])
    quality = {"contracts_total": len(snap["contracts"]), "excluded_expired": 0, "missing_oi": 0,
               "missing_greeks": 0, "missing_greeks_oi": 0, "missing_iv": 0, "missing_delta": 0,
               "recomputed_gamma": 0, "recomputed_delta": 0, "missing_multiplier": 0, "stale_quotes": 0}
    if S is None or not isinstance(S, (int, float)) or not math.isfinite(S) or S <= 0:
        raise ValueError("spot is missing or invalid")
    included = []
    rel_diffs = []
    for c in snap["contracts"]:
        close = parse(snap["expiry_close_utc"][c["expiry"]])
        if close < as_of:
            quality["excluded_expired"] += 1
            continue
        oi, m = c["oi"], c["multiplier"]
        if oi is None or oi < 0:
            quality["missing_oi"] += 1
            continue
        g = c["gamma"] or 0.0  # null is treated like 0 ("no value"), spec v0.2.2
        d_src = c["delta"] or 0.0
        sigma = (c["iv_pct"] or 0.0) / 100
        if oi > 0 and g == 0 and sigma == 0:
            quality["missing_greeks"] += 1
            quality["missing_greeks_oi"] += oi
            continue
        if m is None or m <= 0:
            quality["missing_multiplier"] += 1
            continue
        T = max((close - as_of).total_seconds(), p["T_floor_seconds"]) / YEAR_SECONDS
        if sigma > 0 and g == 0:
            g = ref_gamma(c["type"], S, c["strike"], T, r, q, sigma)
            quality["recomputed_gamma"] += 1
        elif sigma > 0 and oi > 0 and g > 0:
            bs = ref_gamma(c["type"], S, c["strike"], T, r, q, sigma)
            rel_diffs.append(abs(bs - g) / g)
        d = d_src
        if d_src == 0 and sigma > 0:
            d = ref_delta(c["type"], S, c["strike"], T, r, q, sigma)
            quality["recomputed_delta"] += 1
        elif d_src == 0 and oi > 0:
            d = None  # cannot be recomputed without IV: excluded from DEX (spec 4)
            quality["missing_delta"] += 1
        elif d_src == 0:
            d = 0.0  # OI = 0: contributes 0, not missing (spec 4, v0.2.3)
        if sigma == 0:
            quality["missing_iv"] += 1
        qt = c["quote_time_utc"]
        if qt is None or (as_of - parse(qt)).total_seconds() > p["stale_after_seconds"]:
            quality["stale_quotes"] += 1
        s = 1 if c["type"] == "CALL" else -1
        row = {"expiry": c["expiry"], "K": c["strike"], "type": c["type"], "oi": oi, "T": T, "sigma": sigma,
               "gex": s * g * oi * m * S * S * 0.01, "dex": None if d is None else s * d * oi * m * S,
               "vex": None, "cex": None, "s": s, "m": m}
        if sigma > 0:
            row["vex"] = s * ref_vanna(c["type"], S, c["strike"], T, r, q, sigma) * oi * m * S * 0.01
            row["cex"] = s * ref_charm(c["type"], S, c["strike"], T, r, q, sigma) * oi * m * S / 365
        included.append(row)

    inc_oi = sum(x["oi"] for x in included)
    denom = inc_oi + quality["missing_greeks_oi"]
    quality["coverage_oi"] = inc_oi / denom if denom else None
    rel_diffs.sort()
    n = len(rel_diffs)
    quality["gamma_src_vs_bs_median_rel_diff"] = (
        None if n == 0 else (rel_diffs[n // 2] if n % 2 else (rel_diffs[n // 2 - 1] + rel_diffs[n // 2]) / 2))

    def summarize(rows):
        strikes = {}
        for x in rows:
            st = strikes.setdefault(x["K"], {"K": x["K"], "gex": 0.0, "gex_call": 0.0, "gex_put": 0.0,
                                             "dex": None, "vex": None, "cex": None, "oi_call": 0, "oi_put": 0})
            st["gex"] += x["gex"]
            if x["dex"] is not None:  # spec 4: a strike with no contract that has delta stays null
                st["dex"] = (st["dex"] or 0.0) + x["dex"]
            if x["vex"] is not None:  # spec 6.4: a strike with no contract that has IV stays null
                st["vex"] = (st["vex"] or 0.0) + x["vex"]
                st["cex"] = (st["cex"] or 0.0) + x["cex"]
            if x["type"] == "CALL":
                st["gex_call"] += x["gex"]
                st["oi_call"] += x["oi"]
            else:
                st["gex_put"] += x["gex"]
                st["oi_put"] += x["oi"]
        ordered = [strikes[k] for k in sorted(strikes)]
        cum, pts = 0.0, []
        for st in ordered:
            cum += st["gex"]
            pts.append((st["K"], cum))
        flips = crossings(pts)
        total = sum(st["gex"] for st in ordered)
        scale = sum(abs(st["gex"]) for st in ordered)
        if not ordered:
            regime = None
        elif is_zero(total, scale):
            regime = "neutral"
        else:
            regime = "positive" if total > 0 else "negative"
        return {
            "strikes": ordered,
            "gex_total": total if ordered else None,  # spec 6.4: empty view -> null
            "dex_total": sum_or_none(st["dex"] for st in ordered),
            "vex_total": sum_or_none(st["vex"] for st in ordered),
            "cex_total": sum_or_none(st["cex"] for st in ordered),
            "call_wall": wall({st["K"]: st["gex_call"] for st in ordered}, S),
            "put_wall": wall({st["K"]: st["gex_put"] for st in ordered}, S),
            "gamma_flip": nearest(flips, S),
            "gamma_flip_all": flips,
            "regime": regime,
        }

    expiries = sorted({x["expiry"] for x in included})
    out_exp = [dict({"expiry": e}, **summarize([x for x in included if x["expiry"] == e])) for e in expiries]
    agg_exp = expiries[: p["aggregate_first_n"]]
    agg_rows = [x for x in included if x["expiry"] in agg_exp]
    agg = dict({"expiries": agg_exp}, **summarize(agg_rows))

    # Zero gamma sweep (spec 3.7): aggregate only, contracts with sigma > 0, IV held fixed.
    N = round(2 * p["sweep_range"] / p["sweep_step"])
    grid = [S * (1 - p["sweep_range"] + k * p["sweep_step"]) for k in range(N + 1)]
    pts = []
    for s2 in grid:
        G = 0.0
        for x in agg_rows:
            if x["sigma"] > 0:
                G += x["s"] * ref_gamma(x["type"], s2, x["K"], x["T"], r, q, x["sigma"]) * x["oi"] * x["m"] * s2 * s2 * 0.01
        pts.append((s2, G))
    roots = crossings(pts)
    agg["zero_gamma"] = nearest(roots, S)
    g_scale = max(abs(y) for _, y in pts)

    def sign0(y):
        return 0 if is_zero(y, g_scale) else (1 if y > 0 else -1)

    agg["zero_gamma_edge_signs"] = None if roots else [sign0(pts[0][1]), sign0(pts[-1][1])]

    return {"expirations": out_exp, "aggregate": agg, "quality": quality}


EXPECTED_TOLERANCE = {
    "money_rel": 1e-9, "money_abs": 1e-6,
    "vex_cex_rel": 1e-5, "vex_cex_abs": 1e-3,
    "price_abs": 1e-9,
    "zero_gamma_abs": "0.01 * spot * sweep_step",
    "ratio_abs": 1e-12,
}


# ---------------------------------------------------------------- 5. fixture definitions


def call_delta(K):
    return {90.0: 0.9, 95.0: 0.75, 100.0: 0.5, 105.0: 0.25, 110.0: 0.1}[K]


def fx_basic_two_expiries():
    A, B = "2026-12-07", "2026-12-11"
    spec = {
        A: {90.0: ((100, 0.01), (3000, 0.02)), 95.0: ((500, 0.03), (2500, 0.04)),
            100.0: ((2200, 0.06), (2000, 0.06)), 105.0: ((3000, 0.04), (400, 0.03)),
            110.0: ((2500, 0.02), (100, 0.01))},
        B: {95.0: ((200, 0.02), (1000, 0.03)), 100.0: ((1500, 0.04), (500, 0.045)),
            105.0: ((1000, 0.03), (800, 0.02))},
    }
    cs = []
    for e, strikes in spec.items():
        for K, ((coi, cg), (poi, pg)) in strikes.items():
            cs.append(contract(e, "CALL", K, coi, cg, call_delta(K), 20.0))
            cs.append(contract(e, "PUT", K, poi, pg, call_delta(K) - 1, 22.0))
    snap = snapshot(cs)
    exp = evaluate(snap)
    a, b = exp["expirations"]
    assert len(a["gamma_flip_all"]) == 1 and len(b["gamma_flip_all"]) == 1
    assert len(exp["aggregate"]["gamma_flip_all"]) == 1
    # Hand check (GEX factor M*S^2*0.01 = 10,000): expiry A flip between 105 and 110.
    assert math.isclose(a["gamma_flip"], 105 + 240000 / 490000 * 5)
    # Call GEX: 100 -> 132e4 (largest); put |GEX|: 100 -> 120e4 beats 95 -> 100e4.
    assert a["call_wall"] == 100.0 and a["put_wall"] == 100.0 and a["regime"] == "positive"
    return snap, exp


def fx_no_flip():
    e = "2026-12-11"
    cs = [contract(e, "PUT", K, oi, g, d, 25.0) for K, oi, g, d in
          ((90.0, 1000, 0.01, -0.1), (95.0, 2000, 0.02, -0.25), (100.0, 1500, 0.04, -0.5), (105.0, 500, 0.03, -0.75))]
    snap = snapshot(cs)
    exp = evaluate(snap)
    assert exp["expirations"][0]["gamma_flip"] is None and exp["expirations"][0]["gamma_flip_all"] == []
    assert exp["expirations"][0]["call_wall"] is None
    assert exp["aggregate"]["zero_gamma"] is None and exp["aggregate"]["zero_gamma_edge_signs"] == [-1, -1]
    return snap, exp


def fx_multi_flip():
    e = "2026-12-07"
    cs = [
        contract(e, "CALL", 90.0, 1000, 0.05, 0.9, 20.0),
        contract(e, "PUT", 95.0, 2000, 0.06, -0.25, 20.0),
        contract(e, "CALL", 100.0, 2000, 0.05, 0.5, 20.0),
        contract(e, "PUT", 105.0, 1500, 0.04, -0.75, 20.0),
        contract(e, "CALL", 110.0, 2000, 0.04, 0.1, 20.0),
    ]
    snap = snapshot(cs)
    exp = evaluate(snap)
    x = exp["expirations"][0]
    want = [90 + 50 / 120 * 5, 98.5, 102.5, 105 + 30 / 80 * 5]
    assert len(x["gamma_flip_all"]) == 4 and all(math.isclose(u, v) for u, v in zip(x["gamma_flip_all"], want))
    assert math.isclose(x["gamma_flip"], 98.5)
    return snap, exp


def fx_zero_on_strike():
    e = "2026-12-07"
    cs = [
        contract(e, "PUT", 90.0, 800, 0.05, -0.1, 20.0),    # -400,000
        contract(e, "PUT", 95.0, 1200, 0.05, -0.25, 20.0),  # -600,000
        contract(e, "CALL", 100.0, 2000, 0.05, 0.5, 20.0),  # +1,000,000 -> cumulative 0 at 100
        contract(e, "CALL", 105.0, 400, 0.05, 0.25, 20.0),  # +200,000
    ]
    snap = snapshot(cs)
    exp = evaluate(snap)
    assert exp["expirations"][0]["gamma_flip_all"] == [100.0]
    return snap, exp


def fx_missing_data():
    e = "2026-12-07"
    stale = iso(parse(FRI_CLOSE) - timedelta(days=10))
    cs = [
        contract(e, "CALL", 100.0, 1000, 0.05, 0.5, 20.0),            # normal
        contract(e, "PUT", 100.0, None, 0.05, -0.5, 20.0),            # missing OI
        contract(e, "CALL", 105.0, 0, 0.03, 0.3, 20.0),               # OI = 0: included, not missing
        contract(e, "PUT", 95.0, 500, 0.0, 0.0, 0.0),                 # missing greeks
        contract(e, "CALL", 105.0, 800, 0.0, 0.3, 25.0),              # gamma only missing -> recompute
        contract(e, "PUT", 90.0, 600, 0.02, 0.0, 30.0),               # delta missing -> recompute
        contract(e, "CALL", 110.0, 400, 0.01, 0.1, 0.0),              # IV missing -> no VEX/CEX/sweep
        contract(e, "PUT", 100.0, 700, 0.04, -0.5, 20.0, multiplier=None),  # missing multiplier
        contract(e, "CALL", 95.0, 300, 0.03, 0.7, 18.0, quote_time=stale),  # stale quote
        contract(e, "CALL", 90.0, 100, 0.01, 0.9, 20.0, quote_time=None),   # quote time unknown -> stale
    ]
    snap = snapshot(cs)
    exp = evaluate(snap)
    qy = exp["quality"]
    assert (qy["missing_oi"], qy["missing_greeks"], qy["missing_greeks_oi"], qy["recomputed_gamma"],
            qy["recomputed_delta"], qy["missing_iv"], qy["missing_multiplier"], qy["stale_quotes"]) == (1, 1, 500, 1, 1, 1, 1, 2)
    assert math.isclose(qy["coverage_oi"], 3200 / 3700)
    return snap, exp


def fx_expired_and_0dte():
    as_of = "2026-12-04T20:30:00Z"  # 15:30 New York time, 30 minutes before the 0DTE close
    cs = [
        contract("2026-12-03", "CALL", 100.0, 5000, 0.05, 0.5, 20.0, quote_time=as_of),  # expired
        contract("2026-12-03", "PUT", 100.0, 5000, 0.05, -0.5, 20.0, quote_time=as_of),  # expired
        contract("2026-12-04", "CALL", 100.0, 3000, 0.0, 0.5, 15.0, quote_time=as_of),   # 0DTE, gamma recomputed with T_floor
        contract("2026-12-04", "PUT", 99.0, 2500, 0.2, -0.3, 16.0, quote_time=as_of),    # 0DTE
        contract("2026-12-07", "CALL", 102.0, 1000, 0.04, 0.35, 18.0, quote_time=as_of),
        contract("2026-12-07", "PUT", 98.0, 1200, 0.035, -0.3, 19.0, quote_time=as_of),
    ]
    snap = snapshot(cs, as_of=as_of)
    exp = evaluate(snap)
    assert exp["quality"]["excluded_expired"] == 2
    assert [x["expiry"] for x in exp["expirations"]] == ["2026-12-04", "2026-12-07"]
    return snap, exp


def fx_zero_gamma_sweep():
    e, r, q, S = "2026-12-11", DEFAULT_PARAMS["r"], DEFAULT_PARAMS["q"], 100.0
    T = (parse(EXPIRY_CLOSE[e]) - parse(FRI_CLOSE)).total_seconds() / YEAR_SECONDS
    cs = []
    for kind, K, oi, iv in (("PUT", 92.0, 20000, 0.30), ("PUT", 95.0, 30000, 0.26), ("PUT", 98.0, 8000, 0.22),
                            ("CALL", 102.0, 9000, 0.19), ("CALL", 105.0, 28000, 0.18), ("CALL", 108.0, 15000, 0.18)):
        cs.append(contract(e, kind, K, oi, ref_gamma(kind, S, K, T, r, q, iv), ref_delta(kind, S, K, T, r, q, iv), iv * 100))
    snap = snapshot(cs)
    exp = evaluate(snap)
    assert exp["aggregate"]["zero_gamma"] is not None and 95 < exp["aggregate"]["zero_gamma"] < 105
    return snap, exp


def fx_aggregate_first_n():
    expiries = ["2026-12-18", "2026-12-07", "2026-12-14", "2026-12-08", "2026-12-10", "2026-12-09", "2026-12-11"]
    cs = [contract(e, "CALL", 100.0, 100 * (i + 1), 0.05, 0.5, 20.0) for i, e in enumerate(expiries)]
    snap = snapshot(cs)
    exp = evaluate(snap)
    assert exp["aggregate"]["expiries"] == ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]
    return snap, exp


def fx_edge_cases():
    """Spec v0.2.2: missing delta without IV, neutral regime, all-zero sweep, an expiry whose
    contracts are all excluded does not take an aggregate slot."""
    cs = [
        contract("2026-12-07", "PUT", 100.0, 900, 0.0, 0.0, 0.0),          # missing greeks -> whole expiry excluded
        contract("2026-12-08", "CALL", 100.0, 1000, 0.05, None, None),     # gamma only: missing_delta + missing_iv
        contract("2026-12-08", "PUT", 100.0, 1000, 0.05, -0.5, None),      # cancels the call's GEX -> neutral
    ]
    snap = snapshot(cs, params={"aggregate_first_n": 1})
    exp = evaluate(snap)
    x = exp["expirations"]
    assert [e["expiry"] for e in x] == ["2026-12-08"] and exp["aggregate"]["expiries"] == ["2026-12-08"]
    assert x[0]["regime"] == "neutral" and x[0]["strikes"][0]["vex"] is None
    assert x[0]["dex_total"] == 5_000_000.0  # only the put has a delta
    assert exp["quality"]["missing_delta"] == 1 and exp["quality"]["missing_iv"] == 2
    assert exp["aggregate"]["zero_gamma"] is None and exp["aggregate"]["zero_gamma_edge_signs"] == [0, 0]
    return snap, exp


def fx_spot_missing():
    snap = snapshot([contract("2026-12-07", "CALL", 100.0, 1000, 0.05, 0.5, 20.0)])
    snap["spot"] = None
    try:
        evaluate(snap)
    except ValueError:
        return snap, {"error": "ValueError"}
    raise AssertionError("missing spot must raise ValueError")


FIXTURES = {
    "basic_two_expiries": fx_basic_two_expiries,
    "no_flip": fx_no_flip,
    "multi_flip": fx_multi_flip,
    "zero_on_strike": fx_zero_on_strike,
    "missing_data": fx_missing_data,
    "expired_and_0dte": fx_expired_and_0dte,
    "zero_gamma_sweep": fx_zero_gamma_sweep,
    "aggregate_first_n": fx_aggregate_first_n,
    "edge_cases": fx_edge_cases,
    "spot_missing": fx_spot_missing,
}


def main(out: Path) -> None:
    dump(out / "vectors" / "greeks_bs.json", greeks_vectors())
    dump(out / "vectors" / "gex_arith.json", gex_arith_vectors())
    for name, build in FIXTURES.items():
        snap, exp = build()
        dump(out / "fixtures" / f"{name}.json", snap)
        dump(out / "fixtures" / "expected" / f"{name}.json",
             dict({"schema": "gex_expected_v1", "fixture": name, "tolerance": EXPECTED_TOLERANCE}, **exp))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1])
