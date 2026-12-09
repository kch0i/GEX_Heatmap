"""Configuration validation and atomic JSON storage shared by the services."""
from __future__ import annotations

import gzip
import json
import os
from pathlib import Path
import re
import tempfile
import sys

from .params import DEFAULT_DIVIDEND_YIELD, DEFAULT_PARAMS

_SYMBOL_FORMAT = r"US\.[A-Z]+"

CONFIG_SCHEMA = {
    "symbols": {
        "type": "symbols", "min_items": 1, "max_items": 5, "pattern": _SYMBOL_FORMAT,
        "unique": True, "default": ["US.SPY", "US.QQQ"],
    },
    "max_expiries": {"type": "integer", "min": 1, "max": 20, "default": 10},
    "refresh_seconds": {"type": "integer", "min": 15, "max": 300, "default": 30},
    "close_buffer_minutes": {"type": "integer", "min": 0, "max": 15, "default": 5},
    "fetch_premarket": {"type": "boolean", "default": False},
    "fetch_overnight": {"type": "boolean", "default": False},
    "r": {"type": "number", "nullable": True, "default": None, "spec_default": DEFAULT_PARAMS["r"]},
    "q": {
        "type": "number_map", "key_pattern": _SYMBOL_FORMAT, "default": {},
        "spec_defaults": dict(DEFAULT_DIVIDEND_YIELD),
    },
    "aggregate_first_n": {"type": "integer", "min": 0, "default": DEFAULT_PARAMS["aggregate_first_n"]},
    "history_every_minutes": {"type": "integer", "min": 1, "max": 60, "default": 5},
    "history_retention_days": {"type": "integer", "min": 1, "max": 365, "default": 30},
    "history_min_free_gb": {"type": "number", "min": 0.5, "max": 100, "default": 2},
}
DEFAULT_CONFIG = {key: entry["default"] for key, entry in CONFIG_SCHEMA.items()}
# Keep the old settings endpoint's editable keys until it adopts CONFIG_SCHEMA.
EDITABLE_LIMITS = {
    key: {name: value for name, value in CONFIG_SCHEMA[key].items() if name not in {"type", "default"}}
    for key in ("symbols", "max_expiries")
}
SYMBOL_PATTERN = re.compile(CONFIG_SCHEMA["symbols"]["pattern"])
_DIVIDEND_KEY_PATTERN = re.compile(CONFIG_SCHEMA["q"]["key_pattern"])


def _reject_constant(_value: str) -> None:
    raise ValueError("Non-finite constants are not valid JSON")


def read_config_raw(path: Path) -> dict:
    raw = json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_constant)
    if not isinstance(raw, dict):
        raise ValueError("Expected a JSON object containing only supported configuration keys")
    return raw


def config_errors(config: object) -> dict[str, str]:
    if not isinstance(config, dict):
        raise ValueError("Expected a JSON object containing only supported configuration keys")

    errors: dict[str, str] = {}
    for key in sorted(config.keys() - CONFIG_SCHEMA.keys()):
        errors[key] = f"Unsupported configuration key: {key}"

    merged = DEFAULT_CONFIG | config
    symbols = merged["symbols"]
    limits = CONFIG_SCHEMA["symbols"]
    symbols_valid = (
        isinstance(symbols, list)
        and limits["min_items"] <= len(symbols) <= limits["max_items"]
        and all(isinstance(symbol, str) and SYMBOL_PATTERN.fullmatch(symbol) for symbol in symbols)
        and (not limits["unique"] or len(symbols) == len(set(symbols)))
    )
    if not symbols_valid:
        errors["symbols"] = (
            f"symbols must contain {limits['min_items']} to {limits['max_items']} "
            "distinct US tickers in US.XXX format"
        )

    for key, schema in CONFIG_SCHEMA.items():
        value = merged[key]
        kind = schema["type"]
        if kind == "boolean" and type(value) is not bool:
            errors[key] = f"{key} must be a boolean"
        elif kind == "integer":
            if type(value) is not int:
                errors[key] = f"{key} must be an integer"
            elif "min" in schema and value < schema["min"]:
                errors[key] = f"{key} must be at least {schema['min']}"
            elif "max" in schema and value > schema["max"]:
                errors[key] = f"{key} must be at most {schema['max']}"
        elif kind == "number":
            if value is None and schema.get("nullable"):
                continue
            if not _finite_number(value):
                requirement = "a finite number or null" if schema.get("nullable") else "a finite number"
                errors[key] = f"{key} must be {requirement}"
            elif "min" in schema and value < schema["min"]:
                errors[key] = f"{key} must be at least {schema['min']}"
            elif "max" in schema and value > schema["max"]:
                errors[key] = f"{key} must be at most {schema['max']}"

    dividends = merged["q"]
    if not isinstance(dividends, dict) or any(
        not isinstance(symbol, str) or not _DIVIDEND_KEY_PATTERN.fullmatch(symbol) or not _finite_number(value)
        for symbol, value in dividends.items()
    ):
        errors["q"] = "q must map US tickers in US.XXX format to finite numbers"
    elif symbols_valid:
        missing = sorted(set(symbols) - dividends.keys() - CONFIG_SCHEMA["q"]["spec_defaults"].keys())
        if missing:
            errors["q"] = f"q must include a dividend yield for symbols without defaults: {', '.join(missing)}"
    return errors


def load_config(path: Path) -> dict:
    return validate_config(read_config_raw(path))


def validate_config(config: object) -> dict:
    if not isinstance(config, dict) or config.keys() - CONFIG_SCHEMA.keys():
        raise ValueError("Expected a JSON object containing only supported configuration keys")

    errors = config_errors(config)
    if errors:
        raise ValueError(next(iter(errors.values())))

    merged = DEFAULT_CONFIG | config
    return merged | {"symbols": list(merged["symbols"]), "q": dict(merged["q"])}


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
