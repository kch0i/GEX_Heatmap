"""Validate synthetic snapshots against the shared calendar and calculation core."""

import pytest

from gex_heatmap.core import compute
from gex_heatmap.market_calendar import expiry_close_utc, sessions_between
from gex_heatmap.params import snapshot_params
from gex_heatmap.sample import AS_OF_UTC, SAMPLES
from gex_heatmap.synthetic import MISSING_GREEKS_RATE, STALE_QUOTE_RATE, make_snapshot


@pytest.mark.parametrize(("symbol", "spot", "seed"), SAMPLES)
def test_synthetic_snapshot(symbol, spot, seed):
    snapshot = make_snapshot(symbol, spot, AS_OF_UTC, seed)
    assert snapshot == make_snapshot(symbol, spot, AS_OF_UTC, seed)
    assert snapshot["schema"] == "chain_snapshot_v1"
    assert snapshot["params"] == snapshot_params(symbol)
    assert snapshot["data_source"] == "synthetic"

    closes = snapshot["expiry_close_utc"]
    assert list(closes)[:8] == sessions_between("2026-11-24", "2026-12-10")[:8]
    assert list(closes)[8:] == ["2026-12-18", "2027-01-15"]
    assert closes == {expiry: expiry_close_utc(expiry) for expiry in closes}
    assert closes["2026-11-27"] == "2026-11-27T18:00:00Z"
    assert {row["expiry"] for row in snapshot["contracts"]} == set(closes)
    assert {row["multiplier"] for row in snapshot["contracts"]} == {100}

    result = compute(snapshot)
    assert result["data_source"] == "synthetic"
    assert result["schema"] == "gex_result_v1"
    assert len(result["expirations"]) == 10
    quality = result["quality"]
    count = quality["contracts_total"]
    assert quality["missing_greeks"] / count == pytest.approx(MISSING_GREEKS_RATE, abs=0.012)
    assert quality["stale_quotes"] / count == pytest.approx(STALE_QUOTE_RATE, abs=0.009)


def test_monthly_expiry_moves_back_from_good_friday():
    symbol, spot, seed = SAMPLES[0]
    snapshot = make_snapshot(symbol, spot, "2025-03-21T18:00:00Z", seed)
    assert list(snapshot["expiry_close_utc"])[-2:] == ["2025-04-17", "2025-05-16"]
