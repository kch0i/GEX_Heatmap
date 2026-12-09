"""Fetch and publish GEX results from a local OpenD instance."""
from __future__ import annotations

import argparse
from collections import deque
from datetime import date, datetime, timezone
import fcntl
import json
import logging
import math
import os
from pathlib import Path
import re
import shutil
import signal
import sys
from threading import Event
import time

from ._storage import DEFAULT_CONFIG, load_config, write_json
from .core import compute
from .fetch import fetch_snapshot, open_quote_client
from .fetch.__main__ import validate_output_path
from .market_calendar import (
    SESSION_TABLE_VERSION, is_regular_session_open, option_session_details, underlying_quote_session,
)
from .params import DEFAULT_PARAMS, snapshot_params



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


def _previous_health(path: Path) -> dict:
    try:
        health = json.loads(path.read_text(encoding="utf-8"))
        symbols = health["symbols"]
        if not isinstance(symbols, dict):
            raise ValueError("Expected per-symbol state")
        if "last_publish_utc" not in health:
            health["last_publish_utc"] = max(
                (state["last_success_utc"] for state in symbols.values()
                 if isinstance(state, dict) and isinstance(state.get("last_success_utc"), str)),
                key=datetime.fromisoformat, default=None,
            )
        return health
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


class _PublishStopped(Exception):
    """Shutdown interrupted a quote request before it was sent."""


class _RequestBudget:
    limits = {"get_market_snapshot": 60, "get_option_chain": 10, "get_option_expiration_date": 60}
    window = 31

    def __init__(self, stop):
        self.stop = stop
        self.recent = {api: deque() for api in self.limits}
        self.start_round()

    def start_round(self):
        self.counts = dict.fromkeys(self.limits, 0)

    def __call__(self, api):
        calls = self.recent[api]
        while calls and calls[0] + self.window <= time.monotonic():
            calls.popleft()
        while len(calls) >= self.limits[api]:
            delay = calls[0] + self.window - time.monotonic()
            if delay > 0 and self.stop.wait(delay):
                raise _PublishStopped
            calls.popleft()
        if self.stop.is_set():
            raise _PublishStopped
        calls.append(time.monotonic())
        self.counts[api] += 1

    def interval(self, requested):
        for api, count in self.counts.items():
            if count:
                limit = self.limits[api]
                interval = self.window / (limit // count) if count <= limit else self.window * count / limit
                requested = max(requested, math.ceil(interval))
        return requested


class _QuoteConnection:
    client = None

    def get(self, args):
        if self.disconnected():
            self.close()
        if self.client is None:
            self.client = open_quote_client(host=args.host, port=args.port, connect_timeout=5)
        return self.client

    def disconnected(self):
        conn_id = getattr(self.client, "get_sync_conn_id", None)
        return conn_id is not None and not conn_id()

    def close(self):
        if self.client is not None:
            client, self.client = self.client, None
            try:
                client.close()
            except Exception as exc:
                _error(exc, "Could not close OpenD connection")


def _publish_round(args, out, history, now, health, connection, chain_cache, budget):
    try:
        config = load_config(args.config)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        health["last_error"] = _error(exc, "Could not read config as UTF-8 JSON")
        return 2
    except ValueError as exc:
        health["last_error"] = _error(exc, str(exc))
        return 2

    health["refresh_seconds"] = config["refresh_seconds"]
    previous = health["symbols"]
    active = {}
    if chain_cache is not None:
        for symbol in chain_cache.keys() - set(config["symbols"]):
            del chain_cache[symbol]
    health["symbols"] = states = {}
    for symbol in config["symbols"]:
        old = previous.get(symbol)
        prior = old if isinstance(old, dict) else {}
        session, trading_day = option_session_details(symbol, now, config["close_buffer_minutes"])
        fetching = (
            args.force or session in ("regular", "extended", "close_buffer")
            or (session == "premarket" and config["fetch_premarket"])
            or (session == "overnight" and config["fetch_overnight"])
        )
        if fetching:
            active[symbol] = trading_day
        states[symbol] = {
            "session": session,
            "fetching": fetching,
            "spot_source": prior.get("spot_source"),
            "session_table_version": SESSION_TABLE_VERSION,
            "last_success_utc": prior.get("last_success_utc"),
            "consecutive_failures": prior.get("consecutive_failures", 0),
            "last_error": prior.get("last_error"),
        }
    if not active:
        connection.close()
        if list(previous) != list(states):
            _publish_index(out, states)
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
    if budget.stop.is_set():
        return 0
    spot_session = underlying_quote_session(now)
    try:
        client = connection.get(args)
    except Exception as exc:
        health["opend_reachable"] = False
        health["last_error"] = _error(exc, "Could not connect to local OpenD")
        for symbol in active:
            _record_failure(states[symbol], health["last_error"])
    else:
        health["opend_reachable"] = True
        pending = iter(active.items())
        for symbol, trading_day in pending:
            if budget.stop.is_set():
                break
            state = states[symbol]
            operation = "fetch snapshot"
            try:
                overrides = {"aggregate_first_n": config["aggregate_first_n"]}
                if config["r"] is not None:
                    overrides["r"] = config["r"]
                if symbol in config["q"]:
                    overrides["q"] = config["q"][symbol]
                snapshot = fetch_snapshot(
                    client, symbol, max_expiries=config["max_expiries"],
                    params=snapshot_params(symbol, **overrides), session=spot_session,
                    chain_cache=chain_cache, trading_day=trading_day,
                    before_request=budget,
                    **({"batch_interval": 0, "chain_interval": 0} if args.loop else {}),
                )
                operation = "compute result"
                result = compute(snapshot)
                source = snapshot["spot_source"]
                del snapshot
                operation = "publish result"
                write_json(out / f"{symbol}.json", result)
            except _PublishStopped:
                break
            except Exception as exc:
                _record_failure(state, _error(exc, f"{symbol}: Could not {operation}"))
                if operation == "fetch snapshot" and (
                    isinstance(exc, (ConnectionError, TimeoutError)) or connection.disconnected()
                ):
                    health["opend_reachable"] = False
                    connection.close()
                    for remaining, _ in pending:
                        _record_failure(states[remaining], "OpenD disconnected during publish round")
                    break
                continue
            successes += 1
            health["last_publish_utc"] = _timestamp(_utc_now())
            state.update(
                last_success_utc=health["last_publish_utc"], consecutive_failures=0,
                last_error=None, spot_source=source,
            )
            _log(f"Published {symbol}")

            if history_day is not None:
                try:
                    target = history_day / f"{symbol}-{now:%H%M}.json.gz"
                    if not target.exists() and _check_history_space(history_day, config, health):
                        write_json(target, result, compress=True)
                        _log(f"Archived {symbol} at {now:%H:%M} UTC")
                except (OSError, ValueError) as exc:
                    health["history_error"] = _error(exc, f"{symbol}: Could not write history")

    _publish_index(out, states, force=True)
    return 0 if successes else 1


def _publish_index(out, states, *, force=False):
    index = []
    for symbol in states:
        path = out / f"{symbol}.json"
        if not path.is_symlink() and path.is_file():
            index.append({
                "symbol": symbol,
                "file": path.name,
                "coverage_warn": DEFAULT_PARAMS["coverage_warn"],
            })
    if force or index or (out / "index.json").is_file():
        write_json(out / "index.json", index)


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
    parser.add_argument("--loop", action="store_true")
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
            try:
                fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                _error(exc, "Another publisher holds the output directory")
                return 1
            return _run(args, out, history)
        finally:
            os.close(directory)
    except (OSError, ValueError) as exc:
        _error(exc, "Could not write publish output")
        return 1


def _run(args, out, history):
    stop = Event()
    previous_handler = signal.signal(signal.SIGTERM, lambda *_: stop.set()) if args.loop else None
    budget = _RequestBudget(stop)
    connection = _QuoteConnection()
    chain_cache = {} if args.loop else None
    health_path = out / "health.json"
    previous = _previous_health(health_path)
    try:
        while not stop.is_set():
            budget.start_round()
            now = _utc_now()
            started = time.monotonic()
            health = {
                "last_run_utc": _timestamp(now),
                "market_open": None,
                "opend_reachable": None,
                "symbols": previous.get("symbols", {}),
                "last_publish_utc": previous.get("last_publish_utc"),
                "refresh_seconds": DEFAULT_CONFIG["refresh_seconds"],
                "last_error": None,
                "history_paused": False,
                "history_error": None,
            }
            try:
                health["market_open"] = is_regular_session_open(now)
                status = _publish_round(args, out, history, now, health, connection, chain_cache, budget)
            except (OSError, ValueError) as exc:
                health["last_error"] = _error(exc, "Could not complete publish round")
                status = 1
            elapsed = time.monotonic() - started
            effective = budget.interval(health["refresh_seconds"]) if args.loop else health["refresh_seconds"]
            health["elapsed_seconds"] = health["last_round_seconds"] = round(elapsed, 3)
            health["effective_refresh_seconds"] = effective
            health["round_overrun"] = args.loop and elapsed > effective
            if health["round_overrun"]:
                _log(f"Publish round exceeded {effective}s")
            write_json(health_path, health)
            previous = health
            if not args.loop:
                return status
            if not stop.is_set():
                stop.wait(max(0, effective - (time.monotonic() - started)))
        return 0
    finally:
        connection.close()
        if previous_handler is not None:
            signal.signal(signal.SIGTERM, previous_handler)


if __name__ == "__main__":
    raise SystemExit(main())
