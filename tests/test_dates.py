"""The user's local day, and the day a check-in reply is about, from fixed moments in UTC."""

from datetime import UTC, date, datetime

import pytest

from app.dates import check_in_day, local_today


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


# India is UTC+5:30, so 18:30 UTC is midnight there.
@pytest.mark.parametrize(
    ("utc_time", "day"),
    [
        (datetime(2026, 12, 10, 18, 29, tzinfo=UTC), date(2026, 12, 10)),  # 23:59
        (datetime(2026, 12, 10, 19, 0, tzinfo=UTC), date(2026, 12, 10)),  # 00:30 next day
        (datetime(2026, 12, 10, 22, 29, tzinfo=UTC), date(2026, 12, 10)),  # 03:59
        (datetime(2026, 12, 10, 22, 30, tzinfo=UTC), date(2026, 12, 11)),  # 04:00
        (datetime(2026, 12, 11, 4, 30, tzinfo=UTC), date(2026, 12, 11)),  # 10:00
    ],
)
def test_a_reply_before_4am_counts_for_the_day_before(utc_time, day):
    assert check_in_day("Asia/Kolkata", utc_time) == day


def test_the_day_before_can_be_in_another_month_and_year():
    # 20:00 UTC on Dec 31 is 01:30 on Jan 1 in India.
    assert check_in_day("Asia/Kolkata", datetime(2026, 12, 31, 20, 0, tzinfo=UTC)) == date(2026, 12, 31)


def test_check_in_day_uses_the_users_timezone():
    # The same moment, 01:00 UTC on Dec 11: 20:00 on Dec 10 in New York, 06:30 on
    # Dec 11 in India.
    now = datetime(2026, 12, 11, 1, 0, tzinfo=UTC)
    assert check_in_day("America/New_York", now) == date(2026, 12, 10)
    assert check_in_day("Asia/Kolkata", now) == date(2026, 12, 11)


def test_check_in_day_refuses_a_time_without_a_timezone():
    with pytest.raises(ValueError, match="timezone-aware"):
        check_in_day("Asia/Kolkata", datetime(2026, 12, 10, 19, 0))
