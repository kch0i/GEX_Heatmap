"""Read-only option chain and snapshot fetcher using a local OpenD quote connection.

Converts OpenD DataFrames into the `chain_snapshot_v1` JSON structure defined in
the project GEX specification (v0.2.4). Only quote endpoints on localhost are used.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import math
import sys
import time
from typing import Any, Callable, Protocol
from zoneinfo import ZoneInfo

from gex_heatmap.market_calendar import expiry_close_utc
from gex_heatmap.params import snapshot_params

RET_OK = 0
ALLOWED_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
# Futu OpenAPI get_option_chain limits: max 10 requests per 30s, max 30-day date span.
# Using 29-day delta keeps inclusive span <= 30 calendar days.
MAX_CHAIN_WINDOW_DAYS = 29
DEFAULT_CHAIN_INTERVAL = 3.1
_CHAIN_REFRESH_SECONDS = 3600
_NY_TZ = ZoneInfo("America/New_York")
_MISSING_STRINGS = frozenset({"", "N/A", "NA", "NAN", "NULL", "NONE"})


class FetchError(RuntimeError):
    """Raised when an OpenD quote request fails or returns unexpected data."""


class QuoteClient(Protocol):
    """Minimal quote-only interface matching `futu.OpenQuoteContext`."""

    def get_option_expiration_date(self, code: str) -> tuple[int, Any]: ...

    def get_option_chain(
        self, code: str, *, start: str | None = None, end: str | None = None
    ) -> tuple[int, Any]: ...

    def get_market_snapshot(self, code_list: list[str]) -> tuple[int, Any]: ...


def open_quote_client(
    host: str = "127.0.0.1", port: int = 11111, *, connect_timeout: float | None = None
):
    """Open a quote-only connection to a local OpenD instance.

    Refuses any non-loopback host so credentials and quotes stay local.
    """
    if not isinstance(host, str) or host.strip().lower() not in ALLOWED_LOCAL_HOSTS:
        raise ValueError(
            f"Refusing non-local OpenD host {host!r}; only 127.0.0.1, localhost, or ::1 is allowed"
        )
    if isinstance(port, bool) or not isinstance(port, int) or not (1 <= port <= 65535):
        raise ValueError(f"Invalid port: {port!r}")
    if connect_timeout is not None and (
        isinstance(connect_timeout, bool)
        or not isinstance(connect_timeout, (int, float))
        or not 0 <= connect_timeout <= sys.float_info.max
    ):
        raise ValueError("connect_timeout must be a finite nonnegative number or None")

    from futu import OpenQuoteContext  # Lazy import so tests work without futu-api installed

    if connect_timeout is None:
        return OpenQuoteContext(host=host.strip(), port=port)

    # The SDK's synchronous constructor retries indefinitely when OpenD is down.
    deadline = time.monotonic() + connect_timeout
    client = OpenQuoteContext(host=host.strip(), port=port, is_async_connect=True)
    try:
        client.set_sync_query_connect_timeout(connect_timeout)
        while not client.get_sync_conn_id():
            if time.monotonic() >= deadline:
                raise TimeoutError("OpenD connection timed out")
            time.sleep(0.05)
    except BaseException:
        client.close()
        raise
    return client


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _format_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt_utc = dt.astimezone(timezone.utc)
    if dt_utc.microsecond:
        frac = f"{dt_utc.microsecond:06d}".rstrip("0")
        return dt_utc.strftime("%Y-%m-%dT%H:%M:%S") + f".{frac}Z"
    return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, str):
        return val.strip().upper() in _MISSING_STRINGS
    if isinstance(val, bool):
        return False
    if isinstance(val, float):
        return math.isnan(val) or math.isinf(val)
    # Handle pandas NA / NaT / numpy nan without importing pandas
    if type(val).__name__ in {"NAType", "NaTType"}:
        return True
    try:
        if val != val:  # NaN check for numpy scalar types
            return True
    except Exception:
        pass
    return False


def _to_float(val: Any) -> float | None:
    if _is_missing(val) or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return num


def _to_oi(val: Any) -> int | float | None:
    num = _to_float(val)
    if num is None:
        return None
    if num.is_integer():
        return int(num)
    return num


def _to_option_type(val: Any) -> str | None:
    if _is_missing(val):
        return None
    text = str(val).strip().upper()
    if text in ("CALL", "PUT"):
        return text
    return None


def _parse_ny_to_utc(val: Any) -> str | None:
    """Parse an Eastern Time timestamp string (with or without milliseconds) to ISO UTC."""
    if _is_missing(val):
        return None
    if isinstance(val, datetime):
        dt = val
    else:
        text = str(val).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_NY_TZ)
    return _format_utc(dt)


def _df_rows(df: Any) -> list[dict[str, Any]]:
    """Extract row dicts from a DataFrame (or iterable of mappings) without requiring pandas."""
    if df is None:
        return []
    if hasattr(df, "to_dict"):
        return df.to_dict(orient="records")
    return [dict(row) for row in df]


def _group_expiry_windows(
    expiries: list[str], *, max_span_days: int = MAX_CHAIN_WINDOW_DAYS
) -> list[tuple[str, str]]:
    """Group sorted YYYY-MM-DD expiries into [start, end] windows within Futu's 30-day span limit."""
    if not expiries:
        return []
    windows: list[tuple[str, str]] = []
    win_start = expiries[0]
    win_end = expiries[0]
    start_dt = date.fromisoformat(win_start)
    for exp in expiries[1:]:
        exp_dt = date.fromisoformat(exp)
        if (exp_dt - start_dt).days <= max_span_days:
            win_end = exp
        else:
            windows.append((win_start, win_end))
            win_start = exp
            win_end = exp
            start_dt = exp_dt
    windows.append((win_start, win_end))
    return windows


@dataclass
class ChainEntry:
    trading_day: date
    max_expiries: int
    loaded_at: float
    expiries: list[str]
    contracts: dict[str, dict[str, Any]]


def _load_chain(client, symbol, max_expiries, sleep, chain_interval, before_request, trading_day):
    before_request("get_option_expiration_date")
    ret, exp_df = client.get_option_expiration_date(symbol)
    if ret != RET_OK:
        raise FetchError(f"get_option_expiration_date failed for {symbol}: ret={ret}")
    raw_expiries = {
        str(row["strike_time"]).strip()
        for row in _df_rows(exp_df)
        if not _is_missing(row.get("strike_time"))
    }
    expiries = sorted(exp for exp in raw_expiries if trading_day is None or exp >= trading_day.isoformat())
    selected_expiries = expiries[:max_expiries]
    selected_expiry_set = set(selected_expiries)
    contracts = {}
    for index, (start, end) in enumerate(_group_expiry_windows(selected_expiries)):
        if index and chain_interval:
            sleep(chain_interval)
        before_request("get_option_chain")
        ret, chain_df = client.get_option_chain(symbol, start=start, end=end)
        if ret != RET_OK:
            raise FetchError(f"get_option_chain failed for {symbol} window {start}..{end}: ret={ret}")
        for row in _df_rows(chain_df):
            if _is_missing(row.get("code")):
                continue
            expiry = row.get("strike_time")
            expiry = start if _is_missing(expiry) else str(expiry).strip()
            if expiry in selected_expiry_set:
                contracts[str(row["code"]).strip()] = {
                    "expiry": expiry,
                    "type": _to_option_type(row.get("option_type")),
                    "strike": _to_float(row.get("strike_price")),
                }
    return selected_expiries, contracts


def _spot(spot_row, session):
    field = {"premarket": "pre_price", "extended": "after_price",
             "overnight": "after_price", "buffer": "after_price"}.get(session, "last_price")
    price = _to_float(spot_row.get(field))
    volume_field = {"pre_price": "pre_volume", "after_price": "after_volume"}.get(field)
    volume = _to_float(spot_row.get(volume_field)) if volume_field else None
    if field != "last_price" and (price is None or price <= 0 or (volume is not None and volume <= 0)):
        field = "last_price"
        price = _to_float(spot_row.get(field))
    return price, field if price is not None and price > 0 else None


def fetch_snapshot(
    client: QuoteClient,
    symbol: str,
    *,
    max_expiries: int = 10,
    params: dict[str, Any] | None = None,
    clock: Callable[[], datetime] = _utc_now,
    sleep: Callable[[float], None] = time.sleep,
    batch_size: int = 400,
    batch_interval: float = 0.6,
    chain_interval: float = DEFAULT_CHAIN_INTERVAL,
    session: str = "regular",
    trading_day: date | None = None,
    chain_cache: dict[str, ChainEntry] | None = None,
    before_request: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Fetch option chain and snapshots from OpenD and return a `chain_snapshot_v1` dict."""
    if isinstance(max_expiries, bool) or not isinstance(max_expiries, int) or max_expiries < 1:
        raise ValueError(f"max_expiries must be a positive integer, got {max_expiries!r}")
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError(f"batch_size must be a positive integer, got {batch_size!r}")
    if isinstance(batch_interval, bool) or not isinstance(batch_interval, (int, float)) or batch_interval < 0:
        raise ValueError(f"batch_interval must be non-negative, got {batch_interval!r}")
    if isinstance(chain_interval, bool) or not isinstance(chain_interval, (int, float)) or chain_interval < 0:
        raise ValueError(f"chain_interval must be non-negative, got {chain_interval!r}")

    resolved_params = dict(params) if params is not None else snapshot_params(symbol)

    fetch_started = clock()
    fetch_started_utc = _format_utc(fetch_started)
    if before_request is None:
        before_request = lambda _: None

    # 1. Underlying spot snapshot
    before_request("get_market_snapshot")
    ret, spot_df = client.get_market_snapshot([symbol])
    if ret != RET_OK:
        raise FetchError(f"get_market_snapshot (underlying) failed for {symbol}: ret={ret}")
    spot_rows = _df_rows(spot_df)
    if not spot_rows:
        raise FetchError(f"get_market_snapshot (underlying) returned no rows for {symbol}")
    spot_row = spot_rows[0]
    spot, spot_source = _spot(spot_row, session)
    spot_time_utc = _parse_ny_to_utc(spot_row.get("update_time"))

    if chain_cache is not None and trading_day is None:
        trading_day = fetch_started.astimezone(_NY_TZ).date()
    cached = chain_cache.get(symbol) if chain_cache is not None else None
    if (cached is not None and cached.trading_day == trading_day
            and cached.max_expiries == max_expiries
            and time.monotonic() - cached.loaded_at < _CHAIN_REFRESH_SECONDS):
        selected_expiries, chain_meta = cached.expiries, cached.contracts
    else:
        selected_expiries, chain_meta = _load_chain(
            client, symbol, max_expiries, sleep, chain_interval, before_request, trading_day
        )
        if chain_cache is not None and chain_meta:
            chain_cache[symbol] = ChainEntry(trading_day, max_expiries, time.monotonic(), selected_expiries, chain_meta)
    ordered_codes = list(chain_meta)

    # 4. Batched market snapshots for all option contracts
    snap_by_code: dict[str, dict[str, Any]] = {}
    for batch_idx, start in enumerate(range(0, len(ordered_codes), batch_size)):
        if batch_idx > 0 and batch_interval > 0:
            sleep(batch_interval)
        batch_codes = ordered_codes[start : start + batch_size]
        before_request("get_market_snapshot")
        ret, snap_df = client.get_market_snapshot(batch_codes)
        if ret != RET_OK:
            raise FetchError(
                f"get_market_snapshot (batch {batch_idx + 1}) failed for {symbol}: ret={ret}"
            )
        for row in _df_rows(snap_df):
            code_raw = row.get("code")
            if not _is_missing(code_raw):
                snap_by_code[str(code_raw).strip()] = row

    fetch_finished_utc = _format_utc(clock())

    # 5. Build contracts list: prefer snapshot type/strike, fallback to chain metadata when missing
    contracts: list[dict[str, Any]] = []
    used_expiries: set[str] = set(selected_expiries)
    for code in ordered_codes:
        meta = chain_meta[code]
        expiry = meta["expiry"]
        used_expiries.add(expiry)
        row = snap_by_code.get(code, {})
        snap_type = _to_option_type(row.get("option_type"))
        snap_strike = _to_float(row.get("option_strike_price"))
        contracts.append(
            {
                "code": code,
                "type": snap_type if snap_type is not None else meta["type"],
                "strike": snap_strike if snap_strike is not None else meta["strike"],
                "expiry": expiry,
                "oi": _to_oi(row.get("option_open_interest")),
                "multiplier": _to_float(row.get("option_contract_multiplier")),
                "gamma": _to_float(row.get("option_gamma")),
                "delta": _to_float(row.get("option_delta")),
                "iv_pct": _to_float(row.get("option_implied_volatility")),
                "quote_time_utc": _parse_ny_to_utc(row.get("update_time")),
            }
        )

    expiry_close_map = {e: expiry_close_utc(e) for e in sorted(used_expiries)}

    return {
        "schema": "chain_snapshot_v1",
        "symbol": symbol,
        "data_source": "futu_opend",
        "as_of_utc": fetch_finished_utc,
        "spot": spot,
        "spot_source": spot_source,
        "spot_time_utc": spot_time_utc,
        "fetch_started_utc": fetch_started_utc,
        "fetch_finished_utc": fetch_finished_utc,
        "quote_delay": "unknown",
        "expiry_close_utc": expiry_close_map,
        "params": resolved_params,
        "contracts": contracts,
    }
