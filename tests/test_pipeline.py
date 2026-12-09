from datetime import datetime
import fcntl
import json
import os
import signal
from unittest.mock import Mock

import pytest

from gex_heatmap import _storage, publish
from gex_heatmap.fetch.opend import fetch_snapshot
from gex_heatmap.market_calendar import option_session
from test_fetch_opend import _basic_fake_client
from test_publish import job, read_json


@pytest.mark.parametrize(("symbol", "now", "session"), [
    ("SPX", "2026-12-07T01:15:00Z", "overnight"),
    ("XSP", "2026-12-07T14:24:59Z", "overnight"),
    ("VIX", "2026-12-07T14:25:00Z", "closed"),
    ("RUT", "2026-12-07T21:15:00Z", "extended"),
    ("RUT", "2026-12-07T22:00:00Z", "closed"),
    ("SPY", "2026-12-07T12:30:00Z", "premarket"),
    ("QQQ", "2026-12-07T21:14:59Z", "regular"),
    ("GLD", "2026-12-07T21:15:00Z", "closed"),
    ("NVDA", "2026-12-07T12:30:00Z", "premarket"),
    ("AAPL", "2026-12-07T21:00:00Z", "extended"),
    ("TSM", "2026-12-07T21:15:00Z", "closed"),
    ("DIA", "2026-12-07T12:30:00Z", "closed"),
    ("DIA", "2026-12-07T14:30:00Z", "regular"),
    ("DIA", "2026-12-07T21:00:00Z", "closed"),
    ("SPY", "2026-12-24T18:14:59Z", "regular"),
    ("SPY", "2026-12-24T18:15:00Z", "closed"),
    ("SPX", "2026-12-24T18:00:00Z", "closed"),
    ("AAPL", "2026-12-24T18:00:00Z", "closed"),
    ("SPX", "2026-12-25T01:15:00Z", "closed"),
    ("SPY", "2026-12-25T16:00:00Z", "closed"),
    ("SPX", "2026-03-08T23:59:59Z", "closed"),
    ("SPX", "2026-03-09T00:15:00Z", "overnight"),
    ("SPY", "2026-03-09T13:30:00Z", "regular"),
])
def test_option_sessions(symbol, now, session):
    assert option_session(f"US.{symbol}", datetime.fromisoformat(now)) == session


@pytest.mark.parametrize(("key", "values"), [
    ("symbols", ([], ["SPY"], ["US.SPY", "US.SPY"], ["US.X"] * 6)),
    ("max_expiries", (0, 21, True)),
    ("refresh_seconds", (14, 301, 15.5)),
    ("close_buffer_minutes", (-1, 16, False)),
    ("fetch_premarket", (1, "true")),
    ("fetch_overnight", (None, 0)),
    ("r", (float("inf"), True, "0.04")),
    ("q", ([], {"SPY": 0.01}, {"US.SPY": float("nan")})),
    ("aggregate_first_n", (-1, 1.5, True)),
    ("history_every_minutes", (0, 61, True)),
    ("history_retention_days", (0, 366, True)),
    ("history_min_free_gb", (0.49, 101, float("inf"), False)),
])
def test_invalid_config_bounds(key, values):
    for value in values:
        with pytest.raises(ValueError):
            _storage.validate_config({key: value})


def test_per_symbol_close_buffer_and_parameter_overrides(job, monkeypatch):
    config, out, _, argv, _, _ = job
    config.write_text(json.dumps({"symbols": ["US.SPY", "US.COST"], "q": {"US.COST": 0.01},
                                  "r": 0.05, "aggregate_first_n": 1}), encoding="utf-8")
    monkeypatch.setattr(publish, "_utc_now", lambda: datetime.fromisoformat("2026-12-07T21:15:00Z"))
    assert publish.main(argv) == 0
    states = read_json(out / "health.json")["symbols"]
    assert states["US.SPY"]["session"] == "closed"
    assert states["US.SPY"]["fetching"] is True
    assert states["US.COST"]["fetching"] is False
    assert states["US.COST"]["last_error"] is None
    result = read_json(out / "US.SPY.json")
    assert result["params"]["r"] == 0.05
    config.write_text('{"close_buffer_minutes": 0}', encoding="utf-8")
    assert publish.main(argv) == 0
    assert not read_json(out / "health.json")["symbols"]["US.SPY"]["fetching"]


@pytest.mark.parametrize(("symbol", "time", "key"), [
    ("US.AAPL", "2026-12-07T12:30:00Z", "fetch_premarket"),
    ("US.SPX", "2026-12-07T01:15:00Z", "fetch_overnight"),
])
def test_optional_sessions(job, monkeypatch, symbol, time, key):
    config, out, _, argv, _, connect = job
    monkeypatch.setattr(publish, "_utc_now", lambda: datetime.fromisoformat(time))
    settings = {"symbols": [symbol], "q": {symbol: 0.01}}
    config.write_text(json.dumps(settings), encoding="utf-8")
    assert publish.main(argv) == 0
    connect.assert_not_called()
    config.write_text(json.dumps(settings | {key: True}), encoding="utf-8")
    assert publish.main(argv) == 0
    assert read_json(out / "health.json")["symbols"][symbol]["fetching"]


@pytest.mark.parametrize(("session", "quotes", "expected"), [
    ("regular", {"after_price": 501}, ("last_price", 500)),
    ("extended", {"after_price": 501}, ("after_price", 501)),
    ("buffer", {"after_price": 501, "after_volume": 0}, ("last_price", 500)),
    ("overnight", {"after_price": 501, "overnight_price": 502}, ("after_price", 501)),
    ("premarket", {"pre_price": 503, "pre_volume": 10}, ("pre_price", 503)),
    ("premarket", {"pre_price": "N/A"}, ("last_price", 500)),
])
def test_snapshot_price_source(session, quotes, expected):
    client = _basic_fake_client()
    original = client.get_market_snapshot
    client.get_market_snapshot = lambda codes: (
        (0, [{"last_price": 500, **quotes}]) if codes == ["US.SPY"] else original(codes)
    )
    snapshot = fetch_snapshot(client, "US.SPY", session=session)
    assert (snapshot["spot_source"], snapshot["spot"]) == expected


def test_chain_cache_refreshes_by_age_date_and_config(monkeypatch):
    client = _basic_fake_client()
    client.get_option_chain = Mock(wraps=client.get_option_chain)
    client.get_market_snapshot = Mock(wraps=client.get_market_snapshot)
    cache = {}
    now = datetime.fromisoformat("2026-12-07T16:00:00Z")
    monotonic = Mock(return_value=0)
    monkeypatch.setattr(publish.time, "monotonic", monotonic)
    for day, expiry_limit, elapsed in ((7, 10, 0), (7, 10, 1), (7, 10, 3600), (8, 10, 3601), (8, 1, 3602)):
        monotonic.return_value = elapsed
        fetch_snapshot(client, "US.SPY", clock=lambda: now.replace(day=day),
                       chain_cache=cache, max_expiries=expiry_limit)
    assert client.get_option_chain.call_count == 4
    assert client.get_market_snapshot.call_count == 10


def test_budget_spans_rounds(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(publish.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(publish.time, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))
    budget = publish._RequestBudget()
    for _ in range(55):
        budget("get_market_snapshot")
    assert budget.interval(15) == 28
    budget.start_round()
    now[0] = 28
    for _ in range(6):
        budget("get_market_snapshot")
    assert now[0] == 30.1
    for _ in range(11):
        budget("get_option_chain")
    assert now[0] == 60.2


def test_loop_reloads_config_reuses_client_reconnects_and_drains_sigterm(job, monkeypatch):
    config, out, _, argv, first_client, connect = job
    config.write_text('{"symbols":["US.SPY"], "refresh_seconds":15}', encoding="utf-8")
    second_client = _basic_fake_client()
    second_client.close = Mock()
    connect.side_effect = [first_client, second_client]
    clock = [0.]
    monkeypatch.setattr(publish.time, "monotonic", lambda: clock[0])
    writes = []
    original = publish.write_json

    def write(path, data, **kwargs):
        if path.name == "US.SPY.json" and len(writes) == 3:
            os.kill(os.getpid(), signal.SIGTERM)
        original(path, data, **kwargs)
        if path.name == "health.json":
            writes.append(data)
            if len(writes) == 1:
                config.write_text('{"symbols":["US.SPY"], "refresh_seconds":20}', encoding="utf-8")

    event = Mock(wraps=publish.Event())
    waits = []

    def wait(seconds):
        waits.append(seconds)
        clock[0] += seconds

    event.wait.side_effect = wait
    first_spot = first_client.get_market_snapshot

    def fetch(codes):
        if codes == ["US.SPY"] and len(writes) == 1:
            clock[0] += 21
        if len(writes) == 2:
            raise ConnectionError("closed")
        return first_spot(codes)

    monkeypatch.setattr(first_client, "get_market_snapshot", fetch)
    monkeypatch.setattr(publish, "write_json", write)
    monkeypatch.setattr(publish, "Event", lambda: event)
    assert publish.main([*argv, "--loop"]) == 0
    assert [state["refresh_seconds"] for state in writes] == [15, 20, 20, 20]
    assert writes[1]["round_overrun"] and writes[1]["last_round_seconds"] == 21
    assert writes[2]["symbols"]["US.SPY"]["consecutive_failures"] == 1
    assert writes[2]["opend_reachable"] is False
    assert read_json(out / "health.json")["symbols"]["US.SPY"]["consecutive_failures"] == 0
    assert waits[:3] == [15, 0, 20]
    assert connect.call_count == 2
    first_client.close.assert_called_once()
    second_client.close.assert_called_once()


def test_round_does_not_overwrite_history_for_same_minute(job, monkeypatch):
    _, _, history, argv, _, _ = job
    monkeypatch.setattr(publish.shutil, "disk_usage", lambda _: Mock(free=10_000_000_000))
    argv += ["--history", str(history)]
    assert publish.main(argv) == 0
    archived = history / "2026-12-07" / "US.SPY-1505.json.gz"
    written = archived.stat().st_ino
    assert publish.main(argv) == 0
    assert archived.stat().st_ino == written


def test_publisher_excludes_another_writer_before_connecting(job):
    _, out, _, argv, _, connect = job
    out.mkdir()
    directory = os.open(out, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        assert publish.main(argv) == 1
        connect.assert_not_called()
    finally:
        os.close(directory)
