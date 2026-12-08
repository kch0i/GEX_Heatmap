"""Fetch and publish one round of GEX results from a local OpenD instance."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import fcntl
import gzip
import json
import logging
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time

from .core import compute
from .fetch import fetch_snapshot, open_quote_client
from .fetch.__main__ import validate_output_path
from .market_calendar import is_regular_session_open
from .params import DEFAULT_PARAMS

DEFAULT_CONFIG = {
    "symbols": ["US.SPY", "US.QQQ"],
    "max_expiries": 10,
    "history_every_minutes": 5,
    "history_retention_days": 30,
    "history_min_free_gb": 2,
}
SYMBOL_PATTERN = re.compile(r"US\.[A-Z]+")


def load_config(path: Path) -> dict:
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or config.keys() - DEFAULT_CONFIG.keys():
        raise ValueError("Expected a JSON object containing only supported configuration keys")

    config = DEFAULT_CONFIG | config
    symbols = config["symbols"]
    if (
        not isinstance(symbols, list)
        or not 1 <= len(symbols) <= 5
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


def _write_json(path: Path, data) -> None:
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            if path.suffix == ".gz":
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


def _log(message: str) -> None:
    print(message, file=sys.stderr)


def _error(exc: Exception, message: str) -> str:
    # Upstream exception text can contain raw response details.
    summary = f"{type(exc).__name__}: {message}"
    _log(summary)
    return summary


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def _previous_symbols(path: Path) -> dict:
    try:
        health = json.loads(path.read_text(encoding="utf-8"))
        symbols = health["symbols"]
        if not isinstance(symbols, dict):
            raise ValueError("Expected per-symbol state")
        return symbols
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        _error(exc, "Could not read previous health state")
        return {}


def _record_failure(state: dict, message: str) -> None:
    failures = state.get("consecutive_failures")
    state["consecutive_failures"] = failures + 1 if type(failures) is int and failures >= 0 else 1
    state.setdefault("last_success_utc", None)
    state["last_error"] = message


def _prune_history(root: Path, today: date, retention_days: int) -> None:
    for folder in root.iterdir():
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", folder.name):
            continue
        try:
            day = date.fromisoformat(folder.name)
        except ValueError:
            continue
        if (today - day).days > retention_days and not folder.is_symlink() and folder.is_dir():
            validate_output_path(folder)
            shutil.rmtree(folder)
            _log(f"Pruned history for {day}")


def _check_history_space(root: Path, config: dict, health: dict) -> bool:
    if shutil.disk_usage(root).free / 1_000_000_000 < config["history_min_free_gb"]:
        if not health["history_paused"]:
            _log("History paused: insufficient free disk space")
        health["history_paused"] = True
    return not health["history_paused"]


def _publish_round(args, out: Path, history: Path | None, now: datetime, health: dict) -> int:
    try:
        config = load_config(args.config)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        health["last_error"] = _error(exc, "Could not read config as UTF-8 JSON")
        return 2
    except ValueError as exc:
        health["last_error"] = _error(exc, str(exc))
        return 2

    previous = health["symbols"]
    health["symbols"] = states = {}
    for symbol in config["symbols"]:
        old = previous.get(symbol)
        prior = old if isinstance(old, dict) else {}
        states[symbol] = {
            "last_success_utc": prior.get("last_success_utc"),
            "consecutive_failures": prior.get("consecutive_failures", 0),
            "last_error": prior.get("last_error"),
        }
    if not health["market_open"] and not args.force:
        _log("Regular session closed")
        return 0

    history_day = None
    if history is not None:
        try:
            history.mkdir(parents=True, exist_ok=True)
            _prune_history(history, now.date(), config["history_retention_days"])
            if _check_history_space(history, config, health) and now.minute % config["history_every_minutes"] == 0:
                folder = history / now.date().isoformat()
                if folder.is_symlink():
                    raise ValueError("History date directory cannot be a symlink")
                history_day = validate_output_path(folder)
                history_day.mkdir(exist_ok=True)
        except (OSError, ValueError) as exc:
            health["history_error"] = _error(exc, "Could not prepare history directory")
            history_day = None

    successes = 0
    try:
        client = open_quote_client(host=args.host, port=args.port, connect_timeout=5)
    except Exception as exc:
        health["opend_reachable"] = False
        health["last_error"] = _error(exc, "Could not connect to local OpenD")
        for state in states.values():
            _record_failure(state, health["last_error"])
    else:
        health["opend_reachable"] = True
        try:
            for symbol, state in states.items():
                operation = "fetch snapshot"
                try:
                    snapshot = fetch_snapshot(client, symbol, max_expiries=config["max_expiries"])
                    operation = "compute result"
                    result = compute(snapshot)
                    del snapshot
                    operation = "publish result"
                    _write_json(out / f"{symbol}.json", result)
                except Exception as exc:
                    _record_failure(state, _error(exc, f"{symbol}: Could not {operation}"))
                    continue
                successes += 1
                states[symbol] = {
                    "last_success_utc": _timestamp(_utc_now()),
                    "consecutive_failures": 0,
                    "last_error": None,
                }
                _log(f"Published {symbol}")

                if history_day is not None:
                    try:
                        if _check_history_space(history_day, config, health):
                            _write_json(history_day / f"{symbol}-{now:%H%M}.json.gz", result)
                            _log(f"Archived {symbol} at {now:%H:%M} UTC")
                    except (OSError, ValueError) as exc:
                        health["history_error"] = _error(exc, f"{symbol}: Could not write history")
        finally:
            try:
                client.close()
            except Exception as exc:
                health["last_error"] = _error(exc, "Could not close OpenD connection")

    index = []
    for symbol in states:
        path = out / f"{symbol}.json"
        if not path.is_symlink() and path.is_file():
            index.append({
                "symbol": symbol,
                "file": path.name,
                "coverage_warn": DEFAULT_PARAMS["coverage_warn"],
            })
    _write_json(out / "index.json", index)
    return 0 if successes else 1


def main(argv: list[str] | None = None) -> int:
    # The SDK can include upstream response text in console and file logs.
    for logger_name in ("FTConsoleLog", "FTFileLog"):
        logging.getLogger(logger_name).disabled = True

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--history")
    parser.add_argument("--host", choices=("127.0.0.1",), default="127.0.0.1")
    parser.add_argument("--port", type=int, default=11111)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    try:
        out = validate_output_path(args.out)
        history = validate_output_path(args.history) if args.history is not None else None
    except (OSError, ValueError, RuntimeError) as exc:
        _error(exc, "Invalid output path; data and history must be outside git repositories")
        return 2

    try:
        out.mkdir(parents=True, exist_ok=True)
        directory = os.open(out, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(directory, fcntl.LOCK_EX)
            now = _utc_now()
            started = time.monotonic()
            health_path = out / "health.json"
            health = {
                "last_run_utc": _timestamp(now),
                "market_open": None,
                "opend_reachable": None,
                "symbols": _previous_symbols(health_path),
                "last_error": None,
                "history_paused": False,
                "history_error": None,
            }
            try:
                health["market_open"] = is_regular_session_open(now)
                status = _publish_round(args, out, history, now, health)
            except (OSError, ValueError) as exc:
                health["last_error"] = _error(exc, "Could not complete publish round")
                status = 1
            health["elapsed_seconds"] = round(time.monotonic() - started, 3)
            _write_json(health_path, health)
            return status
        finally:
            os.close(directory)
    except (OSError, ValueError) as exc:
        _error(exc, "Could not write publish output")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
