"""The user's own calendar day.

Every "day" in Nudge is the user's local day, not UTC's: a check-in for
"today" in Mumbai can be "yesterday" in UTC. Moments are stored in UTC; this
turns one into the date it was where the user lives.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

# When a check-in day starts, in the user's local time. A reply before this
# counts for the day before: "bloated after dinner" sent at 12:30am is about
# the evening that just ended, not the day that is just starting.
CHECK_IN_DAY_STARTS = time(4, 0)


def local_today(timezone: str, now: datetime | None = None) -> date:
    """Today's date in `timezone`, an IANA name such as "Asia/Kolkata".

    `now` defaults to the current time; tests pass a fixed one so they don't
    depend on the clock.
    """
    now = now or datetime.now(UTC)
    # A time without a timezone would silently be read as this server's local
    # time, which is exactly the bug this function exists to prevent.
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return now.astimezone(ZoneInfo(timezone)).date()


def check_in_day(timezone: str, now: datetime | None = None) -> date:
    """The day a reply sent at `now` is about, for replies that don't answer
    a nudge (in-app chat). A reply to a nudge takes the nudge's day instead."""
    now = now or datetime.now(UTC)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    local = now.astimezone(ZoneInfo(timezone))
    if local.time() < CHECK_IN_DAY_STARTS:
        return local.date() - timedelta(days=1)
    return local.date()
