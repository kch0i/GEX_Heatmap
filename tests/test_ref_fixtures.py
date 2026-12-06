"""Fixture acceptance tests for the independent reference GEX core."""
from __future__ import annotations

import copy
import math
import pytest

from conftest import close, fixture_names, load_expected, load_fixture
from gex_heatmap_ref import compute


def _assert_close(actual, expected, *, rel: float, abs_: float, path: str) -> None:
    assert close(actual, expected, rel=rel, abs_=abs_), (
        f"{path}: actual={actual!r}, expected={expected!r} (rel={rel}, abs={abs_})"
    )


def _compare_strike(actual: dict, expected: dict, tol: dict, path: str) -> None:
    money_rel = tol["money_rel"]
    money_abs = tol["money_abs"]
    vex_cex_rel = tol["vex_cex_rel"]
    vex_cex_abs = tol["vex_cex_abs"]
    price_abs = tol["price_abs"]

    for key, exp_val in expected.items():
        assert key in actual, f"{path}: missing key {key!r}"
        act_val = actual[key]
        field_path = f"{path}.{key}"

        if key == "K":
            _assert_close(act_val, exp_val, rel=0.0, abs_=price_abs, path=field_path)
        elif key in ("gex", "gex_call", "gex_put", "dex"):
            _assert_close(act_val, exp_val, rel=money_rel, abs_=money_abs, path=field_path)
        elif key in ("vex", "cex"):
            _assert_close(act_val, exp_val, rel=vex_cex_rel, abs_=vex_cex_abs, path=field_path)
        elif key in ("oi_call", "oi_put"):
            assert act_val == exp_val and type(act_val) is int, f"{field_path}: {act_val!r} != {exp_val!r}"
        else:
            assert act_val == exp_val, f"{field_path}: {act_val!r} != {exp_val!r}"


def _compare_view(
    actual: dict,
    expected: dict,
    tol: dict,
    *,
    spot: float,
    sweep_step: float,
    path: str,
) -> None:
    money_rel = tol["money_rel"]
    money_abs = tol["money_abs"]
    vex_cex_rel = tol["vex_cex_rel"]
    vex_cex_abs = tol["vex_cex_abs"]
    price_abs = tol["price_abs"]
    zero_gamma_abs = 0.01 * spot * sweep_step

    for key, exp_val in expected.items():
        assert key in actual, f"{path}: missing key {key!r}"
        act_val = actual[key]
        field_path = f"{path}.{key}"

        if key == "strikes":
            assert len(act_val) == len(exp_val), (
                f"{field_path}: length {len(act_val)} != {len(exp_val)}"
            )
            for idx, (a_row, e_row) in enumerate(zip(act_val, exp_val)):
                _compare_strike(a_row, e_row, tol, f"{field_path}[{idx}]")
        elif key in ("gex_total", "dex_total"):
            _assert_close(act_val, exp_val, rel=money_rel, abs_=money_abs, path=field_path)
        elif key in ("vex_total", "cex_total"):
            _assert_close(act_val, exp_val, rel=vex_cex_rel, abs_=vex_cex_abs, path=field_path)
        elif key in ("call_wall", "put_wall", "gamma_flip"):
            _assert_close(act_val, exp_val, rel=0.0, abs_=price_abs, path=field_path)
        elif key == "gamma_flip_all":
            assert isinstance(act_val, list) and len(act_val) == len(exp_val), (
                f"{field_path}: {act_val!r} != {exp_val!r}"
            )
            for idx, (a_f, e_f) in enumerate(zip(act_val, exp_val)):
                _assert_close(a_f, e_f, rel=0.0, abs_=price_abs, path=f"{field_path}[{idx}]")
        elif key == "zero_gamma":
            _assert_close(act_val, exp_val, rel=0.0, abs_=zero_gamma_abs, path=field_path)
        else:
            assert act_val == exp_val, f"{field_path}: {act_val!r} != {exp_val!r}"


def _compare_quality(actual: dict, expected: dict, tol: dict) -> None:
    ratio_abs = tol["ratio_abs"]
    for key, exp_val in expected.items():
        assert key in actual, f"quality: missing key {key!r}"
        act_val = actual[key]
        field_path = f"quality.{key}"

        if key in ("coverage_oi", "gamma_src_vs_bs_median_rel_diff"):
            _assert_close(act_val, exp_val, rel=0.0, abs_=ratio_abs, path=field_path)
        else:
            assert act_val == exp_val, f"{field_path}: {act_val!r} != {exp_val!r}"


@pytest.mark.parametrize("name", fixture_names())
def test_fixture_expected(name: str):
    snap = load_fixture(name)
    exp = load_expected(name)

    if "error" in exp:
        assert exp["error"] == "ValueError"
        with pytest.raises(ValueError):
            compute(snap)
        return

    res = compute(snap)
    tol = exp["tolerance"]
    spot = float(snap["spot"])
    sweep_step = float(snap["params"]["sweep_step"])

    # Verify top-level schema and metadata
    assert res["schema"] == "gex_result_v1"
    assert res["symbol"] == snap["symbol"]
    assert res["spot"] == spot
    assert res["spot_time_utc"] == snap["spot_time_utc"]
    assert res["fetch_started_utc"] == snap["fetch_started_utc"]
    assert res["fetch_finished_utc"] == snap["fetch_finished_utc"]
    assert res["computed_at_utc"] == snap["as_of_utc"]
    assert res["data_source"] == "futu_opend"
    assert res["quote_delay"] == snap["quote_delay"]
    assert res["params"] == {
        "r": snap["params"]["r"],
        "q": snap["params"]["q"],
        "dealer_model": "customer_long_put_short_call",
        "unit": "usd_per_1pct",
    }

    assert len(res["expirations"]) == len(exp["expirations"]), (
        f"expirations count {len(res['expirations'])} != {len(exp['expirations'])}"
    )
    for idx, (a_exp, e_exp) in enumerate(zip(res["expirations"], exp["expirations"])):
        _compare_view(
            a_exp,
            e_exp,
            tol,
            spot=spot,
            sweep_step=sweep_step,
            path=f"expirations[{idx}]",
        )

    _compare_view(
        res["aggregate"],
        exp["aggregate"],
        tol,
        spot=spot,
        sweep_step=sweep_step,
        path="aggregate",
    )
    _compare_quality(res["quality"], exp["quality"], tol)


@pytest.mark.parametrize("bad_spot", [None, 0, 0.0, -10.0, math.nan, math.inf, -math.inf, True, False, "100"])
def test_invalid_spot_raises_value_error(bad_spot):
    snap = copy.deepcopy(load_fixture("basic_two_expiries"))
    snap["spot"] = bad_spot
    with pytest.raises(ValueError):
        compute(snap)


def test_all_contracts_excluded_produces_empty_and_null_regime():
    snap = copy.deepcopy(load_fixture("edge_cases"))
    # Keep only the contract with missing greeks
    snap["contracts"] = [snap["contracts"][0]]
    res = compute(snap)
    assert res["expirations"] == []
    agg = res["aggregate"]
    assert agg["expiries"] == []
    assert agg["strikes"] == []
    assert agg["gex_total"] is None
    assert agg["dex_total"] is None
    assert agg["vex_total"] is None
    assert agg["cex_total"] is None
    assert agg["call_wall"] is None
    assert agg["put_wall"] is None
    assert agg["gamma_flip"] is None
    assert agg["gamma_flip_all"] == []
    assert agg["regime"] is None
    assert agg["zero_gamma"] is None
    assert agg["zero_gamma_edge_signs"] == [0, 0]
    assert res["quality"]["coverage_oi"] == 0.0
    assert res["quality"]["gamma_src_vs_bs_median_rel_diff"] is None


def test_dte_calendar_uses_america_new_york_date():
    snap = copy.deepcopy(load_fixture("basic_two_expiries"))
    # 2026-12-05T02:00:00Z is 2026-12-04 21:00 EST in America/New_York
    snap["as_of_utc"] = "2026-12-05T02:00:00Z"
    res = compute(snap)
    dte_by_exp = {e["expiry"]: e["dte_calendar"] for e in res["expirations"]}
    assert dte_by_exp["2026-12-07"] == 3
    assert dte_by_exp["2026-12-11"] == 7


def test_exclusion_order_greeks_before_multiplier():
    snap = copy.deepcopy(load_fixture("edge_cases"))
    # Contract missing both greeks and multiplier -> must count as missing_greeks, not missing_multiplier
    snap["contracts"] = [
        {
            "code": "TEST.ETF261208C100000",
            "type": "CALL",
            "strike": 100.0,
            "expiry": "2026-12-08",
            "oi": 500,
            "multiplier": None,
            "gamma": 0.0,
            "delta": 0.0,
            "iv_pct": 0.0,
            "quote_time_utc": "2026-12-04T21:00:00Z",
        }
    ]
    res = compute(snap)
    q = res["quality"]
    assert q["missing_greeks"] == 1
    assert q["missing_greeks_oi"] == 500
    assert q["missing_multiplier"] == 0
    assert q["coverage_oi"] == 0.0


def test_oi_zero_contract_contributions_and_counters():
    snap = copy.deepcopy(load_fixture("edge_cases"))
    snap["contracts"] = [
        {
            "code": "TEST.ETF261208C100000",
            "type": "CALL",
            "strike": 100.0,
            "expiry": "2026-12-08",
            "oi": 0,
            "multiplier": 100,
            "gamma": 0.0,
            "delta": None,
            "iv_pct": None,
            "quote_time_utc": "2026-12-04T21:00:00Z",
        },
        {
            "code": "TEST.ETF261208P105000",
            "type": "PUT",
            "strike": 105.0,
            "expiry": "2026-12-08",
            "oi": 0,
            "multiplier": 100,
            "gamma": 0.02,
            "delta": 0.0,
            "iv_pct": 20.0,
            "quote_time_utc": "2026-12-04T21:00:00Z",
        },
    ]
    res = compute(snap)
    strikes = {row["K"]: row for row in res["expirations"][0]["strikes"]}

    # Strike 100: OI=0, delta=None, iv=None -> GEX=0, DEX=0 (not None), VEX/CEX=None
    assert strikes[100.0]["gex"] == 0.0
    assert strikes[100.0]["dex"] == 0.0
    assert strikes[100.0]["vex"] is None
    assert strikes[100.0]["cex"] is None

    # Strike 105: OI=0, iv=20 -> GEX=0, DEX=0, VEX=0, CEX=0
    assert strikes[105.0]["gex"] == 0.0
    assert strikes[105.0]["dex"] == 0.0
    assert strikes[105.0]["vex"] == 0.0
    assert strikes[105.0]["cex"] == 0.0

    q = res["quality"]
    assert q["missing_greeks"] == 0
    assert q["missing_delta"] == 0
    assert q["missing_iv"] == 1
