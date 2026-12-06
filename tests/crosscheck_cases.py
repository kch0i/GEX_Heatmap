"""Seeded random synthetic option chains for comparing the two independent implementations.

Every case is generated from a fixed seed, so a failure is reproducible by its index.
The chains deliberately mix messy inputs (null / zero OI, Greeks, IV, multiplier, stale quotes,
expired and 0DTE expiries) because that is where implementations tend to disagree.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

EXPIRIES = ["2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09",
            "2026-12-10", "2026-12-11", "2026-12-14", "2026-12-18", "2027-01-15"]
AS_OF_CHOICES = ["2026-12-04T14:31:00Z", "2026-12-04T20:30:00Z", "2026-12-04T21:00:00Z",
                 "2026-12-05T02:00:00Z", "2026-12-04T04:30:00Z"]


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _maybe(rng: random.Random, value, p_none=0.05, p_zero=0.08):
    u = rng.random()
    if u < p_none:
        return None
    if u < p_none + p_zero:
        return 0 if isinstance(value, int) else 0.0
    return value


def make_case(index: int) -> dict:
    rng = random.Random(10_000 + index)
    as_of = rng.choice(AS_OF_CHOICES)
    spot = round(rng.uniform(40, 600), 2)
    expiries = sorted(rng.sample(EXPIRIES, rng.randint(1, 7)))
    step = rng.choice([0.5, 1.0, 2.5, 5.0]) * max(1, round(spot / 100))
    contracts = []
    for e in expiries:
        n_strikes = rng.randint(1, 12)
        center = round(spot / step) * step
        strikes = sorted({center + step * k for k in rng.sample(range(-15, 16), n_strikes)})
        for k in strikes:
            if k <= 0:
                continue
            for kind in ("CALL", "PUT"):
                if rng.random() < 0.15:
                    continue
                moneyness = (spot - k) / spot if kind == "CALL" else (k - spot) / spot
                delta = max(min(0.5 + 2.5 * moneyness, 0.999), 0.001) * (1 if kind == "CALL" else -1)
                quote = _parse(as_of) - timedelta(seconds=rng.choice([0, 600, 86_400, 400_000, 900_000]))
                contracts.append({
                    "code": f"RND{index}-{e}-{kind[0]}-{k}",
                    "type": kind, "strike": float(k), "expiry": e,
                    "oi": _maybe(rng, rng.randint(1, 50_000)),
                    "multiplier": rng.choice([100, 100, 100, 10, None]) if rng.random() < 0.1 else 100,
                    "gamma": _maybe(rng, round(rng.uniform(0.0001, 0.08), 6)),
                    "delta": _maybe(rng, round(delta, 6)),
                    "iv_pct": _maybe(rng, round(rng.uniform(5, 120), 3)),
                    "quote_time_utc": None if rng.random() < 0.03 else _iso(quote),
                })
    return {
        "schema": "chain_snapshot_v1", "symbol": "RND.ETF", "as_of_utc": as_of, "spot": spot,
        "spot_time_utc": as_of, "fetch_started_utc": as_of, "fetch_finished_utc": as_of,
        "quote_delay": "unknown",
        "expiry_close_utc": {e: f"{e}T21:00:00Z" for e in expiries},
        "params": {"r": rng.choice([0.0, 0.03, 0.045]), "q": rng.choice([0.0, 0.006, 0.013]),
                   "sweep_range": 0.10, "sweep_step": 0.0025, "T_floor_seconds": 3600,
                   "coverage_warn": 0.95, "aggregate_first_n": rng.choice([1, 3, 5]),
                   "stale_after_seconds": 345_600},
        "contracts": contracts,
    }
