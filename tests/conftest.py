"""Shared helpers for loading test vectors and fixtures."""
from __future__ import annotations

import json
import math
import socket
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Tests use recorded or synthetic data only; any real connection fails the test."""
    def refuse(*args, **kwargs):
        raise RuntimeError("network access is not allowed in tests")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket.socket, "sendto", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


VECTORS = TESTS / "vectors"
FIXTURES = TESTS / "fixtures"
EXPECTED = FIXTURES / "expected"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def fixture_names() -> list[str]:
    return sorted(p.stem for p in FIXTURES.glob("*.json"))


def load_fixture(name: str) -> dict:
    return load_json(FIXTURES / f"{name}.json")


def load_expected(name: str) -> dict:
    return load_json(EXPECTED / f"{name}.json")


def close(actual, expected, rel: float, abs_: float) -> bool:
    """None must match None exactly; numbers use math.isclose."""
    if expected is None or actual is None:
        return actual is expected
    return math.isclose(actual, expected, rel_tol=rel, abs_tol=abs_)


@pytest.fixture(scope="session")
def greeks_vectors():
    return load_json(VECTORS / "greeks_bs.json")


@pytest.fixture(scope="session")
def gex_arith_vectors():
    return load_json(VECTORS / "gex_arith.json")
