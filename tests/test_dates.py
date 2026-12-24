"""The user's local day, worked out from a fixed moment in UTC."""

from datetime import UTC, date, datetime

import pytest

from app.dates import local_today


def test_just_after_midnight_in_india_is_already_tomorrow():
    # 19:00 UTC on Dec 23 is 00:30 on Dec 24 in India (UTC+5:30).
    now = datetime(2026, 12, 23, 19, 0, tzinfo=UTC)

    assert local_today("Asia/Kolkata", now) == date(2026, 12, 24)


def test_late_evening_in_new_york_is_still_today():
    # 03:00 UTC on Dec 24 is 22:00 on Dec 23 in New York (UTC-5 in winter).
    now = datetime(2026, 12, 24, 3, 0, tzinfo=UTC)

    assert local_today("America/New_York", now) == date(2026, 12, 23)


def test_a_time_without_a_timezone_is_refused():
    with pytest.raises(ValueError, match="timezone-aware"):
        local_today("Asia/Kolkata", datetime(2026, 12, 23, 19, 0))
