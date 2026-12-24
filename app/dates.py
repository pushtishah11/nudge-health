"""The user's own calendar day.

Every "day" in Nudge is the user's local day, not UTC's: a check-in for
"today" in Mumbai can be "yesterday" in UTC. Moments are stored in UTC; this
turns one into the date it was where the user lives.
"""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo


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
