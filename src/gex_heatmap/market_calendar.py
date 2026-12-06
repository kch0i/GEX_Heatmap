"""Exchange calendar helpers shared by data producers (fetcher, synthetic generator).

The calculation core never reads a calendar; producers pass `expiry_close_utc` in the snapshot
(spec C4). Trading days, holidays and early closes come from `exchange_calendars` (XNYS),
never from hard-coded dates.
"""
from __future__ import annotations

from datetime import date
from functools import lru_cache

import exchange_calendars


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
