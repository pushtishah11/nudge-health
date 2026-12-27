"""Trends: day-by-day facts for the dashboard's charts, over a date range.

Everything is built in app/trends.py; this only picks the range, with the
same rules as the summary. It shows only the signed-in user's data.
"""

from datetime import date

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, SessionDep
from app.api.ranges import date_range
from app.trends import Trends, build_trends

router = APIRouter(prefix="/trends", tags=["trends"])

# Without a range, the charts cover this many days up to today.
DEFAULT_DAYS = 30


@router.get("", response_model=Trends)
def get_trends(
    user: CurrentUser,
    session: SessionDep,
    start: date | None = Query(default=None, alias="from"),
    end: date | None = Query(default=None, alias="to"),
) -> Trends:
    """Every day from `from` to `to`, both included, checked in or not. `to`
    defaults to today and `from` to 30 days ending on `to`."""
    start, end = date_range(user, start, end, default_days=DEFAULT_DAYS)
    return build_trends(session, user, start, end)
