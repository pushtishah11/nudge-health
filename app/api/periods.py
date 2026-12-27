"""Periods recorded on the dashboard: list, add, edit and delete.

Only a record. Nothing here predicts a cycle or judges one: the list gives
each period's length and the days since the one recorded before it, as
facts. The rules a period must fit (none after today, no overlaps, so only
the latest can still be going) live in app/periods.py, for chat to share.

Every query filters by the signed-in user, and another user's period is
answered with 404, never 403.
"""

import uuid
from datetime import date

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, SessionDep
from app.dates import local_today
from app.models import Period, User
from app.models.moments import EntrySource
from app.periods import PeriodOut, PeriodProblem, check_fits, recorded_periods

router = APIRouter(prefix="/periods", tags=["periods"])


class PeriodIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_date: date
    # Left out while it's still going.
    end_date: date | None = None

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> "PeriodIn":
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("a period can't end before it starts")
        return self


@router.get("", response_model=list[PeriodOut])
def list_periods(user: CurrentUser, session: SessionDep) -> list[PeriodOut]:
    """Newest first."""
    return recorded_periods(session, user.id, local_today(user.timezone))


@router.post("", response_model=PeriodOut, status_code=status.HTTP_201_CREATED)
def add_period(body: PeriodIn, user: CurrentUser, session: SessionDep) -> PeriodOut:
    period = Period(user_id=user.id, source=EntrySource.DASHBOARD)
    return _save(session, user, period, body)


@router.put("/{period_id}", response_model=PeriodOut)
def edit_period(
    period_id: uuid.UUID, body: PeriodIn, user: CurrentUser, session: SessionDep
) -> PeriodOut:
    """Replace its dates, e.g. to say it has ended. Where it came from is kept."""
    return _save(session, user, _find(session, user, period_id), body)


@router.delete("/{period_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_period(period_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    session.delete(_find(session, user, period_id))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _save(session: Session, user: User, period: Period, body: PeriodIn) -> PeriodOut:
    today = local_today(user.timezone)
    try:
        check_fits(session, user, body.start_date, body.end_date, today, replacing=period.id)
    except PeriodProblem as problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(problem)) from None
    period.start_date = body.start_date
    period.end_date = body.end_date
    session.add(period)  # a new one joins the session; an edited one is already in it
    session.commit()
    # Read back with the rest, so its days after the previous one are counted
    # the same way as in the list.
    return next(p for p in recorded_periods(session, user.id, today) if p.id == period.id)


def _find(session: Session, user: User, period_id: uuid.UUID) -> Period:
    # Filtering by user_id is what keeps one user's periods from another.
    period = session.scalar(
        select(Period).where(Period.id == period_id, Period.user_id == user.id)
    )
    if period is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such period")
    return period
