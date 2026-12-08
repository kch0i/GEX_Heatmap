"""Unit and security tests for the OpenD quote fetcher (synthetic data only)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
from typing import Any
from unittest.mock import Mock

import pandas as pd
import pytest

from gex_heatmap.core import compute
from gex_heatmap.fetch import FetchError, fetch_snapshot, open_quote_client
from gex_heatmap.fetch.__main__ import main as cli_main, validate_output_path

RET_OK = 0
RET_ERROR = -1


class FakeQuoteClient:
    """In-memory fake matching the 3 quote-only methods used by fetch_snapshot."""

    def __init__(
        self,
        *,
        spot_df: pd.DataFrame | None = None,
        exp_df: pd.DataFrame | None = None,
        chains: dict[str, pd.DataFrame] | None = None,
        snapshots: dict[str, dict[str, Any]] | None = None,
        fail_on: str | None = None,
    ) -> None:
        self.spot_df = spot_df
        self.exp_df = exp_df
        self.chains = chains or {}
        self.snapshots = snapshots or {}
        self.fail_on = fail_on
        self.snapshot_batches: list[list[str]] = []
        self.chain_calls: list[tuple[str, str | None, str | None]] = []

    def get_option_expiration_date(self, code: str):
        if self.fail_on == "expirations":
            return RET_ERROR, "simulated expiration error"
        return RET_OK, self.exp_df

    def get_option_chain(self, code: str, *, start: str | None = None, end: str | None = None):
        self.chain_calls.append((code, start, end))
        if self.fail_on == "chain":
            return RET_ERROR, "simulated chain error"
        parts = [
            df
            for exp, df in sorted(self.chains.items())
            if (start is None or exp >= start) and (end is None or exp <= end)
        ]
        if not parts:
            return RET_OK, pd.DataFrame(columns=["code", "strike_time", "option_type", "strike_price"])
        return RET_OK, pd.concat(parts, ignore_index=True)

    def get_market_snapshot(self, code_list: list[str]):
        if len(code_list) == 1 and code_list[0] not in self.snapshots:
            if self.fail_on == "underlying":
                return RET_ERROR, "simulated underlying error"
            return RET_OK, self.spot_df
        self.snapshot_batches.append(list(code_list))
        if self.fail_on == "option_snapshot":
            return RET_ERROR, "simulated snapshot error"
        rows = [self.snapshots[c] for c in code_list if c in self.snapshots]
        return RET_OK, pd.DataFrame(rows)


def _make_clock(*timestamps: datetime):
    it = iter(timestamps)
    return lambda: next(it)


def _basic_fake_client() -> FakeQuoteClient:
    spot_df = pd.DataFrame(
        [{"code": "US.SPY", "last_price": 500.0, "update_time": "2026-12-04 16:00:00"}]
    )
    exp_df = pd.DataFrame(
        [{"strike_time": "2026-12-11"}, {"strike_time": "2026-12-07"}]
    )
    chains = {
        "2026-12-07": pd.DataFrame(
            [
                {
                    "code": "US.SPY261207C500000",
                    "strike_time": "2026-12-07",
                    "option_type": "CALL",
                    "strike_price": 500.0,
                },
                {
                    "code": "US.SPY261207P500000",
                    "strike_time": "2026-12-07",
                    "option_type": "PUT",
                    "strike_price": 500.0,
                },
            ]
        ),
        "2026-12-11": pd.DataFrame(
            [
                {
                    "code": "US.SPY261211C505000",
                    "strike_time": "2026-12-11",
                    "option_type": "CALL",
                    "strike_price": 505.0,
                },
            ]
        ),
    }
    snapshots = {
        "US.SPY261207C500000": {
            "code": "US.SPY261207C500000",
            "option_type": "CALL",
            "option_strike_price": 500.0,
            "option_open_interest": 1200,
            "option_contract_multiplier": 100,
            "option_gamma": 0.04,
            "option_delta": 0.52,
            "option_implied_volatility": 18.5,
            "update_time": "2026-12-04 15:59:30",
        },
        "US.SPY261207P500000": {
            "code": "US.SPY261207P500000",
            "option_type": "PUT",
            "option_strike_price": 500.0,
            "option_open_interest": 900,
            "option_contract_multiplier": 100,
            "option_gamma": 0.04,
            "option_delta": -0.48,
            "option_implied_volatility": 19.0,
            "update_time": "2026-12-04 15:59:30.500",
        },
        "US.SPY261211C505000": {
            "code": "US.SPY261211C505000",
            "option_type": "CALL",
            "option_strike_price": 505.0,
            "option_open_interest": 600,
            "option_contract_multiplier": 100,
            "option_gamma": 0.025,
            "option_delta": 0.35,
            "option_implied_volatility": 17.2,
            "update_time": "2026-12-04 15:58:00",
        },
    }
    return FakeQuoteClient(spot_df=spot_df, exp_df=exp_df, chains=chains, snapshots=snapshots)


def test_fetch_snapshot_normal_flow_and_compute_integration():
    client = _basic_fake_client()
    sleeps: list[float] = []
    t0 = datetime(2026, 12, 4, 21, 10, 0, tzinfo=timezone.utc)
    t1 = datetime(2026, 12, 4, 21, 10, 5, tzinfo=timezone.utc)

    snap = fetch_snapshot(
        client,
        "US.SPY",
        clock=_make_clock(t0, t1),
        sleep=sleeps.append,
    )

    assert snap["schema"] == "chain_snapshot_v1"
    assert snap["symbol"] == "US.SPY"
    assert snap["data_source"] == "futu_opend"
    assert snap["quote_delay"] == "unknown"
    assert snap["spot"] == 500.0
    assert snap["spot_time_utc"] == "2026-12-04T21:00:00Z"
    assert snap["fetch_started_utc"] == "2026-12-04T21:10:00Z"
    assert snap["fetch_finished_utc"] == "2026-12-04T21:10:05Z"
    assert snap["as_of_utc"] == "2026-12-04T21:10:05Z"
    assert snap["expiry_close_utc"] == {
        "2026-12-07": "2026-12-07T21:00:00Z",
        "2026-12-11": "2026-12-11T21:00:00Z",
    }
    assert snap["params"]["q"] == 0.012
    assert len(snap["contracts"]) == 3
    assert client.chain_calls == [("US.SPY", "2026-12-07", "2026-12-11")]
    assert sleeps == []  # single chain window & single snapshot batch -> no sleep

    # Verify IV stays in percentage (not divided by 100) and timestamps converted to UTC
    by_code = {c["code"]: c for c in snap["contracts"]}
    assert by_code["US.SPY261207C500000"]["iv_pct"] == 18.5
    assert by_code["US.SPY261207C500000"]["quote_time_utc"] == "2026-12-04T20:59:30Z"
    assert by_code["US.SPY261207P500000"]["quote_time_utc"] == "2026-12-04T20:59:30.5Z"

    # Calculation core must accept the produced snapshot directly
    result = compute(snap)
    assert result["schema"] == "gex_result_v1"
    assert result["data_source"] == "futu_opend"
    assert result["quality"]["contracts_total"] == 3
    assert len(result["expirations"]) == 2


def test_batching_401_contracts_sleeps_once():
    n_contracts = 401
    codes = [f"US.SPY261207C{400000 + i * 1000}" for i in range(n_contracts)]
    spot_df = pd.DataFrame(
        [{"code": "US.SPY", "last_price": 500.0, "update_time": "2026-12-04 16:00:00"}]
    )
    exp_df = pd.DataFrame([{"strike_time": "2026-12-07"}])
    chain_df = pd.DataFrame([{"code": c, "strike_time": "2026-12-07"} for c in codes])
    snapshots = {
        c: {
            "code": c,
            "option_type": "CALL",
            "option_strike_price": 400.0 + i,
            "option_open_interest": 10,
            "option_contract_multiplier": 100,
            "option_gamma": 0.01,
            "option_delta": 0.5,
            "option_implied_volatility": 20.0,
            "update_time": "2026-12-04 16:00:00",
        }
        for i, c in enumerate(codes)
    }
    client = FakeQuoteClient(
        spot_df=spot_df,
        exp_df=exp_df,
        chains={"2026-12-07": chain_df},
        snapshots=snapshots,
    )
    sleeps: list[float] = []
    t0 = datetime(2026, 12, 4, 21, 0, 0, tzinfo=timezone.utc)
    t1 = datetime(2026, 12, 4, 21, 0, 2, tzinfo=timezone.utc)

    snap = fetch_snapshot(
        client,
        "US.SPY",
        clock=_make_clock(t0, t1),
        sleep=sleeps.append,
        batch_size=400,
        batch_interval=0.6,
    )

    assert len(snap["contracts"]) == 401
    assert [len(b) for b in client.snapshot_batches] == [400, 1]
    assert sleeps == [0.6]


def test_missing_values_become_null_and_zeros_are_preserved():
    spot_df = pd.DataFrame(
        [{"code": "US.SPY", "last_price": 500.0, "update_time": "2026-12-04 16:00:00"}]
    )
    exp_df = pd.DataFrame([{"strike_time": "2026-12-07"}])
    chain_df = pd.DataFrame(
        [
            {"code": "US.SPY261207C500000", "strike_time": "2026-12-07"},
            {"code": "US.SPY261207P500000", "strike_time": "2026-12-07"},
        ]
    )
    # First contract has N/A, NaN, empty string, and missing column; second has explicit zeros
    snapshots = {
        "US.SPY261207C500000": {
            "code": "US.SPY261207C500000",
            "option_type": "CALL",
            "option_strike_price": 500.0,
            "option_open_interest": "N/A",
            "option_contract_multiplier": math.nan,
            "option_gamma": "",
            "option_delta": None,
            # option_implied_volatility intentionally omitted
            "update_time": "N/A",
        },
        "US.SPY261207P500000": {
            "code": "US.SPY261207P500000",
            "option_type": "PUT",
            "option_strike_price": 500.0,
            "option_open_interest": 0,
            "option_contract_multiplier": 100,
            "option_gamma": 0.0,
            "option_delta": 0.0,
            "option_implied_volatility": 0.0,
            "update_time": "2026-12-04 16:00:00",
        },
    }
    client = FakeQuoteClient(
        spot_df=spot_df,
        exp_df=exp_df,
        chains={"2026-12-07": chain_df},
        snapshots=snapshots,
    )
    t = datetime(2026, 12, 4, 21, 0, 0, tzinfo=timezone.utc)
    snap = fetch_snapshot(client, "US.SPY", clock=_make_clock(t, t), sleep=lambda _: None)

    by_code = {c["code"]: c for c in snap["contracts"]}
    missing_c = by_code["US.SPY261207C500000"]
    assert missing_c["oi"] is None
    assert missing_c["multiplier"] is None
    assert missing_c["gamma"] is None
    assert missing_c["delta"] is None
    assert missing_c["iv_pct"] is None
    assert missing_c["quote_time_utc"] is None

    zero_c = by_code["US.SPY261207P500000"]
    assert zero_c["oi"] == 0 and zero_c["oi"] is not None
    assert zero_c["gamma"] == 0.0
    assert zero_c["delta"] == 0.0
    assert zero_c["iv_pct"] == 0.0


def test_dst_and_milliseconds_timestamp_conversion():
    # Summer (EDT = UTC-4): 2026-07-15 16:00:00 -> 2026-07-15T20:00:00Z
    # Winter (EST = UTC-5): 2026-12-04 16:00:00.125 -> 2026-12-04T21:00:00.125Z
    spot_df = pd.DataFrame(
        [{"code": "US.SPY", "last_price": 500.0, "update_time": "2026-07-15 16:00:00"}]
    )
    exp_df = pd.DataFrame([{"strike_time": "2026-07-17"}])
    chain_df = pd.DataFrame(
        [
            {"code": "US.SPY260717C500000", "strike_time": "2026-07-17"},
            {"code": "US.SPY260717P500000", "strike_time": "2026-07-17"},
        ]
    )
    snapshots = {
        "US.SPY260717C500000": {
            "code": "US.SPY260717C500000",
            "option_type": "CALL",
            "option_strike_price": 500.0,
            "option_open_interest": 100,
            "option_contract_multiplier": 100,
            "option_gamma": 0.03,
            "option_delta": 0.5,
            "option_implied_volatility": 15.0,
            "update_time": "2026-07-15 15:30:00.125",
        },
        "US.SPY260717P500000": {
            "code": "US.SPY260717P500000",
            "option_type": "PUT",
            "option_strike_price": 500.0,
            "option_open_interest": 100,
            "option_contract_multiplier": 100,
            "option_gamma": 0.03,
            "option_delta": -0.5,
            "option_implied_volatility": 15.0,
            "update_time": "2026-12-04 15:30:00",
        },
    }
    client = FakeQuoteClient(
        spot_df=spot_df,
        exp_df=exp_df,
        chains={"2026-07-17": chain_df},
        snapshots=snapshots,
    )
    t = datetime(2026, 7, 15, 20, 5, 0, tzinfo=timezone.utc)
    snap = fetch_snapshot(client, "US.SPY", clock=_make_clock(t, t), sleep=lambda _: None)

    assert snap["spot_time_utc"] == "2026-07-15T20:00:00Z"
    assert snap["expiry_close_utc"]["2026-07-17"] == "2026-07-17T20:00:00Z"
    by_code = {c["code"]: c for c in snap["contracts"]}
    assert by_code["US.SPY260717C500000"]["quote_time_utc"] == "2026-07-15T19:30:00.125Z"
    assert by_code["US.SPY260717P500000"]["quote_time_utc"] == "2026-12-04T20:30:00Z"


@pytest.mark.parametrize("fail_on", ["underlying", "expirations", "chain", "option_snapshot"])
def test_nonzero_ret_raises_fetch_error(fail_on: str):
    client = _basic_fake_client()
    client.fail_on = fail_on
    t = datetime(2026, 12, 4, 21, 0, 0, tzinfo=timezone.utc)

    with pytest.raises(FetchError, match="US.SPY"):
        fetch_snapshot(client, "US.SPY", clock=_make_clock(t, t), sleep=lambda _: None)


def test_max_expiries_limits_sorted_expirations():
    client = _basic_fake_client()
    t = datetime(2026, 12, 4, 21, 0, 0, tzinfo=timezone.utc)

    snap = fetch_snapshot(
        client,
        "US.SPY",
        max_expiries=1,
        clock=_make_clock(t, t),
        sleep=lambda _: None,
    )

    assert list(snap["expiry_close_utc"].keys()) == ["2026-12-07"]
    assert client.chain_calls == [("US.SPY", "2026-12-07", "2026-12-07")]
    assert len(snap["contracts"]) == 2


@pytest.mark.parametrize("bad_host", ["0.0.0.0", "192.168.1.5", "10.0.0.1", "example.com", ""])
def test_open_quote_client_rejects_non_local_host(bad_host: str):
    with pytest.raises(ValueError, match="non-local"):
        open_quote_client(host=bad_host)


@pytest.mark.parametrize("timeout", [True, -1, math.nan, math.inf, "5", 10**400])
def test_open_quote_client_rejects_invalid_timeout(monkeypatch, timeout):
    monkeypatch.setitem(sys.modules, "futu", None)
    with pytest.raises(ValueError, match="connect_timeout"):
        open_quote_client(connect_timeout=timeout)


@pytest.mark.parametrize("connection_id", [0, 1])
def test_open_quote_client_bounded_connection(monkeypatch, connection_id):
    sdk = Mock()
    client = sdk.OpenQuoteContext.return_value
    client.get_sync_conn_id.return_value = connection_id
    monkeypatch.setitem(sys.modules, "futu", sdk)
    if connection_id:
        assert open_quote_client(connect_timeout=0) is client
        client.close.assert_not_called()
    else:
        with pytest.raises(TimeoutError, match="timed out"):
            open_quote_client(connect_timeout=0)
        client.close.assert_called_once_with()
    sdk.OpenQuoteContext.assert_called_once_with(host="127.0.0.1", port=11111, is_async_connect=True)
    client.set_sync_query_connect_timeout.assert_called_once_with(0)


def test_cli_rejects_output_inside_repo():
    repo_root = Path(__file__).resolve().parents[1]
    inside_path = repo_root / "snapshot_should_fail.json"

    with pytest.raises(ValueError, match="git repository"):
        validate_output_path(inside_path)

    exit_code = cli_main(["--symbol", "US.SPY", "--out", str(inside_path)])
    assert exit_code != 0
    assert not inside_path.exists()


def test_cli_allows_output_outside_repo(tmp_path: Path, monkeypatch):
    out_file = tmp_path / "spy_result.json"
    fake_client = _basic_fake_client()
    monkeypatch.setattr("gex_heatmap.fetch.__main__.open_quote_client", lambda host, port: fake_client)

    exit_code = cli_main(["--symbol", "US.SPY", "--out", str(out_file), "--compute"])
    assert exit_code == 0
    payload = json.loads(out_file.read_text(encoding="utf-8"))
    assert payload["schema"] == "gex_result_v1"
    assert payload["symbol"] == "US.SPY"


def test_missing_snapshot_row_falls_back_to_chain_and_computes():
    client = _basic_fake_client()
    # Remove one contract from snapshot response while keeping it in the option chain
    del client.snapshots["US.SPY261207P500000"]

    t = datetime(2026, 12, 4, 21, 10, 0, tzinfo=timezone.utc)
    snap = fetch_snapshot(client, "US.SPY", clock=_make_clock(t, t), sleep=lambda _: None)

    by_code = {c["code"]: c for c in snap["contracts"]}
    missing_row = by_code["US.SPY261207P500000"]
    assert missing_row["type"] == "PUT"
    assert missing_row["strike"] == 500.0
    assert missing_row["expiry"] == "2026-12-07"
    assert missing_row["oi"] is None
    assert missing_row["multiplier"] is None
    assert missing_row["gamma"] is None
    assert missing_row["delta"] is None
    assert missing_row["iv_pct"] is None
    assert missing_row["quote_time_utc"] is None

    # Core compute must succeed instead of raising ValueError on missing type
    result = compute(snap)
    assert result["schema"] == "gex_result_v1"
    assert result["quality"]["contracts_total"] == 3
    assert result["quality"]["missing_oi"] == 1


def test_snapshot_type_and_strike_take_precedence_over_chain():
    client = _basic_fake_client()
    # Introduce a deliberate mismatch between chain metadata and snapshot values
    client.chains["2026-12-07"].loc[0, "option_type"] = "PUT"
    client.chains["2026-12-07"].loc[0, "strike_price"] = 499.0

    t = datetime(2026, 12, 4, 21, 10, 0, tzinfo=timezone.utc)
    snap = fetch_snapshot(client, "US.SPY", clock=_make_clock(t, t), sleep=lambda _: None)

    by_code = {c["code"]: c for c in snap["contracts"]}
    c = by_code["US.SPY261207C500000"]
    assert c["type"] == "CALL"
    assert c["strike"] == 500.0


def test_chain_window_splitting_and_rate_limit_sleep():
    spot_df = pd.DataFrame(
        [{"code": "US.SPY", "last_price": 500.0, "update_time": "2026-12-04 16:00:00"}]
    )
    # 4 expiries spanning > 29 days -> 2 windows: [12-07..12-18] and [01-15..01-22]
    exp_df = pd.DataFrame(
        [
            {"strike_time": "2026-12-07"},
            {"strike_time": "2026-12-18"},
            {"strike_time": "2027-01-15"},
            {"strike_time": "2027-01-22"},
        ]
    )
    chains = {}
    snapshots = {}
    for exp in ("2026-12-07", "2026-12-18", "2027-01-15", "2027-01-22"):
        code = f"US.SPY{exp.replace('-', '')[2:]}C500000"
        chains[exp] = pd.DataFrame(
            [{"code": code, "strike_time": exp, "option_type": "CALL", "strike_price": 500.0}]
        )
        snapshots[code] = {
            "code": code,
            "option_type": "CALL",
            "option_strike_price": 500.0,
            "option_open_interest": 100,
            "option_contract_multiplier": 100,
            "option_gamma": 0.02,
            "option_delta": 0.5,
            "option_implied_volatility": 18.0,
            "update_time": "2026-12-04 16:00:00",
        }

    client = FakeQuoteClient(spot_df=spot_df, exp_df=exp_df, chains=chains, snapshots=snapshots)
    sleeps: list[float] = []
    t = datetime(2026, 12, 4, 21, 0, 0, tzinfo=timezone.utc)

    snap = fetch_snapshot(
        client,
        "US.SPY",
        clock=_make_clock(t, t),
        sleep=sleeps.append,
        chain_interval=3.1,
    )

    assert client.chain_calls == [
        ("US.SPY", "2026-12-07", "2026-12-18"),
        ("US.SPY", "2027-01-15", "2027-01-22"),
    ]
    assert sleeps == [3.1]
    assert len(snap["contracts"]) == 4
