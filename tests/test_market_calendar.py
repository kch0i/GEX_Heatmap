"""Expected closes are from the published NYSE 2026-2027 holiday and early-close schedule."""
from datetime import datetime

import pytest

from gex_heatmap.market_calendar import expiry_close_utc, is_regular_session_open, sessions_between


@pytest.mark.parametrize(
    "expiry, close",
    [
        ("2026-12-07", "2026-12-07T21:00:00Z"),  # regular day, EST
        ("2026-07-06", "2026-07-06T20:00:00Z"),  # regular day, EDT
        ("2026-11-27", "2026-11-27T18:00:00Z"),  # day after Thanksgiving, 13:00 ET early close
        ("2026-12-24", "2026-12-24T18:00:00Z"),  # Christmas Eve, 13:00 ET early close
    ],
)
def test_expiry_close(expiry, close):
    assert expiry_close_utc(expiry) == close


@pytest.mark.parametrize("day", ["2026-12-05", "2026-12-25", "2027-06-18"])
def test_non_session_raises(day):
    with pytest.raises(ValueError):
        expiry_close_utc(day)


def test_sessions_between_skips_weekend_and_holiday():
    assert sessions_between("2026-12-24", "2026-12-29") == ["2026-12-24", "2026-12-28", "2026-12-29"]


@pytest.mark.parametrize(
    "timestamp, expected",
    [
        ("2026-07-06T13:29:59Z", False),
        ("2026-07-06T13:30:00Z", True),
        ("2026-12-07T15:00:00Z", True),
        ("2026-12-07T21:01:00Z", False),
        ("2026-11-27T17:59:59Z", True),
        ("2026-11-27T18:00:00Z", False),
        ("2026-12-25T15:00:00Z", False),
    ],
)
def test_is_regular_session_open(timestamp, expected):
    assert is_regular_session_open(datetime.fromisoformat(timestamp)) is expected


def test_is_regular_session_open_rejects_naive_datetime():
    with pytest.raises(ValueError, match="timezone-aware"):
        is_regular_session_open(datetime(2026, 12, 7, 15))
