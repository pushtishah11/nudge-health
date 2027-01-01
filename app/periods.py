"""Periods as a record of what happened: reading them, and the rules a new or
changed one must fit. Nothing here predicts a cycle, says one is late, or
says how regular they are.

A period is a start date and, once it has ended, an end date. One with no
end is still going, so it runs up to today and, for the overlap rule, on
with no end: then "no two periods overlap" also means only the latest one
can still be going.

Read with recorded_periods, which the Periods page, the doctor summary and
trends share, so they can't count a period differently. period_days lists
the days inside them, built on it, for trends and insights. Every query
filters by the user.
"""

import uuid
from datetime import date, timedelta

from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Period, User


class PeriodOut(BaseModel):
    id: uuid.UUID
    start_date: date
    # Empty while it's still going.
    end_date: date | None
    # How many days it lasted, both ends counted, or has lasted up to today.
    days: int
    # Days from the start of the one recorded before it to this start. Empty
    # for the first one recorded. It counts only recorded periods, so a
    # period that wasn't recorded makes this longer.
    days_after_previous: int | None


class PeriodProblem(Exception):
    """A period that doesn't fit. The message is said to the person as it is."""


AFTER_TODAY = "A period can't start or end after today."
OVERLAPS = "That overlaps a period you've already recorded."


def recorded_periods(session: Session, user_id: uuid.UUID, today: date) -> list[PeriodOut]:
    """Every period the person recorded, newest first."""
    periods = list(session.scalars(
        select(Period).where(Period.user_id == user_id).order_by(Period.start_date)
    ))
    out = []
    previous: Period | None = None
    for period in periods:
        out.append(PeriodOut(
            id=period.id,
            start_date=period.start_date,
            end_date=period.end_date,
            days=((period.end_date or today) - period.start_date).days + 1,
            days_after_previous=None if previous is None else (period.start_date - previous.start_date).days,
        ))
        previous = period
    return out[::-1]


def period_days(session: Session, user_id: uuid.UUID, today: date) -> set[date]:
    """Every day inside a period the person recorded, counted as the Periods
    page counts them: both ends included, and one still going up to today.
    A day not in it means no period was recorded then, not that there wasn't one."""
    return {
        period.start_date + timedelta(days=n)
        for period in recorded_periods(session, user_id, today)
        for n in range(period.days)
    }


def lock(session: Session, user: User) -> None:
    """Lock the person's row until the caller commits, so two changes to
    their periods at once wait for each other instead of both passing the
    checks. Taking it again in the same transaction is free."""
    session.execute(select(User.id).where(User.id == user.id).with_for_update())


def check_fits(
    session: Session,
    user: User,
    start: date,
    end: date | None,
    today: date,
    *,
    replacing: uuid.UUID | None = None,
) -> None:
    """Raise PeriodProblem unless a period from `start` to `end` (empty: still
    going) fits among the person's others. `replacing` is the one being
    edited, which it may overlap. Doesn't commit.

    Locks the person's row first, so two saves at once can't both pass the
    check and then overlap; the lock lasts until the caller commits.
    """
    if start > today or (end is not None and end > today):
        raise PeriodProblem(AFTER_TODAY)
    lock(session, user)
    # Another period overlaps if it starts by this one's end and ends (or,
    # still going, never ends) on or after this one's start.
    clash = select(Period.id).where(
        Period.user_id == user.id,
        or_(Period.end_date.is_(None), Period.end_date >= start),
    )
    if end is not None:
        clash = clash.where(Period.start_date <= end)
    if replacing is not None:
        clash = clash.where(Period.id != replacing)
    if session.scalar(select(func.count()).select_from(clash.subquery())):
        raise PeriodProblem(OVERLAPS)
