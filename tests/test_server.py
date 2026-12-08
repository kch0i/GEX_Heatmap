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
EDIT = {"symbols": ["US.IWM"], "max_expiries": 3}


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
    assert body["config"] == {
        "symbols": ["US.SPY", "US.QQQ"], "max_expiries": 10, "history_every_minutes": 15,
        "history_retention_days": 7, "history_min_free_gb": 2,
    }
    assert body["limits"]["symbols"]["max_items"] == 5
    assert body["limits"]["max_expiries"] == {"min": 1}

    status, _, body = request(api, "GET", "/api/health")
    assert status == 200
    timestamp = datetime.fromisoformat(body.pop("server_time_utc"))
    assert timestamp.utcoffset() == timedelta(0)
    assert body == {"available": False}

    health = {"last_run_utc": "2026-12-08T20:00:00Z", "market_open": False, "opend_reachable": None,
              "symbols": {"US.SPY": {"last_success_utc": None, "consecutive_failures": 0}}}
    api.health_path.write_text(json.dumps(health), encoding="utf-8")
    status, _, body = request(api, "GET", "/api/health")
    assert status == 200
    assert {key: body[key] for key in health} == health


@pytest.mark.parametrize("override", [
    {"X-GEX-Request": None}, {"X-GEX-Request": "0"}, {"Origin": None},
    {"Origin": ORIGIN + ".invalid"}, {"Content-Type": "text/plain"}, {"Content-Type": None},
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
    b"{", b'{"symbols":["US.IWM"]}', b'{"symbols":["IWM"],"max_expiries":3}',
    b'{"symbols":["US.IWM"],"max_expiries":true}', b'{"symbols":["US.IWM"],"max_expiries":0}',
    b'{"symbols":["US.IWM"],"max_expiries":3,"unknown":1}',
])
def test_invalid_configuration_leaves_existing_file(api, body):
    before = api.config_path.read_bytes()
    status, _, response = request(api, "PUT", "/api/config", headers=HEADERS, body=body)
    assert status == 400
    assert response["error"]
    assert api.config_path.read_bytes() == before


def test_config_limit_and_atomic_save_preserves_history(api, monkeypatch):
    path = api.config_path
    before = path.read_bytes()
    payload = json.dumps(EDIT | {"history_every_minutes": 1, "history_retention_days": 60}).encode()
    padded = payload.ljust(16_384)
    status, _, _ = request(api, "PUT", "/api/config", headers=HEADERS, body=padded + b" ")
    assert status == 413
    assert path.read_bytes() == before

    real_fsync = _storage.os.fsync
    real_replace = _storage.os.replace
    fsync = Mock(wraps=real_fsync)

    def replace(source, target):
        assert target == path
        assert source.parent == path.parent
        assert path.read_bytes() == before
        assert S_IMODE(source.stat().st_mode) == 0o644
        fsync.assert_called_once()
        real_replace(source, target)

    monkeypatch.setattr(_storage.os, "fsync", fsync)
    monkeypatch.setattr(_storage.os, "replace", replace)
    status, _, saved = request(api, "PUT", "/api/config", headers=HEADERS, body=padded)
    assert status == 200
    assert saved == json.loads(path.read_bytes()) == EDIT | {
        "history_every_minutes": 15, "history_retention_days": 7, "history_min_free_gb": 2,
    }
    assert S_IMODE(path.stat().st_mode) == 0o644
    assert list(path.parent.iterdir()) == [path]


def test_write_error_returns_500_and_keeps_config(api, monkeypatch):
    before = api.config_path.read_bytes()
    monkeypatch.setattr(_storage.os, "replace", Mock(side_effect=OSError("simulated replace failure")))
    status, _, body = request(api, "PUT", "/api/config", headers=HEADERS, body=json.dumps(EDIT).encode())
    assert status == 500
    assert body == {"error": "Could not save configuration"}
    assert api.config_path.read_bytes() == before
    assert list(api.config_path.parent.iterdir()) == [api.config_path]
