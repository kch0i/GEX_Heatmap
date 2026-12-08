"""Configuration validation and atomic JSON storage shared by the services."""
from __future__ import annotations

import gzip
import json
import math
import os
from pathlib import Path
import re
import tempfile

DEFAULT_CONFIG = {
    "symbols": ["US.SPY", "US.QQQ"],
    "max_expiries": 10,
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

    for key in ("max_expiries", "history_retention_days"):
        if type(config[key]) is not int or config[key] < 1:
            raise ValueError(f"{key} must be a positive integer")
    history_minutes = config["history_every_minutes"]
    if type(history_minutes) is not int or not 1 <= history_minutes <= 60:
        raise ValueError("history_every_minutes must be an integer between 1 and 60")
    free_gb = config["history_min_free_gb"]
    if (
        type(free_gb) not in (int, float)
        or free_gb < 0
        or (type(free_gb) is float and not math.isfinite(free_gb))
    ):
        raise ValueError("history_min_free_gb must be a finite nonnegative number")
    return config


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
