"""The doctor summary for a date range, as JSON for the dashboard.

Everything is built in app/summary/build.py; this only picks the range. It
shows only the signed-in user's data: every section filters by them.
"""

from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import CurrentUser, SessionDep
from app.dates import local_today
from app.models import User
from app.summary.build import Summary, build_summary

router = APIRouter(prefix="/summary", tags=["summary"])

# Without a range, the summary covers this many days up to today.
DEFAULT_DAYS = 90
# At most a year, leap years included. Longer would mostly be old news.
MAX_DAYS = 366


@router.get("", response_model=Summary)
def get_summary(
    user: CurrentUser,
    session: SessionDep,
    start: date | None = Query(default=None, alias="from"),
    end: date | None = Query(default=None, alias="to"),
) -> Summary:
    """The summary from `from` to `to`, both included. `to` defaults to today
    and `from` to 90 days ending on `to`."""
    start, end = summary_range(user, start, end)
    summary = build_summary(session, user, start, end)
    # Building it recounts the insights, as reading them always does.
    session.commit()
    return summary


def summary_range(user: User, start: date | None, end: date | None) -> tuple[date, date]:
    """The range asked for, with the defaults filled in, or a 422. Also used
    by the printable page."""
    today = local_today(user.timezone)
    end = end or today
    start = start or end - timedelta(days=DEFAULT_DAYS - 1)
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
