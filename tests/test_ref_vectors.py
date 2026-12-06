"""Vector acceptance tests for the independent reference GEX core."""
from __future__ import annotations

from conftest import close
from gex_heatmap_ref import bs_charm, bs_delta, bs_gamma, bs_vanna, contract_dex, contract_gex


def test_gex_arith_vectors(gex_arith_vectors):
    tol = gex_arith_vectors["tolerance"]
    rel = tol["rel"]
    abs_ = tol["abs"]

    records = gex_arith_vectors["records"]
    assert len(records) > 0
    for idx, rec in enumerate(records):
        got_gex = contract_gex(
            rec["type"], rec["gamma"], rec["oi"], rec["multiplier"], rec["spot"]
        )
        got_dex = contract_dex(
            rec["type"], rec["delta"], rec["oi"], rec["multiplier"], rec["spot"]
        )
        assert close(got_gex, rec["gex"], rel=rel, abs_=abs_), (
            f"record {idx} gex: got {got_gex}, expected {rec['gex']}"
        )
        assert close(got_dex, rec["dex"], rel=rel, abs_=abs_), (
            f"record {idx} dex: got {got_dex}, expected {rec['dex']}"
        )


def test_greeks_bs_vectors(greeks_vectors):
    tols = greeks_vectors["tolerance"]
    records = greeks_vectors["records"]
    assert len(records) > 0

    for idx, rec in enumerate(records):
        opt_type = rec["type"]
        S = rec["S"]
        K = rec["K"]
        T = rec["T"]
        r = rec["r"]
        q = rec["q"]
        sigma = rec["sigma"]

        got_gamma = bs_gamma(S, K, T, r, q, sigma)
        got_delta = bs_delta(opt_type, S, K, T, r, q, sigma)
        got_vanna = bs_vanna(S, K, T, r, q, sigma)
        got_charm = bs_charm(opt_type, S, K, T, r, q, sigma)

        assert close(got_gamma, rec["gamma"], rel=tols["gamma"]["rel"], abs_=tols["gamma"]["abs"]), (
            f"record {idx} gamma: got {got_gamma}, expected {rec['gamma']} ({rec})"
        )
        assert close(got_delta, rec["delta"], rel=tols["delta"]["rel"], abs_=tols["delta"]["abs"]), (
            f"record {idx} delta: got {got_delta}, expected {rec['delta']} ({rec})"
        )
        assert close(got_vanna, rec["vanna"], rel=tols["vanna"]["rel"], abs_=tols["vanna"]["abs"]), (
            f"record {idx} vanna: got {got_vanna}, expected {rec['vanna']} ({rec})"
        )
        assert close(got_charm, rec["charm"], rel=tols["charm"]["rel"], abs_=tols["charm"]["abs"]), (
            f"record {idx} charm: got {got_charm}, expected {rec['charm']} ({rec})"
        )
