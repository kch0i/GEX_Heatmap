"""Check the primary core against the committed T01 vectors and fixtures."""

import pytest

from conftest import close, fixture_names, load_expected, load_fixture
from gex_heatmap.core import compute
from gex_heatmap.core._black_scholes import gamma, greeks


def test_black_scholes_vectors(greeks_vectors):
    for row in greeks_vectors["records"]:
        sign = 1 if row["type"] == "CALL" else -1
        inputs = [row[key] for key in ("S", "K", "T", "r", "q", "sigma")]
        actual = greeks(sign, *inputs)
        for field, tolerance in greeks_vectors["tolerance"].items():
            assert close(getattr(actual, field), row[field], tolerance["rel"], tolerance["abs"]), (
                field, row, getattr(actual, field)
            )
        tolerance = greeks_vectors["tolerance"]["gamma"]
        assert close(gamma(*inputs), row["gamma"], tolerance["rel"], tolerance["abs"]), row


def test_arithmetic_vectors(gex_arith_vectors):
    snapshot = load_fixture("no_flip")
    template = snapshot["contracts"][0]
    tolerance = gex_arith_vectors["tolerance"]
    for row in gex_arith_vectors["records"]:
        snapshot["spot"] = row["spot"]
        snapshot["contracts"] = [{
            **template,
            **{field: row[field] for field in ("type", "gamma", "delta", "oi", "multiplier")},
            "iv_pct": None,
        }]
        aggregate = compute(snapshot)["aggregate"]
        strike, = aggregate["strikes"]
        for field in ("gex", "dex"):
            assert close(strike[field], row[field], tolerance["rel"], tolerance["abs"]), (field, row)
        if row["oi"] == 0:
            assert aggregate["regime"] == "neutral"


def assert_expected(actual, expected, tolerance, zero_gamma_abs, path=()):
    if isinstance(expected, dict):
        for key, value in expected.items():
            assert_expected(actual[key], value, tolerance, zero_gamma_abs, (*path, key))
    elif isinstance(expected, list):
        assert len(actual) == len(expected), path
        for index, (got, want) in enumerate(zip(actual, expected)):
            assert_expected(got, want, tolerance, zero_gamma_abs, (*path, index))
    elif isinstance(expected, float):
        field = next(key for key in reversed(path) if isinstance(key, str))
        if field.startswith(("gex", "dex")):
            rel, abs_ = tolerance["money_rel"], tolerance["money_abs"]
        elif field.startswith(("vex", "cex")):
            rel, abs_ = tolerance["vex_cex_rel"], tolerance["vex_cex_abs"]
        elif field == "zero_gamma":
            rel, abs_ = 0, zero_gamma_abs
        elif path[0] == "quality":
            rel, abs_ = 0, tolerance["ratio_abs"]
        else:
            rel, abs_ = 0, tolerance["price_abs"]
        assert close(actual, expected, rel, abs_), (path, actual, expected)
    else:
        assert actual == expected, (path, actual, expected)


@pytest.mark.parametrize("name", fixture_names())
def test_chain_snapshot(name):
    snapshot = load_fixture(name)
    expected = load_expected(name)
    if "error" in expected:
        assert expected["error"] == "ValueError"
        with pytest.raises(ValueError, match="spot"):
            compute(snapshot)
        return

    result = compute(snapshot)
    assert result["schema"] == "gex_result_v1"
    for field in ("symbol", "spot", "spot_time_utc", "fetch_started_utc", "fetch_finished_utc", "quote_delay"):
        assert result[field] == snapshot[field]
    assert result["computed_at_utc"] == snapshot["as_of_utc"]
    assert result["data_source"] == "futu_opend"
    zero_gamma_abs = 0.01 * snapshot["spot"] * snapshot["params"]["sweep_step"]
    for field in ("expirations", "aggregate", "quality"):
        assert_expected(result[field], expected[field], expected["tolerance"], zero_gamma_abs, (field,))


@pytest.mark.parametrize("delta", [None, 0])
def test_delta_unavailable_without_iv(delta):
    snapshot = load_fixture("no_flip")
    contract = snapshot["contracts"][0]
    snapshot["contracts"] = [{**contract, "delta": delta, "iv_pct": None}]
    result = compute(snapshot)
    aggregate = result["aggregate"]
    assert aggregate["gex_total"] != 0
    assert aggregate["strikes"][0]["dex"] is None
    assert aggregate["dex_total"] is None
    assert result["quality"]["missing_delta"] == 1
    assert aggregate["zero_gamma"] is None
    assert aggregate["zero_gamma_edge_signs"] == [0, 0]


@pytest.mark.parametrize("delta", [None, 0])
def test_zero_oi_with_gamma_but_without_delta_or_iv(delta):
    snapshot = load_fixture("no_flip")
    contract = snapshot["contracts"][0]
    snapshot["contracts"] = [{**contract, "oi": 0, "delta": delta, "iv_pct": None}]
    result = compute(snapshot)
    for view in (result["expirations"][0], result["aggregate"]):
        assert view["strikes"][0]["dex"] == 0
        assert view["dex_total"] == 0
    assert result["quality"]["missing_delta"] == 0
    assert result["quality"]["missing_iv"] == 1


def test_expiry_without_included_contracts():
    snapshot = load_fixture("aggregate_first_n")
    first_expiry = min(snapshot["expiry_close_utc"])
    for contract in snapshot["contracts"]:
        if contract["expiry"] == first_expiry:
            contract["oi"] = None
    expected = load_expected("aggregate_first_n")
    expected_expiries = [row["expiry"] for row in expected["expirations"]][1:]
    result = compute(snapshot)
    assert [row["expiry"] for row in result["expirations"]] == expected_expiries
    assert result["aggregate"]["expiries"] == expected_expiries[:snapshot["params"]["aggregate_first_n"]]


@pytest.mark.parametrize("spot", [0, -1, float("nan"), float("inf")])
def test_invalid_spot(spot):
    snapshot = load_fixture("no_flip")
    snapshot["spot"] = spot
    with pytest.raises(ValueError, match="spot"):
        compute(snapshot)
