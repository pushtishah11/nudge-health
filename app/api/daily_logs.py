"""Daily check-ins from the dashboard: save, read, list and undo a day.

Chat writes its daily logs through the confirm step instead, so everything
created here has source "dashboard". Every query filters by the signed-in
user, and another user's day is answered with 404: a 403 would confirm that
the day exists for someone.
"""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep
from app.dates import local_today
from app.models import BowelEntry, DailyLog, User
from app.models.daily import CheckInSource

router = APIRouter(prefix="/daily-logs", tags=["daily logs"])

MAX_RANGE_DAYS = 366


class DailyLogIn(BaseModel):
    """One day's check-in. Leaving a field out means "not reported"."""

    # A misspelt field ("moood") is refused, not silently dropped.
    model_config = ConfigDict(extra="forbid")

    energy: int | None = Field(default=None, ge=1, le=5)
    mood: int | None = Field(default=None, ge=1, le=5)
    stress: int | None = Field(default=None, ge=1, le=5)
    sleep_hours: Decimal | None = Field(default=None, ge=0, le=24, decimal_places=1)
    notes: str | None = Field(default=None, max_length=2000)
    # Only true when the user says there was none. Left out means we don't know.
    no_bowel_movement: bool = False


class DailyLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    log_date: date
    energy: int | None
    mood: int | None
    stress: int | None
    # A float so it goes out as 7.5, not as the string "7.5".
    sleep_hours: float | None
    notes: str | None
    no_bowel_movement: bool
    source: str | None
    checked_in_at: datetime | None


@router.put("/{log_date}", response_model=DailyLogOut)
def save_day(
    log_date: date, body: DailyLogIn, user: CurrentUser, session: SessionDep
) -> DailyLog:
    """Save the check-in for one day. What you send is what's stored."""
    if log_date > local_today(user.timezone):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "That day hasn't happened yet"
        )

    if body.no_bowel_movement and _has_bowel_entries(session, user, log_date):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "That day already has a bowel movement logged",
        )

    log = _find_day(session, user, log_date)
    if log is None:
        log = DailyLog(user_id=user.id, log_date=log_date)
        session.add(log)
    # The first check-in for a day records when and how it was given. Later
    # edits only change the values, so a chat check-in edited here keeps its
    # source and its link to the message it came from.
    if log.checked_in_at is None:
        log.checked_in_at = datetime.now(UTC)
        log.source = CheckInSource.DASHBOARD

    for field, value in body.model_dump().items():
        setattr(log, field, value)
    session.commit()
    return log


@router.get("/{log_date}", response_model=DailyLogOut)
def read_day(log_date: date, user: CurrentUser, session: SessionDep) -> DailyLog:
    log = _find_day(session, user, log_date)
    if log is None:
        raise _day_not_found()
    return log


@router.get("", response_model=list[DailyLogOut])
def list_days(
    user: CurrentUser,
    session: SessionDep,
    start: date = Query(alias="from"),
    end: date = Query(alias="to"),
) -> list[DailyLog]:
    """The user's days from `from` to `to`, both included, oldest first."""
    if end < start:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "'to' is before 'from'"
        )
    if end - start >= timedelta(days=MAX_RANGE_DAYS):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Ask for at most {MAX_RANGE_DAYS} days at a time",
        )

    logs = session.scalars(
        select(DailyLog)
        .where(
            DailyLog.user_id == user.id,
            DailyLog.log_date >= start,
            DailyLog.log_date <= end,
        )
        .order_by(DailyLog.log_date)
    )
    return list(logs)


@router.delete("/{log_date}", status_code=status.HTTP_204_NO_CONTENT)
def delete_day(log_date: date, user: CurrentUser, session: SessionDep) -> Response:
    """Undo a day's check-in. That day's symptoms, meals and other entries stay."""
    log = _find_day(session, user, log_date)
    if log is None:
        raise _day_not_found()
    session.delete(log)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _find_day(session: SessionDep, user: User, log_date: date) -> DailyLog | None:
    # Filtering by user_id here is what keeps one user's days away from another.
    return session.scalar(
        select(DailyLog).where(
            DailyLog.user_id == user.id, DailyLog.log_date == log_date
        )
    )


def _has_bowel_entries(session: SessionDep, user: User, log_date: date) -> bool:
    return (
        session.scalar(
            select(BowelEntry.id)
            .where(BowelEntry.user_id == user.id, BowelEntry.log_date == log_date)
            .limit(1)
        )
        is not None
    )


def _day_not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "No check-in for that day")
