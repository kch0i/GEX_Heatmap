"""Exchange calendar helpers shared by data producers (fetcher, synthetic generator).

The calculation core never reads a calendar; producers pass `expiry_close_utc` in the snapshot
(spec C4). Trading days, holidays and early closes come from `exchange_calendars` (XNYS),
never from hard-coded dates.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

import exchange_calendars

SESSION_TABLE_VERSION = "2026-12-09"
NEW_YORK = ZoneInfo("America/New_York")
_INDEX_OPTIONS = frozenset("SPX XSP VIX RUT".split())
_ETF_OPTIONS = frozenset("SPY QQQ IWM GLD XLF".split())
_STOCK_OPTIONS = frozenset(
    "AAPL AMD AMZN AVGO BABA BAC F GOOG GOOGL HOOD INTC META MRVL MSFT MU NFLX "
    "NOK NVDA ORCL PFE PLTR SNDK TSLA TSM".split()
)


@lru_cache(maxsize=1)
def _xnys():
    return exchange_calendars.get_calendar("XNYS")


def expiry_close_utc(expiry: str) -> str:
    """Return the NYSE session close of `expiry` (YYYY-MM-DD) as an ISO UTC string.

    Early-close days return the early close. Raises ValueError when the date is not a session
    or lies outside the calendar's range.
    """
    day = date.fromisoformat(expiry)
    calendar = _xnys()
    if not (calendar.first_session.date() <= day <= calendar.last_session.date()):
        raise ValueError(f"{expiry} is outside the exchange calendar range")
    if not calendar.is_session(expiry):
        raise ValueError(f"{expiry} is not an NYSE trading day")
    return calendar.session_close(expiry).strftime("%Y-%m-%dT%H:%M:%SZ")


def sessions_between(start: str, end: str) -> list[str]:
    """NYSE trading days from `start` to `end` inclusive, as YYYY-MM-DD strings."""
    return [d.strftime("%Y-%m-%d") for d in _xnys().sessions_in_range(start, end)]


def is_regular_session_open(now_utc: datetime) -> bool:
    """Return whether the NYSE regular session is open at this instant."""
    if now_utc.tzinfo is None or now_utc.utcoffset() is None:
        raise ValueError("now_utc must be timezone-aware")
    now_utc = now_utc.astimezone(timezone.utc)
    day = now_utc.date().isoformat()
    calendar = _xnys()
    return calendar.is_session(day) and (
        calendar.session_open(day) <= now_utc < calendar.session_close(day)
    )


def option_session_details(
    symbol: str, now_utc: datetime, close_buffer_minutes: int = 0
) -> tuple[str, date]:
    """Return the option session and ET trading date."""
    if now_utc.tzinfo is None or now_utc.utcoffset() is None:
        raise ValueError("now_utc must be timezone-aware")
    ticker = symbol.removeprefix("US.")
    local = now_utc.astimezone(NEW_YORK)
    day, wall = local.date(), local.time()
    calendar = _xnys()
    if ticker in _INDEX_OPTIONS:
        night_day = day + timedelta(days=1) if wall >= time(20, 15) else day
        if (wall >= time(20, 15) or wall < time(9, 25)) and calendar.is_session(night_day.isoformat()):
            return "overnight", night_day

    label = day.isoformat()
    if not calendar.is_session(label):
        return "closed", day
    opened = calendar.session_open(label).to_pydatetime()
    regular_close = calendar.session_close(label).to_pydatetime()
    early = regular_close.astimezone(NEW_YORK).time() < time(16)
    if ticker in _ETF_OPTIONS or (ticker in _INDEX_OPTIONS and not early):
        regular_close += timedelta(minutes=15)
    final_close = regular_close
    if not early:
        if ticker in _INDEX_OPTIONS:
            final_close += timedelta(minutes=45)
        elif ticker in _STOCK_OPTIONS:
            final_close += timedelta(minutes=15)

    if time(7, 30) <= wall < time(9, 25) and (ticker in _ETF_OPTIONS or ticker in _STOCK_OPTIONS):
        return "premarket", day
    if opened <= now_utc < regular_close:
        return "regular", day
    if regular_close <= now_utc < final_close:
        return "extended", day
    buffer = final_close <= now_utc < final_close + timedelta(minutes=close_buffer_minutes)
    return ("close_buffer" if buffer else "closed"), day


def underlying_quote_session(now_utc: datetime) -> str:
    """Classify the underlying's NYSE session independently of option hours."""
    if is_regular_session_open(now_utc):
        return "regular"
    local = now_utc.astimezone(NEW_YORK)
    day = local.date().isoformat()
    calendar = _xnys()
    if (calendar.is_session(day) and local.time() >= time(4)
            and now_utc < calendar.session_open(day)):
        return "premarket"
    return "after_hours"


def option_session(symbol: str, now_utc: datetime) -> str:
    return option_session_details(symbol, now_utc)[0]
