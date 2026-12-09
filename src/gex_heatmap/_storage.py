"""Configuration validation and atomic JSON storage shared by the services."""
from __future__ import annotations

import gzip
import json
import os
from pathlib import Path
import re
import tempfile
import sys

from .params import DEFAULT_PARAMS

DEFAULT_CONFIG = {
    "symbols": ["US.SPY", "US.QQQ"],
    "max_expiries": 10,
    "refresh_seconds": 30,
    "close_buffer_minutes": 5,
    "fetch_premarket": False,
    "fetch_overnight": False,
    "r": None,
    "q": {},
    "aggregate_first_n": DEFAULT_PARAMS["aggregate_first_n"],
    "history_every_minutes": 5,
    "history_retention_days": 30,
    "history_min_free_gb": 2,
}
EDITABLE_LIMITS = {
    "symbols": {"min_items": 1, "max_items": 5, "pattern": r"US\.[A-Z]+", "unique": True},
    "max_expiries": {"min": 1},
}
SYMBOL_PATTERN = re.compile(EDITABLE_LIMITS["symbols"]["pattern"])


def load_config(path: Path) -> dict:
    return validate_config(json.loads(path.read_text(encoding="utf-8")))


def validate_config(config: object) -> dict:
    if not isinstance(config, dict) or config.keys() - DEFAULT_CONFIG.keys():
        raise ValueError("Expected a JSON object containing only supported configuration keys")

    config = DEFAULT_CONFIG | config
    symbols = config["symbols"]
    limits = EDITABLE_LIMITS["symbols"]
    if (
        not isinstance(symbols, list)
        or not limits["min_items"] <= len(symbols) <= limits["max_items"]
        or any(not isinstance(symbol, str) or not SYMBOL_PATTERN.fullmatch(symbol) for symbol in symbols)
        or len(symbols) != len(set(symbols))
    ):
        raise ValueError("symbols must contain 1 to 5 distinct US tickers in US.XXX format")

    for key, minimum, maximum in (
        ("max_expiries", 1, 20),
        ("refresh_seconds", 15, 300),
        ("close_buffer_minutes", 0, 15),
        ("history_every_minutes", 1, 60),
        ("history_retention_days", 1, 365),
    ):
        if type(config[key]) is not int or not minimum <= config[key] <= maximum:
            raise ValueError(f"{key} must be an integer between {minimum} and {maximum}")
    for key in ("fetch_premarket", "fetch_overnight"):
        if type(config[key]) is not bool:
            raise ValueError(f"{key} must be a boolean")
    if type(config["aggregate_first_n"]) is not int or config["aggregate_first_n"] < 0:
        raise ValueError("aggregate_first_n must be a nonnegative integer")
    if config["r"] is not None and not _finite_number(config["r"]):
        raise ValueError("r must be a finite number or null")
    dividends = config["q"]
    if not isinstance(dividends, dict) or any(
        not isinstance(symbol, str) or not SYMBOL_PATTERN.fullmatch(symbol) or not _finite_number(value)
        for symbol, value in dividends.items()
    ):
        raise ValueError("q must map US tickers in US.XXX format to finite numbers")
    free_gb = config["history_min_free_gb"]
    if not _finite_number(free_gb) or not 0.5 <= free_gb <= 100:
        raise ValueError("history_min_free_gb must be a number between 0.5 and 100")
    return config


def _finite_number(value: object) -> bool:
    return type(value) in (int, float) and -sys.float_info.max <= value <= sys.float_info.max


def write_json(path: Path, data, *, compress: bool = False) -> None:
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            if compress:
                with gzip.GzipFile(filename="", fileobj=stream, mode="wb") as compressed:
                    compressed.write(payload.encode("utf-8"))
            else:
                stream.write(payload.encode("utf-8"))
            stream.flush()
            os.fchmod(stream.fileno(), 0o644)
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
