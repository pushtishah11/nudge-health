"""The whole doctor summary for a date range, put together from its sections.

The routes (JSON for the dashboard, and the printable page) both build it
here, so they can't show different numbers.
"""

import uuid
from datetime import date

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.dates import local_today
from app.insights.days import check_in_days
from app.insights.refresh import IN_MY_WORDS, refresh
from app.labs.reports import LabReportOut, confirmed_reports
from app.medications import MedicationOut, recorded_medications, taken_between
from app.models import User
from app.summary import sections
from app.summary.sections import (
    ActivityLine,
    BowelSection,
    PeriodSection,
    QuestionLine,
    RatingLine,
    RedFlagLine,
    SleepLine,
    SymptomLine,
)

# Ends the header, so nobody mistakes the page for a medical record.
NOT_A_DIAGNOSIS = "Made from what I logged in Nudge. Not a diagnosis."


class InsightLine(BaseModel):
    id: uuid.UUID
    # The pattern's sentence in the person's own voice ("days I logged
    # dairy"), as the rest of the summary is: the same counts as on Patterns.
    text: str


class Summary(BaseModel):
    start: date
    end: date
    # "Check-ins on 52 of 90 days": missing days are shown as missing, so the
    # doctor knows how complete the picture is.
    days_in_range: int
    check_in_days: int
    note: str
    symptoms: list[SymptomLine]
    ratings: list[RatingLine]
    sleep: SleepLine
    bowel: BowelSection
    # Each activity as said, the days it was logged, and its minutes only as
    # said. Nothing is totalled.
    activities: list[ActivityLine]
    # Taken on at least one day in the range, as the Medicines page lists
    # them: still taken first, by name, then those stopped.
    medications: list[MedicationOut]
    # Reports whose sample was taken in the range, oldest first, each result
    # as the Labs page shows it.
    labs: list[LabReportOut]
    periods: PeriodSection
    red_flags: list[RedFlagLine]
    insights: list[InsightLine]
    questions: list[QuestionLine]


def build_summary(
    session: Session, user: User, start: date, end: date, *, today: date | None = None
) -> Summary:
    """The summary from start to end, both included. Insights are recounted
    first, as when they are read, so nothing commits here; the caller does.
    `today` is for tests."""
    if start > end:
        raise ValueError("start is after end")
    today = today or local_today(user.timezone)

    days = check_in_days(session, user.id, start, end)
    ratings, sleep = sections.ratings(session, user.id, days)
    # Insights keep their own 90-day window. Each sentence says so ("In the
    # last 90 days: ..."), so it reads right whatever range the summary has.
    # Recounting saves them as Patterns words them; the summary has each in
    # the person's voice.
    insights = refresh(session, user, today=today)
    return Summary(
        start=start,
        end=end,
        days_in_range=(end - start).days + 1,
        check_in_days=len(days),
        note=NOT_A_DIAGNOSIS,
        symptoms=sections.symptoms(session, user.id, days),
        ratings=ratings,
        sleep=sleep,
        bowel=sections.bowel(session, user.id, days),
        activities=sections.activities(session, user.id, days),
        medications=taken_between(recorded_medications(session, user.id), start, end),
        # Read newest first, like the Labs page; the summary runs oldest first.
        labs=confirmed_reports(session, user.id, between=(start, end))[::-1],
        # A period still going is counted up to today, as on the Periods page,
        # even when the range ends earlier.
        periods=sections.periods(session, user.id, start, end, today),
        red_flags=sections.red_flags(session, user.id, start, end),
        insights=[InsightLine(id=row.id, text=IN_MY_WORDS[row.type](row.subject, row.counts)) for row in insights],
        questions=sections.open_questions(session, user.id),
    )
