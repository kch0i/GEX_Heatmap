from datetime import datetime, timedelta
from http.client import HTTPResponse
import json
import socket
from stat import S_IMODE
from unittest.mock import Mock

import pytest

from gex_heatmap import _storage, server

ORIGIN = "https://gex.example.test"
HEADERS = {"Content-Type": "application/json", "X-GEX-Request": "1", "Origin": ORIGIN}
EDIT = _storage.DEFAULT_CONFIG | {"symbols": ["US.SPY"], "max_expiries": 3}


@pytest.fixture
def api(tmp_path):
    config = tmp_path / "config.json"
    config.write_text('{"history_every_minutes":15,"history_retention_days":7}\n', encoding="utf-8")
    with server.ApiServer(0, config, tmp_path, [ORIGIN, "http://127.0.0.1:8080"]) as instance:
        yield instance


def request(api, method, route, *, headers=None, body=b""):
    # Exercise HTTP parsing without bypassing the suite's network guard.
    headers = {"Host": "localhost", "Content-Length": str(len(body)), **(headers or {})}
    head = f"{method} {route} HTTP/1.1\r\n"
    head += "".join(f"{name}: {value}\r\n" for name, value in headers.items() if value is not None)
    reader, handler = socket.socketpair()
    with reader, handler:
        reader.sendall(head.encode("ascii") + b"\r\n" + body)
        reader.shutdown(socket.SHUT_WR)
        api.finish_request(handler, ("127.0.0.1", 0))
        with HTTPResponse(reader, method=method) as response:
            response.begin()
            payload = response.read()
            return response.status, response.headers, json.loads(payload) if payload else None


def test_loopback_config_and_health(api):
    assert api.socket.getsockname()[0] == "127.0.0.1"
    status, headers, body = request(api, "GET", "/api/config")
    assert status == 200
    assert headers["Cache-Control"] == "no-store"
    assert body["config"] == _storage.DEFAULT_CONFIG | {
        "symbols": ["US.SPY", "US.QQQ"], "max_expiries": 10, "history_every_minutes": 15,
        "history_retention_days": 7, "history_min_free_gb": 2,
    }
    assert body["errors"] == {}
    assert body["limits"] == _storage.CONFIG_SCHEMA
    assert body["limits"]["symbols"]["max_items"] == 5
    assert body["limits"]["max_expiries"] == {"type": "integer", "min": 1, "max": 20, "default": 10}
    expected_keys = {
        "symbols", "max_expiries", "refresh_seconds", "close_buffer_minutes",
        "fetch_premarket", "fetch_overnight", "r", "q", "aggregate_first_n",
        "history_every_minutes", "history_retention_days", "history_min_free_gb",
    }
    assert expected_keys == set(body["limits"])

    status, _, body = request(api, "GET", "/api/health")
    assert status == 200
    timestamp = datetime.fromisoformat(body.pop("server_time_utc"))
    assert timestamp.utcoffset() == timedelta(0)
    assert body == {"available": False}

    health = {
        "last_run_utc": "2026-12-08T20:00:00Z", "last_publish_utc": "2026-12-08T19:59:30Z",
        "market_open": False, "opend_reachable": None,
        "refresh_seconds": 15, "effective_refresh_seconds": 34, "last_round_seconds": 2.5,
        "symbols": {
            "US.SPY": {
                "last_success_utc": "2026-12-08T19:59:30Z", "consecutive_failures": 0,
                "session": "close_buffer", "fetching": True,
                "spot_source": "after_price", "session_table_version": "2026-12-09",
            }
        },
    }
    api.health_path.write_text(json.dumps(health), encoding="utf-8")
    status, _, body = request(api, "GET", "/api/health")
    assert status == 200
    assert {key: body[key] for key in health} == health


@pytest.mark.parametrize("origin", [ORIGIN, "http://127.0.0.1:8080", "http://[::1]:8080"])
def test_accepts_browser_origin(origin):
    assert server.parse_allowed_origin(origin) == origin


@pytest.mark.parametrize("origin", [
    ORIGIN + "/", ORIGIN + "/settings", ORIGIN + "?", ORIGIN + "#fragment",
    ORIGIN + ":65536", ORIGIN + ":443", "gex.example.test", "https://user@gex.example.test",
])
def test_startup_rejects_invalid_allowed_origin(origin, capsys):
    with pytest.raises(SystemExit) as failure:
        server.main(["--config", "config.json", "--data", ".", "--allowed-origin", origin])
    assert failure.value.code == 2
    assert "argument --allowed-origin:" in capsys.readouterr().err


@pytest.mark.parametrize("override", [
    {"X-GEX-Request": None}, {"X-GEX-Request": "0"}, {"Origin": None},
    {"Origin": ORIGIN + ".invalid"}, {"Content-Type": "text/plain"}, {"Content-Type": None},
    {"Origin": None, "Content-Type": "application/json; charset=utf-8"},
])
def test_config_requires_all_csrf_headers(api, override):
    before = api.config_path.read_bytes()
    status, _, _ = request(api, "PUT", "/api/config", headers=HEADERS | override, body=json.dumps(EDIT).encode())
    assert status == 403
    assert api.config_path.read_bytes() == before


@pytest.mark.parametrize(("method", "route"), [
    ("POST", "/api/config"), ("PATCH", "/api/config"), ("DELETE", "/api/config"),
    ("OPTIONS", "/api/config"), ("PUT", "/api/health"),
])
def test_other_write_methods_are_rejected(api, method, route):
    before = api.config_path.read_bytes()
    status, headers, _ = request(api, method, route, headers=HEADERS, body=json.dumps(EDIT).encode())
    assert status == 405
    assert method not in headers["Allow"].split(", ")
    assert api.config_path.read_bytes() == before


@pytest.mark.parametrize("body", [
    b"{",
    b"[]",
    b'{"symbols":["US.IWM"]}',
    json.dumps(EDIT | {"symbols": ["IWM"]}).encode(),
    json.dumps(EDIT | {"max_expiries": True}).encode(),
    json.dumps(EDIT | {"max_expiries": 0}).encode(),
    json.dumps(EDIT | {"unknown": 1}).encode(),
    json.dumps(EDIT | {"symbols": ["US.IWM"], "q": {}}).encode(),
])
def test_invalid_configuration_leaves_existing_file(api, body):
    before = api.config_path.read_bytes()
    status, _, response = request(api, "PUT", "/api/config", headers=HEADERS, body=body)
    assert status == 400
    assert response["error"]
    assert api.config_path.read_bytes() == before


def test_partial_put_returns_400_with_missing_keys_and_keeps_file(api):
    existing = _storage.DEFAULT_CONFIG | {"history_retention_days": 365, "refresh_seconds": 90}
    api.config_path.write_text(json.dumps(existing) + "\n", encoding="utf-8")
    before = api.config_path.read_bytes()

    partial = {"symbols": ["US.SPY"], "max_expiries": 3}
    status, _, response = request(api, "PUT", "/api/config", headers=HEADERS, body=json.dumps(partial).encode())
    assert status == 400
    for key in _storage.CONFIG_SCHEMA.keys() - partial.keys():
        assert key in response["error"]
    assert api.config_path.read_bytes() == before
    assert json.loads(api.config_path.read_text(encoding="utf-8"))["history_retention_days"] == 365


@pytest.mark.parametrize("original", [None, b"{", b"[]"])
def test_unreadable_configuration_is_never_replaced(api, original):
    path = api.config_path
    if original is None:
        path.unlink()
    else:
        path.write_bytes(original)

    status, _, _ = request(api, "GET", "/api/config")
    assert status == 500
    status, _, _ = request(api, "PUT", "/api/config", headers=HEADERS, body=json.dumps(EDIT).encode())
    assert status == 500
    if original is None:
        assert not path.exists()
    else:
        assert path.read_bytes() == original


def test_config_limit_and_atomic_save_updates_history(api, monkeypatch):
    path = api.config_path
    before = path.read_bytes()
    updated = EDIT | {"history_every_minutes": 1, "history_retention_days": 60, "history_min_free_gb": 3.5}
    payload = json.dumps(updated).encode()
    padded = payload.ljust(16_384)
    status, _, _ = request(api, "PUT", "/api/config", headers=HEADERS, body=padded + b" ")
    assert status == 413
    assert path.read_bytes() == before

    real_fsync = _storage.os.fsync
    real_replace = _storage.os.replace
    fsync = Mock(wraps=real_fsync)

    def read_raw(target):
        assert api.config_lock.locked()
        return _storage.read_config_raw(target)

    def replace(source, target):
        assert api.config_lock.locked()
        assert target == path
        assert source.parent == path.parent
        assert path.read_bytes() == before
        assert S_IMODE(source.stat().st_mode) == 0o644
        fsync.assert_called_once()
        real_replace(source, target)

    monkeypatch.setattr(server, "read_config_raw", read_raw)
    monkeypatch.setattr(_storage.os, "fsync", fsync)
    monkeypatch.setattr(_storage.os, "replace", replace)
    headers = HEADERS | {"Content-Type": "application/json; charset=utf-8"}
    status, _, saved = request(api, "PUT", "/api/config", headers=headers, body=padded)
    assert status == 200
    assert not api.config_lock.locked()
    assert saved == json.loads(path.read_bytes()) == _storage.DEFAULT_CONFIG | updated
    assert S_IMODE(path.stat().st_mode) == 0o644
    assert list(path.parent.iterdir()) == [path]


def test_legacy_invalid_config_can_be_read_and_repaired(api):
    legacy = {"symbols": ["US.IWM"], "max_expiries": 25, "history_min_free_gb": 0}
    api.config_path.write_text(json.dumps(legacy) + "\n", encoding="utf-8")

    status, _, body = request(api, "GET", "/api/config")
    assert status == 200
    assert body["config"]["symbols"] == ["US.IWM"]
    assert body["config"]["max_expiries"] == 25
    assert body["config"]["history_min_free_gb"] == 0
    assert {"max_expiries", "history_min_free_gb", "q"} == set(body["errors"])

    # Invalid full PUT still returns 400 and preserves the existing file.
    before = api.config_path.read_bytes()
    invalid_full = _storage.DEFAULT_CONFIG | legacy
    status, _, err = request(api, "PUT", "/api/config", headers=HEADERS, body=json.dumps(invalid_full).encode())
    assert status == 400
    assert err["error"]
    assert api.config_path.read_bytes() == before

    # Valid full PUT repairs the legacy config without failing on old invalid values.
    repaired = _storage.DEFAULT_CONFIG | {
        "symbols": ["US.IWM"],
        "max_expiries": 10,
        "q": {"US.IWM": 0.013},
        "history_min_free_gb": 2,
    }
    status, _, saved = request(api, "PUT", "/api/config", headers=HEADERS, body=json.dumps(repaired).encode())
    assert status == 200
    assert saved == repaired
    status, _, after = request(api, "GET", "/api/config")
    assert status == 200
    assert after["errors"] == {}

    # Unknown legacy key reports only its name (never echoes its value), and valid full PUT removes it.
    api.config_path.write_text(
        '{"symbols":["US.SPY"],"max_expiries":0,"extra_note":"sensitive-note"}\n', encoding="utf-8"
    )
    status, _, body = request(api, "GET", "/api/config")
    assert status == 200
    assert {"max_expiries", "extra_note"} == set(body["errors"])
    assert "extra_note" not in body["config"]
    assert "sensitive-note" not in json.dumps(body)
    status, _, saved = request(api, "PUT", "/api/config", headers=HEADERS, body=json.dumps(EDIT).encode())
    assert status == 200
    assert "extra_note" not in saved
    assert saved == EDIT

    # JSON number overflow (e.g. 1e400) reports field errors on GET without crashing or echoing infinity.
    api.config_path.write_text('{"symbols":["US.SPY"],"r":1e400,"history_min_free_gb":1e400}\n', encoding="utf-8")
    status, _, body = request(api, "GET", "/api/config")
    assert status == 200
    assert {"r", "history_min_free_gb"} == set(body["errors"])
    assert body["config"]["r"] is None
    assert body["config"]["history_min_free_gb"] is None
    overflow_put = json.dumps(EDIT).replace('"r": null', '"r": 1e400').encode()
    status, _, err = request(api, "PUT", "/api/config", headers=HEADERS, body=overflow_put)
    assert status == 400
    assert "r" in err["error"]


def test_put_new_config_keys_success_and_failure(api):
    full_config = {
        "symbols": ["US.SPY", "US.IWM"],
        "max_expiries": 12,
        "refresh_seconds": 20,
        "close_buffer_minutes": 8,
        "fetch_premarket": True,
        "fetch_overnight": False,
        "r": 0.045,
        "q": {"US.IWM": 0.013},
        "aggregate_first_n": 3,
        "history_every_minutes": 10,
        "history_retention_days": 90,
        "history_min_free_gb": 4.5,
    }

    status, _, saved = request(api, "PUT", "/api/config", headers=HEADERS, body=json.dumps(full_config).encode())
    assert status == 200
    assert saved == full_config
    assert json.loads(api.config_path.read_text(encoding="utf-8")) == full_config

    before = api.config_path.read_bytes()
    for bad_override, expected_term in (
        ({"refresh_seconds": 14}, "refresh_seconds"),
        ({"symbols": ["US.IWM"], "q": {}}, "US.IWM"),
    ):
        bad_config = full_config | bad_override
        status, _, error = request(api, "PUT", "/api/config", headers=HEADERS, body=json.dumps(bad_config).encode())
        assert status == 400
        assert expected_term in error["error"]
        assert api.config_path.read_bytes() == before


def test_write_error_returns_500_and_keeps_config(api, monkeypatch):
    before = api.config_path.read_bytes()
    monkeypatch.setattr(_storage.os, "replace", Mock(side_effect=OSError("simulated replace failure")))
    status, _, body = request(api, "PUT", "/api/config", headers=HEADERS, body=json.dumps(EDIT).encode())
    assert status == 500
    assert not api.config_lock.locked()
    assert body == {"error": "Could not save configuration"}
    assert api.config_path.read_bytes() == before
    assert list(api.config_path.parent.iterdir()) == [api.config_path]
