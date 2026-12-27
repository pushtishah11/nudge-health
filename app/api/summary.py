"""The doctor summary for a date range: JSON for the dashboard, and a page
to print or save as a PDF.

Everything is built in app/summary/build.py; this only picks the range. It
shows only the signed-in user's data: every section filters by them.
"""

from datetime import date

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse

from app.api.deps import CurrentUser, SessionDep
from app.api.ranges import date_range
from app.summary.build import Summary, build_summary
from app.summary.page import render

router = APIRouter(prefix="/summary", tags=["summary"])

# Without a range, the summary covers this many days up to today.
DEFAULT_DAYS = 90
# The page is health data: browsers shouldn't keep a copy, and it runs no
# scripts and loads nothing, so it's allowed to do neither.
PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
}


@router.get("", response_model=Summary)
def get_summary(
    user: CurrentUser,
    session: SessionDep,
    start: date | None = Query(default=None, alias="from"),
    end: date | None = Query(default=None, alias="to"),
) -> Summary:
    """The summary from `from` to `to`, both included. `to` defaults to today
    and `from` to 90 days ending on `to`."""
    start, end = date_range(user, start, end, default_days=DEFAULT_DAYS)
    summary = build_summary(session, user, start, end)
    # Building it recounts the insights, as reading them always does.
    session.commit()
    return summary


@router.get("/print", response_class=HTMLResponse)
def print_summary(
    user: CurrentUser,
    session: SessionDep,
    start: date | None = Query(default=None, alias="from"),
    end: date | None = Query(default=None, alias="to"),
) -> HTMLResponse:
    """The same summary as a plain page to print, with the same range rules."""
    start, end = date_range(user, start, end, default_days=DEFAULT_DAYS)
    summary = build_summary(session, user, start, end)
    session.commit()
    return HTMLResponse(render(summary), headers=PAGE_HEADERS)
