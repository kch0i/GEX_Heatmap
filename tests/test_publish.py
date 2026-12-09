from datetime import datetime
from functools import partial
import gzip
import json
import logging
from stat import S_IMODE
from unittest.mock import Mock

import pytest

from gex_heatmap import _storage, publish
from test_fetch_opend import _basic_fake_client


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def job(tmp_path, monkeypatch):
    config = tmp_path / "config.json"
    config.write_text('{}', encoding="utf-8")
    out = tmp_path / "out"
    history = tmp_path / "history"
    argv = ["--config", str(config), "--out", str(out)]
    now = datetime.fromisoformat("2026-12-07T15:05:00Z")
    monkeypatch.setattr(publish, "_utc_now", lambda: now)

    client = _basic_fake_client()
    client.close = Mock()
    connect = Mock(return_value=client)
    monkeypatch.setattr(publish, "open_quote_client", connect)
    monkeypatch.setattr(publish, "fetch_snapshot", partial(publish.fetch_snapshot, clock=lambda: now))
    return config, out, history, argv, client, connect


def test_partial_failure_preserves_result_and_counts_failures(job, monkeypatch, capsys):
    _, out, _, argv, client, connect = job
    assert publish.main(argv) == 0
    connect.assert_called_once_with(host="127.0.0.1", port=11111, connect_timeout=5)
    client.close.assert_called_once_with()
    index = read_json(out / "index.json")
    assert index == [
        {"symbol": symbol, "file": f"{symbol}.json", "coverage_warn": 0.95}
        for symbol in ("US.SPY", "US.QQQ")
    ]
    assert read_json(out / "US.QQQ.json")["schema"] == "gex_result_v1"
    for name in ("US.SPY.json", "US.QQQ.json", "index.json", "health.json"):
        assert S_IMODE((out / name).stat().st_mode) == 0o644
    old = (out / "US.SPY.json").read_bytes()
    old_health = read_json(out / "health.json")
    get_snapshot = client.get_market_snapshot

    def fetch(codes):
        if codes == ["US.SPY"]:
            raise RuntimeError("private upstream details")
        return get_snapshot(codes)

    with monkeypatch.context() as patch:
        patch.setattr(client, "get_market_snapshot", fetch)
        for expected in (1, 2):
            assert publish.main(argv) == 0
            health = read_json(out / "health.json")
            assert health["opend_reachable"] is True
            assert health["symbols"]["US.SPY"] == {
                "session": "regular", "fetching": True, "spot_source": "last_price",
                "session_table_version": publish.SESSION_TABLE_VERSION,
                "last_success_utc": old_health["symbols"]["US.SPY"]["last_success_utc"],
                "consecutive_failures": expected,
                "last_error": "RuntimeError: US.SPY: Could not fetch snapshot",
            }
            assert health["symbols"]["US.QQQ"]["consecutive_failures"] == 0
            assert (out / "US.SPY.json").read_bytes() == old
            assert read_json(out / "index.json") == index

    assert publish.main(argv) == 0
    assert read_json(out / "health.json")["symbols"]["US.SPY"]["consecutive_failures"] == 0
    assert "private upstream details" not in capsys.readouterr().err
    assert connect.call_count == client.close.call_count == 4


def test_closed_round_only_updates_health_and_force_publishes(job, monkeypatch):
    _, out, history, argv, _, connect = job
    monkeypatch.setattr(publish, "_utc_now", lambda: datetime.fromisoformat("2026-12-07T21:20:00Z"))
    argv += ["--history", str(history)]
    assert publish.main(argv) == 0
    assert set(path.name for path in out.iterdir()) == {"health.json"}
    assert not history.exists()
    health = read_json(out / "health.json")
    assert health["market_open"] is False
    assert health["opend_reachable"] is None
    assert health["history_error"] is None
    connect.assert_not_called()

    assert publish.main([*argv, "--force"]) == 0
    assert read_json(out / "health.json")["market_open"] is False
    assert (out / "US.SPY.json").is_file()


def test_unreachable_opend_records_failure_and_empty_index(job, monkeypatch):
    _, out, _, argv, _, connect = job
    loggers = [logging.getLogger(name) for name in ("FTConsoleLog", "FTFileLog")]
    for logger in loggers:
        monkeypatch.setattr(logger, "disabled", False)

    def offline(**_):
        assert all(logger.disabled for logger in loggers)
        raise TimeoutError("untrusted upstream details")

    connect.side_effect = offline
    assert publish.main(argv) == 1
    health = read_json(out / "health.json")
    assert health["opend_reachable"] is False
    assert health["last_error"] == "TimeoutError: Could not connect to local OpenD"
    assert health["symbols"]["US.SPY"]["consecutive_failures"] == 1
    assert read_json(out / "index.json") == []


@pytest.mark.parametrize("stage", ["write", "fsync"])
def test_atomic_write_failure_leaves_old_result_and_cleans_temp(tmp_path, monkeypatch, stage):
    out = tmp_path / "result.json"
    _storage.write_json(out, {"previous": True})

    open_temp = _storage.tempfile.NamedTemporaryFile

    def interrupted_open(*args, **kwargs):
        stream = open_temp(*args, **kwargs)
        original_write = stream.write

        def interrupted_write(data):
            original_write(data[:4])
            assert read_json(out) == {"previous": True}
            raise OSError("simulated partial write")

        monkeypatch.setattr(stream, "write", interrupted_write)
        return stream

    if stage == "write":
        monkeypatch.setattr(_storage.tempfile, "NamedTemporaryFile", interrupted_open)
    else:
        monkeypatch.setattr(_storage.os, "fsync", Mock(side_effect=OSError("simulated fsync failure")))
    with pytest.raises(OSError):
        _storage.write_json(out, {"previous": False})
    assert read_json(out) == {"previous": True}
    assert list(tmp_path.iterdir()) == [out]


@pytest.mark.parametrize("minute, free, writes, paused", [
    (5, 2_000_000_000, True, False),
    (6, 2_000_000_000, False, False),
    (5, 1_999_999_999, False, True),
])
def test_history_cadence_retention_and_low_disk(job, monkeypatch, minute, free, writes, paused):
    config, out, history, argv, _, _ = job
    config.write_text("{}", encoding="utf-8")
    old = history / "2026-11-06"
    edge = history / "2026-11-07"
    unrelated = history / "2026-11-6"
    for folder in (old, edge, unrelated):
        folder.mkdir(parents=True)
    monkeypatch.setattr(publish.shutil, "disk_usage", lambda _: Mock(free=free))
    monkeypatch.setattr(publish, "_utc_now", lambda: datetime.fromisoformat(f"2026-12-07T15:{minute:02d}:00Z"))
    assert publish.main([*argv, "--history", str(history)]) == 0
    assert not old.exists()
    assert edge.is_dir()
    assert unrelated.is_dir()
    archive = history / f"2026-12-07/US.SPY-15{minute:02d}.json.gz"
    assert archive.is_file() is writes
    if writes:
        assert json.loads(gzip.decompress(archive.read_bytes())) == read_json(out / "US.SPY.json")
        assert S_IMODE(archive.stat().st_mode) == 0o644
    health = read_json(out / "health.json")
    assert health["history_paused"] is paused
    assert health["history_error"] is None


@pytest.mark.parametrize("data", [
    "{",
    '{"unknown": 1}',
    '{"symbols": []}',
    '{"symbols": ["US.SPY", "US.SPY"]}',
    '{"symbols": ["US.OTHER/.."]}',
    '{"max_expiries": true}',
    '{"history_every_minutes": 0}',
    '{"history_every_minutes": 61}',
    '{"history_retention_days": -1}',
    '{"history_min_free_gb": NaN}',
])
def test_invalid_config_reports_error(job, data):
    config, out, _, argv, _, connect = job
    config.write_text(data, encoding="utf-8")
    assert publish.main(argv) == 2
    assert read_json(out / "health.json")["last_error"]
    connect.assert_not_called()


@pytest.mark.parametrize("option", ["--out", "--history"])
def test_refuses_paths_inside_git(job, tmp_path, option):
    _, _, _, argv, _, connect = job
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    path = repo / "subdir" / "data"
    assert publish.main([*argv, option, str(path)]) == 2
    assert not path.exists()
    connect.assert_not_called()
