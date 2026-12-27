"""Day-by-day facts for the trends charts, over a date range.

Every date in the range is listed, checked in or not, so the dashboard never
fills gaps itself: a day without a check-in is there, marked as not checked
in, with nothing else known. The missing-data rules come from Day
(app/insights/days.py), the same as insights and the summary:

- Only check-in days carry values. A day with only watch data, or entries
  without a check-in, isn't a check-in, so its values stay unknown.
- A symptom is present (True) or not (False) only on check-in days it was
  tracked. Otherwise it's None: unknown, never "fine".

Periods are recorded on their own page, not in check-ins, so every day says
whether it's inside one the person recorded, counted by recorded_periods
like the Periods page and the summary.

Plain counting and lookups, no averages. Every query filters by the user.
"""

import uuid
from collections import defaultdict
from datetime import date, timedelta

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dates import local_today
from app.insights.days import check_in_days, worst_severity
from app.models import BowelEntry, DailyLog, User
from app.packs import SYMPTOM_LABELS
from app.periods import recorded_periods


class TrendDay(BaseModel):
    log_date: date
    checked_in: bool
    # 1-5, or None when not reported or not checked in.
    energy: int | None
    mood: int | None
    stress: int | None
    # A float so it goes out as 7.5, not as the string "7.5".
    sleep_hours: float | None
    # True only when the person said so.
    no_bowel_movement: bool
    # The Bristol type of each bowel movement logged, None where not said.
    bowel_types: list[int | None]
    # Inside a period the person recorded, one still going included. False
    # only means none was recorded that day, not that there wasn't one.
    period: bool


class SymptomDay(BaseModel):
    log_date: date
    # Present or not, on a check-in day it was tracked. None: unknown.
    present: bool | None
    # The worst severity (1-3) given that day, None if none was or not present.
    worst: int | None


class SymptomTrend(BaseModel):
    key: str
    label: str
    # One per date in the range, oldest first, like Trends.days.
    days: list[SymptomDay]


class Trends(BaseModel):
    start: date
    end: date
    days: list[TrendDay]
    # Every catalog symptom tracked on a check-in day in the range, by label.
    # Free text has no key to line up across days, so it isn't here.
    symptoms: list[SymptomTrend]


def build_trends(session: Session, user: User, start: date, end: date, *, today: date | None = None) -> Trends:
    """The facts for each date from start to end, both included. `today` is
    for tests."""
    if start > end:
        raise ValueError("start is after end")
    today = today or local_today(user.timezone)
    dates = [start + timedelta(days=n) for n in range((end - start).days + 1)]
    days = {day.log_date: day for day in check_in_days(session, user.id, start, end)}
    logs = _logs(session, user.id, list(days))
    bowel = _bowel_types(session, user.id, list(days))
    worst = worst_severity(session, user.id, list(days.values()))
    # Each period's days, the way the Periods page counts them: a period
    # still going runs up to today.
    period_days = {
        period.start_date + timedelta(days=n)
        for period in recorded_periods(session, user.id, today)
        for n in range(period.days)
    }

    trend_days = []
    for on in dates:
        # Only check-in days were fetched, so other days have no values.
        log = logs.get(on)
        trend_days.append(TrendDay(
            log_date=on,
            checked_in=on in days,
            energy=log.energy if log else None,
            mood=log.mood if log else None,
            stress=log.stress if log else None,
            sleep_hours=log.sleep_hours if log else None,
            no_bowel_movement=log.no_bowel_movement if log else False,
            bowel_types=bowel.get(on, []),
            period=on in period_days,
        ))

    tracked = {key for day in days.values() for key in day.tracked}
    symptoms = []
    for key in tracked:
        symptom_days = []
        for on in dates:
            present = days[on].had_symptom(key) if on in days else None
            symptom_days.append(SymptomDay(
                log_date=on, present=present, worst=worst.get((key, on)) if present else None
            ))
        symptoms.append(SymptomTrend(key=key, label=SYMPTOM_LABELS.get(key, key), days=symptom_days))

    return Trends(
        start=start,
        end=end,
        days=trend_days,
        symptoms=sorted(symptoms, key=lambda symptom: symptom.label),
    )


def _logs(session: Session, user_id: uuid.UUID, dates: list[date]) -> dict[date, DailyLog]:
    rows = session.scalars(
        select(DailyLog).where(DailyLog.user_id == user_id, DailyLog.log_date.in_(dates))
    )
    return {log.log_date: log for log in rows}


def _bowel_types(session: Session, user_id: uuid.UUID, dates: list[date]) -> dict[date, list[int | None]]:
    """Each check-in day's Bristol types, lowest first, "not said" last."""
    types: dict[date, list[int | None]] = defaultdict(list)
    for log_date, stool_type in session.execute(
        select(BowelEntry.log_date, BowelEntry.stool_type).where(
            BowelEntry.user_id == user_id, BowelEntry.log_date.in_(dates)
        )
    ):
        types[log_date].append(stool_type)
    return {
        on: sorted(found, key=lambda stool_type: (stool_type is None, stool_type or 0))
        for on, found in types.items()
    }
