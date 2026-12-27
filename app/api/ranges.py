"""The date range a page asks for, as `from` and `to` query values, both
included. The summary and trends share these rules, each with its own
default length, so they can't disagree about which ranges work.
"""

from datetime import date, timedelta

from fastapi import HTTPException, status

from app.dates import local_today
from app.models import User

# At most a year, leap years included. Longer would mostly be old news.
MAX_DAYS = 366


def date_range(
    user: User, start: date | None, end: date | None, *, default_days: int
) -> tuple[date, date]:
    """The range asked for, with the defaults filled in, or a 422. `to`
    defaults to today and `from` to `default_days` ending on `to`."""
    today = local_today(user.timezone)
    end = end or today
    start = start or end - timedelta(days=default_days - 1)
    if end > today:
        # Days that haven't happened would count as days without a check-in.
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "'to' is after today")
    if end < start:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "'to' is before 'from'")
    if (end - start).days + 1 > MAX_DAYS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"Ask for at most {MAX_DAYS} days at a time"
        )
    return start, end
